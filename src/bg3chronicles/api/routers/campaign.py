"""Campaign: the open campaign, open a campaign folder (through the library, ADR-017) and edit
its ``campaign.toml`` (players, characters, export folder; M1-15)."""

from __future__ import annotations

import dataclasses
import json
import logging
from typing import Any, Literal

from fastapi import APIRouter

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles import library, recap
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import CampaignScope, Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import (
    CampaignConfigView,
    CampaignInfo,
    CampaignOpen,
    CampaignSettings,
    Recap,
)
from bg3chronicles.api.routers import library as library_routes
from bg3chronicles.api.routers.snapshots import extraction_inputs
from bg3chronicles.campaign import glossary
from bg3chronicles.export import note_paths
from bg3chronicles.i18n import normalize, system_language
from bg3chronicles.save import read_characters
from bg3chronicles.schemas import CHARACTERS_SCHEMA_VERSION
from bg3chronicles.sessions.transcript import prompt_frame
from bg3chronicles.snapshots import SnapshotStore

log = logging.getLogger(__name__)

router = APIRouter(prefix="/campaign", tags=["campaign"])
# under /api/campaigns/{campaign} (M3-06)
scoped = APIRouter(tags=["campaign"])


def _info(ctx: AppContext, store: SnapshotStore) -> dict[str, Any]:
    entry = ctx.config.entry_for(str(store.root))
    return {
        "root": str(store.root),
        "campaign_id": store.campaign_id,
        "snapshots": len(store.snapshots()),
        "id": entry.id if entry else None,
        "name": entry.name if entry and entry.name else store.root.name,
    }


@router.get("", response_model=CampaignInfo | None)
def current(ctx: Ctx) -> dict[str, Any] | None:
    return _info(ctx, ctx.campaign) if ctx.campaign else None


@router.post("/open", response_model=CampaignInfo)
def open_campaign(req: CampaignOpen, ctx: Ctx) -> dict[str, Any]:
    """Open (or create) the campaign folder ``root``; it joins the library (ADR-017)."""
    library_routes.open_folder(ctx, req.root, campaign_id=req.campaign_id)
    assert ctx.campaign is not None
    return _info(ctx, ctx.campaign)


def _roster(ctx: AppContext, store: SnapshotStore, sid: str) -> list[dict[str, Any]] | None:
    """Characters of a snapshot: its ``characters.json``, or for snapshots made before that
    file existed, read again from the snapshot's copy of the save."""
    path = store.path(sid) / "characters.json"
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema_version") == CHARACTERS_SCHEMA_VERSION:
            return list(data["characters"])
    saves = sorted((store.path(sid) / "save").glob("*.lsv"))
    if not saves:
        return None
    try:
        return read_characters(saves[0], extraction_inputs(ctx).get("lookup"))
    except Exception:  # an unexpected layout: the user can still add characters by hand
        log.exception("cannot read the characters of %s", saves[0])
        return None


def _load(store: SnapshotStore) -> campaign_cfg.CampaignConfig | None:
    try:
        return campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(422, err.code, **err.params) from err


def _view(
    ctx: AppContext,
    store: SnapshotStore,
    cfg: campaign_cfg.CampaignConfig | None,
    lang: Literal["en", "it"] | None,
) -> dict[str, Any]:
    snaps = store.snapshots()
    latest = snaps[-1] if snaps else None
    sid = latest["snapshot_id"] if latest else None
    roster = _roster(ctx, store, sid) if sid else None
    locale = lang or normalize(ctx.config.ui_language) or system_language()
    settings = cfg or campaign_cfg.CampaignConfig(name=store.root.name)
    # the playthrough: proposed from the first snapshot until the user saves one (M2-16)
    settings = dataclasses.replace(settings, run_id=campaign_cfg.run_id(cfg, snaps))
    return {
        "exists": cfg is not None,
        "settings": dataclasses.asdict(settings),
        "candidates": campaign_cfg.candidates(cfg, roster),
        "snapshot_id": sid,
        "glossary": glossary.view(
            glossary.terms(cfg, glossary.snapshot_terms(store.path(sid) if sid else None)),
            prompt_frame(ctx.config),
        ),
        "export_preview": list(
            note_paths(latest or {"snapshot_id": "…", "session_label": "…"}, locale)
        ),
    }


@scoped.get("/recap", response_model=Recap)
def campaign_recap(ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """The recap (M3-10): the newest snapshot, the last session and "previously on", from its
    cronaca when it has one, else from its key events."""
    return recap.recap(scope.sessions())


@scoped.get("/config", response_model=CampaignConfigView)
def get_config(
    ctx: Ctx, scope: CampaignScope, lang: Literal["en", "it"] | None = None
) -> dict[str, Any]:
    """``campaign.toml`` (or proposed defaults) and the characters of the latest snapshot.
    ``lang`` picks the language of the export preview (default: the interface's)."""
    store = scope.store
    return _view(ctx, store, _load(store), lang)


@scoped.put("/config", response_model=CampaignConfigView)
def put_config(
    req: CampaignSettings, ctx: Ctx, scope: CampaignScope, lang: Literal["en", "it"] | None = None
) -> dict[str, Any]:
    """Validate and write ``campaign.toml``."""
    store = scope.store
    try:
        current = campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError:
        current = None
    language = req.journal_language
    if "journal_language" not in req.model_fields_set:  # an older page: keep the file's
        language = current.journal_language if current else None  # type: ignore[assignment]
    run = req.run_id
    if "run_id" not in req.model_fields_set:
        run = current.run_id if current else None
    cfg = campaign_cfg.CampaignConfig(
        name=req.name,
        players=[campaign_cfg.Player(p.nickname, p.discord) for p in req.players],
        characters=[
            campaign_cfg.Character(c.template, c.name, c.kind, c.player) for c in req.characters
        ],
        export_dir=req.export_dir,
        glossary=req.glossary,
        glossary_exclude=req.glossary_exclude,
        journal_language=language,
        run_id=run,
    )
    try:
        written = campaign_cfg.save(cfg, store.root)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(422, err.code, **err.params) from err
    except OSError as err:
        raise ApiError(422, "folder_not_writable", path=str(store.root), detail=repr(err)) from err
    entry = ctx.config.entry_for(str(store.root))
    if entry is not None:  # the library keeps a copy of the name and the playthrough
        library.refresh(entry)
        ctx.save_config()
    return _view(ctx, store, written, lang)

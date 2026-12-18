"""Playthroughs no campaign follows (M3-07): the proposals of a new campaign, from the saves in the
game's folder. Accepting gives the playthrough a campaign, a new one or one that has no
playthrough yet, and imports its newest save there (the first snapshot, and the cover); dismissing
stops proposing it (``dismissed_runs`` in ``config.toml``)."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles import library, sorting
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import Playthrough, PlaythroughAccept, PlaythroughAccepted
from bg3chronicles.api.routers import library as library_router
from bg3chronicles.api.routers.saves import save_folder
from bg3chronicles.api.routers.snapshots import describer, extraction_inputs
from bg3chronicles.config import CampaignEntry
from bg3chronicles.save import list_saves

router = APIRouter(prefix="/playthroughs", tags=["library"])


def refreshed(ctx: AppContext) -> list[CampaignEntry]:
    """The library's entries with their playthroughs as their folders say now."""
    for entry in ctx.config.campaigns:
        library.refresh(entry)
    return ctx.config.campaigns


def default_name(p: dict[str, Any]) -> str:
    """``Leader · date of the first save`` (local date)."""
    first: datetime.datetime = p["first_save"]
    day = first.astimezone().date().isoformat()
    return f"{p['leader']} · {day}" if p.get("leader") else day


def unknown(ctx: AppContext, include_dismissed: bool = False) -> list[dict[str, Any]]:
    folder = ctx.savegames()
    if folder is None:
        return []
    dismissed = () if include_dismissed else ctx.config.dismissed_runs
    found = sorting.unknown_runs(list_saves(folder), refreshed(ctx), dismissed)
    return [p | {"name": default_name(p)} for p in found]


def _find(ctx: AppContext, run_id: str) -> dict[str, Any]:
    found = next((p for p in unknown(ctx, include_dismissed=True) if p["run_id"] == run_id), None)
    if found is None:
        raise ApiError(404, "playthrough_not_found", run_id=run_id)
    return found


@router.get("", response_model=list[Playthrough])
def playthroughs(ctx: Ctx) -> list[dict[str, Any]]:
    """The playthroughs of the saves in the game's folder that no campaign follows and that
    were not dismissed, newest last save first; empty without a save folder."""
    return unknown(ctx)


@router.get("/dismissed", response_model=list[Playthrough])
def dismissed(ctx: Ctx) -> list[dict[str, Any]]:
    """The dismissed playthroughs still in the save folder."""
    gone = set(ctx.config.dismissed_runs)
    return [p for p in unknown(ctx, include_dismissed=True) if p["run_id"] in gone]


def _set_run(root: Path, run_id: str, name: str) -> None:
    """Write ``run_id`` to the campaign's ``campaign.toml`` (created with ``name`` if missing)."""
    try:
        cfg = campaign_cfg.load(root) or campaign_cfg.CampaignConfig(name=name)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(409, err.code, **err.params) from err
    cfg.run_id = run_id
    campaign_cfg.save(cfg, root)


@router.post("/{run_id}/campaign", response_model=PlaythroughAccepted)
def accept(run_id: str, req: PlaythroughAccept, ctx: Ctx) -> dict[str, Any]:
    """Give the playthrough a campaign and import its newest save there. A campaign named by
    ``campaign`` must have no playthrough yet (409 ``campaign_other_run``); a new one in ``root``
    is created like ``POST /api/library`` and opened."""
    p = _find(ctx, run_id)
    if (req.campaign is None) == (req.root is None):
        raise ApiError(422, "playthrough_target", run_id=run_id)
    if req.campaign is not None:
        entry = library_router._entry(ctx, req.campaign)
        root = Path(entry.path)
        if not root.is_dir():
            raise ApiError(409, "campaign_missing", path=entry.path)
        library.refresh(entry)
        if entry.run_id:
            raise ApiError(409, "campaign_other_run", campaign=entry.id, run_id=entry.run_id)
        _set_run(root, run_id, entry.name)
    else:
        assert req.root is not None
        name = req.name.strip() or p["name"]
        library_router.open_folder(ctx, req.root, name)
        current = ctx.config.current
        assert current is not None
        entry = current
        library.refresh(entry)
        if entry.run_id and entry.run_id != run_id:
            raise ApiError(409, "campaign_other_run", campaign=entry.id, run_id=entry.run_id)
        _set_run(Path(entry.path), run_id, name)
    library.refresh(entry)
    if run_id in ctx.config.dismissed_runs:
        ctx.config.dismissed_runs.remove(run_id)
    ctx.save_config()
    store = ctx.store_for(entry)
    lsvs = sorted((save_folder(ctx) / p["newest"]).glob("*.lsv"))
    job = None
    if lsvs:
        started = store.import_job(lsvs[0], **extraction_inputs(ctx))
        ctx.jobs.add(started, describe=describer(store), campaign=entry.id)
        job = ctx.jobs.view(started)
    return {"campaign": entry.id, "library": library_router.view(ctx), "job": job}


@router.post("/{run_id}/dismiss", status_code=204)
def dismiss(run_id: str, ctx: Ctx) -> None:
    """Stop proposing the playthrough; nothing else changes."""
    _find(ctx, run_id)
    if run_id not in ctx.config.dismissed_runs:
        ctx.config.dismissed_runs.append(run_id)
        ctx.save_config()


@router.delete("/dismissed/{run_id}", status_code=204)
def restore(run_id: str, ctx: Ctx) -> None:
    """Propose a dismissed playthrough again."""
    if run_id not in ctx.config.dismissed_runs:
        raise ApiError(404, "playthrough_not_found", run_id=run_id)
    ctx.config.dismissed_runs.remove(run_id)
    ctx.save_config()

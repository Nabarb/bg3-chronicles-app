"""Saves in the game's save folder. A save is named by its folder, never by a client path, so
the API cannot be made to read files outside that folder."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response

from bg3chronicles import library, sorting
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import CampaignScope, Ctx, campaign_run
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import SaveItem
from bg3chronicles.save import SaveSummary, list_saves, read_thumbnail
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.snapshots.store import iso_utc

router = APIRouter(prefix="/saves", tags=["saves"])
# the list marks the saves already in a campaign: under /api/campaigns/{campaign} (M3-06)
scoped = APIRouter(prefix="/saves", tags=["saves"])


def save_folder(ctx: AppContext) -> Path:
    folder = ctx.savegames()
    if folder is None:
        raise ApiError(409, "savegames_not_found")
    return folder


def find_save(ctx: AppContext, name: str) -> Path:
    """The ``.lsv`` of save folder ``name`` (a single path component)."""
    root = save_folder(ctx)
    if not name or name in {".", ".."} or Path(name).name != name or "\\" in name:
        raise ApiError(404, "save_not_found", save=name)
    lsvs = sorted((root / name).glob("*.lsv"))
    if not lsvs:
        raise ApiError(404, "save_not_found", save=name)
    return lsvs[0]


def imported(store: SnapshotStore) -> dict[tuple[str | None, str | None], str]:
    """Snapshots of a campaign by (save name, save time): how the browser tells that a save is
    already imported without hashing every file (the import still checks the hash)."""
    return {(e["save_name"], e["save_time"]): e["snapshot_id"] for e in store.snapshots()}


def owners(ctx: AppContext) -> dict[str, tuple[str, str]]:
    """Campaign (library id, name) by the playthrough it follows (M3-07)."""
    out: dict[str, tuple[str, str]] = {}
    for entry in ctx.config.campaigns:
        library.refresh(entry)
    for entry in ctx.config.campaigns:
        found = sorting.campaign_for_run(ctx.config.campaigns, entry.run_id)
        if entry.run_id and found is not None:
            out[entry.run_id] = (found.id, found.name)
    return out


def _item(
    s: SaveSummary,
    known: dict[tuple[str | None, str | None], str],
    run: str | None,
    owner: dict[str, tuple[str, str]] | None = None,
) -> dict[str, Any]:
    camp = (owner or {}).get(s.run_id or "")
    return {
        "folder": s.folder,
        "name": s.name,
        "size": s.size,
        "modified": s.modified,
        "saved_at": s.saved_at,
        "honour": s.honour,
        "party_level": s.party_level,
        "party_size": s.party_size,
        "game_version": s.game_version,
        "level": s.level,
        "leader": s.leader,
        "difficulty": s.difficulty,
        "has_thumbnail": s.thumbnail is not None,
        "error": s.error,
        "snapshot_id": known.get((s.name, iso_utc(s.saved_at))) if s.saved_at else None,
        "run_id": s.run_id,
        "other_run": bool(run and s.run_id and s.run_id != run),
        "campaign": camp[0] if camp else None,
        "campaign_name": camp[1] if camp else None,
    }


@router.get("", response_model=list[SaveItem])
def all_saves(ctx: Ctx) -> list[dict[str, Any]]:
    """Saves newest first, read from their metadata only (fast, see M1-09), for a page with no
    campaign open: ``snapshot_id`` is null and ``other_run`` false; ``campaign`` names the
    campaign of the library following the save's playthrough (M3-07)."""
    owner = owners(ctx)
    return [_item(s, {}, None, owner) for s in list_saves(save_folder(ctx))]


@scoped.get("", response_model=list[SaveItem])
def saves(ctx: Ctx, scope: CampaignScope) -> list[dict[str, Any]]:
    """The saves as ``/api/saves`` lists them, where ``snapshot_id`` names the snapshot of the
    campaign that holds the save, if any, and ``other_run`` marks saves of another playthrough
    than the campaign's (M2-16)."""
    known = imported(scope.store)
    run = campaign_run(scope.store)
    owner = owners(ctx)
    return [_item(s, known, run, owner) for s in list_saves(save_folder(ctx))]


@router.get(
    "/{name}/thumbnail",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}},
)
def thumbnail(name: str, ctx: Ctx) -> Response:
    data = read_thumbnail(find_save(ctx, name))
    if data is None:
        raise ApiError(404, "thumbnail_not_found", save=name)
    return Response(data, media_type="image/webp", headers={"Cache-Control": "max-age=300"})

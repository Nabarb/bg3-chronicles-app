"""Saves in the game's save folder. A save is named by its folder, never by a client path, so
the API cannot be made to read files outside that folder."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response

from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx, campaign_run
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import SaveItem
from bg3chronicles.save import SaveSummary, list_saves, read_thumbnail
from bg3chronicles.snapshots.store import iso_utc

router = APIRouter(prefix="/saves", tags=["saves"])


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


def imported(ctx: AppContext) -> dict[tuple[str | None, str | None], str]:
    """Snapshots of the open campaign by (save name, save time): how the browser tells that a
    save is already imported without hashing every file (the import still checks the hash)."""
    if ctx.campaign is None:
        return {}
    return {(e["save_name"], e["save_time"]): e["snapshot_id"] for e in ctx.campaign.snapshots()}


def _item(
    s: SaveSummary, known: dict[tuple[str | None, str | None], str], run: str | None
) -> dict[str, Any]:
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
    }


@router.get("", response_model=list[SaveItem])
def saves(ctx: Ctx) -> list[dict[str, Any]]:
    """Saves newest first, read from their metadata only (fast, see M1-09). ``snapshot_id``
    names the snapshot of the open campaign that holds the save, if any; ``other_run`` marks
    saves of another playthrough than the campaign's (M2-16)."""
    known = imported(ctx)
    run = campaign_run(ctx.campaign)
    return [_item(s, known, run) for s in list_saves(save_folder(ctx))]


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

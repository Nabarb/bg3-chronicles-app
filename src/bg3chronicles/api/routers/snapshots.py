"""Snapshots of the open campaign: list, metadata, import a save as a background job."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx, campaign_or_409
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import ImportRequest, JobView, SnapshotEntry
from bg3chronicles.api.routers.saves import find_save
from bg3chronicles.lookup import cache_dir, cache_status
from bg3chronicles.save import load_lookup
from bg3chronicles.snapshots import ImportResult

router = APIRouter(prefix="/snapshots", tags=["snapshots"])


@router.get("", response_model=list[SnapshotEntry])
def snapshots(ctx: Ctx) -> list[dict[str, Any]]:
    """Snapshots of the open campaign, oldest save first."""
    return campaign_or_409(ctx).snapshots()


@router.get("/{snapshot_id}", response_model=dict[str, Any])
def snapshot_meta(snapshot_id: str, ctx: Ctx) -> dict[str, Any]:
    store = campaign_or_409(ctx)
    if not any(e["snapshot_id"] == snapshot_id for e in store.snapshots()):
        raise ApiError(404, "snapshot_not_found", id=snapshot_id)
    return store.meta(snapshot_id)


def _extraction_inputs(ctx: AppContext) -> dict[str, Any]:
    """Game texts and lookup tables for the extraction, when the game and the cache exist."""
    game = ctx.find_game()
    if game is None:
        return {}
    out: dict[str, Any] = {}
    pak = game.localization / f"{ctx.language}.pak"
    if pak.is_file():
        out["loca"] = pak
    version = game.version or "unknown"
    if cache_status(ctx.lookup_root, version, ctx.language) == "ready":
        out["lookup"] = load_lookup(cache_dir(ctx.lookup_root, version, ctx.language))
    return out


def describe_import(r: ImportResult) -> dict[str, Any]:
    return {"status": r.status, "snapshot_id": r.meta["snapshot_id"]}


@router.post("/import", response_model=JobView, status_code=202)
def import_save(req: ImportRequest, ctx: Ctx) -> dict[str, Any]:
    """Copy a save into the campaign and extract it; the job's result is
    ``{"status": "imported" | "duplicate", "snapshot_id": ...}``."""
    store = campaign_or_409(ctx)
    lsv = find_save(ctx, req.save)
    job = store.import_job(lsv, req.session_label, **_extraction_inputs(ctx))
    ctx.jobs.add(job, describe=describe_import)
    return ctx.jobs.view(job)

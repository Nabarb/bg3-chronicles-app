"""Snapshots of the open campaign: list, metadata, import a save (from the save folder or
from a zip sent in the request body) as a background job."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx, campaign_or_409
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import ImportRequest, JobView, SnapshotEntry, SnapshotFiles
from bg3chronicles.api.routers.saves import find_save
from bg3chronicles.lookup import cache_dir, cache_status
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.save import load_lookup
from bg3chronicles.snapshots import ImportResult, SnapshotStore
from bg3chronicles.snapshots.zipimport import ZipSaveError, import_zip_job, inspect_zip

router = APIRouter(prefix="/snapshots", tags=["snapshots"])

MAX_UPLOAD_BYTES = 2 << 30
ZIP_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
    }
}


@router.get("", response_model=list[SnapshotEntry])
def snapshots(ctx: Ctx) -> list[dict[str, Any]]:
    """Snapshots of the open campaign, oldest save first."""
    return campaign_or_409(ctx).snapshots()


def require_snapshot(store: SnapshotStore, snapshot_id: str) -> None:
    """404 unless ``snapshot_id`` is in the index (so it is never read as a free path)."""
    if not any(e["snapshot_id"] == snapshot_id for e in store.snapshots()):
        raise ApiError(404, "snapshot_not_found", id=snapshot_id)


def read_output(store: SnapshotStore, snapshot_id: str, name: str) -> dict[str, Any] | None:
    """An extraction output of a known snapshot, or None if it was not written."""
    path = store.path(snapshot_id) / name
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return upgrade_state_text(data) if name == "state_text.json" else data


@router.get("/{snapshot_id}", response_model=dict[str, Any])
def snapshot_meta(snapshot_id: str, ctx: Ctx) -> dict[str, Any]:
    store = campaign_or_409(ctx)
    require_snapshot(store, snapshot_id)
    return store.meta(snapshot_id)


@router.get("/{snapshot_id}/files", response_model=SnapshotFiles)
def snapshot_files(snapshot_id: str, ctx: Ctx) -> dict[str, Any]:
    """Everything the snapshot view shows: ``meta.json`` and the extraction outputs
    (``state.json``, ``state_text.json``, ``dialogs_text.json``; null when missing)."""
    store = campaign_or_409(ctx)
    require_snapshot(store, snapshot_id)
    return {
        "meta": store.meta(snapshot_id),
        "state": read_output(store, snapshot_id, "state.json"),
        "texts": read_output(store, snapshot_id, "state_text.json"),
        "dialogs": read_output(store, snapshot_id, "dialogs_text.json"),
    }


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


async def _receive(request: Request) -> Path:
    """Stream the body into a private temporary file (removed on any error)."""
    fd, name = tempfile.mkstemp(prefix="bg3c-upload-", suffix=".zip")
    path = Path(name)
    size = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise ApiError(413, "zip_too_large")
                f.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


@router.post("/import-zip", response_model=JobView, status_code=202, openapi_extra=ZIP_BODY)
async def import_zip(
    request: Request, ctx: Ctx, session_label: str | None = None
) -> dict[str, Any]:
    """Import the save inside a zip (the save folder, zipped). The zip is checked at once (422
    with ``not_a_zip``, ``zip_without_save``, ``zip_many_saves``...); unpacking and import run
    in the job, whose result is the same as ``/import``'s."""
    store = campaign_or_409(ctx)
    path = await _receive(request)
    try:
        found = inspect_zip(path)
    except ZipSaveError as err:
        path.unlink(missing_ok=True)
        raise ApiError(422, err.code, **err.params) from err
    inputs = await run_in_threadpool(_extraction_inputs, ctx)
    job = import_zip_job(store, path, found, session_label, delete_zip=True, **inputs)
    ctx.jobs.add(job, describe=describe_import)
    return ctx.jobs.view(job)

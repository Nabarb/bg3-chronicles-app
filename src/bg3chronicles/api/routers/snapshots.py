"""Snapshots of the open campaign: list, metadata, import a save (from the save folder or
from a zip sent in the request body) as a background job, delete (M1-26), regenerate from the
snapshot's own copy of the save (M1-27), character portraits (M1-28)."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from bg3chronicles import inputs
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import CampaignScope, Ctx, campaign_run
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import (
    ImportRequest,
    JobView,
    SnapshotDeleted,
    SnapshotEntry,
    SnapshotFiles,
)
from bg3chronicles.api.routers.saves import find_save
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.save import PORTRAITS_DIR, PORTRAITS_INDEX
from bg3chronicles.snapshots import ImportResult, SnapshotStore
from bg3chronicles.snapshots.zipimport import ZipSaveError, import_zip_job, inspect_zip

router = APIRouter(prefix="/snapshots", tags=["snapshots"])

GUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

MAX_UPLOAD_BYTES = 2 << 30
ZIP_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
    }
}


@router.get("", response_model=list[SnapshotEntry])
def snapshots(ctx: Ctx, scope: CampaignScope) -> list[dict[str, Any]]:
    """Snapshots of the campaign, oldest save first; ``origin`` says how each came in."""
    return [e | {"origin": e.get("origin") or "import"} for e in scope.store.snapshots()]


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


@router.post("/regenerate", response_model=JobView, status_code=202)
def regenerate_all(ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Regenerate every snapshot with the current parser and lookup tables; the job's result is
    ``{"regenerated": n, "failed": [{"snapshot_id", "code"}]}``."""
    store = scope.store
    job = store.regenerate_all_job(**extraction_inputs(ctx))
    ctx.jobs.add(job, describe=lambda r: r, campaign=scope.id)
    return ctx.jobs.view(job)


@router.get("/{snapshot_id}", response_model=dict[str, Any])
def snapshot_meta(snapshot_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    store = scope.store
    require_snapshot(store, snapshot_id)
    return store.meta(snapshot_id)


@router.get("/{snapshot_id}/files", response_model=SnapshotFiles)
def snapshot_files(snapshot_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Everything the snapshot view shows: ``meta.json`` and the extraction outputs
    (``state.json``, ``state_text.json``, ``dialogs_text.json``, ``portraits.json``; null when
    missing)."""
    store = scope.store
    require_snapshot(store, snapshot_id)
    return {
        "meta": store.meta(snapshot_id),
        "state": read_output(store, snapshot_id, "state.json"),
        "texts": read_output(store, snapshot_id, "state_text.json"),
        "dialogs": read_output(store, snapshot_id, "dialogs_text.json"),
        "portraits": read_output(store, snapshot_id, PORTRAITS_INDEX),
    }


@router.get(
    "/{snapshot_id}/portraits/{template}",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}},
)
def portrait(snapshot_id: str, template: str, ctx: Ctx, scope: CampaignScope) -> Response:
    """The portrait of one character (template GUID, as in ``portraits.json``)."""
    store = scope.store
    require_snapshot(store, snapshot_id)
    path = store.path(snapshot_id) / PORTRAITS_DIR / f"{template}.webp"
    if not GUID.match(template) or not path.is_file():
        raise ApiError(404, "portrait_not_found", id=snapshot_id, template=template)
    return Response(
        path.read_bytes(), media_type="image/webp", headers={"Cache-Control": "max-age=300"}
    )


@router.get(
    "/{snapshot_id}/thumbnail",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}},
)
def snapshot_thumbnail(snapshot_id: str, ctx: Ctx, scope: CampaignScope) -> Response:
    """The save's screenshot, kept with the snapshot (1280 x 720)."""
    store = scope.store
    require_snapshot(store, snapshot_id)
    path = store.path(snapshot_id) / "thumbnail.webp"
    if not path.is_file():
        raise ApiError(404, "thumbnail_not_found", save=snapshot_id)
    return Response(
        path.read_bytes(), media_type="image/webp", headers={"Cache-Control": "max-age=300"}
    )


@router.delete("/{snapshot_id}", response_model=SnapshotDeleted)
def delete_snapshot(snapshot_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Delete a snapshot (to the recycle bin when possible). The original save is untouched and
    can be imported again."""
    store = scope.store
    require_snapshot(store, snapshot_id)
    try:
        trashed = store.delete(snapshot_id)
    except OSError as err:
        raise ApiError(
            422, "folder_not_writable", path=str(store.path(snapshot_id)), detail=repr(err)
        ) from err
    return {"snapshot_id": snapshot_id, "trashed": trashed}


@router.post("/{snapshot_id}/regenerate", response_model=JobView, status_code=202)
def regenerate(snapshot_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Extract the snapshot again from its copy of the save; the job's result is
    ``{"status": "regenerated", "snapshot_id": ...}``. 422 ``snapshot_copy_missing`` when the
    copy is gone."""
    store = scope.store
    require_snapshot(store, snapshot_id)
    lsv = store.meta(snapshot_id).get("lsv_file")
    if not lsv or not (store.path(snapshot_id) / str(lsv)).is_file():
        raise ApiError(422, "snapshot_copy_missing", id=snapshot_id)
    job = store.regenerate_job(snapshot_id, **extraction_inputs(ctx))
    ctx.jobs.add(
        job,
        describe=lambda m: {"status": "regenerated", "snapshot_id": m["snapshot_id"]},
        campaign=scope.id,
    )
    return ctx.jobs.view(job)


def extraction_inputs(ctx: AppContext) -> dict[str, Any]:
    """Game texts and lookup tables for the extraction, when the game and the cache exist."""
    return inputs.extraction_inputs(ctx.find_game(), ctx.language, ctx.lookup_root)


def describer(store: SnapshotStore) -> Callable[[ImportResult], dict[str, Any]]:
    """The job result of an import: ``status``, ``snapshot_id`` and ``other_run``, the leader and
    save time when the save is of another playthrough than the campaign's (M2-16), else null.
    Only a warning: the snapshot is imported all the same."""

    def describe(r: ImportResult) -> dict[str, Any]:
        run = campaign_run(store)
        other = bool(run and r.meta.get("run_id") and r.meta["run_id"] != run)
        warning = {"leader": r.meta.get("leader"), "save_time": r.meta.get("save_time")}
        return {
            "status": r.status,
            "snapshot_id": r.meta["snapshot_id"],
            "other_run": warning if other else None,
        }

    return describe


@router.post("/import", response_model=JobView, status_code=202)
def import_save(req: ImportRequest, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Copy a save into the campaign and extract it; the job's result is
    ``{"status": "imported" | "duplicate" | "regenerated", "snapshot_id": ...}`` (with
    ``regenerate``, a save already in the campaign regenerates its snapshot)."""
    store = scope.store
    lsv = find_save(ctx, req.save)
    job = store.import_job(
        lsv, req.session_label, regenerate=req.regenerate, **extraction_inputs(ctx)
    )
    ctx.jobs.add(job, describe=describer(store), campaign=scope.id)
    return ctx.jobs.view(job)


async def receive_zip(request: Request, limit: int | None = None) -> Path:
    """Stream the body into a private temporary file (removed on any error); 413
    ``zip_too_large`` past ``limit`` bytes (default ``MAX_UPLOAD_BYTES``)."""
    limit = MAX_UPLOAD_BYTES if limit is None else limit
    fd, name = tempfile.mkstemp(prefix="bg3c-upload-", suffix=".zip")
    path = Path(name)
    size = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise ApiError(413, "zip_too_large", max_gb=limit >> 30)
                f.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


@router.post("/import-zip", response_model=JobView, status_code=202, openapi_extra=ZIP_BODY)
async def import_zip(
    request: Request, ctx: Ctx, scope: CampaignScope, session_label: str | None = None
) -> dict[str, Any]:
    """Import the save inside a zip (the save folder, zipped). The zip is checked at once (422
    with ``not_a_zip``, ``zip_without_save``, ``zip_many_saves``...); unpacking and import run
    in the job, whose result is the same as ``/import``'s."""
    store = scope.store
    path = await receive_zip(request)
    try:
        found = inspect_zip(path)
    except ZipSaveError as err:
        path.unlink(missing_ok=True)
        raise ApiError(422, err.code, **err.params) from err
    inputs = await run_in_threadpool(extraction_inputs, ctx)
    job = import_zip_job(store, path, found, session_label, delete_zip=True, **inputs)
    ctx.jobs.add(job, describe=describer(store), campaign=scope.id)
    return ctx.jobs.view(job)

"""Markdown export to Obsidian (M1-19): preview the note of a snapshot, then write it with a copy
of its ``state.json`` under the campaign's export folder."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles.api.deps import CampaignScope, Ctx, Scope
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import ExportPreview, ExportRequest, ExportResult, ExportWrite
from bg3chronicles.export import ExportError, render_note, write_note
from bg3chronicles.i18n import Locale, normalize, system_language
from bg3chronicles.snapshots import SnapshotStore

router = APIRouter(prefix="/export", tags=["export"])

STATUS = {"snapshot_not_found": 404, "export_exists": 409}


def _fail(err: ExportError) -> ApiError:
    return ApiError(STATUS.get(err.code, 422), err.code, **err.params)


def _setup(
    ctx: Ctx, scope: Scope, lang: str | None
) -> tuple[SnapshotStore, campaign_cfg.CampaignConfig | None, Locale]:
    store = scope.store
    try:
        cfg = campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(422, err.code, **err.params) from err
    locale = normalize(lang) or normalize(ctx.config.ui_language) or system_language()
    return store, cfg, locale


def _target(root: str | None, relative: str) -> dict[str, Any]:
    path = Path(root) / relative if root else None
    return {
        "relative": relative,
        "path": str(path) if path else None,
        "exists": bool(path and path.exists()),
    }


@router.post("/preview", response_model=ExportPreview)
def preview(req: ExportRequest, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """The note as it would be written, and whether its files already exist."""
    store, cfg, locale = _setup(ctx, scope, req.lang)
    try:
        rendered = render_note(
            store,
            req.snapshot_id,
            cfg,
            locale,
            req.include_texts,
            include_portraits=req.include_portraits,
        )
    except ExportError as err:
        raise _fail(err) from err
    root = cfg.export_dir if cfg else None
    return {
        "markdown": rendered.markdown,
        "note": _target(root, rendered.note),
        "data": _target(root, rendered.data),
        "export_dir": root,
    }


@router.post("", response_model=ExportResult)
def export_markdown(req: ExportWrite, ctx: Ctx, scope: CampaignScope) -> dict[str, str]:
    """Write the note and the copy of ``state.json``; ``export_exists`` unless ``overwrite``."""
    store, cfg, locale = _setup(ctx, scope, req.lang)
    try:
        written = write_note(
            store,
            req.snapshot_id,
            cfg,
            locale,
            req.include_texts,
            overwrite=req.overwrite,
            include_portraits=req.include_portraits,
        )
    except ExportError as err:
        raise _fail(err) from err
    except OSError as err:
        root = cfg.export_dir if cfg else ""
        raise ApiError(422, "folder_not_writable", path=str(root), detail=repr(err)) from err
    return {k: str(v) for k, v in written.items()}

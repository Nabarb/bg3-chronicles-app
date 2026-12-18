"""The campaign library (M3-05, ADR-017): list, create or add, open, archive, remove and the
covers. Opening a campaign replaces the open one, which the page shows; the routes of a
campaign name it in their path (``/api/campaigns/{id}/…``, M3-06), so a switch never redirects
them. Jobs already running keep the store they started with."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import FileResponse, Response

from bg3chronicles import library
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import LibraryAdd, LibraryUpdate, LibraryView
from bg3chronicles.config import CampaignEntry

router = APIRouter(prefix="/library", tags=["library"])


def view(ctx: AppContext) -> dict[str, Any]:
    """The library, with the copies refreshed from the folders (saved if any changed)."""
    cfg = ctx.config
    before = [vars(c).copy() for c in cfg.campaigns]
    rows = []
    for entry in cfg.library():
        extra = library.refresh(entry)
        rows.append({**vars(entry), "has_cover": library.cover_path(entry) is not None, **extra})
    if [vars(c) for c in cfg.campaigns] != before:
        ctx.save_config()
    current = cfg.current
    open_id = current.id if current is not None and ctx.campaign is not None else None
    for row in rows:
        row.pop("cover", None)
    return {"current": open_id, "campaigns": rows}


def _entry(ctx: AppContext, campaign_id: str) -> CampaignEntry:
    entry = ctx.config.entry(campaign_id)
    if entry is None:
        raise ApiError(404, "campaign_not_found", campaign=campaign_id)
    return entry


def open_folder(ctx: AppContext, root: str, name: str = "", campaign_id: str | None = None) -> None:
    """Open (or create) the folder ``root`` as the open campaign, adding it to the library."""
    try:
        _, store = library.open_folder(ctx.config, Path(root), name, campaign_id)
    except library.LibraryError as err:
        raise ApiError(422, err.code, **err.params) from err
    except OSError as err:
        raise ApiError(422, "folder_not_writable", path=root, detail=repr(err)) from err
    ctx.campaign = store
    ctx.save_config()


@router.get("", response_model=LibraryView)
def get_library(ctx: Ctx) -> dict[str, Any]:
    return view(ctx)


@router.post("", response_model=LibraryView)
def add(req: LibraryAdd, ctx: Ctx) -> dict[str, Any]:
    """Create a campaign in a new folder, or add an existing one; either way it opens."""
    open_folder(ctx, req.root, req.name)
    return view(ctx)


@router.post("/{campaign_id}/open", response_model=LibraryView)
def open_campaign(campaign_id: str, ctx: Ctx) -> dict[str, Any]:
    """Switch to a campaign of the library; an archived one is restored."""
    entry = _entry(ctx, campaign_id)
    try:
        ctx.campaign = library.open_entry(ctx.config, entry)
    except library.LibraryError as err:
        raise ApiError(409, err.code, **err.params) from err
    except OSError as err:
        raise ApiError(422, "folder_not_writable", path=entry.path, detail=repr(err)) from err
    ctx.save_config()
    return view(ctx)


def _close_if_open(ctx: AppContext, entry: CampaignEntry) -> None:
    current = ctx.config.current
    if current is not None and current.id == entry.id:
        ctx.campaign = None
        ctx.config.close_campaign(entry.id)


@router.patch("/{campaign_id}", response_model=LibraryView)
def update(campaign_id: str, req: LibraryUpdate, ctx: Ctx) -> dict[str, Any]:
    """Archive or restore, turn the capture of the slot on or off (M3-03). Archiving the open
    campaign closes it; no file changes."""
    entry = _entry(ctx, campaign_id)
    if req.archived is not None:
        if req.archived:
            _close_if_open(ctx, entry)
        entry.archived = req.archived
    if req.capture is not None:
        entry.capture = req.capture
    ctx.save_config()
    return view(ctx)


@router.delete("/{campaign_id}", response_model=LibraryView)
def remove(campaign_id: str, ctx: Ctx) -> dict[str, Any]:
    """Take a campaign out of the library; its folder stays as it is."""
    entry = _entry(ctx, campaign_id)
    _close_if_open(ctx, entry)
    ctx.config.remove_campaign(entry.id)
    ctx.save_config()
    return view(ctx)


@router.get(
    "/{campaign_id}/cover",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}},
)
def get_cover(campaign_id: str, ctx: Ctx) -> FileResponse:
    path = library.cover_path(_entry(ctx, campaign_id))
    if path is None:
        raise ApiError(404, "cover_not_found", campaign=campaign_id)
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "no-cache"})

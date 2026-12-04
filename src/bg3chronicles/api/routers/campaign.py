"""Campaign: open a campaign folder (its snapshot store). Its configuration is M1-15."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import CampaignInfo, CampaignOpen
from bg3chronicles.snapshots import SnapshotStore

router = APIRouter(prefix="/campaign", tags=["campaign"])


def _info(store: SnapshotStore) -> dict[str, Any]:
    return {
        "root": str(store.root),
        "campaign_id": store.campaign_id,
        "snapshots": len(store.snapshots()),
    }


@router.get("", response_model=CampaignInfo | None)
def current(ctx: Ctx) -> dict[str, Any] | None:
    return _info(ctx.campaign) if ctx.campaign else None


@router.post("/open", response_model=CampaignInfo)
def open_campaign(req: CampaignOpen, ctx: Ctx) -> dict[str, Any]:
    """Open (or create) the campaign folder ``root``."""
    root = Path(req.root)
    if not root.is_absolute():
        raise ApiError(422, "path_not_absolute", path=req.root)
    if root.exists() and not root.is_dir():
        raise ApiError(422, "not_a_folder", path=req.root)
    try:
        ctx.campaign = SnapshotStore.open(root, req.campaign_id)
    except OSError as err:
        raise ApiError(422, "folder_not_writable", path=req.root, detail=repr(err)) from err
    ctx.config.remember_campaign(str(ctx.campaign.root))
    ctx.save_config()
    return _info(ctx.campaign)

"""Semantic diff between two snapshots of the open campaign (M1-11)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.deps import CampaignScope, Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.routers.snapshots import read_output, require_snapshot
from bg3chronicles.diff import semantic_diff

router = APIRouter(prefix="/diff", tags=["diff"])


@router.get("", response_model=dict[str, Any])
def compare(before: str, after: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """What changed from snapshot ``before`` to snapshot ``after`` (any two, in any order)."""
    store = scope.store
    require_snapshot(store, before)
    require_snapshot(store, after)
    a = read_output(store, before, "state.json")
    b = read_output(store, after, "state.json")
    for sid, state in ((before, a), (after, b)):
        if state is None:
            raise ApiError(409, "snapshot_not_extracted", id=sid)
    assert a is not None and b is not None
    return semantic_diff(
        a,
        b,
        read_output(store, after, "state_text.json"),
        read_output(store, before, "state_text.json"),
    )

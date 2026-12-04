"""Semantic diff between two snapshots of the open campaign (M1-11)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.deps import Ctx, campaign_or_409
from bg3chronicles.api.errors import ApiError
from bg3chronicles.diff import semantic_diff
from bg3chronicles.snapshots import SnapshotStore

router = APIRouter(prefix="/diff", tags=["diff"])


def _state(store: SnapshotStore, snapshot_id: str, name: str) -> dict[str, Any] | None:
    if not any(e["snapshot_id"] == snapshot_id for e in store.snapshots()):
        raise ApiError(404, "snapshot_not_found", id=snapshot_id)
    path = store.path(snapshot_id) / name
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


@router.get("", response_model=dict[str, Any])
def compare(before: str, after: str, ctx: Ctx) -> dict[str, Any]:
    """What changed from snapshot ``before`` to snapshot ``after`` (any two, in any order)."""
    store = campaign_or_409(ctx)
    a = _state(store, before, "state.json")
    b = _state(store, after, "state.json")
    for sid, state in ((before, a), (after, b)):
        if state is None:
            raise ApiError(409, "snapshot_not_extracted", id=sid)
    assert a is not None and b is not None
    return semantic_diff(a, b, _state(store, after, "state_text.json"))

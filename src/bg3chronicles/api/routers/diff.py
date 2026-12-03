"""Semantic diff between two snapshots: route reserved until M1-11."""

from __future__ import annotations

from fastapi import APIRouter

from bg3chronicles.api.errors import ApiError

router = APIRouter(prefix="/diff", tags=["diff"])


@router.get("", status_code=501)
def compare(before: str, after: str) -> None:
    raise ApiError(501, "not_implemented", feature="diff", task="M1-11")

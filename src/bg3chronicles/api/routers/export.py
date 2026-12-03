"""Markdown export to Obsidian: route reserved until M1-19."""

from __future__ import annotations

from fastapi import APIRouter

from bg3chronicles.api.errors import ApiError

router = APIRouter(prefix="/export", tags=["export"])


@router.post("", status_code=501)
def export_markdown() -> None:
    raise ApiError(501, "not_implemented", feature="export", task="M1-19")

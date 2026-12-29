"""The styles of the campaign's journal (M4-11): the app's, fixed, and the user's."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.deps import AI, CampaignScope
from bg3chronicles.api.models import (
    JournalStyle,
    JournalStyles,
    StyleChoice,
    StyleCopy,
    StyleEdit,
)
from bg3chronicles.api.routers.journal import style_error
from bg3chronicles.write import styles

router = APIRouter(tags=["journal"], dependencies=AI)


@router.get("/journal-styles", response_model=JournalStyles)
def listing(scope: CampaignScope) -> dict[str, Any]:
    root = scope.store.root
    try:
        return {
            "default": styles.default(root).id,
            "styles": [s.to_json() for s in styles.styles(root)],
        }
    except styles.StyleError as err:
        raise style_error(err) from err


@router.put("/journal-style", response_model=StyleChoice)
def choose(req: StyleChoice, scope: CampaignScope) -> dict[str, Any]:
    """The style the campaign's journal is written in, unless a run asks for another."""
    try:
        return {"style": styles.set_default(scope.store.root, req.style).id}
    except styles.StyleError as err:
        raise style_error(err) from err


@router.post("/journal-styles", response_model=JournalStyle, status_code=201)
def duplicate(req: StyleCopy, scope: CampaignScope) -> dict[str, Any]:
    try:
        return styles.duplicate(scope.store.root, req.source, req.name).to_json()
    except styles.StyleError as err:
        raise style_error(err) from err


@router.put("/journal-styles/{style_id}", response_model=JournalStyle)
def edit(style_id: str, req: StyleEdit, scope: CampaignScope) -> dict[str, Any]:
    """Change a style of the user's (409 ``style_builtin`` for the app's). Drafts already
    written keep the options they were written with."""
    try:
        new = styles.options(req.options.model_dump(by_alias=True))
        return styles.update(scope.store.root, style_id, req.name, new).to_json()
    except styles.StyleError as err:
        raise style_error(err) from err


@router.delete("/journal-styles/{style_id}", status_code=204)
def remove(style_id: str, scope: CampaignScope) -> None:
    try:
        styles.remove(scope.store.root, style_id)
    except styles.StyleError as err:
        raise style_error(err) from err

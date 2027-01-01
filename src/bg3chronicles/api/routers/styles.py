"""The styles of the journal: the app's, fixed, and the user's, the same for every campaign
(M4-11, M4-15). A campaign only remembers which one it is written in."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.deps import AI, CampaignScope, Ctx
from bg3chronicles.api.models import (
    JournalStyle,
    JournalStyles,
    StyleChoice,
    StyleDocument,
    StyleDraft,
    StyleEdit,
    StyleLibrary,
    StyleNew,
)
from bg3chronicles.api.routers.journal import style_error
from bg3chronicles.i18n import normalize
from bg3chronicles.write import editor, journal, styles

router = APIRouter(tags=["journal"], dependencies=AI)
shared = APIRouter(tags=["journal"], dependencies=AI)


@router.get("/journal-styles", response_model=JournalStyles)
def listing(ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Every style, and the one this campaign's journal is written in."""
    try:
        chosen = ctx.styles.default(scope.store.root).id
        return {"default": chosen, "styles": [s.to_json() for s in ctx.styles.all()]}
    except styles.StyleError as err:
        raise style_error(err) from err


@router.put("/journal-style", response_model=StyleChoice)
def choose(req: StyleChoice, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """The style the campaign's journal is written in, unless a run asks for another."""
    try:
        return {"style": ctx.styles.set_default(scope.store.root, req.style).id}
    except styles.StyleError as err:
        raise style_error(err) from err


@shared.get("/journal-styles", response_model=StyleLibrary)
def library(ctx: Ctx) -> dict[str, Any]:
    """Every style. Those the campaigns of the library had of their own (before M4-15) join it the
    first time; ``unread`` are the campaigns whose file could not be read."""
    unread = []
    for c in ctx.config.library():
        try:
            ctx.styles.adopt(Path(c.path))
        except (styles.StyleError, OSError):  # a file that is not ours to lose, a missing disk
            unread.append(c.name or Path(c.path).name)
    try:
        return {"styles": [s.to_json() for s in ctx.styles.all()], "unread": unread}
    except styles.StyleError as err:
        raise style_error(err) from err


@shared.post("/journal-styles", response_model=JournalStyle, status_code=201)
def create(req: StyleNew, ctx: Ctx) -> dict[str, Any]:
    """A new style: with the app's default tone and options, or a copy of ``source``."""
    language = req.language or journal.language_for(None, normalize(ctx.config.ui_language))
    try:
        return ctx.styles.create(req.name, language, req.source).to_json()
    except styles.StyleError as err:
        raise style_error(err) from err


@shared.put("/journal-styles/{style_id}", response_model=JournalStyle)
def edit(style_id: str, req: StyleEdit, ctx: Ctx) -> dict[str, Any]:
    """Change a style of the user's (409 ``style_builtin`` for the app's, 422
    ``style_text_locked`` for a part of the chronicle's prompt that is not theirs to change).
    Drafts already written keep the style as it was."""
    try:
        new = styles.options(req.options.model_dump(by_alias=True))
        texts = editor.prepare(new, req.language, req.texts)
        return ctx.styles.update(style_id, req.name, new, req.language, texts).to_json()
    except styles.StyleError as err:
        raise style_error(err) from err


@shared.delete("/journal-styles/{style_id}", status_code=204)
def remove(style_id: str, ctx: Ctx) -> None:
    try:
        ctx.styles.remove(style_id)
    except styles.StyleError as err:
        raise style_error(err) from err


@shared.post("/journal-styles/document", response_model=StyleDocument)
def document(req: StyleDraft, ctx: Ctx) -> dict[str, Any]:
    """The instructions of the two notes with these options, passage by passage, for the editor.
    Nothing is saved; ``style`` is the one being edited, to mark what is out of date."""
    try:
        own = ctx.styles.get(req.style) if req.style else None
        new = styles.options(req.options.model_dump(by_alias=True))
    except styles.StyleError as err:
        raise style_error(err) from err
    return editor.describe(new, req.language, own.texts if own else None)

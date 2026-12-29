"""The highlights of a session (M4-09): those the user kept, and those the model proposed with the
chronicle, to accept or dismiss. None of it needs the model, so it works with the AI off."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from bg3chronicles import atlas
from bg3chronicles.api.deps import CampaignScope, Scope
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import (
    Highlight,
    HighlightAccept,
    HighlightDismiss,
    HighlightEdit,
    HighlightNew,
    Highlights,
)
from bg3chronicles.api.routers.sessions import _error as session_error
from bg3chronicles.sessions import SessionError, SessionStore, highlights, intervals
from bg3chronicles.write import moments

router = APIRouter(prefix="/sessions/{session_id}/highlights", tags=["highlights"])
_STATUS = {"highlight_not_found": 404, "highlight_proposal_not_found": 404,
           "highlights_unreadable": 409}  # fmt: skip


def _error(err: highlights.HighlightError) -> ApiError:
    return ApiError(_STATUS.get(err.code, 422), err.code, **err.params)


def _store(scope: Scope, session_id: str) -> tuple[SessionStore, dict[str, Any]]:
    store = scope.sessions()
    try:
        return store, store.get(session_id)
    except SessionError as err:
        raise session_error(err) from err


@router.get("", response_model=Highlights)
def listing(session_id: str, scope: CampaignScope) -> dict[str, Any]:
    store, session = _store(scope, session_id)
    recorded = (session.get("recording") or {}).get("start_time")
    try:
        highlights.load(store, session_id)  # unreadable: said, not shown as none
        return {
            "start": recorded or intervals.iso_ms(atlas._bounds(session)[0]),
            "highlights": highlights.read(store, session_id),
            "proposals": moments.proposals(store, session_id),
        }
    except highlights.HighlightError as err:
        raise _error(err) from err


@router.post("", response_model=Highlight, status_code=201)
def add(session_id: str, req: HighlightNew, scope: CampaignScope) -> dict[str, Any]:
    """A highlight written by the user, at any instant."""
    store, _ = _store(scope, session_id)
    try:
        return highlights.add(store, session_id, title=req.title, tag=req.tag, text=req.text,
                              at=req.at)  # fmt: skip
    except highlights.HighlightError as err:
        raise _error(err) from err


@router.post("/accept", response_model=Highlight, status_code=201)
def accept(session_id: str, req: HighlightAccept, scope: CampaignScope) -> dict[str, Any]:
    """Keep a proposal, with the title, tag and text the user left it with."""
    store, _ = _store(scope, session_id)
    try:
        return moments.accept(store, session_id, req.proposal, title=req.title, tag=req.tag,
                              text=req.text)  # fmt: skip
    except highlights.HighlightError as err:
        raise _error(err) from err


@router.post("/dismiss", status_code=204)
def dismiss(session_id: str, req: HighlightDismiss, scope: CampaignScope) -> None:
    store, _ = _store(scope, session_id)
    try:
        moments.dismiss(store, session_id, req.proposal)
    except highlights.HighlightError as err:
        raise _error(err) from err


@router.put("/{highlight_id}", response_model=Highlight)
def edit(
    session_id: str, highlight_id: str, req: HighlightEdit, scope: CampaignScope
) -> dict[str, Any]:
    store, _ = _store(scope, session_id)
    try:
        return highlights.update(store, session_id, highlight_id, title=req.title, tag=req.tag,
                                 text=req.text)  # fmt: skip
    except highlights.HighlightError as err:
        raise _error(err) from err


@router.delete("/{highlight_id}", status_code=204)
def remove(session_id: str, highlight_id: str, scope: CampaignScope) -> None:
    """Remove a highlight; if it was a proposal, it can be judged again."""
    store, _ = _store(scope, session_id)
    try:
        highlights.remove(store, session_id, highlight_id)
    except highlights.HighlightError as err:
        raise _error(err) from err

"""Play sessions of the open campaign (M2-01): list, propose, create, edit, delete."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx, campaign_or_409
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import (
    Session,
    SessionCreate,
    SessionDeleted,
    SessionEntry,
    SessionProposal,
    SessionUpdate,
)
from bg3chronicles.sessions import SessionError, SessionStore

router = APIRouter(prefix="/sessions", tags=["sessions"])


def sessions_or_409(ctx: AppContext) -> SessionStore:
    return SessionStore.open(campaign_or_409(ctx))


def _error(err: SessionError) -> ApiError:
    status = 404 if err.code == "session_not_found" else 422
    return ApiError(status, err.code, **err.params)


@router.get("", response_model=list[SessionEntry])
def sessions(ctx: Ctx) -> list[dict[str, Any]]:
    """Sessions of the open campaign by number."""
    return sessions_or_409(ctx).sessions()


@router.get("/proposal", response_model=SessionProposal)
def proposal(ctx: Ctx) -> dict[str, Any]:
    """What a new session would get: next number, day and snapshots before and after."""
    return sessions_or_409(ctx).propose()


@router.post("", response_model=Session, status_code=201)
def create(req: SessionCreate, ctx: Ctx) -> dict[str, Any]:
    store = sessions_or_409(ctx)
    fields: dict[str, Any] = {
        k: v for k, v in req.model_dump(exclude_unset=True).items() if v is not None
    }
    for key in ("snapshot_before", "snapshot_after"):
        if key in req.model_fields_set:
            fields[key] = getattr(req, key)
    if "played_on" in fields:
        fields["played_on"] = fields["played_on"].isoformat()
    try:
        return store.create(**fields)
    except SessionError as err:
        raise _error(err) from err


@router.get("/{session_id}", response_model=Session)
def get(session_id: str, ctx: Ctx) -> dict[str, Any]:
    try:
        return sessions_or_409(ctx).get(session_id)
    except SessionError as err:
        raise _error(err) from err


@router.patch("/{session_id}", response_model=Session)
def update(session_id: str, req: SessionUpdate, ctx: Ctx) -> dict[str, Any]:
    changes = {k: getattr(req, k) for k in req.model_fields_set}
    if changes.get("played_on") is not None:
        changes["played_on"] = changes["played_on"].isoformat()
    for key in ("number", "played_on"):
        if key in changes and changes[key] is None:
            del changes[key]
    try:
        return sessions_or_409(ctx).update(session_id, **changes)
    except SessionError as err:
        raise _error(err) from err


@router.delete("/{session_id}", response_model=SessionDeleted)
def delete(session_id: str, ctx: Ctx) -> dict[str, Any]:
    """Delete a session (to the recycle bin when possible); its snapshots stay."""
    store = sessions_or_409(ctx)
    try:
        trashed = store.delete(session_id)
    except SessionError as err:
        raise _error(err) from err
    except OSError as err:
        raise ApiError(
            422, "folder_not_writable", path=str(store.path(session_id)), detail=repr(err)
        ) from err
    return {"session_id": session_id, "trashed": trashed}

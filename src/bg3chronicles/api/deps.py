"""Dependencies shared by the routers: the app context and the session token check."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from bg3chronicles import campaign
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.errors import ApiError
from bg3chronicles.snapshots import SnapshotStore

_bearer = HTTPBearer(auto_error=False, description="Session token generated at start-up")


def get_ctx(request: Request) -> AppContext:
    ctx: AppContext = request.app.state.ctx
    return ctx


Ctx = Annotated[AppContext, Depends(get_ctx)]


def require_token(
    ctx: Ctx,
    cred: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Every ``/api`` route needs ``Authorization: Bearer <token>``; anything else is 401."""
    if cred is None or not secrets.compare_digest(cred.credentials.encode(), ctx.token.encode()):
        raise ApiError(401, "unauthorized")


def campaign_or_409(ctx: AppContext) -> SnapshotStore:
    """The open campaign; 409 ``no_campaign`` when none is open yet."""
    if ctx.campaign is None:
        raise ApiError(409, "no_campaign")
    return ctx.campaign


def campaign_run(store: SnapshotStore | None) -> str | None:
    """The playthrough the open campaign follows (M2-16): ``run_id`` in ``campaign.toml``, else
    the first snapshot's; None without a campaign, or when neither is known. An unreadable
    ``campaign.toml`` counts as one without ``run_id``."""
    return campaign.current_run(store.root, store.snapshots()) if store else None

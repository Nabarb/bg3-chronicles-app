"""Dependencies shared by the routers: the app context and the session token check."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from bg3chronicles import campaign
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.errors import ApiError
from bg3chronicles.sessions import SessionStore
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.write import ai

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


def require_ai(ctx: Ctx) -> None:
    """For the routes that call a language model or prepare material for one: 409
    ``ai_disabled`` with the AI features off (M4-10)."""
    if not ai.enabled(ctx.config):
        raise ApiError(409, "ai_disabled")


AI = [Depends(require_ai)]


@dataclass(frozen=True)
class Scope:
    """The campaign a ``/api/campaigns/{campaign}/…`` route works in (M3-06): its library
    ``id`` and its store. It need not be the open campaign."""

    id: str
    store: SnapshotStore

    def sessions(self) -> SessionStore:
        return SessionStore.open(self.store)


def campaign_scope(campaign: str, ctx: Ctx) -> Scope:
    """The campaign named by the path: 404 ``campaign_not_found`` when the library has no such
    id, 409 ``campaign_missing`` when its folder is gone. FastAPI resolves it once per request,
    so the router's dependency and the route's parameter share it."""
    entry = ctx.config.entry(campaign)
    if entry is None:
        raise ApiError(404, "campaign_not_found", campaign=campaign)
    if not Path(entry.path).is_dir():
        raise ApiError(409, "campaign_missing", path=entry.path)
    try:
        store = ctx.store_for(entry)
    except (OSError, ValueError) as err:
        raise ApiError(409, "campaign_missing", path=entry.path, detail=repr(err)) from err
    return Scope(entry.id, store)


CampaignScope = Annotated[Scope, Depends(campaign_scope)]


def campaign_run(store: SnapshotStore | None) -> str | None:
    """The playthrough the open campaign follows (M2-16): ``run_id`` in ``campaign.toml``, else
    the first snapshot's; None without a campaign, or when neither is known. An unreadable
    ``campaign.toml`` counts as one without ``run_id``."""
    return campaign.current_run(store.root, store.snapshots()) if store else None

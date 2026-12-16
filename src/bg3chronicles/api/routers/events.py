"""The campaign's events index (M3-09, ADR-014): what happened, from every source, for the
timeline. Brought up to date when it is read."""

from __future__ import annotations

import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query

from bg3chronicles import atlas
from bg3chronicles import events as ev_mod
from bg3chronicles.api.deps import Ctx, campaign_or_409
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import Atlas, CampaignEvents, Instant, SessionLanes
from bg3chronicles.sessions import SessionError, SessionStore

router = APIRouter(prefix="/events", tags=["events"])


def _iso(when: datetime.datetime | None) -> str | None:
    if when is None:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=datetime.UTC)).isoformat()


From = Annotated[datetime.datetime | None, Query(alias="from")]
Kinds = Annotated[list[str] | None, Query()]
Salience = Annotated[int, Query(ge=1, le=3)]


@router.get("", response_model=CampaignEvents)
def events(ctx: Ctx, from_: From = None, to: datetime.datetime | None = None,
           session: str | None = None, kind: Kinds = None,
           min_salience: Salience = 2) -> dict[str, Any]:  # fmt: skip
    """Events of the campaign by time; a time without offset is UTC. ``quest_titles`` names the
    quests of the events, from the newest snapshot, when the save had them."""
    store = SessionStore.open(campaign_or_409(ctx))
    found = ev_mod.query(ev_mod.index(store), _iso(from_), _iso(to), session, kind, min_salience)
    titles = ev_mod.quest_titles(store)
    quests = sorted({e["data"]["quest"] for e in found if e["data"].get("quest")})
    return {"events": found, "quest_titles": {q: titles[q] for q in quests if titles.get(q)}}


@router.get("/timeline", response_model=Atlas)
def timeline(ctx: Ctx) -> dict[str, Any]:
    """The campaign timeline (M3-12): sessions, saves and the events of salience 2 and 3, each
    with ``game_s``, game seconds estimated from the saves for the game-time axis."""
    return atlas.view(SessionStore.open(campaign_or_409(ctx)))


@router.get("/sessions/{session_id}", response_model=SessionLanes)
def session_lanes(session_id: str, ctx: Ctx) -> dict[str, Any]:
    """One session for the session lanes (M3-13): transcript lines, saves, the index's events
    and the minor ones (salience 1) read from the session's sources; seconds from its start."""
    store = SessionStore.open(campaign_or_409(ctx))
    try:
        return atlas.lanes(store, session_id)
    except SessionError as err:
        raise ApiError(404, err.code, **err.params) from err


@router.get("/sessions/{session_id}/instant", response_model=Instant)
def session_instant(session_id: str, ctx: Ctx, t: Annotated[float, Query()]) -> dict[str, Any]:
    """One instant of a session (M3-14), ``t`` seconds from its start: the nearest snapshot,
    what changed since the one before it, the events and the transcript around it."""
    store = SessionStore.open(campaign_or_409(ctx))
    try:
        return atlas.instant(store, session_id, t)
    except SessionError as err:
        raise ApiError(404, err.code, **err.params) from err


@router.post("/rebuild", response_model=CampaignEvents)
def rebuild(ctx: Ctx) -> dict[str, Any]:
    """Drop the index and its cache and build them again from the sources."""
    store = SessionStore.open(campaign_or_409(ctx))
    return {"events": ev_mod.rebuild(store), "quest_titles": {}}

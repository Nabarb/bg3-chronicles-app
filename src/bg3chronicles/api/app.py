"""The local API (ADR-002): FastAPI on loopback, one router per area, every ``/api`` route
behind the session token (``/media`` takes a signed address that ``/api`` hands out). What
belongs to a campaign is under ``/api/campaigns/{campaign}`` (M3-06), by its library id. The built
Svelte page is served from ``/`` without a token: the token reaches it in the URL fragment, which
the browser never sends to a server."""

from __future__ import annotations

import sys
from typing import Any

from fastapi import APIRouter, Depends, FastAPI
from fastapi.staticfiles import StaticFiles

from bg3chronicles import __version__
from bg3chronicles.api import errors
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx, campaign_scope, require_token
from bg3chronicles.api.models import ErrorBody, Health, PageReport
from bg3chronicles.api.routers import (
    campaign,
    capture,
    diff,
    events,
    export,
    highlights,
    jobs,
    journal,
    library,
    live,
    llm,
    logger_health,
    logger_install,
    media,
    playthroughs,
    saves,
    sessions,
    setup,
    snapshots,
    styles,
    transcription,
)

system = APIRouter(tags=["system"])


@system.get("/health", response_model=Health)
def health() -> dict[str, Any]:
    return {"status": "ok", "version": __version__, "frozen": bool(getattr(sys, "frozen", False))}


@system.post("/page-ready", status_code=204)
def page_ready(report: PageReport, ctx: Ctx) -> None:
    """The page calls this once it has loaded and reached the API (used by ``--selftest``)."""
    if ctx.on_page_ready is not None:
        ctx.on_page_ready(report.checks)


def create_app(ctx: AppContext) -> FastAPI:
    app = FastAPI(
        title="BG3 Chronicles",
        version=__version__,
        docs_url="/api/docs" if ctx.dev else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if ctx.dev else None,
        responses={401: {"model": ErrorBody}, 422: {"model": ErrorBody}},
    )
    app.state.ctx = ctx
    errors.install(app)
    api = APIRouter(prefix="/api", dependencies=[Depends(require_token)])
    for r in (
        system,
        setup.router,
        library.router,
        campaign.router,
        saves.router,
        transcription.router,
        llm.router,
        jobs.router,
        capture.router,
        logger_health.router,
        logger_install.router,
        playthroughs.router,
        styles.shared,
    ):
        api.include_router(r)
    # what belongs to one campaign of the library, named in the path (M3-06): it need not be
    # the open one, so a request or a job started in one campaign never lands in another
    scoped = APIRouter(prefix="/campaigns/{campaign}", dependencies=[Depends(campaign_scope)])
    for r in (
        campaign.scoped,
        saves.scoped,
        snapshots.router,
        sessions.router,
        journal.router,
        highlights.router,
        styles.router,
        diff.router,
        events.router,
        live.router,
        export.router,
    ):
        scoped.include_router(r)
    api.include_router(scoped)
    app.include_router(api)
    app.include_router(media.router)  # signed addresses, no token header (M2-06)
    if ctx.web_dir is not None and (ctx.web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=ctx.web_dir, html=True), name="web")
    return app

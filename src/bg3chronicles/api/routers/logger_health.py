"""Whether the logger records while the game runs (M4-04), for the notice shown on every page."""

from __future__ import annotations

import datetime
from typing import Any

from fastapi import APIRouter

from bg3chronicles import health as health_mod
from bg3chronicles import logger_install
from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.models import LoggerHealth
from bg3chronicles.sessions import intervals
from bg3chronicles.sessions.chronicle import KNOWN_VERSIONS

router = APIRouter(prefix="/logger", tags=["logger"])


@router.get("/health", response_model=LoggerHealth)
def health(ctx: Ctx) -> dict[str, Any]:
    """What keeps the logger from recording while the game runs; ``problem`` is null when all is
    well, when the game is not running, and when the user turned the notice off."""
    watch = ctx.config.logger_watch
    since = ctx.game_since() if watch else None
    h = health_mod.check(
        ctx.chronicle_root(),
        since,
        ctx.live.following() if ctx.live else None,
        ctx.capture.unannounced if ctx.capture else None,
    )
    return {
        "watch": watch,
        "game_running": h.game_running,
        "problem": h.problem,
        "since": intervals.iso_ms(datetime.datetime.fromtimestamp(h.since, datetime.UTC))
        if h.since
        else None,
        "version": h.version,
        "latest": KNOWN_VERSIONS[-1],
        "log": h.log,
        "bootstrap": logger_install.bootstrap_line(),
    }

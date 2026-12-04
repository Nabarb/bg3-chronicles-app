"""Setup: what was found on this PC (game, saves, lookup cache) and the lookup build job.

The first-run wizard (M1-14) and the persistent configuration build on these endpoints.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import JobView, LookupRequest, SetupStatus
from bg3chronicles.lookup import build_job, cache_status, languages

router = APIRouter(prefix="/setup", tags=["setup"])


@router.get("/status", response_model=SetupStatus)
def status(ctx: Ctx) -> dict[str, Any]:
    game = ctx.find_game()
    saves = ctx.savegames()
    out: dict[str, Any] = {
        "game": None,
        "savegames_dir": str(saves) if saves else None,
        "lookup": None,
    }
    if game is not None:
        out["game"] = {
            "root": str(game.root),
            "source": game.source,
            "version": game.version,
            "languages": languages(game),
        }
        if game.version:
            out["lookup"] = {
                "root": str(ctx.lookup_root),
                "language": ctx.language,
                "status": cache_status(ctx.lookup_root, game.version, ctx.language),
            }
    return out


@router.post("/lookup", response_model=JobView, status_code=202)
def build_lookup(ctx: Ctx, req: LookupRequest | None = None) -> dict[str, Any]:
    """Build the lookup tables for the game's version in the background."""
    game = ctx.find_game()
    if game is None:
        raise ApiError(409, "game_not_found")
    language = (req.language if req else None) or ctx.language
    if language not in languages(game):
        raise ApiError(422, "language_not_available", language=language)
    job = build_job(game, language, ctx.lookup_root)
    ctx.jobs.add(job, describe=lambda p: {"path": str(Path(p))})
    return ctx.jobs.view(job)

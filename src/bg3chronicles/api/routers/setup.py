"""Setup: what was found on this PC (game, saves, lookup cache), the global configuration and
the lookup build job. The first-run wizard (M1-14) and Settings use these endpoints.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import ConfigUpdate, JobView, LookupRequest, McpSetup, SetupStatus
from bg3chronicles.gamepaths import is_game_dir
from bg3chronicles.i18n import system_language
from bg3chronicles.lookup import build_job, cache_status, languages
from bg3chronicles.write import ai

router = APIRouter(prefix="/setup", tags=["setup"])


@router.get("/status", response_model=SetupStatus)
def status(ctx: Ctx) -> dict[str, Any]:
    game = ctx.find_game()
    detected = ctx.locate_game(None)
    saves = ctx.savegames()
    cfg = ctx.config
    out: dict[str, Any] = {
        "game": None,
        "detected_game": str(detected.root) if detected else None,
        "savegames_dir": str(saves) if saves else None,
        "lookup": None,
        "setup_done": cfg.setup_done,
        "ui_language": cfg.ui_language,
        "system_language": system_language(),
        "game_path": cfg.game_path,
        "game_language": ctx.language,
        "campaign": cfg.campaign,
        "ai_enabled": ai.enabled(cfg),
        "mcp_enabled": cfg.mcp_enabled,
        "logger_watch": cfg.logger_watch,
        "logger_manual": cfg.logger_manual,
        "compare_sync": cfg.compare_sync,
        "theme": cfg.theme,
        "saves_layout": cfg.saves_layout or "grid",
        "recording_consent": cfg.recording_consent,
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


@router.put("/config", response_model=SetupStatus)
def update_config(req: ConfigUpdate, ctx: Ctx) -> dict[str, Any]:
    """Change the global configuration and save it; only the fields sent are touched. The AI
    features cannot be turned off while a journal is being written (409 ``ai_busy``)."""
    cfg = ctx.config
    sent = req.model_fields_set
    if req.ai_enabled is False and any(
        j.kind == "journal" and j.finished is None for j in ctx.jobs.all()
    ):
        raise ApiError(409, "ai_busy")
    if "game_path" in sent:
        if req.game_path and not is_game_dir(Path(req.game_path)):
            raise ApiError(422, "not_a_game_folder", path=req.game_path)
        cfg.game_path = req.game_path or None
    if "game_language" in sent:
        game = ctx.find_game()
        if req.game_language and (game is None or req.game_language not in languages(game)):
            raise ApiError(422, "language_not_available", language=req.game_language)
        cfg.game_language = req.game_language or None
    if "ui_language" in sent:
        cfg.ui_language = req.ui_language
    if "ai_enabled" in sent:
        cfg.ai_enabled = req.ai_enabled
    if "mcp_enabled" in sent:
        if req.mcp_enabled and not ai.enabled(cfg):
            raise ApiError(409, "ai_disabled")
        cfg.mcp_enabled = req.mcp_enabled is True
    if "logger_watch" in sent:
        cfg.logger_watch = req.logger_watch is not False
    if "logger_manual" in sent:
        cfg.logger_manual = req.logger_manual is True
    if "compare_sync" in sent:
        cfg.compare_sync = req.compare_sync is not False
    if "theme" in sent:
        cfg.theme = req.theme
    if "saves_layout" in sent:
        cfg.saves_layout = "list" if req.saves_layout == "list" else None
    if "recording_consent" in sent:
        cfg.recording_consent = req.recording_consent is True
    ctx.save_config()
    return status(ctx)


@router.get("/mcp", response_model=McpSetup)
def mcp_setup() -> dict[str, Any]:
    """What to give an AI client so that it starts the MCP server (M4-13)."""
    from bg3chronicles.mcp_server import command  # the SDK is slow to import

    program, *args = command()
    server = {"mcpServers": {"bg3-chronicles": {"command": program, "args": args}}}
    add = ["claude", "mcp", "add", "--scope", "user", "bg3-chronicles", "--", program, *args]
    return {
        "command": program,
        "args": args,
        "config": json.dumps(server, indent=2, ensure_ascii=False),
        "claude_code": subprocess.list2cmdline(add),
    }


@router.post("/complete", response_model=SetupStatus)
def complete(ctx: Ctx) -> dict[str, Any]:
    """End the wizard: next start goes straight to the app."""
    ctx.config.setup_done = True
    ctx.save_config()
    return status(ctx)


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

"""The logger's install assistant (M4-05): what is in place and the two writes the user can ask
for, each with its own click. Everything about files is in :mod:`bg3chronicles.logger_install`."""

from __future__ import annotations

import dataclasses
import os
import sys
from typing import Any

from fastapi import APIRouter

from bg3chronicles import logger_install as core
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import LoggerFolder, LoggerSetup, LoggerWritten

router = APIRouter(prefix="/logger", tags=["logger"])


def _running(ctx: AppContext) -> bool:
    return ctx.game_since() is not None


def _view(ctx: AppContext) -> dict[str, Any]:
    found = core.status(ctx.find_game(), ctx.chronicle_root(), _running(ctx))
    return {**dataclasses.asdict(found), "ready": found.ready}


def _done(ctx: AppContext, written: core.Written) -> dict[str, Any]:
    return {
        "changed": written.changed,
        "path": str(written.path),
        "backup": str(written.backup) if written.backup else None,
        "setup": _view(ctx),
    }


@router.get("/setup", response_model=LoggerSetup)
def setup(ctx: Ctx) -> dict[str, Any]:
    """Game, Script Extender, script and console: what is there. Only reads."""
    return _view(ctx)


@router.post("/setup/open", status_code=204)
def open_folder(req: LoggerFolder, ctx: Ctx) -> None:
    """Show one of the logger's folders in Explorer, for who copies the files by hand."""
    try:
        folder = core.folder(req.what, ctx.find_game(), ctx.chronicle_root())
    except core.LoggerInstallError as err:
        raise ApiError(409, err.code, **err.params) from err
    if sys.platform == "win32":  # pragma: no cover - opens a window
        os.startfile(folder)


@router.post("/setup/script", response_model=LoggerWritten)
def install_script(ctx: Ctx) -> dict[str, Any]:
    """Install the app's ``Chronicle.lua``, or replace the one there (kept as a backup). 409
    ``logger_game_running``, ``logger_no_folder`` or ``logger_write_failed``."""
    try:
        return _done(ctx, core.install_script(ctx.chronicle_root(), _running(ctx)))
    except core.LoggerInstallError as err:
        raise ApiError(409, err.code, **err.params) from err


@router.post("/setup/console", response_model=LoggerWritten)
def enable_console(ctx: Ctx) -> dict[str, Any]:
    """Turn the Script Extender console on in its settings, the others kept. 409 also with
    ``game_not_found`` and ``logger_settings_broken``."""
    try:
        return _done(ctx, core.enable_console(ctx.find_game(), _running(ctx)))
    except core.LoggerInstallError as err:
        raise ApiError(409, err.code, **err.params) from err

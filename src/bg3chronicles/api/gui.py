"""The desktop window: Uvicorn on ``127.0.0.1`` (random port) in a thread, pywebview on top.

``dev=True`` uses port 8765 and opens the Vite dev server (``frontend/``, ``npm run dev``),
which proxies ``/api`` here. ``selftest=<report.json>`` waits for the page to report back,
checks that a request without the token gets 401, writes the report and closes the window:
the packaged app and the installer are verified this way in CI.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import bg3chronicles
from bg3chronicles import config, library
from bg3chronicles.api.app import create_app
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.routers import capture, live
from bg3chronicles.lookup import cache
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.transcribe import runtime

DEV_PORT = 8765
VITE_URL = "http://localhost:5173"
SELFTEST_TIMEOUT_S = 90.0


def web_dir() -> Path:
    """The built page: ``bg3chronicles/web`` next to the package (also when frozen)."""
    return Path(bg3chronicles.__file__).resolve().parent / "web"


def icon_path() -> Path:
    """The window icon (also the executable's and the installer's, see packaging/build.py)."""
    return Path(bg3chronicles.__file__).resolve().parent / "assets" / "bg3chronicles.ico"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def status_without_token(base: str) -> int:
    try:
        with urllib.request.urlopen(f"{base}/api/health", timeout=10) as r:
            return int(r.status)
    except urllib.error.HTTPError as err:
        return int(err.code)


def config_path(env: Mapping[str, str] = os.environ) -> Path:
    """``BG3C_CONFIG`` if set (tests, a second profile), else ``config.default_path``."""
    override = env.get("BG3C_CONFIG")
    return Path(override) if override else config.default_path(env)


def make_context(token: str, path: Path, **kw: Any) -> AppContext:
    """The context of a real run: configuration from ``path`` (rewritten once if it is in an
    older schema), last campaign reopened if its folder is there."""
    ctx = AppContext(token=token, config=config.load(path), config_path=path, **kw)
    last = ctx.config.current
    if last is not None and Path(last.path).is_dir():
        try:
            ctx.campaign = SnapshotStore.open(Path(last.path))
        except (OSError, ValueError):
            ctx.campaign = None
    if config.needs_upgrade(path):
        for entry in ctx.config.campaigns:  # names, playthroughs and covers of the old list
            library.refresh(entry)
        ctx.save_config()
    return ctx


class WindowApi:
    """Functions the page calls through ``window.pywebview.api`` (native dialogs)."""

    def __init__(self) -> None:
        self._window: Any = None  # private: pywebview would expose and walk a public one

    def attach(self, window: Any) -> None:
        self._window = window

    def pick_folder(self, start: str | None = None) -> str | None:
        import webview

        if self._window is None:
            return None
        chosen = self._window.create_file_dialog(
            webview.FileDialog.FOLDER, directory=start if start and Path(start).is_dir() else ""
        )
        return str(chosen[0]) if chosen else None


def run(dev: bool = False, selftest: str | None = None) -> int:
    import uvicorn
    import webview

    t0 = time.perf_counter()
    token = secrets.token_urlsafe(32)
    report: dict[str, Any] = {"version": bg3chronicles.__version__}
    page_ready = threading.Event()

    def on_page_ready(checks: dict[str, Any]) -> None:
        report["page"] = checks
        report["page_ready_s"] = round(time.perf_counter() - t0, 3)
        page_ready.set()

    ctx = make_context(token, config_path(), web_dir=None if dev else web_dir(), dev=dev,
                       on_page_ready=on_page_ready)  # fmt: skip
    ctx.capture = capture.start(ctx)  # the Honour Mode slot, while the app is open (M3-03)
    ctx.live = live.start(ctx)  # the Chronicle log the game is writing (M4-02)
    cache.clean(ctx.lookup_root)
    runtime.cleanup(ctx.data_root)  # old engine versions, a removal to finish (ADR-013)
    port = DEV_PORT if dev else free_port()
    # log_config=None: a windowed build has no sys.stdout and uvicorn's logging would crash.
    server = uvicorn.Server(
        uvicorn.Config(create_app(ctx), host="127.0.0.1", port=port, log_config=None)
    )
    threading.Thread(target=server.run, name="uvicorn", daemon=True).start()
    while not server.started:
        time.sleep(0.01)
    base = f"http://127.0.0.1:{port}"
    report["server_ready_s"] = round(time.perf_counter() - t0, 3)

    page = VITE_URL if dev else base
    query = "?selftest=1" if selftest else ""
    api = WindowApi()
    window = webview.create_window("BG3 Chronicles", f"{page}/{query}#{token}", width=1280,
                                   height=860, min_size=(900, 600), js_api=api)  # fmt: skip
    api.attach(window)

    def watcher() -> None:
        ok = page_ready.wait(SELFTEST_TIMEOUT_S)
        report["timed_out"] = not ok
        report["unauthorized_status"] = status_without_token(base)
        report["frozen"] = bool(getattr(sys, "frozen", False))
        from bg3chronicles.transcribe.engine import self_check

        report["engine"] = self_check(ctx.data_root)
        assert selftest is not None
        Path(selftest).write_text(json.dumps(report, indent=2), encoding="utf-8")
        if window is not None:
            window.destroy()

    icon = icon_path()
    webview.start(watcher if selftest else None, icon=str(icon) if icon.is_file() else None)
    server.should_exit = True
    return 0

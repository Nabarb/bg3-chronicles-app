"""The desktop window: Uvicorn on ``127.0.0.1`` (random port) in a thread, pywebview on top.

``dev=True`` uses port 8765 and opens the Vite dev server (``frontend/``, ``npm run dev``),
which proxies ``/api`` here. ``selftest=<report.json>`` waits for the page to report back,
checks that a request without the token gets 401, writes the report and closes the window:
the packaged app and the installer are verified this way in CI.
"""

from __future__ import annotations

import json
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import bg3chronicles
from bg3chronicles.api.app import create_app
from bg3chronicles.api.context import AppContext
from bg3chronicles.lookup import cache

DEV_PORT = 8765
VITE_URL = "http://localhost:5173"
SELFTEST_TIMEOUT_S = 90.0


def web_dir() -> Path:
    """The built page: ``bg3chronicles/web`` next to the package (also when frozen)."""
    return Path(bg3chronicles.__file__).resolve().parent / "web"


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

    ctx = AppContext(token=token, web_dir=None if dev else web_dir(), dev=dev,
                     on_page_ready=on_page_ready)  # fmt: skip
    cache.clean(ctx.lookup_root)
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
    window = webview.create_window("BG3 Chronicles", f"{page}/{query}#{token}", width=1280,
                                   height=860, min_size=(900, 600))  # fmt: skip

    def watcher() -> None:
        ok = page_ready.wait(SELFTEST_TIMEOUT_S)
        report["timed_out"] = not ok
        report["unauthorized_status"] = status_without_token(base)
        report["frozen"] = bool(getattr(sys, "frozen", False))
        assert selftest is not None
        Path(selftest).write_text(json.dumps(report, indent=2), encoding="utf-8")
        if window is not None:
            window.destroy()

    webview.start(watcher if selftest else None)
    server.should_exit = True
    return 0

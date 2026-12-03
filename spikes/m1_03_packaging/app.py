"""M1-03 packaging spike: pywebview window + FastAPI on loopback + zstd/lz4 wheels.

Throwaway code (ADR-002, ADR-004). Run unfrozen with ``uv run python spikes/m1_03_packaging/app.py``
or frozen via ``build.py``. ``--selftest <report.json>`` makes the page report its checks back
to the server, writes them to the report file and closes the window.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

T0 = time.perf_counter()

import lz4.block  # noqa: E402
import uvicorn  # noqa: E402
import webview  # noqa: E402
import zstandard  # noqa: E402
from fastapi import FastAPI, Header, HTTPException  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

T_IMPORTS = time.perf_counter()

PAYLOAD_SHA256 = "a1234a25ee7475d553285cb93823b175a3a35a19f23a5914b43fec03ef6375fb"
PAYLOAD_SIZE = 3712
ZSTD_BLOCK = (
    "KLUv/WCADR0CAKQDQkczIENocm9uaWNsZXMgcGFja2FnaW5nIHNwaWtlOiB6c3RkIGFuZCBsejQgZnJvbSB3aGVlbHMu"
    "IAEAOuTuKyg="
)
LZ4_BLOCK = (
    "/ytCRzMgQ2hyb25pY2xlcyBwYWNrYWdpbmcgc3Bpa2U6IHpzdGQgYW5kIGx6NCBmcm9tIHdoZWVscy4gOgD/////////"
    "/////////zxQZWxzLiA="
)

TOKEN = secrets.token_urlsafe(32)
STATE: dict[str, Any] = {"imports_s": T_IMPORTS - T0}


def resource_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else Path(__file__).parent


def check_token(authorization: str | None) -> None:
    if authorization != f"Bearer {TOKEN}":
        raise HTTPException(status_code=401)


app = FastAPI()


@app.get("/api/health")
def health(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    check_token(authorization)
    STATE.setdefault("first_health_s", time.perf_counter() - T0)
    return {"status": "ok", "frozen": bool(getattr(sys, "frozen", False))}


@app.get("/api/spike/decompress")
def decompress(authorization: str | None = Header(default=None)) -> dict[str, bool]:
    check_token(authorization)
    z = zstandard.ZstdDecompressor().decompress(base64.b64decode(ZSTD_BLOCK), PAYLOAD_SIZE)
    lz = lz4.block.decompress(base64.b64decode(LZ4_BLOCK), uncompressed_size=PAYLOAD_SIZE)
    return {
        "zstd": hashlib.sha256(z).hexdigest() == PAYLOAD_SHA256,
        "lz4": hashlib.sha256(lz).hexdigest() == PAYLOAD_SHA256,
    }


@app.post("/api/spike/report")
def report(body: dict[str, Any], authorization: str | None = Header(default=None)) -> None:
    check_token(authorization)
    STATE["page"] = body
    STATE["report_s"] = time.perf_counter() - T0
    done.set()


done = threading.Event()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main() -> None:
    selftest = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "--selftest" else None
    app.mount("/", StaticFiles(directory=resource_dir() / "web", html=True), name="web")
    port = free_port()
    # log_config=None: in a windowed (no console) build sys.stdout is None and uvicorn's
    # default logging config would crash.
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.01)
    STATE["server_ready_s"] = time.perf_counter() - T0

    window = webview.create_window("BG3 Chronicles spike", f"http://127.0.0.1:{port}/#{TOKEN}")

    def watcher() -> None:
        ok = done.wait(timeout=60)
        STATE["timed_out"] = not ok
        if selftest:
            Path(selftest).write_text(json.dumps(STATE, indent=2), encoding="utf-8")
            window.destroy()

    webview.start(watcher)
    server.should_exit = True


if __name__ == "__main__":
    main()

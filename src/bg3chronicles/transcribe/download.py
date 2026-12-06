"""Downloads of pinned files (M2-03, ADR-012): Whisper models and the cuBLAS wheel.

Every file has a known size and SHA-256. It is written to ``<name>.part`` and renamed only once
the hash matches; an interrupted download resumes from the ``.part`` with an HTTP range request.
The network is used only here, and only when the user starts a transcription or a download.
"""

from __future__ import annotations

import hashlib
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from bg3chronicles.jobs import CancelToken

_CHUNK = 1 << 20
_TIMEOUT = 30
USER_AGENT = "BG3Chronicles"

Opener = Callable[[urllib.request.Request], IO[bytes]]
Tick = Callable[[int], None]  # bytes written since the last call


class DownloadError(OSError):
    """A download that failed; ``code`` and ``params`` as in the API (``download_failed``,
    ``download_corrupt``)."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


@dataclass(frozen=True)
class Pinned:
    url: str
    size: int
    sha256: str


def _open(request: urllib.request.Request) -> IO[bytes]:  # pragma: no cover - network
    response: IO[bytes] = urllib.request.urlopen(request, timeout=_TIMEOUT)
    return response


def _hash_file(path: Path, h: Any, token: CancelToken) -> int:
    done = 0
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            token.check()
            h.update(chunk)
            done += len(chunk)
    return done


def fetch(
    item: Pinned,
    dest: Path,
    tick: Tick,
    token: CancelToken,
    opener: Opener | None = None,
) -> Path:
    """Download ``item`` to ``dest`` (kept if already complete); ``tick`` gets the bytes as they
    arrive, including those of a resumed ``.part``."""
    if dest.is_file() and dest.stat().st_size == item.size:
        tick(item.size)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    h = hashlib.sha256()
    have = _hash_file(part, h, token) if part.is_file() else 0
    if have > item.size:
        part.unlink()
        h, have = hashlib.sha256(), 0
    tick(have)
    if have < item.size:
        headers = {"User-Agent": USER_AGENT}
        if have:
            headers["Range"] = f"bytes={have}-"
        request = urllib.request.Request(item.url, headers=headers)
        try:
            with (opener or _open)(request) as response:
                status = getattr(response, "status", 200)
                if have and status != 206:  # the server ignored the range: start over
                    tick(-have)
                    h, have = hashlib.sha256(), 0
                with part.open("ab" if have else "wb") as out:
                    while chunk := response.read(_CHUNK):
                        token.check()
                        out.write(chunk)
                        h.update(chunk)
                        have += len(chunk)
                        tick(len(chunk))
                        if have > item.size:
                            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
            raise DownloadError("download_failed", url=item.url, detail=str(err)) from err
    if have != item.size or h.hexdigest() != item.sha256:
        part.unlink(missing_ok=True)
        raise DownloadError("download_corrupt", url=item.url)
    os.replace(part, dest)
    return dest

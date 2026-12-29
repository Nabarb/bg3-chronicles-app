"""Write a file of the campaign as a whole: a reader sees the old text or the new one.

Two requests can rebuild the same index at once. Each writer has its own temporary file, and the
last one wins (both wrote the same thing). On Windows a file cannot be replaced while someone
reads it: these files are read in a moment, so the replacement is tried again for a while.

:func:`lock` is for what a whole write does not cover, reading a file to write it changed, when two
programs do it: the app and the MCP server it was started with (M4-13).
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

PATIENCE_S = 2.0
LOCK_S = 10.0


def write_text(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def replace(src: Path, dst: Path) -> None:
    """``os.replace``, waiting up to :data:`PATIENCE_S` for whoever has ``dst`` open."""
    end = time.monotonic() + PATIENCE_S
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.02)


def _hold(fd: int) -> None:
    """Take the lock of an open file or raise ``OSError``; closing the file releases it, also
    when the program dies."""
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:  # pragma: no cover - the app runs on Windows
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def lock(path: Path) -> Iterator[None]:
    """Be the only one, among threads and programs, between here and the end of the block;
    ``path`` is an empty file kept for this. Not reentrant. ``TimeoutError`` after
    :data:`LOCK_S`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + LOCK_S
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        while True:
            try:
                _hold(fd)
                break
            except OSError:
                if time.monotonic() >= end:
                    raise TimeoutError(f"locked: {path}") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(fd)

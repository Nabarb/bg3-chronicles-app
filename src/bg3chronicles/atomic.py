"""Write a file of the campaign as a whole: a reader sees the old text or the new one.

Two requests can rebuild the same index at once. Each writer has its own temporary file, and the
last one wins (both wrote the same thing). On Windows a file cannot be replaced while someone
reads it: these files are read in a moment, so the replacement is tried again for a while.
"""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

PATIENCE_S = 2.0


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

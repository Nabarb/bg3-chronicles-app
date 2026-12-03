"""Lookup tables cached per game version and language (ADR-005).

Layout: ``<root>/<game version>/<language>/`` with the tables of :func:`build_lookup` and a
``_cache.json`` written last, so a folder without it is never used. A build writes into a
temporary sibling folder and renames it at the end: cancelling or crashing leaves the previous
cache, if any, untouched.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from bg3chronicles.formats.lspk import Package
from bg3chronicles.gamepaths import GameInstall
from bg3chronicles.jobs import CancelToken, Job, ProgressFn, no_progress
from bg3chronicles.lookup.build import ALL_PHASES, build_lookup
from bg3chronicles.schemas import LOOKUP_CACHE_SCHEMA_VERSION

MARKER = "_cache.json"
_NOT_LANGUAGES = ("Voice", "VoiceMeta")
Status = Literal["ready", "missing", "outdated"]


def default_root(env: Mapping[str, str] = os.environ) -> Path:
    """``%LOCALAPPDATA%\\BG3Chronicles\\lookup`` (or ``~/.cache/...`` outside Windows)."""
    base = env.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".cache") / "BG3Chronicles" / "lookup"


def _safe(part: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in part) or "_"


def cache_dir(root: Path, version: str, language: str) -> Path:
    return root / _safe(version) / _safe(language)


def languages(game: GameInstall) -> list[str]:
    """Languages available in ``Data/Localization``: the ``.pak`` files holding a ``.loca``."""
    out = []
    for pak in sorted(game.localization.glob("*.pak")):
        if "_" in pak.stem or pak.stem in _NOT_LANGUAGES:
            continue
        try:
            with Package(pak) as pkg:
                if any(e.name.lower().endswith(".loca") for e in pkg.entries):
                    out.append(pak.stem)
        except (OSError, ValueError):
            continue
    return out


def is_ready(folder: Path) -> bool:
    return (folder / MARKER).is_file()


def status(root: Path, version: str, language: str) -> Status:
    """``ready``: tables for this version; ``outdated``: only for other versions (the game was
    updated, the GUI proposes a rebuild); ``missing``: nothing for this language."""
    if is_ready(cache_dir(root, version, language)):
        return "ready"
    if root.is_dir() and any(is_ready(v / _safe(language)) for v in root.iterdir() if v.is_dir()):
        return "outdated"
    return "missing"


def build_cache(
    game: GameInstall,
    language: str,
    root: Path | None = None,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
) -> Path:
    """Build every table for ``game``'s version and ``language``; return the cache folder."""
    root = root or default_root()
    version = game.version or "unknown"
    final = cache_dir(root, version, language)
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.parent / f".building-{_safe(language)}-{uuid.uuid4().hex[:8]}"
    try:
        build_lookup(
            game.data,
            game.localization / f"{language}.pak",
            tmp,
            ALL_PHASES,
            progress=progress,
            cancel=cancel,
        )
        marker = {
            "schema_version": LOOKUP_CACHE_SCHEMA_VERSION,
            "game_version": version,
            "language": language,
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        (tmp / MARKER).write_text(json.dumps(marker, indent=1), encoding="utf-8")
        _replace_dir(tmp, final)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return final


def _replace_dir(src: Path, dst: Path) -> None:
    """Move ``src`` to ``dst``; an existing ``dst`` is moved aside first and removed after."""
    old = None
    if dst.exists():
        old = dst.with_name(f".old-{dst.name}-{uuid.uuid4().hex[:8]}")
        os.replace(dst, old)
    try:
        os.replace(src, dst)
    except OSError:
        if old is not None:
            os.replace(old, dst)
        raise
    if old is not None:
        shutil.rmtree(old, ignore_errors=True)


def build_job(game: GameInstall, language: str, root: Path | None = None) -> Job[Path]:
    """A job that builds the cache (start it with ``.start()``)."""
    return Job(
        "lookup",
        lambda report, token: build_cache(game, language, root, progress=report, cancel=token),
    )


def clean(root: Path) -> None:
    """Remove folders left by builds that were killed before their own cleanup ran."""
    if not root.is_dir():
        return
    for version in root.iterdir():
        if version.is_dir():
            for d in version.iterdir():
                if d.name.startswith((".building-", ".old-")):
                    shutil.rmtree(d, ignore_errors=True)

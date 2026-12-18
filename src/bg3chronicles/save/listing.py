"""List saves cheaply: only ``SaveInfo.json`` and ``meta.lsf`` are read from each package
(a few KB), never ``Globals.lsf`` or the story. Saves are opened read-only.
"""

from __future__ import annotations

import datetime
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bg3chronicles.fileshare import open_shared
from bg3chronicles.formats.lsf import read_lsf
from bg3chronicles.formats.lspk import Package

HONOUR_RULESET = "RulesetHonour"
HONOUR_SAVE_TYPE = 3


@dataclass(frozen=True)
class SaveSummary:
    """What the save browser shows. ``error`` is a machine code, never display text:
    ``"unreadable"`` when the package or its metadata cannot be read (``detail`` says why)."""

    path: Path
    folder: str
    name: str
    size: int
    modified: datetime.datetime
    saved_at: datetime.datetime | None = None
    honour: bool | None = None
    party_level: int | None = None
    party_size: int | None = None
    # meta.lsf ``TimeStamp``: seconds, larger than the play time the game shows in save names
    # (it seems to include loading and menus), so the GUI must not label it as play time. In the
    # snapshots checked it equals state.json ``game_time_s`` (M2-16).
    timestamp_s: int | None = None
    game_version: str | None = None
    level: str | None = None
    leader: str | None = None
    difficulty: list[str] = field(default_factory=list)
    save_type: int | None = None
    # meta.lsf ``GameSessionID``: the same in every save of one playthrough (M2-16)
    run_id: str | None = None
    # meta.lsf ``GameID``: changes on every load, so at most it names a sitting
    load_id: str | None = None
    thumbnail: Path | None = None
    error: str | None = None
    detail: str | None = None


def _sibling_thumbnail(lsv: Path) -> Path | None:
    for suffix in (".WebP", ".webp"):
        p = lsv.with_suffix(suffix)
        if p.is_file():
            return p
    return None


def _guid(value: Any) -> str | None:
    return (value.strip().lower() or None) if isinstance(value, str) else None


def read_summary(lsv: str | os.PathLike[str]) -> SaveSummary:
    """Summarise one ``.lsv``. Never raises for a broken save: it sets ``error`` instead."""
    path = Path(lsv)
    st = path.stat()
    base: dict[str, Any] = {
        "path": path,
        "folder": path.parent.name,
        "name": path.stem,
        "size": st.st_size,
        "modified": datetime.datetime.fromtimestamp(st.st_mtime, datetime.UTC),
        "thumbnail": _sibling_thumbnail(path),
    }
    try:
        with Package(path) as pkg:
            si = json.loads(pkg.read("SaveInfo.json"))
            meta = read_lsf(pkg.read("meta.lsf"))[0]["children"][0]["attrs"]
    except Exception as ex:  # any damage: still list the file, flagged
        return SaveSummary(**base, error="unreadable", detail=repr(ex))
    chars = (si.get("Active Party") or {}).get("Characters") or []
    levels = [c["Level"] for c in chars if isinstance(c.get("Level"), int)]
    difficulty = si.get("Difficulty") or []
    if isinstance(difficulty, str):
        difficulty = [difficulty]
    save_type = meta.get("SaveGameType")
    saved = meta.get("SaveTime")
    return SaveSummary(
        **{**base, "name": si.get("Save Name") or base["name"]},
        saved_at=datetime.datetime.fromtimestamp(saved, datetime.UTC) if saved else None,
        honour=HONOUR_RULESET in difficulty or save_type == HONOUR_SAVE_TYPE,
        party_level=max(levels) if levels else None,
        party_size=len(chars),
        timestamp_s=meta.get("TimeStamp"),
        game_version=si.get("Game Version"),
        level=si.get("Current Level") or meta.get("Level"),
        leader=meta.get("LeaderName"),
        difficulty=list(difficulty),
        save_type=save_type,
        run_id=_guid(meta.get("GameSessionID")),
        load_id=_guid(meta.get("GameID")),
    )


def list_saves(folder: str | os.PathLike[str]) -> list[SaveSummary]:
    """Summaries of every ``<save folder>/*.lsv`` under ``folder``, newest first."""
    root = Path(folder)
    if not root.is_dir():
        return []
    out = [read_summary(p) for p in root.glob("*/*.lsv") if p.is_file()]
    out.sort(key=lambda s: (s.saved_at or s.modified, s.folder), reverse=True)
    return out


def read_thumbnail(save: SaveSummary | str | os.PathLike[str]) -> bytes | None:
    """The WebP thumbnail: the file next to the save, or the copy inside the package."""
    lsv = save.path if isinstance(save, SaveSummary) else Path(save)
    sibling = _sibling_thumbnail(lsv)
    if sibling:
        with open_shared(sibling) as f:  # the game rewrites it at every save
            return f.read()
    try:
        with Package(lsv) as pkg:
            entry = next((e for e in pkg.entries if e.name.lower().endswith(".webp")), None)
            return pkg.read(entry) if entry else None
    except (OSError, ValueError, KeyError):
        return None

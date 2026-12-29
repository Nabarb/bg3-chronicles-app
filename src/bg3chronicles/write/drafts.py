"""Drafts of a session's journal (M2-09), each a numbered version that is never overwritten.

Layout of ``sessions/<id>/drafts/``::

    drafts.json             # the index (DRAFTS_SCHEMA_VERSION)
    cronaca.v001.md         # the chronicle, version 1
    racconto.v001.md        # the chapter
    material.v001.json      # what a run was written from: facts with ids, table, sources
    summaries.v001.json     # the transcript block summaries, when the transcript was split
    package.cronaca.v001/   # a prompt package to paste into a chat (export backend)

Every entry of the index says how the draft was made: template version, language, provider,
model, tokens, estimated cost, and the material it cites. ``session.json`` keeps the latest
version of each kind (``drafts`` stage).
"""

from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path
from typing import Any, Literal

from bg3chronicles import atomic
from bg3chronicles.schemas import DRAFTS_SCHEMA_VERSION
from bg3chronicles.sessions.store import SessionStore
from bg3chronicles.snapshots.store import iso_utc

Kind = Literal["cronaca", "racconto"]
KINDS: tuple[Kind, ...] = ("cronaca", "racconto")
DIR = "drafts"
INDEX = "drafts.json"
LOCK = ".lock"
_FILE = re.compile(r"^(cronaca|racconto)\.v(\d{3,})\.md$")


def folder(store: SessionStore, session_id: str) -> Path:
    return store.path(session_id) / DIR


def _dump(data: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def index(store: SessionStore, session_id: str) -> list[dict[str, Any]]:
    """Every draft, oldest first."""
    try:
        data = json.loads((folder(store, session_id) / INDEX).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if data.get("schema_version") != DRAFTS_SCHEMA_VERSION:
        return []
    entries: list[dict[str, Any]] = data.get("drafts") or []
    return entries


def latest(store: SessionStore, session_id: str, kind: Kind) -> dict[str, Any] | None:
    found = [d for d in index(store, session_id) if d["kind"] == kind]
    return found[-1] if found else None


def read(store: SessionStore, session_id: str, file: str) -> str:
    """The text of one draft; ``file`` must be a draft's file name."""
    if not _FILE.match(file):
        raise FileNotFoundError(file)
    return (folder(store, session_id) / file).read_text(encoding="utf-8")


def latest_text(store: SessionStore, session_id: str, kind: Kind) -> str | None:
    entry = latest(store, session_id, kind)
    if entry is None:
        return None
    try:
        return read(store, session_id, entry["file"])
    except OSError:
        return None


def read_material(store: SessionStore, session_id: str, file: str) -> dict[str, Any] | None:
    """A saved material file of a run, None when missing or unreadable."""
    if not re.fullmatch(r"material\.v\d{3,}\.json", file):
        return None
    try:
        data: dict[str, Any] = json.loads(
            (folder(store, session_id) / file).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    return data


def next_run(store: SessionStore, session_id: str) -> int:
    """The number of a new run of the generator: one above every material written so far."""
    used = [
        int(m.group(1))
        for p in folder(store, session_id).glob("material.v*.json")
        if (m := re.match(r"material\.v(\d+)\.json$", p.name))
    ]
    return max(used, default=0) + 1


def write_material(
    store: SessionStore, session_id: str, run: int, data: dict[str, Any], name: str = "material"
) -> str:
    file = f"{name}.v{run:03d}.json"
    _dump({"schema_version": DRAFTS_SCHEMA_VERSION, **data}, folder(store, session_id) / file)
    return file


def start_run(store: SessionStore, session_id: str, data: dict[str, Any]) -> tuple[int, str]:
    """Number a new run and write its material: its number and the file's name."""
    with atomic.lock(folder(store, session_id) / LOCK):
        run = next_run(store, session_id)
        return run, write_material(store, session_id, run, data)


def add(store: SessionStore, session_id: str, kind: Kind, text: str, **info: Any) -> dict[str, Any]:
    """Save a new version of a draft and record it in the index and in ``session.json``. The app
    and the MCP server can do it at once (M4-13): each gets a version of its own."""
    with atomic.lock(folder(store, session_id) / LOCK):
        return _add(store, session_id, kind, text, info)


def _add(
    store: SessionStore, session_id: str, kind: Kind, text: str, info: dict[str, Any]
) -> dict[str, Any]:
    entries = index(store, session_id)
    version = max((d["version"] for d in entries if d["kind"] == kind), default=0) + 1
    file = f"{kind}.v{version:03d}.md"
    path = folder(store, session_id) / file
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(file + ".tmp")
    tmp.write_text(text.rstrip() + "\n", encoding="utf-8")
    os.replace(tmp, path)
    entry = {
        "kind": kind,
        "version": version,
        "file": file,
        "created_at": iso_utc(datetime.datetime.now(datetime.UTC)),
        "chars": len(text),
        **info,
    }
    entries.append(entry)
    _dump(
        {"schema_version": DRAFTS_SCHEMA_VERSION, "drafts": entries},
        folder(store, session_id) / INDEX,
    )
    newest = {k: v for k in KINDS if (v := latest(store, session_id, k)) is not None}
    store.set_stage(
        session_id, "drafts", [{"kind": k, "version": e["version"]} for k, e in newest.items()]
    )
    return entry

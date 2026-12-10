"""Corrections of a session's transcript (M2-06), kept apart from what Whisper wrote.

Layout::

    sessions/<session id>/transcript/corrections.json

Two kinds, applied in this order when the tracks are merged (:func:`apply`):

* **replacements**: a word or phrase replaced everywhere, as a whole word and ignoring case
  ("Lazel" -> "Lae'zel"), in the order they were added;
* **edits**: the new text of one line, by its id. Each edit keeps the text Whisper wrote
  (``from``), so after a new transcription an edit applies only where the line is still the same
  one; the others are reported as ``stale`` and left alone.

The track files are never rewritten: removing a correction gives back the original text.
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any

from bg3chronicles.schemas import CORRECTIONS_SCHEMA_VERSION
from bg3chronicles.sessions.store import SessionError, SessionStore
from bg3chronicles.snapshots.store import _dump, iso_utc

FILE = "corrections.json"
MAX_FIND = 200


def path(store: SessionStore, session_id: str) -> Path:
    return store.path(session_id) / "transcript" / FILE


def empty() -> dict[str, Any]:
    return {"schema_version": CORRECTIONS_SCHEMA_VERSION, "replacements": [], "edits": {}}


def read(store: SessionStore, session_id: str) -> dict[str, Any]:
    """``corrections.json``, or no corrections when it is missing or unreadable."""
    store.get(session_id)
    try:
        data: dict[str, Any] = json.loads(path(store, session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty()
    if data.get("schema_version") != CORRECTIONS_SCHEMA_VERSION:
        return empty()
    data.setdefault("replacements", [])
    data.setdefault("edits", {})
    return data


def _write(store: SessionStore, session_id: str, data: dict[str, Any]) -> None:
    target = path(store, session_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    _dump(data, target)


def pattern(find: str) -> re.Pattern[str]:
    """``find`` as a whole word (or phrase), case ignored; its own spaces match any run of
    spaces."""
    words = [re.escape(w) for w in find.split()]
    return re.compile(r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)", re.IGNORECASE)


def _clean(find: str) -> str:
    find = " ".join(find.split())
    if not find:
        raise SessionError("correction_empty")
    if len(find) > MAX_FIND:
        raise SessionError("correction_too_long", max=MAX_FIND)
    return find


def replace_text(text: str, replacements: list[dict[str, Any]]) -> str:
    for r in replacements:
        literal = str(r["replace"]).replace("\\", "\\\\")  # no backreferences
        text = pattern(r["find"]).sub(literal, text)
    return text


def apply(lines: list[dict[str, Any]], data: dict[str, Any]) -> dict[str, Any]:
    """Correct the lines in place: ``text`` becomes the corrected text and ``original`` keeps
    Whisper's where they differ. Returns what was applied: counts and the stale edit ids."""
    replacements = data.get("replacements", [])
    edits: dict[str, dict[str, Any]] = data.get("edits", {})
    used, stale = 0, []
    by_id = {line["id"]: line for line in lines}
    for line_id, edit in edits.items():
        line = by_id.get(line_id)
        if line is None or line["text"] != edit.get("from"):
            stale.append(line_id)
    for line in lines:
        raw = line["text"]
        text = replace_text(raw, replacements)
        change = edits.get(line["id"])
        if change is not None and line["id"] not in stale:
            text = change["text"]
            used += 1
        if text != raw:
            line["original"] = raw
            line["text"] = text
    return {"replacements": len(replacements), "edits": used, "stale": sorted(stale)}


def occurrences(lines: list[dict[str, Any]], find: str) -> dict[str, Any]:
    """How many times ``find`` occurs (whole word, case ignored) and in which lines: the
    preview of a replacement, counted on the text as it reads now."""
    rx = pattern(_clean(find))
    count, ids = 0, []
    for line in lines:
        n = len(rx.findall(line["text"]))
        if n:
            count += n
            ids.append(line["id"])
    return {"find": find, "count": count, "lines": ids}


def add_replacement(store: SessionStore, session_id: str, find: str, replace: str) -> None:
    find = _clean(find)
    replace = " ".join(replace.split())
    if len(replace) > MAX_FIND:
        raise SessionError("correction_too_long", max=MAX_FIND)
    data = read(store, session_id)
    now = iso_utc(datetime.datetime.now(datetime.UTC))
    data["replacements"].append({"find": find, "replace": replace, "created_at": now})
    _write(store, session_id, data)


def remove_replacement(store: SessionStore, session_id: str, index: int) -> None:
    data = read(store, session_id)
    if not 0 <= index < len(data["replacements"]):
        raise SessionError("correction_not_found", index=index)
    del data["replacements"][index]
    _write(store, session_id, data)


def set_edit(store: SessionStore, session_id: str, line: dict[str, Any], text: str) -> None:
    """The new text of a line (as merged, with ``original`` when already corrected). The text
    Whisper wrote, or what the replacements alone give, removes the edit."""
    data = read(store, session_id)
    raw = line.get("original", line["text"])
    text = " ".join(text.split())
    if not text or text == replace_text(raw, data["replacements"]):
        data["edits"].pop(line["id"], None)
    else:
        now = iso_utc(datetime.datetime.now(datetime.UTC))
        data["edits"][line["id"]] = {"from": raw, "text": text, "edited_at": now}
    _write(store, session_id, data)

"""The highlights of a session (M4-09): the funny or memorable moments the user kept.

``sessions/<session id>/highlights.json`` is the user's, like the corrections of a transcript:
nothing rebuilds it and nothing is in it that the user did not accept or write::

    {"schema_version": 1,
     "highlights": [{"id", "title", "tag", "text", "at", "origin", "refs", "draft", "proposal",
                     "created_at"}],
     "dismissed": ["cronaca.v002.md#3"]}

``at`` is UTC with milliseconds, fixed when the highlight is made: a new transcription or a
journal written again does not move it. ``origin`` is ``llm`` for a proposal the user accepted
(:mod:`..write.moments`; ``refs`` are the ids it cites, ``draft`` the chronicle they belong to,
``proposal`` which one it was) or ``manual``. ``dismissed`` are the proposals the user turned
down. The campaign's events index reads the highlights as a source of its own (ADR-014).
"""

from __future__ import annotations

import datetime
import json
import uuid
from pathlib import Path
from typing import Any, Literal, get_args

from bg3chronicles import atomic
from bg3chronicles.schemas import HIGHLIGHTS_SCHEMA_VERSION
from bg3chronicles.sessions import intervals
from bg3chronicles.sessions.store import SessionStore

FILE = "highlights.json"
Tag = Literal["funny", "epic", "drama", "fail"]
TAGS: tuple[Tag, ...] = get_args(Tag)
MAX_TITLE = 120
MAX_TEXT = 500


class HighlightError(Exception):
    """Codes: ``highlight_not_found``, ``highlight_no_title``, ``highlight_bad_time``,
    ``highlight_proposal_not_found``, ``highlights_unreadable``."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


def path(store: SessionStore, session_id: str) -> Path:
    return store.path(session_id) / FILE


def load(store: SessionStore, session_id: str) -> dict[str, Any]:
    """The file's content, empty when there is none. A file this app cannot read is an error:
    writing over it would lose what the user kept."""
    file = path(store, session_id)
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        if data["schema_version"] != HIGHLIGHTS_SCHEMA_VERSION:
            raise ValueError(data["schema_version"])
        return {"highlights": list(data["highlights"]), "dismissed": list(data["dismissed"])}
    except FileNotFoundError:
        return {"highlights": [], "dismissed": []}
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise HighlightError("highlights_unreadable", file=str(file)) from err


def read(store: SessionStore, session_id: str) -> list[dict[str, Any]]:
    """The highlights by time, then as they were kept; none when the file cannot be read."""
    try:
        found = load(store, session_id)["highlights"]
    except HighlightError:
        return []
    return sorted(found, key=lambda h: str(h["at"]))


def _save(store: SessionStore, session_id: str, data: dict[str, Any]) -> None:
    text = json.dumps({"schema_version": HIGHLIGHTS_SCHEMA_VERSION, **data},
                      ensure_ascii=False, indent=2)  # fmt: skip
    atomic.write_text(path(store, session_id), text + "\n")


def _clean(text: str, most: int) -> str:
    return " ".join(text.split())[:most].strip()


def _title(text: str) -> str:
    title = _clean(text, MAX_TITLE)
    if not title:
        raise HighlightError("highlight_no_title")
    return title


def add(store: SessionStore, session_id: str, *, title: str, tag: Tag, text: str, at: str,
        proposal: dict[str, Any] | None = None) -> dict[str, Any]:  # fmt: skip
    """Keep a highlight: one the user wrote, or a ``proposal`` they accepted."""
    store.get(session_id)
    when = intervals.parse(at)
    if when is None:
        raise HighlightError("highlight_bad_time", at=at)
    data = load(store, session_id)
    entry = {
        "id": uuid.uuid4().hex[:12],
        "title": _title(title),
        "tag": tag,
        "text": _clean(text, MAX_TEXT),
        "at": intervals.iso_ms(when),
        "origin": "llm" if proposal else "manual",
        "refs": list(proposal["refs"]) if proposal else [],
        "draft": proposal["draft"] if proposal else None,
        "proposal": proposal["id"] if proposal else None,
        "created_at": intervals.iso_ms(datetime.datetime.now(datetime.UTC)),
    }
    data["highlights"].append(entry)
    _save(store, session_id, data)
    return entry


def update(store: SessionStore, session_id: str, highlight_id: str, *, title: str, tag: Tag,
           text: str) -> dict[str, Any]:  # fmt: skip
    data = load(store, session_id)
    entry = _find(data, highlight_id)
    entry.update(title=_title(title), tag=tag, text=_clean(text, MAX_TEXT))
    _save(store, session_id, data)
    return entry


def remove(store: SessionStore, session_id: str, highlight_id: str) -> None:
    data = load(store, session_id)
    data["highlights"].remove(_find(data, highlight_id))
    _save(store, session_id, data)


def dismiss(store: SessionStore, session_id: str, proposal: str) -> None:
    data = load(store, session_id)
    if proposal not in data["dismissed"]:
        data["dismissed"].append(proposal)
        _save(store, session_id, data)


def _find(data: dict[str, Any], highlight_id: str) -> dict[str, Any]:
    entry: dict[str, Any] | None = next(
        (h for h in data["highlights"] if h["id"] == highlight_id), None
    )
    if entry is None:
        raise HighlightError("highlight_not_found", id=highlight_id)
    return entry

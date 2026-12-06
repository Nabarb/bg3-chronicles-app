"""One timeline for a session (M2-07): the transcript, the saves and the game's dialogs, in the
time of the recording.

Layout::

    sessions/<session id>/timeline.json

Every event has ``offset_s``, seconds from the start of the Craig recording (negative before
it), and ``at``, the same moment in UTC. Sources:

- ``line``: a line of the merged transcript (:mod:`.transcript`); exact, from the recording.
- ``save``: the session's snapshots "before" and "after", at their ``save_time``; exact.
- ``dialog``: a dialog of the "after" snapshot that happened since the "before" one. The game
  logs dialogs in game time, not in real time, so the time is estimated: counted back from the
  "after" save, ``offset(save) - (game_time_s(save) - t)``. Game time does not run while the game
  is closed or loading, nor for parts of play, so the estimate drifts the further a dialog is
  from that save: the dialog happened at the estimated moment or earlier. ``estimated`` is true
  and ``before_save_s`` (game seconds before the save) says how far it is. Without a "before"
  snapshot, only dialogs that fall inside the recording are kept.

Each event names its source (``source``): the transcript line id, the snapshot id, or the
snapshot, dialog file and game time. The file is rebuilt from those sources whenever it is
asked for, so it never goes stale.
"""

from __future__ import annotations

import datetime
from typing import Any

from bg3chronicles.schemas import TIMELINE_SCHEMA_VERSION
from bg3chronicles.sessions import recording as rec_mod
from bg3chronicles.sessions import transcript as tx
from bg3chronicles.sessions.store import SessionError, SessionStore, _read
from bg3chronicles.snapshots.store import _dump, iso_utc

FILE = "timeline.json"
ROLES = ("before", "after")
_ORDER = {"save": 0, "dialog": 1, "line": 2}  # at the same second


def _time(text: str | None) -> datetime.datetime | None:
    if not text:
        return None
    try:
        dt = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=datetime.UTC)


def _at(start: datetime.datetime, offset: float) -> str:
    moment = start + datetime.timedelta(seconds=offset)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _snapshot(
    store: SessionStore, snapshot_id: str | None
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """``meta.json`` and ``state.json`` of a snapshot the campaign still has."""
    known = {e["snapshot_id"] for e in store.snapshots.snapshots()}
    if not snapshot_id or snapshot_id not in known:
        return None
    meta = store.snapshots.meta(snapshot_id)
    state = _read(store.snapshots.path(snapshot_id) / "state.json") or {}
    return meta, state


def _game_time(state: dict[str, Any]) -> int | None:
    value = state.get("game_time_s")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def build(store: SessionStore, session_id: str) -> dict[str, Any]:
    """The timeline of a session with a recording (``recording_missing`` otherwise)."""
    session = store.get(session_id)
    rec = rec_mod.read(store, session_id)
    start = _time(rec.get("start_time")) if rec else None
    if rec is None or start is None:
        raise SessionError("recording_missing", id=session_id)
    events: list[dict[str, Any]] = []

    merged = tx.read_merged(store, session_id) or tx.write_merged(store, session_id)
    for line in merged["lines"] if merged else []:
        events.append({
            "kind": "line", "offset_s": line["start"], "end_s": line["end"],
            "player": line["player"], "username": line["username"], "text": line["text"],
            "estimated": False, "source": {"transcript": line["id"]},
        })  # fmt: skip

    snaps = {role: _snapshot(store, session.get(f"snapshot_{role}")) for role in ROLES}
    anchor: dict[str, Any] | None = None
    for role, snap in snaps.items():
        if snap is None:
            continue
        meta, state = snap
        saved = _time(meta.get("save_time"))
        if saved is None:
            continue
        offset = (saved - start).total_seconds()
        events.append({
            "kind": "save", "role": role, "offset_s": offset, "label": meta.get("session_label"),
            "game_time_s": _game_time(state), "estimated": False,
            "source": {"snapshot": meta["snapshot_id"]},
        })  # fmt: skip
        if role == "after" and _game_time(state) is not None:
            anchor = {"snapshot": meta["snapshot_id"], "offset_s": offset,
                      "game_time_s": _game_time(state)}  # fmt: skip

    if anchor is not None:
        after = snaps["after"]
        before = snaps["before"]
        assert after is not None
        since = _game_time(before[1]) if before else None
        events += _dialogs(after[1], anchor, since)

    events.sort(key=lambda e: (e["offset_s"], _ORDER[e["kind"]]))
    for event in events:
        event["at"] = _at(start, event["offset_s"])
    return {
        "schema_version": TIMELINE_SCHEMA_VERSION,
        "session_id": session_id,
        "recording": {
            "start_time": rec["start_time"],
            "sha256": rec["source"]["sha256"],
            "duration_s": max((t.get("duration_s") or 0.0 for t in rec["tracks"]), default=0.0),
        },
        "transcript": merged is not None,
        "anchor": anchor,
        "created_at": iso_utc(datetime.datetime.now(datetime.UTC)),
        "events": events,
    }


def _dialogs(
    state: dict[str, Any], anchor: dict[str, Any], since: int | None
) -> list[dict[str, Any]]:
    out = []
    top = anchor["game_time_s"]
    for d in state.get("dialogs") or []:
        t = d.get("t") if isinstance(d, dict) else None
        if not isinstance(t, int) or isinstance(t, bool) or t > top:
            continue
        if since is not None and t <= since:
            continue
        offset = anchor["offset_s"] - (top - t)
        if since is None and offset < 0:
            continue
        event: dict[str, Any] = {
            "kind": "dialog", "offset_s": offset, "day": d.get("day"),
            "rolls": [{k: r.get(k) for k in ("who", "skill", "success")}
                      for r in d.get("rolls") or [] if isinstance(r, dict)],
            "estimated": True, "before_save_s": top - t,
            "source": {"snapshot": anchor["snapshot"], "dialog": d.get("file"), "t": t},
        }  # fmt: skip
        for key in ("speaker", "place"):
            if d.get(key):
                event[key] = d[key]
        out.append(event)
    return out


def write(store: SessionStore, session_id: str) -> dict[str, Any]:
    """Build the timeline and write ``timeline.json``."""
    data = build(store, session_id)
    _dump(data, store.path(session_id) / FILE)
    return data


def _clock(seconds: float) -> str:
    sign = "-" if seconds < 0 else ""
    s = int(abs(seconds))
    return f"{sign}{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def text(data: dict[str, Any], labels: dict[str, str]) -> str:
    """One line per event: ``[0:51:11] ~ Halsin (Githyanki Crèche)``. ``labels`` gives the
    words for a save (``save``, with ``{label}``) and an unnamed dialog (``dialog``)."""
    out = []
    for e in data["events"]:
        when = _clock(e["offset_s"])
        if e["kind"] == "line":
            out.append(f"[{when}]   {e['player'] or e['username']}: {e['text']}")
        elif e["kind"] == "save":
            out.append(
                f"[{when}] ■ " + labels["save"].format(label=e["label"] or e["source"]["snapshot"])
            )
        else:
            who = e.get("speaker") or labels["dialog"]
            where = f" ({e['place']})" if e.get("place") else ""
            out.append(f"[{when}] ~ {who}{where} · {e['source']['dialog']}")
    return "\n".join(out) + ("\n" if out else "")

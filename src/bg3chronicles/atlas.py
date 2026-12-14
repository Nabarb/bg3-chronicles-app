"""The campaign timeline (M3-12, ADR-014, ADR-015): sessions, saves and events on one line.

Everything the campaign line draws, in one read: the sessions as intervals of real time, the
snapshots of the campaign's playthrough as points, and the events of the index (salience 2 and
3; salience 1 belongs to the session lanes of M3-13). Nothing is written: the events index
(:mod:`bg3chronicles.events`) keeps itself up to date and the rest is read from the store.

**Game time.** The line can also run on game time, which stops while the game is closed. Only
the saves know it (``game_time_s`` in ``state.json``), so every other instant gets an estimate,
``game_s``, from anchors: every save, and the start of every session with the game time of the
save before it (the game was closed in between). Between two anchors game time is interpolated
linearly: within a session it runs slower than real time when the table reloaded, and it stays
still across the days between sessions. Before the first anchor and after the last one it runs
with real time. Anchors are made non-decreasing first (a reload can bring game time back), so
the order of the marks on the game axis is always the order on the real one.
"""

from __future__ import annotations

import bisect
import datetime
import functools
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from bg3chronicles import campaign
from bg3chronicles import events as ev_mod
from bg3chronicles.sessions import SessionStore, intervals

# a session without times (no recording, log or save): an evening on its day of play
NOMINAL_START = datetime.time(19, 0, tzinfo=datetime.UTC)
NOMINAL_LENGTH = datetime.timedelta(hours=3)


@functools.lru_cache(maxsize=512)
def _save_clock(path: str, mtime: float) -> tuple[int | None, int | None]:
    """``game_time_s`` and ``game_day`` of a snapshot's state, cached while the file stays."""
    try:
        state = json.loads(Path(path).read_text("utf-8"))
    except (OSError, ValueError):
        return None, None

    def num(key: str) -> int | None:
        value = state.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    return num("game_time_s"), num("game_day")


def _clock(store: SessionStore, snapshot_id: str) -> tuple[int | None, int | None]:
    path = store.snapshots.path(snapshot_id) / "state.json"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None, None
    return _save_clock(str(path), mtime)


class GameClock:
    """Game seconds of a real instant, estimated from the saves (see the module's docstring)."""

    def __init__(self, saves: list[tuple[datetime.datetime, int]],
                 starts: Sequence[datetime.datetime] = ()) -> None:  # fmt: skip
        saves = sorted(saves)
        anchors: list[tuple[datetime.datetime, float]] = list(saves)
        for start in starts:  # the game was closed before a session: no game time passed
            before = [g for at, g in saves if at <= start]
            if before:
                anchors.append((start, max(before)))
        self.at: list[datetime.datetime] = []
        self.game: list[float] = []
        top = -float("inf")
        for when, game in sorted(anchors):
            top = max(top, game)
            self.at.append(when)
            self.game.append(top)

    def __call__(self, when: datetime.datetime | None) -> float | None:
        if when is None or not self.at:
            return None
        i = bisect.bisect_left(self.at, when)  # the first anchor at or after `when`
        if i == len(self.at):
            return self.game[-1] + (when - self.at[-1]).total_seconds()
        if i == 0 or self.at[i] == when:
            return self.game[i] - (self.at[i] - when).total_seconds()
        a, b = self.at[i - 1], self.at[i]
        share = (when - a) / (b - a)
        return self.game[i - 1] + share * (self.game[i] - self.game[i - 1])


def _iso(when: datetime.datetime) -> str:
    return intervals.iso_ms(when)


def _bounds(session: dict[str, Any]) -> tuple[datetime.datetime, datetime.datetime, bool]:
    """Start, end and whether they are nominal (only the day of play is known)."""
    iv = session.get("interval") or {}
    a, b = intervals.parse(iv.get("start")), intervals.parse(iv.get("end"))
    if a is not None and b is not None:
        return a, b, False
    day = datetime.date.fromisoformat(session["played_on"])
    start = datetime.datetime.combine(day, NOMINAL_START)
    return start, start + NOMINAL_LENGTH, True


def view(store: SessionStore, min_salience: int = 2) -> dict[str, Any]:
    """Sessions, saves and events of the campaign for the timeline, each with ``game_s``."""
    entries = store.snapshots.snapshots()
    ours = intervals.ours(entries, campaign.current_run(store.root, entries))
    saves = []
    anchors = []
    for e in ours:
        when = intervals.parse(e["save_time"])
        assert when is not None  # ours() keeps only snapshots with a save time
        game, day = _clock(store, e["snapshot_id"])
        if game is not None:
            anchors.append((when, game))
        saves.append({"snapshot_id": e["snapshot_id"], "at": _iso(when), "game_time_s": game,
                      "game_day": day, "label": e.get("session_label"),
                      "party_level": e.get("party_level")})  # fmt: skip
    clock = GameClock(anchors, [_bounds(s)[0] for s in store.sessions()])

    sessions = []
    for s in sorted(store.sessions(), key=lambda s: _bounds(s)[0]):
        a, b, nominal = _bounds(s)
        inside = [x for x in saves
                  if a <= intervals.parse(x["at"]) <= b + intervals.AFTER_MARGIN]  # type: ignore[operator]  # fmt: skip
        days = [x["game_day"] for x in inside if x["game_day"] is not None]
        sessions.append({
            "session_id": s["session_id"], "number": s["number"], "label": s.get("label"),
            "played_on": s["played_on"], "start": _iso(a), "end": _iso(b), "nominal": nominal,
            "game_from": clock(a), "game_to": clock(b),
            "game_days": [min(days), max(days)] if days else None,
            "snapshots": [x["snapshot_id"] for x in inside],
        })  # fmt: skip
    for x in saves:
        when = intervals.parse(x["at"])
        x["game_s"] = clock(when)
        x["session_id"] = next(
            (s["session_id"] for s in sessions if x["snapshot_id"] in s["snapshots"]), None
        )

    found = ev_mod.query(ev_mod.index(store), min_salience=min_salience)
    events = []
    for ev in found:
        events.append(ev | {"game_s": clock(intervals.parse(ev["at"]))})
    titles = ev_mod.quest_titles(store)
    quests = sorted({e["data"]["quest"] for e in events if e["data"].get("quest")})
    return {
        "sessions": sessions,
        "snapshots": saves,
        "events": events,
        "quest_titles": {q: titles[q] for q in quests if titles.get(q)},
        "game_time": bool(anchors),
    }

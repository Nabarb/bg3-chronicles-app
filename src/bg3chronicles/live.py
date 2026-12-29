"""The Chronicle log while the game writes it (M4-02): the sitting being played, read part by part,
and what it says now.

The logger never touches a part again: every flush (25 lines, 20 seconds, a change of the game's
state) is a new ``part-NNNN.jsonl``. So a poll lists the newest sitting's folder and reads only the
parts it has not read yet; reading a whole evening again (300 parts) takes seconds.

- **Which sitting:** the newest folder, if its last part was written less than :data:`ACTIVE` ago.
  Older ones are not even opened: the app started after the game was closed.
- **Newest part:** read only once it ends with a newline, else at the next poll. A part cut short
  with others after it (a crash) is read for what it has.
- **Live** until the logger writes ``shutdown`` (0.3.0) or nothing new comes for :data:`ACTIVE`:
  in a quiet stretch 0.3.0 writes every 5 minutes, 0.2.0 was silent for up to 7.
- **Sessions:** when the sitting is already a log of a session, ``grown`` brings that session up to
  date (:func:`~bg3chronicles.sessions.chronicle.refresh`), at most once every :data:`REFRESH_S`
  and when the sitting ends; the event index follows, since its key holds the logs' hashes. A
  sitting in no session stays a proposal, as always.

The game's folder is only read, through :func:`~bg3chronicles.fileshare.open_shared`.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from bg3chronicles import atlas, sorting
from bg3chronicles import events as ev_mod
from bg3chronicles.campaign import CampaignConfig
from bg3chronicles.fileshare import open_shared
from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import chronicle as chron

log = logging.getLogger(__name__)

INTERVAL_S = 2.0
ACTIVE = 600.0  # seconds without a new part after which the sitting is over
REFRESH_S = 60.0
SHOWN = 12  # events in the view

Row = tuple[dict[str, Any], str]


@dataclasses.dataclass
class Tail:
    """One sitting as read so far; ``written`` is when its last part was (Unix seconds)."""

    folder: Path
    rows: dict[int, Row] = dataclasses.field(default_factory=dict)
    part: str = ""  # the last part read
    written: float = 0.0
    save_at: float | None = None  # the last "Running -> Save" marker (Unix seconds)

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def ordered(self) -> list[Row]:
        return [self.rows[n] for n in sorted(self.rows)]

    @property
    def ended(self) -> bool:
        return bool(self.rows) and self.rows[max(self.rows)][0].get("k") == "shutdown"

    @property
    def version(self) -> str | None:
        """The logger's, from the sitting's first line."""
        value = self.rows[min(self.rows)][0].get("version") if self.rows else None
        return value if isinstance(value, str) else None

    def poll(self) -> int:
        """Read the parts not read yet; returns how many new lines they had."""
        found = parts(self.folder)
        before = len(self.rows)
        for i, (name, mtime) in enumerate(found):
            if name <= self.part:
                continue
            try:
                with open_shared(self.folder / name) as f:
                    text = f.read().decode("utf-8", errors="replace")
            except OSError:
                break  # still being created: the next poll reads it
            if i == len(found) - 1 and not text.endswith("\n"):
                break
            for n, row in chron.parse_lines(text):
                if n in self.rows:
                    continue
                self.rows[n] = row
                if row[0].get("k") == "game_state" and row[0].get("to") == "Save":
                    when = chron.at(row[0])
                    self.save_at = when.timestamp() if when else self.save_at
            self.part, self.written = name, mtime
        return len(self.rows) - before


def parts(folder: Path) -> list[tuple[str, float]]:
    """Names and times of the parts, in order."""
    try:
        with os.scandir(folder) as it:
            return sorted((e.name, e.stat().st_mtime) for e in it if chron.PART.match(e.name))
    except OSError:
        return []


def newest(root: Path | None) -> Path | None:
    if root is None:
        return None
    try:
        names = [e.name for e in os.scandir(root) if chron.SITTING.match(e.name) and e.is_dir()]
    except OSError:
        return None
    return root / max(names) if names else None


class LiveLog:
    """Follow the newest sitting in a daemon thread. ``root`` is asked at every poll, so a logger
    installed while the app runs is picked up; ``grown(tail)`` is called from the thread."""

    def __init__(
        self,
        root: Callable[[], Path | None],
        grown: Callable[[Tail], None] | None = None,
        interval: float = INTERVAL_S,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.root = root
        self.grown = grown
        self.interval = interval
        self.clock = clock
        self._tail: Tail | None = None
        self._told = 0  # lines the last call of ``grown`` had
        self._told_at = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> LiveLog:
        if not self.running:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="live-log", daemon=True)
            self._thread.start()
        return self

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # never let one bad poll end the reading
                log.exception("live log poll failed")
            self._stop.wait(self.interval)

    def _recent(self, written: float) -> bool:
        return self.clock() - written < ACTIVE

    def following(self) -> Tail | None:
        """A copy of the sitting being followed, however long it has been quiet."""
        with self._lock:
            tail = self._tail
            if tail is None or not tail.rows:
                return None
            return dataclasses.replace(tail, rows=dict(tail.rows))

    def current(self) -> Tail | None:
        """The same, only if written less than :data:`ACTIVE` ago (ended or not)."""
        tail = self.following()
        return tail if tail is not None and self._recent(tail.written) else None

    def save_marker(self) -> float | None:
        """When the game last began a save, as the log says (Unix seconds): the capture asks
        (M4-03, ADR-018)."""
        tail = self._tail
        return tail.save_at if tail is not None else None

    def tick(self) -> None:
        """One poll (the thread calls it; tests call it by hand)."""
        folder = newest(self.root())
        if self._tail is not None and self._tail.folder != folder:
            self._tail.poll()  # its last part may have come with the new sitting
            self._tell(force=True)
            with self._lock:
                self._tail = None
        if folder is None:
            return
        if self._tail is None:
            found = parts(folder)
            if not found or not self._recent(max(m for _, m in found)):
                return
            tail = Tail(folder)
            tail.poll()
            with self._lock:
                self._tail, self._told, self._told_at = tail, 0, 0.0
        else:
            with self._lock:
                self._tail.poll()
        self._tell(force=self._tail.ended or not self._recent(self._tail.written))

    def _tell(self, force: bool) -> None:
        tail = self._tail
        if tail is None or self.grown is None or len(tail.rows) <= self._told:
            return
        if not force and self.clock() - self._told_at < REFRESH_S:
            return
        self._told, self._told_at = len(tail.rows), self.clock()
        self.grown(tail)


# --------------------------------------------------------------------------- the view


def refresh_sessions(store: SessionStore, tail: Tail, cfg: CampaignConfig | None) -> str | None:
    """Bring the session that has the sitting among its logs up to date; its id, or None."""
    session_id = session_of(store, tail.name)
    if session_id is not None:
        chron.refresh(store, session_id, tail.folder, tail.ordered, cfg)
    return session_id


def session_of(store: SessionStore, name: str) -> str | None:
    """The session that has the sitting among its logs."""
    for s in store.sessions():
        logs = store.get(s["session_id"]).get("logs") or []
        if any(lg["log"] == name for lg in logs):
            return str(s["session_id"])
    return None


def latest_events(rows: list[Row], name: str, cfg: CampaignConfig | None) -> list[dict[str, Any]]:
    """What the log says happened, oldest first: the kinds of the event index, plus dialogs and
    short rests. An approval change counts from the pair's previous total in the log; the first
    one, whose change is not known, is left out. So are the items picked up (hundreds a night)."""
    known = chron.people(cfg)
    evs = [e for rec, _ in rows if (e := chron.normalize(rec, name, known)) is not None]
    evs.sort(key=lambda e: (e["at"], e["n"]))
    found = []
    totals: dict[tuple[Any, Any], int] = {}
    for ev in ev_mod.from_log(evs, ""):
        ev["session_id"] = None
        ev["actors"] = [ev_mod.resolve(a, known) for a in ev["actors"]]
        if ev["kind"] == "approval":
            data = ev["data"]
            pair = (data["companion"], data["towards"])
            before = totals.get(pair)
            totals[pair] = data["after"]
            if before is None or before == data["after"]:
                continue
            data.update(before=before, delta=data["after"] - before)
        found.append(ev)
    minor = [m for m in atlas.minor(evs, "", known) if m["kind"] != "item"]
    for m in minor:
        m["session_id"] = None
    return sorted(found + minor, key=lambda e: (e["at"], e["id"]))


def view(
    store: SessionStore,
    tail: Tail,
    cfg: CampaignConfig | None,
    others: list[list[dict[str, Any]]],
) -> dict[str, Any] | None:
    """The sitting for one campaign, or None when it is another campaign's (``others``: the
    snapshots of the others, as in :func:`bg3chronicles.sorting.foreign_logs`)."""
    rows = tail.ordered
    sit = chron.describe(tail.folder, rows)
    session_id = session_of(store, tail.name)
    if session_id is None and sorting.foreign_logs([sit], store.snapshots.snapshots(), others):
        return None
    evs = latest_events(rows, tail.name, cfg)
    combats = [e for e in evs if e["kind"] == "combat"]
    fighting = combats[-1] if combats and not combats[-1]["data"]["end"] else None
    states = [r for r, _ in rows if r.get("k") == "game_state"]
    counts = {
        "combats": len(combats),
        **{key: sum(e["kind"] == kind for e in evs)
           for key, kind in (("kills", "kill"), ("downed", "downed"), ("deaths", "death"))},
    }  # fmt: skip
    shown = evs[-SHOWN:][::-1]
    titles = ev_mod.quest_titles(store) if any(e["data"].get("quest") for e in shown) else {}
    quests = {e["data"]["quest"] for e in shown if e["data"].get("quest")}
    return {
        "log": tail.name,
        "version": sit.version,
        "started": sit.first,
        "last": sit.last,
        "ended": tail.ended,
        "saving": bool(states) and states[-1].get("to") == "Save" and not tail.ended,
        "saves": len(sit.saves),
        "last_save": sit.saves[-1] if sit.saves else None,
        "lines": sit.lines,
        "session_id": session_id,
        "combat": fighting,
        "counts": counts,
        "events": shown,
        "quest_titles": {q: titles[q] for q in sorted(quests) if titles.get(q)},
    }

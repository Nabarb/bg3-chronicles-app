"""The campaign timeline (M3-12, ADR-014, ADR-015): sessions, saves and events on one line.

Everything the campaign line draws, in one read: the sessions as intervals of real time, the
snapshots of the campaign's playthrough as points, and the events of the index (salience 2 and
3; salience 1 belongs to the session lanes of M3-13). Nothing is written: the events index
(:mod:`bg3chronicles.events`) keeps itself up to date and the rest is read from the store.

**Session lanes** (M3-13, :func:`lanes`). One session in seconds from its start: the transcript's
lines by track, the game's saves (the log's save markers, matched to the campaign's snapshots,
and the snapshots the log does not have), the index's events of the session, and the minor
events (salience 1) read from the session's sources and never written to the index (ADR-014):
from the Chronicle log, dialogs (start to end), short rests (one per rest of the party) and
items picked up by the party (gold aside); without a log, the dialogs of the "after" save, timed
as in the session timeline (M2-07, estimated).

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
from bg3chronicles.diff import semantic_diff
from bg3chronicles.migrations import UnknownSchemaError, upgrade_state_text
from bg3chronicles.sessions import SessionError, SessionStore, combats, intervals
from bg3chronicles.sessions import chronicle as chron
from bg3chronicles.sessions import recording as rec_mod
from bg3chronicles.sessions import timeline as tl_mod
from bg3chronicles.sessions import transcript as tx
from bg3chronicles.write import drafts, journal, sources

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


# --------------------------------------------------------------------------- session lanes (M3-13)

SAVE_MATCH = datetime.timedelta(minutes=2)  # a log's save marker and the snapshot of that save
REST_BURST = datetime.timedelta(minutes=2)  # short rests of the party this close are one rest


def _dialog_name(value: Any) -> str:
    """``Laezel_InParty2_93bf58f5-…`` → ``Laezel_InParty2``: the dialog's resource without GUID."""
    text = str(value or "")
    head, _, tail = text.rpartition("_")
    return head if head and len(tail) == 36 and tail.count("-") == 4 else text


def minor(evs: list[dict[str, Any]], session_id: str, known: Any) -> list[dict[str, Any]]:
    """Salience 1 events of a session's normalized log (see the module's docstring)."""
    out: list[dict[str, Any]] = []
    undone = combats.undone_from(evs)
    open_dialogs: dict[tuple[str, Any], dict[str, Any]] = {}
    last_rest: dict[str, Any] | None = None

    def add(kind: str, e: dict[str, Any], data: dict[str, Any],
            actors: list[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
        ev = ev_mod._event(kind, e["at"], {"log": e["log"], "n": e["n"], "session": session_id},
                           "log:" + ev_mod._hash(e["log"], e["n"]), data,
                           [ev_mod.resolve(a, known) for a in actors], 1)  # fmt: skip
        ev["session_id"] = session_id
        since = undone.get(e["log"])
        if since is not None and e["at"] > since:
            ev["undone"] = True
        out.append(ev)
        return ev

    for e in evs:
        k, data = e.get("kind"), e.get("data") or {}
        if k == "dialog_start":
            ev = add("dialog", e, {"dialog": _dialog_name(data.get("dialog")), "end": None}, [])
            open_dialogs[(e["log"], data.get("instance"))] = ev
        elif k == "dialog_end":
            started = open_dialogs.pop((e["log"], data.get("instance")), None)
            if started is not None:
                started["data"]["end"] = e["at"]
        elif k == "short_rest":
            who = ev_mod._who(data.get("who"))
            now = intervals.parse(e["at"])
            prev = intervals.parse(last_rest["at"]) if last_rest else None
            if last_rest and prev and now and now - prev <= REST_BURST:
                who = ev_mod.resolve(who, known) if who else None
                if who and who not in last_rest["actors"]:
                    last_rest["actors"].append(who)
                continue
            last_rest = add("rest.short", e, {}, [who] if who else [])
        elif (
            k == "item"
            and combats.party(data.get("who"))
            and data.get("item") not in (None, "Gold")
        ):
            who = ev_mod._who(data.get("who"))
            add("item", e, {"item": data["item"]}, [who] if who else [])
    return out


def _save_dialogs(store: SessionStore, session_id: str) -> list[dict[str, Any]]:
    """Without a log: the dialogs of the session timeline (from the "after" save), estimated."""
    try:
        timeline = tl_mod.build(store, session_id)
    except SessionError:
        return []
    out = []
    for e in timeline["events"]:
        if e["kind"] != "dialog" or e.get("rolls"):
            continue  # dialogs with rolls are the index's ``roll`` events
        src = e["source"]
        data = {"dialog": _dialog_name(src.get("dialog")), "end": None}
        ref = "save:" + ev_mod._hash(session_id, src)
        source = {"timeline": session_id, **src}
        ev = ev_mod._event("dialog", e["at"], source, ref, data, [], 1, "estimated")
        out.append(ev | {"session_id": session_id})
    return out


def _speech(store: SessionStore, session_id: str, start: datetime.datetime,
            ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:  # fmt: skip
    """The recording's tracks and the merged transcript's lines, in seconds from ``start``."""
    rec = rec_mod.read(store, session_id)
    rec_start = intervals.parse(rec.get("start_time")) if rec else None
    if rec is None or rec_start is None:
        return None, []
    offset = (rec_start - start).total_seconds()
    tracks = rec["tracks"]
    recording = {
        "offset_s": round(offset, 3),
        "duration_s": max((t.get("duration_s") or 0.0 for t in tracks), default=0.0),
        "tracks": [{k: t.get(k) for k in ("number", "player", "username")} for t in tracks],
    }
    merged = tx.read_merged(store, session_id) or tx.write_merged(store, session_id)
    speech = [
        {"track": line["track"], "t": round(offset + line["start"], 3),
         "end": round(offset + line["end"], 3), "text": line["text"]}
        for line in (merged["lines"] if merged else [])
    ]  # fmt: skip
    return recording, speech


def _saves(store: SessionStore, log: list[dict[str, Any]], start: datetime.datetime,
           end: datetime.datetime) -> list[dict[str, Any]]:  # fmt: skip
    """The log's save markers, each with the snapshot of that save when the campaign has it,
    then the session's snapshots the log has not; in seconds from ``start``."""
    entries = store.snapshots.snapshots()
    ours = intervals.ours(entries, campaign.current_run(store.root, entries))
    snaps: list[tuple[datetime.datetime, dict[str, Any]]] = []
    for e in ours:
        when = intervals.parse(e["save_time"])
        if when is not None and start <= when <= end + intervals.AFTER_MARGIN:
            snaps.append((when, {"snapshot_id": e["snapshot_id"], "label": e.get("session_label"),
                                 "game_day": _clock(store, e["snapshot_id"])[1]}))  # fmt: skip
    none = {"snapshot_id": None, "label": None, "game_day": None}
    undone = combats.undone_from(log)
    saves: list[tuple[datetime.datetime, dict[str, Any]]] = []
    for e in log:
        when = intervals.parse(e["at"])
        if when is None or e.get("kind") != "game_state" or e["data"].get("to") != "Save":
            continue
        near = [s for s in snaps if abs(s[0] - when) <= SAVE_MATCH]
        snap = min(near, key=lambda s: abs(s[0] - when), default=None)
        if snap is not None:
            snaps.remove(snap)
        since = undone.get(e["log"])
        gone = bool(since and e["at"] > since)
        saves.append((when, (snap[1] if snap else none) | {"undone": gone}))
    saves += [(when, s | {"undone": False}) for when, s in snaps]
    saves.sort(key=lambda s: s[0])
    return [{"t": round((when - start).total_seconds(), 3)} | s for when, s in saves]


def lanes(store: SessionStore, session_id: str) -> dict[str, Any]:
    """One session for the session lanes (M3-13); every time ``t`` in seconds from its start."""
    session = store.get(session_id)
    start, end, nominal = _bounds(session)

    def sec(iso: str | None) -> float | None:
        when = intervals.parse(iso)
        return None if when is None else round((when - start).total_seconds(), 3)

    recording, speech = _speech(store, session_id, start)
    log = chron.events(store, session_id)
    saves = _saves(store, log, start, end)
    found = ev_mod.query(ev_mod.index(store), session=session_id, min_salience=2)
    small = (
        minor(log, session_id, chron.people(ev_mod._cfg(store)))
        if log
        else _save_dialogs(store, session_id)
    )
    events = []
    for ev in sorted(found + small, key=lambda e: (e["at"], e["id"])):
        stop = ev["data"].get("end") if ev["kind"] in ("combat", "dialog") else None
        events.append(
            ev | {"t": sec(ev["at"]), "t_from": sec(ev.get("at_from")), "t_end": sec(stop)}
        )
    titles = ev_mod.quest_titles(store)
    quests = sorted({e["data"]["quest"] for e in events if e["data"].get("quest")})
    return {
        "session_id": session_id, "number": session["number"], "label": session.get("label"),
        "start": _iso(start), "end": _iso(end), "nominal": nominal,
        "duration_s": round((end - start).total_seconds(), 3),
        "recording": recording, "speech": speech, "saves": saves, "events": events,
        "has_log": bool(log),
        "quest_titles": {q: titles[q] for q in quests if titles.get(q)},
    }  # fmt: skip


# --------------------------------------------------------------------------- the instant (M3-14)

INSTANT_EVENTS = 300.0  # seconds either side: the events around an instant
INSTANT_SPEECH = 60.0  # a minute of transcript before and after
INSTANT_ITEMS = 8  # items and approval changes of the diff, at most


def _state(store: SessionStore, snapshot_id: str, name: str) -> dict[str, Any] | None:
    try:
        data = json.loads((store.snapshots.path(snapshot_id) / name).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _texts(store: SessionStore, snapshot_id: str) -> dict[str, Any] | None:
    texts = _state(store, snapshot_id, "state_text.json")
    try:
        return upgrade_state_text(texts) if texts is not None else None
    except UnknownSchemaError:
        return None


def _changes(store: SessionStore, before: str, after: str,
             titles: dict[str, str]) -> dict[str, Any] | None:  # fmt: skip
    """What changed from snapshot ``before`` to ``after``, cut to what the inspector shows;
    ``titles`` names the quests the save does not."""
    a, b = _state(store, before, "state.json"), _state(store, after, "state.json")
    if a is None or b is None:
        return None
    d = semantic_diff(a, b, _texts(store, after), _texts(store, before))
    q, party = d["quests"], d["party"]

    def title(e: dict[str, Any]) -> str:
        return str(e.get("title") or titles.get(e["id"]) or e["id"])

    items = [{"name": e.get("name") or e["item"], "count": e["count"]}
             for e in d["inventory"]["added"]]  # fmt: skip
    approval = [{"companion": e.get("companion"), "towards": e["towards"], "delta": e["delta"]}
                for e in d["approval"] if e.get("delta")]  # fmt: skip
    return {
        "summary": d["summary"],
        "quests_new": [title(e) for e in q["new"]],
        "quests_completed": [title(e) for e in q["completed"]],
        "level_ups": [
            {"name": m.get("name"), "level": m["changes"]["level"]["after"]}
            for m in party["changed"]
            if "level" in m["changes"]
        ],
        "joined": [m.get("name") for m in party["joined"]],
        "left": [m.get("name") for m in party["left"]],
        "deaths": [n for x in d["deaths"] if (n := x.get("name") or x.get("internal"))],
        "items": items[:INSTANT_ITEMS],
        "items_more": max(0, len(items) - INSTANT_ITEMS),
        "approval": approval[:INSTANT_ITEMS],
    }


def _cited(
    store: SessionStore, session_id: str
) -> tuple[str | None, dict[int, list[dict[str, Any]]]]:
    """The latest cronaca's file and its claims by the number of each transcript line they cite."""
    entry = drafts.latest(store, session_id, "cronaca")
    if entry is None:
        return None, {}
    try:
        found = journal.report(store, session_id, entry["file"])
    except (journal.JournalError, OSError):
        return entry["file"], {}
    out: dict[int, list[dict[str, Any]]] = {}
    for claim in found.claims:
        for ref in claim.known:
            k = sources.key(ref)
            if k and k[0] == "L":
                out.setdefault(k[1], []).append(
                    {"line": claim.line, "section": claim.section, "text": claim.text}
                )
    return entry["file"], out


def instant(store: SessionStore, session_id: str, t: float) -> dict[str, Any]:
    """One instant of a session (M3-14), ``t`` seconds from its start: the nearest snapshot and
    what changed since the one before it, the events and the transcript around it, and the
    claims of the latest cronaca that cite those lines."""
    d = lanes(store, session_id)
    start = intervals.parse(d["start"])
    assert start is not None
    when = start + datetime.timedelta(seconds=t)

    entries = store.snapshots.snapshots()
    ours = sorted(intervals.ours(entries, campaign.current_run(store.root, entries)),
                  key=lambda e: e["save_time"])  # fmt: skip
    snapshot = previous = changes = None
    times = [intervals.parse(e["save_time"]) or when for e in ours]  # ours() keeps timed ones
    if ours:
        i = min(range(len(ours)), key=lambda i: abs(times[i] - when))
        game, day = _clock(store, ours[i]["snapshot_id"])

        def snap(j: int) -> dict[str, Any]:
            return {
                "snapshot_id": ours[j]["snapshot_id"], "at": _iso(times[j]),
                "t": round((times[j] - start).total_seconds(), 3),
                "label": ours[j].get("session_label"),
            }  # fmt: skip

        snapshot = snap(i) | {"game_day": day, "game_time_s": game}
        if i > 0:
            previous = snap(i - 1)
            titles = ev_mod.quest_titles(store)
            changes = _changes(store, previous["snapshot_id"], snapshot["snapshot_id"], titles)

    near = [e for e in d["events"]
            if abs(e["t"] - t) <= INSTANT_EVENTS
            or (e["t_end"] is not None and e["t"] <= t <= e["t_end"])]  # fmt: skip

    file, cited = _cited(store, session_id)
    lines = []
    merged = tx.read_merged(store, session_id) if d["recording"] else None
    offset = d["recording"]["offset_s"] if d["recording"] else 0.0
    for line in (merged or {}).get("lines") or []:
        a, b = offset + line["start"], offset + line["end"]
        if b < t - INSTANT_SPEECH or a > t + INSTANT_SPEECH:
            continue
        k = sources.key(line["id"])
        lines.append({
            "id": line["id"], "track": line["track"], "player": line.get("player"),
            "username": line.get("username"), "t": round(a, 3), "end": round(b, 3),
            "start_s": line["start"], "text": line["text"],
            "cited": cited.get(k[1], []) if k else [],
        })  # fmt: skip
    return {
        "session_id": session_id, "t": t, "at": _iso(when),
        "snapshot": snapshot, "previous": previous, "changes": changes,
        "events": near, "speech": lines, "has_recording": d["recording"] is not None,
        "cronaca": file, "quest_titles": d["quest_titles"],
    }  # fmt: skip

"""Sessions worked out from what was played (M3-04, ADR-014): evenings without a session become
proposals; a session can be merged into another or split in two by hand.

**Sittings.** Snapshots of the campaign's playthrough with the same ``load_id`` form a sitting
(one load of the game); so does each Chronicle log folder. A log and a ``load_id`` are the same
sitting when one of the log's save markers falls within :data:`TOLERANCE` of one of the
snapshots' save times.

**Evenings.** Sittings less than :data:`intervals.EVENING_GAP` apart form an evening. Only what
no session holds counts: snapshots not inside any session (``snapshots_inside``) and logs neither
imported nor belonging to a session by time. Each such evening is a proposal, never a session
created by itself.

**Other campaigns' logs (M3-07).** The logger's folder is one for every campaign: a log that
:func:`bg3chronicles.sorting.foreign_logs` gives to another campaign of the library is passed in
``exclude`` and not proposed here.

**Dismissed evenings (M3-17).** An evening that should not become a session (a lone save, a test
log) can be dismissed: its key goes to ``sessions/dismissed.json`` and it is no longer proposed.
The key holds a digest of what the evening is made of, so when a save or a log joins it the key
changes and the evening is proposed again. Nothing but that file is written.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
from collections.abc import Collection
from typing import Any

from bg3chronicles import campaign
from bg3chronicles.schemas import SESSION_DISMISSED_SCHEMA_VERSION
from bg3chronicles.sessions import chronicle, intervals
from bg3chronicles.sessions.store import SessionError, SessionStore
from bg3chronicles.snapshots.store import _dump, iso_utc

TOLERANCE = datetime.timedelta(minutes=2)  # between the clocks of a log and a save (ADR-014)
_MATERIAL = ("recording", "transcript")
DISMISSED = "dismissed.json"


def _key(ev: _Unit) -> str:
    """The start in UTC and a digest of the evening's end, snapshots and logs."""
    parts = [intervals.iso_ms(ev.end), sorted(sid for _, sid in ev.snapshots), sorted(ev.logs)]
    digest = hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()[:6]
    return f"{ev.start.astimezone(datetime.UTC):%Y%m%dT%H%M%S}-{digest}"


class _Unit:
    """A sitting: its time span, its snapshots, its logs and their save markers."""

    def __init__(self, start: datetime.datetime, end: datetime.datetime) -> None:
        self.start, self.end = start, end
        self.snapshots: list[tuple[datetime.datetime, str]] = []
        self.logs: list[str] = []
        self.marks: list[datetime.datetime] = []

    def absorb(self, other: _Unit) -> None:
        self.start, self.end = min(self.start, other.start), max(self.end, other.end)
        self.snapshots += other.snapshots
        self.logs += other.logs
        self.marks += other.marks


def _free_snapshots(store: SessionStore) -> list[dict[str, Any]]:
    entries = store.snapshots.snapshots()
    run = campaign.current_run(store.root, entries)
    # a session's "before" is the last save of the evening before: it stays free to propose
    held: set[str] = set()
    for s in store.sessions():
        held.update(s.get("snapshots_inside") or [])
        held.update(v for v in (s.get("snapshot_after"),
                                (s.get("overrides") or {}).get("snapshot_after")) if v)  # fmt: skip
    return [e for e in intervals.ours(entries, run) if e["snapshot_id"] not in held]


def _units(
    store: SessionStore, root: str | os.PathLike[str] | None, exclude: Collection[str] = ()
) -> list[_Unit]:
    by_load: dict[str, _Unit] = {}
    units: list[_Unit] = []
    for e in _free_snapshots(store):
        when = intervals.parse(e["save_time"])
        assert when is not None  # ours() keeps only snapshots with a save time
        load = e.get("load_id")
        unit = by_load.get(load) if load else None
        if unit is None:
            unit = _Unit(when, when)
            units.append(unit)
            if load:
                by_load[load] = unit
        unit.absorb(_Unit(when, when))
        unit.snapshots.append((when, e["snapshot_id"]))
    for row in chronicle.available(store, root):
        first, last = intervals.parse(row["first"]), intervals.parse(row["last"])
        if row["session"] or row["proposed"] or first is None or last is None:
            continue
        if row["log"] in exclude:  # another campaign's (M3-07)
            continue
        log = _Unit(first, last)
        log.logs.append(row["log"])
        log.marks = [w for m in row["saves"] if (w := intervals.parse(m))]
        same = next((u for u in units if not u.logs and any(
            abs(m - w) <= TOLERANCE for m in log.marks for w, _ in u.snapshots)), None)  # fmt: skip
        if same is not None:
            same.absorb(log)
        else:
            units.append(log)
    return units


def evenings(
    store: SessionStore, root: str | os.PathLike[str] | None, exclude: Collection[str] = ()
) -> list[dict[str, Any]]:
    """Every evening without a session, dismissed or not, oldest first: ``key`` (the same
    while the evening is), ``start``, ``end``, ``played_on``, ``snapshots`` and ``logs`` in
    it, ``number`` (the next free one, the same for all: accepting in any order leaves no
    gap). Logs named in ``exclude`` (another campaign's, M3-07) are left out."""
    units = sorted(_units(store, root, exclude), key=lambda u: u.start)
    joined: list[_Unit] = []
    for u in units:
        if joined and u.start - joined[-1].end < intervals.EVENING_GAP:
            joined[-1].absorb(u)
        else:
            joined.append(u)
    numbers = [s["number"] for s in store.sessions()]
    nxt = max(numbers, default=0) + 1
    out = []
    for ev in joined:
        start = intervals.iso_ms(ev.start)
        out.append({
            "key": _key(ev),
            "start": start,
            "end": intervals.iso_ms(ev.end),
            "played_on": intervals.play_day(start),
            "snapshots": [sid for _, sid in sorted(ev.snapshots)],
            "logs": sorted(ev.logs),
            "number": nxt,
        })  # fmt: skip
    return out


def proposals(
    store: SessionStore, root: str | os.PathLike[str] | None, exclude: Collection[str] = ()
) -> list[dict[str, Any]]:
    """The evenings without a session that are not dismissed, as :func:`evenings`."""
    gone = _read_dismissed(store)
    return [p for p in evenings(store, root, exclude) if p["key"] not in gone]


# --------------------------------------------------------------------------- dismissed


def _read_dismissed(store: SessionStore) -> dict[str, dict[str, Any]]:
    """The dismissed keys and their entries; an unreadable file is an empty list."""
    try:
        data = json.loads((store.dir / DISMISSED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("schema_version") != SESSION_DISMISSED_SCHEMA_VERSION:
        return {}
    return {e["key"]: e for e in data.get("dismissed") or []
            if isinstance(e, dict) and isinstance(e.get("key"), str)}  # fmt: skip


def _write_dismissed(store: SessionStore, entries: dict[str, dict[str, Any]]) -> None:
    store.dir.mkdir(parents=True, exist_ok=True)
    rows = sorted(entries.values(), key=lambda e: e["key"])
    _dump({"schema_version": SESSION_DISMISSED_SCHEMA_VERSION, "dismissed": rows},
          store.dir / DISMISSED)  # fmt: skip


def dismissed(
    store: SessionStore, root: str | os.PathLike[str] | None, exclude: Collection[str] = ()
) -> list[dict[str, Any]]:
    """The dismissed evenings that are still the same, as :func:`evenings` with
    ``dismissed_at``. A key whose evening changed or became a session is not listed."""
    gone = _read_dismissed(store)
    return [p | {"dismissed_at": gone[p["key"]].get("dismissed_at")}
            for p in evenings(store, root, exclude) if p["key"] in gone]  # fmt: skip


def dismiss(
    store: SessionStore,
    key: str,
    root: str | os.PathLike[str] | None,
    exclude: Collection[str] = (),
) -> dict[str, Any]:
    """Stop proposing an evening; returns it with ``dismissed_at``."""
    found = next((p for p in proposals(store, root, exclude) if p["key"] == key), None)
    if found is None:
        raise SessionError("proposal_not_found", evening=key)
    entries = _read_dismissed(store)
    when = iso_utc(datetime.datetime.now(datetime.UTC))
    entries[key] = {"key": key, "played_on": found["played_on"], "start": found["start"],
                    "end": found["end"], "dismissed_at": when}  # fmt: skip
    _write_dismissed(store, entries)
    return found | {"dismissed_at": when}


def restore(store: SessionStore, key: str) -> None:
    """Propose a dismissed evening again."""
    entries = _read_dismissed(store)
    if entries.pop(key, None) is None:
        raise SessionError("dismissed_not_found", evening=key)
    _write_dismissed(store, entries)


def _covers(iv: dict[str, Any], start: str, end: str) -> bool:
    a, b = intervals.parse(iv.get("start")), intervals.parse(iv.get("end"))
    s, e = intervals.parse(start), intervals.parse(end)
    return None not in (a, b, s, e) and a <= s and b >= e  # type: ignore[operator]


def accept(
    store: SessionStore,
    key: str,
    root: str | os.PathLike[str] | None,
    cfg: campaign.CampaignConfig | None = None,
    number: int | None = None,
    exclude: Collection[str] = (),
) -> dict[str, Any]:
    """Create the session of a proposal, with its logs. When the derived interval would not
    hold the evening (two evenings on the same day), it is set by hand to the evening's."""
    found = next((p for p in proposals(store, root, exclude) if p["key"] == key), None)
    if found is None:
        raise SessionError("proposal_not_found", evening=key)
    s = store.create(number=number or found["number"], played_on=found["played_on"],
                     snapshot_before=None, snapshot_after=None)  # fmt: skip
    sid = s["session_id"]
    if found["logs"]:
        chronicle.import_logs(store, sid, root, found["logs"], cfg)
    if not _covers(store.get(sid)["interval"], found["start"], found["end"]):
        store.update(sid, interval={"start": found["start"], "end": found["end"]})
    return store.get(sid)


# --------------------------------------------------------------------------- by hand


def merge(store: SessionStore, keep: str, other: str,
          cfg: campaign.CampaignConfig | None = None) -> dict[str, Any]:  # fmt: skip
    """Merge ``other`` into ``keep``: its logs move over, the interval spans both, ``other``
    goes to the recycle bin. ``other`` must have no recording, transcript or drafts."""
    if keep == other:
        raise SessionError("session_merge_self", id=keep)
    a, b = store.get(keep), store.get(other)
    if any(b.get(k) for k in _MATERIAL) or b.get("drafts"):
        raise SessionError("session_merge_material", id=other)
    logs = {log["log"]: log for log in a.get("logs") or []}
    for log in b.get("logs") or []:
        src = chronicle.copy_path(store, other, log["log"])
        dst = chronicle.copy_path(store, keep, log["log"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_file():
            shutil.copyfile(src, dst)
        logs[log["log"]] = log
    span = [a["interval"], b["interval"]]
    starts = [w for iv in span if (w := intervals.parse(iv.get("start")))]
    ends = [w for iv in span if (w := intervals.parse(iv.get("end")))]
    store.delete(other)
    chronicle.events_path(store, other).unlink(missing_ok=True)
    store.set_stage(keep, "logs", [logs[k] for k in sorted(logs)])
    chronicle.rebuild(store, keep, cfg)
    if starts and ends:
        start, end = intervals.iso_ms(min(starts)), intervals.iso_ms(max(ends))
        if not _covers(store.get(keep)["interval"], start, end):
            store.update(keep, interval={"start": start, "end": end})
    return store.get(keep)


def split(store: SessionStore, session_id: str, at: str,
          cfg: campaign.CampaignConfig | None = None) -> dict[str, Any]:  # fmt: skip
    """Split a session at the time ``at``: it keeps what came before, a new session (the next
    number; the later sessions move up by one) gets what came after, logs included. Both
    intervals become set by hand. The recording must end before ``at`` and no log may span it.
    Returns the new session."""
    s = store.get(session_id)
    cut = intervals.parse(at)
    start, end = intervals.parse(s["interval"]["start"]), intervals.parse(s["interval"]["end"])
    if cut is None or start is None or end is None or not start < cut < end:
        raise SessionError("session_split_outside", at=at)
    rec = s.get("recording") or {}
    rec_start = intervals.parse(rec.get("start_time"))
    if rec_start is not None and rec_start + datetime.timedelta(
            seconds=float(rec.get("duration_s") or 0)) > cut:  # fmt: skip
        raise SessionError("session_split_recording", at=at)
    later: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    for log in s.get("logs") or []:
        first, last = intervals.parse(log["first"]), intervals.parse(log["last"])
        if first is not None and last is not None and first < cut < last:
            raise SessionError("session_split_log", log=log["log"])
        (later if first is not None and first >= cut else kept).append(log)
    cut_iso = intervals.iso_ms(cut)
    for e in sorted(store.sessions(), key=lambda e: -e["number"]):
        if e["number"] > s["number"]:
            store.update(e["session_id"], number=e["number"] + 1)
    store.update(session_id, interval={"start": s["interval"]["start"], "end": cut_iso})
    new = store.create(number=s["number"] + 1, played_on=intervals.play_day(cut_iso),
                       snapshot_before=None, snapshot_after=None)  # fmt: skip
    nid = new["session_id"]
    store.update(nid, interval={"start": cut_iso, "end": s["interval"]["end"]})
    for log in later:
        dst = chronicle.copy_path(store, nid, log["log"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(chronicle.copy_path(store, session_id, log["log"]), dst)
    if later:
        store.set_stage(session_id, "logs", kept)
        store.set_stage(nid, "logs", later)
        chronicle.rebuild(store, session_id, cfg)
        chronicle.rebuild(store, nid, cfg)
    return store.get(nid)

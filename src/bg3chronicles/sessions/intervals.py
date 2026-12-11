"""The time model of sessions (M3-01, ADR-014): a session is an interval of real time, a snapshot a
point; the snapshots "before", "after" and inside a session are derived from both.

Pure functions over the session data and the snapshot index entries; the store caches what they
return in ``sessions/index.json``.

Interval of a session, ``{start, end, precision, sources}`` (UTC with milliseconds):

- ``exact``: from the recording (its start to the end of its longest track) and the Chronicle logs
  (their first and last event, M3-08), whichever starts first and ends last, stretched to the
  last save of the same evening (saves less than :data:`EVENING_GAP` apart), never past the start
  of the next session. The Chronicle log (M3-08) will add its first and last event.
- ``saves``: no recording; the first and last save of the evening of ``played_on``, leaving out
  the saves inside the interval of a session with a recording or set by hand.
- ``day``: neither; ``start`` and ``end`` are null.
- set by hand: kept as given, ``"manual"`` among the sources.

Snapshots of a session, among those of the campaign's playthrough:

- inside: ``start <= save_time <= end + AFTER_MARGIN``, and before the next session starts;
- after: the last inside; before: the last saved before ``start`` (and before "after" when
  that one is chosen by hand);
- an ``override`` chosen by hand wins; with precision ``day`` only overrides count.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable
from typing import Any

from bg3chronicles.snapshots import other_run

AFTER_MARGIN = datetime.timedelta(minutes=15)  # the save on quitting, after the recording ends
EVENING_GAP = datetime.timedelta(hours=3)  # less than this between two saves: same evening
PRECISIONS = ("exact", "saves", "day")
NIGHT_HOURS = 6  # a save before 06:00 belongs to the evening before (M2-01)


def parse(iso: str | None) -> datetime.datetime | None:
    """A UTC time as written on disk (``Z`` or an offset); None for None or garbage."""
    if not iso:
        return None
    try:
        when = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=datetime.UTC)


def iso_ms(when: datetime.datetime) -> str:
    """UTC with milliseconds: ``2026-12-10T23:38:37.561Z``."""
    utc = when.astimezone(datetime.UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def play_day(iso: str | None) -> str | None:
    """The day of play of a save time: the local calendar day, where a save made after midnight
    but before 06:00 counts for the evening before."""
    when = parse(iso)
    if when is None:
        return None
    return (when.astimezone() - datetime.timedelta(hours=NIGHT_HOURS)).date().isoformat()


def evenings(times: Iterable[datetime.datetime]) -> list[list[datetime.datetime]]:
    """Times grouped into evenings: sorted, a new group after a gap of :data:`EVENING_GAP`."""
    out: list[list[datetime.datetime]] = []
    for when in sorted(times):
        if out and when - out[-1][-1] < EVENING_GAP:
            out[-1].append(when)
        else:
            out.append([when])
    return out


def ours(snapshots: list[dict[str, Any]], run: str | None) -> list[dict[str, Any]]:
    """The snapshots of the campaign's playthrough that have a save time, oldest first."""
    keep = [e for e in snapshots if parse(e.get("save_time"))]
    if run:
        keep = [e for e in keep if not other_run(e, {"run_id": run})]
    return sorted(keep, key=lambda e: (e["save_time"], e["snapshot_id"]))


def _manual(session: dict[str, Any]) -> dict[str, Any] | None:
    iv = session.get("interval") or {}
    return iv if "manual" in (iv.get("sources") or []) else None


def _spans(session: dict[str, Any]) -> list[tuple[datetime.datetime, datetime.datetime, str]]:
    """What was measured while playing: the recording and each Chronicle log, with the source."""
    out = []
    rec = session.get("recording") or {}
    start = parse(rec.get("start_time"))
    if start is not None:
        out.append((start, start + datetime.timedelta(seconds=float(rec.get("duration_s") or 0)),
                    "recording"))  # fmt: skip
    for log in session.get("logs") or []:
        first, last = parse(log.get("first")), parse(log.get("last"))
        if first is not None and last is not None:
            out.append((first, last, "log"))
    return out


def _recording_span(session: dict[str, Any]) -> tuple[datetime.datetime, datetime.datetime] | None:
    """The span of the recording and the logs together, or None without either."""
    spans = _spans(session)
    if not spans:
        return None
    return min(s[0] for s in spans), max(s[1] for s in spans)


def interval(
    session: dict[str, Any],
    saves: list[datetime.datetime],
    next_start: datetime.datetime | None = None,
) -> dict[str, Any]:
    """The interval of one session; ``saves`` are the save times of the playthrough."""
    manual = _manual(session)
    if manual is not None:
        return {k: manual.get(k) for k in ("start", "end", "precision", "sources")}
    span = _recording_span(session)
    if span is not None:
        start, end = span
        for when in sorted(saves):
            if when <= end:
                continue
            if when - end >= EVENING_GAP or (next_start and when >= next_start):
                break
            end = when
        sources = sorted({s[2] for s in _spans(session)}, key=("recording", "log").index)
        return {"start": iso_ms(start), "end": iso_ms(end), "precision": "exact",
                "sources": sources}  # fmt: skip
    day = [w for w in saves if play_day(iso_ms(w)) == session.get("played_on")]
    if day:
        evening = evenings(day)[-1]
        return {"start": iso_ms(evening[0]), "end": iso_ms(evening[-1]), "precision": "saves",
                "sources": ["saves"]}  # fmt: skip
    return {"start": None, "end": None, "precision": "day", "sources": []}


def derive(
    sessions: list[dict[str, Any]], snapshots: list[dict[str, Any]], run: str | None = None
) -> dict[str, dict[str, Any]]:
    """For every session id: ``interval``, ``snapshots_inside``, ``derived`` (before and after
    from the rules) and ``snapshot_before``/``snapshot_after`` (with the overrides)."""
    mine = ours(snapshots, run)
    saves = [w for e in mine if (w := parse(e["save_time"]))]
    # saves inside a recording or a hand-set interval are not another session's evening
    fixed = []
    for s in sessions:
        manual = _manual(s)
        span = _recording_span(s) if manual is None else (parse(manual.get("start")),
                                                         parse(manual.get("end")))  # fmt: skip
        if span is not None and span[0] is not None and span[1] is not None:
            fixed.append((span[0], span[1] + AFTER_MARGIN))
    free = [w for w in saves if not any(a <= w <= b for a, b in fixed)]
    # starts first: the end of a session stops at the start of the next one
    starts: dict[str, datetime.datetime | None] = {}
    for s in sessions:
        manual = _manual(s)
        span = _recording_span(s)
        if manual is not None:
            starts[s["session_id"]] = parse(manual.get("start"))
        elif span is not None:
            starts[s["session_id"]] = span[0]
        else:
            starts[s["session_id"]] = parse(interval(s, free)["start"])
    known = sorted(w for w in starts.values() if w is not None)
    out: dict[str, dict[str, Any]] = {}
    for s in sessions:
        sid = s["session_id"]
        mine_start = starts[sid]
        nxt = next((w for w in known if mine_start and w > mine_start), None)
        fixed_span = _manual(s) is not None or _recording_span(s) is not None
        iv = interval(s, saves if fixed_span else free, nxt)
        start, end = parse(iv["start"]), parse(iv["end"])
        over = s.get("overrides") or {}
        by_id = {e["snapshot_id"]: parse(e["save_time"]) for e in mine}
        forced_after = by_id.get(over.get("snapshot_after") or "")
        inside: list[str] = []
        before = None
        for e in mine:
            when = by_id[e["snapshot_id"]]
            assert when is not None
            if start is not None and end is not None:
                if when < start:
                    if forced_after is None or when < forced_after:
                        before = e["snapshot_id"]
                elif when <= end + AFTER_MARGIN and (nxt is None or when < nxt):
                    inside.append(e["snapshot_id"])
            elif forced_after is not None and when < forced_after:
                before = e["snapshot_id"]  # precision "day": before the "after" chosen by hand
        derived = {"snapshot_before": before, "snapshot_after": inside[-1] if inside else None}
        out[sid] = {
            "interval": iv,
            "snapshots_inside": inside,
            "derived": derived,
            **{k: over.get(k) or v for k, v in derived.items()},
        }
    return out


def overlaps(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two intervals with both ends known that share more than an instant."""
    a0, a1, b0, b1 = (parse(a.get("start")), parse(a.get("end")),
                      parse(b.get("start")), parse(b.get("end")))  # fmt: skip
    if None in (a0, a1, b0, b1):
        return False
    return bool(a0 < b1 and b0 < a1)  # type: ignore[operator]

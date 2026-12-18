"""Sorting by playthrough (M3-07): which campaign of the library a save or a Chronicle log
belongs to, and the playthroughs no campaign follows yet.

- **Saves** go by playthrough: ``run_id`` (``GameSessionID`` in ``meta.lsf``, M2-16) against the
  campaign's (``CampaignEntry.run_id``, a copy of ``campaign.current_run``).
- **Chronicle logs** have no ``run_id``. A log is another campaign's when one of its save markers
  falls within :data:`~bg3chronicles.sessions.evenings.TOLERANCE` of a snapshot of that campaign
  and of none of this one; a log without save markers, when it is within an evening
  (:data:`~bg3chronicles.sessions.intervals.EVENING_GAP`) of that campaign's snapshots and not of
  this one's. Otherwise it stays where it is proposed today: in every campaign.
- **Unknown playthroughs**: the ``run_id`` of saves in the game's folder that no campaign of the
  library follows (archived ones included) and that were not dismissed. Each is a proposal: a new
  campaign, or an existing campaign that has no playthrough yet.

Nothing here writes; the game's files are only read (their metadata, through the listing).
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable, Sequence
from typing import Any

from bg3chronicles.config import CampaignEntry
from bg3chronicles.save import SaveSummary
from bg3chronicles.sessions import intervals
from bg3chronicles.sessions.chronicle import Sitting

TOLERANCE = datetime.timedelta(minutes=2)  # as evenings.TOLERANCE (ADR-014)


def campaign_for_run(entries: Iterable[CampaignEntry], run_id: str | None) -> CampaignEntry | None:
    """The campaign following ``run_id``: a non-archived one first, else an archived one."""
    if not run_id:
        return None
    same = [e for e in entries if e.run_id == run_id]
    return next((e for e in same if not e.archived), same[0] if same else None)


def unknown_runs(
    saves: Iterable[SaveSummary], entries: Iterable[CampaignEntry], dismissed: Iterable[str] = ()
) -> list[dict[str, Any]]:
    """The playthroughs of ``saves`` no campaign follows, newest last save first: ``run_id``,
    ``leader`` and ``honour`` of the newest save, ``first_save``, ``last_save``, ``saves`` (how
    many), ``newest`` (folder of the newest save) and ``cover`` (folder of the newest save with
    a thumbnail, or None)."""
    known = {e.run_id for e in entries if e.run_id} | set(dismissed)
    groups: dict[str, list[SaveSummary]] = {}
    for s in saves:
        if s.run_id and s.run_id not in known and s.saved_at and not s.error:
            groups.setdefault(s.run_id, []).append(s)
    out: list[dict[str, Any]] = []
    for run, group in groups.items():
        group.sort(key=lambda s: (s.saved_at, s.folder))
        newest = group[-1]
        with_thumb = [s for s in group if s.thumbnail is not None]
        out.append({
            "run_id": run,
            "leader": newest.leader,
            "honour": newest.honour,
            "first_save": group[0].saved_at,
            "last_save": newest.saved_at,
            "saves": len(group),
            "newest": newest.folder,
            "cover": with_thumb[-1].folder if with_thumb else None,
        })  # fmt: skip
    out.sort(key=lambda p: str(p["last_save"]), reverse=True)
    return out


def _times(snapshots: Iterable[dict[str, Any]]) -> list[datetime.datetime]:
    return sorted(w for e in snapshots if (w := intervals.parse(e.get("save_time"))))


def _matches(marks: Sequence[datetime.datetime], times: Sequence[datetime.datetime]) -> bool:
    return any(abs(m - t) <= TOLERANCE for m in marks for t in times)


def _near(first: datetime.datetime, last: datetime.datetime,
          times: Sequence[datetime.datetime]) -> bool:  # fmt: skip
    gap = intervals.EVENING_GAP
    return any(first - gap < t < last + gap for t in times)


def foreign_logs(
    sittings: Iterable[Sitting],
    own: Iterable[dict[str, Any]],
    others: Iterable[Iterable[dict[str, Any]]],
) -> set[str]:
    """The logs (sitting names) that belong to another campaign: ``own`` are this campaign's
    snapshots, ``others`` the snapshots of each other campaign (index entries, with
    ``save_time``)."""
    mine = _times(own)
    theirs = [t for t in (_times(o) for o in others) if t]
    out: set[str] = set()
    for sit in sittings:
        marks = [w for m in sit.saves if (w := intervals.parse(m))]
        if marks:
            if not _matches(marks, mine) and any(_matches(marks, t) for t in theirs):
                out.add(sit.name)
            continue
        first, last = intervals.parse(sit.first), intervals.parse(sit.last)
        if first is None or last is None:
            continue
        if not _near(first, last, mine) and any(_near(first, last, t) for t in theirs):
            out.add(sit.name)
    return out

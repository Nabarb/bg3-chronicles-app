"""Play sessions of a campaign (M2-01): the snapshots before and after, and later the
recording, its transcript and the drafts of the journal.

Layout under the campaign folder::

    sessions/<session id>/session.json
    sessions/index.json      # derived from the session.json files only: rebuildable

A session points to snapshots by id and never copies them; a snapshot deleted afterwards
leaves a dangling id, which :meth:`SessionStore.sessions` reports as missing. The stages after
the snapshots (``recording``, ``transcript``, ``drafts``) are filled in by M2-02 onwards; until
then they are null or empty.
"""

from __future__ import annotations

import datetime
import json
import re
import shutil
from pathlib import Path
from typing import Any

import send2trash

from bg3chronicles import campaign
from bg3chronicles.schemas import SESSION_INDEX_SCHEMA_VERSION, SESSION_SCHEMA_VERSION
from bg3chronicles.snapshots import SnapshotStore, other_run, same_run
from bg3chronicles.snapshots.store import _dump, iso_utc

SESSION = "session.json"
DIR = "sessions"
INDEX = "index.json"
STAGES = ("snapshots", "recording", "transcript", "drafts")
_INDEX_FIELDS = (
    "session_id", "number", "label", "played_on", "snapshot_before", "snapshot_after",
    "recording", "transcript", "drafts",
)  # fmt: skip
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LABEL_NUMBER = re.compile(r"(\d+)\s*$")
MAX_LABEL = 80
_UNSET: Any = object()


class SessionError(Exception):
    """A session operation that cannot be done; ``code`` and ``params`` as in the API."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


NIGHT_HOURS = 6  # a save before 06:00 belongs to the evening before


def play_day(iso: str | None) -> str | None:
    """The day of play of a save time (UTC, as snapshots record it): the local calendar day,
    where a save made after midnight but before 06:00 counts for the evening before."""
    if not iso:
        return None
    when = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    return (when - datetime.timedelta(hours=NIGHT_HOURS)).date().isoformat()


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data


class SessionStore:
    def __init__(self, snapshots: SnapshotStore) -> None:
        self.snapshots = snapshots
        self.root = snapshots.root
        self.dir = self.root / DIR
        self.index_path = self.dir / INDEX

    @classmethod
    def open(cls, snapshots: SnapshotStore) -> SessionStore:
        """Open the sessions of a campaign; rebuild the index if it is missing or unreadable.
        Nothing is written to a campaign without sessions."""
        store = cls(snapshots)
        if store.dir.is_dir():
            try:
                store._read_index()
            except (OSError, ValueError, KeyError):
                store.rebuild_index()
        return store

    # ------------------------------------------------------------------ index

    def _read_index(self) -> list[dict[str, Any]]:
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        if data.get("schema_version") != SESSION_INDEX_SCHEMA_VERSION:
            raise ValueError("index schema")
        return list(data["sessions"])

    def _sessions(self) -> list[dict[str, Any]]:
        out = []
        for d in sorted(self.dir.iterdir()) if self.dir.is_dir() else []:
            if d.name.startswith(".") or not d.is_dir():
                continue
            data = _read(d / SESSION)
            if data and data.get("schema_version") == SESSION_SCHEMA_VERSION:
                out.append(data)
        return out

    def _write_index(self, sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        entries = [{k: s.get(k) for k in _INDEX_FIELDS} for s in sessions]
        entries.sort(key=lambda e: (e["number"], e["played_on"] or "", e["session_id"]))
        self.dir.mkdir(parents=True, exist_ok=True)
        _dump({"schema_version": SESSION_INDEX_SCHEMA_VERSION, "sessions": entries},
              self.index_path)  # fmt: skip
        return entries

    def rebuild_index(self) -> list[dict[str, Any]]:
        """Rewrite ``sessions/index.json`` from the ``session.json`` files."""
        return self._write_index(self._sessions())

    def _entries(self) -> list[dict[str, Any]]:
        if not self.dir.is_dir():
            return []
        try:
            return self._read_index()
        except (OSError, ValueError, KeyError):
            return self.rebuild_index()

    def sessions(self) -> list[dict[str, Any]]:
        """Index entries by number, each with ``stages``: which steps are done, and the ids of
        snapshots it points to that no longer exist (``missing``)."""
        known = {e["snapshot_id"] for e in self.snapshots.snapshots()}
        return [self._with_stages(e, known) for e in self._entries()]

    @staticmethod
    def _with_stages(entry: dict[str, Any], known: set[str]) -> dict[str, Any]:
        ids = [entry.get("snapshot_before"), entry.get("snapshot_after")]
        missing = [i for i in ids if i and i not in known]
        stages = {
            "snapshots": all(i and i in known for i in ids),
            "recording": entry.get("recording") is not None,
            "transcript": entry.get("transcript") is not None,
            "drafts": bool(entry.get("drafts")),
        }
        return {**entry, "stages": stages, "missing": missing}

    def get(self, session_id: str) -> dict[str, Any]:
        """``session.json`` of a known session, with ``stages`` and ``missing``."""
        self._require(session_id)
        data = _read(self.path(session_id) / SESSION)
        if data is None:
            raise SessionError("session_not_found", id=session_id)
        known = {e["snapshot_id"] for e in self.snapshots.snapshots()}
        return self._with_stages(data, known)

    def path(self, session_id: str) -> Path:
        return self.dir / session_id

    def _require(self, session_id: str) -> None:
        if not any(e["session_id"] == session_id for e in self._entries()):
            raise SessionError("session_not_found", id=session_id)

    # ------------------------------------------------------------------ proposals

    def _state(self, snapshot_id: str) -> dict[str, Any] | None:
        return _read(self.snapshots.path(snapshot_id) / "state.json")

    def _same_run(self, before: str, after: str) -> bool:
        b_state, a_state = self._state(before), self._state(after)
        return (
            b_state is not None
            and a_state is not None
            and same_run(
                (self.snapshots.meta(before), b_state), (self.snapshots.meta(after), a_state)
            )
        )

    def propose(self) -> dict[str, Any]:
        """Defaults for a new session: the latest snapshot of the campaign's playthrough as
        "after" (snapshots of another ``run_id`` are skipped, M2-16); as "before", the "after"
        of the last session when it is an earlier snapshot of the same playthrough, else the
        snapshot just before "after" when it can be from the same playthrough (as the export
        does); the next number and the day of the "after" save."""
        entries = self.snapshots.snapshots()
        run = campaign.current_run(self.root, entries)
        ours = [e for e in entries if not other_run(e, {"run_id": run})] or entries
        after = ours[-1]["snapshot_id"] if ours else None
        before = None
        if after is not None:
            order = {e["snapshot_id"]: i for i, e in enumerate(ours)}
            sessions = self._entries()
            last: str | None = sessions[-1].get("snapshot_after") if sessions else None
            candidates = [last] if last is not None and last in order else []
            candidates = [c for c in candidates if order[c] < order[after]]
            if len(ours) > 1:
                candidates.append(ours[-2]["snapshot_id"])
            before = next((c for c in candidates if self._same_run(c, after)), None)
        numbers = [e["number"] for e in self._entries()]
        if numbers:
            number = max(numbers) + 1
        else:
            label = (ours[-1].get("session_label") or "") if ours else ""
            m = _LABEL_NUMBER.search(label)
            number = int(m.group(1)) if m else 1
        played_on = play_day(ours[-1].get("save_time")) if ours else None
        return {
            "number": number,
            "played_on": played_on or datetime.date.today().isoformat(),
            "snapshot_before": before,
            "snapshot_after": after,
        }

    # ------------------------------------------------------------------ create, edit, delete

    def _check(self, data: dict[str, Any], session_id: str | None) -> None:
        number = data["number"]
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise SessionError("session_bad_number", number=number)
        if any(e["number"] == number and e["session_id"] != session_id for e in self._entries()):
            raise SessionError("session_duplicate_number", number=number)
        played = data["played_on"]
        try:
            ok = bool(_DATE.match(played)) and bool(datetime.date.fromisoformat(played))
        except (TypeError, ValueError):
            ok = False
        if not ok:
            raise SessionError("session_bad_date", date=played)
        label = data.get("label")
        if label is not None and len(label) > MAX_LABEL:
            raise SessionError("session_label_too_long", max=MAX_LABEL)
        known = {e["snapshot_id"]: e for e in self.snapshots.snapshots()}
        for key in ("snapshot_before", "snapshot_after"):
            sid = data.get(key)
            if sid is not None and sid not in known:
                raise SessionError("snapshot_not_found", id=sid)
        before, after = data.get("snapshot_before"), data.get("snapshot_after")
        if before is not None and before == after:
            raise SessionError("session_same_snapshot", id=before)
        if (
            before
            and after
            and (known[before]["save_time"] or "") > (known[after]["save_time"] or "")
        ):
            raise SessionError("session_snapshots_order", before=before, after=after)

    def _new_id(self, number: int, played_on: str) -> str:
        base = f"{played_on}_s{number:02d}"
        sid, n = base, 2
        while (self.dir / sid).exists():
            sid, n = f"{base}-{n}", n + 1
        return sid

    def create(
        self,
        *,
        number: int | None = None,
        label: str | None = None,
        played_on: str | None = None,
        snapshot_before: str | None = _UNSET,
        snapshot_after: str | None = _UNSET,
    ) -> dict[str, Any]:
        """Create a session; what is not given comes from :meth:`propose`."""
        proposal = self.propose()
        data: dict[str, Any] = {
            "schema_version": SESSION_SCHEMA_VERSION,
            "session_id": "",
            "number": proposal["number"] if number is None else number,
            "label": (label or "").strip() or None,
            "played_on": played_on or proposal["played_on"],
            "created_at": iso_utc(datetime.datetime.now(datetime.UTC)),
            "snapshot_before": (
                proposal["snapshot_before"] if snapshot_before is _UNSET else snapshot_before
            ),
            "snapshot_after": (
                proposal["snapshot_after"] if snapshot_after is _UNSET else snapshot_after
            ),
            "recording": None,
            "transcript": None,
            "drafts": [],
        }
        self._check(data, None)
        data["session_id"] = sid = self._new_id(data["number"], data["played_on"])
        self.path(sid).mkdir(parents=True)
        _dump(data, self.path(sid) / SESSION)
        self._write_index(self._sessions())
        return self.get(sid)

    def update(self, session_id: str, **changes: Any) -> dict[str, Any]:
        """Change ``number``, ``label``, ``played_on``, ``snapshot_before`` or
        ``snapshot_after`` (None clears a snapshot). The folder keeps its id."""
        current = self.get(session_id)
        data = {k: v for k, v in current.items() if k not in ("stages", "missing")}
        for key in ("number", "label", "played_on", "snapshot_before", "snapshot_after"):
            if key in changes:
                data[key] = changes[key]
        if "label" in changes:
            data["label"] = (changes["label"] or "").strip() or None
        self._check(data, session_id)
        _dump(data, self.path(session_id) / SESSION)
        self._write_index(self._sessions())
        return self.get(session_id)

    def set_stage(self, session_id: str, key: str, value: Any) -> dict[str, Any]:
        """Record the result of a later stage (``recording``, ``transcript``, ``drafts``) in
        ``session.json``; used by the stage modules, not by the API directly."""
        if key not in ("recording", "transcript", "drafts"):
            raise ValueError(key)
        current = self.get(session_id)
        data = {k: v for k, v in current.items() if k not in ("stages", "missing")}
        data[key] = value
        _dump(data, self.path(session_id) / SESSION)
        self._write_index(self._sessions())
        return self.get(session_id)

    def delete(self, session_id: str) -> bool:
        """Remove a session folder (to the recycle bin when possible); True if it was moved to
        the recycle bin. The snapshots it points to are kept."""
        self._require(session_id)
        folder = self.path(session_id)
        try:
            send2trash.send2trash(folder)
            trashed = True
        except (OSError, send2trash.TrashPermissionError):
            shutil.rmtree(folder)
            trashed = False
        self._write_index(self._sessions())
        return trashed

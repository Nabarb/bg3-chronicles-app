"""Play sessions of a campaign (M2-01): an interval of real time with the snapshots before,
inside and after it, the recording, its transcript and the drafts of the journal.

Layout under the campaign folder::

    sessions/<session id>/session.json
    sessions/<session id>/session.v1.json   # the file before the migration to schema 2
    sessions/index.json      # derived from the session.json files and the snapshots: rebuildable

Since schema 2 (M3-01, ADR-014) "before" and "after" are derived from the session's interval
and the snapshots' save times (:mod:`bg3chronicles.sessions.intervals`); ``session.json`` keeps
only the ``overrides`` chosen by hand and, when set by hand, the interval. The derived values
live in the index, which is rebuilt whenever the snapshots or a ``session.json`` change.

A session points to snapshots by id and never copies them; an override to a snapshot deleted
afterwards is reported as missing.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import send2trash

from bg3chronicles import atomic, campaign
from bg3chronicles.schemas import SESSION_INDEX_SCHEMA_VERSION, SESSION_SCHEMA_VERSION
from bg3chronicles.sessions import intervals
from bg3chronicles.snapshots import SnapshotStore, other_run, same_run
from bg3chronicles.snapshots.store import _dump, iso_utc

SESSION = "session.json"
SESSION_V1 = "session.v1.json"
DIR = "sessions"
INDEX = "index.json"
LOCK = ".lock"
STAGES = ("snapshots", "recording", "transcript", "drafts")
_INDEX_FIELDS = (
    "session_id", "number", "label", "played_on", "overrides", "recording", "transcript",
    "drafts",
)  # fmt: skip
_DERIVED = ("interval", "snapshots_inside", "derived", "snapshot_before", "snapshot_after")
_NOT_STORED = ("stages", "missing", "snapshots_inside", "derived", "snapshot_before",
               "snapshot_after")  # fmt: skip
_SNAP_KEYS = ("snapshot_before", "snapshot_after")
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


NIGHT_HOURS = intervals.NIGHT_HOURS
play_day = intervals.play_day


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
            store.migrate()
            store._entries()
        return store

    # ------------------------------------------------------------------ migration

    def migrate(self) -> list[str]:
        """Bring every ``session.json`` of schema 1 to schema 2 (ADR-014), keeping the old file
        as ``session.v1.json``: "before" and "after" become derived, and where the derived value
        differs from the one chosen in schema 1 the old one becomes an override, so every
        session keeps its snapshots. A snapshot left empty in schema 1 takes the derived one.
        Returns the ids of the sessions migrated."""
        old: list[tuple[Path, dict[str, Any]]] = []
        for d in sorted(self.dir.iterdir()) if self.dir.is_dir() else []:
            data = _read(d / SESSION) if d.is_dir() and not d.name.startswith(".") else None
            if data and data.get("schema_version") == 1:
                old.append((d, data))
        if not old:
            return []
        wanted: dict[str, dict[str, Any]] = {}
        for d, data in old:
            if not (d / SESSION_V1).exists():
                (d / SESSION_V1).write_bytes((d / SESSION).read_bytes())
            wanted[data["session_id"]] = {k: data.get(k) for k in _SNAP_KEYS}
            new = {k: v for k, v in data.items() if k not in _SNAP_KEYS}
            new.update(schema_version=SESSION_SCHEMA_VERSION, interval=None,
                       overrides=dict.fromkeys(_SNAP_KEYS), logs=[])  # fmt: skip
            _dump(new, d / SESSION)
        derived = self._derive(self._sessions())
        for d, data in old:
            sid = data["session_id"]
            new = _read(d / SESSION) or {}
            new["overrides"] = {
                k: v if v and v != derived[sid]["derived"][k] else None
                for k, v in wanted[sid].items()
            }
            new["interval"] = derived[sid]["interval"]
            _dump(new, d / SESSION)
        self.rebuild_index()
        return [data["session_id"] for _, data in old]

    # ------------------------------------------------------------------ index

    def _run(self) -> str | None:
        return campaign.current_run(self.root, self.snapshots.snapshots())

    def _derive(self, sessions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        return intervals.derive(sessions, self.snapshots.snapshots(), self._run())

    def _key(self) -> str:
        """What the derived values depend on: the snapshots, the playthrough and every
        ``session.json``. A different key means a stale index."""
        snaps = [(e["snapshot_id"], e.get("save_time"), e.get("run_id"))
                 for e in self.snapshots.snapshots()]  # fmt: skip
        files = []
        for d in sorted(self.dir.iterdir()) if self.dir.is_dir() else []:
            try:
                files.append((d.name, (d / SESSION).stat().st_mtime_ns))
            except OSError:
                continue
        raw = json.dumps([snaps, self._run(), files])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def _read_index(self) -> list[dict[str, Any]]:
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        if data.get("schema_version") != SESSION_INDEX_SCHEMA_VERSION:
            raise ValueError("index schema")
        if data.get("key") != self._key():
            raise ValueError("stale index")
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
        derived = self._derive(sessions)
        entries = [{**{k: s.get(k) for k in _INDEX_FIELDS}, **derived[s["session_id"]]}
                   for s in sessions]  # fmt: skip
        entries.sort(key=lambda e: (e["number"], e["played_on"] or "", e["session_id"]))
        self.dir.mkdir(parents=True, exist_ok=True)
        _dump({"schema_version": SESSION_INDEX_SCHEMA_VERSION, "key": self._key(),
               "sessions": entries}, self.index_path)  # fmt: skip
        return entries

    def rebuild_index(self) -> list[dict[str, Any]]:
        """Rewrite ``sessions/index.json`` from the ``session.json`` files and the snapshots."""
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
        """``session.json`` of a known session with the derived values (``interval``,
        ``snapshots_inside``, ``derived``, and ``snapshot_before``/``snapshot_after`` with the
        overrides), ``stages`` and ``missing``."""
        entry = next((e for e in self._entries() if e["session_id"] == session_id), None)
        data = _read(self.path(session_id) / SESSION) if entry else None
        if entry is None or data is None:
            raise SessionError("session_not_found", id=session_id)
        known = {e["snapshot_id"] for e in self.snapshots.snapshots()}
        return self._with_stages({**data, **{k: entry[k] for k in _DERIVED}}, known)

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

    def _check(self, data: dict[str, Any], session_id: str | None) -> dict[str, Any]:
        """Validate a session about to be written; return its derived values."""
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
        for sid in (data.get("overrides") or {}).values():
            if sid is not None and sid not in known:
                raise SessionError("snapshot_not_found", id=sid)
        others = [s for s in self._sessions() if s["session_id"] != session_id]
        iv = data.get("interval") or {}
        if "manual" in (iv.get("sources") or []):
            start, end = intervals.parse(iv.get("start")), intervals.parse(iv.get("end"))
            if start is None or end is None or end < start:
                raise SessionError("session_bad_interval", start=iv.get("start"),
                                   end=iv.get("end"))  # fmt: skip
        mine = {**data, "session_id": session_id or "<new>"}
        derived = self._derive([*others, mine])
        if "manual" in (iv.get("sources") or []):
            # the others as they are now: a hand-set interval would take their saves over
            before_edit = self._derive(others)
            for other in others:
                if intervals.overlaps(derived[mine["session_id"]]["interval"],
                                      before_edit[other["session_id"]]["interval"]):  # fmt: skip
                    raise SessionError("session_overlap", other=other["session_id"])
        result = derived[mine["session_id"]]
        before, after = result["snapshot_before"], result["snapshot_after"]
        if before is not None and before == after:
            raise SessionError("session_same_snapshot", id=before)
        if (
            before in known
            and after in known
            and (known[before]["save_time"] or "") > (known[after]["save_time"] or "")
        ):
            raise SessionError("session_snapshots_order", before=before, after=after)
        return result

    def _settle(self, data: dict[str, Any], session_id: str | None) -> None:
        """Validate, drop overrides equal to the derived value, cache the derived interval."""
        result = self._check(data, session_id)
        over = data.get("overrides") or {}
        data["overrides"] = {k: over.get(k) if over.get(k) != result["derived"][k] else None
                             for k in _SNAP_KEYS}  # fmt: skip
        data["interval"] = result["interval"]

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
        """Create a session; number and day not given come from :meth:`propose`. Snapshots
        not given are derived; only where nothing can be derived (no recording and no save on
        that day) do the proposed ones become overrides."""
        proposal = self.propose()
        data: dict[str, Any] = {
            "schema_version": SESSION_SCHEMA_VERSION,
            "session_id": "",
            "number": proposal["number"] if number is None else number,
            "label": (label or "").strip() or None,
            "played_on": played_on or proposal["played_on"],
            "created_at": iso_utc(datetime.datetime.now(datetime.UTC)),
            "interval": None,
            "overrides": {
                "snapshot_before": None if snapshot_before is _UNSET else snapshot_before,
                "snapshot_after": None if snapshot_after is _UNSET else snapshot_after,
            },
            "logs": [],
            "recording": None,
            "transcript": None,
            "drafts": [],
        }
        given = {"snapshot_before": snapshot_before, "snapshot_after": snapshot_after}
        others = self._sessions()
        derived = self._derive([*others, {**data, "session_id": "<new>"}])["<new>"]
        if derived["interval"]["precision"] == "day":
            for key, value in given.items():
                if value is _UNSET:
                    data["overrides"][key] = proposal[key]
        self._settle(data, None)
        data["session_id"] = sid = self._new_id(data["number"], data["played_on"])
        self.path(sid).mkdir(parents=True)
        _dump(data, self.path(sid) / SESSION)
        self._write_index(self._sessions())
        return self.get(sid)

    def update(self, session_id: str, **changes: Any) -> dict[str, Any]:
        """Change ``number``, ``label``, ``played_on``, ``snapshot_before`` or ``snapshot_after``
        (an override; None goes back to the derived snapshot), or ``interval`` (``{start,
        end}`` set by hand; None goes back to the derived interval). The folder keeps its id."""
        with atomic.lock(self.dir / LOCK):  # the MCP server writes too (M4-13)
            current = self.get(session_id)
            data = {k: v for k, v in current.items() if k not in _NOT_STORED}
            for key in ("number", "label", "played_on"):
                if key in changes:
                    data[key] = changes[key]
            if "label" in changes:
                data["label"] = (changes["label"] or "").strip() or None
            data["overrides"] = dict(data.get("overrides") or dict.fromkeys(_SNAP_KEYS))
            for key in _SNAP_KEYS:
                if key in changes:
                    data["overrides"][key] = changes[key]
            if "interval" in changes:
                iv = changes["interval"]
                if iv is None:
                    data["interval"] = None
                else:
                    old = current["interval"]
                    precision = old["precision"] if old["precision"] != "day" else "exact"
                    data["interval"] = {"start": iv.get("start"), "end": iv.get("end"),
                                        "precision": precision, "sources": ["manual"]}  # fmt: skip
                    for key in ("start", "end"):
                        when = intervals.parse(iv.get(key))
                        if when is not None:
                            data["interval"][key] = intervals.iso_ms(when)
            self._settle(data, session_id)
            _dump(data, self.path(session_id) / SESSION)
            self._write_index(self._sessions())
        return self.get(session_id)

    def set_stage(self, session_id: str, key: str, value: Any) -> dict[str, Any]:
        """Record the result of a later stage (``recording``, ``transcript``, ``drafts``) in
        ``session.json``; used by the stage modules, not by the API directly."""
        if key not in ("recording", "transcript", "drafts", "logs"):
            raise ValueError(key)
        with atomic.lock(self.dir / LOCK):  # the MCP server writes too (M4-13)
            current = self.get(session_id)
            data = {k: v for k, v in current.items() if k not in _NOT_STORED}
            data[key] = value
            others = [x for x in self._sessions() if x["session_id"] != session_id]
            data["interval"] = self._derive([*others, data])[session_id]["interval"]  # a new stage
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

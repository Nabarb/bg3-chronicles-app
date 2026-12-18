"""Snapshot store of a campaign (ADR-006): each snapshot keeps a copy of the save, its hash,
its thumbnail and the extracted state.

Layout under the campaign folder::

    snapshots/<snapshot id>/meta.json
    snapshots/<snapshot id>/save/<save>.lsv
    snapshots/<snapshot id>/thumbnail.webp
    snapshots/<snapshot id>/state.json (+ state_text.json, dialogs_text.json, characters.json)
    snapshots/<snapshot id>/portraits.json, portraits/<template>.webp (M1-28)
    index.json        # derived from the meta.json files only: rebuildable byte for byte

An import works in ``snapshots/.importing-*`` and renames the folder when complete, so a crash
or a cancellation never leaves a half snapshot in the index. The original save is only read.

A snapshot can be deleted (to the recycle bin when the system has one, M1-26) and regenerated:
extracted again from its own copy of the save with the current parser and lookup tables, the
copy and its hash unchanged (M1-27). A regeneration writes in ``snapshots/.regenerating-*`` and
swaps the outputs in only when the extraction succeeded.

``meta.json`` records the playthrough (``run_id``, from ``GameSessionID`` in the save's
``meta.lsf``) and the load (``load_id``, from ``GameID``), M2-16. Snapshots imported before
that get both from their copy of the save when the store opens, and again on regeneration.

Since M3-01 (ADR-014) ``meta.json`` also says where the snapshot came from (``origin``:
``import``, ``zip``, ``capture``, ``capture_log``; missing means ``import``) and copies the game
clock of ``state.json`` (``game_time_s``, ``game_day``), so the index can place snapshots on
both clocks; snapshots made before get the copy when the store opens.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import send2trash

from bg3chronicles.fileshare import open_shared
from bg3chronicles.jobs import CancelToken, Job, ProgressFn, no_progress
from bg3chronicles.save import (
    PORTRAITS_DIR,
    PORTRAITS_INDEX,
    extract_state,
    read_summary,
    read_thumbnail,
    write_outputs,
)
from bg3chronicles.schemas import SNAPSHOT_INDEX_SCHEMA_VERSION, SNAPSHOT_META_SCHEMA_VERSION

META = "meta.json"
INDEX = "index.json"
OUTPUTS = ("state.json", "state_text.json", "dialogs_text.json", "characters.json", PORTRAITS_INDEX)
OUTPUT_DIRS = (PORTRAITS_DIR,)
_WORK = (".importing-", ".regenerating-")  # work folders of interrupted operations
_CHUNK = 1 << 20
_INDEX_FIELDS = (
    "snapshot_id", "save_time", "session_label", "save_name", "game_version", "lsv_sha256",
    "honour", "party_level", "run_id", "load_id", "game_time_s", "game_day", "origin",
)  # fmt: skip
_SAVE_IDS = ("run_id", "load_id", "leader")  # read from the copy's meta.lsf
_CLOCK = ("game_time_s", "game_day")  # copied from state.json (M3-01)
ORIGINS = ("import", "zip", "capture", "capture_log")


@dataclass(frozen=True)
class ImportResult:
    """``status`` is ``imported``, or ``duplicate`` when a snapshot with the same hash exists
    (then nothing was written and ``meta`` is the existing snapshot's)."""

    status: Literal["imported", "duplicate", "regenerated"]
    meta: dict[str, Any]


class SnapshotError(Exception):
    """A snapshot operation that cannot be done; ``code`` and ``params`` as in the API."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


def iso_utc(dt: datetime.datetime | None) -> str | None:
    """How snapshots record times (``save_time``, ``created_at``): UTC, to the second."""
    return dt.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def slug(label: str) -> str:
    s = re.sub(r"[^0-9a-z]+", "-", label.lower()).strip("-")
    return s[:40]


def _dump(obj: Any, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def other_run(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether two snapshots (``meta.json`` or index entries) are known to be from different
    playthroughs: both have a ``run_id`` and they differ."""
    return bool(a.get("run_id") and b.get("run_id") and a["run_id"] != b["run_id"])


def same_run(
    before: tuple[dict[str, Any], dict[str, Any]], after: tuple[dict[str, Any], dict[str, Any]]
) -> bool:
    """Whether the earlier snapshot can be from the same playthrough as the later one. When
    both record a ``run_id`` (M2-16) it decides; otherwise: same Honour Mode setting and no
    less play time. A campaign folder may hold saves of other runs."""
    (b_meta, b_state), (a_meta, a_state) = before, after
    if b_meta.get("run_id") and a_meta.get("run_id"):
        return bool(b_meta["run_id"] == a_meta["run_id"])
    return bool(b_meta.get("honour")) == bool(a_meta.get("honour")) and (
        b_state.get("game_time_s") or 0
    ) <= (a_state.get("game_time_s") or 0)


class SnapshotStore:
    def __init__(self, root: str | os.PathLike[str], campaign_id: str | None = None) -> None:
        self.root = Path(root)
        self.campaign_id = campaign_id
        self.dir = self.root / "snapshots"
        self.index_path = self.root / INDEX

    @classmethod
    def open(cls, root: str | os.PathLike[str], campaign_id: str | None = None) -> SnapshotStore:
        """Open (or create) the store: remove leftovers of interrupted imports and rebuild
        ``index.json`` if it is missing or unreadable."""
        store = cls(root, campaign_id)
        store.dir.mkdir(parents=True, exist_ok=True)
        for d in store.dir.iterdir():
            if d.is_dir() and d.name.startswith(_WORK):
                shutil.rmtree(d, ignore_errors=True)
        changed = store.backfill_save_ids()
        changed = store.backfill_game_clock() or changed
        try:
            store._read_index()
        except (OSError, ValueError):
            changed = True
        if changed:
            store.rebuild_index()
        return store

    def _save_ids(self, folder: Path, meta: dict[str, Any]) -> dict[str, Any]:
        """``run_id``, ``load_id`` and ``leader`` read from the snapshot's copy of the save
        (all None when the copy is missing or unreadable)."""
        lsv = folder / str(meta.get("lsv_file") or "")
        if not meta.get("lsv_file") or not lsv.is_file():
            return dict.fromkeys(_SAVE_IDS)
        s = read_summary(lsv)
        return {"run_id": s.run_id, "load_id": s.load_id, "leader": s.leader}

    def backfill_save_ids(self) -> bool:
        """Add ``run_id``, ``load_id`` and ``leader`` to the ``meta.json`` of snapshots
        imported before M2-16, from their copy of the save (only ``meta.lsf`` is read).
        Recorded even when None, so each snapshot is read once. True if any file changed."""
        changed = False
        for meta in self._metas():
            if all(k in meta for k in _SAVE_IDS):
                continue
            folder = self.path(meta["snapshot_id"])
            ids = self._save_ids(folder, meta)
            try:
                _dump({**meta, **{k: meta.get(k, v) for k, v in ids.items()}}, folder / META)
            except OSError:  # a read-only folder: try again next time
                continue
            changed = True
        return changed

    @staticmethod
    def _game_clock(folder: Path) -> dict[str, Any]:
        """``game_time_s`` and ``game_day`` of a snapshot's ``state.json`` (None if unknown)."""
        try:
            state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return dict.fromkeys(_CLOCK)
        return {k: state.get(k) if isinstance(state, dict) else None for k in _CLOCK}

    def backfill_game_clock(self) -> bool:
        """Copy the game clock of ``state.json`` into the ``meta.json`` of snapshots made before
        M3-01; recorded even when None, so each snapshot is read once. True if any changed."""
        changed = False
        for meta in self._metas():
            if all(k in meta for k in _CLOCK):
                continue
            folder = self.path(meta["snapshot_id"])
            clock = self._game_clock(folder)
            try:
                _dump({**meta, **clock}, folder / META)
            except OSError:
                continue
            changed = True
        return changed

    # ------------------------------------------------------------------ index

    def _read_index(self) -> list[dict[str, Any]]:
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        if data.get("schema_version") != SNAPSHOT_INDEX_SCHEMA_VERSION:
            raise ValueError("index schema")
        return list(data["snapshots"])

    def _metas(self) -> list[dict[str, Any]]:
        out = []
        for d in sorted(self.dir.iterdir()) if self.dir.is_dir() else []:
            if d.name.startswith(".") or not (d / META).is_file():
                continue
            try:
                meta = json.loads((d / META).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if meta.get("schema_version") == SNAPSHOT_META_SCHEMA_VERSION:
                out.append(meta)
        return out

    def _write_index(self, metas: list[dict[str, Any]]) -> list[dict[str, Any]]:
        entries = [{k: m.get(k) for k in _INDEX_FIELDS} for m in metas]
        entries.sort(key=lambda e: (e["save_time"] or "", e["snapshot_id"]))
        _dump({"schema_version": SNAPSHOT_INDEX_SCHEMA_VERSION, "snapshots": entries},
              self.index_path)  # fmt: skip
        return entries

    def rebuild_index(self) -> list[dict[str, Any]]:
        """Rewrite ``index.json`` from the ``meta.json`` files."""
        self.root.mkdir(parents=True, exist_ok=True)
        return self._write_index(self._metas())

    def snapshots(self) -> list[dict[str, Any]]:
        """Index entries, oldest save first."""
        try:
            return self._read_index()
        except (OSError, ValueError):
            return self.rebuild_index()

    def meta(self, snapshot_id: str) -> dict[str, Any]:
        data: dict[str, Any] = json.loads((self.dir / snapshot_id / META).read_text("utf-8"))
        return data

    def path(self, snapshot_id: str) -> Path:
        return self.dir / snapshot_id

    def find_by_hash(self, sha256: str) -> dict[str, Any] | None:
        return next((e for e in self.snapshots() if e["lsv_sha256"] == sha256), None)

    def _require(self, snapshot_id: str) -> None:
        if not any(e["snapshot_id"] == snapshot_id for e in self.snapshots()):
            raise SnapshotError("snapshot_not_found", id=snapshot_id)

    # ------------------------------------------------------------------ delete

    def delete(self, snapshot_id: str) -> bool:
        """Remove a snapshot and update the index; True if it went to the recycle bin, False if
        it was deleted for good (no recycle bin, or moving it failed). The original save in the
        game folder is never touched: only the snapshot's folder goes."""
        self._require(snapshot_id)
        folder = self.path(snapshot_id)
        try:
            send2trash.send2trash(folder)
            trashed = True
        except (OSError, send2trash.TrashPermissionError):
            shutil.rmtree(folder)
            trashed = False
        self._write_index(self._metas())
        return trashed

    # ------------------------------------------------------------------ regenerate

    def regenerate(
        self,
        snapshot_id: str,
        *,
        loca: str | os.PathLike[str] | dict[str, str] | None = None,
        lookup: dict[str, Any] | None = None,
        progress: ProgressFn = no_progress,
        cancel: CancelToken | None = None,
    ) -> dict[str, Any]:
        """Extract the snapshot again from its copy of the save and return the new metadata.

        The copy must still match the recorded hash (``snapshot_copy_missing``,
        ``snapshot_copy_changed``). The outputs are replaced only when the extraction succeeds
        (``extraction_failed`` otherwise, old outputs kept); outputs the new extraction does not
        write are removed. ``meta.json`` changes only in ``extraction``, in the ids read from
        the save (``run_id``, ``load_id``, ``leader``) and in the game clock.
        """
        token = cancel or CancelToken()
        self._require(snapshot_id)
        folder = self.path(snapshot_id)
        meta = self.meta(snapshot_id)
        lsv = folder / str(meta.get("lsv_file") or "")
        if not meta.get("lsv_file") or not lsv.is_file():
            raise SnapshotError("snapshot_copy_missing", id=snapshot_id)
        if self._hash(lsv, progress, token) != meta.get("lsv_sha256"):
            raise SnapshotError("snapshot_copy_changed", id=snapshot_id)
        token.check()
        progress("extract", 0, 1)
        work = self.dir / f".regenerating-{uuid.uuid4().hex[:8]}"
        try:
            work.mkdir()
            try:
                ex = extract_state(lsv, loca, lookup)
                write_outputs(ex, work)
            except Exception as err:
                raise SnapshotError("extraction_failed", id=snapshot_id, error=repr(err)) from err
            token.check()
            for name in OUTPUTS:
                new = work / name
                if new.is_file():
                    os.replace(new, folder / name)
                else:
                    (folder / name).unlink(missing_ok=True)
            for name in OUTPUT_DIRS:
                shutil.rmtree(folder / name, ignore_errors=True)
                if (work / name).is_dir():
                    os.replace(work / name, folder / name)
            meta["extraction"] = {
                "status": "done",
                "texts": ex.dialogs_text is not None,
                "lookup": bool(lookup),
            }
            meta.update(self._save_ids(folder, meta))
            meta.update(self._game_clock(folder))
            _dump(meta, folder / META)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        progress("extract", 1, 1)
        progress("done", 1, 1)
        return meta

    def regenerate_job(self, snapshot_id: str, **kwargs: Any) -> Job[dict[str, Any]]:
        """A background job running :meth:`regenerate`."""
        return Job(
            "regenerate",
            lambda report, token: self.regenerate(
                snapshot_id, progress=report, cancel=token, **kwargs
            ),
        )

    def regenerate_all(
        self,
        *,
        progress: ProgressFn = no_progress,
        cancel: CancelToken | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Regenerate every snapshot; one that fails does not stop the others."""
        token = cancel or CancelToken()
        ids = [e["snapshot_id"] for e in self.snapshots()]
        failed: list[dict[str, Any]] = []
        for i, sid in enumerate(ids):
            token.check()
            progress("snapshots", i, len(ids))
            try:
                self.regenerate(sid, cancel=token, **kwargs)
            except SnapshotError as err:
                failed.append({"snapshot_id": sid, "code": err.code})
        progress("snapshots", len(ids), len(ids))
        return {"regenerated": len(ids) - len(failed), "failed": failed}

    def regenerate_all_job(self, **kwargs: Any) -> Job[dict[str, Any]]:
        return Job(
            "regenerate_all",
            lambda report, token: self.regenerate_all(progress=report, cancel=token, **kwargs),
        )

    # ------------------------------------------------------------------ import

    def _new_id(self, saved: datetime.datetime | None, label: str | None) -> str:
        when = (saved or datetime.datetime.now(datetime.UTC)).astimezone(datetime.UTC)
        base = when.strftime("%Y-%m-%dT%H-%M")
        if label and slug(label):
            base += "_" + slug(label)
        sid, n = base, 2
        while (self.dir / sid).exists():
            sid, n = f"{base}-{n}", n + 1
        return sid

    def import_save(
        self,
        lsv: str | os.PathLike[str],
        session_label: str | None = None,
        *,
        extract: bool = True,
        loca: str | os.PathLike[str] | dict[str, str] | None = None,
        lookup: dict[str, Any] | None = None,
        progress: ProgressFn = no_progress,
        cancel: CancelToken | None = None,
        regenerate: bool = False,
        origin: str = "import",
    ) -> ImportResult:
        """Copy ``lsv`` into the store, hash it, extract its state and index it; ``origin``
        records how it arrived (:data:`ORIGINS`).

        A save already in the store (same SHA-256) is not imported again: the result says
        ``duplicate``, or with ``regenerate`` the existing snapshot is regenerated from its own
        copy and the result says ``regenerated``. An extraction error does not stop the import:
        the copy is what matters (it can be extracted again later); ``meta["extraction"]``
        records the outcome.
        """
        token = cancel or CancelToken()
        source = Path(lsv)
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f".importing-{uuid.uuid4().hex[:8]}"
        try:
            (tmp / "save").mkdir(parents=True)
            copy = tmp / "save" / source.name
            sha = self._copy_and_hash(source, copy, progress, token)
            existing = self.find_by_hash(sha)
            if existing and regenerate:
                meta = self.regenerate(existing["snapshot_id"], loca=loca, lookup=lookup,
                                       progress=progress, cancel=token)  # fmt: skip
                return ImportResult("regenerated", meta)
            if existing:
                return ImportResult("duplicate", self.meta(existing["snapshot_id"]))
            summary = read_summary(copy)
            thumb = read_thumbnail(source)
            if thumb:
                (tmp / "thumbnail.webp").write_bytes(thumb)

            extraction: dict[str, Any] = {"status": "skipped", "texts": False, "lookup": False}
            if extract:
                token.check()
                progress("extract", 0, 1)
                try:
                    ex = extract_state(copy, loca, lookup)
                    write_outputs(ex, tmp)
                    extraction = {
                        "status": "done",
                        "texts": ex.dialogs_text is not None,
                        "lookup": bool(lookup),
                    }
                except Exception as err:
                    extraction = {"status": "failed", "texts": False, "lookup": False,
                                  "error": repr(err)}  # fmt: skip
                progress("extract", 1, 1)
            token.check()

            sid = self._new_id(summary.saved_at, session_label)
            meta = {
                "schema_version": SNAPSHOT_META_SCHEMA_VERSION,
                "snapshot_id": sid,
                "created_at": iso_utc(datetime.datetime.now(datetime.UTC)),
                "save_time": iso_utc(summary.saved_at),
                "game_version": summary.game_version,
                "lsv_sha256": sha,
                "session_label": session_label or None,
                "campaign_id": self.campaign_id,
                "save_name": summary.name,
                "lsv_file": f"save/{source.name}",
                "honour": summary.honour,
                "party_level": summary.party_level,
                "leader": summary.leader,
                "run_id": summary.run_id,
                "load_id": summary.load_id,
                "origin": origin,
                **self._game_clock(tmp),
                "extraction": extraction,
            }
            _dump(meta, tmp / META)
            os.replace(tmp, self.dir / sid)
            self._write_index([*self._metas()])
            progress("done", 1, 1)
            return ImportResult("imported", meta)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @staticmethod
    def _hash(path: Path, progress: ProgressFn, token: CancelToken) -> str:
        total = path.stat().st_size
        h = hashlib.sha256()
        done = 0
        progress("hash", 0, total)
        with open(path, "rb") as f:
            while chunk := f.read(_CHUNK):
                token.check()
                h.update(chunk)
                done += len(chunk)
                progress("hash", done, total)
        return h.hexdigest()

    @staticmethod
    def _copy_and_hash(src: Path, dst: Path, progress: ProgressFn, token: CancelToken) -> str:
        """Copy and hash in one read, so the hash describes exactly the copied bytes. The
        source is opened shared, so the game can rename it meanwhile (ADR-018)."""
        total = src.stat().st_size
        h = hashlib.sha256()
        done = 0
        progress("copy", 0, total)
        with open_shared(src) as fi, open(dst, "wb") as fo:  # src may be the game's
            while chunk := fi.read(_CHUNK):
                token.check()
                h.update(chunk)
                fo.write(chunk)
                done += len(chunk)
                progress("copy", done, total)
        shutil.copystat(src, dst)
        return h.hexdigest()

    def import_job(
        self,
        lsv: str | os.PathLike[str],
        session_label: str | None = None,
        **kwargs: Any,
    ) -> Job[ImportResult]:
        """A background job running :meth:`import_save` (start it with ``.start()``)."""
        return Job(
            "import",
            lambda report, token: self.import_save(
                lsv, session_label, progress=report, cancel=token, **kwargs
            ),
        )

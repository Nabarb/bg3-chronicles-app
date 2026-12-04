"""Snapshot store of a campaign (ADR-006): each snapshot keeps a copy of the save, its hash,
its thumbnail and the extracted state.

Layout under the campaign folder::

    snapshots/<snapshot id>/meta.json
    snapshots/<snapshot id>/save/<save>.lsv
    snapshots/<snapshot id>/thumbnail.webp
    snapshots/<snapshot id>/state.json (+ state_text.json, dialogs_text.json, characters.json)
    index.json        # derived from the meta.json files only: rebuildable byte for byte

An import works in ``snapshots/.importing-*`` and renames the folder when complete, so a crash
or a cancellation never leaves a half snapshot in the index. The original save is only read.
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

from bg3chronicles.jobs import CancelToken, Job, ProgressFn, no_progress
from bg3chronicles.save import extract_state, read_summary, read_thumbnail, write_outputs
from bg3chronicles.schemas import SNAPSHOT_INDEX_SCHEMA_VERSION, SNAPSHOT_META_SCHEMA_VERSION

META = "meta.json"
INDEX = "index.json"
_CHUNK = 1 << 20
_INDEX_FIELDS = (
    "snapshot_id", "save_time", "session_label", "save_name", "game_version", "lsv_sha256",
    "honour", "party_level",
)  # fmt: skip


@dataclass(frozen=True)
class ImportResult:
    """``status`` is ``imported``, or ``duplicate`` when a snapshot with the same hash exists
    (then nothing was written and ``meta`` is the existing snapshot's)."""

    status: Literal["imported", "duplicate"]
    meta: dict[str, Any]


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
        for d in store.dir.glob(".importing-*"):
            shutil.rmtree(d, ignore_errors=True)
        try:
            store._read_index()
        except (OSError, ValueError):
            store.rebuild_index()
        return store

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
    ) -> ImportResult:
        """Copy ``lsv`` into the store, hash it, extract its state and index it.

        A save already in the store (same SHA-256) is not imported again: the result says
        ``duplicate``. An extraction error does not stop the import: the copy is what matters
        (it can be extracted again later); ``meta["extraction"]`` records the outcome.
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
    def _copy_and_hash(src: Path, dst: Path, progress: ProgressFn, token: CancelToken) -> str:
        """Copy and hash in one read, so the hash describes exactly the copied bytes."""
        total = src.stat().st_size
        h = hashlib.sha256()
        done = 0
        progress("copy", 0, total)
        with open(src, "rb") as fi, open(dst, "wb") as fo:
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

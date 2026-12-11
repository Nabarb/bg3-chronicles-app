"""Import a save sent as a zip (M1-16): the case of a friend mailing the save folder.

The zip is checked before any work starts (:func:`inspect_zip`), so a wrong file gets an error
code at once; the background job then unpacks only the ``.lsv`` (and its thumbnail) into a
private temporary folder and imports it like any other save. Member names are never used as
paths: only their last component is, so a crafted zip cannot write outside that folder.
"""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from bg3chronicles.jobs import CancelToken, Job, ProgressFn
from bg3chronicles.snapshots.store import ImportResult, SnapshotStore

MAX_SAVE_BYTES = 2 << 30  # an uncompressed save larger than 2 GiB is not a BG3 save
_CHUNK = 1 << 20


class ZipSaveError(Exception):
    """A zip that holds no importable save; ``code`` and ``params`` go to the API as they are."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


@dataclass(frozen=True)
class ZipSave:
    lsv: zipfile.ZipInfo
    thumbnail: zipfile.ZipInfo | None


def _leaf(info: zipfile.ZipInfo) -> str:
    return PurePosixPath(info.filename.replace("\\", "/")).name


def inspect_zip(path: Path) -> ZipSave:
    """The single save inside the zip at ``path``, or :class:`ZipSaveError`."""
    try:
        with zipfile.ZipFile(path) as zf:
            members = [i for i in zf.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, OSError) as err:
        raise ZipSaveError("not_a_zip") from err
    saves = [i for i in members if _leaf(i).lower().endswith(".lsv")]
    if not saves:
        raise ZipSaveError("zip_without_save")
    if len(saves) > 1:
        raise ZipSaveError("zip_many_saves", count=len(saves))
    lsv = saves[0]
    if lsv.file_size > MAX_SAVE_BYTES:
        raise ZipSaveError("zip_save_too_large")
    if lsv.flag_bits & 0x1:
        raise ZipSaveError("zip_encrypted")
    parent = PurePosixPath(lsv.filename.replace("\\", "/")).parent
    stem = PurePosixPath(_leaf(lsv)).stem.lower()
    thumbs = [
        i
        for i in members
        if PurePosixPath(i.filename.replace("\\", "/")).parent == parent
        and _leaf(i).lower() == f"{stem}.webp"
        and i.file_size <= MAX_SAVE_BYTES
    ]
    return ZipSave(lsv, thumbs[0] if thumbs else None)


def _unpack(
    zf: zipfile.ZipFile, info: zipfile.ZipInfo, dst: Path, progress: ProgressFn, token: CancelToken
) -> None:
    done = 0
    progress("unzip", 0, info.file_size)
    with zf.open(info) as fi, open(dst, "wb") as fo:
        while chunk := fi.read(_CHUNK):
            token.check()
            done += len(chunk)
            if done > MAX_SAVE_BYTES:
                raise ZipSaveError("zip_save_too_large")
            fo.write(chunk)
            progress("unzip", done, info.file_size)


def import_zip_job(
    store: SnapshotStore,
    zip_path: Path,
    found: ZipSave,
    session_label: str | None = None,
    *,
    delete_zip: bool = False,
    **kwargs: Any,
) -> Job[ImportResult]:
    """A job that unpacks ``found`` from ``zip_path`` and imports it into ``store``. The
    temporary folder (and the zip itself, with ``delete_zip``) is removed whatever happens."""

    def body(progress: ProgressFn, token: CancelToken) -> ImportResult:
        work = Path(tempfile.mkdtemp(prefix="bg3c-zip-"))
        try:
            lsv = work / _leaf(found.lsv)
            with zipfile.ZipFile(zip_path) as zf:
                _unpack(zf, found.lsv, lsv, progress, token)
                if found.thumbnail is not None:
                    thumb = work / f"{lsv.stem}.WebP"
                    _unpack(zf, found.thumbnail, thumb, lambda *_: None, token)
            return store.import_save(
                lsv, session_label, progress=progress, cancel=token, origin="zip", **kwargs
            )
        finally:
            shutil.rmtree(work, ignore_errors=True)
            if delete_zip:
                zip_path.unlink(missing_ok=True)

    return Job("import", body)

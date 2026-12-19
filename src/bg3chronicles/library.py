"""The campaign library (M3-05, ADR-017): the campaign folders the app knows, kept in the global
``config.toml`` (:class:`~bg3chronicles.config.CampaignEntry`).

Each campaign stays a folder of its own. The library only copies from it what the start page and
the sorting of saves (M3-07) need: the name (``campaign.toml``), the playthrough (``run_id``) and
the cover, the thumbnail of the latest snapshot of that playthrough. The copies are read from
``campaign.toml`` and ``index.json`` without writing anything in the folder, so a folder on a
drive that is not plugged in keeps its last known name and cover.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles.config import CampaignEntry, Config
from bg3chronicles.snapshots import SnapshotStore

THUMBNAIL = "thumbnail.webp"
INDEX = "index.json"


class LibraryError(ValueError):
    """A library action that cannot be done; ``code`` and ``params`` name the problem."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


def now() -> str:
    """The current time in UTC with milliseconds, as ``last_opened`` keeps it."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _snapshots(root: Path) -> list[dict[str, Any]]:
    """Entries of ``index.json``, oldest first, read as they are (no rebuild, no schema check:
    the fields used here are in every schema)."""
    try:
        data = json.loads((root / INDEX).read_text(encoding="utf-8"))
        entries = [e for e in data["snapshots"] if isinstance(e, dict) and e.get("snapshot_id")]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return sorted(entries, key=lambda e: (e.get("save_time") or "", e["snapshot_id"]))


def snapshots_index(root: Path) -> list[dict[str, Any]]:
    """The entries of a campaign's ``index.json``, oldest first, without opening its store."""
    return _snapshots(root)


def cover(root: Path, snapshots: list[dict[str, Any]], run: str | None) -> str | None:
    """The cover: the latest snapshot of the playthrough ``run`` with a thumbnail; with no
    ``run``, or none of it with a thumbnail, the latest snapshot with one."""
    folder = root / "snapshots"
    thumbs = [e for e in snapshots if (folder / e["snapshot_id"] / THUMBNAIL).is_file()]
    same = [e for e in thumbs if run and e.get("run_id") == run]
    pick = same or thumbs
    return str(pick[-1]["snapshot_id"]) if pick else None


def refresh(entry: CampaignEntry) -> dict[str, Any]:
    """Update the copies in ``entry`` from its folder and return what the start page shows:
    ``missing``, ``snapshots`` (a count, None when missing) and ``last_save``."""
    root = Path(entry.path)
    if not root.is_dir():
        return {"missing": True, "snapshots": None, "last_save": None}
    try:
        cfg = campaign_cfg.load(root)
    except campaign_cfg.CampaignConfigError:
        cfg = None
    snaps = _snapshots(root)
    entry.name = (cfg.name if cfg else "") or root.name
    entry.run_id = campaign_cfg.run_id(cfg, snaps)
    entry.cover = cover(root, snaps, entry.run_id)
    return {
        "missing": False,
        "snapshots": len(snaps),
        "last_save": snaps[-1].get("save_time") if snaps else None,
    }


def cover_path(entry: CampaignEntry) -> Path | None:
    """The cover image of ``entry``, if its folder has it."""
    if not entry.cover:
        return None
    path = Path(entry.path) / "snapshots" / entry.cover / THUMBNAIL
    return path if path.is_file() else None


def open_folder(
    cfg: Config, folder: Path, name: str = "", campaign_id: str | None = None
) -> tuple[CampaignEntry, SnapshotStore]:
    """Open (or create) the campaign folder ``folder`` and make it the open campaign of the
    library. ``name`` is written to a new ``campaign.toml`` (a folder that has one keeps it).
    Raise :class:`LibraryError` for a relative path or a file, ``OSError`` if it cannot be
    written."""
    if not folder.is_absolute():
        raise LibraryError("path_not_absolute", path=str(folder))
    if folder.exists() and not folder.is_dir():
        raise LibraryError("not_a_folder", path=str(folder))
    store = SnapshotStore.open(folder, campaign_id)
    if name.strip() and not (folder / campaign_cfg.FILENAME).is_file():
        campaign_cfg.save(campaign_cfg.CampaignConfig(name=name.strip()), folder)
    entry = cfg.remember_campaign(str(store.root), now())
    refresh(entry)
    return entry, store


def open_entry(cfg: Config, entry: CampaignEntry) -> SnapshotStore:
    """Open a campaign of the library; opening an archived one restores it."""
    root = Path(entry.path)
    if not root.is_dir():
        raise LibraryError("campaign_missing", path=entry.path)
    store = SnapshotStore.open(root)
    cfg.remember_campaign(entry.path, now())
    refresh(entry)
    return store


def find(cfg: Config, key: str) -> CampaignEntry:
    """A campaign of the library by id, name (case ignored) or folder."""
    found = cfg.entry(key)
    if found is None and Path(key).is_absolute():
        found = cfg.entry_for(key)
    if found is None:
        named = [c for c in cfg.campaigns if c.name.casefold() == key.casefold()]
        found = named[0] if len(named) == 1 else None
    if found is None:
        raise LibraryError("campaign_not_found", campaign=key)
    return found

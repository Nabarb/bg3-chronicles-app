"""Capture of the Honour Mode slot while the app is open (M3-03, ADR-018).

The slot (``Savegames/Story/<run_id>__HonourMode/``) is one and every save overwrites it, so a
save not copied before the next one is lost. How the game writes it (measured in M3-02): the new
``HonourMode.WebP`` first; at ``Save → Running`` it renames ``HonourMode.lsv`` to
``HonourMode.lsv.old``; 4 to 5 s later the new ``HonourMode.lsv`` appears at its full size and
``.lsv.old`` is gone; a few tenths of a second later the game sets its mtime to the save time.

Rules (ADR-018):

1. every ``interval`` seconds, only ``stat`` on the slot: size and mtime of the ``.lsv``, whether
   ``.lsv.old`` is there. No handle on the game's files while they may be written;
2. a candidate is a ``.lsv`` that differs from the last one handled, with no ``.lsv.old``, and
   unchanged for ``settle`` seconds;
3. the copy goes to a staging folder through :func:`~bg3chronicles.fileshare.open_shared` (the game
   can still rename the file), hashed while copied; size or mtime changed meanwhile: discarded;
4. the copy is checked as a whole: LSPK index and every entry decompressed. A copy that fails is
   discarded and tried again at the next poll; after ``attempts`` failures on the same save it is
   given up (``failed``). A save that does not pass never reaches a campaign.

With the logger (M4-03), its ``Running → Save`` marker says that a save is coming: for
``EXPECT_S`` the slots are looked at every ``FAST_S``, and the copy is known as announced
(``marked``). The marker never decides: the file is complete only 6 to 9 s after it, and rules
1 to 4 hold as they are.

The slot as found when the watcher starts is not captured: a snapshot deleted on purpose does not
come back at every start. The game's files are only read.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from bg3chronicles.config import CampaignEntry
from bg3chronicles.fileshare import open_shared
from bg3chronicles.formats.lspk import Package

log = logging.getLogger(__name__)

SLOT_SUFFIX = "__HonourMode"
LSV = "HonourMode.lsv"
OLD = LSV + ".old"
WEBP = "HonourMode.WebP"
STAGING_PREFIX = "bg3c-capture-"
INTERVAL_S = 1.0
SETTLE_S = 2.0
ATTEMPTS = 3
EXPECT_S = 30.0  # after a save marker: the file is there after 6 to 9 s, plus settle and copy
FAST_S = 0.25
_CHUNK = 1 << 20

Stamp = tuple[int, int]  # size, mtime_ns of the .lsv


class CaptureError(Exception):
    """A copy that cannot become a snapshot: ``changed`` (the file moved while copied, try
    again) or ``invalid`` (it does not read as a whole package)."""

    def __init__(self, code: Literal["changed", "invalid"], detail: str = "") -> None:
        super().__init__(code, detail)
        self.code = code
        self.detail = detail


def slots(folder: Path | None) -> list[Path]:
    """The Honour Mode slots in the save folder (one per playthrough)."""
    if folder is None or not folder.is_dir():
        return []
    try:
        return sorted(p for p in folder.iterdir() if p.is_dir() and p.name.endswith(SLOT_SUFFIX))
    except OSError:
        return []


def stamp(slot: Path) -> Stamp | None:
    """Size and mtime of the slot's ``.lsv``; None while a save is being written (``.lsv``
    missing, or ``.lsv.old`` still there)."""
    try:
        if (slot / OLD).exists():
            return None
        st = (slot / LSV).stat()
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


class SlotWatcher:
    """Rules 1 and 2 and the attempts of rule 4 for one slot; ``clock`` in seconds."""

    def __init__(
        self,
        slot: Path,
        settle: float = SETTLE_S,
        attempts: int = ATTEMPTS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.slot = slot
        self.settle = settle
        self.attempts = attempts
        self.clock = clock
        self.handled: Stamp | None = stamp(slot)  # what was there at start is not captured
        self._seen: Stamp | None = self.handled
        self._since = clock()
        self._failures = 0

    def poll(self) -> Path | None:
        """The ``.lsv`` to copy now, or None."""
        now = self.clock()
        current = stamp(self.slot)
        if current != self._seen:
            self._seen, self._since, self._failures = current, now, 0
            return None
        if current is None or current == self.handled or now - self._since < self.settle:
            return None
        return self.slot / LSV

    def done(self, outcome: Literal["captured", "changed", "invalid"]) -> bool:
        """Record what became of the copy; True when the save is given up after ``attempts``
        invalid copies."""
        if outcome == "captured":
            self.handled = self._seen
            return False
        if outcome == "changed":  # wait for the file to stand still again
            self._since = self.clock()
            return False
        self._failures += 1
        if self._failures >= self.attempts:
            self.handled = self._seen
            return True
        return False


@dataclass(frozen=True)
class Staged:
    """A verified copy of the slot, in a staging folder of its own (delete it with
    :meth:`discard` once imported)."""

    folder: Path
    lsv: Path
    sha256: str
    size: int
    marked: bool = False  # the Chronicle log announced this save (M4-03)

    def discard(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


def verify(lsv: Path) -> None:
    """Rule 4: the copy reads as a whole LSPK package, every entry decompressed."""
    try:
        with Package(lsv) as pkg:
            if not pkg.entries:
                raise ValueError("no entries")
            for entry in pkg.entries:
                pkg.read(entry)
    except Exception as err:  # truncated, zeroed, half written: anything means "not a save"
        raise CaptureError("invalid", repr(err)) from err


def stage(lsv: Path, root: Path | None = None) -> Staged:
    """Rules 3 and 4: copy ``lsv`` (and the ``.WebP`` next to it) into a new folder under ``root``
    (the system's temporary folder by default) and check the copy. Raise :class:`CaptureError`."""
    if root is not None:
        root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=root))
    try:
        before = lsv.stat()
        dst = folder / lsv.name
        h = hashlib.sha256()
        with open_shared(lsv) as src, open(dst, "wb") as out:
            while chunk := src.read(_CHUNK):
                h.update(chunk)
                out.write(chunk)
        after = lsv.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise CaptureError("changed")
        if dst.stat().st_size != before.st_size:
            raise CaptureError("changed", "short copy")
        verify(dst)
        webp = lsv.with_name(WEBP)
        try:
            with open_shared(webp) as src:
                (folder / WEBP).write_bytes(src.read())
        except OSError:
            pass  # the thumbnail is a nicety: the package has its own copy
        return Staged(folder, dst, h.hexdigest(), before.st_size)
    except FileNotFoundError as err:  # the game moved it aside meanwhile
        shutil.rmtree(folder, ignore_errors=True)
        raise CaptureError("changed", repr(err)) from err
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def clean_staging(root: Path | None = None, older_than_s: float = 3600) -> None:
    """Remove staging folders left by a run that stopped before importing them."""
    base = Path(root) if root else Path(tempfile.gettempdir())
    limit = time.time() - older_than_s
    for p in base.glob(STAGING_PREFIX + "*"):
        try:
            if p.is_dir() and p.stat().st_mtime < limit:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            continue


def pick_campaign(
    entries: list[CampaignEntry], run_id: str | None, current: CampaignEntry | None
) -> CampaignEntry | None:
    """Where a captured save goes: a campaign of the library following its playthrough
    (``run_id``), with capture on, not archived, its folder there; the open one first among
    several. Without one, the open campaign if it has no playthrough yet (a new campaign).
    Otherwise none: sorting into a new campaign is M3-07."""

    def usable(e: CampaignEntry) -> bool:
        return e.capture and not e.archived and Path(e.path).is_dir()

    same = [e for e in entries if usable(e) and run_id and e.run_id == run_id]
    if same:
        return next((e for e in same if current is not None and e.id == current.id), same[0])
    if current is not None and usable(current) and not current.run_id:
        return current
    return None


Deliver = Callable[[Staged], dict[str, Any]]


class CaptureService:
    """Watch the Honour Mode slots in a daemon thread and hand every verified copy to
    ``deliver``, which imports it and owns the staging folder from then on. ``savegames`` is
    asked at every poll, so a save folder created while the app runs is picked up. ``events``
    keeps the last outcomes for the API."""

    def __init__(
        self,
        savegames: Callable[[], Path | None],
        deliver: Deliver,
        interval: float = INTERVAL_S,
        settle: float = SETTLE_S,
        staging: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        marker: Callable[[], float | None] = lambda: None,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self.savegames = savegames
        self.deliver = deliver
        self.interval = interval
        self.settle = settle
        self.staging = staging
        self.clock = clock
        self.marker = marker  # when the game last began a save, from the log (Unix seconds)
        self.wall = wall
        self._served: float | None = None  # the marker whose save was already copied
        self.unannounced: float | None = None  # when a save the log did not announce was copied
        self.events: deque[dict[str, Any]] = deque(maxlen=20)
        self._watchers: dict[Path, SlotWatcher] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def watching(self) -> list[str]:
        with self._lock:
            return [p.name for p in self._watchers]

    def start(self) -> CaptureService:
        if not self.running:
            clean_staging(self.staging)
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="capture", daemon=True)
            self._thread.start()
        return self

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    @property
    def expecting(self) -> bool:
        """The log announced a save, less than ``EXPECT_S`` ago, that was not copied yet."""
        at = self.marker()
        return at is not None and at != self._served and 0 <= self.wall() - at < EXPECT_S

    def _run(self) -> None:
        while not self._stop.is_set():
            wait = self.interval
            try:
                self.tick()
                if self.expecting:
                    wait = min(FAST_S, wait)
            except Exception:  # never let one bad poll end the capture
                log.exception("capture poll failed")
            self._stop.wait(wait)

    def _event(self, slot: Path, status: str, **fields: Any) -> dict[str, Any]:
        event = {"at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                 "slot": slot.name, "status": status, **fields}  # fmt: skip
        self.events.append(event)
        return event

    def tick(self) -> None:
        """One poll of every slot (the thread calls it; tests call it by hand)."""
        found = slots(self.savegames())
        with self._lock:
            for slot in found:
                if slot not in self._watchers:
                    self._watchers[slot] = SlotWatcher(slot, self.settle, clock=self.clock)
            for gone in [p for p in self._watchers if p not in found]:
                del self._watchers[gone]
            watchers = list(self._watchers.values())
        for w in watchers:
            lsv = w.poll()
            if lsv is None:
                continue
            try:
                staged = stage(lsv, self.staging)
            except CaptureError as err:
                gave_up = w.done(err.code)
                if err.code == "invalid":
                    log.warning("capture: invalid copy of %s: %s", lsv, err.detail)
                if gave_up:
                    self._event(w.slot, "failed", detail=err.detail)
                continue
            w.done("captured")
            if self.expecting:
                staged = replace(staged, marked=True)
                self._served = self.marker()
            else:
                self.unannounced = self.wall()
            try:
                result = self.deliver(staged)
            except Exception as err:
                staged.discard()
                log.exception("capture: delivery failed")
                self._event(w.slot, "error", detail=repr(err))
                continue
            extra = {k: v for k, v in result.items() if k != "status"}
            self._event(
                w.slot, str(result.get("status", "delivered")), sha256=staged.sha256, **extra
            )

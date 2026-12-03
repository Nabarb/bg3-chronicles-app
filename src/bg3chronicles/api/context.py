"""What the API needs from the outside world, injected so tests can use synthetic data."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bg3chronicles import gamepaths
from bg3chronicles.gamepaths import GameInstall
from bg3chronicles.jobs import Job
from bg3chronicles.lookup import default_root
from bg3chronicles.snapshots import SnapshotStore

Describe = Callable[[Any], dict[str, Any] | None]


class JobRegistry:
    """Jobs started through the API, newest last. Finished jobs beyond ``keep`` are dropped."""

    def __init__(self, keep: int = 50) -> None:
        self._jobs: OrderedDict[str, tuple[Job[Any], Describe | None]] = OrderedDict()
        self._lock = threading.Lock()
        self.keep = keep

    def add(self, job: Job[Any], describe: Describe | None = None) -> Job[Any]:
        """Register ``job``, start it and return it. ``describe`` turns its result into JSON."""
        with self._lock:
            self._jobs[job.id] = (job, describe)
            finished = [k for k, (j, _) in self._jobs.items() if j.finished is not None]
            for k in finished[: max(0, len(self._jobs) - self.keep)]:
                del self._jobs[k]
        return job.start()

    def get(self, job_id: str) -> Job[Any] | None:
        with self._lock:
            entry = self._jobs.get(job_id)
        return entry[0] if entry else None

    def all(self) -> list[Job[Any]]:
        with self._lock:
            return [j for j, _ in self._jobs.values()]

    def view(self, job: Job[Any]) -> dict[str, Any]:
        """``Job.snapshot()`` plus the described result once the job is done."""
        with self._lock:
            entry = self._jobs.get(job.id)
        describe = entry[1] if entry else None
        out = job.snapshot()
        out["result"] = describe(job.result) if describe and job.state == "done" else None
        return out


def _find_game() -> GameInstall | None:
    return gamepaths.find_game()


def _savegames() -> Path | None:
    return gamepaths.savegames_dir()


@dataclass
class AppContext:
    """``token`` guards every ``/api`` route. The finders are called on each request, so a game
    installed or a folder created while the app runs is picked up."""

    token: str
    find_game: Callable[[], GameInstall | None] = _find_game
    savegames: Callable[[], Path | None] = _savegames
    lookup_root: Path = field(default_factory=default_root)
    language: str = "English"
    jobs: JobRegistry = field(default_factory=JobRegistry)
    campaign: SnapshotStore | None = None
    web_dir: Path | None = None
    dev: bool = False
    on_page_ready: Callable[[dict[str, Any]], None] | None = None

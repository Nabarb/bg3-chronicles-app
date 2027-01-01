"""What the API needs from the outside world, injected so tests can use synthetic data."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bg3chronicles import config as config_mod
from bg3chronicles import gamepaths
from bg3chronicles.capture import CaptureService
from bg3chronicles.config import CampaignEntry, Config, folder_key
from bg3chronicles.gamepaths import GameInstall
from bg3chronicles.gameprocess import running_since
from bg3chronicles.jobs import Job
from bg3chronicles.live import LiveLog
from bg3chronicles.lookup import default_root
from bg3chronicles.sessions.chronicle import default_root as chronicle_root
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.transcribe.engine import Transcriber, WhisperTranscriber, gpu_count
from bg3chronicles.write.styles import FILE as STYLES_FILE
from bg3chronicles.write.styles import Library

Describe = Callable[[Any], dict[str, Any] | None]


class JobRegistry:
    """Jobs started through the API, newest last. Finished jobs beyond ``keep`` are dropped."""

    def __init__(self, keep: int = 50) -> None:
        self._jobs: OrderedDict[str, tuple[Job[Any], Describe | None]] = OrderedDict()
        self._lock = threading.Lock()
        self.keep = keep

    def add(
        self,
        job: Job[Any],
        describe: Describe | None = None,
        *,
        campaign: str | None = None,
        session: str | None = None,
    ) -> Job[Any]:
        """Register ``job``, start it and return it. ``describe`` turns its result into JSON;
        ``campaign`` and ``session`` label it (M3-06)."""
        job.campaign, job.session = campaign, session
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


def _locate_game(manual: str | None) -> GameInstall | None:
    return gamepaths.find_game(manual)


def _savegames() -> Path | None:
    return gamepaths.savegames_dir()


@dataclass
class AppContext:
    """``token`` guards every ``/api`` route. The finders are called on each request, so a game
    installed or a folder created while the app runs is picked up. ``config`` holds the choices
    of the wizard and of Settings; with ``config_path`` set they are saved there."""

    token: str
    locate_game: Callable[[str | None], GameInstall | None] = _locate_game
    savegames: Callable[[], Path | None] = _savegames
    chronicle_root: Callable[[], Path | None] = chronicle_root  # the logger's folder (M3-08)
    game_since: Callable[[], float | None] = running_since  # the game's process (M4-04)
    lookup_root: Path = field(default_factory=default_root)
    config: Config = field(default_factory=Config)
    config_path: Path | None = None
    jobs: JobRegistry = field(default_factory=JobRegistry)
    campaign: SnapshotStore | None = None
    web_dir: Path | None = None
    dev: bool = False
    on_page_ready: Callable[[dict[str, Any]], None] | None = None
    # transcription (M2-03): models and cuBLAS under ``data_root`` (None: %LOCALAPPDATA%)
    data_root: Path | None = None
    gpus: Callable[[], int] = gpu_count
    _transcriber: Transcriber | None = None
    capture: CaptureService | None = None  # the Honour Mode slot's capture (M3-03), real runs
    live: LiveLog | None = None  # the Chronicle log being written (M4-02), real runs
    # campaigns of the library opened by a route without being the open one (M3-06), by id
    _stores: dict[str, SnapshotStore] = field(default_factory=dict)
    _stores_lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def transcriber(self) -> Transcriber:
        """One for the app, so a loaded model serves the next session too."""
        if self._transcriber is None:
            self._transcriber = WhisperTranscriber(self.data_root)
        return self._transcriber

    @transcriber.setter
    def transcriber(self, value: Transcriber) -> None:
        self._transcriber = value

    @property
    def styles(self) -> Library:
        """The journal's styles, next to the settings (M4-15)."""
        home = self.config_path.parent if self.config_path else self.data_root
        return Library((home or config_mod.default_path().parent) / STYLES_FILE)

    def unload(self) -> None:
        """Forget a loaded Whisper model (before removing the engine)."""
        if isinstance(self._transcriber, WhisperTranscriber):
            self._transcriber = None

    def store_for(self, entry: CampaignEntry) -> SnapshotStore:
        """The store of a library campaign: the open campaign's own store when it is that one
        (so a route and the jobs it starts share it), else one opened once and kept. Raise
        ``OSError`` or ``ValueError`` when the folder cannot be opened."""
        current = self.campaign
        if current is not None and folder_key(str(current.root)) == folder_key(entry.path):
            return current
        with self._stores_lock:
            store = self._stores.get(entry.id)
            if store is None or folder_key(str(store.root)) != folder_key(entry.path):
                store = self._stores[entry.id] = SnapshotStore.open(Path(entry.path))
            return store

    def find_game(self) -> GameInstall | None:
        """The folder chosen in the wizard if it is still a game folder, else Steam or GOG."""
        return self.locate_game(self.config.game_path)

    @property
    def language(self) -> str:
        """Language of the game texts (a ``Localization/<name>.pak``)."""
        return self.config.game_language or "English"

    def save_config(self) -> None:
        if self.config_path is not None:
            config_mod.save(self.config, self.config_path)

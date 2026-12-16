"""Background jobs with progress and cancellation.

A job body is a function ``(report, token) -> result``: it calls ``report(phase, done, total)``
as it goes and ``token.check()`` at safe points, which raises :class:`Cancelled` once
:meth:`Job.cancel` was called. States and phases are machine codes: the GUI and the CLI turn
them into text through the i18n catalogs.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

State = Literal["pending", "running", "done", "failed", "cancelled"]
ProgressFn = Callable[[str, int, int], None]


class Cancelled(Exception):
    """Raised inside a job body when the job was cancelled."""


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise Cancelled


def no_progress(phase: str, done: int, total: int) -> None:
    """Default progress callback: ignore."""


@dataclass(frozen=True)
class Progress:
    phase: str
    done: int
    total: int


class Job[T]:
    """Run ``body`` in a daemon thread. ``listeners`` get every state or progress change."""

    def __init__(self, kind: str, body: Callable[[ProgressFn, CancelToken], T]) -> None:
        self.id = uuid.uuid4().hex
        self.kind = kind
        self.state: State = "pending"
        self.progress: Progress | None = None
        self.result: T | None = None
        self.error: str | None = None
        # an error with ``code`` and ``params`` (SessionError, CraigZipError...) keeps them, so
        # the GUI can show its translated message
        self.error_code: str | None = None
        self.error_params: dict[str, Any] = {}
        self.started: float | None = None
        self.finished: float | None = None
        self.token = CancelToken()
        # labels (M3-06): the library id of the campaign the job works in and, for jobs of one
        # session, its id; the shared jobs panel shows them, and a job never changes campaign
        self.campaign: str | None = None
        self.session: str | None = None
        self._body = body
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._listeners: list[Callable[[Job[T]], None]] = []
        self._thread: threading.Thread | None = None

    def subscribe(self, listener: Callable[[Job[T]], None]) -> None:
        with self._lock:
            self._listeners.append(listener)

    def unsubscribe(self, listener: Callable[[Job[T]], None]) -> None:
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def _notify(self) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            fn(self)

    def _report(self, phase: str, done: int, total: int) -> None:
        self.progress = Progress(phase, done, total)
        self._notify()

    def _run(self) -> None:
        self.state, self.started = "running", time.time()
        self._notify()
        try:
            self.result = self._body(self._report, self.token)
            self.state = "done"
        except Cancelled:
            self.state = "cancelled"
        except Exception as ex:
            self.state, self.error = "failed", repr(ex)
            code, params = getattr(ex, "code", None), getattr(ex, "params", None)
            if isinstance(code, str):
                self.error_code = code
                self.error_params = dict(params) if isinstance(params, dict) else {}
        self.finished = time.time()
        self._done.set()
        self._notify()

    def start(self) -> Job[T]:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name=f"job-{self.kind}", daemon=True)
            self._thread.start()
        return self

    def run(self) -> Job[T]:
        """Run in the calling thread (CLI, tests)."""
        self._run()
        return self

    def cancel(self) -> None:
        self.token.cancel()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def snapshot(self) -> dict[str, Any]:
        """JSON-friendly view for the API."""
        p = self.progress
        return {
            "id": self.id,
            "kind": self.kind,
            "state": self.state,
            "progress": {"phase": p.phase, "done": p.done, "total": p.total} if p else None,
            "error": self.error,
            "error_code": self.error_code,
            "error_params": self.error_params,
            "campaign": self.campaign,
            "session": self.session,
        }

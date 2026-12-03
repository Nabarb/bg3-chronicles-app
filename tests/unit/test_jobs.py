"""Background jobs: progress, cancellation, failure, listeners."""

from __future__ import annotations

import threading

import pytest

from bg3chronicles.jobs import Cancelled, CancelToken, Job, ProgressFn


def counting(n: int) -> object:
    def body(report: ProgressFn, token: CancelToken) -> int:
        for i in range(n):
            token.check()
            report("count", i + 1, n)
        return n

    return body


def test_run_in_thread_with_progress() -> None:
    seen: list[tuple[str, object]] = []
    job: Job[int] = Job("count", counting(5))  # type: ignore[arg-type]
    job.subscribe(lambda j: seen.append((j.state, j.progress)))
    assert job.snapshot()["state"] == "pending"
    job.start()
    job.start()  # starting twice is harmless
    assert job.wait(5)
    assert (job.state, job.result, job.error) == ("done", 5, None)
    assert job.progress is not None and (job.progress.done, job.progress.total) == (5, 5)
    assert seen[0][0] == "running" and seen[-1][0] == "done"
    snap = job.snapshot()
    assert snap["progress"] == {"phase": "count", "done": 5, "total": 5}
    assert job.started is not None and job.finished is not None


def test_cancel_stops_at_next_check() -> None:
    started, release = threading.Event(), threading.Event()

    def body(report: ProgressFn, token: CancelToken) -> str:
        started.set()
        release.wait(5)
        token.check()
        return "not reached"

    job = Job("wait", body).start()
    assert started.wait(5)
    job.cancel()
    release.set()
    assert job.wait(5)
    assert job.state == "cancelled" and job.result is None


def test_failure_is_recorded() -> None:
    def body(report: ProgressFn, token: CancelToken) -> None:
        raise RuntimeError("boom")

    job = Job("fail", body).run()
    assert job.state == "failed" and job.error == "RuntimeError('boom')"


def test_token() -> None:
    t = CancelToken()
    t.check()
    assert not t.cancelled
    t.cancel()
    assert t.cancelled
    with pytest.raises(Cancelled):
        t.check()

"""Files written as a whole while others read or write them."""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from pathlib import Path

import pytest

from bg3chronicles import atomic


def test_writers_and_readers_at_once(tmp_path: Path) -> None:
    path = tmp_path / "index.json"
    atomic.write_text(path, json.dumps(["x"] * 5000))
    errors: list[BaseException] = []

    def work(n: int) -> None:
        try:
            for _ in range(20):
                if n % 2:
                    atomic.write_text(path, json.dumps([str(n)] * 5000))
                else:
                    # Windows may refuse, for the instant of the replacement
                    with contextlib.suppress(PermissionError):
                        assert len(json.loads(path.read_text("utf-8"))) == 5000
        except BaseException as err:
            errors.append(err)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert [p.name for p in tmp_path.iterdir()] == ["index.json"]


def test_gives_up_and_leaves_no_trace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "index.json"
    path.write_text("old", "utf-8")
    calls = []

    def busy(src: Path, dst: Path) -> None:
        calls.append(src)
        raise PermissionError(13, "in use")

    monkeypatch.setattr(atomic, "PATIENCE_S", 0.05)
    monkeypatch.setattr(os, "replace", busy)
    with pytest.raises(PermissionError):
        atomic.write_text(path, "new")
    assert len(calls) > 1 and path.read_text("utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["index.json"]


def test_lock_between_threads(tmp_path: Path) -> None:
    """Counting in a file: without the lock some increments are lost."""
    count, held = tmp_path / "n", tmp_path / "deep" / ".lock"
    count.write_text("0")

    def add() -> None:
        for _ in range(20):
            with atomic.lock(held):
                n = int(count.read_text())
                time.sleep(0.001)
                count.write_text(str(n + 1))

    threads = [threading.Thread(target=add) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert count.read_text() == "80"


def test_lock_gives_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(atomic, "LOCK_S", 0.05)
    held = tmp_path / ".lock"
    with atomic.lock(held), pytest.raises(TimeoutError), atomic.lock(held):
        pass
    with atomic.lock(held):  # free again
        pass

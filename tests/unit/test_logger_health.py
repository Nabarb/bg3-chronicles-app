"""The logger while the game runs (M4-04): what is wrong and from when, on synthetic folders; the
notice's route and its switch. The process list is asked of Windows only for this very process."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from bg3chronicles import config, gameprocess, health, logger_install
from bg3chronicles.config import Config
from bg3chronicles.live import LiveLog, Tail
from bg3chronicles.sessions.chronicle import KNOWN_VERSIONS
from tests.unit.test_api import AUTH, make
from tests.unit.test_capture import new_slot
from tests.unit.test_live import NAME, Clock, Game

START = {"k": "session_start", "n": 0, "clock": "2026-12-03 21:28:48.0000000", "session": NAME}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "chronicle"
    folder.mkdir()
    (folder / logger_install.SCRIPT).write_text("-- the logger", "utf-8")
    return folder


def sitting(
    root: Path, version: str = KNOWN_VERSIONS[-1], ended: bool = False
) -> tuple[Clock, Tail]:
    clock = Clock()
    game = Game(root, clock)
    lines = [START | {"version": version}]
    if ended:
        lines.append({"k": "shutdown", "n": 1, "clock": "2026-12-03 21:30:00.0000000"})
    game.write(lines)
    reader = LiveLog(lambda: root, clock=clock)
    reader.tick()
    tail = reader.following()
    assert tail is not None
    return clock, tail


def test_nothing_is_said_without_the_game(root: Path) -> None:
    assert health.check(None, None, None) == health.Health(False)


def test_missing(root: Path, tmp_path: Path) -> None:
    now = time.time()
    for folder in (None, tmp_path / "nowhere", tmp_path):
        h = health.check(folder, now - 5, None, now=now)
        assert (h.problem, h.since) == ("missing", now - 5)


def test_not_started_within_two_minutes(root: Path) -> None:
    now = time.time()
    assert health.check(root, now - 60, None, now=now).problem is None
    assert health.check(root, now - 115, None, now=now).problem == "not_started"
    unknown = health.check(root, 0.0, None, now=now)  # running, since when is not known
    assert (unknown.problem, unknown.since) == ("not_started", None)


def test_last_night_s_log_does_not_count(root: Path) -> None:
    _, tail = sitting(root)
    began = tail.written + 3600
    h = health.check(root, began, tail, now=began + 120)
    assert (h.problem, h.since) == ("not_started", began)
    assert health.check(root, began, None, now=began + 120).problem == "not_started"


def test_recording(root: Path) -> None:
    _, tail = sitting(root)
    h = health.check(root, tail.written - 600, tail, now=tail.written + 300)
    assert h == health.Health(True, None, None, KNOWN_VERSIONS[-1], NAME)


def test_recording_without_the_script_is_fine(root: Path) -> None:
    """The logger can be a mod too: what counts is that it writes."""
    _, tail = sitting(root)
    (root / logger_install.SCRIPT).unlink()
    assert health.check(root, tail.written - 9, tail, now=tail.written).problem is None


def test_ended_by_loading_a_save(root: Path) -> None:
    _, tail = sitting(root, ended=True)
    assert health.check(root, tail.written - 600, tail, now=tail.written + 60).problem is None
    h = health.check(root, tail.written - 600, tail, now=tail.written + 115)
    assert (h.problem, h.since) == ("not_started", tail.written)


@pytest.mark.parametrize(("version", "quiet"), [("0.3.0", 360), ("0.2.0", 600)])
def test_stopped(root: Path, version: str, quiet: int) -> None:
    _, tail = sitting(root, version)
    began = tail.written - 600
    assert health.check(root, began, tail, now=tail.written + quiet - 5).problem != "stopped"
    h = health.check(root, began, tail, now=tail.written + quiet + 5)
    assert (h.problem, h.since) == ("stopped", tail.written)


def test_a_save_the_log_did_not_see(root: Path) -> None:
    _, tail = sitting(root)
    w = tail.written
    assert health.check(root, w - 600, tail, w + 90, now=w + 95).problem == "stopped"
    assert health.check(root, w - 600, tail, w + 20, now=w + 95).problem is None


@pytest.mark.parametrize(
    ("version", "problem"), [("0.3.0", "outdated"), ("0.0.1", "unknown"), ("9.0.0", "unknown")]
)
def test_versions(root: Path, version: str, problem: str) -> None:
    _, tail = sitting(root, version)
    h = health.check(root, tail.written - 9, tail, now=tail.written)
    assert (h.problem, h.version) == (problem, version)


def test_tail_without_lines_has_no_version(tmp_path: Path) -> None:
    assert Tail(tmp_path).version is None


def test_route_and_switch(root: Path, tmp_path: Path) -> None:
    since = time.time() - 200
    c, ctx = make(tmp_path, chronicle_root=lambda: root, game_since=lambda: since)
    with c:
        got = c.get("/api/logger/health", headers=AUTH).json()
        assert got["problem"] == "not_started" and got["watch"] and got["game_running"]
        assert got["since"].endswith("Z") and got["bootstrap"] == logger_install.bootstrap_line()
        done = c.put("/api/setup/config", headers=AUTH, json={"logger_watch": False}).json()
        assert done["logger_watch"] is False
        got = c.get("/api/logger/health", headers=AUTH).json()
        assert got["problem"] is None and got["since"] is None and not got["watch"]
        assert ctx.config.logger_watch is False


def test_scrolling_together_is_kept(tmp_path: Path) -> None:
    """The compare view's switch (M4-14): on unless turned off, kept in config.toml."""
    path = tmp_path / "config.toml"
    c, ctx = make(tmp_path, config_path=path)
    with c:
        assert c.get("/api/setup/status", headers=AUTH).json()["compare_sync"] is True
        done = c.put("/api/setup/config", headers=AUTH, json={"compare_sync": False}).json()
        assert done["compare_sync"] is False and ctx.config.compare_sync is False
        assert config.load(path).compare_sync is False
        done = c.put("/api/setup/config", headers=AUTH, json={"compare_sync": None}).json()
        assert done["compare_sync"] is True


def test_the_window_choices_are_kept(tmp_path: Path) -> None:
    """Theme, layout of the saves and recording reminder: the window's own storage is lost."""
    path = tmp_path / "config.toml"
    c, _ = make(tmp_path, config_path=path)
    with c:
        got = c.get("/api/setup/status", headers=AUTH).json()
        assert got["theme"] is None and got["saves_layout"] == "grid"
        assert got["recording_consent"] is False
        sent = {"theme": "dark", "saves_layout": "list", "recording_consent": True}
        done = c.put("/api/setup/config", headers=AUTH, json=sent).json()
        assert {k: done[k] for k in sent} == sent
        kept = config.load(path)
        assert (kept.theme, kept.saves_layout, kept.recording_consent) == ("dark", "list", True)
        back = {"theme": None, "saves_layout": "grid"}
        done = c.put("/api/setup/config", headers=AUTH, json=back).json()
        assert {k: done[k] for k in back} == back and done["recording_consent"] is True
        assert c.put("/api/setup/config", headers=AUTH, json={"theme": "x"}).status_code == 422


def test_the_switch_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    assert Config().logger_watch
    config.save(Config(logger_watch=False), path)
    assert config.load(path).logger_watch is False


def test_the_capture_notes_a_save_without_marker(tmp_path: Path) -> None:
    from bg3chronicles.capture import CaptureService, Staged
    from tests.unit.test_capture import game_save

    slots = tmp_path / "Story"
    slot = new_slot(slots)

    def deliver(staged: Staged) -> dict[str, str]:
        staged.discard()
        return {"status": "importing"}

    svc = CaptureService(lambda: slots, deliver, settle=0.0, staging=tmp_path, wall=lambda: 50.0)
    svc.tick()
    assert svc.unannounced is None
    game_save(slot, 1)
    svc.tick()
    svc.tick()
    assert svc.unannounced == 50.0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_processes_on_windows() -> None:
    me = {name for pid, name in gameprocess._processes() if pid == os.getpid()}
    assert me
    since = gameprocess._started(os.getpid())
    assert since is not None and 0 <= time.time() - since < 86_400
    assert gameprocess.running_since(n.upper() for n in me)
    assert gameprocess._started(0) is None  # Windows keeps it to itself


def test_the_game_is_not_there(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gameprocess, "_processes", lambda: [(4, "System"), (9, "BG3_DX11.exe")])
    monkeypatch.setattr(gameprocess, "_started", lambda pid: None)
    assert gameprocess.running_since() == 0.0
    assert gameprocess.running_since(["other.exe"]) is None


def test_outside_windows_nothing_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert gameprocess._processes() == [] and gameprocess._started(1) is None

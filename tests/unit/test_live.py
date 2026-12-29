"""The Chronicle log while the game writes it (M4-02): reading part by part, when a sitting is
live, the session kept up to date, the view and its route."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import events, live
from bg3chronicles.api.routers import live as router
from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import chronicle as C
from tests.unit.test_api import AUTH, make
from tests.unit.test_chronicle import ANNIE_GAME, EVENING, SHART, rec, store, who

__all__ = ["store"]  # the fixture

NAME = "20261203212848"


class Clock:
    def __init__(self) -> None:
        self.now = time.time()

    def __call__(self) -> float:
        return self.now


class Game:
    """The logger: every flush is a new part."""

    def __init__(self, root: Path, clock: Clock, name: str = NAME) -> None:
        self.folder = root / name
        self.folder.mkdir(parents=True)
        self.clock = clock
        self.part = 0

    def write(self, records: list[dict[str, Any]], end: str = "\n") -> Path:
        path = self.folder / f"part-{self.part:04d}.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in records) + end, "utf-8")
        os.utime(path, (self.clock.now, self.clock.now))
        self.part += 1
        return path


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "chronicle"
    folder.mkdir()
    return folder


def test_reads_only_new_parts(root: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    real = live.open_shared
    monkeypatch.setattr(live, "open_shared", lambda p: (opened.append(p.name), real(p))[1])
    reader = live.LiveLog(lambda: root, clock=clock)
    reader.tick()
    assert reader.current() is None  # no sitting at all
    game = Game(root, clock)
    game.write(EVENING[:3])
    reader.tick()
    reader.tick()
    game.write(EVENING[2:6])  # a line written twice
    reader.tick()
    tail = reader.current()
    assert tail is not None and [r["n"] for r, _ in tail.ordered] == [0, 1, 2, 3, 4, 5]
    assert opened == ["part-0000.jsonl", "part-0001.jsonl"]


def test_a_part_half_written(root: Path, clock: Clock) -> None:
    game = Game(root, clock)
    game.write(EVENING[:2])
    path = game.write(EVENING[2:4], end="")  # no newline yet
    tail = live.Tail(game.folder)
    assert tail.poll() == 2
    path.write_text(path.read_text("utf-8") + "\n", "utf-8")
    assert tail.poll() == 2 and tail.poll() == 0
    path = game.write([], end='{"k": "broken')  # cut short by a crash, others after it
    game.write(EVENING[4:5])
    assert tail.poll() == 1
    gone = live.Tail(root / "none")
    assert gone.poll() == 0 and not gone.ended


def test_a_part_that_cannot_be_opened(
    root: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = Game(root, clock)
    game.write(EVENING[:2])
    tail = live.Tail(game.folder)
    with monkeypatch.context() as m:

        def locked(path: Path) -> Any:
            raise PermissionError(path)

        m.setattr(live, "open_shared", locked)
        assert tail.poll() == 0
    assert tail.poll() == 2


def test_when_it_is_live(root: Path, clock: Clock) -> None:
    old = Game(root, clock, "20261201203122")
    clock.now -= live.ACTIVE + 1
    old.write(EVENING[:2])
    clock.now += live.ACTIVE + 1
    reader = live.LiveLog(lambda: root, clock=clock)
    reader.tick()
    assert reader.current() is None  # closed long ago: not even opened
    game = Game(root, clock)
    reader.tick()
    assert reader.current() is None  # a folder without parts
    game.write(EVENING[:2])
    reader.tick()
    assert (tail := reader.current()) is not None and tail.name == NAME and not tail.ended
    clock.now += live.ACTIVE - 1
    assert reader.current() is not None
    clock.now += 2
    reader.tick()
    assert reader.current() is None  # silent for too long
    game.write([rec(2, "2026-12-03 21:50:00", "shutdown", state="Running")])
    reader.tick()
    assert (tail := reader.current()) is not None and tail.ended
    assert live.LiveLog(lambda: None).current() is None and live.newest(root / "none") is None


def test_told_at_most_once_a_minute(root: Path, clock: Clock) -> None:
    told: list[tuple[str, int]] = []
    reader = live.LiveLog(lambda: root, lambda t: told.append((t.name, len(t.rows))), clock=clock)
    game = Game(root, clock)
    game.write(EVENING[:2])
    reader.tick()
    assert told == [(NAME, 2)]
    game.write(EVENING[2:4])
    reader.tick()
    assert len(told) == 1  # too soon
    clock.now += live.REFRESH_S
    reader.tick()
    assert told[-1] == (NAME, 4)
    reader.tick()
    game.write(EVENING[4:6])
    reader.tick()
    assert len(told) == 2
    later = Game(root, clock, "20261203230000")  # a save loaded: a new sitting
    later.write(EVENING[:1])
    reader.tick()
    assert told[2:] == [(NAME, 6), ("20261203230000", 1)]
    later.write([rec(1, "2026-12-03 23:30:00", "shutdown")])
    reader.tick()
    assert told[-1] == ("20261203230000", 2)  # the end is told at once


def test_thread(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    game = Game(root, Clock())
    game.write(EVENING[:2])
    calls = {"n": 0}
    real = live.newest

    def flaky(folder: Path | None) -> Path | None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("one bad poll")
        return real(folder)

    monkeypatch.setattr(live, "newest", flaky)
    reader = live.LiveLog(lambda: root, interval=0.01).start()
    assert reader.start() is reader and reader.running
    for _ in range(500):
        if reader.current():
            break
        time.sleep(0.01)
    assert reader.current() is not None
    reader.stop()
    assert not reader.running


def test_session_follows_the_game(store: SessionStore, root: Path, clock: Clock) -> None:
    game = Game(root, clock)
    game.write(EVENING[:4])
    sid = store.create(number=4, snapshot_before="s03", snapshot_after="s04")["session_id"]
    C.import_logs(store, sid, root, [NAME])
    before = events.index(store)
    tail = live.Tail(game.folder)
    tail.poll()
    assert live.refresh_sessions(store, tail, None) == sid
    assert store.get(sid)["logs"][0]["lines"] == 4  # nothing new
    game.write(EVENING[4:])
    tail.poll()
    live.refresh_sessions(store, tail, None)
    entry = store.get(sid)["logs"][0]
    assert entry["lines"] == len(EVENING) and entry["saves"] == ["2026-12-03T23:58:00.500Z"]
    copy = C.copy_path(store, sid, NAME).read_text("utf-8")
    assert len(copy.splitlines()) == len(EVENING)
    assert entry == C.sitting(game.folder).entry(entry["sha256"])  # as a whole import would
    assert len(events.index(store)) > len(before)  # the index noticed
    other = live.Tail(root / "20261210210835")
    assert live.refresh_sessions(store, other, None) is None
    assert not C.refresh(store, sid, other.folder, [], None)


def test_view(store: SessionStore, root: Path, clock: Clock) -> None:
    game = Game(root, clock)
    game.write(EVENING[:7])
    tail = live.Tail(game.folder)
    tail.poll()
    cfg = router._campaign(store.root)
    v = live.view(store, tail, cfg, [])
    assert v is not None and v["version"] == "0.2.0" and v["session_id"] is None
    assert v["combat"]["data"]["rounds"] == 1 and v["combat"]["data"]["kills"] == 1
    assert [e["kind"] for e in v["events"]] == ["kill", "combat"]  # newest first
    assert v["events"][0]["actors"][0]["player"] == "Calcalaida"
    n = len(EVENING)
    annie, shart = who(ANNIE_GAME, "Annie"), who(SHART, "Shadowheart")
    game.write([
        *EVENING[7:],
        rec(n, "2026-12-04 00:01:00", "approval", companion=shart, toward=annie, value=7),
        rec(n + 1, "2026-12-04 00:01:01", "approval", companion=shart, toward=annie, value=7),
        rec(n + 2, "2026-12-04 00:02:00", "item", who=annie, item="Apple"),
        rec(n + 3, "2026-12-04 00:03:00", "quest", quest="QUEST_X", step="S1", who=annie),
        rec(n + 4, "2026-12-04 00:04:00", "game_state", to="Save"),
    ])  # fmt: skip
    tail.poll()
    v = live.view(store, tail, cfg, [])
    assert v is not None and v["combat"] is None and v["saving"] and v["saves"] == 2
    assert v["counts"] == {"combats": 1, "kills": 1, "downed": 1, "deaths": 1}
    kinds = [e["kind"] for e in v["events"]]
    assert "item" not in kinds and kinds[:2] == ["quest.step", "approval"]
    assert kinds.count("approval") == 1  # not the first total, nor one that did not change
    assert v["events"][1]["data"]["delta"] == 5


def test_route(store: SessionStore, root: Path, tmp_path: Path, clock: Clock) -> None:
    c, ctx = make(tmp_path, campaign=store.snapshots, chronicle_root=lambda: root)
    assert c.get("/c/live", headers=AUTH).json() is None  # no reader (tests, dev tools)
    game = Game(root, clock)
    game.write(EVENING)
    sid = store.create(number=4, snapshot_before="s03", snapshot_after="s04")["session_id"]
    C.import_logs(store, sid, root, [NAME])
    game.write([rec(len(EVENING), "2026-12-04 00:05:00", "long_rest")])
    (tmp_path / "gone").mkdir()
    ctx.config.remember_campaign(str(tmp_path / "gone"))
    (tmp_path / "gone").rmdir()
    ctx.config.campaigns.reverse()  # a missing folder first does not stop the others
    ctx.live = live.LiveLog(ctx.chronicle_root, lambda t: router.grown(ctx, t), clock=clock)
    ctx.live.tick()
    assert store.get(sid)["logs"][0]["lines"] == len(EVENING) + 1
    entry = next(e for e in ctx.config.campaigns if Path(e.path) == store.root)
    v = c.get(f"/api/campaigns/{entry.id}/live", headers=AUTH).json()
    assert v["session_id"] == sid and v["events"][0]["kind"] == "rest.long" and not v["ended"]


def test_started_with_the_app(root: Path, tmp_path: Path) -> None:
    _, ctx = make(tmp_path, chronicle_root=lambda: root)
    reader = router.start(ctx)
    assert reader.running
    reader.stop()


def test_another_campaigns_sitting(store: SessionStore, root: Path, clock: Clock) -> None:
    game = Game(root, clock, "20261220200000")
    game.write([rec(0, "2026-12-20 20:00:00", "session_start", version="0.3.0"),
                rec(1, "2026-12-20 21:00:00", "game_state", to="Save")])  # fmt: skip
    tail = live.Tail(game.folder)
    tail.poll()
    theirs = [[{"snapshot_id": "x", "save_time": "2026-12-20T21:00:03Z"}]]
    assert live.view(store, tail, None, theirs) is None
    assert live.view(store, tail, None, []) is not None

"""Capture of the Honour Mode slot (M3-03, ADR-018) on synthetic saves: the sequence measured in
M3-02 (``.lsv`` → ``.lsv.old``, a gap, the new file, its mtime set afterwards), a file read half
written, the routing to the campaign of the playthrough, the API."""

from __future__ import annotations

import os
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import campaign, capture, config
from bg3chronicles.api.routers import capture as capture_api
from bg3chronicles.capture import (
    EXPECT_S,
    FAST_S,
    LSV,
    OLD,
    WEBP,
    CaptureError,
    CaptureService,
    SlotWatcher,
    Staged,
    pick_campaign,
    stage,
)
from bg3chronicles.config import CampaignEntry, Config
from bg3chronicles.live import LiveLog
from bg3chronicles.snapshots import SnapshotStore
from tests.synth.save import build_save
from tests.unit.test_api import AUTH, make, wait

RUN_A = "3ccb8335-b882-219d-9c28-d8a7c3a4d007"
RUN_B = "aab37cbe-06bd-4028-290c-226eae655867"
LOADS = [f"095cd412-cbb2-0b2a-0d04-2ef01931{n:04d}" for n in range(10)]


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def new_slot(root: Path, run: str = RUN_A, load: int = 0) -> Path:
    slot = root / f"{run}__HonourMode"
    slot.mkdir(parents=True)
    build_save(slot / LSV, run_id=run, load_id=LOADS[load])
    (slot / WEBP).write_bytes(b"RIFF webp 0")
    os.utime(slot / LSV, (1_796_000_000, 1_796_000_000))
    return slot


def game_save(slot: Path, load: int, run: str = RUN_A, truncate: bool = False) -> None:
    """What BG3 does, all at once: thumbnail, rename aside, new file, old one gone, mtime set
    to the save time (whole seconds)."""
    (slot / WEBP).write_bytes(f"RIFF webp {load}".encode())
    os.replace(slot / LSV, slot / OLD)
    build_save(slot / LSV, run_id=run, load_id=LOADS[load])
    if truncate:
        data = (slot / LSV).read_bytes()
        (slot / LSV).write_bytes(data[: len(data) // 2])
    (slot / OLD).unlink()
    t = 1_796_000_000 + 60 * load
    os.utime(slot / LSV, (t, t))


# ----------------------------------------------------------------------------- the watcher


def test_the_slot_at_start_is_not_captured(tmp_path: Path) -> None:
    clock = Clock()
    w = SlotWatcher(new_slot(tmp_path), clock=clock)
    clock.t += 60
    assert w.poll() is None and w.poll() is None


def test_the_measured_sequence(tmp_path: Path) -> None:
    clock = Clock()
    slot = new_slot(tmp_path)
    w = SlotWatcher(slot, settle=2.0, clock=clock)
    os.replace(slot / LSV, slot / OLD)  # Save → Running: the old file moved aside
    assert w.poll() is None
    clock.t += 4.5  # nothing to copy while .lsv.old is there, however long
    assert w.poll() is None
    build_save(slot / LSV, run_id=RUN_A, load_id=LOADS[1])  # the new file, whole
    (slot / OLD).unlink()
    assert w.poll() is None
    clock.t += 0.4
    os.utime(slot / LSV, (1_796_000_100, 1_796_000_100))  # the game sets its mtime
    assert w.poll() is None
    clock.t += 1.9
    assert w.poll() is None  # not yet 2 s since the last change
    clock.t += 0.2
    assert w.poll() == slot / LSV
    w.done("captured")
    clock.t += 10
    assert w.poll() is None  # handled


def test_an_old_file_still_there_means_wait(tmp_path: Path) -> None:
    clock = Clock()
    slot = new_slot(tmp_path)
    w = SlotWatcher(slot, clock=clock)
    (slot / OLD).write_bytes(b"old")
    build_save(slot / LSV, run_id=RUN_A, load_id=LOADS[1])
    w.poll()
    clock.t += 30
    assert w.poll() is None


def test_invalid_copies_are_retried_then_given_up(tmp_path: Path) -> None:
    clock = Clock()
    slot = new_slot(tmp_path)
    w = SlotWatcher(slot, settle=2.0, attempts=3, clock=clock)
    game_save(slot, 1, truncate=True)
    w.poll()
    clock.t += 3
    for _ in range(2):
        assert w.poll() == slot / LSV
        assert w.done("invalid") is False
    assert w.poll() == slot / LSV
    assert w.done("invalid") is True
    assert w.poll() is None
    game_save(slot, 2)  # the next save starts afresh
    w.poll()
    clock.t += 3
    assert w.poll() == slot / LSV


def test_a_copy_that_changed_waits_for_stillness(tmp_path: Path) -> None:
    clock = Clock()
    slot = new_slot(tmp_path)
    w = SlotWatcher(slot, settle=2.0, clock=clock)
    game_save(slot, 1)
    w.poll()
    clock.t += 3
    assert w.poll() is not None
    w.done("changed")
    assert w.poll() is None
    clock.t += 2
    assert w.poll() is not None


# ----------------------------------------------------------------------------- the copy


def test_stage_copies_and_checks(tmp_path: Path) -> None:
    slot = new_slot(tmp_path)
    staged = stage(slot / LSV, tmp_path)
    assert staged.lsv.read_bytes() == (slot / LSV).read_bytes()
    assert (staged.folder / WEBP).read_bytes() == b"RIFF webp 0"
    assert staged.size == (slot / LSV).stat().st_size
    staged.discard()
    assert not staged.folder.exists()


@pytest.mark.parametrize("cut", ["half", "tail", "zeros"])
def test_a_half_written_save_is_refused(tmp_path: Path, cut: str) -> None:
    slot = new_slot(tmp_path)
    data = (slot / LSV).read_bytes()
    broken = {"half": data[: len(data) // 2], "tail": data[:-16],
              "zeros": data[:40] + b"\0" * (len(data) - 40)}[cut]  # fmt: skip
    (slot / LSV).write_bytes(broken)
    with pytest.raises(CaptureError) as err:
        stage(slot / LSV, tmp_path / "staging")
    assert err.value.code == "invalid"
    assert not list((tmp_path / "staging").iterdir())  # nothing left behind


def test_a_file_written_during_the_copy_is_refused(tmp_path: Path, monkeypatch: Any) -> None:
    slot = new_slot(tmp_path)
    real = capture.open_shared

    def writing(path: Any) -> Any:
        f = real(path)
        if Path(path).name == LSV:
            with open(path, "ab") as g:
                g.write(b"more")
        return f

    monkeypatch.setattr(capture, "open_shared", writing)
    with pytest.raises(CaptureError) as err:
        stage(slot / LSV, tmp_path)
    assert err.value.code == "changed"


def test_a_file_gone_is_a_change(tmp_path: Path) -> None:
    with pytest.raises(CaptureError) as err:
        stage(tmp_path / LSV, tmp_path)
    assert err.value.code == "changed"


def test_old_staging_folders_are_cleaned(tmp_path: Path) -> None:
    old = tmp_path / "bg3c-capture-old"
    new = tmp_path / "bg3c-capture-new"
    other = tmp_path / "keep"
    for d in (old, new, other):
        d.mkdir()
    past = time.time() - 7200
    os.utime(old, (past, past))
    os.utime(other, (past, past))
    capture.clean_staging(tmp_path)
    assert not old.exists() and new.exists() and other.exists()


# ----------------------------------------------------------------------------- the service


def service(root: Path, clock: Clock, delivered: list[Staged]) -> CaptureService:
    def deliver(staged: Staged) -> dict[str, Any]:
        delivered.append(staged)
        return {"status": "imported", "campaign": "c1"}

    return CaptureService(lambda: root, deliver, settle=2.0, staging=root.parent / "st",
                          clock=clock)  # fmt: skip


def test_every_save_gives_exactly_one_copy(tmp_path: Path) -> None:
    clock = Clock()
    root = tmp_path / "Story"
    slot = new_slot(root)
    (tmp_path / "st").mkdir()
    delivered: list[Staged] = []
    svc = service(root, clock, delivered)
    svc.tick()
    assert svc.watching == [slot.name]
    for load in (1, 2, 3):  # three saves ~11 s apart, as on 16 December
        game_save(slot, load)
        for _ in range(12):
            svc.tick()
            clock.t += 1
    assert len(delivered) == 3
    assert len({s.sha256 for s in delivered}) == 3
    assert [e["status"] for e in svc.events] == ["imported"] * 3


def test_a_truncated_save_never_reaches_a_campaign(tmp_path: Path) -> None:
    clock = Clock()
    root = tmp_path / "Story"
    slot = new_slot(root)
    (tmp_path / "st").mkdir()
    delivered: list[Staged] = []
    svc = service(root, clock, delivered)
    svc.tick()
    game_save(slot, 1, truncate=True)
    for _ in range(10):
        svc.tick()
        clock.t += 1
    assert delivered == []
    assert [e["status"] for e in svc.events] == ["failed"]
    assert not list((tmp_path / "st").iterdir())


def test_a_slot_appearing_later_is_watched(tmp_path: Path) -> None:
    clock = Clock()
    root = tmp_path / "Story"
    root.mkdir()
    delivered: list[Staged] = []
    svc = service(root, clock, delivered)
    svc.tick()
    assert svc.watching == []
    slot = new_slot(root, RUN_B)
    svc.tick()
    assert svc.watching == [slot.name]
    slot.rename(root / "gone")
    svc.tick()
    assert svc.watching == []


def test_a_failed_delivery_is_reported(tmp_path: Path) -> None:
    clock = Clock()
    root = tmp_path / "Story"
    slot = new_slot(root)

    def deliver(staged: Staged) -> dict[str, Any]:
        raise OSError("disk full")

    svc = CaptureService(lambda: root, deliver, settle=0.0, staging=tmp_path, clock=clock)
    svc.tick()
    game_save(slot, 1)
    svc.tick()
    svc.tick()
    assert [e["status"] for e in svc.events] == ["error"]
    assert not list(tmp_path.glob("bg3c-capture-*"))


def test_the_thread_runs_and_stops(tmp_path: Path) -> None:
    svc = CaptureService(lambda: None, lambda s: {}, interval=0.01).start()
    assert svc.running
    svc.stop()
    assert not svc.running


# ----------------------------------------------------------------------------- the log's marker


def test_the_marker_announces_and_never_decides(tmp_path: Path) -> None:
    root = tmp_path / "Story"
    slot = new_slot(root)
    clock, wall = Clock(), Clock()
    marks: list[float | None] = [None]
    got: list[bool] = []

    def deliver(staged: Staged) -> dict[str, Any]:
        got.append(staged.marked)
        staged.discard()
        return {"status": "importing"}

    svc = CaptureService(lambda: root, deliver, staging=tmp_path, clock=clock,
                         marker=lambda: marks[-1], wall=wall)  # fmt: skip
    svc.tick()
    assert not svc.expecting
    marks.append(wall.t)  # Running -> Save: the old file is still in place
    assert svc.expecting
    for _ in range(12):
        svc.tick()
        clock.t += 0.25
        wall.t += 0.25
    assert not got
    game_save(slot, 1)
    svc.tick()
    clock.t += 1.9
    svc.tick()
    assert not got  # still the two seconds of quiet
    clock.t += 0.2
    svc.tick()
    assert got == [True] and not svc.expecting  # served: back to the slow pace
    game_save(slot, 2)  # a save the log did not announce
    for _ in range(4):
        svc.tick()
        clock.t += 1
    assert got == [True, False]
    marks.append(wall.t)
    wall.t += EXPECT_S
    assert not svc.expecting  # announced long ago: a save of another kind of game


def test_the_pace_follows_the_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    marks: list[float] = [1000.0]
    svc = CaptureService(lambda: None, lambda s: {}, marker=lambda: marks[-1],
                         wall=lambda: 1005.0 if len(waits) < 1 else 2000.0)  # fmt: skip

    def wait(seconds: float) -> bool:
        waits.append(seconds)
        if len(waits) == 2:
            svc._stop.set()
        return True

    monkeypatch.setattr(svc._stop, "wait", wait)
    svc._run()
    assert waits == [FAST_S, svc.interval]


def test_the_log_gives_the_marker(tmp_path: Path) -> None:
    folder = tmp_path / "chronicle" / "20261216214741"
    folder.mkdir(parents=True)
    line = '{"k": "game_state", "to": "%s", "n": %d, "clock": "2026-12-16 22:35:%02d.4200000"}\n'
    (folder / "part-0000.jsonl").write_text(line % ("Running", 0, 1), "utf-8")
    _, ctx = make(tmp_path, chronicle_root=lambda: tmp_path / "chronicle")
    svc = capture_api.start(ctx)
    assert svc.marker() is None  # no reader
    ctx.live = LiveLog(ctx.chronicle_root)
    assert svc.marker() is None  # no sitting
    ctx.live.tick()
    assert svc.marker() is None  # no save yet
    (folder / "part-0001.jsonl").write_text(line % ("Save", 1, 31), "utf-8")
    ctx.live.tick()
    svc.stop()
    when = datetime(2026, 12, 16, 22, 35, 31, 420000, tzinfo=UTC)
    assert svc.marker() == when.timestamp()


def test_an_announced_save_says_so(tmp_path: Path) -> None:
    root = tmp_path / "Story"
    slot = new_slot(root)
    store = SnapshotStore.open(tmp_path / "A")
    c, ctx = make(tmp_path, campaign=store, savegames=lambda: root)
    with c:
        staged = replace(stage(slot / LSV, tmp_path), marked=True)
        done = capture_api.deliver(ctx, staged)
        assert wait(c, done["job"])["result"]["status"] == "imported"
        assert store.snapshots()[0]["origin"] == "capture_log"


# ----------------------------------------------------------------------------- routing


def entry(tmp_path: Path, cid: str, run: str | None, **kw: Any) -> CampaignEntry:
    folder = tmp_path / cid
    folder.mkdir(exist_ok=True)
    return CampaignEntry(id=cid, path=str(folder), run_id=run, **kw)


def test_pick_campaign(tmp_path: Path) -> None:
    a = entry(tmp_path, "aaaaaaaa", RUN_A)
    a2 = entry(tmp_path, "aaaaaaa2", RUN_A)
    b = entry(tmp_path, "bbbbbbbb", RUN_B)
    new = entry(tmp_path, "cccccccc", None)
    assert pick_campaign([a, b], RUN_B, a) is b
    assert pick_campaign([a, a2], RUN_A, a2) is a2  # the open one first
    assert pick_campaign([a, a2], RUN_A, None) is a
    assert pick_campaign([a, new], RUN_B, new) is new  # a new campaign takes its first save
    assert pick_campaign([a, new], RUN_B, a) is None  # M3-07 will propose a campaign
    assert pick_campaign([a, b], None, a) is None
    b.capture = False
    assert pick_campaign([a, b], RUN_B, None) is None
    a.archived = True
    assert pick_campaign([a], RUN_A, None) is None
    gone = CampaignEntry(id="dddddddd", path=str(tmp_path / "nope"), run_id=RUN_A)
    assert pick_campaign([gone], RUN_A, None) is None


def test_capture_switch_in_config(tmp_path: Path) -> None:
    cfg = Config()
    e = cfg.add_campaign(str(tmp_path / "A"))
    assert e.capture is True
    e.capture = False
    path = tmp_path / "config.toml"
    config.save(cfg, path)
    assert "capture = false" in path.read_text(encoding="utf-8")
    assert config.load(path).campaigns[0].capture is False
    e.capture = True
    config.save(cfg, path)
    assert config.load(path).campaigns[0].capture is True


# ----------------------------------------------------------------------------- the API


def test_capture_lands_in_the_campaign_of_its_playthrough(tmp_path: Path) -> None:
    root = tmp_path / "Savegames" / "Story"
    slot_b = new_slot(root, RUN_B)
    store_a = SnapshotStore.open(tmp_path / "A")
    c, ctx = make(tmp_path, campaign=store_a, savegames=lambda: root)
    with c:
        a_id = c.get("/api/campaign", headers=AUTH).json()["id"]
        campaign.save(campaign.CampaignConfig(name="A", run_id=RUN_A), tmp_path / "A")
        b = ctx.config.add_campaign(str(tmp_path / "B"))
        SnapshotStore.open(tmp_path / "B")
        campaign.save(campaign.CampaignConfig(name="B", run_id=RUN_B), tmp_path / "B")
        clock = Clock()
        svc = CaptureService(ctx.savegames, lambda s: capture_api.deliver(ctx, s), settle=2.0,
                             staging=tmp_path, clock=clock)  # fmt: skip
        ctx.capture = svc
        svc.tick()
        game_save(slot_b, 1, run=RUN_B)
        for _ in range(4):
            svc.tick()
            clock.t += 1
        status = c.get("/api/capture", headers=AUTH).json()
        assert status["running"] is False and status["slots"] == [slot_b.name]
        job_id = status["events"][-1]["job"]
        view = wait(c, job_id)
        assert view["kind"] == "capture" and view["campaign"] == b.id
        assert view["result"]["status"] == "imported"
        snaps = c.get(f"/api/campaigns/{b.id}/snapshots", headers=AUTH).json()
        assert len(snaps) == 1
        assert ctx.store_for(b).meta(snaps[0]["snapshot_id"])["origin"] == "capture"
        assert c.get(f"/api/campaigns/{a_id}/snapshots", headers=AUTH).json() == []
        event = c.get("/api/capture", headers=AUTH).json()["events"][-1]
        assert event["status"] == "imported" and event["snapshot_id"] == snaps[0]["snapshot_id"]
        assert not list(tmp_path.glob("bg3c-capture-*"))  # the staging copy is gone

        # switched off in B: the next save of B's playthrough goes nowhere
        lib = c.patch(f"/api/library/{b.id}", json={"capture": False}, headers=AUTH).json()
        assert next(e for e in lib["campaigns"] if e["id"] == b.id)["capture"] is False
        assert ctx.config.entry(b.id).capture is False  # type: ignore[union-attr]
        game_save(slot_b, 2, run=RUN_B)
        for _ in range(4):
            svc.tick()
            clock.t += 1
        last = c.get("/api/capture", headers=AUTH).json()["events"][-1]
        assert last["status"] == "unassigned" and last["detail"] == RUN_B
        assert len(c.get(f"/api/campaigns/{b.id}/snapshots", headers=AUTH).json()) == 1
        # archiving still works alone, and leaves the switch as it is
        c.patch(f"/api/library/{b.id}", json={"archived": True}, headers=AUTH)
        assert ctx.config.entry(b.id).capture is False  # type: ignore[union-attr]


def test_status_without_capture(tmp_path: Path) -> None:
    c, _ = make(tmp_path)
    with c:
        assert c.get("/api/capture", headers=AUTH).json() == {
            "running": False, "savegames_dir": None, "slots": [], "events": []}  # fmt: skip

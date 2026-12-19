"""Sorting by playthrough (M3-07): saves by ``run_id``, Chronicle logs by save marker or time,
proposals of a campaign for the playthroughs no campaign follows, on synthetic saves."""

from __future__ import annotations

import datetime
import os
from pathlib import Path
from typing import Any

from bg3chronicles import campaign, config, sorting
from bg3chronicles.config import CampaignEntry, Config
from bg3chronicles.save import list_saves
from bg3chronicles.sessions.chronicle import Sitting
from bg3chronicles.snapshots import SnapshotStore
from tests.synth.save import build_save
from tests.unit.test_api import AUTH, make, wait

RUN_A = "3ccb8335-b882-219d-9c28-d8a7c3a4d007"
RUN_B = "aab37cbe-06bd-4028-290c-226eae655867"
RUN_C = "132f11ab-9cf9-88ec-ae4c-4cb94baa2d20"


def write_save(root: Path, folder: str, run: str | None, mtime: int, thumb: bool = True) -> Path:
    d = root / folder
    d.mkdir(parents=True)
    name = folder.split("__", 1)[1]
    lsv = build_save(d / f"{name}.lsv", run_id=run, load_id=None)
    if thumb:
        (d / f"{name}.WebP").write_bytes(b"RIFF thumb")
    os.utime(lsv, (mtime, mtime))
    return lsv


def entry(cid: str, run: str | None, path: Path, **kw: Any) -> CampaignEntry:
    return CampaignEntry(id=cid, path=str(path), run_id=run, **kw)


# ----------------------------------------------------------------------------- saves


def test_campaign_for_run(tmp_path: Path) -> None:
    a = entry("aaaaaaaa", RUN_A, tmp_path, archived=True)
    a2 = entry("aaaaaaa2", RUN_A, tmp_path)
    b = entry("bbbbbbbb", RUN_B, tmp_path)
    assert sorting.campaign_for_run([a, a2, b], RUN_A) is a2  # not archived first
    assert sorting.campaign_for_run([a, b], RUN_A) is a
    assert sorting.campaign_for_run([a, b], RUN_C) is None
    assert sorting.campaign_for_run([a, b], None) is None


def test_unknown_runs(tmp_path: Path) -> None:
    root = tmp_path / "Story"
    write_save(root, "Nab-1__AutoSave_0", RUN_B, 1_766_000_000, thumb=False)
    write_save(root, "Nab-2__Camp", RUN_B, 1_767_000_000)
    write_save(root, "Nab-3__AutoSave_1", RUN_B, 1_767_500_000, thumb=False)
    write_save(root, "Tav-1__AutoSave_0", RUN_C, 1_785_000_000)
    write_save(root, f"{RUN_A}__HonourMode", RUN_A, 1_796_000_000)
    write_save(root, "Old__NoRun", None, 1_700_000_000)
    saves = list_saves(root)
    known = [entry("aaaaaaaa", RUN_A, tmp_path)]
    found = sorting.unknown_runs(saves, known)
    assert [p["run_id"] for p in found] == [RUN_C, RUN_B]  # newest last save first
    b = found[1]
    assert (b["saves"], b["newest"], b["cover"]) == (3, "Nab-3__AutoSave_1", "Nab-2__Camp")
    assert b["first_save"] <= b["last_save"]  # synthetic saves share one save time
    assert [p["run_id"] for p in sorting.unknown_runs(saves, known, [RUN_C])] == [RUN_B]
    # an archived campaign still follows its playthrough
    known.append(entry("bbbbbbbb", RUN_B, tmp_path, archived=True))
    assert [p["run_id"] for p in sorting.unknown_runs(saves, known)] == [RUN_C]


# ----------------------------------------------------------------------------- logs


def sit(name: str, first: str, last: str, saves: list[str]) -> Sitting:
    return Sitting(name, Path(name), 10, first, last, "0.3.0", saves)


def snaps(*times: str) -> list[dict[str, Any]]:
    return [{"snapshot_id": t, "save_time": t} for t in times]


def test_foreign_logs() -> None:
    mine = snaps("2026-12-10T23:49:28Z")
    theirs = snaps("2026-12-16T23:44:36Z")
    sittings = [
        # a save marker 4 s from the other campaign's snapshot: theirs
        sit("A", "2026-12-16T21:47:41.000Z", "2026-12-16T23:45:00.000Z",
            ["2026-12-16T23:44:35.722Z"]),
        # a marker matching ours too: stays ours
        sit("B", "2026-12-10T21:08:35.000Z", "2026-12-10T23:50:00.000Z",
            ["2026-12-10T23:49:25.642Z"]),
        # no marker, an hour after their snapshot: theirs by time
        sit("C", "2026-12-17T00:30:00.000Z", "2026-12-17T00:40:00.000Z", []),
        # no marker, near nobody: stays proposed everywhere
        sit("D", "2026-12-01T20:31:22.000Z", "2026-12-01T20:40:00.000Z", []),
        # a marker near nobody's snapshot: stays
        sit("E", "2026-12-20T20:00:00.000Z", "2026-12-20T21:00:00.000Z",
            ["2026-12-20T20:30:00.000Z"]),
    ]  # fmt: skip
    assert sorting.foreign_logs(sittings, mine, [theirs]) == {"A", "C"}
    assert sorting.foreign_logs(sittings, mine, []) == set()
    assert sorting.foreign_logs(sittings, theirs, [mine]) == {"B"}


# ----------------------------------------------------------------------------- config


def test_dismissed_runs_in_config(tmp_path: Path) -> None:
    cfg = Config(dismissed_runs=[RUN_C])
    path = tmp_path / "config.toml"
    config.save(cfg, path)
    assert config.load(path).dismissed_runs == [RUN_C]
    config.save(Config(), path)
    assert "dismissed_runs" not in path.read_text(encoding="utf-8")


# ----------------------------------------------------------------------------- API


def library_with(tmp_path: Path) -> tuple[Any, Any, Path]:
    root = tmp_path / "Savegames" / "Story"
    write_save(root, f"{RUN_A}__HonourMode", RUN_A, 1_796_000_000)
    write_save(root, "Nab-1__AutoSave_0", RUN_B, 1_766_000_000)
    write_save(root, "Nab-2__Camp", RUN_B, 1_767_000_000)
    write_save(root, "Tav-1__AutoSave_0", RUN_C, 1_785_000_000)
    store = SnapshotStore.open(tmp_path / "A")
    campaign.save(campaign.CampaignConfig(name="A", run_id=RUN_A), tmp_path / "A")
    c, ctx = make(tmp_path, campaign=store, savegames=lambda: root)
    return c, ctx, root


def test_saves_name_their_campaign(tmp_path: Path) -> None:
    c, _ctx, _ = library_with(tmp_path)
    with c:
        a_id = c.get("/api/campaign", headers=AUTH).json()["id"]
        rows = {r["folder"]: r for r in c.get("/api/saves", headers=AUTH).json()}
        assert rows[f"{RUN_A}__HonourMode"]["campaign"] == a_id
        assert rows[f"{RUN_A}__HonourMode"]["campaign_name"] == "A"
        assert rows["Nab-2__Camp"]["campaign"] is None
        scoped = c.get(f"/api/campaigns/{a_id}/saves", headers=AUTH).json()
        assert {r["folder"]: r["campaign"] for r in scoped}[f"{RUN_A}__HonourMode"] == a_id


def test_playthrough_proposals(tmp_path: Path) -> None:
    c, ctx, _ = library_with(tmp_path)
    with c:
        found = c.get("/api/playthroughs", headers=AUTH).json()
        assert [p["run_id"] for p in found] == [RUN_C, RUN_B]
        assert found[1]["leader"] and found[1]["name"].startswith(found[1]["leader"] + " · ")
        assert found[1]["saves"] == 2 and found[1]["newest"] == "Nab-2__Camp"

        # dismissed: no longer proposed, listed apart, then restored
        assert c.post(f"/api/playthroughs/{RUN_C}/dismiss", headers=AUTH).status_code == 204
        assert [p["run_id"] for p in c.get("/api/playthroughs", headers=AUTH).json()] == [RUN_B]
        assert [p["run_id"] for p in c.get("/api/playthroughs/dismissed", headers=AUTH).json()] \
            == [RUN_C]  # fmt: skip
        assert ctx.config.dismissed_runs == [RUN_C]
        assert c.delete(f"/api/playthroughs/dismissed/{RUN_C}", headers=AUTH).status_code == 204
        assert c.delete(f"/api/playthroughs/dismissed/{RUN_C}", headers=AUTH).status_code == 404
        assert c.post("/api/playthroughs/nope/dismiss", headers=AUTH).status_code == 404


def test_a_new_campaign_for_a_playthrough(tmp_path: Path) -> None:
    c, _ctx, _ = library_with(tmp_path)
    with c:
        target = {"root": str(tmp_path / "Normal"), "name": "Normale"}
        r = c.post(f"/api/playthroughs/{RUN_B}/campaign", json=target, headers=AUTH)
        assert r.status_code == 200, r.text
        body = r.json()
        new_id = body["campaign"]
        assert body["library"]["current"] == new_id  # opened at once
        assert campaign.load(tmp_path / "Normal").run_id == RUN_B  # type: ignore[union-attr]
        assert campaign.load(tmp_path / "Normal").name == "Normale"  # type: ignore[union-attr]
        view = wait(c, body["job"]["id"])
        assert view["campaign"] == new_id and view["result"]["status"] == "imported"
        snaps = c.get(f"/api/campaigns/{new_id}/snapshots", headers=AUTH).json()
        assert len(snaps) == 1
        assert snaps[0]["origin"] == "import" and snaps[0]["run_id"] == RUN_B
        assert [p["run_id"] for p in c.get("/api/playthroughs", headers=AUTH).json()] == [RUN_C]
        # both targets, or none: refused
        for bad in ({}, {"root": str(tmp_path / "X"), "campaign": new_id}):
            r = c.post(f"/api/playthroughs/{RUN_C}/campaign", json=bad, headers=AUTH)
            assert r.status_code == 422 and r.json()["error"]["code"] == "playthrough_target"


def test_an_existing_campaign_takes_a_playthrough(tmp_path: Path) -> None:
    c, ctx, _ = library_with(tmp_path)
    with c:
        a_id = c.get("/api/campaign", headers=AUTH).json()["id"]
        empty = ctx.config.add_campaign(str(tmp_path / "Empty"))
        SnapshotStore.open(tmp_path / "Empty")
        r = c.post(f"/api/playthroughs/{RUN_C}/campaign", json={"campaign": empty.id},
                   headers=AUTH)  # fmt: skip
        assert r.status_code == 200, r.text
        assert r.json()["library"]["current"] == a_id  # the open campaign stays open
        assert campaign.load(tmp_path / "Empty").run_id == RUN_C  # type: ignore[union-attr]
        wait(c, r.json()["job"]["id"])
        # a campaign that follows a playthrough already
        r = c.post(f"/api/playthroughs/{RUN_B}/campaign", json={"campaign": a_id}, headers=AUTH)
        assert r.status_code == 409 and r.json()["error"]["code"] == "campaign_other_run"
        r = c.post(f"/api/playthroughs/{RUN_B}/campaign", json={"campaign": "00000000"},
                   headers=AUTH)  # fmt: skip
        assert r.status_code == 404


def test_no_save_folder_no_proposals(tmp_path: Path) -> None:
    c, _ = make(tmp_path)
    with c:
        assert c.get("/api/playthroughs", headers=AUTH).json() == []


def test_proposals_skip_other_campaigns_logs(tmp_path: Path) -> None:
    """The logger's folder is shared: a log matching another campaign's snapshot is not
    proposed here."""
    logs = tmp_path / "chronicle"
    folder = logs / "20261216214741"
    folder.mkdir(parents=True)
    t0 = datetime.datetime(2026, 12, 16, 23, 44, 35, tzinfo=datetime.UTC)
    lines = [
        {"n": 1, "k": "session_start", "version": "0.3.0", "t": int(t0.timestamp()) - 600,
         "clock": (t0 - datetime.timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S.%f")},
        {"n": 2, "k": "game_state", "from": "Running", "to": "Save", "t": int(t0.timestamp()),
         "clock": t0.strftime("%Y-%m-%d %H:%M:%S.%f")},
    ]  # fmt: skip
    import json

    (folder / "part-0001.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n",
                                            encoding="utf-8")  # fmt: skip
    store_a = SnapshotStore.open(tmp_path / "A")
    c, ctx = make(tmp_path, campaign=store_a)
    with c:
        a_id = c.get("/api/campaign", headers=AUTH).json()["id"]
        assert [p["logs"] for p in
                c.get(f"/api/campaigns/{a_id}/sessions/proposals", headers=AUTH).json()] \
            == [["20261216214741"]]  # fmt: skip
        # campaign B holds the save of that marker
        b = ctx.config.add_campaign(str(tmp_path / "B"))
        (tmp_path / "B").mkdir()
        (tmp_path / "B" / "index.json").write_text(
            json.dumps(
                {
                    "schema_version": 3,
                    "snapshots": [{"snapshot_id": "s1", "save_time": "2026-12-16T23:44:36Z"}],
                }
            ),
            encoding="utf-8",
        )
        assert c.get(f"/api/campaigns/{a_id}/sessions/proposals", headers=AUTH).json() == []
        r = c.post(f"/api/campaigns/{a_id}/sessions/proposals/x/dismiss", headers=AUTH)
        assert r.status_code == 404
        assert c.get(f"/api/campaigns/{a_id}/sessions/proposals/dismissed",
                     headers=AUTH).json() == []  # fmt: skip
        assert b.id != a_id

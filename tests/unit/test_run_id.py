"""Playthrough id in the snapshots (M2-16): ``GameSessionID`` and ``GameID`` from ``meta.lsf``,
the campaign's ``run_id``, ``same_run``, the session proposal, the export and the warnings, on
synthetic saves of two playthroughs."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bg3chronicles import campaign, cli
from bg3chronicles.api import AppContext, create_app
from bg3chronicles.api.routers import jobs as jobs_router
from bg3chronicles.export import render_note
from bg3chronicles.save import read_summary
from bg3chronicles.schemas import SNAPSHOT_META_SCHEMA_VERSION
from bg3chronicles.sessions import SessionStore
from bg3chronicles.snapshots import SnapshotStore, other_run, same_run
from bg3chronicles.snapshots.store import INDEX
from tests.synth.save import build_save

RUN_A = "3CCB8335-B882-219D-9C28-D8A7C3A4D007"  # upper case: stored in lower case
RUN_B = "aab37cbe-06bd-4028-290c-226eae655867"
LOAD_1 = "095cd412-cbb2-0b2a-0d04-2ef0193155d3"
LOAD_2 = "d493d86c-a64d-bf45-a16b-75831ba3a2c9"
TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def save(root: Path, name: str, **ids: str | None) -> Path:
    folder = root / f"Player__{name}"
    folder.mkdir(parents=True)
    return build_save(folder / f"{name}.lsv", **ids)


@pytest.fixture
def saves(tmp_path: Path) -> Path:
    root = tmp_path / "Savegames"
    save(root, "RunA1", run_id=RUN_A, load_id=LOAD_1)
    save(root, "RunA2", run_id=RUN_A, load_id=LOAD_2)
    save(root, "RunB", run_id=RUN_B, load_id=LOAD_2)
    save(root, "Old")
    return root


def lsv(saves: Path, name: str) -> Path:
    return saves / f"Player__{name}" / f"{name}.lsv"


# ----------------------------------------------------------------------------- reading


def test_summary_reads_the_ids(saves: Path) -> None:
    s = read_summary(lsv(saves, "RunA1"))
    assert (s.run_id, s.load_id, s.leader) == (RUN_A.lower(), LOAD_1, "Tav il Grigio")
    old = read_summary(lsv(saves, "Old"))
    assert (old.run_id, old.load_id) == (None, None)


def test_import_records_the_ids(saves: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    meta = store.import_save(lsv(saves, "RunA1"), extract=False).meta
    assert meta["schema_version"] == SNAPSHOT_META_SCHEMA_VERSION == 1
    assert (meta["run_id"], meta["load_id"]) == (RUN_A.lower(), LOAD_1)
    assert meta["leader"] == "Tav il Grigio"
    assert store.snapshots()[0]["run_id"] == RUN_A.lower()
    old = store.import_save(lsv(saves, "Old"), extract=False).meta
    assert (old["run_id"], old["load_id"]) == (None, None)


def _strip(store: SnapshotStore, sid: str) -> None:
    """Make a snapshot look imported before M2-16."""
    path = store.path(sid) / "meta.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    for key in ("run_id", "load_id", "leader"):
        del meta[key]
    path.write_text(json.dumps(meta), encoding="utf-8")


def test_older_snapshots_are_filled_in_on_open(saves: Path, tmp_path: Path) -> None:
    root = tmp_path / "campaign"
    store = SnapshotStore.open(root)
    a = store.import_save(lsv(saves, "RunA1"), extract=False).meta["snapshot_id"]
    b = store.import_save(lsv(saves, "RunB"), extract=False).meta["snapshot_id"]
    _strip(store, a)
    _strip(store, b)
    (store.path(b) / store.meta(b)["lsv_file"]).unlink()  # the copy is gone
    # an index written before M2-16 (schema 1, no run_id) is rebuilt
    index = json.loads((root / INDEX).read_text(encoding="utf-8"))
    index["schema_version"] = 1
    (root / INDEX).write_text(json.dumps(index), encoding="utf-8")

    store = SnapshotStore.open(root)
    assert store.meta(a)["run_id"] == RUN_A.lower() and store.meta(a)["load_id"] == LOAD_1
    assert {k: store.meta(b)[k] for k in ("run_id", "load_id", "leader")} == dict.fromkeys(
        ("run_id", "load_id", "leader")
    )
    assert [e["run_id"] for e in store.snapshots()] == [RUN_A.lower(), None]
    assert not store.backfill_save_ids()  # read once: nothing left to do


def test_backfill_skips_a_read_only_folder(
    saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    sid = store.import_save(lsv(saves, "RunA1"), extract=False).meta["snapshot_id"]
    _strip(store, sid)

    def refuse(*_a: Any) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr("bg3chronicles.snapshots.store._dump", refuse)
    assert not store.backfill_save_ids()
    assert "run_id" not in store.meta(sid)


def test_regeneration_reads_the_ids(saves: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    sid = store.import_save(lsv(saves, "RunA2")).meta["snapshot_id"]
    _strip(store, sid)
    meta = store.regenerate(sid)
    assert (meta["run_id"], meta["load_id"]) == (RUN_A.lower(), LOAD_2)
    assert store.meta(sid)["run_id"] == RUN_A.lower()


# ----------------------------------------------------------------------------- same_run


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        # the same run_id: the same playthrough even with less play time
        ({"run_id": "a", "honour": True}, {"run_id": "a", "honour": True}, True),
        # different run_id: another playthrough even when honour and play time agree
        ({"run_id": "a", "honour": True, "t": 10}, {"run_id": "b", "honour": True}, False),
        # only one run_id: the rule before M2-16
        ({"run_id": "a", "honour": True, "t": 10}, {"honour": True}, True),
        ({"honour": True, "t": 10}, {"run_id": "b", "honour": False}, False),
        ({"honour": True}, {"honour": True}, False),
    ],
)
def test_same_run(before: dict[str, Any], after: dict[str, Any], expected: bool) -> None:
    b_state = {"game_time_s": before.pop("t", 50)}
    assert same_run((before, b_state), (after, {"game_time_s": 20})) is expected


def test_other_run() -> None:
    assert other_run({"run_id": "a"}, {"run_id": "b"})
    assert not other_run({"run_id": "a"}, {"run_id": "a"})
    assert not other_run({"run_id": "a"}, {"run_id": None})
    assert not other_run({}, {"run_id": "b"})


# ----------------------------------------------------------------------------- campaign


def test_campaign_run_id(tmp_path: Path) -> None:
    snaps = [{"run_id": None}, {"run_id": "first"}, {"run_id": "second"}]
    assert campaign.run_id(None, snaps) == "first"
    assert campaign.run_id(None, []) is None
    cfg = campaign.save(campaign.CampaignConfig(name="C", run_id=f"  {RUN_A} "), tmp_path)
    assert cfg.run_id == RUN_A.lower()
    assert f'run_id = "{RUN_A.lower()}"' in (tmp_path / campaign.FILENAME).read_text("utf-8")
    loaded = campaign.load(tmp_path)
    assert loaded is not None and loaded.run_id == RUN_A.lower()
    assert campaign.run_id(loaded, snaps) == RUN_A.lower()
    assert campaign.current_run(tmp_path, snaps) == RUN_A.lower()
    (tmp_path / campaign.FILENAME).write_text("not = [toml", encoding="utf-8")
    assert campaign.current_run(tmp_path, snaps) == "first"
    assert "run_id" not in campaign.dumps(campaign.CampaignConfig(name="C"))


# ----------------------------------------------------------------------------- sessions


def add_snapshot(
    store: SnapshotStore, sid: str, save_time: str, run_id: str | None, game_time: int
) -> None:
    folder = store.dir / sid
    folder.mkdir(parents=True)
    meta = {"schema_version": SNAPSHOT_META_SCHEMA_VERSION, "snapshot_id": sid,
            "save_time": save_time, "honour": True, "run_id": run_id, "load_id": None,
            "leader": None}  # fmt: skip
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (folder / "state.json").write_text(json.dumps({"game_time_s": game_time}), "utf-8")
    store.rebuild_index()


def test_proposal_skips_snapshots_of_another_run(tmp_path: Path) -> None:
    """The acceptance case: Sessione 03 and 04, then a save of another playthrough with more
    play time; "after" is Sessione 04 and "before" Sessione 03."""
    snaps = SnapshotStore.open(tmp_path / "campaign")
    add_snapshot(snaps, "s03", "2026-11-27T22:41:00Z", "run-a", 144241)
    add_snapshot(snaps, "s04", "2026-12-03T23:59:00Z", "run-a", 151469)
    add_snapshot(snaps, "other", "2026-12-05T12:00:00Z", "run-b", 900000)
    p = SessionStore.open(snaps).propose()
    assert (p["snapshot_before"], p["snapshot_after"]) == ("s03", "s04")

    # the campaign follows the other playthrough: only its snapshot is left
    campaign.save(campaign.CampaignConfig(name="C", run_id="run-b"), snaps.root)
    p = SessionStore.open(snaps).propose()
    assert (p["snapshot_before"], p["snapshot_after"]) == (None, "other")

    # no snapshot of the configured playthrough: all of them, as before M2-16
    campaign.save(campaign.CampaignConfig(name="C", run_id="run-c"), snaps.root)
    assert SessionStore.open(snaps).propose()["snapshot_after"] == "other"


def test_proposal_starts_from_the_last_session(tmp_path: Path) -> None:
    snaps = SnapshotStore.open(tmp_path / "campaign")
    add_snapshot(snaps, "s03", "2026-11-27T22:41:00Z", "run-a", 100)
    add_snapshot(snaps, "mid", "2026-11-30T20:00:00Z", "run-a", 120)
    add_snapshot(snaps, "s04", "2026-12-03T23:59:00Z", "run-a", 150)
    sessions = SessionStore.open(snaps)
    sessions.create(number=3, snapshot_before=None, snapshot_after="s03")
    p = sessions.propose()
    assert (p["number"], p["snapshot_before"], p["snapshot_after"]) == (4, "s03", "s04")
    # the last session's "after" being "after" again: the snapshot just before it instead
    sessions.create(number=4, snapshot_before="s03", snapshot_after="s04")
    assert sessions.propose()["snapshot_before"] == "mid"


# ----------------------------------------------------------------------------- export


def test_export_compares_with_the_same_run(saves: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    a = store.import_save(lsv(saves, "RunA1"), "S1").meta["snapshot_id"]
    b = store.import_save(lsv(saves, "RunB"), "S2").meta["snapshot_id"]
    a2 = store.import_save(lsv(saves, "RunA2"), "S3").meta["snapshot_id"]
    assert [e["snapshot_id"] for e in store.snapshots()] == [a, b, a2]  # same save time
    assert "What changed since S1" in render_note(store, a2, None, "en").markdown
    assert "What changed since" not in render_note(store, b, None, "en").markdown


# ----------------------------------------------------------------------------- API


@pytest.fixture
def client(tmp_path: Path, saves: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(jobs_router, "MIN_INTERVAL_S", 0.0)
    ctx = AppContext(token=TOKEN, locate_game=lambda _m: None, savegames=lambda: saves,
                     lookup_root=tmp_path / "lookup", data_root=tmp_path / "data",
                     gpus=lambda: 0)  # fmt: skip
    with TestClient(create_app(ctx)) as c:
        yield c


def wait(c: TestClient, job_id: str) -> dict[str, Any]:
    with c.stream("GET", f"/api/jobs/{job_id}/events", headers=AUTH) as r:
        last = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    return last[-1]


def imp(c: TestClient, name: str) -> dict[str, Any]:
    job = c.post("/api/snapshots/import", headers=AUTH, json={"save": f"Player__{name}"}).json()
    end = wait(c, job["id"])
    assert end["state"] == "done"
    result: dict[str, Any] = end["result"]
    return result


def flags(c: TestClient) -> dict[str, bool]:
    return {s["name"]: s["other_run"] for s in c.get("/api/saves", headers=AUTH).json()}


def test_api_warns_about_another_run(client: TestClient, tmp_path: Path) -> None:
    root = tmp_path / "campaign"
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(root)})
    assert not any(flags(client).values())  # no playthrough known yet

    assert imp(client, "RunA1")["other_run"] is None
    assert flags(client) == {"RunA1": False, "RunA2": False, "RunB": True, "Old": False}
    other = imp(client, "RunB")
    assert other["other_run"] == {"leader": "Tav il Grigio", "save_time": "2025-11-27T10:40:00Z"}
    assert other["status"] == "imported"  # a warning, not a refusal
    entries = client.get("/api/snapshots", headers=AUTH).json()
    assert {e["run_id"] for e in entries} == {RUN_A.lower(), RUN_B}

    # the configuration proposes the first snapshot's playthrough, and can change it
    view = client.get("/api/campaign/config", headers=AUTH).json()
    assert view["exists"] is False and view["settings"]["run_id"] == RUN_A.lower()
    settings = {**view["settings"], "run_id": RUN_B}
    saved = client.put("/api/campaign/config", headers=AUTH, json=settings).json()
    assert saved["settings"]["run_id"] == RUN_B
    assert flags(client)["RunA2"] is True and flags(client)["RunB"] is False

    # a page that does not send run_id keeps the file's
    settings.pop("run_id")
    kept = client.put("/api/campaign/config", headers=AUTH, json=settings).json()
    assert kept["settings"]["run_id"] == RUN_B


# ----------------------------------------------------------------------------- CLI


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_cli_warns_about_another_run(
    saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(cli, "savegames", lambda: saves)
    monkeypatch.setattr(cli, "locate_game", lambda manual: None)
    run("setup", "--ui-language", "en")
    run("campaign", str(tmp_path / "campaign"))
    code, out, _ = run("snapshot", "import", "Player__RunA1")
    assert code == 0 and "another playthrough" not in out
    rows = {line.split()[0]: line for line in run("saves")[1].splitlines()[1:]}
    assert "other playthrough" in rows["Player__RunB"]
    assert "other playthrough" not in rows["Player__RunA2"]
    code, out, _ = run("snapshot", "import", "Player__RunB")
    assert code == 0 and out.startswith("Imported as snapshot")
    assert "another playthrough" in out and "Tav il Grigio" in out

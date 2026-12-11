"""Campaign library (M3-05, ADR-017): the registry in ``config.toml`` and its migration, the
copies read from the folders, the API that switches the open campaign and the CLI."""

from __future__ import annotations

import io
import json
import os
import shutil
import tomllib
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles import cli, config, library
from bg3chronicles.config import CampaignEntry, Config
from bg3chronicles.gamepaths import GameInstall
from bg3chronicles.schemas import CONFIG_SCHEMA_VERSION
from bg3chronicles.snapshots import SnapshotStore
from tests.synth.gamedata import write_game
from tests.synth.save import build_save
from tests.unit.test_api import AUTH, TOKEN, events, make

WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 cover"


def snapshot(root: Path, sid: str, save_time: str, run: str | None, thumb: bool = True) -> None:
    """A snapshot as the library sees it: an index entry and maybe its thumbnail."""
    folder = root / "snapshots" / sid
    folder.mkdir(parents=True, exist_ok=True)
    if thumb:
        (folder / "thumbnail.webp").write_bytes(WEBP)
    index = root / "index.json"
    data = json.loads(index.read_text("utf-8")) if index.is_file() else {"snapshots": []}
    data["schema_version"] = 2
    data["snapshots"].append({"snapshot_id": sid, "save_time": save_time, "run_id": run})
    index.write_text(json.dumps(data), encoding="utf-8")


# ----------------------------------------------------------------------------- registry


# an absolute folder on the system running the tests: on Linux (CI) a backslash is no separator
ONORE = r"C:\Campagne\Onore" if os.name == "nt" else "/campagne/Onore"


def test_ids_come_from_the_path_and_spellings_meet() -> None:
    cfg = Config()
    a = cfg.add_campaign(ONORE)
    assert config.CAMPAIGN_ID.match(a.id) and a.name == "Onore"
    if os.name == "nt":  # case and a trailing separator do not make another campaign
        assert cfg.add_campaign("c:/campagne/onore/") is a
    again = Config().add_campaign(ONORE)
    assert again.id == a.id
    # another folder already holds that id: the next free one
    clash = Config(campaigns=[CampaignEntry(id=a.id, path="X:/other"),
                              CampaignEntry(id=f"{a.id}-2", path="X:/third")])  # fmt: skip
    assert clash.add_campaign(ONORE).id == f"{a.id}-3"


def test_remember_order_archive_and_remove() -> None:
    cfg = Config()
    old = cfg.add_campaign("C:/old")  # never opened: last
    a = cfg.remember_campaign("C:/a", "2026-12-10T20:00:00.000Z")
    b = cfg.remember_campaign("C:/b", "2026-12-11T20:00:00.000Z")
    assert cfg.library() == [b, a, old] and cfg.current is b
    a.archived = True
    assert cfg.remember_campaign("C:/a", "2026-12-11T21:00:00.000Z") is a and not a.archived
    assert cfg.current is a and cfg.library()[0] is a
    cfg.close_campaign(b.id)  # not the open one: nothing changes
    assert cfg.current is a
    cfg.remove_campaign(a.id)
    assert cfg.campaign is None and cfg.current is None and cfg.entry(a.id) is None
    assert cfg.remember_campaign("C:/b").last_opened == "2026-12-11T20:00:00.000Z"


def test_round_trip_with_the_library(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    cfg = Config(ui_language="it", setup_done=True)
    e = cfg.remember_campaign('D:\\Campagne\\"Tav"', "2026-12-11T20:15:02.123Z")
    e.name, e.run_id, e.cover = "Modalità Onore", "abc", "2026-12-10T23-38_s05"
    cfg.add_campaign("D:/altra").archived = True
    config.save(cfg, path)
    assert config.load(path) == cfg
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == CONFIG_SCHEMA_VERSION == 2
    assert len(raw["campaigns"]) == 2 and "recent_campaigns" not in raw
    assert not config.needs_upgrade(path) and not config.needs_upgrade(tmp_path / "none.toml")


def test_schema_1_is_migrated(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        "schema_version = 1\n"
        f'campaign = "{(tmp_path / "c").as_posix()}"\n'
        f'recent_campaigns = ["{(tmp_path / "a").as_posix()}", '
        f'"{(tmp_path / "b").as_posix()}", 3]\n',
        encoding="utf-8",
    )
    assert config.needs_upgrade(path)
    cfg = config.load(path)
    names = [e.name for e in cfg.library()]
    assert names == ["a", "b", "c"] and cfg.current is cfg.campaigns[2]
    assert all(e.last_opened is None and not e.archived for e in cfg.campaigns)
    assert [e.id for e in config.load(path).campaigns] == [e.id for e in cfg.campaigns]


def test_broken_entries_are_dropped(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        'schema_version = 2\ncampaign = "C:/elsewhere"\ncampaigns = 3\n',
        encoding="utf-8",
    )
    assert [e.path for e in config.load(path).campaigns] == [os.path.abspath("C:/elsewhere")]
    path.write_text(
        "schema_version = 2\n"
        '[[campaigns]]\nid = "NOT-AN-ID"\npath = "C:/x"\n'
        '[[campaigns]]\nid = "0000000a"\npath = ""\n'
        '[[campaigns]]\nid = "0000000b"\npath = "C:/b"\nname = 4\narchived = "yes"\n'
        '[[campaigns]]\nid = "0000000b"\npath = "C:/c"\n'
        '[[campaigns]]\nid = "0000000c"\npath = "C:/b"\n',
        encoding="utf-8",
    )
    got = config.load(path).campaigns
    assert got == [CampaignEntry(id="0000000b", path="C:/b")]


# ----------------------------------------------------------------------------- copies


def test_refresh_reads_name_run_and_cover(tmp_path: Path) -> None:
    root = tmp_path / "camp"
    snapshot(root, "s1", "2026-12-01T20:00:00Z", "run-a")
    snapshot(root, "s2", "2026-12-02T20:00:00Z", "run-a")
    snapshot(root, "s3", "2026-12-03T20:00:00Z", "run-b")  # another playthrough
    snapshot(root, "s4", "2026-12-04T20:00:00Z", "run-a", thumb=False)
    entry = Config().add_campaign(str(root))
    info = library.refresh(entry)
    assert info == {"missing": False, "snapshots": 4, "last_save": "2026-12-04T20:00:00Z"}
    assert (entry.name, entry.run_id, entry.cover) == ("camp", "run-a", "s2")
    assert library.cover_path(entry) == root / "snapshots" / "s2" / "thumbnail.webp"
    campaign_cfg.save(campaign_cfg.CampaignConfig(name="Onore", run_id="run-b"), root)
    library.refresh(entry)
    assert (entry.name, entry.run_id, entry.cover) == ("Onore", "run-b", "s3")
    (root / "campaign.toml").write_text("broken = = 1", encoding="utf-8")
    library.refresh(entry)
    assert entry.name == "camp" and entry.run_id == "run-a"


def test_refresh_of_a_missing_or_empty_folder(tmp_path: Path) -> None:
    entry = CampaignEntry(id="0000000a", path=str(tmp_path / "gone"), name="Kept", cover="s1")
    assert library.refresh(entry) == {"missing": True, "snapshots": None, "last_save": None}
    assert entry.name == "Kept" and library.cover_path(entry) is None
    (tmp_path / "gone").mkdir()
    (tmp_path / "gone" / "index.json").write_text("{", encoding="utf-8")
    assert library.refresh(entry)["snapshots"] == 0 and entry.cover is None
    assert library.cover_path(entry) is None


def test_open_folder_and_find(tmp_path: Path) -> None:
    cfg = Config()
    with pytest.raises(library.LibraryError) as err:
        library.open_folder(cfg, Path("relative"))
    assert err.value.code == "path_not_absolute"
    (tmp_path / "file").write_text("x", encoding="utf-8")
    with pytest.raises(library.LibraryError) as err:
        library.open_folder(cfg, tmp_path / "file")
    assert err.value.code == "not_a_folder"
    entry, store = library.open_folder(cfg, tmp_path / "new", " Onore ")
    assert store.root == tmp_path / "new" and entry.name == "Onore" and entry.last_opened
    assert library.open_folder(cfg, tmp_path / "new", "Other")[0].name == "Onore"
    other, _ = library.open_folder(cfg, tmp_path / "plain")
    assert not (tmp_path / "plain" / "campaign.toml").exists() and other.name == "plain"
    assert library.find(cfg, entry.id) is entry
    assert library.find(cfg, "onore") is entry
    assert library.find(cfg, str(tmp_path / "plain")) is other
    with pytest.raises(library.LibraryError):
        library.find(cfg, "nobody")
    shutil.rmtree(tmp_path / "plain")
    with pytest.raises(library.LibraryError) as err:
        library.open_entry(cfg, other)
    assert err.value.code == "campaign_missing"


# ----------------------------------------------------------------------------- API


@pytest.fixture(scope="module")
def game(tmp_path_factory: pytest.TempPathFactory) -> GameInstall:
    root = write_game(tmp_path_factory.mktemp("game") / "Baldurs Gate 3")
    return GameInstall(root, "steam", root / "bin" / "bg3.exe", "4.1.1.0")


@pytest.fixture
def two(tmp_path: Path, game: GameInstall) -> tuple[TestClient, Any, Path, Path]:
    saves = tmp_path / "Savegames" / "Story"
    (saves / "Player__Synthetic").mkdir(parents=True)
    build_save(saves / "Player__Synthetic" / "Synthetic.lsv").with_suffix(".WebP").write_bytes(WEBP)
    c, ctx = make(tmp_path, config_path=tmp_path / "config.toml", savegames=lambda: saves,
                  locate_game=lambda _m: game)  # fmt: skip
    return c, ctx, tmp_path / "Onore", tmp_path / "Normale"


def test_switching_shows_only_the_open_campaign(two: tuple[TestClient, Any, Path, Path]) -> None:
    """Acceptance of M3-05: with two campaigns, every view shows only the open one's data."""
    c, ctx, a, b = two
    lib = c.post("/api/library", headers=AUTH, json={"root": str(a), "name": "Onore"}).json()
    a_id = lib["current"]
    job = c.post("/api/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"}).json()
    assert events(c, job["id"])[-1]["state"] == "done"
    lib = c.post("/api/library", headers=AUTH, json={"root": str(b)}).json()
    b_id = lib["current"]
    assert b_id != a_id and [e["id"] for e in lib["campaigns"]] == [b_id, a_id]
    session = c.post("/api/sessions", headers=AUTH, json={}).json()["session_id"]

    def views() -> tuple[int, list[str], str]:
        snaps = c.get("/api/snapshots", headers=AUTH).json()
        sessions = c.get("/api/sessions", headers=AUTH).json()
        name = c.get("/api/campaign", headers=AUTH).json()["name"]
        return len(snaps), [s["session_id"] for s in sessions], name

    assert views() == (0, [session], "Normale")
    lib = c.post(f"/api/library/{a_id}/open", headers=AUTH).json()
    assert lib["current"] == a_id and views() == (1, [], "Onore")
    onore = next(e for e in lib["campaigns"] if e["id"] == a_id)
    assert onore["snapshots"] == 1 and onore["has_cover"] and onore["name"] == "Onore"
    cover = c.get(f"/api/library/{a_id}/cover", headers=AUTH)
    assert cover.status_code == 200 and cover.headers["content-type"] == "image/webp"
    r = c.get(f"/api/library/{b_id}/cover", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "cover_not_found"
    assert c.post(f"/api/library/{b_id}/open", headers=AUTH).json()["current"] == b_id
    assert views() == (0, [session], "Normale")
    saved = config.load(ctx.config_path)
    assert saved.campaign == str(b) and {e.id for e in saved.campaigns} == {a_id, b_id}


def test_archive_restore_and_remove(two: tuple[TestClient, Any, Path, Path]) -> None:
    c, ctx, a, b = two
    a_id = c.post("/api/library", headers=AUTH, json={"root": str(a)}).json()["current"]
    b_id = c.post("/api/library", headers=AUTH, json={"root": str(b)}).json()["current"]
    lib = c.patch(f"/api/library/{a_id}", headers=AUTH, json={"archived": True}).json()
    assert lib["current"] == b_id and [e["archived"] for e in lib["campaigns"]] == [False, True]
    # archiving the open campaign closes it
    lib = c.patch(f"/api/library/{b_id}", headers=AUTH, json={"archived": True}).json()
    assert lib["current"] is None and ctx.campaign is None and ctx.config.campaign is None
    r = c.get("/api/snapshots", headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_campaign"
    lib = c.patch(f"/api/library/{a_id}", headers=AUTH, json={"archived": False}).json()
    assert lib["current"] is None and not lib["campaigns"][1]["archived"]
    # opening an archived campaign restores it
    lib = c.post(f"/api/library/{b_id}/open", headers=AUTH).json()
    assert lib["current"] == b_id and not any(e["archived"] for e in lib["campaigns"])
    lib = c.delete(f"/api/library/{b_id}", headers=AUTH).json()
    assert lib["current"] is None and [e["id"] for e in lib["campaigns"]] == [a_id]
    assert (b / "snapshots").is_dir()  # the data stays on disk
    for r in (c.delete(f"/api/library/{b_id}", headers=AUTH),
              c.post(f"/api/library/{b_id}/open", headers=AUTH),
              c.get(f"/api/library/{b_id}/cover", headers=AUTH)):  # fmt: skip
        assert r.status_code == 404 and r.json()["error"]["code"] == "campaign_not_found"


def test_library_errors(two: tuple[TestClient, Any, Path, Path], monkeypatch: Any) -> None:
    c, _, a, _ = two
    r = c.post("/api/library", headers=AUTH, json={"root": "relative"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "path_not_absolute"
    a_id = c.post("/api/library", headers=AUTH, json={"root": str(a)}).json()["current"]
    shutil.rmtree(a)
    lib = c.get("/api/library", headers=AUTH).json()
    assert lib["campaigns"][0]["missing"] and lib["campaigns"][0]["snapshots"] is None
    r = c.post(f"/api/library/{a_id}/open", headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "campaign_missing"
    a.mkdir()

    def locked(*_a: Any, **_k: Any) -> SnapshotStore:
        raise PermissionError("locked")

    monkeypatch.setattr(library.SnapshotStore, "open", locked)
    for r in (c.post(f"/api/library/{a_id}/open", headers=AUTH),
              c.post("/api/library", headers=AUTH, json={"root": str(a)})):  # fmt: skip
        assert r.status_code == 422 and r.json()["error"]["code"] == "folder_not_writable"


def test_saving_campaign_toml_updates_the_library(two: tuple[TestClient, Any, Path, Path]) -> None:
    c, ctx, a, _ = two
    c.post("/api/library", headers=AUTH, json={"root": str(a)})
    r = c.put("/api/campaign/config", headers=AUTH, json={"name": "Nuovo nome"})
    assert r.status_code == 200
    assert c.get("/api/library", headers=AUTH).json()["campaigns"][0]["name"] == "Nuovo nome"
    assert config.load(ctx.config_path).campaigns[0].name == "Nuovo nome"


def test_gui_context_migrates_the_old_list(tmp_path: Path) -> None:
    from bg3chronicles.api import gui

    path = tmp_path / "config.toml"
    for name in ("a", "b"):
        SnapshotStore.open(tmp_path / name)
    campaign_cfg.save(campaign_cfg.CampaignConfig(name="Bravo"), tmp_path / "b")
    path.write_text(
        "schema_version = 1\nsetup_done = true\n"
        f'campaign = "{(tmp_path / "b").as_posix()}"\n'
        f'recent_campaigns = ["{(tmp_path / "b").as_posix()}", "{(tmp_path / "a").as_posix()}"]\n',
        encoding="utf-8",
    )
    ctx = gui.make_context(TOKEN, path)
    assert ctx.campaign is not None and ctx.campaign.root == tmp_path / "b"
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 2 and "recent_campaigns" not in raw
    assert [e["name"] for e in raw["campaigns"]] == ["Bravo", "a"]


# ----------------------------------------------------------------------------- CLI


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_cli_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(cli, "locate_game", lambda manual: None)
    run("setup", "--ui-language", "en")
    assert run("library", "list")[1].startswith("The library is empty")
    a, b = tmp_path / "Onore", tmp_path / "Normale"
    assert run("campaign", str(a))[0] == 0 and run("campaign", str(b))[0] == 0
    code, out, _ = run("library", "list")
    lines = out.splitlines()
    assert code == 0 and lines[0].split()[:3] == ["ID", "NAME", "SNAPSHOTS"]
    assert "Normale" in lines[1] and "open" in lines[1] and "Onore" in lines[2]
    code, out, _ = run("library", "open", "onore")
    assert code == 0 and out == f"Opened Onore ({a}).\n"
    assert f"Campaign: {a}" in run("campaign")[1]
    assert run("library", "archive", "Onore")[1].startswith("Archived Onore")
    assert run("campaign")[2].startswith("No campaign open")
    assert "Onore" not in run("library", "list")[1]
    assert "archived" in run("library", "list", "--all")[1]
    assert run("library", "restore", str(a))[1].startswith("Onore is back")
    assert run("library", "remove", "Normale")[1].startswith("Removed Normale")
    assert "Normale" not in run("library", "list", "--all")[1] and b.is_dir()
    code, _, err = run("library", "open", "Normale")
    assert code == 1 and err.startswith("No campaign 'Normale' in the library")
    shutil.rmtree(a)
    assert "folder missing" in run("library", "list")[1]
    code, _, err = run("library", "open", "Onore")
    assert code == 1 and err == f"The campaign folder {a} does not exist.\n"
    (tmp_path / "file").write_text("x", encoding="utf-8")
    code, _, err = run("campaign", str(tmp_path / "file"))
    assert code == 1 and err.startswith(f"{tmp_path / 'file'} is a file")

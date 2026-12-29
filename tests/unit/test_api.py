"""Local API (M1-13): token, uniform errors, routers and job progress over SSE, on synthetic
data (``tests/synth``)."""

from __future__ import annotations

import io
import json
import re
import shutil
import tempfile
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bg3chronicles import config
from bg3chronicles.api import AppContext, JobRegistry, create_app
from bg3chronicles.api.routers import jobs as jobs_router
from bg3chronicles.gamepaths import GameInstall
from bg3chronicles.jobs import Job
from bg3chronicles.snapshots import SnapshotStore
from tests.synth.gamedata import write_game
from tests.synth.save import WEBP_TAV, build_save

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
NO_CAMPAIGN = "00000000"
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 thumb"


@pytest.fixture(autouse=True)
def fast_sse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs_router, "MIN_INTERVAL_S", 0.0)


@pytest.fixture
def savegames(tmp_path: Path) -> Path:
    root = tmp_path / "Savegames" / "Story"
    folder = root / "Player__Synthetic"
    folder.mkdir(parents=True)
    build_save(folder / "Synthetic.lsv").with_suffix(".WebP").write_bytes(WEBP)
    return root


@pytest.fixture(scope="module")
def game(tmp_path_factory: pytest.TempPathFactory) -> GameInstall:
    root = write_game(tmp_path_factory.mktemp("game") / "Baldurs Gate 3")
    return GameInstall(root, "steam", root / "bin" / "bg3.exe", "4.1.1.0")


def make(tmp_path: Path, **kw: Any) -> tuple[TestClient, AppContext]:
    defaults: dict[str, Any] = {
        "token": TOKEN,
        "locate_game": lambda _m: None,
        "savegames": lambda: None,
        "chronicle_root": lambda: tmp_path / "chronicle",  # never the real logger's folder
        "game_since": lambda: None,  # nor whether the game is running here
        "lookup_root": tmp_path / "lookup",
        "data_root": tmp_path / "data",
        "gpus": lambda: 0,
    }
    ctx = AppContext(**{**defaults, **kw})
    if ctx.campaign is not None:  # a campaign of the library, as the app would have it
        ctx.config.remember_campaign(str(ctx.campaign.root))
    return Client(create_app(ctx)), ctx


def campaign_prefix(c: TestClient) -> str:
    """``/api/campaigns/<id>`` of the open campaign (M3-06); with none open, of an id that is
    not in the library."""
    ctx: AppContext = c.app.state.ctx  # type: ignore[attr-defined]
    entry = ctx.config.current
    return f"/api/campaigns/{entry.id if entry else NO_CAMPAIGN}"


class Client(TestClient):
    """A test client where ``/c/…`` stands for the routes of the open campaign, ``/api/
    campaigns/<its id>/…`` (M3-06): the tests written for one campaign keep reading well."""

    def request(self, method: str, url: Any, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        if isinstance(url, str) and url.startswith("/c/"):
            url = campaign_prefix(self) + url[2:]
        return super().request(method, url, *args, **kwargs)


@pytest.fixture
def client(tmp_path: Path, savegames: Path, game: GameInstall) -> Iterator[TestClient]:
    c, _ = make(tmp_path, savegames=lambda: savegames, locate_game=lambda _m: game)
    with c:
        yield c


def events(c: TestClient, job_id: str) -> list[dict[str, Any]]:
    out = []
    with c.stream("GET", f"/api/jobs/{job_id}/events", headers=AUTH) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("data: "):
                out.append(json.loads(line[6:]))
    return out


def wait(ctx_or_client: TestClient, job_id: str) -> dict[str, Any]:
    ctx: AppContext = ctx_or_client.app.state.ctx  # type: ignore[attr-defined]
    job = ctx.jobs.get(job_id)
    assert job is not None and job.wait(60)
    r = ctx_or_client.get(f"/api/jobs/{job_id}", headers=AUTH)
    assert r.status_code == 200
    data: dict[str, Any] = r.json()
    return data


# ----------------------------------------------------------------------------- token, errors


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer nope"}, {"Authorization": TOKEN}]
)
def test_request_without_token_gets_401(tmp_path: Path, headers: dict[str, str]) -> None:
    c, _ = make(tmp_path)
    for method, url in [("GET", "/api/health"), ("GET", "/api/jobs"), ("POST", "/api/jobs/demo"),
                        ("GET", "/api/setup/status"), ("GET", "/c/saves")]:  # fmt: skip
        r = c.request(method, url, headers=headers)
        assert r.status_code == 401, url
        assert r.json() == {"error": {"code": "unauthorized", "params": {}}}


def test_health_with_token(tmp_path: Path) -> None:
    c, _ = make(tmp_path)
    r = c.get("/api/health", headers=AUTH)
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["frozen"] is False


def test_errors_are_codes(tmp_path: Path) -> None:
    c, _ = make(tmp_path)
    r = c.get("/api/nothing-here", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = c.post("/api/jobs/demo", headers=AUTH, json={"steps": 0})
    assert r.status_code == 422
    assert r.json()["error"] == {"code": "invalid_request", "params": {"fields": ["body.steps"]}}
    r = c.get("/c/diff", headers=AUTH, params={"before": "a", "after": "b"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "campaign_not_found"
    assert c.post("/c/export", headers=AUTH, json={"snapshot_id": "x"}).status_code == 404
    assert c.get("/api/openapi.json").status_code == 404  # no schema outside dev mode


# ----------------------------------------------------------------------------- jobs


def test_demo_job_streams_progress(client: TestClient) -> None:
    r = client.post("/api/jobs/demo", headers=AUTH, json={"steps": 5, "delay_ms": 20})
    assert r.status_code == 202
    job = r.json()
    assert job["kind"] == "demo" and job["state"] in ("pending", "running")
    seen = events(client, job["id"])
    done = [e["progress"]["done"] for e in seen if e["progress"]]
    assert done == sorted(done) and done[-1] == 5 and len(seen) >= 2
    assert seen[-1]["state"] == "done" and seen[-1]["result"] == {"steps": 5}
    # a finished job still answers with a single final event
    assert [e["state"] for e in events(client, job["id"])] == ["done"]
    assert [j["id"] for j in client.get("/api/jobs", headers=AUTH).json()] == [job["id"]]


def test_cancel_and_failure(client: TestClient) -> None:
    long = client.post("/api/jobs/demo", headers=AUTH, json={"steps": 1000, "delay_ms": 20}).json()
    assert client.post(f"/api/jobs/{long['id']}/cancel", headers=AUTH).status_code == 200
    assert wait(client, long["id"])["state"] == "cancelled"
    bad = client.post(
        "/api/jobs/demo", headers=AUTH, json={"steps": 3, "delay_ms": 0, "fail_at": 2}
    )
    failed = events(client, bad.json()["id"])[-1]
    assert failed["state"] == "failed" and failed["error"] == "RuntimeError('demo failure')"
    assert failed["result"] is None
    r = client.get("/api/jobs/missing", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["params"] == {"id": "missing"}
    assert client.post("/api/jobs/missing/cancel", headers=AUTH).status_code == 404
    assert client.get("/api/jobs/missing/events", headers=AUTH).status_code == 404


def test_heartbeat_resends_view(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs_router, "HEARTBEAT_S", 0.01)
    job = client.post("/api/jobs/demo", headers=AUTH, json={"steps": 1, "delay_ms": 300}).json()
    seen = events(client, job["id"])
    assert len(seen) > 3 and seen[-1]["state"] == "done"


def test_registry_drops_old_finished_jobs() -> None:
    reg = JobRegistry(keep=2)
    first = reg.add(Job("x", lambda r, t: 1))
    assert first.wait(5)
    for _ in range(3):
        assert reg.add(Job("x", lambda r, t: 1)).wait(5)
    assert len(reg.all()) == 2 and reg.get(first.id) is None
    assert reg.view(first)["result"] is None


# ----------------------------------------------------------------------------- setup


def test_setup_status_without_game(tmp_path: Path) -> None:
    c, _ = make(tmp_path)
    s = c.get("/api/setup/status", headers=AUTH).json()
    assert {k: s[k] for k in ("game", "detected_game", "savegames_dir", "lookup")} == dict.fromkeys(
        ("game", "detected_game", "savegames_dir", "lookup")
    )
    assert s["setup_done"] is False and s["ui_language"] is None and s["game_language"] == "English"
    assert s["system_language"] in ("en", "it") and "recent_campaigns" not in s
    r = c.post("/api/setup/lookup", headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "game_not_found"


def test_setup_status_and_lookup_build(client: TestClient, savegames: Path) -> None:
    s = client.get("/api/setup/status", headers=AUTH).json()
    assert s["game"]["source"] == "steam" and s["game"]["languages"] == ["English"]
    assert s["savegames_dir"] == str(savegames)
    assert s["lookup"]["status"] == "missing" and s["lookup"]["language"] == "English"
    r = client.post("/api/setup/lookup", headers=AUTH, json={"language": "Klingon"})
    assert r.status_code == 422 and r.json()["error"]["params"] == {"language": "Klingon"}
    job = client.post("/api/setup/lookup", headers=AUTH).json()
    end = events(client, job["id"])[-1]
    assert end["state"] == "done" and end["result"]["path"].endswith("English")
    s = client.get("/api/setup/status", headers=AUTH).json()
    assert s["lookup"]["status"] == "ready"


def test_setup_status_game_without_version(tmp_path: Path, game: GameInstall) -> None:
    unversioned = GameInstall(game.root, "gog", game.exe, None)
    c, _ = make(tmp_path, locate_game=lambda _m: unversioned)
    s = c.get("/api/setup/status", headers=AUTH).json()
    assert s["game"]["version"] is None and s["lookup"] is None


# ----------------------------------------------------------------------------- saves


def test_saves_and_thumbnail(client: TestClient, savegames: Path) -> None:
    saves = client.get("/api/saves", headers=AUTH).json()
    assert [s["folder"] for s in saves] == ["Player__Synthetic"]
    assert saves[0]["has_thumbnail"] and saves[0]["error"] is None
    r = client.get("/api/saves/Player__Synthetic/thumbnail", headers=AUTH)
    assert r.status_code == 200 and r.content == WEBP and r.headers["content-type"] == "image/webp"
    (savegames / "Player__Synthetic" / "Synthetic.WebP").unlink()
    r = client.get("/api/saves/Player__Synthetic/thumbnail", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "thumbnail_not_found"


@pytest.mark.parametrize("name", ["..", "nope", "..%5CStory", "%2E%2E"])
def test_save_names_cannot_escape(client: TestClient, name: str) -> None:
    r = client.get(f"/api/saves/{name}/thumbnail", headers=AUTH)
    assert r.status_code == 404


def test_no_save_folder(tmp_path: Path) -> None:
    c, _ = make(tmp_path)
    r = c.get("/api/saves", headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "savegames_not_found"


# ----------------------------------------------------------------------------- campaign


def test_campaign_import_and_snapshots(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/campaign", headers=AUTH).json() is None
    r = client.get("/c/snapshots", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "campaign_not_found"
    r = client.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    assert r.status_code == 404

    r = client.post("/api/campaign/open", headers=AUTH, json={"root": "relative"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "path_not_absolute"
    (tmp_path / "file").write_text("x")
    r = client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "file")})
    assert r.json()["error"]["code"] == "not_a_folder"
    root = tmp_path / "campaign"
    info = client.post("/api/campaign/open", headers=AUTH,
                       json={"root": str(root), "campaign_id": "c1"}).json()  # fmt: skip
    assert {k: info[k] for k in ("root", "campaign_id", "snapshots", "name")} == {
        "root": str(root),
        "campaign_id": "c1",
        "snapshots": 0,
        "name": root.name,
    }

    body = {"save": "Player__Synthetic", "session_label": "Sessione 04"}
    job = client.post("/c/snapshots/import", headers=AUTH, json=body).json()
    end = events(client, job["id"])[-1]
    assert end["state"] == "done" and end["result"]["status"] == "imported"
    sid = end["result"]["snapshot_id"]
    again = client.post("/c/snapshots/import", headers=AUTH, json=body).json()
    assert wait(client, again["id"])["result"] == {
        "status": "duplicate", "snapshot_id": sid, "other_run": None,
    }  # fmt: skip

    listed = client.get("/c/snapshots", headers=AUTH).json()
    assert [s["snapshot_id"] for s in listed] == [sid]
    meta = client.get(f"/c/snapshots/{sid}", headers=AUTH).json()
    # the synthetic game has English.pak; no lookup cache was built in this test
    assert meta["extraction"] == {"status": "done", "texts": True, "lookup": False}
    assert client.get("/c/snapshots/nope", headers=AUTH).status_code == 404
    assert client.get("/api/campaign", headers=AUTH).json()["snapshots"] == 1
    r = client.post("/c/snapshots/import", headers=AUTH, json={"save": "missing"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "save_not_found"


def test_import_uses_lookup_cache(client: TestClient, tmp_path: Path) -> None:
    built = client.post("/api/setup/lookup", headers=AUTH).json()
    assert wait(client, built["id"])["state"] == "done"
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    job = client.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    sid = wait(client, job.json()["id"])["result"]["snapshot_id"]
    meta = client.get(f"/c/snapshots/{sid}", headers=AUTH).json()
    assert meta["extraction"]["lookup"] is True


def test_import_without_game(tmp_path: Path, savegames: Path) -> None:
    c, _ = make(tmp_path, savegames=lambda: savegames)
    c.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    job = c.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    sid = wait(c, job.json()["id"])["result"]["snapshot_id"]
    meta = c.get(f"/c/snapshots/{sid}", headers=AUTH).json()
    assert meta["extraction"] == {"status": "done", "texts": False, "lookup": False}


def test_campaign_folder_not_writable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.api.routers import campaign

    def refuse(*a: Any, **k: Any) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr(campaign.SnapshotStore, "open", refuse)
    c, _ = make(tmp_path)
    r = c.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "x")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "folder_not_writable"


# ----------------------------------------------------------------------------- page


def test_page_is_served_without_token_and_reports_back(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    got: list[dict[str, Any]] = []
    c, _ = make(tmp_path, web_dir=web, on_page_ready=got.append)
    assert c.get("/").status_code == 200 and "<title>x" in c.get("/").text
    r = c.post("/api/page-ready", headers=AUTH, json={"checks": {"sse": True}})
    assert r.status_code == 204 and got == [{"sse": True}]
    c2, _ = make(tmp_path)
    assert c2.post("/api/page-ready", headers=AUTH, json={}).status_code == 204
    assert c2.get("/").status_code == 404  # no page built


def test_dev_mode_exposes_schema(tmp_path: Path) -> None:
    c, _ = make(tmp_path, dev=True)
    schema = c.get("/api/openapi.json").json()
    assert "/api/jobs/{job_id}/events" in schema["paths"]
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


def test_cli_dispatches_gui(monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles import cli
    from bg3chronicles.api import gui

    calls: list[tuple[bool, str | None]] = []
    monkeypatch.setattr(
        gui, "run", lambda dev=False, selftest=None: calls.append((dev, selftest)) or 0
    )
    assert cli.main([]) == 0
    assert cli.main(["gui", "--dev"]) == 0
    assert cli.main(["gui", "--selftest", "r.json"]) == 0
    assert calls == [(False, None), (True, None), (False, "r.json")]


def test_diff_between_snapshots(client: TestClient, tmp_path: Path, savegames: Path) -> None:
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    ctx: AppContext = client.app.state.ctx  # type: ignore[attr-defined]
    assert ctx.campaign is not None
    lsv = savegames / "Player__Synthetic" / "Synthetic.lsv"
    a = ctx.campaign.import_save(lsv, "A").meta["snapshot_id"]
    copy = tmp_path / "Copy.lsv"
    copy.write_bytes(lsv.read_bytes() + b"\0")
    b = ctx.campaign.import_save(copy, "B").meta["snapshot_id"]
    raw = ctx.campaign.import_save(_variant(lsv, tmp_path), "C", extract=False).meta["snapshot_id"]
    r = client.get("/c/diff", headers=AUTH, params={"before": a, "after": b})
    assert r.status_code == 200
    d = r.json()
    assert d["schema_version"] == 1 and d["summary"]["flags_added"] == 0
    r = client.get("/c/diff", headers=AUTH, params={"before": a, "after": "nope"})
    assert r.status_code == 404 and r.json()["error"]["params"] == {"id": "nope"}
    r = client.get("/c/diff", headers=AUTH, params={"before": raw, "after": b})
    assert r.status_code == 409 and r.json()["error"] == {
        "code": "snapshot_not_extracted", "params": {"id": raw}}  # fmt: skip


def _variant(lsv: Path, tmp_path: Path) -> Path:
    out = tmp_path / "Variant.lsv"
    out.write_bytes(lsv.read_bytes() + b"\0\0")
    return out


# ----------------------------------------------------------------------------- configuration


def test_config_update_and_complete(tmp_path: Path, game: GameInstall) -> None:
    path = tmp_path / "cfg" / "config.toml"
    c, ctx = make(tmp_path, locate_game=lambda m: game, config_path=path)
    r = c.put("/api/setup/config", headers=AUTH, json={"ui_language": "it"})
    assert r.status_code == 200 and r.json()["ui_language"] == "it"
    assert config.load(path).ui_language == "it"
    # a folder that is not the game
    r = c.put("/api/setup/config", headers=AUTH, json={"game_path": str(tmp_path)})
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_game_folder"
    r = c.put("/api/setup/config", headers=AUTH, json={"game_path": str(game.root)})
    assert r.json()["game_path"] == str(game.root) and r.json()["ui_language"] == "it"
    r = c.put("/api/setup/config", headers=AUTH, json={"game_language": "Klingon"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "language_not_available"
    r = c.put("/api/setup/config", headers=AUTH, json={"game_language": "English"})
    assert r.json()["game_language"] == "English" and ctx.config.game_language == "English"
    # null resets to the default, absent leaves untouched
    r = c.put("/api/setup/config", headers=AUTH, json={"ui_language": None, "game_path": ""})
    assert r.json()["ui_language"] is None and r.json()["game_path"] is None
    assert r.json()["game_language"] == "English"
    assert c.post("/api/setup/complete", headers=AUTH).json()["setup_done"] is True
    assert config.load(path).setup_done is True


def test_game_language_needs_a_game(tmp_path: Path) -> None:
    c, _ = make(tmp_path)
    r = c.put("/api/setup/config", headers=AUTH, json={"game_language": "English"})
    assert r.status_code == 422
    assert c.put("/api/setup/config", headers=AUTH, json={"game_language": None}).status_code == 200


def test_opened_campaign_is_remembered(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    c, _ = make(tmp_path, config_path=path)
    for name in ("a", "b", "a"):
        r = c.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / name)})
        assert r.status_code == 200
    cfg = config.load(path)
    assert cfg.campaign == str(tmp_path / "a")
    assert [e.path for e in cfg.library()] == [str(tmp_path / "a"), str(tmp_path / "b")]
    s = c.get("/api/setup/status", headers=AUTH).json()
    assert s["campaign"] == str(tmp_path / "a")
    info = c.get("/api/campaign", headers=AUTH).json()
    assert info["id"] == cfg.library()[0].id and info["name"] == "a"


def test_gui_context_reopens_last_campaign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.api import gui

    assert gui.config_path({"BG3C_CONFIG": str(tmp_path / "x.toml")}) == tmp_path / "x.toml"
    assert gui.config_path({"APPDATA": str(tmp_path)}).parent.name == "BG3Chronicles"
    path = tmp_path / "config.toml"
    SnapshotStore.open(tmp_path / "camp")
    config.save(config.Config(campaign=str(tmp_path / "camp"), setup_done=True), path)
    ctx = gui.make_context(TOKEN, path)
    assert ctx.campaign is not None and ctx.campaign.root == tmp_path / "camp"
    assert ctx.config.setup_done and ctx.config_path == path
    # a campaign folder that disappeared or is broken is just not opened
    config.save(config.Config(campaign=str(tmp_path / "gone")), path)
    assert gui.make_context(TOKEN, path).campaign is None
    config.save(config.Config(campaign=str(tmp_path / "camp")), path)

    def locked(*_a: Any) -> SnapshotStore:
        raise PermissionError("locked")

    monkeypatch.setattr(gui.SnapshotStore, "open", locked)
    assert gui.make_context(TOKEN, path).campaign is None


def test_window_api_without_window() -> None:
    from bg3chronicles.api.gui import WindowApi

    assert WindowApi().pick_folder("C:/") is None


# ----------------------------------------------------------------------------- save browser


def _zip_of(folder: Path, out: Path, prefix: str = "Player__Synthetic/") -> Path:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(folder.iterdir()):
            zf.write(f, prefix + f.name)
    return out


def test_saves_show_what_is_imported(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/saves", headers=AUTH).json()[0]["snapshot_id"] is None
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    assert client.get("/c/saves", headers=AUTH).json()[0]["snapshot_id"] is None
    job = client.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    sid = wait(client, job.json()["id"])["result"]["snapshot_id"]
    assert client.get("/c/saves", headers=AUTH).json()[0]["snapshot_id"] == sid


def test_import_from_zip(client: TestClient, savegames: Path, tmp_path: Path) -> None:
    data = _zip_of(savegames / "Player__Synthetic", tmp_path / "save.zip").read_bytes()
    zip_headers = {**AUTH, "Content-Type": "application/zip"}
    r = client.post("/c/snapshots/import-zip", headers=zip_headers, content=data)
    assert r.status_code == 404 and r.json()["error"]["code"] == "campaign_not_found"
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    r = client.post(
        "/c/snapshots/import-zip",
        headers=zip_headers,
        params={"session_label": "Sessione 05"},
        content=data,
    )
    assert r.status_code == 202 and r.json()["kind"] == "import"
    end = events(client, r.json()["id"])
    assert end[-1]["result"]["status"] == "imported"
    sid = end[-1]["result"]["snapshot_id"]
    assert sid.endswith("sessione-05")
    assert (tmp_path / "c" / "snapshots" / sid / "thumbnail.webp").read_bytes() == WEBP
    # the same save from the save folder is a duplicate, and the browser shows it imported
    job = client.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    assert wait(client, job.json()["id"])["result"]["status"] == "duplicate"
    assert client.get("/c/saves", headers=AUTH).json()[0]["snapshot_id"] == sid
    # no upload is left behind
    assert not list(Path(tempfile.gettempdir()).glob("bg3c-upload-*"))


@pytest.mark.parametrize(
    ("make_body", "code"),
    [
        (lambda d: b"not a zip at all", "not_a_zip"),
        (lambda d: _zip_bytes({"readme.txt": b"hi"}), "zip_without_save"),
        (lambda d: _zip_bytes({"a/A.lsv": b"x", "b/B.lsv": b"y"}), "zip_many_saves"),
    ],
)
def test_import_zip_errors(client: TestClient, tmp_path: Path, make_body: Any, code: str) -> None:
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    r = client.post(
        "/c/snapshots/import-zip",
        headers={**AUTH, "Content-Type": "application/zip"},
        content=make_body(tmp_path),
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == code
    assert not list(Path(tempfile.gettempdir()).glob("bg3c-upload-*"))


def test_import_zip_too_large(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bg3chronicles.api.routers import snapshots

    monkeypatch.setattr(snapshots, "MAX_UPLOAD_BYTES", 10)
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    r = client.post("/c/snapshots/import-zip", headers=AUTH, content=b"x" * 100)
    assert r.status_code == 413 and r.json()["error"]["code"] == "zip_too_large"
    assert not list(Path(tempfile.gettempdir()).glob("bg3c-upload-*"))


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


# ----------------------------------------------------------------------------- snapshot view


def test_snapshot_files(client: TestClient, tmp_path: Path) -> None:
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    job = client.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    sid = wait(client, job.json()["id"])["result"]["snapshot_id"]
    files = client.get(f"/c/snapshots/{sid}/files", headers=AUTH).json()
    assert files["meta"]["snapshot_id"] == sid
    assert files["state"]["schema_version"] == 1 and files["state"]["party"]
    # state_text.json needs the lookup tables, not built here
    assert files["texts"] is None and files["dialogs"]["dialogs"]
    folder = tmp_path / "c" / "snapshots" / sid
    (folder / "state_text.json").write_text('{"schema_version": 1, "quests": {}}', encoding="utf-8")
    texts = client.get(f"/c/snapshots/{sid}/files", headers=AUTH).json()["texts"]
    assert texts == {"schema_version": 2, "quests": {}, "items": {}}
    (folder / "dialogs_text.json").unlink()
    assert client.get(f"/c/snapshots/{sid}/files", headers=AUTH).json()["dialogs"] is None
    r = client.get("/c/snapshots/../files", headers=AUTH)
    assert r.status_code == 404
    r = client.get("/c/snapshots/nope/files", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "snapshot_not_found"


def test_snapshot_portraits(client: TestClient, tmp_path: Path) -> None:
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})
    job = client.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    sid = wait(client, job.json()["id"])["result"]["snapshot_id"]
    index = client.get(f"/c/snapshots/{sid}/files", headers=AUTH).json()["portraits"]
    assert [p["name"] for p in index["portraits"]] == ["Mercenaria", "Tav il Grigio"]
    template = index["portraits"][1]["template"]
    r = client.get(f"/c/snapshots/{sid}/portraits/{template}", headers=AUTH)
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert r.content == WEBP_TAV
    assert client.get(f"/c/snapshots/{sid}/portraits/{template}").status_code == 401
    for bad in ("33333333-0000-4000-8000-000000000009", "..%2Fstate", "STATE"):
        r = client.get(f"/c/snapshots/{sid}/portraits/{bad}", headers=AUTH)
        assert r.status_code == 404, bad
    assert r.json()["error"]["code"] == "portrait_not_found"
    r = client.get(f"/c/snapshots/nope/portraits/{template}", headers=AUTH)
    assert r.json()["error"]["code"] == "snapshot_not_found"
    # a snapshot without portraits (made before M1-28)
    folder = tmp_path / "c" / "snapshots" / sid
    (folder / "portraits.json").unlink()
    assert client.get(f"/c/snapshots/{sid}/files", headers=AUTH).json()["portraits"] is None


# ----------------------------------------------------------------------------- campaign config


def test_campaign_config(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/c/config", headers=AUTH).status_code == 404
    root = tmp_path / "Onore"
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(root)})
    empty = client.get("/c/config", headers=AUTH, params={"lang": "it"}).json()
    assert empty["exists"] is False and empty["settings"]["name"] == "Onore"
    assert empty["candidates"] == [] and empty["snapshot_id"] is None
    assert empty["export_preview"][0].startswith("Diario campagna/Salvataggi/")

    body = {"save": "Player__Synthetic", "session_label": "Sessione 03"}
    sid = wait(client, client.post("/c/snapshots/import", headers=AUTH, json=body).json()["id"])[
        "result"
    ]["snapshot_id"]
    view = client.get("/c/config", headers=AUTH, params={"lang": "en"}).json()
    assert view["snapshot_id"] == sid
    # no lookup cache here: characters without a custom name show their template GUID
    names = [c["name"] for c in view["candidates"]]
    assert names[1:4:2] == ["Tav il Grigio", "Mercenaria"]
    assert names[0].endswith("0002") and names[2].endswith("0003")
    kinds = {c["template"][-1]: c["kind"] for c in view["candidates"]}
    assert kinds == {"1": "player", "2": "player", "3": "companion", "6": "hireling"}
    assert re.fullmatch(
        r"Campaign journal/Saves/\d{4}-\d{2}-\d{2} Save state after Sessione 03\.md",
        view["export_preview"][0],
    )
    assert view["export_preview"][1:] == [
        f"Campaign journal/data/{sid}/state.json",
    ]

    merc = next(c for c in view["candidates"] if c["kind"] == "hireling")
    settings = {
        "name": "Onore",
        "players": [{"nickname": "nabarb", "discord": "nabarb"}, {"nickname": "Calcalaida"}],
        "characters": [
            {"template": merc["template"], "name": merc["name"], "kind": "hireling",
             "player": "Calcalaida"},
        ],
        "export_dir": str(tmp_path / "vault"),
    }  # fmt: skip
    saved = client.put("/c/config", headers=AUTH, json=settings).json()
    assert saved["exists"] is True
    assert saved["settings"]["players"][1] == {"nickname": "Calcalaida", "discord": ""}
    first = saved["candidates"][0]
    assert (first["name"], first["player"], first["configured"]) == (
        "Mercenaria",
        "Calcalaida",
        True,
    )
    assert (root / "campaign.toml").is_file()
    assert client.get("/c/config", headers=AUTH).json()["settings"] == saved["settings"]

    settings["characters"][0]["player"] = "nessuno"
    r = client.put("/c/config", headers=AUTH, json=settings)
    assert r.status_code == 422
    assert r.json()["error"] == {"code": "unknown_player", "params": {"nickname": "nessuno"}}

    (root / "campaign.toml").write_text("schema_version = 7", encoding="utf-8")
    r = client.get("/c/config", headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "campaign_config_unreadable"


def test_campaign_config_reads_old_snapshots(client: TestClient, tmp_path: Path) -> None:
    """Snapshots made before characters.json: the roster is read from the save copy."""
    root = tmp_path / "c"
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(root)})
    job = client.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    sid = wait(client, job.json()["id"])["result"]["snapshot_id"]
    folder = root / "snapshots" / sid
    expected = client.get("/c/config", headers=AUTH).json()["candidates"]
    (folder / "characters.json").unlink()
    assert client.get("/c/config", headers=AUTH).json()["candidates"] == expected
    for lsv in (folder / "save").glob("*.lsv"):
        lsv.write_bytes(b"broken")
    assert client.get("/c/config", headers=AUTH).json()["candidates"] == []
    for lsv in (folder / "save").glob("*.lsv"):
        lsv.unlink()
    assert client.get("/c/config", headers=AUTH).json()["candidates"] == []


def test_campaign_config_not_writable(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bg3chronicles.campaign import config as campaign_config

    client.post("/api/campaign/open", headers=AUTH, json={"root": str(tmp_path / "c")})

    def refuse(*a: Any, **k: Any) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr(campaign_config.os, "replace", refuse)
    r = client.put("/c/config", headers=AUTH, json={"name": "x"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "folder_not_writable"


# ----------------------------------------------------------------------------- export (M1-19)


def test_export_preview_and_write(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "c"
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(root)})
    job = client.post(
        "/c/snapshots/import", headers=AUTH,
        json={"save": "Player__Synthetic", "session_label": "Sessione 03"},
    )  # fmt: skip
    sid = wait(client, job.json()["id"])["result"]["snapshot_id"]
    body = {"snapshot_id": sid, "lang": "it", "include_portraits": True}

    r = client.post("/c/export/preview", headers=AUTH, json=body).json()
    assert r["markdown"].startswith("---\ntags: [bg3, campagna")
    assert r["export_dir"] is None and r["note"]["path"] is None
    assert r["note"]["relative"].startswith("Diario campagna/Salvataggi/")
    assert r["data"] == {
        "relative": f"Diario campagna/dati/{sid}/state.json", "path": None, "exists": False,
        "merge": False,
    }  # fmt: skip
    r = client.post("/c/export", headers=AUTH, json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_export_dir"

    vault = tmp_path / "vault"
    (root / "campaign.toml").write_text(
        f'schema_version = 1\nname = "c"\nexport_dir = {json.dumps(str(vault))}\n',
        encoding="utf-8",
    )
    preview = client.post("/c/export/preview", headers=AUTH, json={"snapshot_id": sid}).json()
    assert preview["export_dir"] == str(vault) and preview["note"]["exists"] is False
    written = client.post("/c/export", headers=AUTH, json=body).json()
    assert Path(written["note"]).is_file() and Path(written["data"]).is_file()
    again = client.post("/c/export/preview", headers=AUTH, json=body).json()
    assert again["note"] == {
        "relative": again["note"]["relative"], "path": written["note"], "exists": True,
        "merge": False,
    }  # fmt: skip
    r = client.post("/c/export", headers=AUTH, json=body)
    assert r.status_code == 409
    assert r.json()["error"] == {"code": "export_exists", "params": {"path": written["note"]}}
    assert client.post("/c/export", headers=AUTH, json={**body, "overwrite": True}).json() == (
        written
    )

    r = client.post("/c/export/preview", headers=AUTH, json={"snapshot_id": "nope"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "snapshot_not_found"

    from bg3chronicles.export import markdown

    def refuse(*_: Any, **__: Any) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr(markdown.os, "replace", refuse)
    r = client.post("/c/export", headers=AUTH, json={**body, "overwrite": True})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "folder_not_writable"
    assert r.json()["error"]["params"]["path"] == str(vault)

    (root / "campaign.toml").write_text("schema_version = 7", encoding="utf-8")
    r = client.post("/c/export/preview", headers=AUTH, json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "campaign_config_unreadable"


# ----------------------------------------------------------------------------- delete, regenerate


def test_delete_and_regenerate_snapshots(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bg3chronicles.snapshots import store as store_module

    trashed: list[str] = []

    def to_bin(path: str | Path) -> None:
        trashed.append(Path(path).name)
        shutil.rmtree(path)

    monkeypatch.setattr(store_module.send2trash, "send2trash", to_bin)
    root = tmp_path / "c"
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(root)})
    body = {"save": "Player__Synthetic", "session_label": "Sessione 03"}
    sid = wait(client, client.post("/c/snapshots/import", headers=AUTH, json=body).json()["id"])[
        "result"
    ]["snapshot_id"]

    again = client.post("/c/snapshots/import", headers=AUTH, json={**body, "regenerate": True})
    assert wait(client, again.json()["id"])["result"] == {
        "status": "regenerated", "snapshot_id": sid, "other_run": None,
    }  # fmt: skip
    job = client.post(f"/c/snapshots/{sid}/regenerate", headers=AUTH)
    assert job.status_code == 202 and job.json()["kind"] == "regenerate"
    assert wait(client, job.json()["id"])["result"] == {"status": "regenerated", "snapshot_id": sid}
    every = client.post("/c/snapshots/regenerate", headers=AUTH)
    assert wait(client, every.json()["id"])["result"] == {"regenerated": 1, "failed": []}

    saves = client.get("/c/saves", headers=AUTH).json()
    assert next(s for s in saves if s["folder"] == "Player__Synthetic")["snapshot_id"] == sid
    r = client.delete(f"/c/snapshots/{sid}", headers=AUTH)
    assert r.json() == {"snapshot_id": sid, "trashed": True} and trashed == [sid]
    assert client.get("/c/snapshots", headers=AUTH).json() == []
    saves = client.get("/c/saves", headers=AUTH).json()
    assert next(s for s in saves if s["folder"] == "Player__Synthetic")["snapshot_id"] is None
    assert client.delete(f"/c/snapshots/{sid}", headers=AUTH).status_code == 404
    r = client.post(f"/c/snapshots/{sid}/regenerate", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "snapshot_not_found"


def test_regenerate_without_copy_and_unwritable_delete(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bg3chronicles.snapshots import store as store_module

    root = tmp_path / "c"
    client.post("/api/campaign/open", headers=AUTH, json={"root": str(root)})
    job = client.post("/c/snapshots/import", headers=AUTH, json={"save": "Player__Synthetic"})
    sid = wait(client, job.json()["id"])["result"]["snapshot_id"]
    for lsv in (root / "snapshots" / sid / "save").glob("*.lsv"):
        lsv.unlink()
    r = client.post(f"/c/snapshots/{sid}/regenerate", headers=AUTH)
    assert r.status_code == 422
    assert r.json()["error"] == {"code": "snapshot_copy_missing", "params": {"id": sid}}

    def refuse(path: str | Path) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(store_module.send2trash, "send2trash", refuse)
    monkeypatch.setattr(store_module.shutil, "rmtree", refuse)
    r = client.delete(f"/c/snapshots/{sid}", headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "folder_not_writable"

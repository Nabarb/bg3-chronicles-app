"""Sessions API (M2-01)."""

from __future__ import annotations

from pathlib import Path

import pytest
import send2trash
from fastapi.testclient import TestClient

from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_api import AUTH, make
from tests.unit.test_sessions import add_snapshot


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    store = SnapshotStore.open(tmp_path / "campaign")
    add_snapshot(store, "s03", "2026-11-27T22:41:00Z", label="Sessione 03", game_time=20)
    add_snapshot(store, "s04", "2026-12-03T23:59:00Z", label="Sessione 04", game_time=30)
    c, _ = make(tmp_path, campaign=store)
    return c


def test_needs_a_campaign(tmp_path: Path) -> None:
    c, _ = make(tmp_path)
    r = c.get("/api/sessions", headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_campaign"
    assert c.get("/api/sessions").status_code == 401


def test_crud(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/api/sessions", headers=AUTH).json() == []
    p = client.get("/api/sessions/proposals", headers=AUTH).json()  # the two evenings (M3-04)
    assert [(e["played_on"], e["snapshots"], e["number"]) for e in p] == [
        ("2026-11-27", ["s03"], 1), ("2026-12-03", ["s04"], 1)]  # fmt: skip

    r = client.post("/api/sessions", json={"label": "Goblins"}, headers=AUTH)
    assert r.status_code == 201
    s = r.json()
    sid = s["session_id"]
    assert s["number"] == 4 and s["label"] == "Goblins" and s["stages"]["snapshots"] is True
    assert s["drafts"] == [] and s["missing"] == []
    listed = client.get("/api/sessions", headers=AUTH).json()
    assert [e["session_id"] for e in listed] == [sid] and "drafts" not in listed[0]

    assert s["overrides"] == {"snapshot_before": None, "snapshot_after": None}
    assert s["derived"] == {"snapshot_before": "s03", "snapshot_after": "s04"}
    assert s["interval"]["precision"] == "saves" and s["snapshots_inside"] == ["s04"]
    r = client.patch(f"/api/sessions/{sid}", json={"snapshot_after": "s03", "number": 5},
                     headers=AUTH)  # fmt: skip
    assert r.status_code == 200
    forced = r.json()
    # "after" chosen by hand; "before" derived from it: nothing was saved before s03
    assert forced["snapshot_after"] == "s03" and forced["derived"]["snapshot_after"] == "s04"
    assert forced["overrides"]["snapshot_after"] == "s03" and forced["snapshot_before"] is None
    r = client.patch(f"/api/sessions/{sid}", json={"snapshot_after": "s04"}, headers=AUTH)
    assert r.json()["overrides"]["snapshot_after"] is None  # equal to the derived one: dropped
    r = client.patch(f"/api/sessions/{sid}", json={"snapshot_before": None,
                     "played_on": "2026-12-05"}, headers=AUTH)  # fmt: skip
    u = r.json()
    # a day without saves: no interval, so no derived snapshots (ADR-014, precision "day")
    assert u["snapshot_before"] is None and u["interval"]["precision"] == "day"
    assert u["number"] == 5 and u["played_on"] == "2026-12-05" and u["label"] == "Goblins"
    r = client.patch(f"/api/sessions/{sid}", headers=AUTH,
                     json={"interval": {"start": "2026-12-03T23:00:00Z",
                                        "end": "2026-12-04T00:30:00Z"}})  # fmt: skip
    m = r.json()
    assert m["interval"] == {"start": "2026-12-03T23:00:00.000Z", "end": "2026-12-04T00:30:00.000Z",
                             "precision": "exact", "sources": ["manual"]}  # fmt: skip
    assert (m["snapshot_before"], m["snapshot_after"]) == ("s03", "s04")
    r = client.patch(f"/api/sessions/{sid}", headers=AUTH,
                     json={"interval": {"start": "2026-12-04T00:30:00Z",
                                        "end": "2026-12-03T23:00:00Z"}})  # fmt: skip
    assert r.status_code == 422 and r.json()["error"]["code"] == "session_bad_interval"
    u = client.patch(f"/api/sessions/{sid}", json={"interval": None}, headers=AUTH).json()
    assert u["interval"]["precision"] == "day"
    assert (
        client.patch(f"/api/sessions/{sid}", json={"number": None}, headers=AUTH).json()["number"]
        == 5
    )  # null number or day: unchanged
    assert client.get(f"/api/sessions/{sid}", headers=AUTH).json() == u

    monkeypatch.setattr(send2trash, "send2trash", lambda p: None)
    r = client.delete(f"/api/sessions/{sid}", headers=AUTH)
    assert r.json() == {"session_id": sid, "trashed": True}


def test_create_without_snapshots(client: TestClient) -> None:
    r = client.post("/api/sessions", headers=AUTH,
                    json={"number": 1, "played_on": "2026-11-01", "snapshot_before": None,
                          "snapshot_after": None})  # fmt: skip
    s = r.json()
    assert r.status_code == 201 and s["session_id"] == "2026-11-01_s01"
    assert s["snapshot_after"] is None and s["stages"]["snapshots"] is False


def test_errors(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    r = client.get("/api/sessions/nope", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "session_not_found"
    r = client.post("/api/sessions", json={"snapshot_after": "gone"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"] == {
        "code": "snapshot_not_found", "params": {"id": "gone"}
    }  # fmt: skip
    assert client.post("/api/sessions", json={"number": 0}, headers=AUTH).status_code == 422
    sid = client.post("/api/sessions", json={}, headers=AUTH).json()["session_id"]
    r = client.post("/api/sessions", json={"number": 4}, headers=AUTH)
    assert r.json()["error"]["code"] == "session_duplicate_number"
    r = client.patch(f"/api/sessions/{sid}", json={"snapshot_before": "s04"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "session_same_snapshot"
    assert client.patch("/api/sessions/nope", json={}, headers=AUTH).status_code == 404
    assert client.delete("/api/sessions/nope", headers=AUTH).status_code == 404

    def locked(_: object) -> None:
        raise OSError("no bin")

    def rmtree(*_: object, **__: object) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(send2trash, "send2trash", locked)
    monkeypatch.setattr("bg3chronicles.sessions.store.shutil.rmtree", rmtree)
    r = client.delete(f"/api/sessions/{sid}", headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "folder_not_writable"


# ----------------------------------------------------------------------------- recording (M2-02)


def _session(client: TestClient) -> str:
    sid: str = client.post("/api/sessions", json={}, headers=AUTH).json()["session_id"]
    return sid


def test_recording_import_and_assign(client: TestClient, tmp_path: Path) -> None:
    from bg3chronicles import campaign as campaign_cfg
    from tests.synth.craig import build_craig_zip
    from tests.unit.test_api import wait

    root = tmp_path / "campaign"
    campaign_cfg.save(campaign_cfg.CampaignConfig(players=[
        campaign_cfg.Player("Fede", "Nabarb"), campaign_cfg.Player("Cala"),
    ]), root)  # fmt: skip
    sid = _session(client)
    url = f"/api/sessions/{sid}/recording"
    r = client.get(url, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "recording_missing"
    assert client.get("/api/sessions/nope/recording", headers=AUTH).status_code == 404

    body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    r = client.post(url, content=body, headers=AUTH)
    assert r.status_code == 202
    job = wait(client, r.json()["id"])
    assert job["state"] == "done" and job["result"]["tracks"][0]["player"] == "Fede"
    assert client.get(f"/api/sessions/{sid}", headers=AUTH).json()["recording"]["assigned"] == 1
    assert client.get(url, headers=AUTH).json()["tracks"][0]["file"] == "tracks/1-nabarb.aac"

    r = client.post(url, content=body, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "recording_exists"
    other = _session(client)
    r = client.post(f"/api/sessions/{other}/recording", content=body, headers=AUTH)
    job = wait(client, r.json()["id"])
    assert job["state"] == "failed" and job["error_code"] == "recording_in_other_session"
    assert job["error_params"] == {"id": sid}

    r = client.patch(url, json={"tracks": {"2": "Cala", "1": None}, "remember": True},
                     headers=AUTH)  # fmt: skip
    assert r.status_code == 200
    assert [t["player"] for t in r.json()["tracks"]] == [None, "Cala", None]
    cfg = campaign_cfg.load(root)
    assert cfg is not None and [p.discord for p in cfg.players] == ["Nabarb", "calcalaida"]
    r = client.patch(url, json={"tracks": {"9": "Cala"}}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "track_not_found"
    r = client.patch(url, json={"tracks": {"1": "Who"}}, headers=AUTH)
    assert r.json()["error"]["code"] == "player_not_found"
    r = client.patch(f"/api/sessions/{other}/recording", json={"tracks": {}}, headers=AUTH)
    assert r.status_code == 404

    r = client.post(url, params={"replace": "true"}, content=body, headers=AUTH)
    assert wait(client, r.json()["id"])["state"] == "done"


def test_recording_bad_zip(client: TestClient, tmp_path: Path) -> None:
    from tests.synth.craig import build_craig_zip

    sid = _session(client)
    url = f"/api/sessions/{sid}/recording"
    r = client.post(url, content=b"nope", headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_zip"
    body = build_craig_zip(tmp_path / "x.zip", with_info=False).read_bytes()
    assert client.post(url, content=body, headers=AUTH).json()["error"]["code"] == (
        "not_a_craig_zip"
    )
    assert (
        client.post("/api/sessions/nope/recording", content=body, headers=AUTH).status_code == 404
    )


def test_recording_bad_campaign_toml(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "campaign" / "campaign.toml").write_text("players = 3", encoding="utf-8")
    sid = _session(client)
    r = client.patch(f"/api/sessions/{sid}/recording", json={"tracks": {}}, headers=AUTH)
    assert r.status_code == 422


def test_recording_too_large(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.api.routers import sessions

    monkeypatch.setattr(sessions, "MAX_RECORDING_BYTES", 2 << 30)
    sid = _session(client)
    monkeypatch.setattr(sessions, "MAX_RECORDING_BYTES", 10)
    r = client.post(f"/api/sessions/{sid}/recording", content=b"x" * 100, headers=AUTH)
    assert r.status_code == 413 and r.json()["error"] == {"code": "zip_too_large",
                                                          "params": {"max_gb": 0}}  # fmt: skip

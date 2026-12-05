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
    p = client.get("/api/sessions/proposal", headers=AUTH).json()
    assert p["number"] == 4 and (p["snapshot_before"], p["snapshot_after"]) == ("s03", "s04")

    r = client.post("/api/sessions", json={"label": "Goblins"}, headers=AUTH)
    assert r.status_code == 201
    s = r.json()
    sid = s["session_id"]
    assert s["number"] == 4 and s["label"] == "Goblins" and s["stages"]["snapshots"] is True
    assert s["drafts"] == [] and s["missing"] == []
    listed = client.get("/api/sessions", headers=AUTH).json()
    assert [e["session_id"] for e in listed] == [sid] and "drafts" not in listed[0]

    r = client.patch(f"/api/sessions/{sid}", json={"snapshot_before": None, "number": 5,
                     "played_on": "2026-12-05"}, headers=AUTH)  # fmt: skip
    assert r.status_code == 200
    u = r.json()
    assert u["snapshot_before"] is None and u["snapshot_after"] == "s04"
    assert u["number"] == 5 and u["played_on"] == "2026-12-05" and u["label"] == "Goblins"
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

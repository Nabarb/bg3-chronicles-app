"""Routes and jobs per campaign (M3-06): ``/api/campaigns/{id}/…`` names a campaign of the
library, open or not; jobs carry the campaign they work in."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from bg3chronicles.api.deps import campaign_scope
from bg3chronicles.api.errors import ApiError
from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_api import AUTH, NO_CAMPAIGN, make, wait


def test_routes_name_their_campaign(tmp_path: Path) -> None:
    c, ctx = make(tmp_path, campaign=SnapshotStore.open(tmp_path / "A"))
    with c:
        a_id = c.get("/api/campaign", headers=AUTH).json()["id"]
        b_id = c.post("/api/library", json={"root": str(tmp_path / "B")}, headers=AUTH).json()[
            "current"
        ]
        a, b = f"/api/campaigns/{a_id}", f"/api/campaigns/{b_id}"
        # B is open; a session made in A by its id lands in A
        assert c.post(f"{a}/sessions", json={"label": "Solo A"}, headers=AUTH).status_code == 201
        assert [s["label"] for s in c.get(f"{a}/sessions", headers=AUTH).json()] == ["Solo A"]
        assert c.get(f"{b}/sessions", headers=AUTH).json() == []
        assert c.get(f"{a}/snapshots", headers=AUTH).json() == []
        # the old routes of the open campaign are gone
        for url in ("/api/snapshots", "/api/sessions", "/api/campaign/config", "/api/events"):
            assert c.get(url, headers=AUTH).status_code == 404, url
        # an id outside the library, a folder gone, an archived campaign
        r = c.get(f"/api/campaigns/{NO_CAMPAIGN}/sessions", headers=AUTH)
        assert r.status_code == 404 and r.json()["error"] == {
            "code": "campaign_not_found", "params": {"campaign": NO_CAMPAIGN}}  # fmt: skip
        c.patch(f"/api/library/{a_id}", json={"archived": True}, headers=AUTH)
        assert c.get(f"{a}/sessions", headers=AUTH).status_code == 200
        shutil.rmtree(tmp_path / "A")
        r = c.get(f"{a}/sessions", headers=AUTH)
        assert r.status_code == 409 and r.json()["error"]["code"] == "campaign_missing"
        assert c.get(f"{a}/sessions").status_code == 401  # the token comes first
        assert ctx.campaign is not None and ctx.campaign.root == tmp_path / "B"


def test_one_store_per_campaign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    open_store = SnapshotStore.open(tmp_path / "A")
    _, ctx = make(tmp_path, campaign=open_store)
    a = ctx.config.add_campaign(str(tmp_path / "A"))
    b = ctx.config.add_campaign(str(tmp_path / "B"))
    (tmp_path / "B").mkdir()
    assert campaign_scope(a.id, ctx).store is open_store  # the open one: its jobs share it
    first = campaign_scope(b.id, ctx)
    assert first.id == b.id and campaign_scope(b.id, ctx).store is first.store  # kept
    b.path = str(tmp_path / "C")  # the entry now names another folder: opened again
    (tmp_path / "C").mkdir()
    assert campaign_scope(b.id, ctx).store.root == tmp_path / "C"

    def broken(root: Path) -> SnapshotStore:
        raise OSError("locked")

    ctx._stores.clear()
    monkeypatch.setattr(SnapshotStore, "open", broken)
    with pytest.raises(ApiError) as err:
        campaign_scope(b.id, ctx)
    assert err.value.status == 409 and err.value.code == "campaign_missing"


def test_jobs_are_labelled(tmp_path: Path) -> None:
    c, _ = make(tmp_path, campaign=SnapshotStore.open(tmp_path / "A"))
    with c:
        a_id = c.get("/api/campaign", headers=AUTH).json()["id"]
        r = c.post("/api/jobs/demo", json={"steps": 1, "delay_ms": 0, "campaign": a_id},
                   headers=AUTH)  # fmt: skip
        view = wait(c, r.json()["id"])
        assert view["campaign"] == a_id and view["session"] is None
        job = c.post(f"/api/campaigns/{a_id}/snapshots/regenerate", headers=AUTH).json()
        assert wait(c, job["id"])["campaign"] == a_id
        listed = c.get("/api/jobs", headers=AUTH).json()
        assert {j["campaign"] for j in listed} == {a_id}

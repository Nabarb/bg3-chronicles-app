"""Journal API (M2-09): estimate, confirmation, writing as a job, drafts, prompt package."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bg3chronicles.api.context import AppContext
from bg3chronicles.jobs import CancelToken
from bg3chronicles.write import keys, llm, package
from bg3chronicles.write.llm import Prompt, Reply
from tests.unit.test_api import AUTH, make, wait
from tests.unit.test_api_llm import FakeStore
from tests.unit.test_journal import FakeBackend, campaign, session


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, AppContext, str]:
    monkeypatch.setattr(keys, "_store", FakeStore())  # never the real Credential Manager
    store, sid = session(tmp_path)
    campaign(store.root)
    c, ctx = make(tmp_path, campaign=store.snapshots, config_path=tmp_path / "cfg" / "c.toml")
    return c, ctx, sid


def url(sid: str, tail: str = "") -> str:
    return f"/api/sessions/{sid}/journal{tail}"


def test_status_and_language(app: tuple[TestClient, AppContext, str]) -> None:
    c, _, sid = app
    s = c.get(url(sid), headers=AUTH).json()
    assert s["language"] == "it" and not s["language_set"] and s["drafts"] == []
    assert s["has_transcript"] and s["facts"] > 5 and not s["previous"]
    assert s["packages"] == {"cronaca": None, "racconto": None}
    plan = s["plan"]
    assert plan["provider"] == "anthropic" and plan["model"] == "claude-opus-5-5"
    assert [st["step"] for st in plan["steps"]] == ["cronaca", "racconto"]
    assert plan["cost_usd"] > 0 and plan["needs_confirmation"] and s["plan_error"] is None

    r = c.put("/api/campaign/journal-language", json={"language": "en"}, headers=AUTH)
    assert r.json() == {"language": "en"}
    s = c.get(url(sid), headers=AUTH).json()
    assert s["language"] == "en" and s["language_set"] and s["plan"]["language"] == "en"
    # saving the campaign page without the field keeps the language
    view = c.get("/api/campaign/config", headers=AUTH).json()
    assert view["settings"]["journal_language"] == "en"
    body = {k: v for k, v in view["settings"].items() if k != "journal_language"}
    assert c.put("/api/campaign/config", json=body, headers=AUTH).status_code == 200
    assert c.get(url(sid), headers=AUTH).json()["language"] == "en"
    body["journal_language"] = None
    c.put("/api/campaign/config", json=body, headers=AUTH)
    assert not c.get(url(sid), headers=AUTH).json()["language_set"]
    c.put("/api/campaign/journal-language", json={"language": "en"}, headers=AUTH)
    c.put("/api/campaign/journal-language", json={"language": None}, headers=AUTH)
    assert c.get(url(sid), headers=AUTH).json()["language"] == "it"

    assert c.get(url("nope"), headers=AUTH).status_code == 404


def test_write(app: tuple[TestClient, AppContext, str], monkeypatch: pytest.MonkeyPatch) -> None:
    c, _, sid = app
    cost = c.get(url(sid), headers=AUTH).json()["plan"]["cost_usd"]
    r = c.post(url(sid), json={}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "journal_not_confirmed"
    assert r.json()["error"]["params"]["cost"] == cost
    r = c.post(url(sid), json={"confirmed_cost": cost / 2}, headers=AUTH)
    assert r.json()["error"]["code"] == "journal_not_confirmed"
    r = c.post(url(sid), json={"confirmed_cost": cost}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "llm_key_missing"
    r = c.post(url(sid), json={"kinds": ["racconto"], "confirmed_cost": 1}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "journal_no_chronicle"
    r = c.post(url(sid), json={"kinds": [], "confirmed_cost": 1}, headers=AUTH)
    assert r.json()["error"]["code"] == "journal_no_chronicle"

    monkeypatch.setattr(llm, "from_config", lambda cfg: FakeBackend())
    r = c.post(url(sid), json={"confirmed_cost": cost}, headers=AUTH)
    assert r.status_code == 202 and r.json()["kind"] == "journal"
    job = wait(c, r.json()["id"])
    assert job["state"] == "done"
    assert [d["file"] for d in job["result"]["drafts"]] == ["cronaca.v001.md", "racconto.v001.md"]
    s = c.get(url(sid), headers=AUTH).json()
    assert [d["version"] for d in s["drafts"]] == [1, 1]
    assert s["drafts"][1]["truncated"] is False
    d = c.get(f"/api/sessions/{sid}/drafts/cronaca.v001.md", headers=AUTH).json()
    assert d == {"file": "cronaca.v001.md", "text": "# Reply 1\n[L0001]\n"}
    r = c.get(f"/api/sessions/{sid}/drafts/session.json", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "draft_not_found"
    assert c.get(url(sid, "/partial"), headers=AUTH).json() is None
    assert s["drafts"][0]["sources"]["percent"] == 100.0 and s["drafts"][1]["sources"] is None
    rep = c.get(f"/api/sessions/{sid}/drafts/cronaca.v001.md/sources", headers=AUTH).json()
    assert rep["claims"] == rep["sourced"] == 1 and rep["target"] == 90.0
    assert rep["items"][0]["refs"] == ["L0001"] and rep["unknown_refs"] == []
    r = c.get(f"/api/sessions/{sid}/drafts/racconto.v001.md/sources", headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "sources_chronicle_only"
    r = c.get(f"/api/sessions/{sid}/drafts/cronaca.v007.md/sources", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "draft_not_found"
    assert c.get(f"/api/sessions/{sid}", headers=AUTH).json()["stages"]["drafts"]

    # only the chapter now that a chronicle exists
    r = c.post(url(sid), json={"kinds": ["racconto"], "confirmed_cost": cost}, headers=AUTH)
    assert wait(c, r.json()["id"])["result"]["drafts"][0]["file"] == "racconto.v002.md"


def test_one_job_per_session(
    app: tuple[TestClient, AppContext, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, ctx, sid = app
    gate, started = threading.Event(), threading.Event()

    class Slow(FakeBackend):
        def write(self, prompt: Prompt, on_text: Any, token: CancelToken) -> Reply:
            on_text("Capi")
            started.set()
            gate.wait(10)
            return super().write(prompt, on_text, token)

    monkeypatch.setattr(llm, "from_config", lambda cfg: Slow())
    ctx.config.llm_provider = "ollama"  # free: no confirmation
    ctx.config.llm_model = "qwen3"
    r = c.post(url(sid), json={"kinds": ["cronaca"]}, headers=AUTH)
    assert r.status_code == 202
    assert started.wait(10)
    assert c.get(url(sid, "/partial"), headers=AUTH).json() == {"step": "cronaca", "text": "Capi"}
    again = c.post(url(sid), json={"kinds": ["cronaca"]}, headers=AUTH)
    assert again.status_code == 409 and again.json()["error"]["code"] == "journal_running"
    gate.set()
    assert wait(c, r.json()["id"])["state"] == "done"


def test_prompt_package(app: tuple[TestClient, AppContext, str]) -> None:
    c, ctx, sid = app
    ctx.config.llm_provider = "export"
    s = c.get(url(sid), headers=AUTH).json()
    assert s["plan"]["provider"] == "export" and s["plan"]["cost_usd"] == 0
    r = c.post(url(sid, "/package"), json={"kind": "racconto"}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "journal_no_chronicle"
    r = c.post(url(sid, "/package/open"), json={"kind": "cronaca"}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "journal_no_package"
    r = c.post(url(sid, "/import"), json={"kind": "cronaca"}, headers=AUTH)
    assert r.status_code == 404
    pkg = c.post(url(sid, "/package"), json={"kind": "cronaca"}, headers=AUTH).json()
    folder = Path(pkg["folder"])
    assert folder.name == "package.cronaca.v001" and "LEGGIMI.md" in pkg["files"]
    assert c.post(url(sid, "/package/open"), json={"kind": "cronaca"},
                  headers=AUTH).status_code == 204  # fmt: skip
    assert c.get(url(sid), headers=AUTH).json()["packages"]["cronaca"] == str(folder)
    r = c.post(url(sid, "/import"), json={"kind": "cronaca"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "journal_reply_empty"
    (folder / package.REPLY).write_text("# Sessione 04", "utf-8")
    r = c.post(url(sid, "/import"), json={"kind": "cronaca"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["file"] == "cronaca.v001.md"
    r = c.post(url(sid), json={"confirmed_cost": 0}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "llm_no_backend"


def test_without_after_snapshot(app: tuple[TestClient, AppContext, str]) -> None:
    c, _, sid = app
    far = {
        "start": "2027-01-01T20:00:00Z",
        "end": "2027-01-01T21:00:00Z",
    }  # no snapshot inside: no "after" (M3-01)
    assert c.patch(f"/api/sessions/{sid}", json={"interval": far},
                   headers=AUTH).status_code == 200  # fmt: skip
    s = c.get(url(sid), headers=AUTH).json()
    assert s["plan"] is None and s["plan_error"] == {"code": "journal_no_snapshot", "params": {}}
    r = c.post(url(sid), json={"confirmed_cost": 9}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "journal_no_snapshot"
    r = c.post(url(sid, "/package"), json={"kind": "cronaca"}, headers=AUTH)
    assert r.json()["error"]["code"] == "journal_no_snapshot"


def test_broken_campaign_file(app: tuple[TestClient, AppContext, str]) -> None:
    c, ctx, sid = app
    root = ctx.campaign.root if ctx.campaign else Path()
    (root / "campaign.toml").write_text("schema_version = 99\n", "utf-8")
    r = c.get(url(sid), headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "campaign_config_unreadable"
    r = c.put("/api/campaign/journal-language", json={"language": "en"}, headers=AUTH)
    assert r.status_code == 422
    view = {"name": "x", "players": [], "characters": []}
    assert c.put("/api/campaign/config", json=view, headers=AUTH).status_code == 200
    (root / "campaign.toml").unlink()  # no file: nothing to keep
    assert c.put("/api/campaign/config", json=view, headers=AUTH).status_code == 200


def test_language_not_writable(
    app: tuple[TestClient, AppContext, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from bg3chronicles import campaign as campaign_cfg

    c, _, _ = app

    def refuse(*a: object) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr(campaign_cfg, "save", refuse)
    r = c.put("/api/campaign/journal-language", json={"language": "en"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "folder_not_writable"


def test_review(app: tuple[TestClient, AppContext, str], monkeypatch: pytest.MonkeyPatch) -> None:
    """M2-11: an edited version, the sections, the facts, one section rewritten as a job."""
    from tests.unit.test_review import CHRONICLE, SectionBackend

    c, _, sid = app
    monkeypatch.setattr(llm, "from_config", lambda cfg: FakeBackend())
    cost = c.get(url(sid), headers=AUTH).json()["plan"]["cost_usd"]
    wait(c, c.post(url(sid), json={"confirmed_cost": cost}, headers=AUTH).json()["id"])
    d = f"/api/sessions/{sid}/drafts"

    r = c.post(f"{d}/cronaca.v001.md/versions", json={"text": CHRONICLE}, headers=AUTH)
    assert r.status_code == 201
    v2 = r.json()
    assert v2["file"] == "cronaca.v002.md" and v2["provider"] == "edit"
    assert v2["based_on"] == "cronaca.v001.md" and v2["sources"]["claims"] == 4
    r = c.post(f"{d}/cronaca.v002.md/versions", json={"text": CHRONICLE}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "review_unchanged"
    r = c.post(f"{d}/cronaca.v009.md/versions", json={"text": "x"}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "draft_not_found"

    secs = c.get(f"{d}/cronaca.v002.md/sections", headers=AUTH).json()
    assert [s["title"] for s in secs][:2] == ["Cronaca della sessione", "1. L'arrivo"]
    assert c.get(f"{d}/racconto.v001.md/sections", headers=AUTH).json() == []
    facts = c.get(f"{d}/cronaca.v002.md/facts", headers=AUTH).json()
    assert facts[0]["id"] == "F01" and "path" not in facts[0]
    r = c.get(f"{d}/cronaca.v009.md/facts", headers=AUTH)
    assert r.status_code == 404

    plan = c.get(f"{d}/cronaca.v002.md/sections/1/plan", params={"instruction": "breve"},
                 headers=AUTH).json()  # fmt: skip
    assert [s["step"] for s in plan["steps"]] == ["sezione"] and plan["needs_confirmation"]
    r = c.get(f"{d}/cronaca.v002.md/sections/9/plan", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "review_section_not_found"
    r = c.get(f"{d}/cronaca.v009.md/sections/0/plan", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "draft_not_found"
    r = c.post(f"{d}/cronaca.v002.md/sections/1", json={}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "journal_not_confirmed"

    monkeypatch.setattr(llm, "from_config", lambda cfg: SectionBackend())
    r = c.post(f"{d}/cronaca.v002.md/sections/1",
               json={"instruction": "breve", "confirmed_cost": plan["cost_usd"]},
               headers=AUTH)  # fmt: skip
    assert r.status_code == 202 and r.json()["kind"] == "journal"
    job = wait(c, r.json()["id"])
    assert job["state"] == "done"
    new = job["result"]["drafts"][0]
    assert new["file"] == "cronaca.v003.md" and new["section"] == "1. L'arrivo"
    text = c.get(f"{d}/cronaca.v003.md", headers=AUTH).json()["text"]
    assert "- Arrivano tutti [L0002]" in text and "Qualcuno cade" not in text

    def broken(cfg: Any) -> Any:
        raise llm.LLMError("llm_key_missing", provider="anthropic")

    monkeypatch.setattr(llm, "from_config", broken)
    r = c.post(f"{d}/cronaca.v003.md/sections/1", json={"confirmed_cost": 1}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "llm_key_missing"

    # with the prompt package no section can be rewritten
    c.put("/api/llm/settings", json={"provider": "export"}, headers=AUTH)
    r = c.get(f"{d}/cronaca.v003.md/sections/1/plan", headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "review_section_export"


def test_review_one_job_at_a_time(
    app: tuple[TestClient, AppContext, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, _ctx, sid = app
    from bg3chronicles.api.routers import journal as router

    monkeypatch.setattr(router, "running", lambda ctx, sid: True)
    r = c.post(f"/api/sessions/{sid}/drafts/cronaca.v001.md/sections/0", json={}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "journal_running"

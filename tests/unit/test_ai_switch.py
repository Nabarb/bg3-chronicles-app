"""The switch of the AI features (M4-10): off, the routes that use a language model refuse and
everything else works; on again, nothing was lost."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bg3chronicles import config
from bg3chronicles.api.context import AppContext
from bg3chronicles.config import Config
from bg3chronicles.write import ai, keys, llm
from tests.unit.test_api import AUTH, make, wait
from tests.unit.test_journal import FakeBackend, campaign, session
from tests.unit.test_llm import FakeStore


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    fake = FakeStore()
    monkeypatch.setattr(keys, "_store", fake)
    return fake


@pytest.fixture
def app(tmp_path: Path, store: FakeStore) -> tuple[TestClient, AppContext, str]:
    sessions, sid = session(tmp_path)
    campaign(sessions.root)
    c, ctx = make(tmp_path, campaign=sessions.snapshots, config_path=tmp_path / "cfg" / "c.toml")
    return c, ctx, sid


def test_who_starts_with_the_features_on(store: FakeStore) -> None:
    assert not ai.enabled(Config())  # a fresh install
    assert ai.enabled(Config(llm_provider="ollama")) and ai.enabled(Config(llm_model="x"))
    assert not ai.enabled(Config(llm_provider="ollama", ai_enabled=False))
    assert ai.enabled(Config(ai_enabled=True))
    keys.put("anthropic", "sk-ant")  # the default provider: used without ever choosing it
    cfg = Config()
    assert ai.enabled(cfg) and ai.settle(cfg) and cfg.ai_enabled and not ai.settle(cfg)
    store.broken = True
    assert not ai.enabled(Config())


def test_config_file(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    for value in (None, True, False):
        config.save(Config(ai_enabled=value), path)
        assert config.load(path).ai_enabled is value


def test_last_barrier() -> None:
    with pytest.raises(llm.LLMError, match="ai_disabled"):
        llm.from_config(Config(llm_provider="ollama", llm_model="x", ai_enabled=False))


def switch(c: TestClient, on: bool) -> Any:
    return c.put("/api/setup/config", json={"ai_enabled": on}, headers=AUTH)


def test_off_and_on_again(
    app: tuple[TestClient, AppContext, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, ctx, sid = app
    base = f"/c/sessions/{sid}"
    assert c.get("/api/setup/status", headers=AUTH).json()["ai_enabled"] is False
    assert switch(c, True).json()["ai_enabled"] is True
    c.put("/api/llm/settings", json={"provider": "openai", "model": "gpt-6-luna"}, headers=AUTH)
    monkeypatch.setattr(llm, "from_config", lambda cfg: FakeBackend())
    body = {"kinds": ["cronaca"], "confirmed_cost": 100}
    job = c.post(f"{base}/journal", json=body, headers=AUTH).json()
    assert wait(c, job["id"])["state"] == "done"

    assert switch(c, False).json()["ai_enabled"] is False
    assert "ai_enabled = false" in (ctx.config_path or Path()).read_text("utf-8")
    note = f"{base}/drafts/cronaca.v001.md"
    for method, url, sent in (
        ("POST", f"{base}/journal", body),
        ("POST", f"{base}/journal/package", {"kind": "cronaca"}),
        ("POST", f"{base}/journal/package/open", {"kind": "cronaca"}),
        ("POST", f"{base}/journal/import", {"kind": "cronaca"}),
        ("GET", f"{note}/sections/1/plan", None),
        ("POST", f"{note}/sections/1", {}),
        ("POST", "/api/llm/check", None),
    ):
        r = c.request(method, url, json=sent, headers=AUTH)
        assert r.status_code == 409 and r.json()["error"]["code"] == "ai_disabled", url
    # the journal already written is still read, edited and exported
    s = c.get(f"{base}/journal", headers=AUTH).json()
    assert len(s["drafts"]) == 1 and s["plan"] is None and s["plan_error"] is None
    assert c.get(note, headers=AUTH).status_code == 200
    assert c.get(f"{note}/sections", headers=AUTH).status_code == 200
    r = c.post(f"{note}/versions", json={"text": "# By hand"}, headers=AUTH)
    assert r.status_code == 201
    assert c.get(f"{base}/export", headers=AUTH).status_code == 200

    switch(c, True)
    s = c.get(f"{base}/journal", headers=AUTH).json()
    assert len(s["drafts"]) == 2
    assert (s["plan"]["provider"], s["plan"]["model"]) == ("openai", "gpt-6-luna")


def test_not_while_writing(app: tuple[TestClient, AppContext, str]) -> None:
    class Writing:
        kind = "journal"
        finished = None

    c, ctx, _ = app
    switch(c, True)
    ctx.jobs.all = lambda: [Writing()]  # type: ignore[method-assign,assignment,list-item]
    r = switch(c, False)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ai_busy"
    assert ctx.config.ai_enabled is True


def test_removing_the_key_keeps_the_choice(app: tuple[TestClient, AppContext, str]) -> None:
    c, ctx, _ = app
    keys.put("anthropic", "sk-ant")
    assert c.get("/api/setup/status", headers=AUTH).json()["ai_enabled"] is True
    c.delete("/api/llm/keys/anthropic", headers=AUTH)
    assert c.get("/api/setup/status", headers=AUTH).json()["ai_enabled"] is True
    assert ctx.config.ai_enabled is True

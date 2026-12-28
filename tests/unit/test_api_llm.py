"""Language model API (M2-08): settings, keys in a fake Credential Manager, connection test."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bg3chronicles.api.context import AppContext
from bg3chronicles.write import keys, llm
from tests.unit.test_api import AUTH, make
from tests.unit.test_llm import FakeStore


@pytest.fixture
def app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[TestClient, AppContext, FakeStore]:
    store = FakeStore()
    monkeypatch.setattr(keys, "_store", store)
    c, ctx = make(tmp_path, config_path=tmp_path / "cfg" / "config.toml")
    ctx.config.ai_enabled = True
    return c, ctx, store


def test_status_and_settings(app: tuple[TestClient, AppContext, FakeStore]) -> None:
    c, ctx, _ = app
    s = c.get("/api/llm", headers=AUTH).json()
    assert s["settings"] == {"provider": "anthropic", "model": "claude-opus-5-5",
                             "ollama_url": "http://localhost:11434"}  # fmt: skip
    by_id = {p["id"]: p for p in s["providers"]}
    assert list(by_id) == ["anthropic", "openai", "ollama", "export"]
    assert by_id["anthropic"]["needs_key"] and not by_id["anthropic"]["key_stored"]
    assert not by_id["ollama"]["needs_key"] and by_id["ollama"]["pricing_url"] is None
    opus = by_id["anthropic"]["models"][0]
    assert opus == {"id": "claude-opus-5-5", "default": True, "input": 4.0, "output": 20.0,
                    "long_from": None, "long_input": None, "long_output": None}  # fmt: skip
    assert s["prices_checked"] == "2026-12-06"

    s = c.put("/api/llm/settings", json={"provider": "ollama"}, headers=AUTH).json()
    assert s["settings"]["provider"] == "ollama" and s["settings"]["model"] is None
    body = {"model": "qwen3:8b", "ollama_url": "http://pc:11434/"}
    s = c.put("/api/llm/settings", json=body, headers=AUTH).json()
    assert s["settings"] == {"provider": "ollama", "model": "qwen3:8b",
                             "ollama_url": "http://pc:11434"}  # fmt: skip
    assert 'llm_model = "qwen3:8b"' in (ctx.config_path or Path()).read_text("utf-8")
    s = c.put("/api/llm/settings", json={"provider": "ollama"}, headers=AUTH).json()
    assert s["settings"]["model"] == "qwen3:8b"  # same provider: model kept
    s = c.put("/api/llm/settings", json={"provider": "openai", "model": "gpt-6-luna"},
              headers=AUTH).json()  # fmt: skip
    assert s["settings"]["model"] == "gpt-6-luna"
    s = c.put("/api/llm/settings", json={"model": None}, headers=AUTH).json()
    assert s["settings"]["model"] == "gpt-6.2-sol"  # back to the default
    for body, code in (({"model": "two words"}, "llm_model_invalid"),
                       ({"ollama_url": "pc:11434"}, "llm_url_invalid")):  # fmt: skip
        r = c.put("/api/llm/settings", json=body, headers=AUTH)
        assert r.status_code == 422 and r.json()["error"]["code"] == code
    r = c.put("/api/llm/settings", json={"provider": "gemini"}, headers=AUTH)
    assert r.status_code == 422


def test_keys(app: tuple[TestClient, AppContext, FakeStore]) -> None:
    c, _, store = app
    r = c.put("/api/llm/keys/openai", json={"key": "sk-proj-1"}, headers=AUTH)
    assert r.status_code == 200 and "sk-proj-1" not in r.text
    assert {p["id"]: p["key_stored"] for p in r.json()["providers"]}["openai"]
    assert store.data == {("BG3Chronicles", "openai"): "sk-proj-1"}
    r = c.put("/api/llm/keys/openai", json={"key": "sk proj"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "llm_key_invalid"
    r = c.put("/api/llm/keys/ollama", json={"key": "x"}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "llm_unknown_provider"
    r = c.delete("/api/llm/keys/openai", headers=AUTH)
    assert r.status_code == 200 and not store.data
    assert c.delete("/api/llm/keys/openai", headers=AUTH).status_code == 200
    assert c.delete("/api/llm/keys/export", headers=AUTH).status_code == 404

    store.broken = True  # a locked store: the status still answers, saying no key
    s = c.get("/api/llm", headers=AUTH).json()
    assert not any(p["key_stored"] for p in s["providers"])


def test_check(app: tuple[TestClient, AppContext, FakeStore],
               monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    c, _, _ = app
    r = c.post("/api/llm/check", headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "llm_key_missing"

    class Fake:
        provider = "ollama"

        def check(self) -> llm.Check:
            return llm.Check("qwen3", {"installed": ["qwen3:latest"]})

    monkeypatch.setattr(llm, "from_config", lambda cfg: Fake())
    r = c.post("/api/llm/check", headers=AUTH)
    assert r.json() == {"provider": "ollama", "model": "qwen3",
                        "detail": {"installed": ["qwen3:latest"]}}  # fmt: skip

    def down(cfg: object) -> None:
        raise llm.LLMError("llm_ollama_unreachable", url="http://localhost:11434")

    monkeypatch.setattr(llm, "from_config", down)
    r = c.post("/api/llm/check", headers=AUTH)
    assert r.status_code == 502 and r.json()["error"]["code"] == "llm_ollama_unreachable"

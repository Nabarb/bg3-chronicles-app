"""Transcription API (M2-03): settings, models, session transcripts as jobs."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles.api.context import AppContext
from bg3chronicles.jobs import Job
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.transcribe import models
from tests.synth.craig import build_craig_zip
from tests.synth.transcriber import FakeTranscriber
from tests.unit.test_api import AUTH, make, wait


@pytest.fixture
def app(tmp_path: Path) -> tuple[TestClient, AppContext]:
    store = SnapshotStore.open(tmp_path / "campaign")
    c, ctx = make(tmp_path, campaign=store, config_path=tmp_path / "cfg" / "config.toml")
    ctx.transcriber = FakeTranscriber()
    return c, ctx


def test_settings(app: tuple[TestClient, AppContext]) -> None:
    c, ctx = app
    s = c.get("/api/transcription", headers=AUTH).json()
    assert s["settings"] == {"model": "large-v3-turbo", "device": "auto", "language": None}
    assert [m["name"] for m in s["models"]] == ["large-v3-turbo", "large-v3", "small"]
    assert s["models"][0]["default"] and not s["models"][0]["installed"]
    assert s["gpus"] == 0 and not s["cublas_installed"] and s["cublas_size"] > 500e6

    body = {"model": "small", "device": "cpu", "language": "it"}
    s = c.put("/api/transcription/settings", json=body, headers=AUTH).json()
    assert s["settings"] == body
    assert ctx.config.transcription_model == "small" and ctx.config.audio_language == "it"
    assert 'transcription_device = "cpu"' in (ctx.config_path or Path()).read_text("utf-8")
    s = c.put("/api/transcription/settings", json={"device": "auto", "language": None},
              headers=AUTH).json()  # fmt: skip
    assert s["settings"] == {"model": "small", "device": "auto", "language": None}
    assert ctx.config.transcription_device is None
    r = c.put("/api/transcription/settings", json={"model": "medium"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_model"
    r = c.put("/api/transcription/settings", json={"language": "Italian"}, headers=AUTH)
    assert r.status_code == 422


def test_download_model(
    app: tuple[TestClient, AppContext], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, _ = app
    data = b"model"
    spec = models.ModelSpec(
        "tiny", "o/t", "r", (("model.bin", 5, hashlib.sha256(data).hexdigest()),)
    )
    monkeypatch.setitem(models.MODELS, "tiny", spec)

    def fake_download(name: str, root: Path | None, progress: object, cancel: object) -> Path:
        folder = models.model_dir(name, root)
        folder.mkdir(parents=True)
        (folder / models.MARKER).write_text('{"revision": "r"}')
        return folder

    monkeypatch.setattr(models, "download_model", fake_download)
    r = c.post("/api/transcription/models/tiny", headers=AUTH)
    assert r.status_code == 202
    job = wait(c, r.json()["id"])
    assert job["state"] == "done" and job["result"]["model"] == "tiny"
    assert next(m for m in c.get("/api/transcription", headers=AUTH).json()["models"]
                if m["name"] == "tiny")["installed"]  # fmt: skip
    assert c.post("/api/transcription/models/medium", headers=AUTH).status_code == 404


def test_transcribe_session(app: tuple[TestClient, AppContext], tmp_path: Path) -> None:
    c, ctx = app
    root = tmp_path / "campaign"
    campaign_cfg.save(campaign_cfg.CampaignConfig(players=[campaign_cfg.Player("Condorello")]),
                      root)  # fmt: skip
    sid = c.post("/api/sessions", json={}, headers=AUTH).json()["session_id"]
    url = f"/api/sessions/{sid}/transcript"
    r = c.post(url, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "recording_missing"
    assert c.get(url, headers=AUTH).status_code == 404
    assert c.post("/api/sessions/nope/transcript", headers=AUTH).status_code == 404

    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/api/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    st = c.get(url, headers=AUTH).json()
    assert [t["done"] for t in st["tracks"]] == [False] * 3 and st["summary"] is None
    assert c.get(f"{url}/1", headers=AUTH).json()["error"]["code"] == "transcript_missing"

    r = c.post(url, headers=AUTH)
    assert r.status_code == 202
    job = wait(c, r.json()["id"])
    assert job["state"] == "done" and job["result"]["tracks"] == 3
    fake = ctx.transcriber
    assert isinstance(fake, FakeTranscriber) and fake.prepared[0].initial_prompt == (
        "A game of Baldur's Gate 3 among friends, with Condorello."
    )
    st = c.get(url, headers=AUTH).json()
    assert all(t["done"] for t in st["tracks"]) and st["summary"]["model"] == "large-v3-turbo"
    seg = c.get(f"{url}/2", headers=AUTH).json()
    assert seg["track"]["number"] == 2 and seg["segments"][0]["text"] == "2-calcalaida 0"
    assert c.get(f"{url}/9", headers=AUTH).json()["error"]["code"] == "track_not_found"
    assert c.get(f"/api/sessions/{sid}", headers=AUTH).json()["stages"]["transcript"]

    r = c.post(url, params={"redo": "true"}, headers=AUTH)
    wait(c, r.json()["id"])
    assert len(fake.calls) == 6


def test_one_at_a_time(app: tuple[TestClient, AppContext], tmp_path: Path) -> None:
    import threading

    c, ctx = app
    sid = c.post("/api/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/api/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    gate = threading.Event()
    blocker = Job("transcript", lambda report, token: gate.wait(10))
    ctx.jobs.add(blocker)
    try:
        r = c.post(f"/api/sessions/{sid}/transcript", headers=AUTH)
        assert r.status_code == 409 and r.json()["error"]["code"] == "transcription_running"
        r = c.post("/api/transcription/models/small", headers=AUTH)
        assert r.status_code == 409
    finally:
        gate.set()
        blocker.wait(10)


def test_bad_campaign_toml_still_transcribes(app: tuple[TestClient, AppContext],
                                             tmp_path: Path) -> None:  # fmt: skip
    c, _ = app
    sid = c.post("/api/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/api/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    (tmp_path / "campaign" / "campaign.toml").write_text("players = 3", encoding="utf-8")
    job = wait(c, c.post(f"/api/sessions/{sid}/transcript", headers=AUTH).json()["id"])
    assert job["state"] == "done"


def test_default_transcriber(tmp_path: Path) -> None:
    from bg3chronicles.transcribe import WhisperTranscriber

    _, ctx = make(tmp_path)
    assert isinstance(ctx.transcriber, WhisperTranscriber) and ctx.transcriber is ctx.transcriber


def test_engine_status_enable_remove(
    app: tuple[TestClient, AppContext], monkeypatch: pytest.MonkeyPatch
) -> None:
    from bg3chronicles.api.routers import transcription as tx
    from bg3chronicles.transcribe import runtime

    c, ctx = app
    s = c.get("/api/transcription", headers=AUTH).json()
    assert s["engine"]["ready"] and not s["engine"]["installed"]  # dev environment
    assert s["engine"]["size"] == runtime.size() and not s["engine"]["restart_needed"]

    state = {"ready": False}
    monkeypatch.setattr(tx.runtime, "ready", lambda root=None: state["ready"])
    s = c.get("/api/transcription", headers=AUTH).json()
    assert not s["engine"]["ready"] and s["gpus"] == 0

    got: list[tuple[object, ...]] = []

    def enable(root: object, model: str, device: str, report: object, token: object,
               gpus: object = None) -> dict[str, object]:  # fmt: skip
        got.append((root, model, device))
        state["ready"] = True
        return {"engine": "v", "cuda": False, "model": model}

    monkeypatch.setattr(tx.runtime, "enable", enable)
    r = c.post("/api/transcription/engine", headers=AUTH)
    assert r.status_code == 202
    job = wait(c, r.json()["id"])
    assert job["state"] == "done" and job["result"]["model"] == "large-v3-turbo"
    assert got == [(ctx.data_root, "large-v3-turbo", "auto")]
    assert c.get("/api/transcription", headers=AUTH).json()["engine"]["ready"]

    def remove(root: object) -> bool:
        runtime._write_pending(Path(str(root)), ["engine"])
        return False

    ctx.data_root.mkdir(parents=True, exist_ok=True)  # type: ignore[union-attr]
    monkeypatch.setattr(tx.runtime, "remove", remove)
    s = c.delete("/api/transcription/engine", headers=AUTH).json()
    assert s["engine"]["restart_needed"]
    assert isinstance(ctx.transcriber, FakeTranscriber)  # only a real model is unloaded


def test_unload_drops_whisper(tmp_path: Path) -> None:
    from bg3chronicles.transcribe import WhisperTranscriber

    _, ctx = make(tmp_path)
    first = ctx.transcriber
    assert isinstance(first, WhisperTranscriber)
    ctx.unload()
    assert ctx.transcriber is not first


def test_engine_busy_and_missing(
    app: tuple[TestClient, AppContext], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    from bg3chronicles.api.routers import sessions as sess

    c, ctx = app
    sid = c.post("/api/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/api/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    monkeypatch.setattr(sess.runtime, "ready", lambda root=None: False)
    r = c.post(f"/api/sessions/{sid}/transcript", headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "engine_missing"

    gate = threading.Event()
    blocker = Job("engine", lambda report, token: gate.wait(10))
    ctx.jobs.add(blocker)
    try:
        for method in (c.post, c.delete):
            r = method("/api/transcription/engine", headers=AUTH)
            assert r.status_code == 409 and r.json()["error"]["code"] == "transcription_running"
    finally:
        gate.set()
        blocker.wait(10)


def test_merged_transcript(app: tuple[TestClient, AppContext], tmp_path: Path) -> None:
    c, _ = app
    sid = c.post("/api/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/api/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    url = f"/api/sessions/{sid}/transcript/merged"
    r = c.get(url, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "merged_missing"
    wait(c, c.post(f"/api/sessions/{sid}/transcript", headers=AUTH).json()["id"])
    m = c.get(url, headers=AUTH).json()
    assert m["lines"][0]["id"] == "L0001" and m["dropped"] == []
    assert len(m["lines"]) == sum(1 for _ in m["lines"])
    # assigning a player rewrites the merged file with the name
    cfg = campaign_cfg.CampaignConfig(players=[campaign_cfg.Player("Cala")])
    campaign_cfg.save(cfg, tmp_path / "campaign")
    r = c.patch(f"/api/sessions/{sid}/recording", json={"tracks": {"2": "Cala"}}, headers=AUTH)
    assert r.status_code == 200, r.text
    m = c.get(url, headers=AUTH).json()
    assert {ln["player"] for ln in m["lines"] if ln["track"] == 2} == {"Cala"}
    (tmp_path / "campaign" / "sessions" / sid / "transcript" / "transcript.json").unlink()
    assert c.get(url, headers=AUTH).status_code == 200  # rebuilt on demand
    assert c.get("/api/sessions/nope/transcript/merged", headers=AUTH).status_code == 404


def test_timeline(app: tuple[TestClient, AppContext], tmp_path: Path) -> None:
    c, _ = app
    sid = c.post("/api/sessions", json={}, headers=AUTH).json()["session_id"]
    url = f"/api/sessions/{sid}/timeline"
    r = c.get(url, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "recording_missing"
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/api/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    data = c.get(url, headers=AUTH).json()
    assert data["transcript"] is False and data["events"] == []
    wait(c, c.post(f"/api/sessions/{sid}/transcript", headers=AUTH).json()["id"])
    data = c.get(url, headers=AUTH).json()
    assert data["events"][0]["source"] == {"transcript": "L0001"}
    assert (tmp_path / "campaign" / "sessions" / sid / "timeline.json").is_file()


def test_campaign_glossary(app: tuple[TestClient, AppContext]) -> None:
    c, _ = app
    v = c.get("/api/campaign/config", headers=AUTH).json()
    assert v["glossary"]["terms"] == [] and v["glossary"]["prompt"] is None
    body = {"name": "x", "players": [{"nickname": "Fede", "discord": ""}],
            "glossary": ["Ketheric"], "glossary_exclude": ["Fede"]}  # fmt: skip
    v = c.put("/api/campaign/config", json=body, headers=AUTH).json()
    assert v["settings"]["glossary"] == ["Ketheric"]
    assert (
        v["glossary"]["prompt"].endswith("with Ketheric.") and v["glossary"]["terms"][0]["excluded"]
    )
    r = c.put("/api/campaign/config", json={**body, "glossary": ["x" * 81]}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "glossary_term_too_long"

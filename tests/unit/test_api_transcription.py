"""Transcription API (M2-03): settings, models, session transcripts as jobs."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles.api.context import AppContext
from bg3chronicles.jobs import CancelToken, Job
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.transcribe import models
from bg3chronicles.transcribe.engine import Options, Result, SecondsFn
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
    sid = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    url = f"/c/sessions/{sid}/transcript"
    r = c.post(url, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "recording_missing"
    assert c.get(url, headers=AUTH).status_code == 404
    assert c.post("/c/sessions/nope/transcript", headers=AUTH).status_code == 404

    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/c/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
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
    assert c.get(f"/c/sessions/{sid}", headers=AUTH).json()["stages"]["transcript"]

    r = c.post(url, params={"redo": "true"}, headers=AUTH)
    wait(c, r.json()["id"])
    assert len(fake.calls) == 6


def test_one_at_a_time(app: tuple[TestClient, AppContext], tmp_path: Path) -> None:
    import threading

    c, ctx = app
    sid = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/c/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    gate = threading.Event()
    blocker = Job("transcript", lambda report, token: gate.wait(10))
    ctx.jobs.add(blocker)
    try:
        r = c.post(f"/c/sessions/{sid}/transcript", headers=AUTH)
        assert r.status_code == 409 and r.json()["error"]["code"] == "transcription_running"
        r = c.post("/api/transcription/models/small", headers=AUTH)
        assert r.status_code == 409
    finally:
        gate.set()
        blocker.wait(10)


def test_cancel_and_resume(app: tuple[TestClient, AppContext], tmp_path: Path) -> None:
    """M3-18: the status names the running job (the card finds it again after leaving the page);
    cancelled in the second track, the first stays done and the next run does only the rest."""
    import threading
    import time

    c, ctx = app
    started = threading.Event()

    class Stuck(FakeTranscriber):
        def transcribe(self, audio: Path, options: Options, done: SecondsFn,
                       cancel: CancelToken) -> Result:  # fmt: skip
            if len(self.calls) == 1:  # the second track waits for the cancel
                self.calls.append(audio.name)
                started.set()
                while True:
                    cancel.check()
                    time.sleep(0.01)
            return super().transcribe(audio, options, done, cancel)

    ctx.transcriber = fake = Stuck()
    sid = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/c/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    other = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    url = f"/c/sessions/{sid}/transcript"
    assert c.get(url, headers=AUTH).json()["job"] is None

    job_id = c.post(url, headers=AUTH).json()["id"]
    assert started.wait(10)
    assert c.get(url, headers=AUTH).json()["job"] == job_id
    other_zip = build_craig_zip(tmp_path / "other.zip", extra={"other.txt": b"x"}).read_bytes()
    r = c.post(f"/c/sessions/{other}/recording", content=other_zip, headers=AUTH)
    assert wait(c, r.json()["id"])["state"] == "done"
    assert c.get(f"/c/sessions/{other}/transcript", headers=AUTH).json()["job"] is None  # mine

    c.post(f"/api/jobs/{job_id}/cancel", headers=AUTH)
    assert wait(c, job_id)["state"] == "cancelled"
    st = c.get(url, headers=AUTH).json()
    assert st["job"] is None and [t["done"] for t in st["tracks"]] == [True, False, False]

    ctx.transcriber = again = FakeTranscriber()
    assert wait(c, c.post(url, headers=AUTH).json()["id"])["state"] == "done"
    assert len(again.calls) == 2 and fake.calls[0] not in again.calls  # the first is not redone
    assert all(t["done"] for t in c.get(url, headers=AUTH).json()["tracks"])


def test_bad_campaign_toml_still_transcribes(app: tuple[TestClient, AppContext],
                                             tmp_path: Path) -> None:  # fmt: skip
    c, _ = app
    sid = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/c/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    (tmp_path / "campaign" / "campaign.toml").write_text("players = 3", encoding="utf-8")
    job = wait(c, c.post(f"/c/sessions/{sid}/transcript", headers=AUTH).json()["id"])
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
    sid = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/c/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    monkeypatch.setattr(sess.runtime, "ready", lambda root=None: False)
    r = c.post(f"/c/sessions/{sid}/transcript", headers=AUTH)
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
    sid = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/c/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    url = f"/c/sessions/{sid}/transcript/merged"
    r = c.get(url, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "merged_missing"
    wait(c, c.post(f"/c/sessions/{sid}/transcript", headers=AUTH).json()["id"])
    m = c.get(url, headers=AUTH).json()
    assert m["lines"][0]["id"] == "L0001" and m["dropped"] == []
    assert len(m["lines"]) == sum(1 for _ in m["lines"])
    # assigning a player rewrites the merged file with the name
    cfg = campaign_cfg.CampaignConfig(players=[campaign_cfg.Player("Cala")])
    campaign_cfg.save(cfg, tmp_path / "campaign")
    r = c.patch(f"/c/sessions/{sid}/recording", json={"tracks": {"2": "Cala"}}, headers=AUTH)
    assert r.status_code == 200, r.text
    m = c.get(url, headers=AUTH).json()
    assert {ln["player"] for ln in m["lines"] if ln["track"] == 2} == {"Cala"}
    (tmp_path / "campaign" / "sessions" / sid / "transcript" / "transcript.json").unlink()
    assert c.get(url, headers=AUTH).status_code == 200  # rebuilt on demand
    assert c.get("/c/sessions/nope/transcript/merged", headers=AUTH).status_code == 404


def test_timeline(app: tuple[TestClient, AppContext], tmp_path: Path) -> None:
    c, _ = app
    sid = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    url = f"/c/sessions/{sid}/timeline"
    r = c.get(url, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "recording_missing"
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"/c/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    data = c.get(url, headers=AUTH).json()
    assert data["transcript"] is False and data["events"] == []
    wait(c, c.post(f"/c/sessions/{sid}/transcript", headers=AUTH).json()["id"])
    data = c.get(url, headers=AUTH).json()
    assert data["events"][0]["source"] == {"transcript": "L0001"}
    assert (tmp_path / "campaign" / "sessions" / sid / "timeline.json").is_file()


def test_campaign_glossary(app: tuple[TestClient, AppContext]) -> None:
    c, _ = app
    v = c.get("/c/config", headers=AUTH).json()
    assert v["glossary"]["terms"] == [] and v["glossary"]["prompt"] is None
    body = {"name": "x", "players": [{"nickname": "Fede", "discord": ""}],
            "glossary": ["Ketheric"], "glossary_exclude": ["Fede"]}  # fmt: skip
    v = c.put("/c/config", json=body, headers=AUTH).json()
    assert v["settings"]["glossary"] == ["Ketheric"]
    assert (
        v["glossary"]["prompt"].endswith("with Ketheric.") and v["glossary"]["terms"][0]["excluded"]
    )
    r = c.put("/c/config", json={**body, "glossary": ["x" * 81]}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "glossary_term_too_long"


def test_corrections_and_audio(
    app: tuple[TestClient, AppContext], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bg3chronicles.api.routers import media

    c, ctx = app
    sid = c.post("/c/sessions", json={}, headers=AUTH).json()["session_id"]
    base = f"/c/sessions/{sid}"
    r = c.get(f"{base}/recording/1/audio", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "recording_missing"
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"{base}/recording", content=zip_body, headers=AUTH).json()["id"])
    r = c.get(f"{base}/transcript/occurrences", params={"find": "x"}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "merged_missing"
    wait(c, c.post(f"{base}/transcript", headers=AUTH).json()["id"])

    assert c.get(f"{base}/transcript/corrections", headers=AUTH).json() == {
        "schema_version": 1, "replacements": [], "edits": {}}  # fmt: skip
    r = c.get(f"{base}/transcript/occurrences", params={"find": "NABARB"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["count"] >= 1
    r = c.post(f"{base}/transcript/replacements", json={"find": "nabarb", "replace": "Nab"},
               headers=AUTH)  # fmt: skip
    assert r.status_code == 200, r.text
    first = r.json()["lines"][0]
    assert first["text"] == "1-Nab 0" and first["original"] == "1-nabarb 0"
    assert r.json()["corrections"] == {"replacements": 1, "edits": 0, "stale": []}
    r = c.put(f"{base}/transcript/lines/L0001", json={"text": "Ciao"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["lines"][0]["text"] == "Ciao"
    edits = c.get(f"{base}/transcript/corrections", headers=AUTH).json()["edits"]
    assert edits["L0001"]["from"] == "1-nabarb 0" and edits["L0001"]["text"] == "Ciao"
    r = c.put(f"{base}/transcript/lines/L9999", json={"text": "x"}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "line_not_found"
    r = c.delete(f"{base}/transcript/replacements/0", headers=AUTH)
    assert r.status_code == 200 and r.json()["corrections"]["replacements"] == 0
    r = c.delete(f"{base}/transcript/replacements/0", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "correction_not_found"
    r = c.post(f"{base}/transcript/replacements", json={"find": " ", "replace": "x"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "correction_empty"
    m = c.get(f"{base}/transcript/merged", headers=AUTH).json()
    assert m["lines"][0]["text"] == "Ciao"
    # the timeline reads the corrected text
    events = c.get(f"/c/sessions/{sid}/timeline", headers=AUTH).json()["events"]
    assert any(e["kind"] == "line" and "Ciao" in str(e) for e in events)

    # audio: a signed address, Range requests, ADTS served as MP4
    assert c.get(f"{base}/recording/9/audio", headers=AUTH).status_code == 404
    url = c.get(f"{base}/recording/2/audio", headers=AUTH).json()["url"]
    r = c.get(url, headers={"Range": "bytes=0-15"})
    assert r.status_code == 206 and r.headers["content-type"] == "audio/mp4"
    assert r.content[4:8] == b"ftyp"
    copy = tmp_path / "campaign" / "sessions" / sid / "recording" / "playback" / "2-calcalaida.m4a"
    assert copy.is_file()
    assert c.get(url.replace("sig=", "sig=0")).status_code == 401
    assert c.get(url.replace("/tracks/2", "/tracks/3")).status_code == 401  # signed for track 2
    cid = ctx.config.campaigns[0].id
    assert f"/media/campaigns/{cid}/sessions/{sid}/tracks/2?" in url
    late, _ = media.signed_url(ctx.token, cid, sid, 2, now=0)
    assert c.get(late).status_code == 401
    gone, _ = media.signed_url(ctx.token, cid, sid, 9)
    assert c.get(gone).status_code == 404
    nobody, _ = media.signed_url(ctx.token, cid, "nope", 1)
    assert c.get(nobody).status_code == 404
    elsewhere, _ = media.signed_url(ctx.token, "00000000", sid, 2)  # not in the library
    assert c.get(elsewhere).status_code == 404
    moved = url.replace(f"/campaigns/{cid}/", "/campaigns/00000000/")  # signed for this one
    assert c.get(moved).status_code == 401
    # a track that cannot be rewritten is served as it is
    track = tmp_path / "campaign" / "sessions" / sid / "recording" / "tracks" / "1-nabarb.aac"
    track.write_bytes(b"not adts")
    url1 = c.get(f"{base}/recording/1/audio", headers=AUTH).json()["url"]
    r = c.get(url1)
    assert r.status_code == 200 and r.content == b"not adts"
    assert r.headers["content-type"] == "audio/aac"
    track.unlink()
    assert c.get(url1).status_code == 404


def test_playable(tmp_path: Path) -> None:
    from bg3chronicles.api.routers import media
    from tests.synth.craig import adts

    flac = tmp_path / "tracks" / "1-a.flac"
    flac.parent.mkdir()
    flac.write_bytes(b"fLaC")
    assert media.playable(flac) == flac
    aac = tmp_path / "tracks" / "2-b.aac"
    aac.write_bytes(adts(1))
    copy = media.playable(aac)
    assert copy == tmp_path / "playback" / "2-b.m4a" and copy.is_file()
    before = copy.stat().st_mtime_ns
    assert media.playable(aac) == copy and copy.stat().st_mtime_ns == before  # made once


def test_job_stays_in_its_campaign(app: tuple[TestClient, AppContext], tmp_path: Path) -> None:
    """M3-06 acceptance: a transcription started in campaign A goes on while B is open, and its
    result ends up in A. The shared list of jobs names A and the session."""
    import threading

    c, ctx = app
    assert ctx.config.current is not None
    a_id = ctx.config.current.id
    a = f"/api/campaigns/{a_id}"
    gate, started = threading.Event(), threading.Event()

    class Slow(FakeTranscriber):
        def transcribe(self, audio: Path, options: Options, done: SecondsFn,
                       cancel: CancelToken) -> Result:  # fmt: skip
            started.set()
            assert gate.wait(10)
            return super().transcribe(audio, options, done, cancel)

    ctx.transcriber = Slow()
    sid = c.post(f"{a}/sessions", json={}, headers=AUTH).json()["session_id"]
    zip_body = build_craig_zip(tmp_path / "rec.zip").read_bytes()
    wait(c, c.post(f"{a}/sessions/{sid}/recording", content=zip_body, headers=AUTH).json()["id"])
    job_id = c.post(f"{a}/sessions/{sid}/transcript", headers=AUTH).json()["id"]
    assert started.wait(10)
    try:
        lib = c.post("/api/library", json={"root": str(tmp_path / "B")}, headers=AUTH).json()
        b_id = lib["current"]
        assert b_id != a_id and ctx.campaign is not None and ctx.campaign.root == tmp_path / "B"
        b = f"/api/campaigns/{b_id}"
        # B has a session with the same id: the job is not B's
        assert c.post(f"{b}/sessions", json={}, headers=AUTH).json()["session_id"] == sid
        view = next(j for j in c.get("/api/jobs", headers=AUTH).json() if j["id"] == job_id)
        assert (view["campaign"], view["session"], view["state"]) == (a_id, sid, "running")
        # A is still reachable by its id while B is open
        assert c.get(f"{a}/sessions/{sid}/transcript", headers=AUTH).json()["job"] == job_id
    finally:
        gate.set()
    assert wait(c, job_id)["state"] == "done"
    assert all(t["done"] for t in c.get(f"{a}/sessions/{sid}/transcript", headers=AUTH).json()
               ["tracks"])  # fmt: skip
    assert not c.get(f"{b}/sessions/{sid}", headers=AUTH).json()["stages"]["transcript"]
    assert not (tmp_path / "B" / "sessions" / sid / "recording").exists()

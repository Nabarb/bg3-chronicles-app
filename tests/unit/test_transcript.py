"""Session transcripts (M2-03): one file per track, resume, summary, SRT."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.sessions import recording as R
from bg3chronicles.sessions import transcript as T
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.transcribe.engine import Options
from tests.synth.craig import build_craig_zip
from tests.synth.transcriber import FakeTranscriber


@pytest.fixture
def session(tmp_path: Path) -> tuple[SessionStore, str]:
    store = SessionStore(SnapshotStore.open(tmp_path / "campaign"))
    sid = store.create()["session_id"]
    R.import_recording(store, sid, build_craig_zip(tmp_path / "rec.zip"))
    return store, sid


def test_transcribe_all(session: tuple[SessionStore, str]) -> None:
    store, sid = session
    fake = FakeTranscriber(warnings=["slow"])
    events: list[tuple[str, int, int]] = []
    out = T.transcribe_session(store, sid, fake, Options(model="small", language="it"),
                               progress=lambda *e: events.append(e))  # fmt: skip
    assert fake.calls == ["1-nabarb.aac", "2-calcalaida.aac", "3-elven91.aac"]
    assert out["tracks"] == 3 and out["model"] == "small" and out["languages"] == ["it"]
    assert out["warnings"] == ["slow"] and out["devices"] == ["cpu"]
    assert store.get(sid)["stages"]["transcript"]
    phases = [e for e in events if e[0] == "transcribe"]
    assert phases[0] == ("transcribe", 0, 12) and phases[-1] == ("transcribe", 12, 12)
    assert all(a[1] <= b[1] for a, b in itertools.pairwise(phases))

    folder = T.transcript_path(store, sid)
    assert sorted(p.name for p in folder.iterdir()) == [
        "1-nabarb.json", "1-nabarb.srt", "2-calcalaida.json", "2-calcalaida.srt",
        "3-elven91.json", "3-elven91.srt", "merged.txt", "transcript.json",
    ]  # fmt: skip
    data = json.loads((folder / "1-nabarb.json").read_text("utf-8"))
    assert data["schema_version"] == 1 and data["model"] == "small"
    assert data["track"] == {"number": 1, "file": "tracks/1-nabarb.aac", "username": "nabarb#0",
                             "player": None}  # fmt: skip
    assert data["segments"][0] == {"start": 0.0, "end": 0.9, "text": "1-nabarb 0",
                                   "confidence": 0.9, "no_speech": 0.01}  # fmt: skip
    assert (
        (folder / "1-nabarb.srt")
        .read_text("utf-8")
        .startswith("1\n00:00:00,000 --> 00:00:00,900\n1-nabarb 0\n\n2\n00:00:01,000")
    )
    st = T.status(store, sid)
    assert [(t["number"], t["done"], t["model"]) for t in st["tracks"]] == [
        (1, True, "small"),
        (2, True, "small"),
        (3, True, "small"),
    ]
    assert st["summary"]["tracks"] == 3

    # done tracks are kept; a new model or redo transcribes again
    fake2 = FakeTranscriber()
    T.transcribe_session(store, sid, fake2, Options(model="small"))
    assert fake2.calls == []
    T.transcribe_session(store, sid, fake2, Options(model="large-v3-turbo"))
    assert len(fake2.calls) == 3
    T.transcribe_session(store, sid, fake2, Options(model="large-v3-turbo"), redo=True)
    assert len(fake2.calls) == 6


def test_resume_after_failure_and_cancel(session: tuple[SessionStore, str]) -> None:
    store, sid = session
    with pytest.raises(RuntimeError, match="boom"):
        T.transcribe_session(store, sid, FakeTranscriber(fail_on="2-"), Options())
    assert store.get(sid)["transcript"] is None
    assert [t["done"] for t in T.status(store, sid)["tracks"]] == [True, False, False]
    token = CancelToken()

    def stop(phase: str, done: int, total: int) -> None:
        if phase == "transcribe" and done >= 9:  # inside track 3
            token.cancel()

    with pytest.raises(Cancelled):
        T.transcribe_session(store, sid, FakeTranscriber(), Options(), progress=stop, cancel=token)
    fake = FakeTranscriber(cuda_failed=True)
    out = T.transcribe_session(store, sid, fake, Options())
    assert fake.calls == ["3-elven91.aac"] and out["warnings"] == ["cuda_failed"]


def test_needs_a_recording(tmp_path: Path) -> None:
    store = SessionStore(SnapshotStore.open(tmp_path / "c"))
    sid = store.create()["session_id"]
    with pytest.raises(SessionError, match="recording_missing"):
        T.status(store, sid)
    with pytest.raises(SessionError, match="recording_missing"):
        T.transcribe_session(store, sid, FakeTranscriber(), Options())


def test_new_recording_clears_the_transcript(session: tuple[SessionStore, str],
                                             tmp_path: Path) -> None:  # fmt: skip
    from tests.synth.craig import adts

    store, sid = session
    T.transcribe_session(store, sid, FakeTranscriber(), Options())
    other = build_craig_zip(tmp_path / "other.zip", {"1-nabarb.aac": adts(2)})
    R.import_recording(store, sid, other, replace=True)
    assert store.get(sid)["transcript"] is None
    assert [t["done"] for t in T.status(store, sid)["tracks"]] == [False]


def test_job(session: tuple[SessionStore, str]) -> None:
    store, sid = session
    job = T.transcribe_job(store, sid, FakeTranscriber(), Options()).run()
    assert job.state == "done" and job.kind == "transcript" and job.result
    assert job.result["tracks"] == 3


def test_srt_hours() -> None:
    assert T.srt([{"start": 3725.5, "end": 3726.25, "text": "x"}]) == (
        "1\n01:02:05,500 --> 01:02:06,250\nx\n"
    )


def test_options_for() -> None:
    from bg3chronicles.campaign import CampaignConfig, Character, Player
    from bg3chronicles.config import Config

    chars = [Character("t1", "Condorello"), Character("t2", "Fede")]
    camp = CampaignConfig(players=[Player("Fede"), Player(" ")], characters=chars)
    o = T.options_for(Config(transcription_model="small", transcription_device="cpu",
                             audio_language="it"), camp)  # fmt: skip
    assert (o.model, o.device, o.language) == ("small", "cpu", "it")
    assert o.initial_prompt == "Una partita a Baldur's Gate 3 tra amici, con Fede, Condorello."
    o = T.options_for(Config(transcription_model="medium", transcription_device="cuda"), None)
    assert (o.model, o.device, o.language, o.initial_prompt) == ("large-v3-turbo", "cuda", None,
                                                                 None)  # fmt: skip
    assert T.options_for(Config(), CampaignConfig()).device == "auto"
    assert T.options_for(Config(), CampaignConfig()).initial_prompt is None

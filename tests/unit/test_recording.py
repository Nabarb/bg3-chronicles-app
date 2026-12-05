"""Recording of a session (M2-02): Craig tracks copied into the session folder."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bg3chronicles.audio.craig import CraigZipError
from bg3chronicles.campaign import Player
from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.sessions import recording as R
from bg3chronicles.snapshots import SnapshotStore
from tests.synth.craig import START, adts, build_craig_zip

PLAYERS = [Player("nabarb", "Nabarb#0"), Player("Calcalaida", ""), Player("Condorello", "elven91")]


@pytest.fixture
def store(tmp_path: Path) -> SessionStore:
    return SessionStore.open(SnapshotStore.open(tmp_path / "campaign"))


@pytest.fixture
def craig_zip(tmp_path: Path) -> Path:
    return build_craig_zip(tmp_path / "in" / "craig.zip")


def test_import(store: SessionStore, craig_zip: Path) -> None:
    s = store.create(number=4, played_on="2026-12-03")
    sid = s["session_id"]
    before = craig_zip.read_bytes()
    events: list[tuple[str, int, int]] = []
    rec = R.import_recording(store, sid, craig_zip, players=PLAYERS,
                             progress=lambda *e: events.append(e))  # fmt: skip
    assert craig_zip.read_bytes() == before
    assert rec["schema_version"] == 1 and rec["start_time"] == START
    assert rec["source"]["file"] == "craig.zip" and rec["source"]["size"] == len(before)
    assert rec["recording_id"] == "SynthRec01" and rec["guild"] == "Test Guild"
    assert [(t["number"], t["file"], t["duration_s"], t["player"]) for t in rec["tracks"]] == [
        (1, "tracks/1-nabarb.aac", 3.01, "nabarb"),
        (2, "tracks/2-calcalaida.aac", 4.99, "Calcalaida"),  # no Discord name: by nickname
        (3, "tracks/3-elven91.aac", 4.01, "Condorello"),
    ]
    folder = R.recording_path(store, sid)
    assert sorted(p.name for p in folder.iterdir()) == ["info.txt", "recording.json", "tracks"]
    assert (folder / "tracks" / "2-calcalaida.aac").read_bytes() == adts(5)
    assert R.read(store, sid) == rec
    assert json.loads((folder / "recording.json").read_text("utf-8")) == rec
    session = store.get(sid)
    assert session["recording"] == {"sha256": rec["source"]["sha256"], "start_time": START,
                                    "tracks": 3, "assigned": 3, "duration_s": 4.99}  # fmt: skip
    assert session["stages"]["recording"] is True
    assert store.sessions()[0]["recording"]["tracks"] == 3
    phases = {p for p, _, _ in events}
    assert {"zip_hash", "tracks", "done"} <= phases
    assert not list(store.path(sid).glob(".importing-*"))


def test_exists_replace_and_other_session(store: SessionStore, craig_zip: Path,
                                          tmp_path: Path) -> None:  # fmt: skip
    a = store.create(number=1, played_on="2026-12-01")["session_id"]
    b = store.create(number=2, played_on="2026-12-02")["session_id"]
    assert R.read(store, a) is None
    R.import_recording(store, a, craig_zip)
    with pytest.raises(SessionError) as err:
        R.import_recording(store, a, craig_zip)
    assert err.value.code == "recording_exists"
    with pytest.raises(SessionError) as err:
        R.import_recording(store, b, craig_zip)
    assert err.value.code == "recording_in_other_session" and err.value.params == {"id": a}
    other = build_craig_zip(tmp_path / "other.zip", {"1-solo.flac": b"fLaC"})
    rec = R.import_recording(store, a, other, replace=True)
    assert [t["file"] for t in rec["tracks"]] == ["tracks/1-solo.flac"]
    assert rec["tracks"][0]["duration_s"] is None
    names = sorted(p.name for p in (R.recording_path(store, a) / "tracks").iterdir())
    assert names == ["1-solo.flac"]
    assert not [p for p in store.path(a).iterdir() if p.name.startswith(".")]
    assert store.get(a)["recording"]["duration_s"] is None


def test_errors_leave_nothing(store: SessionStore, tmp_path: Path, craig_zip: Path) -> None:
    sid = store.create()["session_id"]
    (tmp_path / "bad.zip").write_bytes(b"x")
    with pytest.raises(CraigZipError):
        R.import_recording(store, sid, tmp_path / "bad.zip")
    token = CancelToken()

    def cancel_on_extract(phase: str, done: int, total: int) -> None:
        if phase == "tracks" and done > 0:
            token.cancel()

    with pytest.raises(Cancelled):
        R.import_recording(store, sid, craig_zip, progress=cancel_on_extract, cancel=token)
    assert sorted(p.name for p in store.path(sid).iterdir()) == ["session.json"]
    assert store.get(sid)["recording"] is None
    with pytest.raises(SessionError, match="session_not_found"):
        R.import_recording(store, "nope", craig_zip)


def test_job_deletes_the_upload(store: SessionStore, craig_zip: Path) -> None:
    sid = store.create()["session_id"]
    job = R.import_job(store, sid, craig_zip, delete_zip=True, players=PLAYERS).start()
    assert job.wait(30) and job.state == "done"
    assert job.result is not None and len(job.result["tracks"]) == 3
    assert not craig_zip.exists()


def test_assign_and_remember(store: SessionStore, craig_zip: Path) -> None:
    sid = store.create()["session_id"]
    with pytest.raises(SessionError, match="recording_missing"):
        R.assign(store, sid, {1: "nabarb"}, PLAYERS)
    R.import_recording(store, sid, craig_zip, players=PLAYERS)
    rec = R.assign(store, sid, {2: "Calcalaida", 3: None}, PLAYERS)
    assert [t["player"] for t in rec["tracks"]] == ["nabarb", "Calcalaida", None]
    assert store.get(sid)["recording"]["assigned"] == 2
    with pytest.raises(SessionError) as err:
        R.assign(store, sid, {9: "nabarb"}, PLAYERS)
    assert err.value.code == "track_not_found" and err.value.params == {"number": 9}
    with pytest.raises(SessionError) as err:
        R.assign(store, sid, {1: "Ghost"}, PLAYERS)
    assert err.value.code == "player_not_found"
    updated = R.remember_discord(PLAYERS, rec)
    assert [(p.nickname, p.discord) for p in updated] == [
        ("nabarb", "Nabarb#0"),  # same name already: kept as typed
        ("Calcalaida", "calcalaida"),
        ("Condorello", "elven91"),  # no track assigned now: unchanged
    ]

"""Session timeline (M2-07): transcript lines, saves and estimated dialog times."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.sessions import recording as R
from bg3chronicles.sessions import timeline as TL
from bg3chronicles.sessions import transcript as T
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.transcribe.engine import Options
from tests.synth.craig import build_craig_zip
from tests.synth.transcriber import FakeTranscriber
from tests.unit.test_sessions import add_snapshot

# the synthetic Craig recording starts at 2026-12-03T21:25:07.542Z
AFTER_SAVE = "2026-12-03T21:30:07.542Z"  # 300 s into the recording
DIALOGS: list[Any] = [
    {"file": "Old", "day": 1, "t": 900, "rolls": []},  # before the "before" save
    {"file": "CAMP_Halsin", "day": 2, "t": 1800, "speaker": "Halsin", "place": "Camp",
     "rolls": [{"who": "Nab", "skill": "Persuasion", "ability": "CHA", "success": True}]},
    {"file": "Unnamed", "day": 2, "t": 2000, "rolls": [], "speaker": ""},
    {"file": "Later", "day": 2, "t": 2100},  # after the save: not this session
    {"file": "NoTime", "t": None},
    {"file": "BoolTime", "t": True},
    "junk",
]  # fmt: skip


def snapshots(root: Path, *, before: bool = True, after_game: int | None = 2000) -> SnapshotStore:
    snaps = SnapshotStore.open(root)
    if before:
        add_snapshot(snaps, "s03", "2026-11-26T23:57:24Z", label="Sessione 03", game_time=1000)
    add_snapshot(snaps, "s04", AFTER_SAVE, label="Sessione 04", game_time=after_game)
    state = snaps.path("s04") / "state.json"
    state.write_text(json.dumps({"game_time_s": after_game, "dialogs": DIALOGS}), "utf-8")
    return snaps


def session(tmp_path: Path, **kwargs: Any) -> tuple[SessionStore, str]:
    store = SessionStore(snapshots(tmp_path / "campaign", **kwargs))
    sid = store.create()["session_id"]
    R.import_recording(store, sid, build_craig_zip(tmp_path / "rec.zip"))
    return store, sid


def kinds(data: dict[str, Any]) -> list[tuple[str, float]]:
    return [(e["kind"], e["offset_s"]) for e in data["events"]]


def test_needs_a_recording(tmp_path: Path) -> None:
    store = SessionStore(snapshots(tmp_path / "c"))
    sid = store.create()["session_id"]
    with pytest.raises(SessionError, match="recording_missing"):
        TL.build(store, sid)


def test_saves_and_dialogs_before_the_transcript(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    data = TL.build(store, sid)
    assert data["schema_version"] == 1 and data["transcript"] is False
    assert data["recording"]["start_time"] == "2026-12-03T21:25:07.542Z"
    assert data["anchor"] == {"snapshot": "s04", "offset_s": 300.0, "game_time_s": 2000}
    assert kinds(data) == [("save", -595663.542), ("dialog", 100.0), ("save", 300.0),
                           ("dialog", 300.0)]  # fmt: skip
    before, halsin, after, unnamed = data["events"]
    assert before["role"] == "before" and before["label"] == "Sessione 03"
    assert before["at"] == "2026-11-26T23:57:24.000Z" and before["game_time_s"] == 1000
    assert after["role"] == "after" and after["at"] == "2026-12-03T21:30:07.542Z"
    assert halsin == {
        "kind": "dialog", "offset_s": 100.0, "day": 2,
        "rolls": [{"who": "Nab", "skill": "Persuasion", "success": True}],
        "estimated": True, "before_save_s": 200,
        "source": {"snapshot": "s04", "dialog": "CAMP_Halsin", "t": 1800},
        "speaker": "Halsin", "place": "Camp", "at": "2026-12-03T21:26:47.542Z",
    }  # fmt: skip
    assert "speaker" not in unnamed and unnamed["before_save_s"] == 0


def test_lines_from_the_merged_transcript(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    T.transcribe_session(store, sid, FakeTranscriber(), Options(model="small"))
    (T.transcript_path(store, sid) / T.MERGED).unlink()  # rebuilt when missing
    data = TL.write(store, sid)
    assert data["transcript"] is True
    lines = [e for e in data["events"] if e["kind"] == "line"]
    assert lines[0] == {
        "kind": "line", "offset_s": 0.0, "end_s": 0.9, "player": None, "username": "nabarb#0",
        "text": "1-nabarb 0", "estimated": False, "source": {"transcript": "L0001"},
        "at": "2026-12-03T21:25:07.542Z",
    }  # fmt: skip
    assert json.loads((store.path(sid) / TL.FILE).read_text("utf-8")) == data
    offsets = [e["offset_s"] for e in data["events"]]
    assert offsets == sorted(offsets)


def test_same_second_order() -> None:
    order = sorted(["line", "dialog", "save"], key=TL._ORDER.__getitem__)
    assert order == ["save", "dialog", "line"]


def test_without_a_before_snapshot(tmp_path: Path) -> None:
    store, sid = session(tmp_path, before=False)
    data = TL.build(store, sid)
    # every dialog up to the save that falls inside the recording ("Old" would be at -800 s)
    assert [e["source"].get("dialog") for e in data["events"]] == ["CAMP_Halsin", None, "Unnamed"]


def test_without_game_time_no_dialogs(tmp_path: Path) -> None:
    store, sid = session(tmp_path, after_game=None)
    data = TL.build(store, sid)
    assert data["anchor"] is None
    assert {e["kind"] for e in data["events"]} == {"save"}


def test_missing_or_broken_snapshots(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    meta = store.snapshots.path("s03") / "meta.json"
    meta.write_text(json.dumps({**json.loads(meta.read_text("utf-8")), "save_time": "soon"}),
                    "utf-8")  # fmt: skip
    store.update(
        sid, interval={"start": "2027-01-01T20:00:00Z", "end": "2027-01-01T21:00:00Z"}
    )  # no snapshot inside: no "after", so no dialogs; only the save before
    assert [e["kind"] for e in TL.build(store, sid)["events"]] == ["save"]
    store.snapshots.rebuild_index()
    assert TL._snapshot(store, "gone") is None and TL._snapshot(store, None) is None
    assert TL._time("2026-12-03T21:25:07") is not None and TL._time("") is None


def test_text() -> None:
    data = {"events": [
        {"kind": "save", "offset_s": -3725.0, "label": None, "source": {"snapshot": "s03"}},
        {"kind": "dialog", "offset_s": 61.0, "speaker": "Halsin", "place": "Camp",
         "source": {"dialog": "CAMP_Halsin"}},
        {"kind": "dialog", "offset_s": 62.0, "source": {"dialog": "Unnamed"}},
        {"kind": "line", "offset_s": 3725.5, "player": None, "username": "nabarb#0",
         "text": "ciao"},
        {"kind": "save", "offset_s": 4000, "label": "Sessione 04", "source": {"snapshot": "s04"}},
    ]}  # fmt: skip
    labels = {"save": "save: {label}", "dialog": "dialog"}
    assert TL.text(data, labels).splitlines() == [
        "[-1:02:05] ■ save: s03",
        "[0:01:01] ~ Halsin (Camp) · CAMP_Halsin",
        "[0:01:02] ~ dialog · Unnamed",
        "[1:02:05]   nabarb#0: ciao",
        "[1:06:40] ■ save: Sessione 04",
    ]
    assert TL.text({"events": []}, labels) == ""

"""Corrections of the transcript (M2-06): replacements and line edits, kept apart from Whisper."""

from __future__ import annotations

import json
from typing import Any

import pytest

from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.sessions import corrections as fix
from bg3chronicles.sessions import transcript as T
from bg3chronicles.transcribe.engine import Options
from tests.synth.transcriber import FakeTranscriber
from tests.unit.test_merge import rewrite_track, seg, session  # noqa: F401 - fixture


def lines(*texts: str) -> list[dict[str, Any]]:
    return [{"id": f"L{i:04d}", "text": t} for i, t in enumerate(texts, 1)]


def test_replace_text() -> None:
    reps = [
        {"find": "lazel", "replace": "Lae'zel"},
        {"find": "astral  prism", "replace": r"\1 Prisma"},
    ]
    assert fix.replace_text("Lazel e LAZEL, nonlazel", reps) == "Lae'zel e Lae'zel, nonlazel"
    assert fix.replace_text("l'Astral   prism!", reps) == r"l'\1 Prisma!"  # literal, no groups
    assert fix.replace_text("niente", []) == "niente"


def test_apply_and_occurrences() -> None:
    data = {
        "replacements": [{"find": "lazel", "replace": "Lae'zel"}],
        "edits": {
            "L0002": {"from": "Ciao", "text": "Ciao a voi"},
            "L0003": {"from": "testo vecchio", "text": "x"},  # the line changed: stale
            "L0009": {"from": "?", "text": "y"},  # no such line: stale
        },
    }
    got = lines("parla Lazel", "Ciao", "testo nuovo", "uguale")
    applied = fix.apply(got, data)
    assert applied == {"replacements": 1, "edits": 1, "stale": ["L0003", "L0009"]}
    assert got[0] == {"id": "L0001", "text": "parla Lae'zel", "original": "parla Lazel"}
    assert got[1] == {"id": "L0002", "text": "Ciao a voi", "original": "Ciao"}
    assert "original" not in got[2] and "original" not in got[3]
    assert fix.occurrences(got, "LAE'ZEL") == {"find": "LAE'ZEL", "count": 1, "lines": ["L0001"]}
    assert fix.occurrences(lines("a a b", "a"), "a")["count"] == 3
    with pytest.raises(SessionError) as err:
        fix.occurrences(got, "   ")
    assert err.value.code == "correction_empty"
    with pytest.raises(SessionError) as err:
        fix.occurrences(got, "x" * (fix.MAX_FIND + 1))
    assert err.value.code == "correction_too_long"


def test_session_flow(session: tuple[SessionStore, str]) -> None:  # noqa: F811
    store, sid = session
    with pytest.raises(SessionError) as err:
        T.replace(store, sid, "a", "b")
    assert err.value.code == "merged_missing"
    T.transcribe_session(store, sid, FakeTranscriber(), Options(model="small"))
    rewrite_track(store, sid, "1-nabarb", [seg("parla Lazel", 0.5), seg("dopo", 3.0)])
    rewrite_track(store, sid, "2-calcalaida", [seg("Ciao", 1.0)])
    rewrite_track(store, sid, "3-elven91", [seg("lazel ancora", 2.0)])
    T.write_merged(store, sid)
    assert fix.read(store, sid) == fix.empty()

    merged = T.replace(store, sid, " lazel ", "Lae'zel")
    assert [ln["text"] for ln in merged["lines"]] == ["parla Lae'zel", "Ciao", "Lae'zel ancora",
                                                      "dopo"]  # fmt: skip
    assert merged["corrections"] == {"replacements": 1, "edits": 0, "stale": []}
    assert T.read_merged(store, sid) == merged  # written, so timeline and journal read it
    txt = (T.transcript_path(store, sid) / T.MERGED_TXT).read_text("utf-8")
    assert "parla Lae'zel" in txt

    merged = T.edit_line(store, sid, "L0002", "  Ciao a   voi ")
    assert merged["lines"][1] == {**merged["lines"][1], "text": "Ciao a voi", "original": "Ciao"}
    data = json.loads(fix.path(store, sid).read_text("utf-8"))
    assert data["edits"]["L0002"]["from"] == "Ciao" and data["schema_version"] == 1
    # an edit of an already replaced line keeps Whisper's text as its origin
    merged = T.edit_line(store, sid, "L0001", "parla Lae'zel, piano")
    assert fix.read(store, sid)["edits"]["L0001"]["from"] == "parla Lazel"
    # back to what the replacements give: the edit goes
    merged = T.edit_line(store, sid, "L0001", "parla Lae'zel")
    assert "L0001" not in fix.read(store, sid)["edits"]
    merged = T.edit_line(store, sid, "L0002", "")
    assert merged["lines"][1]["text"] == "Ciao" and "original" not in merged["lines"][1]
    with pytest.raises(SessionError) as err:
        T.edit_line(store, sid, "L0099", "x")
    assert err.value.code == "line_not_found"

    merged = T.unreplace(store, sid, 0)
    assert merged["lines"][0]["text"] == "parla Lazel"
    with pytest.raises(SessionError) as err:
        T.unreplace(store, sid, 0)
    assert err.value.code == "correction_not_found"
    with pytest.raises(SessionError) as err:
        T.replace(store, sid, "a", "b" * (fix.MAX_FIND + 1))
    assert err.value.code == "correction_too_long"

    # a new transcription changes the line: the edit is kept but no longer applied
    T.edit_line(store, sid, "L0002", "Ciao a voi")
    rewrite_track(store, sid, "2-calcalaida", [seg("Salve", 1.0)])
    merged = T.write_merged(store, sid)
    assert merged is not None
    assert merged["lines"][1]["text"] == "Salve" and merged["corrections"]["stale"] == ["L0002"]


def test_read_unreadable(session: tuple[SessionStore, str]) -> None:  # noqa: F811
    store, sid = session
    target = fix.path(store, sid)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("{", encoding="utf-8")
    assert fix.read(store, sid) == fix.empty()
    target.write_text(json.dumps({"schema_version": 99, "edits": {"L1": {}}}), encoding="utf-8")
    assert fix.read(store, sid) == fix.empty()
    target.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    assert fix.read(store, sid) == fix.empty()

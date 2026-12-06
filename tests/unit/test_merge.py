"""Merged transcript, hallucination filter and glossary (M2-05)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.campaign import CampaignConfig, CampaignConfigError, Character, Player
from bg3chronicles.campaign import config as C
from bg3chronicles.campaign import glossary as G
from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import recording as R
from bg3chronicles.sessions import transcript as T
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.transcribe import hallucinations as H
from bg3chronicles.transcribe.engine import Options
from tests.synth.craig import build_craig_zip
from tests.synth.transcriber import FakeTranscriber


def seg(text: str, start: float = 0.0, end: float | None = None, confidence: float = 0.9,
        no_speech: float = 0.01) -> dict[str, Any]:  # fmt: skip
    return {"start": start, "end": start + 1 if end is None else end, "text": text,
            "confidence": confidence, "no_speech": no_speech}  # fmt: skip


# ----------------------------------------------------------------------------- filter


def test_norm() -> None:
    assert H.norm("  Sottotitoli a cura di QTSS! ") == "sottotitoli a cura di qtss"
    assert H.norm("Comunità Amara.org") == "comunita amara org"


@pytest.mark.parametrize(
    ("segment", "previous", "expected"),
    [
        (seg("Sottotitoli a cura di QTSS"), None, "phrase"),
        (seg("Sottotitoli creati dalla comunità Amara.org"), None, "phrase"),
        (seg("Thanks for watching!"), None, "phrase"),
        (seg("Grazie a tutti."), None, None),  # people say it too
        (seg("Grazie a tutti.", no_speech=0.4), None, "weak_phrase"),
        (seg("...", no_speech=0.1), None, "empty"),
        (seg("Andiamo al campo", no_speech=0.7, confidence=0.3), None, "silence"),
        (seg("Andiamo al campo", no_speech=0.7, confidence=0.8), None, None),
        (seg("e poi e poi e poi e poi e poi e poi"), None, "loop"),
        (seg("sì sì sì"), None, None),  # too short to be a loop
        (seg("andiamo al campo adesso", 10), seg("Andiamo al campo, adesso!", 8), "repeat"),
        (seg("andiamo al campo adesso", 60), seg("Andiamo al campo, adesso!", 8), None),
        (seg("sì certo", 10), seg("Sì, certo", 8), None),  # short replies repeat for real
        (seg("Sottotitoli di gioco belli", no_speech=0.0), None, "phrase"),
    ],
)
def test_reason(segment: dict[str, Any], previous: dict[str, Any] | None,
                expected: str | None) -> None:  # fmt: skip
    assert H.reason(segment, previous) == expected


# ----------------------------------------------------------------------------- glossary


def write_state(folder: Path, dialogs: list[dict[str, Any]]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "state.json").write_text(json.dumps({"dialogs": dialogs}), encoding="utf-8")
    return folder


def test_snapshot_terms(tmp_path: Path) -> None:
    folder = write_state(tmp_path / "s", [
        {"speaker": "Volo", "place": "Wilderness", "day": 1, "t": 10},
        {"speaker": "Halsin", "place": "Githyanki Cr�che", "day": 2, "t": 5},
        {"speaker": "", "place": "Wilderness", "day": 2, "t": 1},
        {"speaker": "Volo", "day": 1, "t": 20},
        "junk",
    ])  # fmt: skip
    assert G.snapshot_terms(folder) == [("Halsin", "npc"), ("Volo", "npc"),
                                        ("Wilderness", "place")]  # fmt: skip
    assert G.snapshot_terms(None) == []
    assert G.snapshot_terms(tmp_path / "missing") == []
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "state.json").write_text("{", encoding="utf-8")
    assert G.snapshot_terms(tmp_path / "bad") == []


def test_terms_and_prompt() -> None:
    cfg = CampaignConfig(
        players=[Player("Fede"), Player("Cala")],
        characters=[Character("t1", "Annie"), Character("t2", "fede")],
        glossary=["Ketheric Thorm"],
        glossary_exclude=["cala"],
    )
    terms = G.terms(cfg, [("Volo", "npc"), ("annie", "npc"), ("Bad�", "npc")])
    assert [(t.text, t.source, t.excluded) for t in terms] == [
        ("Fede", "player", False), ("Cala", "player", True), ("Annie", "character", False),
        ("Ketheric Thorm", "extra", False), ("Volo", "npc", False),
    ]  # fmt: skip
    assert G.prompt(terms) == "Fede, Annie, Ketheric Thorm, Volo"
    assert G.prompt(terms, limit=12) == "Fede, Annie"
    assert G.prompt([]) is None
    v = G.view(terms)
    assert v["in_prompt"] == 4 and v["left_out"] == 0 and v["max_chars"] == G.MAX_PROMPT
    many = [G.Term(f"Name number {i}", "npc") for i in range(80)]
    v = G.view(many)
    assert v["in_prompt"] + v["left_out"] == 80 and v["left_out"] > 0
    assert len(v["prompt"]) <= G.MAX_PROMPT
    assert G.terms(None, [("Volo", "npc")]) == [G.Term("Volo", "npc")]
    framed = G.prompt(terms, frame="With {names}.")
    assert framed == "With Fede, Annie, Ketheric Thorm, Volo."
    assert G.prompt(terms, limit=19, frame="With {names}.") == "With Fede, Annie."
    v = G.view(terms, "With {names}.")
    assert v["max_chars"] == G.MAX_PROMPT - len("With .") and v["prompt"] == framed


def test_campaign_glossary_fields(tmp_path: Path) -> None:
    cfg = CampaignConfig(name="x", glossary=[" Ketheric ", "ketheric", ""],
                         glossary_exclude=["Volo"])  # fmt: skip
    written = C.save(cfg, tmp_path)
    assert written.glossary == ["Ketheric"] and written.glossary_exclude == ["Volo"]
    text = (tmp_path / C.FILENAME).read_text("utf-8")
    assert 'glossary = ["Ketheric"]' in text and 'glossary_exclude = ["Volo"]' in text
    assert C.load(tmp_path) == written
    C.save(CampaignConfig(name="x"), tmp_path)
    assert "glossary" not in (tmp_path / C.FILENAME).read_text("utf-8")
    (tmp_path / C.FILENAME).write_text('schema_version = 1\nglossary = "oops"\n', "utf-8")
    loaded = C.load(tmp_path)
    assert loaded is not None and loaded.glossary == []
    with pytest.raises(CampaignConfigError) as err:
        C.validate(CampaignConfig(glossary=["x" * 81]))
    assert err.value.code == "glossary_term_too_long"
    with pytest.raises(CampaignConfigError) as err:
        C.validate(CampaignConfig(glossary=[f"n{i}" for i in range(201)]))
    assert err.value.code == "glossary_too_many"


# ----------------------------------------------------------------------------- merge


@pytest.fixture
def session(tmp_path: Path) -> tuple[SessionStore, str]:
    store = SessionStore(SnapshotStore.open(tmp_path / "campaign"))
    sid = store.create()["session_id"]
    R.import_recording(store, sid, build_craig_zip(tmp_path / "rec.zip"))
    return store, sid


def rewrite_track(store: SessionStore, sid: str, stem: str, segments: list[dict[str, Any]]) -> None:
    path = T.transcript_path(store, sid) / f"{stem}.json"
    data = json.loads(path.read_text("utf-8"))
    data["segments"] = segments
    path.write_text(json.dumps(data), encoding="utf-8")


def test_merge(session: tuple[SessionStore, str]) -> None:
    store, sid = session
    assert T.merge(store, sid) is None  # nothing transcribed yet
    assert T.write_merged(store, sid) is None
    T.transcribe_session(store, sid, FakeTranscriber(), Options(model="small"))
    rewrite_track(store, sid, "1-nabarb", [seg("Ciao a tutti, si parte", 0.5),
                                          seg("Sottotitoli a cura di QTSS", 3.0)])  # fmt: skip
    rewrite_track(store, sid, "2-calcalaida", [seg("Eccomi", 0.5), seg("Andiamo", 2.0)])
    rewrite_track(store, sid, "3-elven91", [seg("Io ci sono", 1.0),
                                           seg("Io ci sono davvero", 4.0),
                                           seg("io ci sono davvero!", 6.0)])  # fmt: skip
    rec = R.read(store, sid)
    assert rec is not None
    R.assign(store, sid, {2: "Calcalaida"}, [Player("Calcalaida")])
    merged = T.write_merged(store, sid)
    assert merged is not None
    assert [(ln["id"], ln["track"], ln["text"]) for ln in merged["lines"]] == [
        ("L0001", 1, "Ciao a tutti, si parte"), ("L0002", 2, "Eccomi"), ("L0003", 3, "Io ci sono"),
        ("L0004", 2, "Andiamo"), ("L0005", 3, "Io ci sono davvero"),
    ]  # fmt: skip
    assert merged["lines"][1]["player"] == "Calcalaida"
    assert merged["lines"][0]["player"] is None and merged["lines"][0]["username"] == "nabarb#0"
    assert merged["dropped_by_reason"] == {"phrase": 1, "repeat": 1}
    assert merged["source"]["models"] == ["small"]
    assert T.read_merged(store, sid) == merged
    txt = (T.transcript_path(store, sid) / T.MERGED_TXT).read_text("utf-8")
    assert txt.splitlines()[:2] == ["[0:00:00] nabarb#0: Ciao a tutti, si parte",
                                    "[0:00:00] Calcalaida: Eccomi"]  # fmt: skip
    assert T.merged_text({"lines": []}) == ""


def test_merge_goes_stale(session: tuple[SessionStore, str], tmp_path: Path) -> None:
    store, sid = session
    T.transcribe_session(store, sid, FakeTranscriber(), Options(model="small"))
    folder = T.transcript_path(store, sid)
    assert (folder / T.MERGED).is_file()
    (folder / T.MERGED).write_text("{", encoding="utf-8")
    assert T.read_merged(store, sid) is None
    T.write_merged(store, sid)
    data = json.loads((folder / T.MERGED).read_text("utf-8"))
    data["schema_version"] = 99
    (folder / T.MERGED).write_text(json.dumps(data), encoding="utf-8")
    assert T.read_merged(store, sid) is None
    # a new recording: the old merged files no longer match and go
    from tests.synth.craig import adts

    other = build_craig_zip(tmp_path / "other.zip", {"1-nabarb.aac": adts(2)})
    R.import_recording(store, sid, other, replace=True)
    assert T.read_merged(store, sid) is None
    assert T.write_merged(store, sid) is None
    assert not (folder / T.MERGED).exists() and not (folder / T.MERGED_TXT).exists()


def test_no_recording_no_merge(tmp_path: Path) -> None:
    store = SessionStore(SnapshotStore.open(tmp_path / "c"))
    sid = store.create()["session_id"]
    assert T.merge(store, sid) is None and T.read_merged(store, sid) is None


def test_session_glossary(session: tuple[SessionStore, str], tmp_path: Path,
                          monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    store, sid = session
    cfg = CampaignConfig(players=[Player("Fede")])
    assert [t.text for t in T.session_glossary(store, sid, cfg)] == ["Fede"]
    snaps = {"a": write_state(tmp_path / "a", [{"speaker": "Volo"}]),
             "b": write_state(tmp_path / "b", [{"speaker": "Halsin"}])}  # fmt: skip
    monkeypatch.setattr(store.snapshots, "snapshots",
                        lambda: [{"snapshot_id": "a"}, {"snapshot_id": "b"}])  # fmt: skip
    monkeypatch.setattr(store.snapshots, "path", lambda i: snaps[i])
    # no snapshot in the session: the latest
    assert [t.text for t in T.session_glossary(store, sid, cfg)] == ["Fede", "Halsin"]
    real_get = store.get
    monkeypatch.setattr(store, "get", lambda i: {**real_get(i), "snapshot_after": "a"})
    assert [t.text for t in T.session_glossary(store, sid, cfg)] == ["Fede", "Volo"]
    from bg3chronicles.config import Config

    o = T.options_for(Config(), cfg, store, sid)
    assert o.initial_prompt == "A game of Baldur's Gate 3 among friends, with Fede, Volo."
    it = T.options_for(Config(audio_language="it"), cfg, store, sid)
    assert it.initial_prompt == "Una partita a Baldur's Gate 3 tra amici, con Fede, Volo."

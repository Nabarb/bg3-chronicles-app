"""Markdown export (M1-19): the note of a synthetic snapshot in both languages, "what changed"
against an earlier snapshot, writing under the export folder; on the real save after Session 03
(``BG3C_PRIVATE_FIXTURES``) the note has the sections of the hand-written one."""

from __future__ import annotations

import copy
import datetime
import json
import re
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.campaign import CampaignConfig, Character
from bg3chronicles.export import (
    ExportError,
    build_context,
    note_paths,
    render,
    render_note,
    write_note,
)
from bg3chronicles.export.markdown import find_chronicle, same_run, session_number
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.snapshots import SnapshotStore
from tests.synth.save import HANDLES, LOOKUP, build_save

TODAY = datetime.date(2026, 12, 4)
MERC = "11111111-0000-4000-8000-000000000006"


@pytest.fixture
def store(tmp_path: Path) -> SnapshotStore:
    (tmp_path / "saves").mkdir()
    lsv = build_save(tmp_path / "saves" / "Synthetic.lsv")
    s = SnapshotStore.open(tmp_path / "campaign", campaign_id="camp")
    s.import_save(lsv, "Sessione 04", loca=dict(HANDLES), lookup=LOOKUP)
    return s


def _sid(store: SnapshotStore) -> str:
    return str(store.snapshots()[-1]["snapshot_id"])


def _headings(markdown: str) -> list[str]:
    return re.findall(r"^#+ (.+)$", markdown, flags=re.M)


def test_note_in_both_languages(store: SnapshotStore) -> None:
    sid = _sid(store)
    en = render_note(store, sid, None, "en", today=TODAY)
    assert _headings(en.markdown) == [
        "Save state after Sessione 04", "The party", "Notable equipment", "Quests in progress",
        "Completed quests", "Dialog log", "Companion approval", "Notes on the data",
    ]  # fmt: skip
    assert en.note.startswith("Campaign journal/Saves/2025-11-2")
    assert en.note.endswith(" Save state after Sessione 04.md")
    assert en.data == f"Campaign journal/data/{sid}/state.json"
    md = en.markdown
    assert "after_session: 4\n" in md and f"snapshot: {sid}\n" in md
    assert "| Nab | nabarb | Barbarian (Berserker) | Half-Orc | 4 | 2,700 |" in md
    assert "| Lae'zel | guided by Calcalaida |" in md
    assert "**Nab:** `ARM_Hide`, Ascia bipenne." in md
    assert "**Difendi il boschetto** (`SYN_Grove_Defend`): last step `Step_MetLeader`" in md
    assert "Persuasion ✓, ? P ✗" in md and "December 4, 2026" in md
    assert "Game texts (quest steps, dialog lines) are left out." in md
    assert "\n\n\n" not in md and "What changed" not in md

    it = render_note(store, sid, None, "it", today=TODAY)
    assert _headings(it.markdown)[:3] == [
        "Stato del salvataggio dopo Sessione 04", "La compagnia", "Equipaggiamento notevole",
    ]  # fmt: skip
    assert it.note.startswith("Diario campagna/Salvataggi/")
    assert "Persuasione ✓" in it.markdown and "4 dicembre 2026" in it.markdown
    assert "| Lae'zel | guidata da Calcalaida |" in it.markdown


def test_config_names_players_and_camp(store: SnapshotStore) -> None:
    cfg = CampaignConfig(
        name="c",
        characters=[Character(MERC, "Mercenaria", "hireling", "Calcalaida")],
    )
    md = render_note(store, _sid(store), cfg, "it", include_texts=True).markdown
    assert "- **Mercenaria**, mercenario (di Calcalaida)" in md
    assert "sono esclusi" not in md


def _context(state: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    meta = {"snapshot_id": "b", "session_label": "Sessione 05", "save_time": "2025-12-01T20:00:00Z"}
    prev = ({"session_label": "Sessione 04"}, previous, None) if previous else None
    return build_context(
        meta=meta, state=state, texts=None, previous=prev, cfg=None, locale="en",
        include_texts=False, chronicle="Sessione 05 - La cronaca", today=TODAY,
    )  # fmt: skip


def test_what_changed(store: SnapshotStore) -> None:
    folder = store.path(_sid(store))
    after = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    before = copy.deepcopy(after)
    before["inventory"]["Barbarian"] = []
    before["calendar"] = {}
    gone = next(iter(after["quests"]))
    del before["quests"][gone]
    ctx = _context(after, before)
    md = render(ctx, "en")
    section = md.split("## What changed since Sessione 04\n", 1)[1].split("\n## ", 1)[0]
    assert "- **Nab** gained: `ARM_Hide`, `WPN_Greataxe`." in section
    assert "- **New quests:** " in section
    assert "[[Sessione 05 - La cronaca|Sessione 05]]" in md
    assert "The lookup tables or the game texts are missing" in md
    assert render(_context(after, after), "it").count("Cosa è cambiato da Sessione 04") == 1


def test_previous_snapshot_of_another_run_is_ignored() -> None:
    assert same_run(({"honour": True}, {"game_time_s": 5}), ({"honour": True}, {"game_time_s": 9}))
    assert not same_run(({}, {"game_time_s": 9}), ({}, {"game_time_s": 5}))
    assert not same_run(({"honour": True}, {}), ({}, {}))


def test_changes_from_the_previous_snapshot(store: SnapshotStore, tmp_path: Path) -> None:
    first = _sid(store)
    second = tmp_path / "saves" / "Second.lsv"
    second.write_bytes((store.path(first) / "save" / "Synthetic.lsv").read_bytes() + b"\0")
    res = store.import_save(second, "Sessione 05", loca=dict(HANDLES), lookup=LOOKUP)
    md = render_note(store, res.meta["snapshot_id"], None, "en").markdown
    assert "## What changed since Sessione 04" in md
    assert "Days passed: 0. Dice rolls logged: 0, passed 0." in md
    assert "What changed" not in render_note(store, first, None, "en").markdown


def test_write_note(store: SnapshotStore, tmp_path: Path) -> None:
    sid = _sid(store)
    with pytest.raises(ExportError) as err:
        write_note(store, sid, None, "en")
    assert err.value.code == "no_export_dir"
    vault = tmp_path / "vault"
    cfg = CampaignConfig(name="c", export_dir=str(vault))
    written = write_note(store, sid, cfg, "it")
    assert written["note"].parent == vault / "Diario campagna" / "Salvataggi"
    assert written["note"].read_text(encoding="utf-8").startswith("---\ntags: [bg3, campagna")
    assert b"\r\n" not in written["note"].read_bytes()
    assert written["data"].read_bytes() == (store.path(sid) / "state.json").read_bytes()
    assert not list(written["note"].parent.glob("*.tmp"))
    with pytest.raises(ExportError) as err:
        write_note(store, sid, cfg, "it")
    assert err.value.code == "export_exists" and err.value.params["path"] == str(written["note"])
    written["note"].write_text("old", encoding="utf-8")
    assert write_note(store, sid, cfg, "it", overwrite=True) == written
    assert written["note"].read_text(encoding="utf-8") != "old"


def test_portraits_in_the_note(store: SnapshotStore, tmp_path: Path) -> None:
    sid = _sid(store)
    folder = store.path(sid)
    (folder / "portraits" / "nab.webp").write_bytes(b"RIFF nab")
    entries = [
        {"template": "t-nab", "name": "Nab", "internal": None, "file": "portraits/nab.webp"},
        {"template": "t-nab2", "name": "Nab", "internal": None, "file": "portraits/nab.webp"},
        {"template": "t-lae", "name": "Lae'zel", "internal": None, "file": "portraits/gone.webp"},
    ]
    (folder / "portraits.json").write_text(
        json.dumps({"schema_version": 1, "portraits": entries}), encoding="utf-8"
    )
    plain = render_note(store, sid, None, "it")
    assert "![" not in plain.markdown and plain.portraits == []
    r = render_note(store, sid, None, "it", include_portraits=True)
    dest = f"Diario campagna/dati/{sid}/portraits/nab.webp"
    assert r.portraits == [("portraits/nab.webp", dest)]  # once, and only existing files
    assert f"## La compagnia\n\n![Nab|96](../dati/{sid}/portraits/nab.webp)\n\n| Pers" in r.markdown

    vault = tmp_path / "vault"
    cfg = CampaignConfig(name="c", export_dir=str(vault))
    write_note(store, sid, cfg, "en", include_portraits=True)
    assert (vault / "Campaign journal" / "data" / sid / "portraits" / "nab.webp").read_bytes() == (
        b"RIFF nab"
    )

    # no portraits.json (a snapshot made before M1-28): the note is the plain one
    (folder / "portraits.json").unlink()
    assert render_note(store, sid, None, "it", include_portraits=True).markdown == plain.markdown


def test_errors(store: SnapshotStore) -> None:
    with pytest.raises(ExportError) as err:
        render_note(store, "missing", None, "en")
    assert err.value.code == "snapshot_not_found"
    sid = _sid(store)
    (store.path(sid) / "state.json").unlink()
    with pytest.raises(ExportError) as err:
        render_note(store, sid, None, "en")
    assert err.value.code == "snapshot_not_extracted"


def test_paths_and_chronicle(tmp_path: Path) -> None:
    meta = {"snapshot_id": "s1", "session_label": 'Sessione 03: "Il ritorno"'}
    note, data = note_paths(meta, "en")
    assert note == "Campaign journal/Saves/Save state after Sessione 03   Il ritorno.md"
    assert data == "Campaign journal/data/s1/state.json"
    assert session_number("Sessione 03") == 3 and session_number("Prologo") is None
    (tmp_path / "Cronache").mkdir()
    (tmp_path / "Cronache" / "Sessione 03 - Il cubo.md").write_text("", encoding="utf-8")
    (tmp_path / "Stato del salvataggio dopo Sessione 03.md").write_text("", encoding="utf-8")
    assert find_chronicle(str(tmp_path), "Sessione 03", "Stato del") == "Sessione 03 - Il cubo"
    assert find_chronicle(str(tmp_path), "Sessione 09", "x") is None
    assert find_chronicle(None, "Sessione 03", "x") is None


@pytest.mark.private
def test_session_03_note_has_the_hand_written_sections(private_fixtures: Path) -> None:
    folder = next(private_fixtures.glob("*Sessione 03"), None)
    if folder is None:
        pytest.skip("no Session 03 folder under BG3C_PRIVATE_FIXTURES")
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    # the archived file is in the legacy format: the quests alone, before schema_version
    quests = json.loads((folder / "state_text.json").read_text(encoding="utf-8"))
    texts = upgrade_state_text({"schema_version": 1, "quests": quests})
    meta = {"snapshot_id": "s03", "session_label": "Sessione 03"}
    ctx = build_context(
        meta=meta, state=state, texts=texts, previous=None, cfg=None, locale="it",
        include_texts=False, chronicle=None, today=TODAY,
    )  # fmt: skip
    md = render(ctx, "it")
    # the hand-written note: party, equipment, confirmations, quests in progress, background
    # (completed quests), dialog log, what is not extracted
    assert _headings(md) == [
        "Stato del salvataggio dopo Sessione 03", "La compagnia", "Equipaggiamento notevole",
        "Missioni in corso", "Missioni completate", "Registro dialoghi",
        "Approvazione dei compagni", "Note sui dati",
    ]  # fmt: skip
    assert "Discover the Artefact's Secrets" in md and "| Nab | " in md
    assert "%%%" not in md and "HIDDEN_" not in md

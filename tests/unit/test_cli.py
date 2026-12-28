"""Command line (M1-12): the whole M1 flow without the GUI, on the synthetic save and game. The
settings, the lookup cache and the save folder live in temporary folders."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest

from bg3chronicles import cli
from bg3chronicles.gamepaths import GameInstall
from bg3chronicles.snapshots import store as store_module
from tests.synth.gamedata import write_game
from tests.synth.save import HANDLES, LOOKUP, build_save


@pytest.fixture
def saves(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Settings and cache in ``tmp_path``, a save folder with the synthetic save, no game."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    folder = tmp_path / "Savegames"
    (folder / "Player__Synthetic").mkdir(parents=True)
    build_save(folder / "Player__Synthetic" / "Synthetic.lsv")
    monkeypatch.setattr(cli, "savegames", lambda: folder)
    monkeypatch.setattr(cli, "locate_game", lambda manual: None)
    return folder


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_whole_flow_without_gui(
    saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, out, _ = run("setup", "--ui-language", "en")
    assert code == 0 and "Game: not found" in out and f"Save folder: {saves}" in out
    assert "Campaign: —" in out

    assert run("snapshot", "list")[2].startswith("No campaign open")
    camp = tmp_path / "Onore"
    code, out, _ = run("campaign", str(camp))
    assert code == 0 and f"Campaign: {camp} (0 snapshots)" in out and "No campaign.toml" in out
    assert "No snapshots yet" in run("snapshot", "list")[1]

    code, out, _ = run("saves")
    assert code == 0 and out.splitlines()[0].split() == [
        "SAVE",
        "DATE",
        "LEVEL",
        "MODE",
        "SNAPSHOT",
    ]
    assert "Player__Synthetic" in out
    assert run("saves", "--honour")[1] == "No saves.\n"
    assert "Player__Synthetic" in run("saves", "--normal")[1]

    # with game texts and lookup tables, as if the game and the cache were there
    monkeypatch.setattr(cli, "extraction_inputs",
                        lambda *a: {"loca": dict(HANDLES), "lookup": LOOKUP})  # fmt: skip
    code, out, err = run("snapshot", "import", "Player__Synthetic", "--label", "Sessione 03")
    first = "2025-11-27T10-40_sessione-03"
    assert code == 0 and out == f"Imported as snapshot {first}.\n" and "Reading the save" in err
    assert run("snapshot", "import", "Player__Synthetic")[1].startswith("Already in the campaign")
    assert run("snapshot", "import", "Player__Synthetic", "--regenerate")[1] == (
        f"Snapshot {first} regenerated.\n"
    )
    second = tmp_path / "Second.lsv"
    second.write_bytes((saves / "Player__Synthetic" / "Synthetic.lsv").read_bytes() + b"\0")
    code, out, _ = run("snapshot", "import", str(second), "--label", "Sessione 04")
    later = "2025-11-27T10-40_sessione-04"
    assert code == 0 and later in out
    rows = run("snapshot", "list")[1].splitlines()
    assert [r.split()[0] for r in rows] == ["SNAPSHOT", first, later]
    assert "Player__Synthetic" in run("saves")[1] and first in run("saves")[1]

    code, out, _ = run("diff")
    assert code == 0 and out.startswith(f"From {first} to {later}\nDays: 0 · quests completed: 0")
    assert json.loads(run("diff", later, first, "--json")[1])["schema_version"] == 1

    code, out, _ = run("export", "--print", "--lang", "it", "--portraits")
    assert code == 0 and out.startswith("---\ntags: [bg3, campagna") and "Sessione 04" in out
    code, _, err = run("export")
    assert code == 1 and err.startswith("No export folder")
    vault = tmp_path / "vault"
    (camp / "campaign.toml").write_text(
        f'schema_version = 1\nname = "Onore"\nexport_dir = {json.dumps(str(vault))}\n',
        encoding="utf-8",
    )
    assert "export folder: " + str(vault) in run("campaign")[1]
    code, out, _ = run("export", first)
    assert code == 0 and out.startswith("Written:\n  " + str(vault))
    code, _, err = run("export", first)
    assert code == 1 and "--overwrite" in err
    assert run("export", first, "--overwrite")[0] == 0

    assert run("snapshot", "regenerate", first)[1] == f"Snapshot {first} regenerated.\n"
    assert run("snapshot", "regenerate", "--all")[1] == "Snapshots regenerated: 2.\n"
    assert run("snapshot", "regenerate")[2].startswith("Name the snapshots")

    trashed: list[str] = []

    def to_bin(path: str | Path) -> None:
        trashed.append(Path(path).name)
        shutil.rmtree(path)

    monkeypatch.setattr(store_module.send2trash, "send2trash", to_bin)
    code, _, err = run("snapshot", "delete", later)
    assert code == 1 and "--yes" in err and trashed == []
    assert run("snapshot", "delete", later, "--yes")[1] == (
        f"Snapshot {later} moved to the recycle bin.\n"
    )
    assert trashed == [later]
    code, _, err = run("diff")
    assert code == 1 and err == "The campaign needs at least 2 snapshots.\n"


def test_errors(saves: Path, tmp_path: Path) -> None:
    assert run("campaign")[2].startswith("No campaign open")
    missing = tmp_path / "gone"
    code, _, err = run("snapshot", "list", "--campaign", str(missing))
    assert code == 1 and err == f"The campaign folder {missing} does not exist.\n"
    camp = tmp_path / "c"
    run("campaign", str(camp))
    assert run("snapshot", "import", "Nope")[2] == "Save Nope not found.\n"
    assert run("diff", "a")[2].startswith("Give two snapshots")
    assert run("diff", "a", "b")[2] == "Snapshot a not found.\n"
    assert run("export", "x", "--print")[2] == "Snapshot x not found.\n"
    assert run("snapshot", "regenerate", "x")[2] == "Snapshot x not found.\n"
    run("snapshot", "import", "Player__Synthetic")
    sid = run("snapshot", "list")[1].splitlines()[1].split()[0]
    (camp / "snapshots" / sid / "state.json").unlink()
    assert "has no extracted state" in run("diff", sid, sid)[2]
    for lsv in (camp / "snapshots" / sid / "save").glob("*.lsv"):
        lsv.unlink()
    code, _, err = run("snapshot", "regenerate", "--all")
    assert code == 1 and "is missing" in err and err.endswith("1 snapshots were not regenerated.\n")
    (camp / "campaign.toml").write_text("schema_version = 9", encoding="utf-8")
    assert "cannot be read" in run("campaign")[2] and "cannot be read" in run("export")[2]

    code, _, err = run("setup", "--game", str(tmp_path))
    assert code == 1 and "is not a Baldur's Gate 3 folder" in err
    assert run("setup", "--game-language", "Italian")[2] == "The game has no texts in Italian.\n"
    assert run("setup", "--lookup")[2].startswith("Game not found")


def test_campaign_folder_not_writable(
    saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr(cli.SnapshotStore, "open", refuse)
    code, _, err = run("campaign", str(tmp_path / "x"))
    assert code == 1 and err.startswith("Cannot write in")


def test_setup_with_a_game(saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = write_game(tmp_path / "game" / "Baldurs Gate 3", languages=("English", "Italian"))
    game = GameInstall(root, "manual", root / "bin" / "bg3.exe", "4.1.1.0")
    monkeypatch.setattr(cli, "locate_game", lambda manual: game)
    code, out, _ = run("setup", "--game", str(root), "--game-language", "Italian")
    assert code == 0 and f"Game: {root} (manual, version 4.1.1.0)" in out
    assert "Game texts: Italian (available: English, Italian)" in out
    assert "Game data tables: missing" in out
    assert run("setup", "--game-language", "Klingon")[2] == "The game has no texts in Klingon.\n"
    code, out, err = run("setup", "--lookup")
    assert code == 0 and "Game data tables: ready" in out and "Quests" in err
    code, out, _ = run("setup", "--ui-language", "it")
    assert "Tabelle di gioco: pronte" in out and "Testi del gioco: Italian" in out
    saved = (tmp_path / "roaming" / "BG3Chronicles" / "config.toml").read_text(encoding="utf-8")
    assert 'game_language = "Italian"' in saved and 'ui_language = "it"' in saved
    monkeypatch.setattr(cli, "savegames", lambda: None)
    assert "Cartella dei salvataggi: non trovata" in run("setup")[1]
    assert run("saves")[2] == "La cartella dei salvataggi del gioco non è stata trovata.\n"


def test_help_lists_every_command() -> None:
    text = cli.parser("en").format_help()
    for name in cli.COMMANDS:
        assert name in text
    assert (
        "copy a save into the campaign"
        in cli.parser("en")
        ._subparsers._group_actions[  # type: ignore[union-attr]
            0
        ]
        .choices["snapshot"]
        .format_help()
    )


def test_diff_text_and_other_paths(
    saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run("campaign", str(tmp_path / "c"))
    run("snapshot", "import", "Player__Synthetic")
    sid = run("snapshot", "list")[1].splitlines()[1].split()[0]
    summary = dict.fromkeys(
        ("quests_new", "quests_completed", "flags_added", "flags_removed", "level_ups", "deaths",
         "items_added", "dialogs_new", "rolls", "rolls_passed", "days_passed"), 1,
    )  # fmt: skip
    fake = {
        "summary": summary,
        "quests": {
            "completed": [{"title": None, "id": "Q_Done"}],
            "new": [{"title": "Nuova", "id": "Q"}],
        },
        "party": {
            "changed": [{"name": "Nab", "changes": {"level": {"before": 6, "after": 7}}},
                        {"name": "Annie", "changes": {"xp": {}}}],
            "joined": [{"name": "Karlach"}],
            "left": [{"name": "Lae'zel"}],
        },
        "approval": [{"companion": "Gale", "towards": "Annie", "before": None, "after": 5}],
        "deaths": [{"name": None, "internal": "S_Goblin"}],
    }  # fmt: skip
    monkeypatch.setattr(cli, "semantic_diff", lambda *a: fake)
    out = run("diff", sid, sid)[1].splitlines()
    assert out[2:] == [
        "  completed: Q_Done", "  new quest: Nuova", "  Nab: level 6 → 7",
        "  joined the party: Karlach", "  left the party: Lae'zel",
        "  Gale towards Annie: — → 5", "  died: S_Goblin",
    ]  # fmt: skip

    # a save list without an open campaign, an Honour Mode save, a save named by its folder path
    monkeypatch.setattr(cli.config_mod, "load", lambda path: cli.config_mod.Config())
    honour = [s.__class__(**{**s.__dict__, "honour": True}) for s in cli.list_saves(saves)]
    monkeypatch.setattr(cli, "list_saves", lambda folder: honour)
    out = run("saves")[1]
    assert "Honour" in out and out.rstrip().endswith("Honour")
    imported = run("snapshot", "import", str(saves / "Player__Synthetic"), "--campaign",
                   str(tmp_path / "c"))  # fmt: skip
    assert imported[1].startswith("Already in the campaign")

    def broken(*_: object) -> bool:
        raise OSError("disk gone")

    monkeypatch.setattr(cli.SnapshotStore, "delete", broken)
    code, _, err = run("snapshot", "delete", sid, "--yes", "--campaign", str(tmp_path / "c"))
    assert code == 1 and err == "File error: disk gone\n"
    assert cli._when(None) == "—"


def test_lookup_needs_the_language(
    saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = write_game(tmp_path / "game" / "Baldurs Gate 3")
    game = GameInstall(root, "steam", root / "bin" / "bg3.exe", "4.1.1.0")
    monkeypatch.setattr(cli, "locate_game", lambda manual: game)
    cfg = tmp_path / "roaming" / "BG3Chronicles" / "config.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text('game_language = "Italian"\n', encoding="utf-8")
    assert run("setup", "--lookup")[2] == "The game has no texts in Italian.\n"


def test_sessions(saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.snapshots import SnapshotStore
    from tests.unit.test_sessions import add_snapshot

    run("setup", "--ui-language", "en")
    camp = tmp_path / "Onore"
    run("campaign", str(camp))
    assert run("session", "list")[1].startswith("No sessions yet")
    store = SnapshotStore.open(camp)
    add_snapshot(store, "s03", "2026-11-27T22:41:00Z", label="Sessione 03", game_time=20)
    add_snapshot(store, "s04", "2026-12-03T23:59:00Z", label="Sessione 04", game_time=30)

    code, out, _ = run("session", "new", "--label", "Goblins", "--date", "2026-12-03")
    assert code == 0 and out == ("Session 4 created as 2026-12-03_s04 (snapshots: s03 → s04).\n")
    code, out, _ = run("session", "new", "--date", "2026-12-10", "--before", "s04",
                       "--after", "none")  # fmt: skip
    assert code == 0 and "(snapshots: s04 → —)" in out
    rows = run("session", "list")[1].splitlines()
    assert rows[0].split() == ["SESSION", "NO.", "DAY", "BEFORE", "AFTER", "DONE"]
    assert rows[1].split() == ["2026-12-03_s04", "4", "2026-12-03", "s03", "s04", "snapshots"]
    assert rows[2].split()[-1] == "—"

    code, out, _ = run("session", "show", "2026-12-03_s04")
    lines = out.splitlines()
    assert code == 0 and lines[:2] + lines[3:4] == [
        "Session 4 Goblins · 2026-12-03",
        "Snapshots: s03 → s04",
        "  snapshots: done",
    ]
    assert lines[2].startswith("Played: ") and lines[2].endswith(" (from the saves)")
    shutil.rmtree(store.path("s03"))
    store.rebuild_index()
    # "before" is derived (M3-01): it moves to what is left
    assert "Snapshots: — → s04" in run("session", "show", "2026-12-03_s04")[1]

    code, _, err = run("session", "new", "--number", "4")
    assert code == 1 and err == "There is already a session number 4.\n"
    assert run("session", "show", "nope")[2] == "Session nope not found.\n"
    code, _, err = run("session", "delete", "2026-12-10_s05")
    assert code == 1 and "--yes" in err
    monkeypatch.setattr("send2trash.send2trash", lambda p: shutil.rmtree(p))
    code, out, _ = run("session", "delete", "2026-12-10_s05", "--yes")
    assert code == 0 and out == "Session 2026-12-10_s05 moved to the recycle bin.\n"


def test_session_recording(saves: Path, tmp_path: Path) -> None:
    from bg3chronicles import campaign as campaign_cfg
    from tests.synth.craig import build_craig_zip

    run("setup", "--ui-language", "en")
    camp = tmp_path / "Onore"
    run("campaign", str(camp))
    campaign_cfg.save(campaign_cfg.CampaignConfig(players=[
        campaign_cfg.Player("Fede", "nabarb"), campaign_cfg.Player("Cala"),
    ]), camp)  # fmt: skip
    sid = run("session", "new", "--date", "2026-12-03")[1].split(" as ")[1].split()[0]
    rec = build_craig_zip(tmp_path / "craig.zip")

    code, out, err = run("session", "recording", sid, str(rec))
    assert code == 0, err
    lines = out.splitlines()
    assert lines[0].startswith("Reminder:")
    assert lines[1] == f"Recording of {sid}: 3 tracks, about 0 minutes."
    assert lines[2:] == ["  1. nabarb#0 → Fede", "  2. calcalaida#0 → nobody yet",
                         "  3. elven91#0 → nobody yet"]  # fmt: skip
    assert "Copying the tracks" in err
    code, _, err = run("session", "recording", sid, str(rec))
    assert code == 1 and "--replace" in err
    assert run("session", "recording", sid, str(rec), "--replace")[0] == 0
    (tmp_path / "bad.zip").write_bytes(b"x")
    assert run("session", "recording", sid, str(tmp_path / "bad.zip"), "--replace")[2] == (
        "The file is not a valid zip.\n"
    )

    code, out, _ = run("session", "assign", sid, "2=Cala", "1=", "--remember")
    assert code == 0 and "Discord names saved in campaign.toml." in out
    assert "  2. calcalaida#0 → Cala" in out and "  1. nabarb#0 → nobody yet" in out
    cfg = campaign_cfg.load(camp)
    assert cfg is not None and cfg.players[1].discord == "calcalaida"
    assert (
        run("session", "assign", sid, "two=Cala")[2] == "two=Cala is not TRACK=PLAYER, as 2=Cala.\n"
    )
    assert "not a player" in run("session", "assign", sid, "1=Who")[2]
    (camp / "campaign.toml").write_text("players = 3", encoding="utf-8")
    assert run("session", "assign", sid)[0] == 1


def test_session_transcribe(saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.transcribe import TranscribeError
    from tests.synth.craig import build_craig_zip
    from tests.synth.transcriber import FakeTranscriber

    fake = FakeTranscriber(cuda_failed=True)
    monkeypatch.setattr(cli, "WhisperTranscriber", lambda: fake)
    run("setup", "--ui-language", "en")
    camp = tmp_path / "Onore"
    run("campaign", str(camp))
    sid = run("session", "new", "--date", "2026-12-03")[1].split(" as ")[1].split()[0]
    run("session", "recording", sid, str(build_craig_zip(tmp_path / "craig.zip")))
    (camp / "campaign.toml").write_text("players = 3", encoding="utf-8")

    code, out, err = run("session", "transcribe", sid, "--model", "small", "--language", "it")
    assert code == 0, err
    lines = out.splitlines()
    assert lines[0].startswith("First use of small: about 0.5 GB")
    assert lines[1] == f"Transcript of {sid}: 3 tracks, 16 segments (small on cpu)."
    assert lines[2].startswith("The GPU did not work")
    assert "Transcribing" in err
    assert fake.prepared[0].language == "it" and fake.prepared[0].initial_prompt is None

    def no_gpu(*a: object, **k: object) -> None:
        raise TranscribeError("no_gpu")

    monkeypatch.setattr(fake, "prepare", no_gpu)
    code, _, err = run("session", "transcribe", sid, "--device", "cuda")
    assert code == 1 and err == "No NVIDIA GPU found: use --device cpu or auto.\n"


def test_engine_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.transcribe import runtime

    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))  # not an engine installed here
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    run("setup", "--ui-language", "en")
    code, out, _ = run("engine", "status")
    assert code == 0 and out.startswith("Transcription is on (engine from the Python")

    monkeypatch.setattr(runtime, "ready", lambda root=None: False)
    code, out, _ = run("engine", "status")
    assert out.startswith("Transcription is off: bg3c engine install downloads the engine (about")

    got: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        runtime,
        "enable",
        lambda root, model, device, progress: (
            got.append((model, device)) or {"engine": "v", "cuda": True, "model": model}
        ),
    )
    code, out, _ = run("engine", "install")
    assert code == 0 and out == "Transcription is on: model large-v3-turbo, runs on cuda.\n"
    assert got == [("large-v3-turbo", "auto")]
    monkeypatch.setattr(
        runtime,
        "enable",
        lambda root, model, device, progress: ({"engine": "v", "cuda": False, "model": None}),
    )
    assert run("engine", "install")[1] == "Transcription is on: model —, runs on cpu.\n"
    monkeypatch.setattr(runtime, "install", lambda root, progress: tmp_path / "eng")
    code, out, _ = run("engine", "install", "--engine-only")
    assert out == f"Transcription is on (engine in {tmp_path / 'eng'}).\n"

    monkeypatch.setattr(runtime, "ready", lambda root=None: True)
    monkeypatch.setattr(runtime, "installed", lambda root=None: True)
    assert run("engine", "status")[1].startswith("Transcription is on (engine in ")

    monkeypatch.setattr(runtime, "remove", lambda root=None: True)
    assert run("engine", "remove")[1].startswith("Transcription removed: engine, models")
    monkeypatch.setattr(runtime, "remove", lambda root=None: False)
    assert "when it restarts" in run("engine", "remove")[1]


def test_transcribe_without_engine(
    saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bg3chronicles.transcribe import runtime
    from tests.synth.craig import build_craig_zip

    run("setup", "--ui-language", "en")
    run("campaign", str(tmp_path / "Onore"))
    sid = run("session", "new", "--date", "2026-12-03")[1].split(" as ")[1].split()[0]
    run("session", "recording", sid, str(build_craig_zip(tmp_path / "craig.zip")))
    monkeypatch.setattr(runtime, "ready", lambda root=None: False)
    code, _, err = run("session", "transcribe", sid)
    assert code == 1 and err.startswith("Transcription is off: run bg3c engine install first")


def test_session_transcript_text(
    saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.synth.craig import build_craig_zip
    from tests.synth.transcriber import FakeTranscriber

    monkeypatch.setattr(cli, "WhisperTranscriber", lambda: FakeTranscriber())
    run("setup", "--ui-language", "en")
    run("campaign", str(tmp_path / "Onore"))
    sid = run("session", "new", "--date", "2026-12-03")[1].split(" as ")[1].split()[0]
    run("session", "recording", sid, str(build_craig_zip(tmp_path / "craig.zip")))
    code, _, err = run("session", "transcript", sid)
    assert code == 1 and err.startswith(f"The transcript of {sid} is not complete yet")
    run("session", "transcribe", sid)
    code, out, _ = run("session", "transcript", sid)
    assert code == 0 and out.splitlines()[0] == "[0:00:00] nabarb#0: 1-nabarb 0"
    run("session", "assign", sid, "1=Fede")  # unknown player: refused, nothing rewritten
    (tmp_path / "Onore" / "campaign.toml").write_text(
        'schema_version = 1\n[[players]]\nnickname = "Fede"\n', encoding="utf-8"
    )
    assert run("session", "assign", sid, "1=Fede")[0] == 0
    assert run("session", "transcript", sid)[1].splitlines()[0] == "[0:00:00] Fede: 1-nabarb 0"
    code, out, _ = run("session", "timeline", sid)
    assert code == 0 and out.splitlines()[0] == "[0:00:00]   Fede: 1-nabarb 0"
    code, out, _ = run("session", "timeline", sid, "--json")
    assert code == 0 and json.loads(out)["events"][0]["source"] == {"transcript": "L0001"}
    # corrections (M2-06)
    code, out, _ = run("session", "replace", sid, "NABARB", "Nab", "--preview")
    assert code == 0 and out.startswith('"NABARB" occurs ')
    assert run("session", "transcript", sid)[1].splitlines()[0] == "[0:00:00] Fede: 1-nabarb 0"
    code, out, _ = run("session", "replace", sid, "NABARB", "Nab")
    assert code == 0 and out.startswith('Replaced "NABARB" with "Nab"')
    assert run("session", "transcript", sid)[1].splitlines()[0] == "[0:00:00] Fede: 1-Nab 0"
    code, out, _ = run("session", "line", sid, "L0001", "Ciao  a tutti")
    assert code == 0 and out.strip() == "L0001: Ciao a tutti"
    assert run("session", "transcript", sid)[1].splitlines()[0] == "[0:00:00] Fede: Ciao a tutti"
    code, _, err = run("session", "line", sid, "L9999", "x")
    assert code == 1 and err.strip() == "The transcript has no line L9999."
    code, _, err = run("session", "replace", sid, "  ", "x")
    assert code == 1 and err.strip() == "Write the word or phrase to replace."


def test_llm(saves: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.write import keys, llm
    from tests.unit.test_llm import FakeStore

    store = FakeStore()
    monkeypatch.setattr(keys, "_store", store)
    run("setup", "--ui-language", "en")
    assert "are off" in run("llm", "status")[1]  # a fresh install (M4-10)
    code, _, err = run("llm", "check")
    assert code == 1 and "bg3c llm on" in err
    code, out, _ = run("llm", "on")
    assert code == 0 and "claude-opus-5-5" in out
    code, _, err = run("llm", "check")
    assert code != 0 and err

    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("sk-ant-1\n"))
    assert run("llm", "key", "anthropic")[0] == 0
    assert store.data == {("BG3Chronicles", "anthropic"): "sk-ant-1"}
    code, out, _ = run("llm", "status")
    assert code == 0 and "sk-ant-1" not in out
    assert run("llm", "key", "anthropic", "--remove")[0] == 0
    assert run("llm", "key", "anthropic", "--remove")[0] == 0 and not store.data
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("two words\n"))
    assert run("llm", "key", "openai")[0] != 0

    assert run("llm", "use", "ollama", "--model", "qwen3", "--url", "http://pc:11434")[0] == 0
    code, out, _ = run("llm", "status")
    assert "qwen3" in out and "http://pc:11434" in out
    assert run("llm", "use", "ollama")[0] == 0
    assert "qwen3" in run("llm", "status")[1]  # same provider: the model stays
    assert run("llm", "use", "openai")[0] == 0
    assert "gpt-6.2-sol" in run("llm", "status")[1]
    assert run("llm", "use", "openai", "--model", "bad model")[0] != 0

    class Fake:
        provider = "openai"

        def check(self) -> llm.Check:
            return llm.Check("gpt-6.2-sol")

    monkeypatch.setattr(llm, "from_config", lambda cfg: Fake())
    code, out, _ = run("llm", "check")
    assert code == 0 and "gpt-6.2-sol" in out

    store.broken = True
    assert run("llm", "status")[0] != 0
    assert run("llm", "use", "export")[0] == 0
    code, out, _ = run("llm", "status")
    assert code == 0 and out


def test_session_journal(saves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.write import keys, llm, package
    from tests.unit.test_api_llm import FakeStore

    monkeypatch.setattr(keys, "_store", FakeStore())  # never the real Credential Manager
    from tests.unit.test_journal import FakeBackend, campaign, session

    store, sid = session(tmp_path / "j")
    campaign(store.root)
    root = str(store.root)
    run("setup", "--ui-language", "en")
    for args in (("write", sid), ("package", sid, "cronaca"), ("import", sid, "cronaca")):
        code, _, err = run("session", *args, "--campaign", root)
        assert code == 1 and "bg3c llm on" in err, args
    assert run("llm", "on")[0] == 0
    code, out, _ = run("session", "drafts", sid, "--campaign", root)
    assert code == 0 and out.strip() == "No drafts yet."
    code, _, err = run("session", "sources", sid, "--campaign", root)
    assert code == 1 and err  # no chronicle yet
    code, out, err = run("session", "write", sid, "--campaign", root)
    assert code == 1 and "claude-opus-5-5" in out and "--yes" in err
    code, _, err = run("session", "write", sid, "--yes", "--campaign", root)
    assert code == 1 and err  # no API key
    monkeypatch.setattr(llm, "from_config", lambda cfg: FakeBackend())
    code, out, _ = run("session", "write", sid, "--yes", "--campaign", root)
    assert code == 0 and "--- cronaca ---" in out and "# Reply 1" in out
    assert "cronaca.v001.md" in out and "racconto.v001.md" in out
    code, out, _ = run("session", "write", sid, "--only", "racconto", "--yes", "--campaign", root)
    assert code == 0 and "racconto.v002.md" in out
    code, out, _ = run("session", "drafts", sid, "--campaign", root)
    assert len(out.splitlines()) == 3 and "claude-opus-5-5" in out
    assert "100.0% sourced" in out.splitlines()[0] and "sourced" not in out.splitlines()[1]
    code, out, _ = run("session", "sources", sid, "--campaign", root)
    assert code == 0 and "1 of 1 claims" in out and "Without" not in out
    code, _, err = run("session", "sources", sid, "racconto.v001.md", "--campaign", root)
    assert code == 1 and "chronicle" in err
    code, _, err = run("session", "sources", sid, "cronaca.v009.md", "--campaign", root)
    assert code == 1 and "cronaca.v009.md" in err

    # the review (M2-11): an edited file as a new version, the sections, one rewritten
    from tests.unit.test_review import CHRONICLE, SectionBackend

    edited = tmp_path / "edited.md"
    edited.write_text(CHRONICLE, encoding="utf-8")
    code, out, _ = run("session", "edit", sid, "cronaca.v001.md", str(edited), "--campaign", root)
    assert code == 0 and "cronaca.v002.md" in out
    code, _, err = run("session", "edit", sid, "cronaca.v002.md", str(edited), "--campaign", root)
    assert code == 1 and "cronaca.v002.md" in err  # unchanged
    code, _, err = run("session", "edit", sid, "cronaca.v009.md", str(edited), "--campaign", root)
    assert code == 1 and "cronaca.v009.md" in err
    code, _, err = run("session", "edit", sid, "cronaca.v002.md", str(tmp_path / "none.md"),
                       "--campaign", root)  # fmt: skip
    assert code == 1 and "none.md" in err
    code, out, _ = run("session", "rewrite", sid, "cronaca.v002.md", "--campaign", root)
    assert code == 0 and "  0  Cronaca della sessione" in out and "  1    1. L'arrivo" in out
    code, out, err = run("session", "rewrite", sid, "cronaca.v002.md", "1", "--campaign", root)
    assert code == 1 and "claude-opus-5-5" in out and "--yes" in err
    code, _, err = run("session", "rewrite", sid, "cronaca.v002.md", "9", "--campaign", root)
    assert code == 1 and "9" in err
    code, _, err = run("session", "rewrite", sid, "cronaca.v009.md", "--campaign", root)
    assert code == 1 and "cronaca.v009.md" in err
    monkeypatch.setattr(llm, "from_config", lambda cfg: SectionBackend())
    assert "are off" in run("llm", "off")[1]  # reading and editing stay, rewriting does not
    code, _, err = run("session", "rewrite", sid, "cronaca.v002.md", "1", "--yes",
                       "--campaign", root)  # fmt: skip
    assert code == 1 and "bg3c llm on" in err
    for args in (("rewrite", sid, "cronaca.v002.md"), ("drafts", sid), ("sources", sid)):
        assert run("session", *args, "--campaign", root)[0] == 0, args
    run("llm", "on")
    code, out, _ = run("session", "rewrite", sid, "cronaca.v002.md", "1", "--note", "breve",
                       "--yes", "--campaign", root)  # fmt: skip
    assert code == 0 and "cronaca.v003.md" in out
    monkeypatch.setattr(llm, "from_config", lambda cfg: FakeBackend())

    run("llm", "use", "export")
    code, _, err = run("session", "rewrite", sid, "cronaca.v002.md", "1", "--campaign", root)
    assert code == 1 and "bg3c session edit" in err
    code, out, _ = run("session", "write", sid, "--campaign", root)
    assert code == 0 and "package.cronaca.v004" in out  # the run number goes on
    code, _, err = run("session", "import", sid, "cronaca", "--campaign", root)
    assert code == 1 and "risposta.md" in err
    folder = store.path(sid) / "drafts" / "package.cronaca.v004"
    reply = "\n".join(["# Imported", "## Cronaca", "- x", "- y [L9999]"])
    (folder / package.REPLY).write_text(reply, encoding="utf-8")
    code, out, _ = run("session", "import", sid, "cronaca", "--campaign", root)
    assert code == 0 and "cronaca.v004.md" in out
    code, out, _ = run("session", "sources", sid, "--campaign", root)
    assert "0 of 2 claims" in out and "line 3: x" in out and "material: L9999" in out
    code, out, _ = run("session", "package", sid, "racconto", "--campaign", root)
    assert code == 0 and "package.racconto.v005" in out
    code, _, err = run("session", "import", sid, "racconto", "--campaign", root)
    assert code == 1
    (store.root / "campaign.toml").write_text("schema_version = 99\n", encoding="utf-8")
    assert run("session", "write", sid, "--campaign", root)[0] == 1


def test_campaign_option_by_id_or_name(saves: Path, tmp_path: Path) -> None:
    """M3-06: ``--campaign`` takes a folder, or an id or a name of the library; naming one does
    not open it."""
    from bg3chronicles import config as config_mod

    run("campaign", str(tmp_path / "Onore"))
    run("campaign", str(tmp_path / "Normale"))
    imported = run("snapshot", "import", str(saves / "Player__Synthetic"), "--campaign", "Onore")
    assert imported[0] == 0, imported
    cfg = config_mod.load(config_mod.default_path())
    onore = cfg.entry_for(str(tmp_path / "Onore"))
    assert onore is not None and cfg.campaign == str(tmp_path / "Normale")  # still the open one
    listed = run("snapshot", "list", "--campaign", onore.id)[1]
    assert listed and listed == run("snapshot", "list", "--campaign", str(tmp_path / "Onore"))[1]
    assert run("snapshot", "list")[1] != listed  # the open campaign has no snapshot
    code, _, err = run("snapshot", "list", "--campaign", "Nessuna")
    assert code == 1 and err.startswith("No campaign 'Nessuna' in the library")

"""The logger's Osiris listeners against the story of a save (M4-07): the function table, the
list read from the script, the comparison, the CLI; on real saves when there are some."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bg3chronicles import signatures as S
from bg3chronicles.formats import osiris
from bg3chronicles.sessions.chronicle import KNOWN_VERSIONS
from tests.synth.save import build_save
from tests.synth.story import CALL, EVENT, story_bytes
from tests.synth.writers import lspk_bytes
from tests.unit.test_cli import run
from tests.unit.test_cli import saves as saves  # the fixture

LUA = Path(__file__).parents[2] / "legacy" / "BG3Chronicle" / "Chronicle.lua"
GAME = "4.1.1.1"
FULL = [(ls.event, EVENT, ("INTEGER",) * ls.arity) for ls in S.LISTENERS]


def save_with(path: Path, functions: list[tuple[str, int, tuple[str, ...]]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    info = json.dumps({"Game Version": GAME}).encode()
    path.write_bytes(
        lspk_bytes({"SaveInfo.json": (info, 0), "StorySave.bin": (story_bytes(functions), 1)})
    )
    return path


def patched() -> list[tuple[str, int, tuple[str, ...]]]:
    """A game where Died is gone, RollResult lost a parameter and Dying became a call."""
    out = [f for f in FULL if f[0] not in ("Died", "RollResult", "Dying")]
    return [
        *out,
        ("RollResult", EVENT, ("STRING", "CHARACTER", "REAL", "odd", "INTEGER")),
        ("Dying", CALL, ("CHARACTER",)),
    ]


def test_function_table() -> None:
    got = osiris.read_functions(
        story_bytes([("A", EVENT, ("CHARACTER", "odd")), ("B", CALL, ()), ("A", EVENT, ())])
    )
    assert got == [
        osiris.Function("A", osiris.EVENT, ("CHARACTER", "99")),
        osiris.Function("B", osiris.CALL, ()),
        osiris.Function("A", osiris.EVENT, ()),
    ]
    assert got[0].arity == 2


def test_unreadable_table() -> None:
    """Whatever does not fit is an error, never a table with nothing in it."""
    good = story_bytes([("Event", EVENT, ("INTEGER",))])
    end = good.index(b"rules and databases")
    for size in range(end):
        with pytest.raises(osiris.OsirisError):
            osiris.read_functions(good[:size])
    assert osiris.read_functions(good[:end])
    flag = good.index(b"\0", 1) + 3  # after the title and the version
    broken = {
        "format 1.16": story_bytes([("E", EVENT, ())], (1, 16)),
        "no function": story_bytes([]),
        "kind 9": story_bytes([("E", 9, ())]),
        "no function at": story_bytes([("", EVENT, ())]),
        "big endian": good[:flag] + b"\1" + good[flag + 1 :],
        "not an Osiris": b"\0Another file\0" + good,
        "no name": b"\0\xff\0" + good,
    }
    for message, data in broken.items():
        with pytest.raises(osiris.OsirisError, match=message):
            osiris.read_functions(data)


def test_listeners_are_the_scripts() -> None:
    script = S.read_script(LUA)
    assert script == S.BUILT_IN and script.version == KNOWN_VERSIONS[-1]
    assert LUA.read_text("utf-8").count('\non("') == len(script.listeners)
    assert all(ls.kinds for ls in script.listeners)


def test_parse_leaves_comments_and_other_sections_out() -> None:
    text = (
        'local function on(event, arity, fn) C.log("error", {}) end\n'
        '-- on("Old", 1, f)\n'
        'on("A", 2, function(x, y)\n    -- C.log("not_this", {})\n    C.log("a", {})\n'
        '    if x then C.log("b", {}) else C.log("a", {}) end\nend)\n'
        '-- ---------- game state ----------\nC.log("later", {})\n'
    )
    assert S.parse(text) == S.Script(None, (S.Listener("A", 2, ("a", "b")),))
    with pytest.raises(S.SignatureError, match="signatures_no_listeners"):
        S.parse("print('hello')")


def test_check_save(tmp_path: Path) -> None:
    ok = S.check_save(save_with(tmp_path / "ok.lsv", FULL))
    assert ok.game_version == GAME and ok.logger_version == KNOWN_VERSIONS[-1]
    assert not ok.problems and len(ok.findings) == len(S.LISTENERS)
    bad = {
        f.listener.event: f for f in S.check_save(save_with(tmp_path / "b.lsv", patched())).problems
    }
    assert {k: f.status for k, f in bad.items()} == {
        "Died": "missing",
        "Dying": "missing",  # the Script Extender does not capture calls
        "RollResult": "arity",
    }
    assert bad["RollResult"].found == (("STRING", "CHARACTER", "REAL", "99", "INTEGER"),)


def test_unreadable_save(tmp_path: Path) -> None:
    for name in ("synthetic", "junk"):
        path = tmp_path / f"{name}.lsv"
        if name == "junk":
            path.write_bytes(b"not a package")
        else:
            build_save(path)  # its StorySave.bin has names only
        with pytest.raises(S.SignatureError) as err:
            S.check_save(path)
        assert err.value.code == "signatures_unreadable" and err.value.params["save"] == path.name
    with pytest.raises(FileNotFoundError):
        S.check_save(tmp_path / "none.lsv")


def test_cli(saves: Path, tmp_path: Path) -> None:
    run("setup", "--ui-language", "en")
    save_with(saves / "Good" / "Good.lsv", FULL)
    save_with(saves / "Patched" / "Patched.lsv", patched())
    code, out, _ = run("logger", "check-signatures", "Good")
    assert code == 0 and "this app's own list" in out and f"game {GAME}" in out
    assert f"All {len(S.LISTENERS)} events" in out

    code, out, err = run("logger", "check-signatures", "Patched")
    assert code == 1 and err.startswith(f"3 of {len(S.LISTENERS)} events")
    assert "Died: not in the game. The log loses: died" in out
    assert "RollResult: the logger expects 6 parameters, the game has (STRING, " in out

    # the script in the game's folder is the one that runs: it comes before the app's list
    installed = tmp_path / "local/Larian Studios/Baldur's Gate 3/Script Extender/chronicle"
    installed.mkdir(parents=True)
    (installed / "Chronicle.lua").write_text(
        'C.version = "0.3.0"\non("Downed", 1, function(ch) C.log("downed", {}) end)\n', "utf-8"
    )
    code, out, _ = run("logger", "check-signatures", "Good")
    assert code == 1 and "Logger 0.3.0" in out and "loses: downed" in out
    path = str(saves / "Good" / "Good.lsv")
    assert run("logger", "check-signatures", path, "--script", str(LUA))[0] == 0

    code, _, err = run("logger", "check-signatures", "Player__Synthetic")
    assert code == 1 and "cannot be read, so nothing was checked" in err
    other = tmp_path / "other.lua"
    other.write_text("print(1)", "utf-8")
    code, _, err = run("logger", "check-signatures", "Good", "--script", str(other))
    assert code == 1 and "has no listener" in err


@pytest.mark.private
def test_real_saves(private_fixtures: Path) -> None:
    """Every event of the current logger is in the real saves; the two it dropped are not."""
    found = sorted(private_fixtures.rglob("*.lsv"))
    assert found, "no .lsv under BG3C_PRIVATE_FIXTURES"
    old = S.Script("0.3.0", (S.Listener("Downed", 1, ()), S.Listener("RollResult", 4, ())))
    for path in found:
        assert S.check_save(path).problems == ()
        assert [f.status for f in S.check_save(path, old).findings] == ["missing", "arity"]

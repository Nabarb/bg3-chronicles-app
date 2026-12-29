"""The logger's install assistant (M4-05): what is reported and the two writes, on temporary
folders only."""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import cli, config, gameprocess
from bg3chronicles import logger_install as L
from bg3chronicles.gamepaths import GameInstall
from tests.unit.test_api import AUTH, make

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def game(tmp_path: Path) -> GameInstall:
    root = tmp_path / "Baldurs Gate 3"
    (root / "bin").mkdir(parents=True)
    (root / "Data").mkdir()
    exe = root / "bin" / "bg3.exe"
    exe.write_bytes(b"")
    return GameInstall(root, "manual", exe, "4.1.1.0")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "Script Extender" / "chronicle"  # not there yet


def dll(game: GameInstall, product: str = L.EXTENDER_PRODUCT) -> None:
    """A PE file with only a version resource, as :func:`gamepaths.exe_version` reads it."""
    rsrc = ("ProductName\0" + product + "\0").encode("utf-16-le")
    head = bytearray(64)
    head[:2], head[0x3C] = b"MZ", 64
    pe = bytearray(24)
    pe[:4], pe[6] = b"PE\0\0", 1
    section = bytearray(40)
    section[:5] = b".rsrc"
    section[16:20] = len(rsrc).to_bytes(4, "little")
    section[20:24] = (128).to_bytes(4, "little")
    (game.root / "bin" / L.EXTENDER_DLL).write_bytes(bytes(head + pe + section) + rsrc)


def settings(game: GameInstall) -> Path:
    return game.root / "bin" / L.SETTINGS


def old_script(version: str) -> bytes:
    ours = L.script_version(L.shipped())
    assert ours
    return L.shipped().replace(ours.encode(), version.encode())


def leftovers(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.suffix in (".bak", ".bg3c-tmp"))


# --------------------------------------------------------------------------- what is shipped


def test_shipped_files_are_the_repository_ones() -> None:
    assert L.shipped_dir() == ROOT / "legacy" / "BG3Chronicle"
    assert L.script_version(L.shipped())
    line = L.bootstrap_line()
    assert line.startswith("local s = Ext.IO.LoadFile(") and "\n" not in line
    build = (ROOT / "packaging" / "build.py").read_text("utf-8")
    project = (ROOT / "pyproject.toml").read_text("utf-8")
    for name in (L.SCRIPT, L.BOOTSTRAP):  # in the frozen app and in the wheel
        assert name in build and f'"bg3chronicles/logger/{name}"' in project


def test_shipped_dir_of_the_packaged_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "logger").mkdir()
    monkeypatch.setattr(L, "__file__", str(tmp_path / "logger_install.py"))
    assert L.shipped_dir() == tmp_path.resolve() / "logger"


def test_version_of_an_unknown_script() -> None:
    assert L.script_version(b"print('hello')") is None


# --------------------------------------------------------------------------- status


def test_nothing_there(root: Path) -> None:
    s = L.status(None, None, False)
    assert (s.game, s.extender, s.script, s.console) == (None, "missing", "missing", "missing")
    assert not s.ready and s.bin is s.script_path is s.settings_path is None
    assert L.status(None, root, False).script_path == str(root / L.SCRIPT)
    assert not root.exists()  # looking creates nothing


def test_extender(game: GameInstall, root: Path) -> None:
    assert L.status(game, root, False).extender == "missing"
    dll(game, "Another mod")
    assert L.status(game, root, False).extender == "other"
    dll(game)
    assert L.status(game, root, False).extender == "present"


@pytest.mark.parametrize(
    ("data", "state", "version"),
    [
        (None, "missing", None),
        (b"-- no version", "outdated", None),
        (old_script("0.1.0"), "outdated", "0.1.0"),
        (old_script("99.0.0"), "newer", "99.0.0"),
        (L.shipped() + b"-- mine\n", "different", L.script_version(L.shipped())),
        (L.shipped(), "current", L.script_version(L.shipped())),
        (L.shipped().replace(b"\n", b"\r\n"), "current", L.script_version(L.shipped())),
    ],
)
def test_script_states(root: Path, data: bytes | None, state: str, version: str | None) -> None:
    if data is not None:
        root.mkdir(parents=True)
        (root / L.SCRIPT).write_bytes(data)
    s = L.status(None, root, False)
    assert (s.script, s.script_version) == (state, version)


@pytest.mark.parametrize(
    ("text", "state"),
    [
        ("", "off"),
        ("{}", "off"),
        ('{"CreateConsole": false}', "off"),
        ('{"CreateConsole": "true"}', "off"),  # Script Extender wants a boolean
        ('{"CreateConsole": true}', "on"),
        ('\ufeff{"CreateConsole": true}', "on"),
        ('{"CreateConsole": true,}', "broken"),
        ('{"CreateConsole": true} // comment', "broken"),
        ("[true]", "broken"),
        ('{"A": NaN}', "broken"),
        ('{"A": 1, "A": 2}', "broken"),
        ("[" * 200_000, "broken"),
    ],
)
def test_console_states(game: GameInstall, text: str, state: str) -> None:
    settings(game).write_text(text, "utf-8")
    s = L.status(game, None, False)
    assert s.console == state and bool(s.settings_error) == (state == "broken")


def test_unreadable_files(game: GameInstall, root: Path) -> None:
    (root / L.SCRIPT).mkdir(parents=True)  # a folder where the file should be
    settings(game).mkdir()
    s = L.status(game, root, False)
    assert (s.script, s.console) == ("different", "broken")
    with pytest.raises(L.LoggerInstallError) as err:
        L.install_script(root, False)
    assert err.value.code == "logger_write_failed"


def test_ready(game: GameInstall, root: Path) -> None:
    dll(game)
    assert not L.status(game, root, False).ready
    L.install_script(root, False)
    assert L.status(game, root, False).ready  # the console can be opened by hand
    settings(game).write_text("{", "utf-8")
    assert not L.status(game, root, False).ready


# --------------------------------------------------------------------------- the writes


def test_install_then_update(root: Path) -> None:
    done = L.install_script(root, False)
    assert done.changed and done.backup is None
    assert (root / L.SCRIPT).read_bytes() == L.shipped()
    assert not L.install_script(root, False).changed and leftovers(root) == []

    for _ in range(2):  # twice in the same second: two backups
        (root / L.SCRIPT).write_bytes(old_script("0.1.0"))
        done = L.install_script(root, False)
        assert done.backup and done.backup.read_bytes() == old_script("0.1.0")
    assert (root / L.SCRIPT).read_bytes() == L.shipped()
    assert len(leftovers(root)) == 2


def test_console_created(game: GameInstall) -> None:
    done = L.enable_console(game, False)
    assert done.changed and done.backup is None
    assert json.loads(settings(game).read_text("utf-8")) == {"CreateConsole": True}
    assert not L.enable_console(game, False).changed and leftovers(game.root / "bin") == []


def test_console_amended_keeps_the_rest(game: GameInstall) -> None:
    before = (
        '{\r\n  "LogDirectory": "C:\\\\Diari\\\\perché",\r\n  "CreateConsole": false,\r\n'
        '  "Unknown": {"a": [1, 2.5, null]},\r\n  "EnableAchievements": true\r\n}'
    )
    settings(game).write_bytes(before.encode("utf-8"))
    done = L.enable_console(game, False)
    assert done.backup and done.backup.read_bytes() == before.encode("utf-8")
    raw = settings(game).read_bytes().decode("utf-8")
    old, new = json.loads(before), json.loads(raw)
    assert new == {**old, "CreateConsole": True} and list(new) == list(old)
    assert '\r\n  "LogDirectory"' in raw and "perché" in raw


@pytest.mark.parametrize("text", [b"{", b"\xff\xfe{\0", b"[]", b'{"a": "\\ud800"}'])
def test_console_refuses_what_it_cannot_read(game: GameInstall, text: bytes) -> None:
    settings(game).write_bytes(text)
    with pytest.raises(L.LoggerInstallError) as err:
        L.enable_console(game, False)
    assert err.value.code == "logger_settings_broken" and err.value.params["detail"]
    assert settings(game).read_bytes() == text and leftovers(game.root / "bin") == []


def test_refusals(game: GameInstall, root: Path) -> None:
    for code, write in (
        ("logger_game_running", lambda: L.install_script(root, True)),
        ("logger_game_running", lambda: L.enable_console(game, True)),
        ("logger_no_folder", lambda: L.install_script(None, False)),
        ("game_not_found", lambda: L.enable_console(None, False)),
    ):
        with pytest.raises(L.LoggerInstallError) as err:
            write()
        assert err.value.code == code
    assert not root.exists() and not settings(game).exists()


def test_failed_write_leaves_the_original(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root.mkdir(parents=True)
    (root / L.SCRIPT).write_bytes(old_script("0.1.0"))

    def refuse(src: Any, dst: Any) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(L.LoggerInstallError) as err:
        L.install_script(root, False)
    assert err.value.params == {"path": str(root / L.SCRIPT), "detail": "Permission denied"}
    assert (root / L.SCRIPT).read_bytes() == old_script("0.1.0") and leftovers(root) == []


# --------------------------------------------------------------------------- the game's process


def test_running_since(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gameprocess, "_processes", lambda: [(1, "explorer.exe"), (2, "BG3.exe")])
    monkeypatch.setattr(gameprocess, "_started", lambda pid: None)
    assert gameprocess.running_since() == 0.0  # runs, though Windows does not say since when
    monkeypatch.setattr(gameprocess, "_started", lambda pid: 5.0)
    assert gameprocess.running_since() == 5.0
    monkeypatch.setattr(gameprocess, "_processes", lambda: [(1, "explorer.exe")])
    assert gameprocess.running_since() is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows processes")
def test_running_since_asks_windows() -> None:
    me = next(name for pid, name in gameprocess._processes() if pid == os.getpid())
    assert gameprocess.running_since([me])


# --------------------------------------------------------------------------- API and CLI


def test_api(tmp_path: Path, game: GameInstall, root: Path) -> None:
    dll(game)
    running: list[float | None] = [None]
    client, _ = make(tmp_path, locate_game=lambda _m: game, chronicle_root=lambda: root,
                     game_since=lambda: running[0])  # fmt: skip
    with client as c:
        assert c.get("/api/logger/setup").status_code == 401
        got = c.get("/api/logger/setup", headers=AUTH).json()
        assert (got["ready"], got["extender"], got["script"]) == (False, "present", "missing")
        assert got["bootstrap"] == L.bootstrap_line() and got["extender_url"] == L.EXTENDER_URL

        running[0] = 0.0
        assert c.get("/api/logger/setup", headers=AUTH).json()["game_running"]
        for what in ("script", "console"):
            r = c.post(f"/api/logger/setup/{what}", headers=AUTH)
            assert r.status_code == 409 and r.json()["error"]["code"] == "logger_game_running"
        assert not root.exists()

        running[0] = None
        root.mkdir(parents=True)
        (root / L.SCRIPT).write_bytes(old_script("0.1.0"))
        done = c.post("/api/logger/setup/script", headers=AUTH).json()
        assert done["changed"] and Path(done["backup"]).is_file()
        assert done["setup"]["script"] == "current" and done["setup"]["ready"]
        done = c.post("/api/logger/setup/console", headers=AUTH).json()
        assert done["backup"] is None and done["setup"]["console"] == "on"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The CLI with no game, on temporary folders; returns the logger's folder."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(cli, "locate_game", lambda manual: None)
    monkeypatch.setattr(cli, "game_running", lambda: False)
    monkeypatch.setattr(cli, "system_language", lambda: "en")
    return (
        tmp_path / "local" / "Larian Studios" / "Baldur's Gate 3" / "Script Extender" / "chronicle"
    )


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return cli.main(["logger", *argv], out=out, err=err), out.getvalue(), err.getvalue()


def test_cli(home: Path, game: GameInstall, monkeypatch: pytest.MonkeyPatch) -> None:
    code, out, _ = run("status")
    assert code == 0 and "Game: not found" in out and L.EXTENDER_URL in out
    assert "Chronicle.lua: not installed" in out and "Enter" not in out
    code, _, err = run("install")
    assert code == 1 and "Game not found" in err and not home.exists()
    code, out, _ = run("install", "--script-only")
    assert code == 0 and "Written: " in out and (home / L.SCRIPT).is_file()

    monkeypatch.setattr(cli, "locate_game", lambda manual: game)
    dll(game)
    (home / L.SCRIPT).write_bytes(old_script("0.1.0"))
    settings(game).write_text("{", "utf-8")
    code, out, err = run("install")  # nothing is half done
    assert code == 1 and "cannot be read" in err
    assert (home / L.SCRIPT).read_bytes() == old_script("0.1.0")
    settings(game).unlink()

    monkeypatch.setattr(cli, "game_running", lambda: True)
    code, _, err = run("install")
    assert code == 1 and "The game is running" in err
    monkeypatch.setattr(cli, "game_running", lambda: False)
    code, out, _ = run("install")
    assert code == 0 and "is kept as" in out and "opens with the game" in out
    assert L.bootstrap_line() in out
    assert "Already in place" in run("install")[1]


# ----------------------------------------------------------------------------- by hand


def test_folders_to_open_by_hand(game: GameInstall, root: Path) -> None:
    assert (L.folder("shipped", None, None) / L.SCRIPT).is_file()
    assert L.folder("settings", game, None) == game.root / "bin"
    assert L.folder("script", None, root) == root.parents[1]  # the closest there is
    assert not root.exists()
    root.mkdir(parents=True)
    assert L.folder("script", None, root) == root
    with pytest.raises(L.LoggerInstallError, match="game_not_found"):
        L.folder("settings", None, root)
    with pytest.raises(L.LoggerInstallError, match="logger_no_folder"):
        L.folder("script", game, None)


def test_by_hand_in_the_api(
    tmp_path: Path, game: GameInstall, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    c, ctx = make(tmp_path, locate_game=lambda _m: game, chronicle_root=lambda: root)
    with c:
        assert c.get("/api/setup/status", headers=AUTH).json()["logger_manual"] is False
        done = c.put("/api/setup/config", headers=AUTH, json={"logger_manual": True}).json()
        assert done["logger_manual"] is True and ctx.config.logger_manual
        assert c.get("/api/logger/setup", headers=AUTH).json()["script_folder"] == str(root)
        for what in ("shipped", "script", "settings"):
            r = c.post("/api/logger/setup/open", headers=AUTH, json={"what": what})
            assert r.status_code == 204
        assert opened == [L.shipped_dir(), root.parents[1], game.root / "bin"]
        assert not root.exists() and not settings(game).exists()
        bad = c.post("/api/logger/setup/open", headers=AUTH, json={"what": "C:/Windows"})
        assert bad.status_code == 422
        ctx.chronicle_root = lambda: None
        r = c.post("/api/logger/setup/open", headers=AUTH, json={"what": "script"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "logger_no_folder"


def test_the_choice_is_kept(tmp_path: Path) -> None:
    config.save(config.Config(logger_manual=True), tmp_path / "c.toml")
    assert config.load(tmp_path / "c.toml").logger_manual is True

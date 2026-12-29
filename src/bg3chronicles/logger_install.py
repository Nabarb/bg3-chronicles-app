"""Setting up the Chronicle logger (M4-05): what is there, what is missing, and the two files the
app may write.

Four things are needed on the PC that hosts, and nowhere else:

- the game (:mod:`bg3chronicles.gamepaths`);
- **Script Extender**: ``bin\\DWrite.dll``, recognized by its version resource. The app never
  downloads or installs it, it only links to :data:`EXTENDER_URL`;
- **the script**, ``Chronicle.lua`` in ``%LOCALAPPDATA%\\Larian Studios\\Baldur's Gate 3\\Script
  Extender\\chronicle``. The app ships its own copy (:func:`shipped`);
- **the Script Extender console**, where the bootstrap line is pasted after every load. With
  ``"CreateConsole": true`` in ``bin\\ScriptExtenderSettings.json`` it opens with the game. The
  file is optional: Ctrl+F12 in the game opens the console as well.

:func:`install_script` and :func:`enable_console` are the only code of the app that writes in the
game's folders. They run only when the user asks, never while the game is running, replace a file
in one step and keep the file they replace next to it (``<name>.<date>-<time>.bak``). Every other
setting in the JSON stays. A settings file that Script Extender itself could not read (it is
strict JSON, a comment is enough) is refused, never repaired or overwritten.
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime
import json
import os
import re
from pathlib import Path
from typing import Any, Literal

from bg3chronicles.gamepaths import GameInstall, exe_version

SCRIPT = "Chronicle.lua"
BOOTSTRAP = "console_bootstrap.lua"
SETTINGS = "ScriptExtenderSettings.json"
CONSOLE = "CreateConsole"
EXTENDER_DLL = "DWrite.dll"
EXTENDER_PRODUCT = "BG3 Script Extender"
EXTENDER_URL = "https://github.com/Norbyte/bg3se/releases"

ExtenderState = Literal["present", "other", "missing"]
ScriptState = Literal["missing", "outdated", "different", "newer", "current"]
ConsoleState = Literal["on", "off", "missing", "broken"]

_VERSION = re.compile(rb'^\s*C\.version\s*=\s*"([^"\r\n]+)"', re.M)
_INDENT = re.compile(r'\{\r?\n([ \t]+)"')


class LoggerInstallError(Exception):
    """A refusal or a failed write, as a code with parameters."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


# --------------------------------------------------------------------------- shipped files


def shipped_dir() -> Path:
    """Where the app's own copy is: ``logger/`` in the installed or frozen package, else the one
    source in the repository."""
    here = Path(__file__).resolve()
    packaged = here.parent / "logger"
    return packaged if packaged.is_dir() else here.parents[2] / "legacy" / "BG3Chronicle"


def shipped() -> bytes:
    return (shipped_dir() / SCRIPT).read_bytes()


def bootstrap_line() -> str:
    """The line to paste in the console: the only one of the file that is not a comment."""
    text = (shipped_dir() / BOOTSTRAP).read_text(encoding="utf-8")
    return next(ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("--"))


def script_version(data: bytes) -> str | None:
    m = _VERSION.search(data)
    return m.group(1).decode("utf-8", "replace") if m else None


# --------------------------------------------------------------------------- what is there


@dataclasses.dataclass(frozen=True)
class Status:
    game: str | None  # the game's folder
    game_running: bool
    extender: ExtenderState
    bin: str | None  # where DWrite.dll goes
    script: ScriptState
    script_folder: str | None
    script_path: str | None
    script_version: str | None  # of the installed script
    shipped_version: str | None
    console: ConsoleState
    settings_path: str | None
    settings_error: str | None  # why the settings file cannot be read
    bootstrap: str
    extender_url: str = EXTENDER_URL

    @property
    def ready(self) -> bool:
        """Nothing keeps the logger from being started. The console may still be off: it can be
        opened by hand. A broken settings file stops Script Extender itself."""
        return (
            self.extender == "present"
            and self.script not in ("missing", "outdated")
            and self.console != "broken"
        )


def status(game: GameInstall | None, root: Path | None, running: bool) -> Status:
    """``root`` is the logger's folder (:func:`bg3chronicles.sessions.chronicle.default_root`).
    Only reads."""
    bin_dir = game.root / "bin" if game else None
    script, installed = _script_state(root)
    console, error = _console_state(bin_dir)
    return Status(
        game=str(game.root) if game else None,
        game_running=running,
        extender=_extender_state(bin_dir),
        bin=str(bin_dir) if bin_dir else None,
        script=script,
        script_folder=str(root) if root else None,
        script_path=str(root / SCRIPT) if root else None,
        script_version=installed,
        shipped_version=script_version(shipped()),
        console=console,
        settings_path=str(bin_dir / SETTINGS) if bin_dir else None,
        settings_error=error,
        bootstrap=bootstrap_line(),
    )


def _extender_state(bin_dir: Path | None) -> ExtenderState:
    dll = bin_dir / EXTENDER_DLL if bin_dir else None
    if dll is None or not dll.is_file():
        return "missing"
    return "present" if exe_version(dll, "ProductName") == EXTENDER_PRODUCT else "other"


def _script_state(root: Path | None) -> tuple[ScriptState, str | None]:
    if root is None:
        return "missing", None
    try:
        data = _read(root / SCRIPT)
    except OSError:
        return "different", None
    if data is None:
        return "missing", None
    ours, version = shipped(), script_version(data)
    if _text(data) == _text(ours):
        return "current", version
    mine, theirs = _number(script_version(ours)), _number(version)
    if theirs == mine:
        return "different", version
    return ("outdated" if theirs < mine else "newer"), version


def _console_state(bin_dir: Path | None) -> tuple[ConsoleState, str | None]:
    if bin_dir is None:
        return "missing", None
    try:
        raw = _read(bin_dir / SETTINGS)
        if raw is None:
            return "missing", None
        return ("on" if _parse(raw).get(CONSOLE) is True else "off"), None
    except (OSError, ValueError) as err:
        return "broken", str(err)


def _text(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _number(version: str | None) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version or ""))


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _parse(raw: bytes) -> dict[str, Any]:
    """The settings, read as strictly as Script Extender does; ``ValueError`` when it could not.
    A name written twice is refused too: rewriting the file would lose one of the two."""

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out = dict(pairs)
        if len(out) != len(pairs):
            raise ValueError("a setting is written twice")
        return out

    def constant(name: str) -> Any:
        raise ValueError(f"{name} is not JSON")

    text = raw.decode("utf-8-sig")
    if not text.strip():
        return {}  # an empty file means no settings
    try:
        data = json.loads(text, object_pairs_hook=unique, parse_constant=constant)
    except RecursionError as err:
        raise ValueError("nested too deeply") from err
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def _render(settings: dict[str, Any], raw: bytes) -> bytes:
    """``settings`` with the indentation and line endings of the file they come from."""
    text = raw.decode("utf-8-sig")
    m = _INDENT.search(text)
    out = json.dumps(settings, indent=m.group(1) if m else 4, ensure_ascii=False, allow_nan=False)
    out += "\n"
    return (out.replace("\n", "\r\n") if "\r\n" in text else out).encode("utf-8")


# --------------------------------------------------------------------------- by hand


def folder(what: Literal["shipped", "script", "settings"], game: GameInstall | None,
           root: Path | None) -> Path:  # fmt: skip
    """The folder to show to a user who copies the files by hand: the app's own script, the
    logger's folder (the closest one there is, when it must still be made) or the game's
    ``bin``. Nothing is created."""
    if what == "shipped":
        return shipped_dir()
    if what == "settings":
        if game is None:
            raise LoggerInstallError("game_not_found")
        return game.root / "bin"
    found = next((p for p in (root, *root.parents) if p.is_dir()), None) if root else None
    if found is None:
        raise LoggerInstallError("logger_no_folder")
    return found


# --------------------------------------------------------------------------- the two writes


@dataclasses.dataclass(frozen=True)
class Written:
    path: Path
    changed: bool  # False: it was already as wanted, nothing was written
    backup: Path | None = None


def install_script(root: Path | None, running: bool) -> Written:
    """Put the app's ``Chronicle.lua`` in the logger's folder, whatever version is there."""
    _not_running(running)
    if root is None:
        raise LoggerInstallError("logger_no_folder")
    path, ours = root / SCRIPT, shipped()
    old = _current(path)
    if old is not None and _text(old) == _text(ours):
        return Written(path, False)
    return Written(path, True, _replace(path, ours, old))


def enable_console(game: GameInstall | None, running: bool) -> Written:
    """Set ``CreateConsole`` in the Script Extender settings, creating the file if needed."""
    _not_running(running)
    if game is None:
        raise LoggerInstallError("game_not_found")
    path = game.root / "bin" / SETTINGS
    old = _current(path)
    try:
        settings = _parse(old or b"")
        if settings.get(CONSOLE) is True:
            return Written(path, False)
        data = _render({**settings, CONSOLE: True}, old or b"")
    except ValueError as err:
        raise LoggerInstallError("logger_settings_broken", path=str(path), detail=str(err)) from err
    return Written(path, True, _replace(path, data, old))


def _not_running(running: bool) -> None:
    if running:
        raise LoggerInstallError("logger_game_running")


def _current(path: Path) -> bytes | None:
    try:
        return _read(path)
    except OSError as err:
        raise _failed(path, err) from err


def _failed(path: Path, err: OSError) -> LoggerInstallError:
    return LoggerInstallError("logger_write_failed", path=str(path), detail=err.strerror or "")


def _replace(path: Path, data: bytes, old: bytes | None) -> Path | None:
    """Write ``data`` at ``path`` in one step; ``old``, what was there, goes to a backup first."""
    backup = None
    tmp = path.with_name(path.name + ".bg3c-tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if old is not None:
            backup = _backup(path, old)
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError as err:
        for leftover in (tmp, backup):  # the original is untouched
            if leftover is not None:
                with contextlib.suppress(OSError):
                    leftover.unlink(missing_ok=True)
        raise _failed(path, err) from err
    return backup


def _backup(path: Path, old: bytes) -> Path:
    stamp = f"{datetime.datetime.now():%Y%m%d-%H%M%S}"
    n = 1
    while True:
        target = path.with_name(f"{path.name}.{stamp}{f'-{n}' if n > 1 else ''}.bak")
        try:
            with open(target, "xb") as f:
                f.write(old)
            return target
        except FileExistsError:
            n += 1

"""Find the BG3 installation, its version and the save folder.

Everything that touches the system is injectable: the Windows registry is a function
``(key, value) -> str | None`` and the environment a mapping, so the search runs on a fake
file system in tests (also on Linux). Nothing here writes anywhere.
"""

from __future__ import annotations

import os
import re
import struct
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

STEAM_APP_ID = "1086940"
GOG_GAME_ID = "1456460669"
GAME_EXES = ("bg3.exe", "bg3_dx11.exe")
SAVEGAMES_SUBDIR = (
    "Larian Studios",
    "Baldur's Gate 3",
    "PlayerProfiles",
    "Public",
    "Savegames",
    "Story",
)

RegistryLookup = Callable[[str, str], str | None]
Source = Literal["manual", "steam", "gog"]


@dataclass(frozen=True)
class GameInstall:
    root: Path
    source: Source
    exe: Path
    version: str | None

    @property
    def data(self) -> Path:
        return self.root / "Data"

    @property
    def localization(self) -> Path:
        return self.root / "Data" / "Localization"


# --------------------------------------------------------------------------- registry


def windows_registry(key: str, value: str) -> str | None:
    """Read ``value`` from ``key`` (``HKCU\\...`` or ``HKLM\\...``); ``None`` if missing."""
    if sys.platform != "win32":
        return None
    import winreg

    hive_name, _, sub = key.partition("\\")
    hives = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    hive = hives.get(hive_name)
    if hive is None:
        return None
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ) as k:
            v, _ = winreg.QueryValueEx(k, value)
    except OSError:
        return None
    return str(v)


# --------------------------------------------------------------------------- Steam

_VDF_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def parse_vdf(text: str) -> dict[str, Any]:
    """Parse Valve KeyValues text (``libraryfolders.vdf``, ``*.acf``) into nested dicts."""
    root: dict[str, Any] = {}
    stack = [root]
    key: str | None = None
    for m in _VDF_TOKEN.finditer(text):
        s, brace = m.group(1), m.group(2)
        if brace == "{":
            child: dict[str, Any] = {}
            stack[-1][key or ""] = child
            stack.append(child)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        else:
            s = re.sub(r"\\(.)", r"\1", s)
            if key is None:
                key = s
            else:
                stack[-1][key] = s
                key = None
    return root


def _read_text(p: Path) -> str | None:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def steam_roots(registry: RegistryLookup) -> list[Path]:
    """Steam installation folders named in the registry (deduplicated, in order)."""
    found = [
        registry(r"HKCU\Software\Valve\Steam", "SteamPath"),
        registry(r"HKLM\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        registry(r"HKLM\SOFTWARE\Valve\Steam", "InstallPath"),
    ]
    return _unique(Path(p) for p in found if p)


def steam_libraries(steam_root: Path) -> list[Path]:
    """Library folders listed in ``steamapps/libraryfolders.vdf``, the Steam root first."""
    libs = [steam_root]
    text = _read_text(steam_root / "steamapps" / "libraryfolders.vdf")
    if text:
        folders = parse_vdf(text).get("libraryfolders", {})
        for entry in folders.values():
            if isinstance(entry, dict) and entry.get("path"):
                libs.append(Path(entry["path"]))
    return _unique(libs)


def _steam_game_in(library: Path) -> Path | None:
    apps = library / "steamapps"
    installdir = "Baldurs Gate 3"
    manifest = _read_text(apps / f"appmanifest_{STEAM_APP_ID}.acf")
    if manifest:
        installdir = parse_vdf(manifest).get("AppState", {}).get("installdir") or installdir
    candidate = apps / "common" / installdir
    return candidate if is_game_dir(candidate) else None


def find_steam_game(registry: RegistryLookup) -> Path | None:
    for base in ("HKLM\\SOFTWARE", "HKLM\\SOFTWARE\\WOW6432Node"):
        loc = registry(
            f"{base}\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Steam App {STEAM_APP_ID}",
            "InstallLocation",
        )
        if loc and is_game_dir(Path(loc)):
            return Path(loc)
    for root in steam_roots(registry):
        for lib in steam_libraries(root):
            game = _steam_game_in(lib)
            if game:
                return game
    return None


# --------------------------------------------------------------------------- GOG


def find_gog_game(registry: RegistryLookup) -> Path | None:
    for base in ("HKLM\\SOFTWARE\\WOW6432Node", "HKLM\\SOFTWARE"):
        loc = registry(f"{base}\\GOG.com\\Games\\{GOG_GAME_ID}", "path")
        if loc and is_game_dir(Path(loc)):
            return Path(loc)
    return None


# --------------------------------------------------------------------------- game folder


def game_exe(root: Path) -> Path | None:
    for name in GAME_EXES:
        exe = root / "bin" / name
        if exe.is_file():
            return exe
    return None


def is_game_dir(root: Path) -> bool:
    """True when ``root`` looks like a BG3 installation (``bin/bg3*.exe`` and ``Data/``)."""
    return game_exe(root) is not None and (root / "Data").is_dir()


def find_game(
    manual: str | os.PathLike[str] | None = None,
    registry: RegistryLookup = windows_registry,
) -> GameInstall | None:
    """Locate the game: a manual path first (if valid), then Steam, then GOG."""
    candidates: list[tuple[Source, Path | None]] = []
    if manual:
        candidates.append(("manual", Path(manual)))
    candidates.append(("steam", find_steam_game(registry)))
    candidates.append(("gog", find_gog_game(registry)))
    for source, root in candidates:
        if root is not None and is_game_dir(root):
            exe = game_exe(root)
            assert exe is not None
            return GameInstall(root, source, exe, exe_version(exe))
    return None


# --------------------------------------------------------------------------- saves


def savegames_dir(env: Mapping[str, str] = os.environ) -> Path | None:
    """The single-player save folder under ``%LOCALAPPDATA%``, if it exists."""
    base = env.get("LOCALAPPDATA")
    if not base:
        return None
    p = Path(base).joinpath(*SAVEGAMES_SUBDIR)
    return p if p.is_dir() else None


# --------------------------------------------------------------------------- version


def exe_version(exe: str | os.PathLike[str], key: str = "ProductVersion") -> str | None:
    """Read a version string (``ProductVersion`` by default) from a PE file's resources.

    BG3 keeps its real version (e.g. ``4.1.1.7631656``) only in the string table: the fixed
    numeric fields say ``1.0.0.0``. Only the ``.rsrc`` section is read.
    """
    try:
        with open(exe, "rb") as f:
            mz = f.read(64)
            if len(mz) < 64 or mz[:2] != b"MZ":
                return None
            (pe,) = struct.unpack_from("<I", mz, 0x3C)
            f.seek(pe)
            hdr = f.read(24)
            if hdr[:4] != b"PE\0\0":
                return None
            nsec, opt = struct.unpack_from("<H", hdr, 6)[0], struct.unpack_from("<H", hdr, 20)[0]
            f.seek(pe + 24 + opt)
            table = f.read(40 * nsec)
            for i in range(nsec):
                sec = table[i * 40 : i * 40 + 40]
                if sec[:8].rstrip(b"\0") == b".rsrc":
                    size, ptr = struct.unpack_from("<II", sec, 16)
                    f.seek(ptr)
                    return version_string(f.read(size), key)
    except (OSError, struct.error):
        return None
    return None


def version_string(rsrc: bytes, key: str = "ProductVersion") -> str | None:
    """Find ``key`` in a version resource (UTF-16 ``String`` entry) and return its value."""
    needle = (key + "\0").encode("utf-16-le")
    i = rsrc.find(needle)
    while i != -1 and i % 2:
        i = rsrc.find(needle, i + 1)
    if i == -1:
        return None
    j = i + len(needle)
    while rsrc[j : j + 2] == b"\0\0":
        j += 2
    end = j
    while end + 1 < len(rsrc) and rsrc[end : end + 2] != b"\0\0":
        end += 2
    value = rsrc[j:end].decode("utf-16-le", "replace").strip()
    return value or None


def _unique(paths: Iterable[Path]) -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    for p in paths:
        k = os.path.normcase(os.path.normpath(p))
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out

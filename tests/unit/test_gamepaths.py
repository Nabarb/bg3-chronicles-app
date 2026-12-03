"""Game and save folder detection on a fake file system with a fake registry."""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

import pytest

from bg3chronicles import gamepaths as gp

VERSION = "4.1.1.7631656"


def pe_bytes(strings: dict[str, str], section: bytes = b".rsrc") -> bytes:
    """A tiny PE file whose resource section holds UTF-16 version strings."""
    rsrc = bytearray(8)
    for key, value in strings.items():
        rsrc += struct.pack("<HHH", 0, len(value) + 1, 1)
        rsrc += (key + "\0").encode("utf-16-le")
        rsrc += bytes(-len(rsrc) % 4)
        rsrc += (value + "\0").encode("utf-16-le")
        rsrc += bytes(-len(rsrc) % 4)
    pe_off, opt = 64, 0
    header = bytearray(64)
    header[:2] = b"MZ"
    struct.pack_into("<I", header, 0x3C, pe_off)
    coff = b"PE\0\0" + struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, opt, 0x22)
    data_ptr = pe_off + 24 + opt + 40
    sec = section.ljust(8, b"\0") + struct.pack("<IIII", len(rsrc), 0x1000, len(rsrc), data_ptr)
    sec += bytes(16)
    return bytes(header) + coff + sec + bytes(rsrc)


def make_game(root: Path, exe: str = "bg3.exe", version: str | None = VERSION) -> Path:
    (root / "bin").mkdir(parents=True)
    (root / "Data" / "Localization").mkdir(parents=True)
    strings = {"FileVersion": "1.0.0.0"}
    if version:
        strings["ProductVersion"] = version
    (root / "bin" / exe).write_bytes(pe_bytes(strings))
    return root


def registry(values: dict[tuple[str, str], str]) -> gp.RegistryLookup:
    return lambda key, value: values.get((key, value))


EMPTY = registry({})
UNINSTALL = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 1086940"


# --------------------------------------------------------------------------- VDF


def test_parse_vdf() -> None:
    text = r"""
    "libraryfolders"
    {
        "0" { "path" "C:\\Program Files (x86)\\Steam" "apps" { "1086940" "123" } }
        "1" { "path" "D:\\Games \"Steam\"" }
    }
    } "dangling"
    """
    d = gp.parse_vdf(text)
    lf = d["libraryfolders"]
    assert lf["0"]["path"] == r"C:\Program Files (x86)\Steam"
    assert lf["0"]["apps"] == {"1086940": "123"}
    assert lf["1"]["path"] == 'D:\\Games "Steam"'


# --------------------------------------------------------------------------- Steam


def test_steam_from_uninstall_key(tmp_path: Path) -> None:
    game = make_game(tmp_path / "Baldurs Gate 3")
    found = gp.find_game(registry=registry({(UNINSTALL, "InstallLocation"): str(game)}))
    assert found is not None
    assert (found.root, found.source, found.version) == (game, "steam", VERSION)
    assert found.data == game / "Data" and found.localization == game / "Data" / "Localization"


def esc(p: Path) -> str:
    return str(p).replace("\\", "\\\\")


def test_steam_from_library_folders(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    lib2 = tmp_path / "Library 2"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text(
        f'"libraryfolders" {{ "0" {{ "path" "{esc(steam)}" }} '
        f'"1" {{ "path" "{esc(lib2)}" }} "x" "y" }}',
        encoding="utf-8",
    )
    (lib2 / "steamapps").mkdir(parents=True)
    (lib2 / "steamapps" / "appmanifest_1086940.acf").write_text(
        '"AppState" { "appid" "1086940" "installdir" "BG3 custom" }', encoding="utf-8"
    )
    game = make_game(lib2 / "steamapps" / "common" / "BG3 custom", exe="bg3_dx11.exe")
    reg = registry({
        (UNINSTALL, "InstallLocation"): str(tmp_path / "gone"),  # stale: ignored
        (r"HKCU\Software\Valve\Steam", "SteamPath"): str(steam),
        (r"HKLM\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"): str(steam),
    })  # fmt: skip
    assert gp.steam_roots(reg) == [steam]
    assert gp.steam_libraries(steam) == [steam, lib2]
    found = gp.find_game(registry=reg)
    assert found is not None
    assert found.root == game and found.exe.name == "bg3_dx11.exe"


def test_steam_library_without_vdf_or_game(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    steam.mkdir()
    reg = registry({(r"HKLM\SOFTWARE\Valve\Steam", "InstallPath"): str(steam)})
    assert gp.steam_libraries(steam) == [steam]
    assert gp.find_steam_game(reg) is None


# --------------------------------------------------------------------------- GOG and manual


def test_gog(tmp_path: Path) -> None:
    game = make_game(tmp_path / "GOG Games" / "Baldurs Gate 3")
    reg = registry({(r"HKLM\SOFTWARE\GOG.com\Games\1456460669", "path"): str(game)})
    found = gp.find_game(registry=reg)
    assert found is not None and found.source == "gog"


def test_manual_path_wins_when_valid(tmp_path: Path) -> None:
    manual = make_game(tmp_path / "manual")
    steam = make_game(tmp_path / "steam")
    reg = registry({(UNINSTALL, "InstallLocation"): str(steam)})
    found = gp.find_game(manual, registry=reg)
    assert found is not None and (found.source, found.root) == ("manual", manual)
    found = gp.find_game(tmp_path / "not-a-game", registry=reg)
    assert found is not None and found.source == "steam"


def test_nothing_found(tmp_path: Path) -> None:
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "bg3.exe").write_bytes(b"MZ")  # no Data folder
    assert not gp.is_game_dir(tmp_path)
    assert gp.find_game(tmp_path, registry=EMPTY) is None


# --------------------------------------------------------------------------- saves


def test_savegames_dir(tmp_path: Path) -> None:
    story = tmp_path.joinpath(*gp.SAVEGAMES_SUBDIR)
    assert gp.savegames_dir({"LOCALAPPDATA": str(tmp_path)}) is None
    story.mkdir(parents=True)
    assert gp.savegames_dir({"LOCALAPPDATA": str(tmp_path)}) == story
    assert gp.savegames_dir({}) is None


# --------------------------------------------------------------------------- version


def test_exe_version(tmp_path: Path) -> None:
    exe = tmp_path / "bg3.exe"
    exe.write_bytes(pe_bytes({"ProductVersion": VERSION, "FileVersion": "1.0.0.0"}))
    assert gp.exe_version(exe) == VERSION
    assert gp.exe_version(exe, "FileVersion") == "1.0.0.0"
    assert gp.exe_version(exe, "CompanyName") is None


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"ZM" + bytes(100),
        b"MZ" + bytes(58) + struct.pack("<I", 64) + b"NOPE" + bytes(40),
        pe_bytes({"ProductVersion": VERSION}, section=b".text"),
        pe_bytes({"ProductVersion": VERSION})[:120],  # truncated section table
    ],
    ids=["empty", "not-mz", "not-pe", "no-rsrc", "truncated"],
)
def test_exe_version_on_other_files(tmp_path: Path, content: bytes) -> None:
    exe = tmp_path / "x.exe"
    exe.write_bytes(content)
    assert gp.exe_version(exe) is None


def test_exe_version_missing_file(tmp_path: Path) -> None:
    assert gp.exe_version(tmp_path / "missing.exe") is None


def test_version_string_edge_cases() -> None:
    key = "ProductVersion\0".encode("utf-16-le")
    odd = b"\x01" + key + b"\0\0" + "9.9\0".encode("utf-16-le")
    assert gp.version_string(odd) is None  # only an odd-aligned match
    empty = key + b"\0\0\0\0"
    assert gp.version_string(empty) is None


# --------------------------------------------------------------------------- registry


def test_windows_registry_misses() -> None:
    assert gp.windows_registry(r"HKXX\Software", "x") is None
    assert gp.windows_registry(r"HKCU\Software\bg3c-test-no-such-key", "x") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_windows_registry_reads_a_value() -> None:
    name = gp.windows_registry(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion", "ProductName")
    assert name and "Windows" in name


@pytest.mark.private
def test_local_install() -> None:
    """M1-07 acceptance on the developer PC: set BG3C_CHECK_LOCAL_INSTALL=1."""
    if os.environ.get("BG3C_CHECK_LOCAL_INSTALL") != "1":
        pytest.skip("BG3C_CHECK_LOCAL_INSTALL not set")
    game = gp.find_game()
    assert game is not None and game.version and game.localization.is_dir()
    assert gp.savegames_dir() is not None

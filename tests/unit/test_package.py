import json
import re
import struct
import tomllib
import zlib
from pathlib import Path

import pytest

import bg3chronicles

ROOT = Path(__file__).resolve().parents[2]


def test_package_has_version() -> None:
    assert bg3chronicles.__version__


def test_versions_agree() -> None:
    """The release workflow names the installer after ``__version__``: pyproject, the frontend
    and the changelog must say the same."""
    version = bg3chronicles.__version__
    assert tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"] == (
        version
    )
    assert json.loads((ROOT / "frontend" / "package.json").read_text("utf-8"))["version"] == version
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text("utf-8"))
    assert lock["version"] == lock["packages"][""]["version"] == version
    changelog = (ROOT / "CHANGELOG.md").read_text("utf-8")
    assert re.search(rf"^## \[{re.escape(version)}\]", changelog, re.MULTILINE)


def test_icon_is_a_windows_icon() -> None:
    """The window, the executable and the installer use this file (gui.py, packaging/)."""
    from bg3chronicles.api.gui import icon_path

    data = icon_path().read_bytes()
    assert data[:4] == b"\0\0\1\0"  # ICO header
    assert int.from_bytes(data[4:6], "little") >= 6  # several sizes, 16 to 256 px
    assert icon_path().parent.name == "assets"


def png_corner_alphas(png: bytes) -> tuple[int, list[int]]:
    """Width and alpha of the four corner pixels of an 8-bit, non-interlaced RGBA PNG."""
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", png[16:29])
    assert (depth, colour, interlace) == (8, 6, 0), "not an RGBA PNG"
    idat, pos = b"", 8
    while pos < len(png):
        length = int.from_bytes(png[pos : pos + 4], "big")
        if png[pos + 4 : pos + 8] == b"IDAT":
            idat += png[pos + 8 : pos + 8 + length]
        pos += length + 12
    raw, stride = zlib.decompress(idat), width * 4
    previous, rows = bytearray(stride), []
    for y in range(height):
        start = y * (stride + 1)
        kind, row = raw[start], bytearray(raw[start + 1 : start + 1 + stride])
        for i in range(stride):
            left = row[i - 4] if i >= 4 else 0
            up = previous[i]
            corner = previous[i - 4] if i >= 4 else 0
            p = left + up - corner
            paeth = min((left, up, corner), key=lambda v: abs(p - v))
            row[i] = (row[i] + (0, left, up, (left + up) // 2, paeth)[kind]) & 255
        rows.append(row)
        previous = row
    return width, [row[x] for row in (rows[0], rows[-1]) for x in (3, stride - 1)]


def test_windows_icon_corners_are_transparent() -> None:
    """No white square behind the rounded one, at any size (scripts/make_icon.py)."""
    from bg3chronicles.api.gui import icon_path

    data = icon_path().read_bytes()
    sizes = []
    for n in range(int.from_bytes(data[4:6], "little")):
        length, offset = struct.unpack_from("<II", data, 6 + 16 * n + 8)
        width, alphas = png_corner_alphas(data[offset : offset + length])
        assert alphas == [0, 0, 0, 0], f"{width} px"
        sizes.append(width)
    assert sorted(sizes) == [16, 20, 24, 32, 40, 48, 64, 128, 256]


@pytest.mark.parametrize(
    "path", ["packaging/icon/bg3c_icon_512.png", "docs/img/icon.png", "frontend/public/favicon.png"]
)
def test_png_icon_corners_are_transparent(path: str) -> None:
    assert png_corner_alphas((ROOT / path).read_bytes())[1] == [0, 0, 0, 0]

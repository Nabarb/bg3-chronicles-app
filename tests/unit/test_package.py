import json
import re
import tomllib
from pathlib import Path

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

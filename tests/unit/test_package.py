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

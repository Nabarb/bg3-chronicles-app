"""Shared pytest fixtures.

Real save files never live in the repository: tests marked ``private`` read them from the
folder named by the ``BG3C_PRIVATE_FIXTURES`` environment variable and are skipped without it.
"""

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from bg3chronicles.write import keys


class EmptyStore:
    """A Credential Manager without keys."""

    def get_password(self, service: str, user: str) -> str | None:
        return None


@pytest.fixture(autouse=True)
def _no_real_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never read this PC's API keys: whether one is stored decides if the AI features
    start on (M4-10)."""
    monkeypatch.setattr(keys, "_store", EmptyStore())


@pytest.fixture
def private_fixtures() -> Path:
    root = os.environ.get("BG3C_PRIVATE_FIXTURES")
    if not root or not Path(root).is_dir():
        pytest.skip("BG3C_PRIVATE_FIXTURES not set")
    return Path(root)


@pytest.fixture(autouse=True, scope="session")
def _own_temp_folder(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """The app's temporary files go to this run's folder: another run at the same time, or the
    app itself, must not leave files where a test checks that there are none."""
    before, tempfile.tempdir = tempfile.tempdir, str(tmp_path_factory.mktemp("temp"))
    yield
    tempfile.tempdir = before

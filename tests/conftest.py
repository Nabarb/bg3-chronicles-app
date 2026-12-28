"""Shared pytest fixtures.

Real save files never live in the repository: tests marked ``private`` read them from the
folder named by the ``BG3C_PRIVATE_FIXTURES`` environment variable and are skipped without it.
"""

import os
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

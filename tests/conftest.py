"""Shared pytest fixtures.

Real save files never live in the repository: tests marked ``private`` read them from the
folder named by the ``BG3C_PRIVATE_FIXTURES`` environment variable and are skipped without it.
"""

import os
from pathlib import Path

import pytest


@pytest.fixture
def private_fixtures() -> Path:
    root = os.environ.get("BG3C_PRIVATE_FIXTURES")
    if not root or not Path(root).is_dir():
        pytest.skip("BG3C_PRIVATE_FIXTURES not set")
    return Path(root)

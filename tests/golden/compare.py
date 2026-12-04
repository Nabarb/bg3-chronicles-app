"""Compare the port's output folder with files in the legacy format (no ``schema_version``,
no envelope on the two text files, see ADR-011)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bg3chronicles.schemas import DIALOGS_TEXT_SCHEMA_VERSION, STATE_TEXT_SCHEMA_VERSION

TEXT_FILES = (
    ("state_text.json", "quests", STATE_TEXT_SCHEMA_VERSION),
    ("dialogs_text.json", "dialogs", DIALOGS_TEXT_SCHEMA_VERSION),
)


def legacy_bytes(obj: Any) -> bytes:
    """Serialise like the legacy tool: indent 1, UTF-8, no trailing newline."""
    return json.dumps(obj, indent=1, ensure_ascii=False).encode("utf-8")


def assert_port_matches_legacy_files(port_dir: Path, legacy_dir: Path) -> None:
    """Byte-for-byte comparison of the three outputs, after removing the port-only wrapping."""
    state = json.loads((port_dir / "state.json").read_text(encoding="utf-8"))
    assert state.pop("schema_version") == 1
    assert legacy_bytes(state) == (legacy_dir / "state.json").read_bytes(), "state.json"
    for name, key, version in TEXT_FILES:
        old, new = legacy_dir / name, port_dir / name
        assert old.exists() == new.exists(), name
        if old.exists():
            env = json.loads(new.read_text(encoding="utf-8"))
            assert env["schema_version"] == version, name
            assert legacy_bytes(env[key]) == old.read_bytes(), name

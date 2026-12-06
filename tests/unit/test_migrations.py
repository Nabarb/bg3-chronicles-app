"""Migrations of JSON artefacts (CONTRIBUTING.md, "Rules")."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bg3chronicles.migrations import UnknownSchemaError, upgrade_state_text
from bg3chronicles.schemas import STATE_TEXT_SCHEMA_VERSION

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "golden" / "synthetic-full"


def test_state_text_v1_gets_an_empty_item_map() -> None:
    v1 = {"schema_version": 1, "quests": {"Q": {"title": "T", "steps": []}}}
    up = upgrade_state_text(v1)
    assert up == {"schema_version": 2, "quests": v1["quests"], "items": {}}
    assert v1["schema_version"] == 1  # the input is not changed


def test_current_state_text_is_unchanged() -> None:
    current = json.loads((GOLDEN / "state_text.json").read_text(encoding="utf-8"))
    assert current["schema_version"] == STATE_TEXT_SCHEMA_VERSION
    assert upgrade_state_text(current) is current
    assert current["items"]["WPN_Greataxe"] == "Ascia bipenne"


@pytest.mark.parametrize("version", [None, 0, 99, "2"])
def test_unknown_state_text_versions_are_refused(version: object) -> None:
    with pytest.raises(UnknownSchemaError):
        upgrade_state_text({"schema_version": version, "quests": {}})

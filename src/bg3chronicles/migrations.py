"""Upgrades of JSON artefacts written by older versions (CONTRIBUTING.md, "Rules": a schema change
comes with a migration and a test). Readers call these right after ``json.loads``; files on disk
are never rewritten, so a snapshot keeps the bytes it was created with.
"""

from __future__ import annotations

from typing import Any

from bg3chronicles.schemas import STATE_TEXT_SCHEMA_VERSION


class UnknownSchemaError(ValueError):
    """A file written by a newer version of the app (or not one of ours)."""


def upgrade_state_text(data: dict[str, Any]) -> dict[str, Any]:
    """``state_text.json`` at the current version.

    1 -> 2: adds ``items`` (item id -> name). Version 1 had no such map and the names cannot be
    recovered from ``state.json`` (``inventory_names`` is sorted apart from the ids), so it is
    empty: readers show the ids until the save is imported again.
    """
    version = data.get("schema_version")
    if version == STATE_TEXT_SCHEMA_VERSION:
        return data
    if version == 1:
        return {**data, "schema_version": 2, "items": {}}
    raise UnknownSchemaError(f"state_text.json schema_version {version!r}")

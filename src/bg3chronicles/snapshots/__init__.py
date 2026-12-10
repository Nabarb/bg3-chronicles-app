"""Snapshots of a campaign: copies of saves with their extracted state (ADR-006)."""

from bg3chronicles.snapshots.store import (
    ImportResult,
    SnapshotError,
    SnapshotStore,
    other_run,
    same_run,
)

__all__ = ["ImportResult", "SnapshotError", "SnapshotStore", "other_run", "same_run"]

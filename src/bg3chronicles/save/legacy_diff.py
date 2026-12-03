"""The legacy ``diff.json`` between two ``state.json`` (``bg3save.py --prev``).

Kept as the reference that the semantic diff of M1-11 must stay consistent with.
"""

from __future__ import annotations

import collections
from typing import Any

from bg3chronicles.schemas import LEGACY_DIFF_SCHEMA_VERSION


def legacy_diff(prev: dict[str, Any], cur: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"schema_version": LEGACY_DIFF_SCHEMA_VERSION}
    pt, ct = set(prev.get("flags_true", [])), set(cur.get("flags_true", []))
    out["flags_new"] = sorted(ct - pt)
    out["flags_cleared"] = sorted(pt - ct)
    out["quests_new"] = sorted(set(cur["quests"]) - set(prev["quests"]))
    steps_new = {
        q: [s for s in v["steps"] if s not in prev["quests"].get(q, {}).get("steps", [])]
        for q, v in cur["quests"].items()
    }
    out["quest_steps_new"] = {k: v for k, v in steps_new.items() if v}
    out["quests_completed"] = sorted(
        q
        for q, v in cur["quests"].items()
        if v["category"] == "CompletedQuests"
        and prev["quests"].get(q, {}).get("category") != "CompletedQuests"
    )
    out["waypoints_new"] = sorted(set(cur["waypoints"]) - set(prev["waypoints"]))
    out["items_new"] = {}
    for k, v in cur["inventory"].items():
        c = collections.Counter(v) - collections.Counter(prev["inventory"].get(k, []))
        out["items_new"][k] = sorted(c.elements())
    return out

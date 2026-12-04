"""Semantic diff between two ``state.json`` (M1-11, architecture "Contratti dei dati").

Fixed sections: ``quests``, ``flags``, ``party``, ``approval``, ``inventory``, ``deaths``,
``calendar``, ``camp_supplies``, ``dialogs``, plus ``waypoints`` (in the legacy ``diff.json``)
and a ``summary`` of counts for the comparison view.

Every entry carries ``path``, a JSON Pointer (RFC 6901) into the state it comes from, and
``in``: ``"after"`` for what appears or changes, ``"before"`` for what disappears. Names are the
ones the extraction already resolved with the lookup tables (``quest_titles``,
``inventory_names``, flag names); identifiers stay next to them so nothing is lost when a name
is missing. ``legacy_view`` projects the diff onto the legacy ``diff.json``, which must match
``legacy_diff`` exactly: the legacy diff is a subset.
"""

from __future__ import annotations

import collections
from collections.abc import Iterable
from typing import Any

from bg3chronicles.schemas import LEGACY_DIFF_SCHEMA_VERSION, SEMANTIC_DIFF_SCHEMA_VERSION

State = dict[str, Any]
COMPLETED = "CompletedQuests"


def pointer(*parts: object) -> str:
    """JSON Pointer for ``parts`` (``~`` and ``/`` escaped)."""
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def _entry(side: str, path: str, **fields: Any) -> dict[str, Any]:
    return {**fields, "path": path, "in": side}


# ----------------------------------------------------------------------------- quests


def _step_text(text: State | None, quest: str, step: str) -> str | None:
    steps = ((text or {}).get("quests") or {}).get(quest, {}).get("steps") or []
    return next((s.get("text") for s in steps if s.get("id") == step), None)


def quests(a: State, b: State, text: State | None = None) -> dict[str, Any]:
    qa, qb = a.get("quests") or {}, b.get("quests") or {}
    titles = b.get("quest_titles") or {}
    new, updated, completed = [], [], []
    for qid, q in qb.items():
        steps = list(q.get("steps") or [])
        before = set((qa.get(qid) or {}).get("steps") or [])
        added = [
            {"id": s, "text": _step_text(text, qid, s), "path": pointer("quests", qid, "steps", i)}
            for i, s in enumerate(steps)
            if s not in before
        ]
        base = {"id": qid, "title": titles.get(qid), "category": q.get("category")}
        if qid not in qa:
            new.append(_entry("after", pointer("quests", qid), **base, steps=added))
        elif added:
            updated.append(_entry("after", pointer("quests", qid), **base, steps_new=added))
        if q.get("category") == COMPLETED and (qa.get(qid) or {}).get("category") != COMPLETED:
            completed.append(_entry("after", pointer("quests", qid, "category"), **base))
    key = lambda e: e["id"]  # noqa: E731
    return {
        "new": sorted(new, key=key),
        "updated": sorted(updated, key=key),
        "completed": sorted(completed, key=key),
    }


# ----------------------------------------------------------------------------- flags


def _looks_like_guid(name: str) -> bool:
    return len(name) == 36 and name.count("-") == 4


def flags(a: State, b: State) -> dict[str, Any]:
    fa, fb = a.get("flags_true") or [], b.get("flags_true") or []
    sa, sb = set(fa), set(fb)

    def item(side: str, lst: list[str], name: str) -> dict[str, Any]:
        path = pointer("flags_true", lst.index(name))
        return _entry(side, path, flag=name, resolved=not _looks_like_guid(name))

    return {
        "added": [item("after", fb, f) for f in sorted(sb - sa)],
        "removed": [item("before", fa, f) for f in sorted(sa - sb)],
    }


def waypoints(a: State, b: State) -> dict[str, Any]:
    wa, wb = a.get("waypoints") or [], b.get("waypoints") or []
    new = sorted(set(wb) - set(wa))
    return {"new": [_entry("after", pointer("waypoints", wb.index(w)), id=w) for w in new]}


# ----------------------------------------------------------------------------- party


def _members(state: State) -> tuple[str, list[dict[str, Any]]]:
    ecs = (state.get("ecs") or {}).get("party")
    if ecs:
        return "ecs/party", list(ecs)
    return "party", list(state.get("party") or [])


def _member_key(m: dict[str, Any]) -> str:
    return str(m.get("template") or m.get("name") or m.get("cls") or "")


def party(a: State, b: State) -> dict[str, Any]:
    src_a, ma = _members(a)
    src_b, mb = _members(b)
    by_a = {_member_key(m): (i, m) for i, m in enumerate(ma)}
    by_b = {_member_key(m): (i, m) for i, m in enumerate(mb)}
    changed, joined, left = [], [], []
    for key, (i, m) in by_b.items():
        path = pointer(*src_b.split("/"), i)
        if key not in by_a:
            joined.append(_entry("after", path, name=m.get("name"), level=m.get("level")))
            continue
        old = by_a[key][1]
        diffs = {
            field: {"before": old.get(field), "after": m.get(field)}
            for field in ("level", "xp", "hp", "classes")
            if old.get(field) != m.get(field)
        }
        if diffs:
            changed.append(
                _entry("after", path, name=m.get("name"), template=m.get("template"), changes=diffs)
            )
    for key, (i, m) in by_a.items():
        if key not in by_b:
            left.append(_entry("before", pointer(*src_a.split("/"), i), name=m.get("name")))
    return {"changed": changed, "joined": joined, "left": left}


# ----------------------------------------------------------------------------- approval


def approval(a: State, b: State) -> list[dict[str, Any]]:
    before = {
        c.get("internal") or c.get("companion"): c
        for c in (a.get("ecs") or {}).get("approval") or []
    }
    out = []
    for i, c in enumerate((b.get("ecs") or {}).get("approval") or []):
        old = (before.get(c.get("internal") or c.get("companion")) or {}).get("towards") or {}
        for who, value in (c.get("towards") or {}).items():
            prev = old.get(who)
            if prev != value:
                out.append(
                    _entry(
                        "after",
                        pointer("ecs", "approval", i, "towards", who),
                        companion=c.get("companion"),
                        towards=who,
                        before=prev,
                        after=value,
                        delta=value - prev
                        if isinstance(prev, int) and isinstance(value, int)
                        else None,
                    )
                )
    return out


# ----------------------------------------------------------------------------- inventory


def _counted(ids: Iterable[str], names: list[str] | None) -> dict[str, tuple[int, str | None]]:
    """id -> (count, display name) for one owner's item list."""
    out: dict[str, tuple[int, str | None]] = {}
    for idx, item in enumerate(ids):
        name = names[idx] if names and idx < len(names) else None
        n, known = out.get(item, (0, None))
        out[item] = (n + 1, known or name)
    return out


def inventory(a: State, b: State) -> dict[str, Any]:
    ia, ib = a.get("inventory") or {}, b.get("inventory") or {}
    na, nb = a.get("inventory_names") or {}, b.get("inventory_names") or {}
    added, removed = [], []
    for owner in sorted(set(ia) | set(ib)):
        ca, cb = collections.Counter(ia.get(owner, [])), collections.Counter(ib.get(owner, []))
        names_b, names_a = (
            _counted(ib.get(owner, []), nb.get(owner)),
            _counted(ia.get(owner, []), na.get(owner)),
        )
        for item, n in sorted((cb - ca).items()):
            path = pointer("inventory", owner, ib[owner].index(item))
            added.append(
                _entry("after", path, owner=owner, item=item, name=names_b[item][1], count=n)
            )
        for item, n in sorted((ca - cb).items()):
            path = pointer("inventory", owner, ia[owner].index(item))
            removed.append(
                _entry("before", path, owner=owner, item=item, name=names_a[item][1], count=n)
            )
    return {"added": added, "removed": removed}


# ----------------------------------------------------------------------------- world


def deaths(a: State, b: State) -> list[dict[str, Any]]:
    da = {
        d.get("internal") or d.get("name") for d in (a.get("ecs") or {}).get("dead_globals") or []
    }
    return [
        _entry(
            "after",
            pointer("ecs", "dead_globals", i),
            name=d.get("name"),
            internal=d.get("internal"),
        )
        for i, d in enumerate((b.get("ecs") or {}).get("dead_globals") or [])
        if (d.get("internal") or d.get("name")) not in da
    ]


def _number_change(a: Any, b: Any, path: str) -> dict[str, Any]:
    delta = b - a if isinstance(a, int | float) and isinstance(b, int | float) else None
    return _entry("after", path, before=a, after=b, delta=delta)


def calendar(a: State, b: State) -> dict[str, Any]:
    ea, eb = a.get("ecs") or {}, b.get("ecs") or {}
    return {
        "days_passed": _number_change(
            ea.get("days_passed"), eb.get("days_passed"), pointer("ecs", "days_passed")
        ),
        "game_day": _number_change(a.get("game_day"), b.get("game_day"), pointer("game_day")),
    }


def camp_supplies(a: State, b: State) -> dict[str, Any]:
    return _number_change(
        (a.get("ecs") or {}).get("camp_supplies"),
        (b.get("ecs") or {}).get("camp_supplies"),
        pointer("ecs", "camp_supplies"),
    )


def dialogs(a: State, b: State) -> list[dict[str, Any]]:
    """Dialogs in ``b`` that ``a`` does not have. The state keeps the last 100, so a dialog is
    identified by its file and game time."""
    seen = {(d.get("file"), d.get("t")) for d in a.get("dialogs") or []}
    return [
        _entry(
            "after",
            pointer("dialogs", i),
            file=d.get("file"),
            day=d.get("day"),
            t=d.get("t"),
            speaker=d.get("speaker"),
            place=d.get("place"),
            rolls=d.get("rolls") or [],
        )
        for i, d in enumerate(b.get("dialogs") or [])
        if (d.get("file"), d.get("t")) not in seen
    ]


# ----------------------------------------------------------------------------- whole


def semantic_diff(before: State, after: State, after_text: State | None = None) -> dict[str, Any]:
    """The semantic diff from ``before`` to ``after`` (two ``state.json``, any order in time).

    ``after_text`` (``state_text.json`` of ``after``) adds the local text of new quest steps.
    """
    q = quests(before, after, after_text)
    out: dict[str, Any] = {
        "schema_version": SEMANTIC_DIFF_SCHEMA_VERSION,
        "before": {"save_time": before.get("save_time"), "game_day": before.get("game_day")},
        "after": {"save_time": after.get("save_time"), "game_day": after.get("game_day")},
        "quests": q,
        "flags": flags(before, after),
        "party": party(before, after),
        "approval": approval(before, after),
        "inventory": inventory(before, after),
        "deaths": deaths(before, after),
        "calendar": calendar(before, after),
        "camp_supplies": camp_supplies(before, after),
        "dialogs": dialogs(before, after),
        "waypoints": waypoints(before, after),
    }
    rolls = [r for d in out["dialogs"] for r in d["rolls"]]
    out["summary"] = {
        "quests_new": len(q["new"]),
        "quests_completed": len(q["completed"]),
        "flags_added": len(out["flags"]["added"]),
        "flags_removed": len(out["flags"]["removed"]),
        "level_ups": sum(1 for m in out["party"]["changed"] if "level" in m["changes"]),
        "deaths": len(out["deaths"]),
        "items_added": sum(e["count"] for e in out["inventory"]["added"]),
        "dialogs_new": len(out["dialogs"]),
        "rolls": len(rolls),
        "rolls_passed": sum(1 for r in rolls if r.get("success") is True),
        "days_passed": out["calendar"]["days_passed"]["delta"],
    }
    return out


def legacy_view(diff: dict[str, Any], after: State) -> dict[str, Any]:
    """The legacy ``diff.json`` rebuilt from a semantic diff (``after`` gives the owners that
    the legacy format lists even with no new item)."""
    q = diff["quests"]
    steps: dict[str, list[str]] = {}
    for e in q["new"]:
        steps[e["id"]] = [s["id"] for s in e["steps"]]
    for e in q["updated"]:
        steps[e["id"]] = [s["id"] for s in e["steps_new"]]
    items: dict[str, list[str]] = {owner: [] for owner in after.get("inventory") or {}}
    for e in diff["inventory"]["added"]:
        items.setdefault(e["owner"], []).extend([e["item"]] * e["count"])
    return {
        "schema_version": LEGACY_DIFF_SCHEMA_VERSION,
        "flags_new": [e["flag"] for e in diff["flags"]["added"]],
        "flags_cleared": [e["flag"] for e in diff["flags"]["removed"]],
        "quests_new": [e["id"] for e in q["new"]],
        "quest_steps_new": {k: v for k, v in steps.items() if v},
        "quests_completed": [e["id"] for e in q["completed"]],
        "waypoints_new": [e["id"] for e in diff["waypoints"]["new"]],
        "items_new": {k: sorted(v) for k, v in items.items()},
    }

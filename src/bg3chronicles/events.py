"""The campaign's events index (M3-09, ADR-014): what happened in the campaign, from every
source, in one small file the timeline reads.

Layout in the campaign, derived and rebuildable (deleting ``events/`` loses nothing)::

    events/meta.json      # schema_version, key of the sources, what they were, counts
    events/index.jsonl    # the events, sorted by at
    events/diffs/<a>__<b>.json   # cache: the events of the diff between two snapshots

**Sources.**

- *Diff between consecutive snapshots* of the campaign's playthrough (``diff.semantic``): new and
  completed quests, quest steps, level-ups, party joins and leaves, approval changes of 5 points
  or more, deaths of named characters, long rests (days passed). The diff only says the fact
  happened between the two saves: ``at_from`` is the first save, ``at`` the second,
  ``time_quality`` ``window``.
- *Dialog rolls*: the dialogs the second snapshot has and the first has not, one ``roll`` per roll,
  timed as in the session timeline (M2-07): counted back from the second save by game time,
  ``estimated``; ``window`` when the count lands before the first save or game time is missing.
- *Chronicle logs* of every session (``events/<session id>/chronicle.jsonl``, M3-08): combats (one
  event each, with end, rounds, kills and downs), kills by the party, downs, deaths and
  resurrections of party members, level-ups of the party (a burst of level-ups of one character,
  as in a respec, is one event with ``count``), quest steps, approval changes of 5 points or
  more (the logger writes the new total: the change is counted from the pair's previous total in
  the log, else from the newest save before), crimes of the party, long rests, area changes;
  ``exact``.
- The session timeline's transcript lines, hits, spells, turns and statuses stay in the sources
  of the session: the zoom reads them (ADR-014).

**Fusion.** The same fact seen by a diff and by a log becomes one event when the log's time falls
inside the diff's window (2 minutes of tolerance): the log's time, ``exact``, both sources, the
diff's id. Quest steps and new quests match by quest and step, a completed quest takes the time
of the quest's last step in the log, level-ups match by character and approval by companion and
character (the last change gives the time), long rests by the log's presence.
A log burst of level-ups that the diff of its window shows no level change for was a respec: it
is left out.

**Undone.** When a later sitting of the same session lives again a fact that can happen only
once (a quest step, the death of a character outside the party), the game was reloaded: the
events of the earlier sitting after its last save before that fact carry ``undone: true``. They
stay in the index, for the timeline to draw them as a branch, but never fuse with a diff.

**Salience** (1-3; only 2 and 3 enter the index): 3 for a new or completed quest, a level-up,
the death or resurrection of a party member; 2 for a quest step, a roll in a dialog, a combat, a
kill by the party, a party member downed, a death of a named character from the diff, a crime, a
long rest, a party join or leave, an approval change of at least 5 points, an area change.

**Event**: ``id`` (stable: source and hash of the reference), ``kind``, ``at`` (UTC with
milliseconds), ``at_from`` (windows only), ``time_quality``, ``game_time_s`` and ``game_day``
when known, ``session_id`` (the session whose interval, plus 15 minutes, holds ``at``), ``actors``
(``name``, ``template``, ``player``, ``character`` from ``campaign.toml`` when known),
``salience``, ``data`` (ids and numbers, no sentences: the text is composed where it is shown,
in the user's language) and ``sources``.

The index is brought up to date whenever it is read: when the key of its sources (snapshots,
sessions' intervals and logs, ``campaign.toml``) has changed it is rebuilt, and only the diffs of
new pairs of snapshots are computed.
"""

from __future__ import annotations

import datetime
import hashlib
import itertools
import json
import os
import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from bg3chronicles import campaign
from bg3chronicles.diff.semantic import semantic_diff
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.schemas import EVENTS_SCHEMA_VERSION
from bg3chronicles.sessions import chronicle, intervals
from bg3chronicles.sessions.store import SessionStore, _read

DIR = "events"
INDEX = "index.jsonl"
META = "meta.json"
DIFFS = "diffs"
TOLERANCE = datetime.timedelta(minutes=2)  # between the clocks of a log and a save
BURST = datetime.timedelta(minutes=2)  # level-ups of one character this close are one event
APPROVAL_MIN = 5
KINDS = (
    "quest.new", "quest.step", "quest.done", "level.up", "party.join", "party.leave",
    "approval", "death", "downed", "resurrect", "rest.long", "roll", "combat", "kill",
    "crime", "area",
)  # fmt: skip
SALIENCE = {
    "quest.new": 3,
    "quest.done": 3,
    "level.up": 3,
    "resurrect": 3,
    "quest.step": 2,
    "roll": 2,
    "combat": 2,
    "kill": 2,
    "downed": 2,
    "crime": 2,
    "rest.long": 2,
    "party.join": 2,
    "party.leave": 2,
    "approval": 2,
    "area": 2,
}  # fmt: skip  "death": 3 for a party member (log), 2 for a named character (diff)


def _hash(*parts: Any) -> str:
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _at(when: datetime.datetime | str | None) -> str | None:
    w = intervals.parse(when) if isinstance(when, str) or when is None else when
    return intervals.iso_ms(w) if w is not None else None


def _event(kind: str, at: str, source: dict[str, Any], ref: str, data: dict[str, Any],
           actors: Iterable[dict[str, Any]] = (), salience: int | None = None,
           quality: str = "exact", at_from: str | None = None) -> dict[str, Any]:  # fmt: skip
    ev: dict[str, Any] = {
        "id": ref, "kind": kind, "at": at, "time_quality": quality,
        "salience": salience or SALIENCE[kind], "actors": list(actors), "data": data,
        "sources": [source],
    }  # fmt: skip
    if at_from is not None:
        ev["at_from"] = at_from
    return ev


# --------------------------------------------------------------------------- from diffs


def _state(store: SessionStore, snapshot_id: str) -> dict[str, Any]:
    return _read(store.snapshots.path(snapshot_id) / "state.json") or {}


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _pair(store: SessionStore, a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    """The events of the diff from snapshot ``a`` to ``b`` (index entries), actors without
    players: those are added when the index is built."""
    sa, sb = _state(store, a["snapshot_id"]), _state(store, b["snapshot_id"])
    d = semantic_diff(sa, sb)
    pair = [a["snapshot_id"], b["snapshot_id"]]
    start, end = _at(a["save_time"]), _at(b["save_time"])
    assert start is not None and end is not None  # ours() keeps snapshots with a save time
    out: list[dict[str, Any]] = []

    def add(kind: str, section: str, key: Any, data: dict[str, Any],
            actors: Iterable[dict[str, Any]] = (),
            salience: int | None = None) -> None:  # fmt: skip
        out.append(_event(kind, end, {"diff": pair, "section": section},
                          "diff:" + _hash(pair, kind, key), data, actors, salience,
                          "window", start))  # fmt: skip

    for q in d["quests"]["new"]:
        add(
            "quest.new",
            "quests",
            q["id"],
            {"quest": q["id"], "steps": [s["id"] for s in q["steps"]]},
        )
    for q in d["quests"]["updated"]:
        for s in q["steps_new"]:
            add("quest.step", "quests", [q["id"], s["id"]], {"quest": q["id"], "step": s["id"]})
    for q in d["quests"]["completed"]:
        add("quest.done", "quests", q["id"], {"quest": q["id"]})
    for m in d["party"]["changed"]:
        level = m["changes"].get("level")
        if level and _int(level["before"]) is not None and _int(level["after"]) is not None \
                and level["after"] > level["before"]:  # fmt: skip
            who = {"name": m["name"], "template": m.get("template")}
            add("level.up", "party", m.get("template") or m["name"],
                {"before": level["before"], "after": level["after"]}, [who])  # fmt: skip
    for kind, part in (("party.join", "joined"), ("party.leave", "left")):
        for m in d["party"][part]:
            add(kind, "party", m["name"], {}, [{"name": m["name"]}])
    for c in d["approval"]:
        if c["delta"] is not None and abs(c["delta"]) >= APPROVAL_MIN:
            add("approval", "approval", [c["companion"], c["towards"]],
                {"companion": c["companion"], "towards": c["towards"], "before": c["before"],
                 "after": c["after"], "delta": c["delta"]},
                [{"name": c["companion"]}, {"name": c["towards"]}])  # fmt: skip
    for dead in d["deaths"]:
        if dead.get("name"):
            add("death", "deaths", dead.get("internal") or dead["name"], {"name": dead["name"]},
                [{"name": dead["name"]}], salience=2)  # fmt: skip
    days = d["calendar"]["days_passed"]["delta"]
    if isinstance(days, int) and days > 0:
        add("rest.long", "calendar", "days", {"count": days})
    out += _rolls(d["dialogs"], sb, pair, start, end)
    return out


def _rolls(dialogs: list[dict[str, Any]], after: dict[str, Any], pair: list[str],
           start: str, end: str) -> list[dict[str, Any]]:  # fmt: skip
    top = _int(after.get("game_time_s"))
    end_dt, start_dt = intervals.parse(end), intervals.parse(start)
    assert end_dt is not None and start_dt is not None
    out = []
    for d in dialogs:
        t = _int(d.get("t"))
        at, quality = end, "window"
        at_from: str | None = start
        if top is not None and t is not None and t <= top:
            when = end_dt - datetime.timedelta(seconds=top - t)
            if when >= start_dt:
                at, quality, at_from = intervals.iso_ms(when), "estimated", None
        for i, r in enumerate(d.get("rolls") or []):
            if not isinstance(r, dict):
                continue
            ev = _event("roll", at, {"dialog": d.get("file"), "t": t, "snapshot": pair[1]},
                        "dialog:" + _hash(pair[1], d.get("file"), t, i),
                        {k: r.get(k) for k in ("skill", "ability", "success", "passive")}
                        | {"dialog": d.get("file"), "speaker": d.get("speaker"),
                           "place": d.get("place")},
                        [{"name": r.get("who")}] if r.get("who") else [],
                        quality=quality, at_from=at_from)  # fmt: skip
            if t is not None:
                ev["game_time_s"] = t
            if _int(d.get("day")) is not None:
                ev["game_day"] = d["day"]
            out.append(ev)
    return out


# --------------------------------------------------------------------------- from logs


def _who(value: Any) -> dict[str, Any] | None:
    """A character of the log: its name and the game's id, resolved when the index is built."""
    if not isinstance(value, dict) or not value.get("name"):
        return None
    return (
        {"name": value["name"], "_id": value.get("id")}
        if value.get("id")
        else {"name": value["name"]}
    )


def _party(value: Any) -> bool:
    return isinstance(value, dict) and value.get("party") is True


def _fact(e: dict[str, Any]) -> tuple[str, ...] | None:
    """What can happen only once in a game's story: a quest step, the death of a character
    outside the party. Seen again in a later sitting, the game was reloaded from before it."""
    data = e.get("data") or {}
    if e["kind"] == "quest" and data.get("quest"):
        return ("quest", str(data["quest"]), str(data.get("step")))
    who = data.get("who")
    if e["kind"] == "died" and isinstance(who, dict) and who.get("id") and not _party(who):
        return ("died", str(who["id"]))
    return None


def undone_from(evs: list[dict[str, Any]]) -> dict[str, str]:
    """For each sitting of a session whose story was undone, the time from which its events
    are: the last save before the first fact that a later sitting lives again (the game was
    reloaded from that save or an earlier one), the sitting's start without a save before."""
    logs: dict[str, dict[str, Any]] = {}
    for e in evs:
        lg = logs.setdefault(e["log"], {"first": e["at"], "saves": [], "facts": []})
        lg["first"] = min(lg["first"], e["at"])
        if e["kind"] == "game_state" and (e.get("data") or {}).get("to") == "Save":
            lg["saves"].append(e["at"])
        if (fact := _fact(e)) is not None:
            lg["facts"].append((e["at"], fact))
    order = sorted(logs, key=lambda name: logs[name]["first"])
    out = {}
    for i, name in enumerate(order):
        later = {f for other in order[i + 1 :] for _, f in logs[other]["facts"]}
        again = sorted(at for at, f in logs[name]["facts"] if f in later)
        if again:
            saves = [at for at in logs[name]["saves"] if at <= again[0]]
            out[name] = max(saves) if saves else logs[name]["first"]
    return out


def _from_log(evs: list[dict[str, Any]], session_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    combats: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    levels: dict[str, dict[str, Any]] = {}  # the open burst of each character

    def add(kind: str, e: dict[str, Any], data: dict[str, Any],
            actors: Iterable[dict[str, Any] | None] = (),
            salience: int | None = None) -> dict[str, Any]:  # fmt: skip
        ev = _event(kind, e["at"], {"log": e["log"], "n": e["n"], "session": session_id},
                    "log:" + _hash(e["log"], e["n"]), data,
                    [a for a in actors if a], salience)  # fmt: skip
        out.append(ev)
        return ev

    for e in evs:
        k, data = e["kind"], e.get("data") or {}
        if k == "combat_start":
            current = add("combat", e, {"combat": data.get("combat"), "end": None, "rounds": 0,
                                        "kills": 0, "downed": 0})  # fmt: skip
            combats[str(data.get("combat"))] = current
        elif k == "round" and current is not None:
            current["data"]["rounds"] = max(current["data"]["rounds"], int(data.get("round") or 0))
        elif k == "combat_end":
            ended = combats.get(str(data.get("combat")))
            if ended is not None:
                ended["data"]["end"] = e["at"]
            current = None
        elif k == "kill" and _party(data.get("by")):
            add("kill", e, {}, [_who(data.get("by")), _who(data.get("target"))])
            if current is not None:
                current["data"]["kills"] += 1
        elif k == "dying" and _party(data.get("who")):
            add("downed", e, {}, [_who(data.get("who"))])
            if current is not None:
                current["data"]["downed"] += 1
        elif k == "died" and _party(data.get("who")):
            add("death", e, {}, [_who(data.get("who"))], salience=3)
        elif k == "resurrected" and _party(data.get("who")):
            add("resurrect", e, {}, [_who(data.get("who"))])
        elif k == "level_up" and _party(data.get("who")):
            who = _who(data.get("who")) or {}
            key = str(who.get("template") or who.get("name"))
            burst = levels.get(key)
            last = intervals.parse(burst["data"]["last"]) if burst else None
            now = intervals.parse(e["at"])
            if burst and last and now and now - last <= BURST:
                burst["data"]["count"] += 1
                burst["data"]["last"] = e["at"]
            else:
                levels[key] = add("level.up", e, {"count": 1, "last": e["at"]}, [who])
        elif k == "quest" and data.get("quest"):
            add("quest.step", e, {"quest": data["quest"], "step": data.get("step")},
                [_who(data.get("who"))])  # fmt: skip
        elif k == "approval" and isinstance(data.get("value"), int):
            # the logger writes the new total: the change is worked out in build()
            comp, toward = _who(data.get("companion")), _who(data.get("toward"))
            add("approval", e, {"companion": (comp or {}).get("name"),
                                "towards": (toward or {}).get("name"), "after": data["value"]},
                [comp, toward], salience=1)  # fmt: skip
        elif k == "crime" and any(_party(c) for c in data.get("criminals") or []):
            add(
                "crime",
                e,
                {"crime": data.get("crime")},
                [_who(c) for c in data.get("criminals") or []] + [_who(data.get("victim"))],
            )
        elif k == "long_rest":
            add("rest.long", e, {})
        elif k == "level" and data.get("level"):
            add("area", e, {"area": data["level"]})
    undone = undone_from(evs)
    for ev in out:
        if ev["kind"] == "level.up":
            ev["data"].pop("last", None)
        since = undone.get(ev["sources"][0]["log"])
        if since is not None and ev["at"] > since:
            ev["undone"] = True
    return out


# --------------------------------------------------------------------------- fusion


def _name(actor: dict[str, Any]) -> str:
    return str(actor.get("character") or actor.get("name") or "")


def _inside(ev: dict[str, Any], window: dict[str, Any]) -> bool:
    at, a, b = (intervals.parse(x) for x in (ev["at"], window.get("at_from"), window["at"]))
    return None not in (at, a, b) and a - TOLERANCE <= at <= b + TOLERANCE  # type: ignore[operator]


def _same(d: dict[str, Any], log: dict[str, Any]) -> bool:
    return bool(_match(d, log))


def _match(d: dict[str, Any], log: dict[str, Any]) -> Any:
    dd, ld = d["data"], log["data"]
    if d["kind"] == "quest.new":
        return (
            log["kind"] == "quest.step" and ld["quest"] == dd["quest"] and ld["step"] in dd["steps"]
        )
    if d["kind"] == "quest.done":  # the last step of the quest in the log closed it
        return log["kind"] == "quest.step" and ld["quest"] == dd["quest"]
    if d["kind"] == "quest.step":
        return log["kind"] == "quest.step" and (ld["quest"], ld["step"]) == (
            dd["quest"],
            dd["step"],
        )
    if d["kind"] == "level.up":
        return log["kind"] == "level.up" and _same_actor(d["actors"][0], log["actors"][0])
    if d["kind"] == "approval":
        return log["kind"] == "approval" and (ld["companion"], ld["towards"]) == (
            dd["companion"], dd["towards"])  # fmt: skip
    return False


def _same_actor(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("template") and b.get("template"):
        return str(a["template"]).lower() == str(b["template"]).lower()
    return _name(a) == _name(b)


def fuse(diffs: list[dict[str, Any]], logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One event per fact: see the module's docstring."""
    used: set[str] = set()
    out = []
    for d in diffs:
        if d["time_quality"] != "window" or d["kind"] == "roll":
            out.append(d)
            continue
        if d["kind"] == "rest.long" and any(
                lg["kind"] == "rest.long" and _inside(lg, d) for lg in logs):  # fmt: skip
            continue  # the log has each rest, at its time
        free = d["kind"] == "quest.done"  # it only takes a time: steps already fused count
        match = [lg for lg in logs if not lg.get("undone") and (free or lg["id"] not in used)
                 and _inside(lg, d) and _same(d, lg)]  # fmt: skip
        if not match:
            out.append(d)
            continue
        pick = match[-1] if d["kind"] in ("approval", "level.up", "quest.done") else match[0]
        if d["kind"] == "quest.done":
            match = [pick]  # only its time: the step stays an event of its own
        else:
            used.update(lg["id"] for lg in match)
        merged = {**d, "at": pick["at"], "time_quality": "exact",
                  "sources": d["sources"] + [s for lg in match for s in lg["sources"]]}  # fmt: skip
        merged.pop("at_from", None)
        if d["kind"] == "level.up":
            merged["actors"] = [{**d["actors"][0], **pick["actors"][0]}]
        out.append(merged)
    for lg in logs:
        if lg["id"] in used:
            continue
        if lg["kind"] == "level.up" and any(
                d["time_quality"] == "window" and _inside(lg, d) for d in diffs):  # fmt: skip
            continue  # its window's diff shows no level gained for them: a respec
        out.append(lg)
    return out


# --------------------------------------------------------------------------- the index


def _root(store: SessionStore) -> Path:
    return store.root / DIR


def _campaign_text(store: SessionStore) -> str:
    try:
        return (store.root / campaign.FILENAME).read_text(encoding="utf-8")
    except OSError:
        return ""


def _cfg(store: SessionStore) -> campaign.CampaignConfig | None:
    try:
        return campaign.load(store.root)
    except campaign.CampaignConfigError:
        return None


def _sources(store: SessionStore) -> dict[str, Any]:
    entries = store.snapshots.snapshots()
    run = campaign.current_run(store.root, entries)
    snaps = [[e["snapshot_id"], e["save_time"]] for e in intervals.ours(entries, run)]
    sessions = {
        s["session_id"]: {
            "interval": [s["interval"].get("start"), s["interval"].get("end")],
            "logs": sorted(lg.get("sha256") or lg["log"]
                           for lg in store.get(s["session_id"]).get("logs") or []),
        }
        for s in store.sessions()
    }  # fmt: skip
    return {"snapshots": snaps, "sessions": sessions,
            "campaign": _hash(_campaign_text(store))}  # fmt: skip


def _key(sources: dict[str, Any]) -> str:
    return _hash(EVENTS_SCHEMA_VERSION, sources)


def _approvals(state: dict[str, Any]) -> dict[str, dict[str, int]]:
    return {
        c["companion"]: {k: v for k, v in (c.get("towards") or {}).items() if _int(v) is not None}
        for c in (state.get("ecs") or {}).get("approval") or [] if c.get("companion")
    }  # fmt: skip


def _cached_pair(store: SessionStore, a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """``events`` of the diff from ``a`` to ``b`` and ``approval`` of both, from the cache when
    it is there."""
    path = _root(store) / DIFFS / f"{a['snapshot_id']}__{b['snapshot_id']}.json"
    cached = _read(path)
    if cached and cached.get("schema_version") == EVENTS_SCHEMA_VERSION and "approval" in cached:
        return cached
    out = {"schema_version": EVENTS_SCHEMA_VERSION, "pair": [a["snapshot_id"], b["snapshot_id"]],
           "events": _pair(store, a, b),
           "approval": [_approvals(_state(store, a["snapshot_id"])),
                        _approvals(_state(store, b["snapshot_id"]))]}  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(out, path)
    return out


def _approval_changes(logs: list[dict[str, Any]],
                      anchors: list[tuple[str, dict[str, dict[str, int]]]]) -> None:  # fmt: skip
    """Turn the log's approval totals into changes: from the pair's previous total in the log,
    else from the newest save before. Changes of at least 5 points get salience 2."""
    last: dict[tuple[str, str], tuple[str, int]] = {}
    for ev in sorted((e for e in logs if e["kind"] == "approval"), key=lambda e: e["at"]):
        d = ev["data"]
        key = (d["companion"], d["towards"])
        prev = last.get(key)
        saved = [(at, m.get(key[0], {}).get(key[1])) for at, m in anchors if at <= ev["at"]]
        saved = [(at, v) for at, v in saved if v is not None]
        if saved and (prev is None or saved[-1][0] > prev[0]):
            prev = saved[-1]  # type: ignore[assignment]
        d["before"] = prev[1] if prev else None
        d["delta"] = d["after"] - prev[1] if prev else None
        if d["delta"] is not None and abs(d["delta"]) >= APPROVAL_MIN:
            ev["salience"] = SALIENCE["approval"]
        if not ev.get("undone"):  # the story went on from the total before the reload
            last[key] = (ev["at"], d["after"])


def _write_json(obj: Any, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _session_of(
    at: str, spans: list[tuple[str, datetime.datetime, datetime.datetime]]
) -> str | None:
    when = intervals.parse(at)
    if when is None:
        return None
    return next((sid for sid, a, b in spans if a <= when <= b + intervals.AFTER_MARGIN), None)


def build(store: SessionStore) -> list[dict[str, Any]]:
    """Every event of the campaign, sorted by time (diffs from the cache when there)."""
    entries = store.snapshots.snapshots()
    ours = intervals.ours(entries, campaign.current_run(store.root, entries))
    pairs = [_cached_pair(store, a, b) for a, b in itertools.pairwise(ours)]
    diffs = [ev for p in pairs for ev in p["events"]]
    anchors = [(_at(a["save_time"]) or "", p["approval"][0])
               for a, p in zip(ours, pairs, strict=False)]  # fmt: skip
    anchors += [(_at(ours[-1]["save_time"]) or "", pairs[-1]["approval"][1])] if pairs else []
    logs = [
        ev
        for s in store.sessions()
        for ev in _from_log(chronicle.events(store, s["session_id"]), s["session_id"])
    ]
    known = chronicle.people(_cfg(store))
    for ev in diffs + logs:
        ev["actors"] = [_resolve(a, known) for a in ev["actors"]]
    _approval_changes(logs, anchors)
    events = [ev for ev in fuse(diffs, logs) if ev["salience"] >= 2]
    spans = []
    for s in store.sessions():
        a, b = (
            intervals.parse(s["interval"].get("start")),
            intervals.parse(s["interval"].get("end")),
        )
        if a is not None and b is not None:
            spans.append((s["session_id"], a, b))
    for ev in events:
        ev["session_id"] = _session_of(ev["at"], spans)
    events.sort(key=lambda ev: (ev["at"], ev["id"]))
    return events


def _resolve(who: dict[str, Any], known: Any) -> dict[str, Any]:
    """``template``, ``character`` and ``player`` from ``campaign.toml`` as it is now: by the
    log's game id or the diff's template, else by name."""
    out = {k: v for k, v in who.items() if k != "_id"}
    key = who.get("_id") or who.get("template") or ""
    found = chronicle.actor({"id": key, "name": who["name"]}, known)
    return out | {k: found[k] for k in ("template", "character", "player") if found.get(k)}


def _write(store: SessionStore, sources: dict[str, Any], events: list[dict[str, Any]]) -> None:
    root = _root(store)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / (INDEX + ".tmp")
    tmp.write_text("".join(json.dumps(ev, ensure_ascii=False) + "\n" for ev in events), "utf-8")
    os.replace(tmp, root / INDEX)
    counts: dict[str, int] = {}
    for ev in events:
        counts[ev["kind"]] = counts.get(ev["kind"], 0) + 1
    _write_json({"schema_version": EVENTS_SCHEMA_VERSION, "key": _key(sources),
                 "built_at": intervals.iso_ms(datetime.datetime.now(datetime.UTC)),
                 "sources": sources, "counts": counts}, root / META)  # fmt: skip


def index(store: SessionStore) -> list[dict[str, Any]]:
    """The index, rebuilt first when its sources have changed since it was written."""
    sources = _sources(store)
    meta = _read(_root(store) / META) or {}
    path = _root(store) / INDEX
    if meta.get("key") == _key(sources) and path.is_file():
        return [json.loads(r) for r in path.read_text("utf-8").splitlines() if r.strip()]
    events = build(store)
    _write(store, sources, events)
    return events


def rebuild(store: SessionStore) -> list[dict[str, Any]]:
    """Drop the cache and the index and build them again from the sources."""
    root = _root(store)
    if (root / DIFFS).is_dir():
        shutil.rmtree(root / DIFFS)
    (root / META).unlink(missing_ok=True)
    return index(store)


def query(events: list[dict[str, Any]], start: str | None = None, end: str | None = None,
          session: str | None = None, kinds: Iterable[str] | None = None,
          min_salience: int = 2) -> list[dict[str, Any]]:  # fmt: skip
    """Events between ``start`` and ``end`` (UTC, either may be missing), of a session, of some
    kinds, of at least a salience."""
    a, b = intervals.parse(start), intervals.parse(end)
    wanted = set(kinds or ())
    out = []
    for ev in events:
        at = intervals.parse(ev["at"])
        if at is None or (a and at < a) or (b and at > b):
            continue
        if session is not None and ev.get("session_id") != session:
            continue
        if (wanted and ev["kind"] not in wanted) or ev["salience"] < min_salience:
            continue
        out.append(ev)
    return out


def quest_titles(store: SessionStore) -> dict[str, str]:
    """Quest titles (game text: never stored in the index): ``quest_titles`` of the newest
    snapshot's state, then the titles of the newest ``state_text.json`` (where the extraction
    writes them with the game's texts), without the game's ``%%%`` placeholders."""
    entries = store.snapshots.snapshots()
    ours = intervals.ours(entries, campaign.current_run(store.root, entries))
    if not ours:
        return {}
    titles = dict(_state(store, ours[-1]["snapshot_id"]).get("quest_titles") or {})
    for e in reversed(ours):
        texts = _read(store.snapshots.path(e["snapshot_id"]) / "state_text.json")
        if texts is None:
            continue
        for qid, q in (upgrade_state_text(texts).get("quests") or {}).items():
            if isinstance(q, dict) and isinstance(q.get("title"), str):
                titles[qid] = q["title"]
        break
    return {q: v for q, v in titles.items() if v and not v.startswith("%%%")}

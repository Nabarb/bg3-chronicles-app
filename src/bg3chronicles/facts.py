"""Structured facts of a campaign as read-only tools (M4-12): approval, relationships, party,
quests, choices, deaths and fights at any moment, each with the sources it comes from.

One layer for whoever asks questions with a language model: the MCP server (M4-13, ADR-020) and
the local assistant (M5). No model and no search index here, and nothing of the campaign is
written but the derived events index (:mod:`.events`).

**A moment** (``at``) is nothing (now), the id of a snapshot, a session (id or number: its end) or
a UTC time. The state is the newest save's at or before it: ``moment.snapshot`` says which one,
and what the logs know happened between that save and the moment is in ``later``.

**Times.** ``at`` with ``time_quality``: ``exact`` from a log, ``estimated`` from the game's clock,
``window`` when it is only known to be between two saves (``at_from`` and ``at``), ``before`` when
it was already so in the campaign's first save, ``at``.

**Sources** have the shapes of the events index (``{"log", "n", "session"}`` and
``{"diff", "section"}``) and one more, ``{"snapshot", "path"}``: a JSON Pointer in that snapshot's
``state.json``.

**Flags** are the game's internal names. Many true ones say something about the world the table has
not found out yet (who is in a prison nobody visited): only those that name an outcome are given,
and never the false ones, which would tell what could have happened.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from bg3chronicles import campaign
from bg3chronicles import events as ev_mod
from bg3chronicles.campaign.config import CampaignConfig
from bg3chronicles.diff.semantic import pointer
from bg3chronicles.export.markdown import HIDDEN, _classes, _sheet
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.sessions import chronicle, combats, intervals
from bg3chronicles.sessions.store import SessionStore, _read

Json = dict[str, Any]


class FactsError(ValueError):
    """A question that cannot be answered; ``code`` is a message key (``cli_error_<code>``)."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


# --------------------------------------------------------------------------- moments


@dataclass
class Moment:
    """The campaign up to a moment: its saves, oldest first, the last one being the state."""

    store: SessionStore
    at: str | None  # None: now
    snaps: list[Json]  # the index entries of the playthrough's saves up to the moment
    cfg: CampaignConfig | None
    _states: dict[str, Json] = field(default_factory=dict)

    def state(self, i: int = -1) -> Json:
        sid = self.snaps[i]["snapshot_id"]
        if sid not in self._states:
            self._states[sid] = ev_mod._state(self.store, sid)
        return self._states[sid]

    def time(self, i: int = -1) -> str:
        return ev_mod._at(self.snaps[i]["save_time"]) or ""

    def source(self, *path: Any, i: int = -1) -> Json:
        return {"snapshot": self.snaps[i]["snapshot_id"], "path": pointer(*path)}

    def since(self, i: int) -> Json:
        """When something first seen in save ``i`` came to be."""
        if i == 0:
            return {"at": self.time(0), "time_quality": "before"}
        return {"at": self.time(i), "at_from": self.time(i - 1), "time_quality": "window"}

    def includes(self, at: str) -> bool:
        return self.at is None or at <= self.at

    def events(self, *kinds: str) -> list[Json]:
        """The events up to the moment that the story kept: what a reload undid is left out."""
        return [
            e for e in ev_mod.index(self.store)
            if e["kind"] in kinds and not e.get("undone") and self.includes(e["at"])
        ]  # fmt: skip

    def later(self, *kinds: str) -> list[Json]:
        """The events between the save and the moment, which the state does not have yet."""
        return [_event(e) for e in self.events(*kinds) if e["at"] > self.time()]

    def to_json(self) -> Json:
        state = self.state()
        return {
            "at": self.at or "now",
            "snapshot": self.snaps[-1]["snapshot_id"],
            "saved_at": self.time(),
            "game_day": state.get("game_day"),
        }


def _event(e: Json) -> Json:
    keys = ("kind", "at", "at_from", "time_quality", "data", "session_id", "sources")
    who = [ev_mod._name(a) for a in e["actors"]]
    return {k: e[k] for k in keys if e.get(k) is not None} | ({"who": who} if who else {})


def _when(e: Json) -> Json:
    return {k: e[k] for k in ("at", "at_from", "time_quality") if e.get(k) is not None}


def session_id(store: SessionStore, wanted: Any) -> str:
    """The session with an id or a number."""
    text = str(wanted).strip()
    for s in store.sessions():
        if text in (s["session_id"], str(s["number"])):
            return str(s["session_id"])
    known = ", ".join(f"{s['number']} ({s['session_id']})" for s in store.sessions())
    raise FactsError("facts_no_session", session=text, known=known or "-")


def moment(store: SessionStore, at: Any = None) -> Moment:
    entries = store.snapshots.snapshots()
    snaps = intervals.ours(entries, campaign.current_run(store.root, entries))
    if not snaps:
        raise FactsError("facts_no_snapshot")
    end: str | None = None
    text = "" if at is None else str(at).strip()
    if text:
        ids = [e["snapshot_id"] for e in snaps]
        when = intervals.parse(text) if re.match(r"\d{4}-\d\d-\d\d[T ]\d\d:", text) else None
        if text in ids:
            snaps = snaps[: ids.index(text) + 1]
            end = ev_mod._at(snaps[-1]["save_time"])
        elif when is not None:
            end = intervals.iso_ms(when)
        else:
            session = store.get(session_id(store, text))
            after = session.get("snapshot_after")
            if after in ids:
                snaps = snaps[: ids.index(after) + 1]
                end = ev_mod._at(snaps[-1]["save_time"])
            else:
                end = ev_mod._at(session["interval"].get("end"))
                if end is None:
                    raise FactsError("facts_no_snapshot")
        snaps = [e for e in snaps if (ev_mod._at(e["save_time"]) or "") <= (end or "")]
        if not snaps:
            raise FactsError("facts_no_snapshot")
    return Moment(store, end, snaps, ev_mod._cfg(store))


def _norm(name: Any) -> str:
    return re.sub(r"[^\w]|_", "", str(name or "")).casefold()


def _pick(wanted: str | None, names: list[str], cfg: CampaignConfig | None = None) -> set[str]:
    """The names that match, however they are written; a player's nickname is their characters."""
    if not wanted:
        return set(names)
    keys = {_norm(wanted)}
    if cfg is not None:
        keys |= {_norm(c.name) for c in cfg.characters if _norm(c.player) == _norm(wanted)}
    found = {n for n in names if _norm(n) in keys}
    if not found:
        raise FactsError("facts_no_name", name=wanted, known=", ".join(sorted(set(names))) or "-")
    return found


# --------------------------------------------------------------------------- approval


def _approval_points(m: Moment) -> dict[tuple[str, str], list[Json]]:
    """Every change of approval of each pair, oldest first: from the logs at their time, else
    from the first save that has the new value."""
    seen: list[tuple[str, int, tuple[str, str], int, Json, int | None]] = []
    for i in range(len(m.snaps)):
        for j, c in enumerate((m.state(i).get("ecs") or {}).get("approval") or []):
            for who, value in (c.get("towards") or {}).items():
                if c.get("companion") and ev_mod._int(value) is not None:
                    src = m.source("ecs", "approval", j, "towards", who, i=i)
                    seen.append((m.time(i), 1, (c["companion"], who), value, src, i))
    for s in m.store.sessions():
        sid = s["session_id"]
        for e in ev_mod.from_log(chronicle.events(m.store, sid), sid):
            d = e["data"]
            if e["kind"] == "approval" and not e.get("undone") and m.includes(e["at"]) \
                    and d["companion"] and d["towards"]:  # fmt: skip
                pair = (d["companion"], d["towards"])
                seen.append((e["at"], 0, pair, d["after"], e["sources"][0], None))
    out: dict[tuple[str, str], list[Json]] = {}
    for at, _, pair, value, src, k in sorted(seen, key=lambda x: (x[0], x[1])):
        points = out.setdefault(pair, [])
        if points and points[-1]["value"] == value:
            if k is not None:  # the newest save that has it still
                points[-1]["seen"] = src
            continue
        when = {"at": at, "time_quality": "exact"} if k is None else m.since(k)
        delta = {"delta": value - points[-1]["value"]} if points else {}
        points.append({"value": value, **delta, **when, "source": src, "seen": None})
    return out


def _highest(pairs: dict[str, list[Json]]) -> Json | None:
    """Who has the most approval, alone or tied, and since when they have had it."""
    marks = sorted({p["at"] for points in pairs.values() for p in points})
    top: tuple[str, ...] = ()
    since = ""
    value = 0
    for at in marks:
        now = {
            w: v[-1]["value"] for w, ps in pairs.items() if (v := [p for p in ps if p["at"] <= at])
        }
        value = max(now.values())
        best = tuple(sorted(w for w, v in now.items() if v == value))
        if best != top:
            top, since = best, at
    if not top:
        return None
    # the change that made it so: the leaders' own if there is one, else who they passed
    changed = [(w, p) for w, ps in pairs.items() for p in ps if p["at"] == since]
    made = [x for x in changed if x[0] in top] or changed
    return {"who": list(top), "value": value, "since": _when(made[0][1]),
            "sources": [p["source"] for _, p in made]}  # fmt: skip


def approval(
    store: SessionStore,
    companion: str | None = None,
    character: str | None = None,
    at: Any = None,
) -> Json:
    m = moment(store, at)
    points = _approval_points(m)
    companions = _pick(companion, [c for c, _ in points]) if points else set()
    characters = _pick(character, [w for _, w in points], m.cfg) if points else set()
    out = []
    for name in sorted(companions):
        pairs = {w: ps for (c, w), ps in points.items() if c == name}
        towards = []
        for who, ps in sorted(pairs.items(), key=lambda x: (-x[1][-1]["value"], x[0])):
            if who not in characters:
                continue
            last = ps[-1]
            towards.append({
                "character": who, "value": last["value"], "since": _when(last),
                "sources": [last["source"], *([last["seen"]] if last["seen"] else [])],
                "history": [
                    {k: p[k] for k in ("value", "delta") if k in p} | _when(p)
                    | {"sources": [p["source"]]} for p in ps
                ],
            })  # fmt: skip
        if towards:
            out.append({"companion": name, "highest": _highest(pairs), "towards": towards})
    return {"moment": m.to_json(), "approval": out}


# --------------------------------------------------------------------------- flags

_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


def _words(text: str) -> frozenset[str]:
    return frozenset(_WORD.findall(text))


OUTCOMES = _words(
    "Saved Rescued Freed Spared Sided Betrayed Killed Murdered Dead Defeated Executed Agreed "
    "Refused Accepted Convinced Persuaded Deceived Intimidated Attacked Stole Stolen Destroyed "
    "Taken Gave Given Paid Resolved Peacefully Peaceful Disarmed Joined Recruited Hostile "
    "Victory Exploded Released Poisoned Lied Promised"
)
# not an outcome of the party's: possibilities, the engine's housekeeping, the world's plans
NOISE = _words(
    "Not Can Could Should Would If When Before Block Queue Debug Behaviour Behavior Available "
    "Is Are Was Were Stop Spotting Ready Tries Wants Will Going Spotted Checkpoint Group Groups "
    "Jail Jergal Resurrect Resurrection Hirelings Mentioned Knows Hasmet Clear Update Order "
    "Check Near Encountered"
)
MAYBE = _words("Not Can Could Was Were Queue Want Wants Ask Block Previous Previously")
RELATION = (("partnered", {"Partnered"}), ("dating", {"Dating"}), ("night_together", {"Sex"}))


def _flags(m: Moment) -> dict[str, int]:
    """The resolved flags that are true at the moment, with the save they have been true since."""
    since: dict[str, int] = {}
    for i in range(len(m.snaps)):
        now = {f for f in m.state(i).get("flags_true") or [] if "_" in f}
        since = {f: since.get(f, i) for f in now}
    return since


def _flag(m: Moment, name: str, i: int) -> Json:
    path = ("flags_true", m.state()["flags_true"].index(name))
    return {"flag": name, "since": m.since(i), "sources": [m.source(*path)]}


def relationships(store: SessionStore, companion: str | None = None, at: Any = None) -> Json:
    m = moment(store, at)
    known = sorted({c for c, _ in _approval_points(m)})
    wanted = _pick(companion, known) if known else set()
    found: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for flag, i in _flags(m).items():
        words = _words(flag)
        if words & MAYBE or not flag.startswith("ORI_"):
            continue
        for kind, marks in RELATION:
            if words & marks:
                for name in wanted:
                    if _norm(name) in _norm(flag):
                        found.setdefault((name, kind), []).append((i, flag))
    out = []
    for (name, kind), flags in sorted(found.items()):
        flags.sort()  # several flags say the same thing: since the first of them
        first = _flag(m, flags[0][1], flags[0][0])
        out.append({"companion": name, "relationship": kind, "with": None, "since": first["since"],
                    "sources": [_flag(m, f, i)["sources"][0] for i, f in flags]})  # fmt: skip
    return {"moment": m.to_json(), "relationships": out}


def _outcome(flag: str) -> bool:
    """Whether a flag names an outcome: in its last part, the others are the quest's name."""
    last = _words(flag.rsplit("_", 1)[-1])
    return bool(last & OUTCOMES) and not _words(flag) & NOISE


def _same_flag(flag: str) -> str:
    """The flag without the marks that make several of one fact."""
    return re.sub(r"_(State|Event)_", "_", flag).replace("PermaDefeated", "Defeated").replace(
        "Permadefeated", "Defeated")  # fmt: skip


def choices(store: SessionStore, session: Any = None, at: Any = None) -> Json:
    sid = session_id(store, session) if session is not None else None
    m = moment(store, sid if sid and at is None else at)
    first = 0
    if sid:
        before = store.get(sid).get("snapshot_before")
        ids = [e["snapshot_id"] for e in m.snaps]
        first = ids.index(before) + 1 if before in ids else 0
    kept: dict[str, tuple[int, str]] = {}
    for flag, i in sorted(_flags(m).items(), key=lambda x: (x[1], x[0])):
        if i >= first and _outcome(flag):
            kept.setdefault(_same_flag(flag), (i, flag))
    out = [{**_flag(m, flag, i), "area": flag.split("_")[0]} for i, flag in kept.values()]
    return {"moment": m.to_json(), "choices": out}


# --------------------------------------------------------------------------- party


def party(store: SessionStore, at: Any = None) -> Json:
    m = moment(store, at)
    state = m.state()
    sheets = list((state.get("ecs") or {}).get("party") or [])
    chars = {c.template.lower(): c for c in m.cfg.characters} if m.cfg else {}

    def names(i: int) -> set[str]:
        s = m.state(i)
        rows = (s.get("ecs") or {}).get("party") or s.get("party") or []
        return {_norm(r.get("template") or r.get("name") or r.get("origin")) for r in rows}

    out = []
    # the sheets when there are any, else the party of an old extraction
    for j, row in enumerate(sheets or state.get("party") or []):
        plain = row if not sheets else next(
            (p for p in state.get("party") or [] if _sheet(p, sheets) is row), {})  # fmt: skip
        sheet = row if sheets else None
        key = _norm(row.get("template") or row.get("name") or row.get("origin"))
        i = len(m.snaps) - 1
        while i > 0 and key in names(i - 1):
            i -= 1
        c = chars.get(str(row.get("template")).lower())
        path = ("ecs", "party", j) if sheets else ("party", j)
        member = {
            "name": (c.name if c else None) or row.get("name") or row.get("origin"),
            "player": c.player if c else None,
            "level": row.get("level"), "xp": row.get("xp"), "hp": row.get("hp"),
            "classes": _classes(_with_names(sheet, plain), plain),
            "abilities": row.get("abilities"),
        }  # fmt: skip
        out.append({k: v for k, v in member.items() if v is not None}
                   | {"since": m.since(i), "sources": [m.source(*path)]})  # fmt: skip
    return {
        "moment": m.to_json(),
        "party": out,
        "changes": [_event(e) for e in m.events("party.join", "party.leave", "level.up")],
        "later": m.later("party.join", "party.leave", "level.up"),
    }


def _with_names(sheet: Json | None, plain: Json) -> Json | None:
    """The sheet, unless its classes are only the game's ids: then the plain party's names."""
    rows = (sheet or {}).get("classes") or []
    if any(ev_mod._int(c.get("level")) is None or len(str(c.get("cls"))) == 36 for c in rows):
        return None if plain.get("cls") else sheet
    return sheet


# --------------------------------------------------------------------------- quests


def quests(store: SessionStore, quest: str | None = None, status: str | None = None,
           at: Any = None) -> Json:  # fmt: skip
    m = moment(store, at)
    titles = ev_mod.quest_titles(store)
    texts: dict[tuple[str, Any], str] = {}
    for i in range(len(m.snaps)):  # the newest text of each step the party has reached
        raw = _read(store.snapshots.path(m.snaps[i]["snapshot_id"]) / "state_text.json")
        for qid, q in ((upgrade_state_text(raw) if raw else {}).get("quests") or {}).items():
            if isinstance(q, dict):
                for s in q.get("steps") or []:
                    if isinstance(s, dict) and s.get("text"):
                        texts[qid, s.get("id")] = s["text"]
    times: dict[tuple[str, str], Json] = {}
    for e in m.events("quest.new", "quest.step", "quest.done"):
        d = e["data"]
        for step in d.get("steps") or [d.get("step")]:
            times.setdefault((d["quest"], step or e["kind"]), e)
        times.setdefault((d["quest"], e["kind"]), e)
    out = []
    for qid, q in (m.state().get("quests") or {}).items():
        title = titles.get(qid) or qid
        done = q.get("category") == "CompletedQuests"
        if qid.startswith(HIDDEN) or (status and status != ("done" if done else "open")):
            continue
        if quest and _norm(quest) not in _norm(qid) and _norm(quest) not in _norm(title):
            continue
        ended = times.get((qid, "quest.done")) if done else None
        steps = []
        reached = list(enumerate(q.get("steps") or []))
        for j, s in reached if quest else reached[-1:]:
            found = times.get((qid, s))
            steps.append({"id": s, "text": texts.get((qid, s)),
                          "when": _when(found) if found else None,
                          "sources": [*(found["sources"] if found else []),
                                      m.source("quests", qid, "steps", j)]})  # fmt: skip
        out.append({
            "id": qid, "title": title, "status": "done" if done else "open",
            "done": _when(ended) if ended else None,
            "steps_reached": len(reached),
            "steps": [{k: v for k, v in s.items() if v is not None} for s in steps],
            "sources": [*(ended["sources"] if ended else []),
                        m.source("quests", qid)],
        })  # fmt: skip
    if quest and not out and not status:
        raise FactsError("facts_no_quest", quest=quest)
    kinds = ("quest.new", "quest.step", "quest.done")
    return {
        "moment": m.to_json(),
        "quests": sorted(
            ({k: v for k, v in q.items() if v is not None} for q in out),
            key=lambda q: (q["status"] == "done", str(q["title"])),
        ),
        "later": m.later(*kinds),
    }


# --------------------------------------------------------------------------- deaths and fights


def deaths(store: SessionStore, at: Any = None) -> Json:
    m = moment(store, at)
    fallen: list[Json] = []
    others: list[Json] = []
    alive_again = m.events("resurrect")
    index = ev_mod.index(store)
    for e in index:
        if e["kind"] != "death" or not m.includes(e["at"]):
            continue
        who = ev_mod._name(e["actors"][0]) if e["actors"] else e["data"].get("name")
        row = {"who": who, **_when(e), "session_id": e.get("session_id"), "sources": e["sources"]}
        if "log" not in e["sources"][0]:
            others.append(row)
            continue
        row["player"] = e["actors"][0].get("player")
        row["undone"] = bool(e.get("undone"))  # the game was reloaded from before it
        back = None if row["undone"] else next(
            (r for r in alive_again if r["at"] >= e["at"] and ev_mod._name(r["actors"][0]) == who),
            None)  # fmt: skip
        row["resurrected"] = {**_when(back), "sources": back["sources"]} if back else None
        fallen.append(row)
    first = (m.state(0).get("ecs") or {}).get("dead_globals") or []
    already = [
        {"who": d["name"], **m.since(0), "sources": [m.source("ecs", "dead_globals", j, i=0)]}
        for j, d in enumerate(first) if d.get("name")
    ]  # fmt: skip
    return {"moment": m.to_json(), "party": fallen, "characters": already + others}


FIGHT = ("start", "end", "seconds", "rounds", "foes", "kills", "killers", "downed", "died",
         "dealt", "healed", "strongest", "undone")  # fmt: skip


def fights(store: SessionStore, session: Any = None) -> Json:
    wanted = session_id(store, session) if session is not None else None
    totals: dict[str, Counter[str]] = {k: Counter() for k in combats.TOTALS}
    found: list[Json] = []
    played = []
    strongest: Json | None = None
    for s in store.sessions():
        sid = s["session_id"]
        evs = chronicle.events(store, sid) if wanted in (None, sid) else []
        if not evs:
            continue
        numbers = chronicle.summary(evs)
        for k in combats.TOTALS:
            totals[k].update(numbers[k])
        if hit := numbers["strongest"]:
            strongest = combats._stronger({**hit, "session_id": sid}, strongest)
        for f in numbers["combats"]:
            row = {k: f[k] for k in FIGHT}
            found.append({"session_id": sid, **row,
                          "sources": [{"log": f["log"], "n": f["n"], "session": sid}]})  # fmt: skip
        logs = sorted({e["log"] for e in evs})
        played.append({"session_id": sid, "number": s["number"],
                       "sources": [{"log": log, "session": sid} for log in logs]})  # fmt: skip
    counts = {k: dict(v.most_common()) for k, v in totals.items()}
    return {
        "sessions": played,
        "totals": {**counts, "mvp": combats._mvp(counts), "strongest": strongest},
        "fights": found,
    }


# --------------------------------------------------------------------------- the tools

_AT = {
    "type": "string",
    "description": "The moment: a UTC time (2026-12-03T22:10:00Z), a session's id or number (its "
    "end), or a snapshot id. Leave out for now.",
}
_SESSION = {"type": "string", "description": "A session's id or number."}


def _text(description: str) -> Json:
    return {"type": "string", "description": description}


@dataclass(frozen=True)
class Tool:
    """A question a model can ask. ``description`` and ``params`` are for the model, in English
    like the names of the fields; what the person reads is in the message catalogs."""

    name: str
    description: str
    params: dict[str, Json]
    run: Callable[..., Json]

    @property
    def schema(self) -> Json:
        return {"type": "object", "properties": self.params, "additionalProperties": False}


TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool(
            "approval",
            "How much each companion approves of each player character at a moment, who has the "
            "most and since when, and every known change.",
            {
                "companion": _text("Only this companion, e.g. Shadowheart."),
                "character": _text("Only towards this character, or this player's characters."),
                "at": _AT,
            },
            approval,
        ),
        Tool(
            "relationships",
            "Romances the save knows of: dating, partnered, a night together. The game does not "
            "say with which player character, so 'with' is always null: do not guess it.",
            {"companion": _text("Only this companion."), "at": _AT},
            relationships,
        ),
        Tool(
            "party",
            "Who is in the party at a moment: player, level, classes, hit points; and every known "
            "join, leave and level-up.",
            {"at": _AT},
            party,
        ),
        Tool(
            "quests",
            "The quests of the journal at a moment, open or done, each with its latest step. Ask "
            "for one quest to have every step reached and when.",
            {
                "quest": _text("Only quests whose title or id contains this."),
                "status": {"type": "string", "enum": ["open", "done"]},
                "at": _AT,
            },
            quests,
        ),
        Tool(
            "choices",
            "Outcomes the save recorded (who was spared, freed, betrayed...), as the game's "
            "internal flag names. They are hints: confirm them with the journal or the "
            "transcript, and do not reveal what the table may not have seen. Ask for one session "
            "when you can: the whole campaign is long.",
            {"session": _SESSION, "at": _AT},
            choices,
        ),
        Tool(
            "deaths",
            "Deaths of party members, with their resurrection, and of named characters. 'undone' "
            "means the game was reloaded from before it.",
            {"at": _AT},
            deaths,
        ),
        Tool(
            "fights",
            "Fights and their numbers from the logs, for a session or the whole campaign: kills, "
            "damage, healing, downs. 'undone' fights are not in the totals.",
            {"session": _SESSION},
            fights,
        ),
    )
}


def arguments(name: str, params: dict[str, Json], args: Json | None) -> Json:
    """The arguments a model gave to the tool ``name``, checked against its ``params``."""
    given: Json = {}
    for key, value in (args or {}).items():
        spec = params.get(key)
        if spec is None:
            raise FactsError("facts_bad_argument", tool=name, argument=key)
        if value is None or value == "":
            continue
        if isinstance(value, int) and not isinstance(value, bool):
            value = str(value)  # models write a session's number as a number
        if not isinstance(value, str) or value not in spec.get("enum", [value]):
            raise FactsError("facts_bad_argument", tool=name, argument=key)
        given[key] = value
    return given


def call(store: SessionStore, name: str, args: Json | None = None) -> Json:
    """Run a tool by name with the arguments a model gave."""
    tool = TOOLS.get(name)
    if tool is None:
        raise FactsError("facts_no_tool", tool=name, known=", ".join(TOOLS))
    return tool.run(store, **arguments(name, tool.params, args))

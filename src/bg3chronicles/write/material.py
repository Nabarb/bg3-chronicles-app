"""What the language model writes the journal from (M2-09): the session's facts, the table and
the transcript, each piece with an id the journal can cite (M2-10).

- **Facts** come from the semantic diff of the session's snapshots, each with the next one (M4-16;
  ``between`` says which part of the evening), and from the "after"
  state: quests, approval, party, items, deaths, days, dialogs with their rolls. Those of the
  fights (one each, then the session's numbers) come from the Chronicle log (M4-06), and their
  ``path`` names its lines: ``log/<sitting>/<n>``. Each has an id,
  ``F01``, ``F02``... in a fixed order, and keeps the JSON Pointer of the diff entry it comes
  from (``path``), so a citation can be checked against the snapshots.
- **Deaths** are facts only when the log or the table says so (:func:`confirmed_deaths`): the game
  also marks as dead characters the evening never met, and their names would be a spoiler.
- **Log**: the evening's Chronicle log in short rows (:mod:`..sessions.condensed`), with ids
  ``E001``.
- **Transcript** lines keep the ids of the merged transcript (``L0001``); the game's dialogs are
  placed among them at their estimated time (:mod:`..sessions.timeline`) with their fact id, and
  so are the fights, at their exact one.
- **Table**: players and the characters they play, from ``campaign.toml``.
- **Previous chronicle**: the latest chronicle of the session before, for continuity, and the
  highlights the user kept from it.

Everything is local data; it leaves the PC only inside a prompt the user chose to send.
"""

from __future__ import annotations

import datetime
import itertools
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from bg3chronicles.campaign.config import CampaignConfig
from bg3chronicles.diff import semantic_diff
from bg3chronicles.export.markdown import COMMON_ITEMS, HIDDEN, _classes, _sheet
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.sessions import chronicle, combats, condensed, highlights, intervals, timeline
from bg3chronicles.sessions import transcript as tr_mod
from bg3chronicles.sessions.store import SessionStore
from bg3chronicles.write import pricing

MAX_ITEMS = 60  # named items gained; the rest is counted
# fact fields kept for the validator, not sent
PROMPT_SKIP = ("path", "snapshot", "file", "t", "step_ids")
UNKNOWN = "unknown"  # the speaker of a dialog nobody can name
# what a small local model gets with the chronicle, to write the narrative
BRIEF = ("quest_new", "quest_completed", "party_joined", "party_left", "level_up", "death",
         "combat", "session_stats")  # fmt: skip
# the table telling a death, in the languages of the journal
_DEATH = re.compile(
    r"\b(?:mort[oiae]|muor\w+|uccis\w+|uccid\w+|ammazza\w*|dead|died|dies|killed)\b", re.IGNORECASE
)
_HANDLE = re.compile(r"^h[0-9a-f]{8}g")  # a name the game's texts do not have


@dataclass
class Material:
    session: dict[str, Any]  # number, label, played_on, campaign
    table: list[dict[str, Any]]  # players with their characters
    state: dict[str, Any]  # where the party is after the session
    facts: list[dict[str, Any]]  # each with "id" and "path"
    events: list[dict[str, Any]]  # transcript lines and dialogs, in time order
    log: list[dict[str, Any]] = field(default_factory=list)  # the condensed log (M4-16)
    previous: str | None = None  # the chronicle of the session before
    previous_highlights: list[dict[str, Any]] = field(default_factory=list)  # kept from it (M4-09)
    sources: dict[str, Any] = field(default_factory=dict)  # what it was built from

    @property
    def has_transcript(self) -> bool:
        return any(e["kind"] == "line" for e in self.events)

    def facts_json(self, brief: bool = False) -> str:
        """The facts as a JSON block, the structured part of the prompt: one fact per line,
        without the pointers and file names only the validator needs. ``brief``: the main ones."""

        def dumps(value: Any) -> str:
            return json.dumps(value, ensure_ascii=False, separators=(",", ": "))

        skip = (*PROMPT_SKIP, "steps") if brief else PROMPT_SKIP
        facts = [dumps({k: v for k, v in f.items() if k not in skip})
                 for f in self.facts if not brief or f["kind"] in BRIEF]  # fmt: skip
        head = [f'"session": {dumps(self.session)},', f'"state": {dumps(self.state)},']
        return "\n".join(["{", *head, '"facts": [', ",\n".join(facts), "]", "}"])

    def log_text(self, budget: int) -> str | None:
        """The condensed log in at most about ``budget`` tokens: ``E012 [0:21:58] r2 Annie: Fireball
        -> Kansif 33``. The least important rows go first."""

        def line(r: dict[str, Any]) -> str:
            turn = f" r{r['round']}" if r.get("round") else ""
            undone = " (reloaded)" if r["undone"] else ""
            return f"{r['id']} [{_clock(r['offset_s'])}]{turn} {r['text']}{undone}"

        kept = condensed.fit(self.log, lambda r: pricing.tokens(line(r) + "\n"), budget)
        if not kept:
            return None
        cut = len(self.log) - len(kept)
        more = [f"({cut} less important rows left out)"] if cut else []
        return "\n".join([line(r) for r in kept] + more)

    def transcript_text(self, events: list[dict[str, Any]] | None = None) -> str:
        """One line per event: ``L0012 [0:03:41] Nick (Character): text`` for speech,
        ``~ [0:51:11] dialog: Halsin, Githyanki Crèche [F14]`` for the game's dialogs."""
        out = []
        for e in self.events if events is None else events:
            when = _clock(e["offset_s"])
            if e["kind"] == "line":
                out.append(f"{e['id']} [{when}] {e['who']}: {e['text']}")
            elif e["kind"] == "combat":
                foes = ", ".join(e["foes"]) or "?"
                out.append(f"~ [{when}] combat: {foes} [{e['fact']}]")
            else:
                where = f", {e['place']}" if e.get("place") else ""
                out.append(f"~ [{when}] dialog: {e.get('speaker') or UNKNOWN}{where} [{e['fact']}]")
        return "\n".join(out)

    def to_json(self) -> dict[str, Any]:
        return {
            "session": self.session,
            "table": self.table,
            "state": self.state,
            "facts": self.facts,
            "lines": [e["id"] for e in self.events if e["kind"] == "line"],  # citable (M2-10)
            "log": self.log,
            "previous": self.previous is not None,
            "sources": self.sources,
        }


def _clock(seconds: float) -> str:
    sign = "-" if seconds < 0 else ""
    s = int(abs(seconds))
    return f"{sign}{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _seconds(at: str | None, began: datetime.datetime | None) -> float | None:
    """The time of a log line from the start of the recording."""
    when = intervals.parse(at)
    return (when - began).total_seconds() if when and began else None


def _read(path: Any) -> dict[str, Any] | None:
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data


def table(cfg: CampaignConfig | None) -> list[dict[str, Any]]:
    """The players with the characters they play, then the characters nobody plays."""
    if cfg is None:
        return []
    out: list[dict[str, Any]] = []
    for p in cfg.players:
        chars = [c for c in cfg.characters if c.player == p.nickname]
        out.append(
            {
                "player": p.nickname,
                "characters": [c.name for c in chars if c.kind == "player"],
                "guides": [c.name for c in chars if c.kind != "player"],
            }
        )
    free = [c for c in cfg.characters if c.player is None]
    if free:
        out.append({"player": None, "characters": [], "guides": [c.name for c in free]})
    return out


def _who(cfg: CampaignConfig | None, player: str | None, username: str) -> str:
    """``Nick (Character)`` for a line of speech."""
    name = player or username or "?"
    if cfg and player:
        chars = [c.name for c in cfg.characters if c.player == player and c.kind == "player"]
        if chars:
            return f"{name} ({', '.join(chars)})"
    return name


def _party(state: dict[str, Any]) -> list[dict[str, Any]]:
    sheets = list((state.get("ecs") or {}).get("party") or [])
    out = []
    for m in state.get("party") or []:
        sheet = _sheet(m, sheets)
        out.append(
            {
                "name": m.get("name") or (sheet or {}).get("name") or m.get("origin") or "?",
                "level": (sheet or {}).get("level") or m.get("level"),
                "classes": _classes(sheet, m),
            }
        )
    return out


def facts(
    before: dict[str, Any] | None,
    after: dict[str, Any],
    after_text: dict[str, Any] | None,
    before_text: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """The session's facts with ids, from the diff of the two states (without "before", only
    the dialogs of "after")."""
    diff = semantic_diff(before or {}, after, after_text, before_text)
    found: list[dict[str, Any]] = []

    def add(kind: str, path: str, **fields: Any) -> None:
        found.append(
            {"kind": kind, **{k: v for k, v in fields.items() if v is not None}, "path": path}
        )

    for q in diff["quests"]["new"]:
        if not q["id"].startswith(HIDDEN):
            add(
                "quest_new",
                q["path"],
                quest=q["title"] or q["id"],
                steps=[s["text"] for s in q["steps"] if s.get("text")] or None,
                step_ids=[s["id"] for s in q["steps"]],
            )
    for q in diff["quests"]["updated"]:
        if not q["id"].startswith(HIDDEN):
            add(
                "quest_update",
                q["path"],
                quest=q["title"] or q["id"],
                steps=[s["text"] for s in q["steps_new"] if s.get("text")] or None,
                step_ids=[s["id"] for s in q["steps_new"]],
            )
    for q in diff["quests"]["completed"]:
        if not q["id"].startswith(HIDDEN):
            add("quest_completed", q["path"], quest=q["title"] or q["id"])
    if before is not None:
        for m in diff["party"]["joined"]:
            add("party_joined", m["path"], name=m["name"], level=m["level"])
        for m in diff["party"]["left"]:
            add("party_left", m["path"], name=m["name"])
        for m in diff["party"]["changed"]:
            if "level" in m["changes"]:
                lv = m["changes"]["level"]
                add("level_up", m["path"], name=m["name"], before=lv["before"], after=lv["after"])
        for a in diff["approval"]:
            add(
                "approval",
                a["path"],
                companion=a["companion"],
                towards=a["towards"],
                before=a["before"],
                after=a["after"],
                delta=a["delta"],
            )
        named = [
            e
            for e in diff["inventory"]["added"]
            if e["name"] and not e["item"].startswith(COMMON_ITEMS)
        ]
        for e in named[:MAX_ITEMS]:
            add(
                "item_gained",
                e["path"],
                item=e["name"],
                count=e["count"] if e["count"] > 1 else None,
                owner=e["owner"],
            )
        for d in diff["deaths"]:
            add("death", d["path"], name=d["name"] or d["internal"])
        days = diff["calendar"]["days_passed"]
        if days["delta"]:
            add("days_passed", days["path"], days=days["delta"])
        supplies = diff["camp_supplies"]
        if supplies["delta"]:
            add(
                "camp_supplies",
                supplies["path"],
                before=supplies["before"],
                after=supplies["after"],
            )
        for w in diff["waypoints"]["new"]:
            add("waypoint", w["path"], waypoint=w["id"])
    for d in diff["dialogs"]:
        rolls = [
            {k: r.get(k) for k in ("who", "skill", "success") if r.get(k) is not None}
            for r in d["rolls"]
        ]
        add(
            "dialog",
            d["path"],
            speaker=d["speaker"],
            place=d["place"],
            day=d["day"],
            rolls=rolls or None,
            file=d["file"],
            t=d["t"],
        )
    return _numbered(found)


def _numbered(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    width = max(2, len(str(len(found))))
    return [
        {"id": f"F{i:0{width}d}", **{k: v for k, v in f.items() if k != "id"}}
        for i, f in enumerate(found, 1)
    ]


def _times(counts: dict[str, int]) -> list[str]:
    return [f"{who} ×{n}" if n > 1 else who for who, n in counts.items()]  # noqa: RUF001


def _hit(hit: dict[str, Any] | None) -> dict[str, Any] | None:
    return {"who": hit["who"], "target": hit["target"], "damage": hit["dmg"]} if hit else None


def log_facts(numbers: dict[str, Any], start: str | None) -> list[dict[str, Any]]:
    """The facts of the session's Chronicle log, from :func:`..sessions.combats.summary`: one
    ``combat`` per fight in time order, with its time from the start of the recording, and one
    ``session_stats``. A fight the table lived again after a reload is ``reloaded``, and is not in
    the statistics. Without numbers (no log, nobody fought) none."""
    began = intervals.parse(start)
    found: list[dict[str, Any]] = []
    for f in numbers["combats"]:
        if not (f["foes"] or f["kills"] or f["downed"] or f["died"]):
            continue
        when = intervals.parse(f["start"])
        fact = {
            "kind": "combat",
            "at": _clock((when - began).total_seconds()) if when and began else None,
            "minutes": max(1, round(f["seconds"] / 60)),
            "rounds": f["rounds"] or None,
            "foes": _times(f["foes"]),
            "kills": f["killers"],
            "downs": _times(dict(Counter(f["downed"]))),
            "deaths": _times(dict(Counter(f["died"]))),
            "damage": f["dealt"],
            "healing": f["healed"],
            "strongest_hit": _hit(f["strongest"]),
            "unfinished": f["end"] is None,
            "reloaded": f["undone"],
        }
        found.append({**{k: v for k, v in fact.items() if v},
                      "path": f"log/{f['log']}/{f['n']}", "t": f["start"]})  # fmt: skip
    if not found:
        return []
    mvp = numbers["mvp"]
    stats = {
        "kind": "session_stats",
        "mvp": {"who": mvp["who"], "kills": mvp["kills"], "damage": mvp["dealt"],
                **({"healing": mvp["healed"]} if mvp["healed"] else {})} if mvp else None,
        "most_downs": numbers["most_downed"],
        "strongest_hit": _hit(numbers["strongest"]),
        **{key: numbers[source] for key, source in (
            ("kills", "kills"), ("damage", "dealt"), ("healing", "healed"),
            ("downs", "downed"), ("deaths", "died"), ("friendly_fire", "friendly"))},
    }  # fmt: skip
    if len(stats := {k: v for k, v in stats.items() if v}) > 1:
        found.append({**stats, "path": "log"})
    return found


# ------------------------------------------------------------------ the session's saves (M4-16)


@dataclass
class _Save:
    id: str
    state: dict[str, Any]
    text: dict[str, Any] | None
    time: Any  # when it was saved


def _load(store: SessionStore, sid: str) -> _Save | None:
    folder = store.snapshots.path(sid)
    state, text = _read(folder / "state.json"), _read(folder / "state_text.json")
    if state is None:
        return None
    when = intervals.parse(store.snapshots.meta(sid).get("save_time"))
    return _Save(sid, state, upgrade_state_text(text) if text else None, when)


def _between(store: SessionStore, session: dict[str, Any], after: _Save) -> list[_Save]:
    """The saves made during the session before its last one, oldest first. One whose story the
    last save does not have (a quest step it lacks, a later game time) was undone by a reload."""
    inside = list(session.get("snapshots_inside") or [])
    if after.id not in inside:  # chosen by hand, outside the evening
        return []
    first = session.get("snapshot_before")
    inside = inside[inside.index(first) + 1 if first in inside else 0 : inside.index(after.id)]

    def story(state: dict[str, Any]) -> set[tuple[str, str]]:
        return {
            (q, s) for q, v in (state.get("quests") or {}).items() for s in v.get("steps") or []
        }

    final, top = story(after.state), after.state.get("game_time_s")
    out = []
    for sid in inside:
        save = _load(store, sid)
        if save is None or not story(save.state) <= final:
            continue
        t = save.state.get("game_time_s")
        if isinstance(t, int) and isinstance(top, int) and t > top:
            continue
        out.append(save)
    return out


NET = ("item_gained", "camp_supplies")  # what comes and goes: only what the evening left


def _all_facts(
    before: _Save | None, saves: list[_Save], began: datetime.datetime | None
) -> list[dict[str, Any]]:
    """The facts between each save and the next. With more than two, each says ``between`` which
    moments of the evening it happened."""

    def between(a: _Save | None, b: _Save) -> list[dict[str, Any]]:
        return facts(a.state if a else None, b.state, b.text, a.text if a else None)

    chain = [before, *saves]
    pairs = [(a, b) for a, b in itertools.pairwise(chain) if b is not None]
    if len(pairs) == 1:
        return between(*pairs[0])

    def clock(save: _Save | None, edge: str) -> str:
        known = save is not None and save.time and began and save.time >= began
        return _clock((save.time - began).total_seconds()) if save and known else edge

    def what(f: dict[str, Any]) -> tuple[Any, ...]:
        return (f["kind"], f.get("item"), f.get("owner"))

    found: list[dict[str, Any]] = []
    first: dict[tuple[Any, ...], list[str]] = {}
    seen: set[tuple[Any, Any]] = set()
    for a, b in pairs:
        window = [clock(a, "start"), clock(b, "start")]
        for f in between(a, b):
            if f["kind"] == "dialog":
                if (f["file"], f["t"]) in seen:  # the last 100 of a save hold older ones
                    continue
                seen.add((f["file"], f["t"]))
            if f["kind"] in NET:
                first.setdefault(what(f), window)
                continue
            found.append({**f, "between": window, "snapshot": b.id})
    for f in between(before, saves[-1]):
        if f["kind"] in NET:
            when = first.get(what(f)) if f["kind"] == "item_gained" else None
            found.append({**f, **({"between": when} if when else {})})
    return found


def _speakers(store: SessionStore, saves: list[_Save]) -> dict[tuple[Any, Any], dict[str, Any]]:
    """Who took part in each dialog, by its file and game time, from the names of who said its
    lines (never the lines): ``speaker``, the character spoken to, and ``players``."""
    out: dict[tuple[Any, Any], dict[str, Any]] = {}
    for save in saves:
        players = {p.get("name") for p in (save.state.get("ecs") or {}).get("players") or []}
        data = _read(store.snapshots.path(save.id) / "dialogs_text.json") or {}
        for d in data.get("dialogs") or []:
            names = Counter(ln.get("who") for ln in d.get("lines") or [])
            others = [
                w
                for w, _ in names.most_common()
                if w and w != "Narrator" and w not in players and not _HANDLE.match(w)
            ]
            out[d.get("file"), d.get("t")] = {
                "speaker": d.get("speaker") or (others[0] if others else None),
                "players": [w for w in names if w in players],
            }  # fmt: skip
    return out


def _name_dialogs(found: list[dict[str, Any]], who: dict[Any, Any]) -> list[dict[str, Any]]:
    """The facts with a speaker on every dialog, ``unknown`` when nothing names them, and one fact
    for a scene that the game lists once per player."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[Any, Any]] = set()
    for f in found:
        if f["kind"] == "dialog":
            key = (f.get("file"), f.get("t"))
            if key in seen:
                continue
            seen.add(key)
            known = who.get(key) or {}
            f = {**f, "speaker": f.get("speaker") or known.get("speaker") or UNKNOWN}
            if f["speaker"] == UNKNOWN and (scene := condensed.scene(f.get("file"))):
                f["scene"] = scene
            if known.get("players"):
                f["players"] = known["players"]
        out.append(f)
    return out


def confirmed_deaths(
    names: list[str], evs: list[dict[str, Any]], lines: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Which of the characters that a save calls dead the evening saw die: ``at``, the time in the
    log, or ``lines``, the transcript lines that tell it by name."""
    undone = combats.undone_from(evs)
    died: dict[str, str] = {}
    for e in condensed.deaths(evs):
        if e["log"] not in undone or e["at"] <= undone[e["log"]]:
            died[combats.name(e["data"].get("target") or e["data"].get("who"))] = e["at"]
    told = [e for e in lines if _DEATH.search(e["text"])]
    out: dict[str, dict[str, Any]] = {}
    for n in names:
        if n in died:
            out[n] = {"when": died[n]}
            continue
        last = n.split()[-1] if n.split() else ""
        said = "|".join(re.escape(w) for w in (n, last) if len(w) > 3)
        ids = [e["id"] for e in told if re.search(rf"\b(?:{said})\b", e["text"], re.IGNORECASE)]
        if said and ids:
            out[n] = {"lines": ids[:5]}
    return out


def _dialog_times(
    found: list[dict[str, Any]], evs: list[dict[str, Any]], until: Any
) -> dict[tuple[str, Any], dict[str, Any]]:
    """The dialogs of the log, by log line, with their fact. Both list the dialogs of a file in the
    order they happened; the log may miss the first ones, a save those after it."""
    undone = combats.undone_from(evs)
    limit = intervals.iso_ms(until) if until else None
    logged: dict[str, list[dict[str, Any]]] = {}
    for e in evs:
        if e["kind"] != "dialog_start" or (limit and e["at"] > limit):
            continue
        if e["log"] in undone and e["at"] > undone[e["log"]]:
            continue
        rows = logged.setdefault(condensed.dialog_file(e["data"].get("dialog")), [])
        if rows and (_seconds(e["at"], intervals.parse(rows[-1]["at"])) or 0) < 3:
            continue  # a scene, once per player
        rows.append(e)
    mine: dict[str, list[dict[str, Any]]] = {}
    for f in found:
        if f["kind"] == "dialog":
            mine.setdefault(condensed.dialog_file(f.get("file")), []).append(f)
    out = {}
    for file, fs in mine.items():
        rows = logged.get(file, [])
        fs = sorted(fs, key=lambda f: f.get("t") or 0)
        for f, e in zip(reversed(fs), reversed(rows), strict=False):
            out[e["log"], e["n"]] = {"fact": f, "at": e["at"]}
    return out


def _log_rows(
    evs: list[dict[str, Any]], found: list[dict[str, Any]], titles: dict[str, str], began: Any,
    dialogs: dict[tuple[str, Any], dict[str, Any]],
) -> list[dict[str, Any]]:  # fmt: skip
    """The condensed log, its rows pointing at the facts they are about."""
    fights = {}
    steps: dict[tuple[str, str], str] = {}
    for f in found:
        if f["kind"] == "combat":
            _, log, n = f["path"].split("/")
            fights[log, int(n)] = {"fact": f["id"], "foes": f.get("foes") or []}
        for step in f.get("step_ids") or []:
            quest = f["path"].split("/")[2].replace("~1", "/").replace("~0", "~")
            steps[quest, step] = f["id"]

    def quest_text(quest: str, step: str) -> tuple[str, str | None] | None:
        title = str(titles.get(quest) or "")
        if quest.startswith(HIDDEN) or not title or title.startswith("%%%"):
            return None
        return title, steps.get((quest, step))

    words = {k: f"{d['fact'].get('scene') or d['fact']['speaker']} [{d['fact']['id']}]"
             for k, d in dialogs.items()}  # fmt: skip
    rows = condensed.rows(evs, fights, quest_text, words)
    for r in rows:
        r["offset_s"] = round(_seconds(r["at"], began) or 0.0, 1)
    return rows


def previous_session(store: SessionStore, session: dict[str, Any]) -> str | None:
    """The id of the session with the number just below."""
    earlier = [s for s in store.sessions() if s["number"] < session["number"]]
    return max(earlier, key=lambda s: s["number"])["session_id"] if earlier else None


def place(state: dict[str, Any]) -> str | None:
    """Where the party is in a state: the place of its latest dialog."""
    places = [d for d in state.get("dialogs") or [] if d.get("place")]
    places.sort(key=lambda d: (d.get("day") or 0, d.get("t") or 0))
    return places[-1]["place"] if places else None


def after_place(store: SessionStore, session: dict[str, Any]) -> str | None:
    """The place at the end of a session, from its "after" snapshot; None without one."""
    sid = session.get("snapshot_after")
    state = _read(store.snapshots.path(sid) / "state.json") if sid else None
    return place(state) if state else None


def build(store: SessionStore, session_id: str, cfg: CampaignConfig | None) -> Material:
    """The material of a session; works without a transcript or a "before" snapshot."""
    from bg3chronicles.write import drafts

    session = store.get(session_id)
    snaps = store.snapshots
    after_id, before_id = session.get("snapshot_after"), session.get("snapshot_before")
    if not after_id:
        from bg3chronicles.write.journal import JournalError

        raise JournalError("journal_no_snapshot")
    last_save = _load(store, after_id)
    if last_save is None:
        from bg3chronicles.write.journal import JournalError

        raise JournalError("snapshot_not_extracted", id=after_id)
    after = last_save.state
    saves = [*_between(store, session, last_save), last_save]

    last = previous_session(store, session)
    rec = session.get("recording") or {}
    # the times count from the recording, or from the start of the evening without one
    start = rec.get("start_time") or (session.get("interval") or {}).get("start")
    began = intervals.parse(start)
    evs = chronicle.events(store, session_id)
    merged = tr_mod.read_merged(store, session_id)
    spoken = [{"id": ln["id"], "text": ln["text"]} for ln in (merged or {}).get("lines") or []]
    found = _all_facts(_load(store, before_id) if before_id else None, saves, began)
    found = _name_dialogs(found, _speakers(store, saves))
    dead = [f["name"] for f in found if f["kind"] == "death"]
    sure = confirmed_deaths(dead, evs, spoken)
    found = [f | sure.get(f["name"], {}) if f["kind"] == "death" else f
             for f in found if f["kind"] != "death" or f["name"] in sure]  # fmt: skip
    dialogs = _dialog_times(found, evs, last_save.time)
    exact = {id(d["fact"]): d["at"] for d in dialogs.values()}
    for f in found:
        offset = _seconds(f.pop("when", None) or exact.get(id(f)), began)
        if offset is not None:
            f["at"] = _clock(offset)
    facts_of = {id(f): n for n, f in enumerate(found)}
    order = {k: facts_of[id(d["fact"])] for k, d in dialogs.items()}
    found = _numbered(found + log_facts(chronicle.summary(evs), start))
    dialogs = {k: {"fact": found[n], "at": dialogs[k]["at"]} for k, n in order.items()}
    offsets = {d["fact"]["id"]: _seconds(d["at"], began) for d in dialogs.values()}
    by_dialog = {(f.get("file"), f.get("t")): f for f in found if f["kind"] == "dialog"}

    events: list[dict[str, Any]] = []
    if merged is not None:
        data = timeline.build(store, session_id)
        for e in data["events"]:
            if e["kind"] == "line":
                events.append(
                    {
                        "kind": "line",
                        "id": e["source"]["transcript"],
                        "offset_s": e["offset_s"],
                        "text": e["text"],
                        "who": _who(cfg, e["player"], e["username"]),
                    }
                )
            elif e["kind"] == "dialog":
                fact = by_dialog.get((e["source"]["dialog"], e["source"]["t"]))
                if fact:
                    events.append(
                        {
                            "kind": "dialog",
                            "offset_s": offsets.get(fact["id"], e["offset_s"]),
                            "fact": fact["id"],
                            "speaker": fact["speaker"],
                            "place": e.get("place"),
                        }
                    )
        for f in found:
            when = intervals.parse(f["t"]) if f["kind"] == "combat" else None
            if when and began:
                events.append({"kind": "combat", "offset_s": (when - began).total_seconds(),
                               "fact": f["id"], "foes": f.get("foes") or []})  # fmt: skip
        events.sort(key=lambda e: e["offset_s"])  # stable: lines and dialogs keep their order
    return Material(
        session={
            "campaign": cfg.name if cfg and cfg.name else None,
            "number": session["number"],
            "label": session.get("label"),
            "played_on": session["played_on"],
            "duration_s": rec.get("duration_s"),
        },
        table=table(cfg),
        state={
            "place": place(after),
            "game_day": after.get("game_day"),
            "honour": bool(snaps.meta(after_id).get("honour")),
            "party": _party(after),
        },
        facts=found,
        events=events,
        log=_log_rows(evs, found, after.get("quest_titles") or {}, began, dialogs),
        previous=drafts.latest_text(store, last, "cronaca") if last else None,
        previous_highlights=highlights.read(store, last) if last else [],
        sources={
            "snapshot_before": before_id,
            "snapshot_after": after_id,
            "snapshots_between": [s.id for s in saves[:-1]],
            "deaths_unconfirmed": [n for n in dead if n not in sure],
            "recording_sha256": (merged or {}).get("source", {}).get("recording_sha256"),
            "transcript_lines": sum(1 for e in events if e["kind"] == "line"),
        },
    )

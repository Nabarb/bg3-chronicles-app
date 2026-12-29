"""What the language model writes the journal from (M2-09): the session's facts, the table and
the transcript, each piece with an id the journal can cite (M2-10).

- **Facts** come from the semantic diff of the session's two snapshots and from the "after"
  state: quests, approval, party, items, deaths, days, dialogs with their rolls. Those of the
  fights (one each, then the session's numbers) come from the Chronicle log (M4-06), and their
  ``path`` names its lines: ``log/<sitting>/<n>``. Each has an id,
  ``F01``, ``F02``... in a fixed order, and keeps the JSON Pointer of the diff entry it comes
  from (``path``), so a citation can be checked against the snapshots.
- **Transcript** lines keep the ids of the merged transcript (``L0001``); the game's dialogs are
  placed among them at their estimated time (:mod:`..sessions.timeline`) with their fact id, and
  so are the fights, at their exact one.
- **Table**: players and the characters they play, from ``campaign.toml``.
- **Previous chronicle**: the latest chronicle of the session before, for continuity, and the
  highlights the user kept from it.

Everything is local data; it leaves the PC only inside a prompt the user chose to send.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from bg3chronicles.campaign.config import CampaignConfig
from bg3chronicles.diff import semantic_diff
from bg3chronicles.export.markdown import COMMON_ITEMS, HIDDEN, _classes, _sheet
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.sessions import chronicle, highlights, intervals, timeline
from bg3chronicles.sessions import transcript as tr_mod
from bg3chronicles.sessions.store import SessionStore

MAX_ITEMS = 60  # named items gained; the rest is counted
PROMPT_SKIP = ("path", "file", "t")  # fact fields kept for the validator, not sent


@dataclass
class Material:
    session: dict[str, Any]  # number, label, played_on, campaign
    table: list[dict[str, Any]]  # players with their characters
    state: dict[str, Any]  # where the party is after the session
    facts: list[dict[str, Any]]  # each with "id" and "path"
    events: list[dict[str, Any]]  # transcript lines and dialogs, in time order
    previous: str | None = None  # the chronicle of the session before
    previous_highlights: list[dict[str, Any]] = field(default_factory=list)  # kept from it (M4-09)
    sources: dict[str, Any] = field(default_factory=dict)  # what it was built from

    @property
    def has_transcript(self) -> bool:
        return any(e["kind"] == "line" for e in self.events)

    def facts_json(self) -> str:
        """The facts as a JSON block, the structured part of the prompt: one fact per line,
        without the pointers and file names only the validator needs."""

        def dumps(value: Any) -> str:
            return json.dumps(value, ensure_ascii=False, separators=(",", ": "))

        facts = [dumps({k: v for k, v in f.items() if k not in PROMPT_SKIP}) for f in self.facts]
        head = [f'"session": {dumps(self.session)},', f'"state": {dumps(self.state)},']
        return "\n".join(["{", *head, '"facts": [', ",\n".join(facts), "]", "}"])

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
                out.append(f"~ [{when}] dialog: {e.get('speaker') or '?'}{where} [{e['fact']}]")
        return "\n".join(out)

    def to_json(self) -> dict[str, Any]:
        return {
            "session": self.session,
            "table": self.table,
            "state": self.state,
            "facts": self.facts,
            "lines": [e["id"] for e in self.events if e["kind"] == "line"],  # citable (M2-10)
            "previous": self.previous is not None,
            "sources": self.sources,
        }


def _clock(seconds: float) -> str:
    sign = "-" if seconds < 0 else ""
    s = int(abs(seconds))
    return f"{sign}{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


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
            )
    for q in diff["quests"]["updated"]:
        if not q["id"].startswith(HIDDEN):
            add(
                "quest_update",
                q["path"],
                quest=q["title"] or q["id"],
                steps=[s["text"] for s in q["steps_new"] if s.get("text")] or None,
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
    session = store.get(session_id)
    snaps = store.snapshots
    after_id, before_id = session.get("snapshot_after"), session.get("snapshot_before")
    if not after_id:
        from bg3chronicles.write.journal import JournalError

        raise JournalError("journal_no_snapshot")

    def load(sid: str | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if not sid:
            return None, None
        folder = snaps.path(sid)
        text = _read(folder / "state_text.json")
        return _read(folder / "state.json"), upgrade_state_text(text) if text else None

    after, after_text = load(after_id)
    if after is None:
        from bg3chronicles.write.journal import JournalError

        raise JournalError("snapshot_not_extracted", id=after_id)
    before, before_text = load(before_id)
    from bg3chronicles.write import drafts

    last = previous_session(store, session)
    found = facts(before, after, after_text, before_text)
    rec = session.get("recording") or {}
    numbers = chronicle.summary(chronicle.events(store, session_id))
    found = _numbered(found + log_facts(numbers, rec.get("start_time")))
    by_dialog = {(f.get("file"), f.get("t")): f["id"] for f in found if f["kind"] == "dialog"}

    events: list[dict[str, Any]] = []
    merged = tr_mod.read_merged(store, session_id)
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
                            "offset_s": e["offset_s"],
                            "fact": fact,
                            "speaker": e.get("speaker"),
                            "place": e.get("place"),
                        }
                    )
        began = intervals.parse(data["recording"]["start_time"])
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
        previous=drafts.latest_text(store, last, "cronaca") if last else None,
        previous_highlights=highlights.read(store, last) if last else [],
        sources={
            "snapshot_before": before_id,
            "snapshot_after": after_id,
            "recording_sha256": (merged or {}).get("source", {}).get("recording_sha256"),
            "transcript_lines": sum(1 for e in events if e["kind"] == "line"),
        },
    )

"""Extract campaign state from a BG3 save (``.lsv``): port of the legacy ``bg3save.py``.

The output keeps the legacy shape key by key, plus ``schema_version``. The save is only read.
"""

from __future__ import annotations

import collections
import datetime
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bg3chronicles.formats import loca
from bg3chronicles.formats.lsf import Node, read_lsf
from bg3chronicles.formats.lspk import Package
from bg3chronicles.save.ecs import World
from bg3chronicles.save.legacy_campaign import (
    CHARS,
    ORIGIN_COMPANION_PLAYER,
    PARTY_NAMES,
    PLAYERS,
)
from bg3chronicles.schemas import (
    CHARACTERS_SCHEMA_VERSION,
    DIALOGS_TEXT_SCHEMA_VERSION,
    PORTRAITS_SCHEMA_VERSION,
    STATE_SCHEMA_VERSION,
    STATE_TEXT_SCHEMA_VERSION,
)

SKILLS: list[str] = [
    "Deception", "Intimidation", "Performance", "Persuasion", "Acrobatics", "SleightOfHand",
    "Stealth", "Arcana", "History", "Investigation", "Nature", "Religion", "Athletics",
    "AnimalHandling", "Insight", "Medicine", "Perception", "Survival",
    "check",  # 18 = raw ability check
]  # fmt: skip
ABIL = ["None", "STR", "DEX", "CON", "INT", "WIS", "CHA"]
LOOKUP_TABLES = (
    "quests",
    "flags",
    "stats_names",
    "characters",
    "templates",
    "classes",
    "waypoints",
)
PORTRAITS_DIR = "portraits"
PORTRAITS_INDEX = "portraits.json"
# Save times are reported in CET, as the legacy tool did.
_SAVE_TZ = datetime.timezone(datetime.timedelta(hours=1))
# StorySave.bin is XOR-ed with 0xAD; a translation table decodes it in C (ms instead of seconds)
_STORY_XOR = bytes(i ^ 0xAD for i in range(256))
_STORY_NAME = re.compile(
    rb"([A-Za-z0-9_]+?)_([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)


@dataclass
class Extraction:
    """Everything extracted from one save.

    ``state`` is safe to archive. ``state_text`` (quest step texts), ``item_names`` (item id ->
    name) and ``dialogs_text`` (dialog lines) contain game text: they stay local and are never
    exported by default. ``characters`` (the ECS roster, :meth:`World.roster`) goes to
    ``characters.json``: kept apart so ``state.json`` stays in the legacy shape (ADR-011).
    ``portraits`` (:meth:`World.portraits`: character, WebP bytes) go to ``portraits/`` with
    ``portraits.json`` as index (M1-28).
    """

    state: dict[str, Any]
    state_text: dict[str, Any] | None = None
    dialogs_text: list[dict[str, Any]] | None = None
    item_names: dict[str, str] | None = None
    characters: list[dict[str, Any]] | None = None
    portraits: list[tuple[dict[str, Any], bytes]] | None = None


def load_lookup(directory: str | os.PathLike[str] | None) -> dict[str, Any]:
    """Load the lookup tables used by the extraction from ``directory`` (missing ones skipped)."""
    out: dict[str, Any] = {}
    if directory:
        for k in LOOKUP_TABLES:
            p = Path(directory) / f"{k}.json"
            if p.exists():
                out[k] = json.loads(p.read_text(encoding="utf-8"))
    return out


def _child(n: Node | None, name: str) -> Node | None:
    for c in (n or {}).get("children", []):
        if c["name"] == name:
            return c  # type: ignore[no-any-return]
    return None


def _children(n: Node | None) -> list[Node]:
    return (n or {}).get("children", [])  # type: ignore[no-any-return]


def _top(tree: list[Node], name: str) -> Node:
    return next(r for r in tree if r["name"] == name)


def extract_state(
    lsv: str | os.PathLike[str],
    loca_source: str | os.PathLike[str] | dict[str, str] | None = None,
    lookup: dict[str, Any] | None = None,
) -> Extraction:
    """Read ``lsv`` and return its state.

    ``loca_source`` is a localization ``.pak``/``.loca`` path or an already loaded handle map; it
    adds dialog texts. ``lookup`` (from :func:`load_lookup`) adds names, quest titles and the
    ``ecs`` block names.
    """
    lk = lookup or {}
    with Package(lsv) as pkg:
        si = json.loads(pkg.read("SaveInfo.json"))
        meta = read_lsf(pkg.read("meta.lsf"))[0]["children"][0]
        g = read_lsf(pkg.read("Globals.lsf"))
        story = pkg.read("StorySave.bin")
    sx = story.translate(_STORY_XOR)
    story_names = {m.group(2).decode(): m.group(1).decode() for m in _STORY_NAME.finditer(sx)}

    st: dict[str, Any] = {"schema_version": STATE_SCHEMA_VERSION}
    ma = meta["attrs"]
    st["save_time"] = (
        datetime.datetime.fromtimestamp(ma["SaveTime"], datetime.UTC)
        .astimezone(_SAVE_TZ)
        .strftime("%Y-%m-%d %H:%M")
    )
    st["level"] = si.get("Current Level")
    st["game_version"] = si.get("Game Version")
    st["difficulty"] = si.get("Difficulty")
    st["leader"] = ma.get("LeaderName")
    st["mods"] = [
        m["attrs"]["Name"]
        for m in meta["children"][0]["children"][0]["children"]
        if m["attrs"]["Name"] not in ("GustavX", "Gustav", "GustavDev")
    ]
    journal = _top(g, "Journal")
    st["game_time_s"] = journal["attrs"]["CurrentGameTime"]
    st["party"] = party = _party(si)
    st["quests"] = _quests(journal)

    handles: dict[str, str] = {}
    if isinstance(loca_source, dict):
        handles = loca_source
    elif loca_source:
        handles = loca.load(loca_source)
    dlog, dtext = _dialogs(journal, handles)
    st["dialogs"] = dlog
    st["game_day"] = max((d["day"] or 0) for d in dlog) if dlog else None

    st["waypoints"] = sorted(
        w["attrs"]["WaypointName"]
        for w in _children(_child(_top(g, "RegisteredWaypoints"), "RegisteredWaypoints"))
    )
    st.update(_flags(g, story_names, lk))
    st["inventory"] = _inventory(g, party)

    # ECS world (NewAge): sheets, approval, deaths, calendar
    characters = portraits = None
    try:
        world = World(bytes.fromhex(_top(g, "NewAge")["attrs"]["NewAge"]))
        st["ecs"] = world.decode(lk)
        characters = world.roster(lk)
    except Exception as ex:  # layout may change with patches
        st["ecs"] = {"error": repr(ex)}
    else:
        try:  # an optional extra: never fails the extraction
            portraits = world.portraits(lk) or None
        except Exception:
            portraits = None

    state_text = None
    item_names: dict[str, str] | None = None
    if lk:
        # short labels only; long game text goes to state_text
        sn = lk.get("stats_names", {})
        # legacy shape: each owner's names sorted on their own, so not aligned with the ids;
        # item_names (in state_text.json) is the id -> name map readers must use
        st["inventory_names"] = {
            k: sorted(sn.get(x, x) for x in v) for k, v in st["inventory"].items()
        }
        item_names = {x: sn.get(x, x) for v in st["inventory"].values() for x in sorted(v)}
        titles, text = {}, {}
        for qid, q in st["quests"].items():
            lq = lk.get("quests", {}).get(qid, {})
            titles[qid] = lq.get("title")
            text[qid] = {
                "title": lq.get("title"),
                "steps": [{"id": s, **(lq.get("steps", {}).get(s) or {})} for s in q["steps"]],
            }
        st["quest_titles"] = titles
        state_text = text
    return Extraction(
        state=st,
        state_text=state_text,
        dialogs_text=dtext or None,
        item_names=item_names,
        characters=characters,
        portraits=portraits,
    )


def read_characters(
    lsv: str | os.PathLike[str], lookup: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """The ECS roster of ``lsv`` alone (for snapshots made before ``characters.json``)."""
    with Package(lsv) as pkg:
        g = read_lsf(pkg.read("Globals.lsf"))
    return World(bytes.fromhex(_top(g, "NewAge")["attrs"]["NewAge"])).roster(lookup)


def _party(si: dict[str, Any]) -> list[dict[str, Any]]:
    party = []
    for c in si["Active Party"]["Characters"]:
        cl = c["Classes"][0]
        party.append(
            {
                "name": PARTY_NAMES.get(cl["Main"]),
                "cls": cl["Main"],
                "sub": cl.get("Sub"),
                "race": c["Race"],
                "origin": c["Origin"],
                "level": c["Level"],
                "xp": c["Experience Points (Total)"],
                "player": PLAYERS.get(
                    cl["Main"], ORIGIN_COMPANION_PLAYER if c["Origin"] != "Generic" else "?"
                ),
                "pos": [round(v, 2) for v in c["Position"]],
            }
        )
    return party


def _quests(journal: Node) -> dict[str, Any]:
    cats = {
        q["attrs"]["QuestID"]: q["attrs"]["CategoryID"]
        for q in _children(_child(journal, "QuestCategories"))
    }
    quests = {}
    for qp in _children(_child(_child(journal, "Quests"), "Quests")):
        qid = qp["attrs"]["MapKey"]
        q = qp["children"][0]["children"][0]
        steps = [
            s["attrs"]["QuestUnlockedSteps"]
            for s in q.get("children", [])
            if s["name"] == "QuestUnlockedSteps"
        ]
        quests[qid] = {
            "category": cats.get(qid, ""),
            "objective": q["attrs"].get("ObjectiveID"),
            "steps": steps,
            "disabled": q["attrs"].get("QuestDisabled"),
        }
    return quests


def _dialogs(
    journal: Node, handles: dict[str, str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    dlog: list[dict[str, Any]] = []
    dtext: list[dict[str, Any]] = []
    for d in _children(_child(journal, "DialogLogs")):
        a = d["attrs"]
        rolls: list[dict[str, Any]] = []
        lines: list[dict[str, Any]] = []
        prev = ""
        for ln in _children(_child(d, "DialogLogLines")):
            la = ln["attrs"]
            sh = la["DLogLine_SpeakerName"]["handle"]
            who = CHARS.get(la.get("CustomIconImg", "")[:8], (None,))[0] or handles.get(sh) or sh
            text = handles.get(la["DLogLine_Text"]["handle"], "")
            if la.get("RollAbility", 0):
                sk = la["RollSkill"]
                ab = la["RollAbility"]
                rolls.append(
                    {
                        "who": who,
                        "skill": SKILLS[sk] if sk < len(SKILLS) else sk,
                        "ability": ABIL[ab] if ab < len(ABIL) else ab,
                        "success": la["RollIsSuccess"],
                        "passive": la["RollIsPassive"],
                    }
                )
                if handles:
                    rolls[-1]["after_line"] = prev[:120]
            elif text:
                lines.append({"who": who, "text": text})
                prev = text
        entry: dict[str, Any] = {
            "file": a.get("DLOG_FileName", "").replace(".lsj", ""),
            "day": a.get("DLOG_GameDay"),
            "t": a.get("DLOG_Timestamp"),
            "rolls": rolls,
        }
        if handles:
            entry["speaker"] = handles.get(a["DLOG_SpeakerName"]["handle"], "")
            entry["place"] = handles.get(a["DLOG_LevelName"]["handle"], "")
            dtext.append(dict(entry, lines=lines))
            entry = dict(
                entry, rolls=[{k: v for k, v in r.items() if k != "after_line"} for r in rolls]
            )
        dlog.append(entry)
    dtext.sort(key=lambda x: x["t"] or 0)
    dlog.sort(key=lambda x: x["t"] or 0)
    return dlog, dtext


def _flags(g: list[Node], story_names: dict[str, str], lk: dict[str, Any]) -> dict[str, Any]:
    vm = _child(_top(g, "OsirisVariableHelper"), "VariableManager")
    fm = _children(_child(_child(vm, "FlagMap"), "FlagContainerMap"))
    flags_true: list[str] = []
    flags_false: list[str] = []
    unresolved = 0
    for o in fm:
        guid = o["attrs"]["MapKey"]
        v = o["children"][0]["attrs"]["Flags"]
        n = story_names.get(guid) or (lk.get("flags", {}).get(guid) or {}).get("name")
        if not n:
            unresolved += 1
            n = guid
        (flags_true if v else flags_false).append(n)
    return {
        "flags_true": sorted(flags_true),
        "flags_false": sorted(flags_false),
        "flags_unresolved": unresolved,
    }


def _inventory(g: list[Node], party: list[dict[str, Any]]) -> dict[str, list[str]]:
    # items are matched to party members by position
    items = _children(_child(_child(_top(g, "Items"), "ItemFactory"), "Items"))
    inv: dict[str, list[str]] = collections.defaultdict(list)
    for it in items:
        a = it["attrs"]
        p = [round(v, 2) for v in a["Translate"]]
        for m in party:
            if p == m["pos"] and a.get("Stats"):
                inv[m["cls"]].append(a["Stats"])
    return {k: sorted(v) for k, v in inv.items()}


def _dump(obj: Any, path: Path) -> None:
    # Same formatting as the legacy tool: indent 1, UTF-8, no trailing newline.
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)


def write_outputs(ex: Extraction, outdir: str | os.PathLike[str]) -> dict[str, Path]:
    """Write ``state.json`` and, when present, ``state_text.json``, ``dialogs_text.json``,
    ``characters.json`` and ``portraits.json`` with the images in ``portraits/``."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    written = {"state": out / "state.json"}
    if ex.dialogs_text:
        written["dialogs_text"] = out / "dialogs_text.json"
        _dump(
            {"schema_version": DIALOGS_TEXT_SCHEMA_VERSION, "dialogs": ex.dialogs_text},
            written["dialogs_text"],
        )
    if ex.state_text is not None:
        written["state_text"] = out / "state_text.json"
        _dump(
            {
                "schema_version": STATE_TEXT_SCHEMA_VERSION,
                "quests": ex.state_text,
                "items": dict(sorted((ex.item_names or {}).items())),
            },
            written["state_text"],
        )
    if ex.characters is not None:
        written["characters"] = out / "characters.json"
        _dump(
            {"schema_version": CHARACTERS_SCHEMA_VERSION, "characters": ex.characters},
            written["characters"],
        )
    if ex.portraits:
        written["portraits"] = out / PORTRAITS_INDEX
        (out / PORTRAITS_DIR).mkdir(exist_ok=True)
        entries = []
        for who, data in ex.portraits:
            file = f"{PORTRAITS_DIR}/{who['template']}.webp"
            (out / file).write_bytes(data)
            entries.append({**who, "file": file})
        _dump({"schema_version": PORTRAITS_SCHEMA_VERSION, "portraits": entries},
              written["portraits"])  # fmt: skip
    _dump(ex.state, written["state"])
    return written

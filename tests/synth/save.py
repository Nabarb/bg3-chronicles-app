"""A synthetic BG3 save (``.lsv``) with the structure the extractor reads.

Every name, GUID and text is invented. The content is chosen to reach the branches of
``save.extract`` and ``save.ecs``: resolved and unresolved names, missing optional nodes, rolls
with out-of-table indices, items away from the party, components without owners, and so on.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

from tests.synth.writers import (
    NONE,
    LsmfBuilder,
    N,
    larian_guid_bytes,
    loca_bytes,
    lsf_bytes,
    lspk_bytes,
)

# entity GUIDs of the ECS world
E_TAV = "11111111-0000-4000-8000-000000000001"  # player avatar, custom name
E_DURGE = "11111111-0000-4000-8000-000000000002"  # player avatar, name from lookup
E_KAREN = "11111111-0000-4000-8000-000000000003"  # companion with approval, dead elsewhere
E_OGRE = "11111111-0000-4000-8000-000000000004"  # global entity, dead
E_STRANGER = "11111111-0000-4000-8000-000000000005"  # no template, no name
E_MERC = "11111111-0000-4000-8000-000000000006"  # hireling: custom name, no approval
E_GHOST = "11111111-0000-4000-8000-0000000000ff"  # referenced by approval, not an entity

T_TAV = "22222222-0000-4000-8000-000000000001"
T_DURGE = "22222222-0000-4000-8000-000000000002"
T_KAREN = "22222222-0000-4000-8000-000000000003"
T_OGRE = "22222222-0000-4000-8000-000000000004"
T_MERC = "22222222-0000-4000-8000-000000000006"

C_WIZARD = "33333333-0000-4000-8000-000000000001"
C_EVOKER = "33333333-0000-4000-8000-000000000002"
C_CLERIC = "33333333-0000-4000-8000-000000000003"
C_MYSTERY = "33333333-0000-4000-8000-0000000000aa"  # not in the classes lookup
ZERO = "00000000-0000-0000-0000-000000000000"

Q_GROVE = "SYN_Grove_Defend"
Q_CRYPT = "SYN_Crypt_Explore"
Q_LOST = "SYN_Lost_Item"

F_STORY = "44444444-0000-4000-8000-000000000001"  # named in StorySave.bin
F_LOOKUP = "44444444-0000-4000-8000-000000000002"  # named only by the flags lookup
F_UNKNOWN = "44444444-0000-4000-8000-000000000003"

# 2x2 lossless WebP images, the character portraits (M1-28)
WEBP_TAV = bytes.fromhex(
    "524946461e000000574542505650384c110000002f014000000750bcd296a7ff8188e87f0000"
)
WEBP_MERC = bytes.fromhex(
    "524946461e000000574542505650384c110000002f014000000750adf214b4ff8188e87f0000"
)

# party positions, exactly representable in float32
POS_BARB = [101.25, 7.5, -32.125]
POS_WIZ = [12.0, 0.5, 4.75]
POS_FIGHTER = [-3.25, 1.0, 9.5]


def _ts(h: str) -> tuple[int, tuple[str, int]]:
    return 28, (h, 1)


def save_info() -> dict[str, Any]:
    def char(main: str, sub: str | None, race: str, origin: str, lvl: int, xp: int,
             pos: list[float]) -> dict[str, Any]:  # fmt: skip
        cl: dict[str, Any] = {"Main": main}
        if sub:
            cl["Sub"] = sub
        return {
            "Classes": [cl],
            "Race": race,
            "Origin": origin,
            "Level": lvl,
            "Experience Points (Total)": xp,
            "Position": [p + 0.001 for p in pos],  # rounded to 2 decimals by the extractor
        }

    return {
        "Current Level": "SYN_Level_A",
        "Game Version": "v4.1.1.0000000",
        "Difficulty": "Honour",
        "Active Party": {
            "Characters": [
                char("Barbarian", "Berserker", "Half-Orc", "Generic", 4, 2700, POS_BARB),
                char("Wizard", None, "Gnome", "Generic", 3, 1500, POS_WIZ),
                char("Fighter", "BattleMaster", "Githyanki", "Laezel", 4, 2700, POS_FIGHTER),
            ]
        },
    }


def meta_lsf(run_id: str | None = None, load_id: str | None = None) -> bytes:
    """``run_id`` and ``load_id`` become ``GameSessionID`` and ``GameID`` (M2-16), absent when
    None as in an older save."""
    names = ("GustavX", "SynthMod", "GustavDev", "OtherMod")
    mods = N("Mods", children=[N("ModuleShortDesc", {"Name": (22, n)}) for n in names])
    attrs: dict[str, Any] = {"SaveTime": (5, 1_764_240_000), "LeaderName": (22, "Tav il Grigio")}
    if run_id is not None:
        attrs["GameSessionID"] = (22, run_id)
    if load_id is not None:
        attrs["GameID"] = (22, load_id)
    meta = N("MetaData", attrs, [N("ModuleSettings", children=[mods])])
    return lsf_bytes([N("save", children=[meta])], version=6, extended=False, method=2)


def _journal() -> N:
    cats = N("QuestCategories", children=[
        N("QuestCategory", {"QuestID": (22, Q_GROVE), "CategoryID": (22, "Act1")}),
        N("QuestCategory", {"QuestID": (22, Q_CRYPT), "CategoryID": (22, "Act1_Side")}),
    ])  # fmt: skip

    def quest(qid: str, attrs: dict[str, tuple[int, Any]], steps: list[str]) -> N:
        kids = [N("QuestUnlockedSteps", {"QuestUnlockedSteps": (22, s)}) for s in steps]
        kids.insert(1 if kids else 0, N("QuestNote", {"Note": (22, "ignored")}))
        q = N("Quest", attrs, kids)
        return N("QuestPair", {"MapKey": (22, qid)}, [N("QuestState", children=[q])])

    quests = N("Quests", children=[N("Quests", children=[
        quest(Q_GROVE, {"ObjectiveID": (22, "Obj_Defend"), "QuestDisabled": (19, False)},
              ["Step_Arrived", "Step_MetLeader"]),
        quest(Q_CRYPT, {"QuestDisabled": (19, True)}, ["Step_FoundDoor"]),
        quest(Q_LOST, {"ObjectiveID": (22, "Obj_Find")}, []),
    ])])  # fmt: skip

    def line(speaker: str, text: str, icon: str | None = None, **roll: Any) -> N:
        a: dict[str, tuple[int, Any]] = {
            "DLogLine_SpeakerName": _ts(speaker),
            "DLogLine_Text": _ts(text),
        }
        if icon is not None:
            a["CustomIconImg"] = (22, icon)
        for k, v in roll.items():
            a[k] = (19, v) if isinstance(v, bool) else (1, v)
        return N("DialogLogLine", a)

    def dialog(attrs: dict[str, tuple[int, Any]], lines: list[N] | None) -> N:
        kids = [N("DialogLogLines", children=lines)] if lines is not None else []
        return N("DialogLog", attrs, kids)

    common = {"DLOG_SpeakerName": _ts("hSpk001"), "DLOG_LevelName": _ts("hLvl001")}
    logs = N("DialogLogs", children=[
        dialog({"DLOG_FileName": (22, "SYN_Grove_Leader.lsj"), "DLOG_GameDay": (4, 2),
                "DLOG_Timestamp": (26, 5000), **common}, [
            line("hSpk001", "hTxt001"),
            line("hSpk002", "hTxt002", icon="7c237c1b-aaaa-bbbb"),
            line("hSpkXXX", "hTxt003", icon="ffffffff-unknown"),
            line("hSpk001", "hTxt004", RollAbility=6, RollSkill=3, RollIsSuccess=True,
                 RollIsPassive=False),
            line("hSpk001", "hTxtMissing"),
            line("hSpk002", "hTxt005", RollAbility=9, RollSkill=40, RollIsSuccess=False,
                 RollIsPassive=True),
        ]),
        dialog({"DLOG_FileName": (22, "SYN_Crypt_Door.lsj"), "DLOG_GameDay": (4, 3),
                "DLOG_Timestamp": (26, 9000), "DLOG_SpeakerName": _ts("hSpk002"),
                "DLOG_LevelName": _ts("hLvlMissing")}, [
            line("hSpk002", "hTxt006", icon=""),
            line("hSpk002", "hTxt007", RollAbility=2, RollSkill=18, RollIsSuccess=True,
                 RollIsPassive=False),
        ]),
        dialog({"DLOG_FileName": (22, "SYN_Ambient.lsj"), "DLOG_Timestamp": (26, 1000),
                **common}, None),
        dialog({"DLOG_FileName": (22, "SYN_NoTime.lsj"), **common}, []),
    ])  # fmt: skip
    return N("Journal", {"CurrentGameTime": (5, 86_400)}, [cats, quests, logs])


def _flags() -> N:
    def flag(guid: str, value: int) -> N:
        return N("Object", {"MapKey": (22, guid)}, [N("Value", {"Flags": (4, value)})])

    fcm = N("FlagContainerMap", children=[
        flag(F_STORY, 1), flag(F_LOOKUP, 0), flag(F_UNKNOWN, 1),
    ])  # fmt: skip
    vm = N("VariableManager", children=[N("FlagMap", children=[fcm])])
    return N("OsirisVariableHelper", children=[vm])


def _items() -> N:
    def item(pos: list[float], stats: str | None) -> N:
        a: dict[str, tuple[int, Any]] = {"Translate": (12, pos)}
        if stats:
            a["Stats"] = (22, stats)
        return N("Item", a)

    items = [
        item(POS_BARB, "WPN_Greataxe"),
        item(POS_BARB, "ARM_Hide"),
        item(POS_WIZ, "OBJ_Scroll_MagicMissile"),
        item(POS_WIZ, None),
        item([500.0, 0.0, 500.0], "OBJ_Barrel"),
    ]
    return N("Items", children=[N("ItemFactory", children=[N("Items", children=items)])])


def ecs_blob() -> bytes:
    b = LsmfBuilder()
    ents = [E_TAV, E_DURGE, E_KAREN, E_OGRE, E_STRANGER, E_MERC]
    ix = {g: i for i, g in enumerate(ents)}
    owners: list[tuple[int, list[int]]] = []

    def comp(name: str, rows: dict[str, bytes], size: int) -> None:
        ci = b.component(name, list(rows.values()), size)
        owners.append((ci, [ix[g] for g in rows]))

    def sv(text: str | None) -> bytes:
        if text is None:
            return struct.pack("<QII", NONE, 0, 0)
        raw = text.encode()
        return struct.pack("<QII", b.put(raw), len(raw), 0)

    comp("game.templates.v0.TemplateComponent", {
        E_TAV: sv(T_TAV), E_DURGE: sv(T_DURGE), E_KAREN: sv(T_KAREN), E_OGRE: sv(T_OGRE),
        E_STRANGER: sv(None), E_MERC: sv(T_MERC),
    }, 16)  # fmt: skip

    def display(name: str | None) -> bytes:
        block = bytes(48) + sv(name)
        s = b.put(block)
        return struct.pack("<QQ", s, s + 64)

    comp("game.display_names.v2.Component", {
        E_TAV: display("Tav il Grigio"),
        E_DURGE: struct.pack("<QQ", NONE, NONE),
        E_KAREN: display(None),
        E_OGRE: struct.pack("<QQ", 16, 32),  # shorter than one name entry
        E_STRANGER: display("Senza modello"),
        E_MERC: display("Mercenaria"),
    }, 16)  # fmt: skip
    comp("game.experience.v0.ExperienceComponent", {
        E_TAV: struct.pack("<3i", 2700, 0, 0), E_DURGE: struct.pack("<3i", 1500, 0, 0),
    }, 12)  # fmt: skip
    comp("game.stats.v0.HealthComponent", {
        E_TAV: struct.pack("<2i", 31, 38), E_KAREN: struct.pack("<2i", 0, 22),
    }, 16)  # fmt: skip
    comp("game.stats.v0.LevelComponent", {
        E_TAV: struct.pack("<i", 4), E_DURGE: struct.pack("<i", 3), E_MERC: struct.pack("<i", 2),
    }, 4)  # fmt: skip
    comp("game.stats.v3.StatsComponent", {
        E_TAV: struct.pack("<2I7i", 0, 0, 17, 14, 16, 8, 12, 10, 2),
    }, 36)  # fmt: skip

    def classes(entries: list[tuple[str, str, int]] | None) -> bytes:
        if entries is None:
            return struct.pack("<QQ", NONE, NONE)
        data = b"".join(
            larian_guid_bytes(c) + larian_guid_bytes(s) + struct.pack("<ii", lvl, 0)
            for c, s, lvl in entries
        )
        s = b.put(data)
        return struct.pack("<QQ", s, s + len(data))

    comp("game.stats.v0.ClassesComponent", {
        E_TAV: classes([(C_WIZARD, C_EVOKER, 3), (C_CLERIC, ZERO, 1)]),
        E_DURGE: classes([(C_MYSTERY, C_MYSTERY, 3)]),
        E_STRANGER: classes(None),
    }, 16)  # fmt: skip
    comp("game.avatar.v0.AvatarComponent", {E_TAV: b"\1", E_DURGE: b"\1"}, 4)
    comp("game.party.v0.MemberComponent", {E_TAV: b"\1", E_DURGE: b"\1", E_KAREN: b"\1"}, 4)

    def ratings(towards: dict[str, int] | None) -> bytes:
        if towards is None:
            return struct.pack("<6Q", NONE, NONE, 0, 0, 0, 0)
        keys = b"".join(struct.pack("<Q", b.put(larian_guid_bytes(g))) for g in towards)
        ks = b.put(keys)
        vals = struct.pack(f"<{len(towards)}i", *towards.values())
        vs = b.put(vals)
        assert vs == ks + len(keys)  # keys end where values start
        return struct.pack("<6Q", ks, vs, 0, vs + len(vals), 0, 0)

    comp("game.approval.v0.Ratings", {
        E_KAREN: ratings({E_TAV: 25, E_DURGE: -5, E_GHOST: 3}),
        E_OGRE: ratings(None),
    }, 48)  # fmt: skip
    comp("game.death.v4.DeathComponent", {E_OGRE: b"\1"}, 4)

    def image(data: bytes) -> bytes:
        s = b.put(data)
        return struct.pack("<QQ", s, s + len(data))

    comp("game.icon.v0.CharacterCreationCustomIconComponent", {
        E_TAV: image(WEBP_TAV),
        E_DURGE: struct.pack("<QQ", NONE, NONE),  # no portrait yet
        E_KAREN: image(b"RIFF\0\0\0\0JPEGnot a webp"),
        E_STRANGER: image(WEBP_TAV),  # no template: skipped
        E_MERC: image(WEBP_MERC),
    }, 16)  # fmt: skip
    # a component with an owner map entry that has no members, and one with no entry at all
    empty = b.component("game.status.v0.EmptyComponent", [], 4)
    owners.append((empty, []))
    b.component("game.status.v0.UnownedComponent", [b"\1"], 4)
    b.component("game.calendar.v0.DaysPassedComponent", [struct.pack("<i", 3)], 4)
    b.component("game.camp.v0.TotalSuppliesComponent", [struct.pack("<i", 120)], 4)
    b.component("core.v0.EntityId", [larian_guid_bytes(g) for g in ents], 16)

    es = b.put(b"".join(larian_guid_bytes(g) for g in ents))
    om = bytearray()
    for ci, members in owners:
        s = b.put(struct.pack(f"<{len(members)}I", *members)) if members else 0
        om += struct.pack("<4Q", s, s + 4 * len(members), ci, len(members))
    os_ = b.put(bytes(om))
    b.component(
        "core.v0.Level", [struct.pack("<4Q", es, es + 16 * len(ents), os_, os_ + len(om))], 32
    )
    return b.build()


def globals_lsf(newage: bytes | None = None) -> bytes:
    waypoints = N("RegisteredWaypoints", children=[N("RegisteredWaypoints", children=[
        N("Waypoint", {"WaypointName": (22, n)})
        for n in ("WAYP_Grove", "WAYP_Beach", "WAYP_Crypt")
    ])])  # fmt: skip
    roots = [
        _journal(),
        waypoints,
        _flags(),
        _items(),
        N("NewAge", {"NewAge": (25, ecs_blob() if newage is None else newage)}),
    ]
    return lsf_bytes(roots, version=7, extended=True, method=3)


def story_save() -> bytes:
    text = (
        b"\x00\x01junk\x00"
        + f"SYN_Visited_Grove_{F_STORY}".encode()
        + b"\x00more junk "
        + b"no_guid_here_1234\x00"
    )
    return bytes(c ^ 0xAD for c in text)


def build_save(
    path: Path,
    newage: bytes | None = None,
    *,
    run_id: str | None = None,
    load_id: str | None = None,
) -> Path:
    """Write the synthetic ``.lsv`` to ``path``."""
    files = {
        "SaveInfo.json": (json.dumps(save_info()).encode(), 0),
        "meta.lsf": (meta_lsf(run_id, load_id), 2),
        "Globals.lsf": (globals_lsf(newage), 3),
        "StorySave.bin": (story_save(), 1),
    }
    path.write_bytes(lspk_bytes(files))
    return path


# --------------------------------------------------------------------------- game data

HANDLES = {
    "hSpk001": "Capo del Boschetto",
    "hSpk002": "Druida Sintetica",
    "hLvl001": "Boschetto",
    "hTxt001": "Benvenuti, viandanti.",
    "hTxt002": "Chi siete?",
    "hTxt003": "Una voce dal nulla.",
    "hTxt004": "Prova di Persuasione.",
    "hTxt005": "Prova strana.",
    "hTxt006": "La porta è chiusa.",
    "hTxt007": "Prova di Destrezza.",
}

LOOKUP: dict[str, Any] = {
    "quests": {
        Q_GROVE: {
            "title": "Difendi il boschetto",
            "steps": {"Step_Arrived": {"text": "Siete arrivati."}},
        },
        Q_CRYPT: {"title": "La cripta", "steps": {"Step_FoundDoor": None}},
    },
    "flags": {F_LOOKUP: {"name": "SYN_Lookup_Flag"}, F_STORY: {"name": "not used"}},
    "stats_names": {"WPN_Greataxe": "Ascia bipenne", "OBJ_Scroll_MagicMissile": "Pergamena"},
    "characters": {T_TAV: {"name": "Tav (modello)", "internal": "S_Player_Tav"}},
    "templates": {
        T_DURGE: {"name": "Durge", "internal": "S_Player_Durge"},
        T_KAREN: {"name": "Karen", "internal": "S_Companion_Karen"},
        T_OGRE: {"name": "Orco", "internal": "S_Global_Ogre"},
    },
    "classes": {
        C_WIZARD: {"display": "Mago"},
        C_EVOKER: {"display": "Invocatore"},
        C_CLERIC: {"display": "Chierico"},
    },
    "waypoints": {"WAYP_Grove": {"name": "Boschetto"}},
}


def write_gamedata(root: Path) -> tuple[Path, Path]:
    """Write ``English.loca`` and a ``lookup/`` folder; returns their paths."""
    root.mkdir(parents=True, exist_ok=True)
    loca = root / "English.loca"
    loca.write_bytes(loca_bytes(HANDLES))
    lookup = root / "lookup"
    lookup.mkdir(exist_ok=True)
    for name, table in LOOKUP.items():
        (lookup / f"{name}.json").write_text(json.dumps(table), encoding="utf-8")
    return loca, lookup

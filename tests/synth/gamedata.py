"""A synthetic game install for the lookup builder: ``Data/Gustav.pak``, ``Data/Shared.pak``
and ``Data/Localization/English.pak``, with one small file per build phase. All invented."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tests.synth.writers import N, loca_bytes, lsf_bytes, lspk_bytes

UNKNOWN = "ls::TranslatedStringRepository::s_HandleUnknown"

TEXTS = {
    "hQTitle": "Salva il villaggio",
    "hQStep1": "Parla con il capo.",
    "hCat": "Atto Primo",
    "hObj": "Trova la chiave",
    "hFlagUnused": "non usato",
    "hSword": "Spada lunga",
    "hSwordDesc": "Taglia bene.",
    "hShield": "Scudo",
    "hNpc": "Mercante",
    "hPlaced": "Guardia del ponte",
    "hWp": "Santuario del bosco",
    "hOrigin": "Karen",
    "hWizard": "Mago",
    "hEvoker": "Invocatore",
    "hSpell": "Dardo incantato",
}


def _lsx(nodes: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?><save><version major="4"/>'
        f'<region id="root"><node id="root"><children>{nodes}</children></node></region></save>'
    ).encode()


def _attr(aid: str, value: str, typ: str = "FixedString") -> str:
    if typ == "TranslatedString":
        return f'<attribute id="{aid}" type="TranslatedString" handle="{value}" version="1"/>'
    return f'<attribute id="{aid}" type="{typ}" value="{value}"/>'


def _ts(h: str) -> tuple[int, tuple[str, int]]:
    return 28, (h, 1)


QUESTS = _lsx(
    '<node id="Quest">'
    + _attr("QuestID", "SYN_Village")
    + _attr("QuestTitle", "hQTitle", "TranslatedString")
    + _attr("CategoryID", "Act1")
    + _attr("ParentQuestID", "")
    + '<children><node id="QuestStep">'
    + _attr("ID", "Step_Talk")
    + _attr("Description", "hQStep1", "TranslatedString")
    + _attr("DevComment", "dev note")
    + _attr("Objective", "Obj_Key")
    + '</node><node id="QuestStep">'
    + _attr("ID", "Step_Silent")
    + "</node></children></node>"
    + '<node id="Quest">'
    + _attr("QuestID", "SYN_Sub")
    + _attr("CategoryID", "Act1")
    + _attr("ParentQuestID", "SYN_Village")
    + "</node>"
)
CATEGORIES = _lsx(
    '<node id="QuestCategory">'
    + _attr("CategoryID", "Act1")
    + _attr("Name", "hCat", "TranslatedString")
    + "</node>"
    + '<node id="QuestCategory">'
    + _attr("ID", "Act2")
    + "</node>"
)
OBJECTIVES = _lsx(
    '<node id="Objective">'
    + _attr("ObjectiveID", "Obj_Key")
    + _attr("Description", "hObj", "TranslatedString")
    + "</node>"
    + '<node id="Objective">'
    + _attr("ID", "Obj_Empty")
    + "</node>"
)

SWORD = "aaaaaaaa-0000-4000-8000-000000000001"
SWORD_CHILD = "aaaaaaaa-0000-4000-8000-000000000002"
SHIELD = "aaaaaaaa-0000-4000-8000-000000000003"
NPC = "aaaaaaaa-0000-4000-8000-000000000004"
LOOP_A = "aaaaaaaa-0000-4000-8000-0000000000a1"
LOOP_B = "aaaaaaaa-0000-4000-8000-0000000000a2"


def _templates() -> bytes:
    def go(key: str, typ: str, **a: Any) -> N:
        attrs: dict[str, tuple[int, Any]] = {"MapKey": (22, key), "Type": (22, typ)}
        for k, v in a.items():
            attrs[k] = v
        return N("GameObjects", attrs)

    objs = [
        go(SWORD, "item", Name=(22, "WPN_Sword"), DisplayName=_ts("hSword"),
           Description=_ts("hSwordDesc"), Stats=(22, "WPN_LongSword")),
        go(SWORD_CHILD, "item", Name=(22, "WPN_Sword_Child"), DisplayName=_ts(UNKNOWN),
           ParentTemplateId=(22, SWORD), Stats=(22, "WPN_LongSword_Plus")),
        go(SHIELD, "item", Name=(22, "ARM_Shield"), DisplayName=_ts("hShield"),
           TemplateName=(22, "base"), TechnicalDescription=_ts("hMissing")),
        go(NPC, "character", Name=(22, "S_Merchant"), DisplayName=_ts("hNpc")),
        go(LOOP_A, "item", Name=(22, "Loop_A"), ParentTemplateId=(22, LOOP_B)),
        go(LOOP_B, "item", Name=(22, "Loop_B"), ParentTemplateId=(22, LOOP_A)),
        go("bbbbbbbb-0000-4000-8000-000000000001", "light", Name=(22, "ignored")),
    ]  # fmt: skip
    return lsf_bytes([N("Templates", children=objs)], method=3)


def _characters() -> bytes:
    kids = [
        N("GameObjects", {"MapKey": (22, "cccccccc-0000-4000-8000-000000000001"),
                          "Name": (22, "S_Guard"), "DisplayName": _ts("hPlaced"),
                          "TemplateName": (22, NPC), "Stats": (22, "Guard")}),
        N("GameObjects", {"MapKey": (22, "cccccccc-0000-4000-8000-000000000002"),
                          "Name": (22, "S_Clone"), "TemplateName": (22, NPC)}),
        N("GameObjects", {"Name": (22, "no map key")}),
    ]  # fmt: skip
    return lsf_bytes([N("Characters", children=kids)], method=2)


def _flag(uuid: str, name: str, desc: str = "") -> bytes:
    attrs: dict[str, tuple[int, Any]] = {"UUID": (22, uuid), "Name": (22, name), "Usage": (4, 1)}
    if desc:
        attrs["Description"] = (22, desc)
    return lsf_bytes([N("Flags", attrs)])


ARMOR = b"""new entry "ARM_Shield"
type "Armor"
data "RootTemplate" "%s"
data "ArmorClass" "2"
data "Weight" "3"
new entry "ARM_Shield_Plus"
type "Armor"
using "ARM_Shield"
data "Rarity" "Rare"
""" % SHIELD.encode()
WEAPON = b"""data "orphan" "line before any entry"
new entry "WPN_LongSword"
type "Weapon"
data "RootTemplate" "%s"
data "Damage" "1d8"
new entry "WPN_LongSword_Plus"
type "Weapon"
using "WPN_LongSword"
data "RootTemplate" "%s"
new entry "WPN_NoTemplate"
type "Weapon"
""" % (SWORD.encode(), SWORD_CHILD.encode())
OBJECT = b"""new entry "OBJ_Rock"
type "Object"
data "RootTemplate" "missing-template"
"""
SPELLS = b"""new entry "Projectile_MagicMissile"
type "SpellData"
data "SpellType" "Projectile"
data "DisplayName" "hSpell;1"
data "Level" "1"
data "SpellSchool" "Evocation"
new entry "Projectile_MagicMissile_Up"
type "SpellData"
using "Projectile_MagicMissile"
data "Level" "2"
new entry "Projectile_Unnamed"
type "SpellData"
data "DisplayName" "hNope;1"
"""

WAYPOINTS = lsf_bytes([
    N("Waypoints", children=[
        N("Shrine", {"Name": (22, "WAYP_Forest"), "DisplayName": _ts("hWp")}),
        N("Shrine", {"MapKey": (22, "WAYP_Hidden"), "DisplayName": _ts("hNotInLoca")}),
        N("Shrine", {"UUID": (22, "WAYP_U"), "Label": _ts("hWp")}),
    ]),
])  # fmt: skip
ORIGINS = _lsx(
    '<node id="Origin">'
    + _attr("UUID", "dddddddd-0000-4000-8000-000000000001")
    + _attr("Name", "Karen")
    + _attr("DisplayName", "hOrigin", "TranslatedString")
    + _attr("GlobalTemplate", NPC)
    + _attr("ClassUUID", "eeeeeeee-0000-4000-8000-000000000001")
    + '</node><node id="Other">'
    + _attr("UUID", "x")
    + "</node>"
)
CLASSES = _lsx(
    '<node id="ClassDescription">'
    + _attr("UUID", "eeeeeeee-0000-4000-8000-000000000001")
    + _attr("Name", "Wizard")
    + _attr("DisplayName", "hWizard", "TranslatedString")
    + '</node><node id="ClassDescription">'
    + _attr("UUID", "eeeeeeee-0000-4000-8000-000000000002")
    + _attr("Name", "EvocationSchool")
    + _attr("DisplayName", "hEvoker", "TranslatedString")
    + _attr("ParentGuid", "eeeeeeee-0000-4000-8000-000000000001")
    + '</node><node id="Progression">'
    + _attr("UUID", "x")
    + "</node>"
)
REACTION = _lsx(
    '<node id="Reaction">'
    + _attr("UUID", "ffffffff-0000-4000-8000-000000000001")
    + _attr("Name", "SYN_Kind_Act")
    + '<children><node id="Delta">'
    + _attr("id", "S_Companion_Karen")
    + _attr("value", "2", "int32")
    + '</node><node id="Delta">'
    + _attr("id", "S_Companion_Other")
    + _attr("value", "-1", "int32")
    + "</node></children></node>"
)
EMPTY_REACTION = _lsx('<node id="Nothing"/>')


def write_game(root: Path, languages: tuple[str, ...] = ("English",)) -> Path:
    """Write a fake game install under ``root`` (with ``bin/bg3.exe``); return ``root``."""
    data = root / "Data"
    (data / "Localization").mkdir(parents=True)
    (root / "bin").mkdir(parents=True)
    (root / "bin" / "bg3.exe").write_bytes(b"MZ")
    gustav = {
        "Story/Journal/quest_prototypes.lsx": (QUESTS, 3),
        "Story/Journal/questcategory_prototypes.lsx": (CATEGORIES, 0),
        "Story/Journal/objective_prototypes.lsx": (OBJECTIVES, 3),
        "Public/Gustav/Flags/11111111-0000-4000-8000-00000000000a.lsf": (
            _flag("11111111-0000-4000-8000-00000000000a", "SYN_Flag_A", "a flag"), 3),
        "Public/Gustav/Flags/11111111-0000-4000-8000-00000000000b.lsf": (
            _flag("11111111-0000-4000-8000-00000000000b", "SYN_Flag_B"), 0),
        "Public/Gustav/Flags/11111111-0000-4000-8000-00000000000c.lsf": (b"broken", 0),
        "Public/Gustav/RootTemplates/_merged.lsf": (_templates(), 0),
        "Mods/Gustav/Levels/WLD_Main_A/Characters/_merged.lsf": (_characters(), 3),
        "Mods/Gustav/Globals/WLD_Main_A/Characters/_merged.lsf": (b"broken", 0),
        "Public/Gustav/Stats/Generated/Data/Armor.txt": (ARMOR, 3),
        "Public/Gustav/Stats/Generated/Data/Weapon.txt": (WEAPON, 0),
        "Public/Gustav/Stats/Generated/Data/Spell_Projectile.txt": (SPELLS, 3),
        "Localization/Waypointshrines.lsf": (WAYPOINTS, 0),
        "Public/Gustav/Origins/Origins.lsx": (ORIGINS, 3),
        "Public/Gustav/ClassDescriptions/ClassDescriptions.lsx": (CLASSES, 0),
        "Public/Gustav/ApprovalRatings/Reactions/ffffffff-0000-4000-8000-000000000001.lsx": (
            REACTION, 3),
        "Public/Gustav/ApprovalRatings/Reactions/ffffffff-0000-4000-8000-000000000002.lsx": (
            EMPTY_REACTION, 0),
    }  # fmt: skip
    shared = {
        "Public/Shared/Stats/Generated/Data/Object.txt": (OBJECT, 3),
        "Public/Shared/Assets/readme.txt": (b"not used", 0),
    }
    (data / "Gustav.pak").write_bytes(lspk_bytes(gustav))
    (data / "Shared.pak").write_bytes(lspk_bytes(shared))
    for lang in languages:
        loca = {k: f"{v} ({lang})" if lang != "English" else v for k, v in TEXTS.items()}
        (data / "Localization" / f"{lang}.pak").write_bytes(
            lspk_bytes({f"Localization/{lang}/{lang.lower()}.loca": (loca_bytes(loca), 3)})
        )
    (data / "Localization" / "English_Animations.pak").write_bytes(
        lspk_bytes({"anim.bin": (b"x", 0)})
    )
    (data / "Localization" / "Voice.pak").write_bytes(lspk_bytes({"v.wem": (b"x", 0)}))
    (data / "Localization" / "Broken.pak").write_bytes(b"not a pak")
    (data / "Localization" / "Music.pak").write_bytes(lspk_bytes({"m.wem": (b"x", 0)}))
    return root

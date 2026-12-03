"""Build compact lookup tables from ``Gustav.pak`` + ``Shared.pak`` + a localization ``.pak``.

Port of the legacy ``build_lookup.py``: same phases, same tables. The tables contain game text:
they stay in the local cache and are never published. ``progress`` and ``cancel`` let a job
(``bg3chronicles.jobs``) follow the build phase by phase and stop it between two files.
"""

from __future__ import annotations

import gc
import json
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import Any

from bg3chronicles.formats import loca
from bg3chronicles.formats.lsf import Node, read_lsf
from bg3chronicles.formats.lspk import Entry, Package
from bg3chronicles.jobs import CancelToken, ProgressFn, no_progress
from bg3chronicles.schemas import LOOKUP_SCHEMA_VERSION

log = logging.getLogger(__name__)

ALL_PHASES = ("quests", "flags", "templates", "chars", "stats", "allstats", "misc")
SOURCE_PAKS = ("Gustav.pak", "Shared.pak")
_UNKNOWN_HANDLE = "ls::TranslatedStringRepository::s_HandleUnknown"
_ITEM_STAT_FIELDS = (
    "RootTemplate", "Rarity", "Unique", "Boosts", "PassivesOnEquip", "Slot", "Damage",
    "ArmorClass", "Weapon Properties", "Proficiency Group", "StatusOnEquip", "ObjectCategory",
    "Flags",
)  # fmt: skip
_ALLSTATS_FIELDS = ("type", "DisplayName", "SpellType", "Level", "SpellSchool")


def _handle(v: Any) -> str | None:
    return v.get("handle") if isinstance(v, dict) else None


def _lsx_attrs(node: ET.Element) -> dict[str, str | None]:
    d: dict[str, str | None] = {}
    for a in node.findall("attribute"):
        key = (a.get("id") or "").strip()
        d[key] = a.get("handle") if a.get("type") == "TranslatedString" else a.get("value")
    return d


def build_lookup(
    gamedir: str | os.PathLike[str],
    localization_pak: str | os.PathLike[str],
    out: str | os.PathLike[str],
    phases: tuple[str, ...] | list[str] = ALL_PHASES,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
) -> None:
    """Write the JSON tables to ``out``. ``gamedir`` holds ``Gustav.pak`` and ``Shared.pak``.

    ``progress(phase, done, total)`` is called for ``"loca"``, ``"open"`` and every selected
    phase, per source file; ``cancel`` is checked before each file (raises ``Cancelled``).
    """
    want = set(phases).__contains__
    token = cancel or CancelToken()
    outdir = Path(out)
    outdir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    def each(
        phase: str, items: Iterable[tuple[str, Package, Entry]]
    ) -> Iterator[tuple[str, Package, Entry]]:
        todo = list(items)
        progress(phase, 0, len(todo))
        for i, item in enumerate(todo, 1):
            token.check()
            yield item
            progress(phase, i, len(todo))

    token.check()
    progress("loca", 0, 1)
    lang = loca.load(localization_pak)
    progress("loca", 1, 1)
    log.info("loca %d", len(lang))

    def tx(h: str | None) -> str | None:
        return lang.get(h) if h else None

    with ExitStack() as stack:
        paks: list[tuple[str, Package]] = []
        for i, pak_name in enumerate(SOURCE_PAKS):
            token.check()
            progress("open", i, len(SOURCE_PAKS))
            pkg = stack.enter_context(Package(Path(gamedir) / pak_name))
            paks.append((pak_name, pkg))
            log.info("%s %d", pak_name, len(pkg.entries))
        progress("open", len(SOURCE_PAKS), len(SOURCE_PAKS))

        def entries(pat: str) -> Iterator[tuple[str, Package, Entry]]:
            rx = re.compile(pat)
            for pak_name, pkg in paks:
                for e in pkg.entries:
                    if rx.search(e.name):
                        yield pak_name, pkg, e

        def dump(name: str, obj: Any) -> None:
            with open(outdir / name, "w", encoding="utf-8", newline="\n") as f:
                json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
            log.info("wrote %s %d", name, len(obj))

        # ---- quests (LSX) ----
        quests: dict[str, Any] = {}
        cats: dict[str | None, Any] = {}
        objectives: dict[str | None, str | None] = {}
        quest_files = (
            entries(r"Story/Journal/(quest|questcategory|objective)_prototypes\.lsx$")
            if want("quests")
            else iter(())
        )
        for _p, pkg, e in each("quests", quest_files) if want("quests") else ():
            root = ET.fromstring(pkg.read(e))
            kind = e.name.rsplit("/", 1)[1].split("_")[0]
            for node in root.iter("node"):
                a = _lsx_attrs(node)
                if kind == "quest" and node.get("id") == "Quest":
                    steps = {}
                    ch = node.find("children")
                    for stn in ch.findall("node") if ch is not None else []:
                        sa = _lsx_attrs(stn)
                        steps[sa.get("ID")] = {
                            "text": tx(sa.get("Description")),
                            "dev": sa.get("DevComment") or None,
                            "objective": sa.get("Objective") or None,
                        }
                    q = quests.setdefault(a["QuestID"] or "", {"steps": {}})
                    q.update(
                        title=tx(a.get("QuestTitle")) or q.get("title"),
                        category=a.get("CategoryID"),
                        parent=a.get("ParentQuestID") or None,
                    )
                    q["steps"].update(steps)
                elif kind == "questcategory" and node.get("id") == "QuestCategory":
                    cats[a.get("CategoryID") or a.get("ID")] = (
                        tx(a.get("Name") or a.get("CategoryName")) or a
                    )
                elif kind == "objective" and node.get("id") == "Objective":
                    objectives[a.get("ObjectiveID") or a.get("ID")] = tx(a.get("Description"))
        if want("quests"):
            dump("quests.json", quests)
            dump("quest_categories.json", cats)
            dump("objectives.json", {k: v for k, v in objectives.items() if v})

        # ---- flags (one LSF per flag) ----
        flags = {}
        flag_files = entries(r"^Public/[^/]+/Flags/[0-9a-f-]+\.lsf$") if want("flags") else iter(())
        for _p, pkg, e in each("flags", flag_files) if want("flags") else ():
            try:
                a = read_lsf(pkg.read(e))[0]["attrs"]
                flags[a["UUID"]] = {
                    "name": a.get("Name"),
                    "desc": a.get("Description") or None,
                    "usage": a.get("Usage"),
                }
            except Exception as ex:
                log.warning("flag fail %s %s", e.name, ex)
        if want("flags"):
            dump("flags.json", flags)

        # ---- root templates ----
        tmpl: dict[str, dict[str, Any]] = {}
        template_files = (
            entries(r"^Public/[^/]+/RootTemplates/_merged\.lsf$") if want("templates") else iter(())
        )
        for _p, pkg, e in each("templates", template_files) if want("templates") else ():
            t: list[Node] | None = read_lsf(pkg.read(e))
            assert t is not None
            for go in t[0].get("children", []):
                a = go.get("attrs", {})
                if a.get("Type") not in ("item", "character"):
                    continue
                tmpl[a["MapKey"]] = {
                    "n": a.get("Name"),
                    "t": a.get("Type")[0],
                    "d": _handle(a.get("DisplayName")),
                    "s": a.get("Stats") or None,
                    "p": a.get("ParentTemplateId") or a.get("TemplateName") or None,
                    "desc": _handle(a.get("Description")),
                    "tech": _handle(a.get("TechnicalDescription")),
                }
            t = None
            gc.collect()
            log.info("templates %s %d", e.name, len(tmpl))

        def resolve(k: str | None, fld: str, depth: int = 0) -> str | None:
            v = tmpl.get(k) if k else None
            if not v or depth > 10:
                return None
            h = v.get(fld)
            if h and h != _UNKNOWN_HANDLE and lang.get(h):
                return lang[h]
            return resolve(v.get("p"), fld, depth + 1)

        templates: dict[str, Any] = {}
        stats_names: dict[str, str] = {}
        existing = outdir / "templates.json"
        if not want("templates") and existing.exists():
            templates = json.loads(existing.read_text(encoding="utf-8"))
            for v in templates.values():
                if v.get("stats") and v.get("name"):
                    stats_names.setdefault(v["stats"], v["name"])
        for k, v in tmpl.items():
            display = resolve(k, "d")
            templates[k] = {
                "name": display,
                "internal": v["n"],
                "type": v["t"],
                "stats": v["s"],
                "parent": v["p"],
                "desc": resolve(k, "desc"),
            }
            if v["s"] and display and v["s"] not in stats_names:
                stats_names[v["s"]] = display
        if want("templates"):
            dump("templates.json", templates)

        # ---- placed characters in levels (global NPCs) ----
        chars = {}
        char_files = (
            entries(r"^Mods/[^/]+/(Levels|Globals)/[^/]+/Characters/_merged\.lsf$")
            if want("chars")
            else iter(())
        )
        for _p, pkg, e in each("chars", char_files) if want("chars") else ():
            lvl = e.name.split("/")[3]
            try:
                tree: list[Node] | None = read_lsf(pkg.read(e))
            except Exception as ex:
                log.warning("char fail %s %s", e.name, ex)
                continue
            assert tree is not None
            for go in tree[0].get("children", []):
                a = go.get("attrs", {})
                if "MapKey" not in a:
                    continue
                char_name = tx(_handle(a.get("DisplayName"))) or (
                    templates.get(a.get("TemplateName")) or {}
                ).get("name")
                chars[a["MapKey"]] = {
                    "name": char_name,
                    "internal": a.get("Name"),
                    "level": lvl,
                    "template": a.get("TemplateName"),
                    "stats": a.get("Stats") or None,
                }
            tree = None
            gc.collect()
        if want("chars"):
            dump("characters.json", chars)

        # ---- stats .txt (items) ----
        stats: dict[str, dict[str, str]] = {}
        stat_files = (
            entries(r"^Public/[^/]+/Stats/Generated/Data/(Armor|Weapon|Object)\.txt$")
            if want("stats")
            else iter(())
        )
        for _p, pkg, e in each("stats", stat_files) if want("stats") else ():
            _parse_stats(pkg.read(e), stats, lambda f, _v: f in _ITEM_STAT_FIELDS)
        for k, v in stats.items():
            rt = v.get("RootTemplate")
            if rt and rt in templates and templates[rt]["name"]:
                v["name"] = templates[rt]["name"]
                stats_names.setdefault(k, v["name"])
            elif k in stats_names:
                v["name"] = stats_names[k]
        # The legacy script also walked 'using' chains here without assigning anything: dropped.
        if want("stats"):
            dump("item_stats.json", stats)
            dump("stats_names.json", stats_names)
        if want("allstats"):
            allst: dict[str, dict[str, str]] = {}
            all_files = entries(r"^Public/[^/]+/Stats/Generated/Data/[^/]+\.txt$")
            for _p, pkg, e in each("allstats", all_files):
                _parse_stats(pkg.read(e), allst, None, lang)
            for v in allst.values():  # inherit display names
                u, d = v.get("using"), 0
                while "DisplayName" not in v and u and d < 8:
                    if allst.get(u, {}).get("DisplayName"):
                        v["DisplayName"] = allst[u]["DisplayName"]
                    u = allst.get(u, {}).get("using")
                    d += 1
            dump(
                "stats_all.json",
                {
                    k: {kk: vv for kk, vv in v.items() if kk in _ALLSTATS_FIELDS}
                    for k, v in allst.items()
                },
            )
        if not want("misc"):
            log.info("done in %.0fs", time.time() - t0)
            return

        # ---- waypoints, origins, classes, approval reactions ----
        misc_files = [
            *entries(r"Localization/Waypointshrines2?\.lsf$"),
            *entries(r"^Public/[^/]+/Origins/Origins\.lsx$"),
            *entries(r"^Public/[^/]+/ClassDescriptions/ClassDescriptions\.lsx$"),
            *entries(r"ApprovalRatings/Reactions/[0-9a-f-]+\.lsx$"),
        ]
        misc_done = 0
        progress("misc", 0, len(misc_files))

        def misc(pat: str) -> Iterator[tuple[str, Package, Entry]]:
            nonlocal misc_done
            rx = re.compile(pat)
            for item in misc_files:
                if rx.search(item[2].name):
                    token.check()
                    yield item
                    misc_done += 1
                    progress("misc", misc_done, len(misc_files))

        wp: dict[str, str] = {}

        def walk(n: Node) -> None:
            a = n.get("attrs", {})
            for k, v in a.items():
                if isinstance(v, dict) and lang.get(v.get("handle")):  # type: ignore[arg-type]
                    wp[a.get("Name") or a.get("MapKey") or a.get("UUID") or k] = lang[v["handle"]]
            for c in n.get("children", []):
                walk(c)

        for _p, pkg, e in misc(r"Localization/Waypointshrines2?\.lsf$"):
            for r in read_lsf(pkg.read(e)):
                walk(r)
        dump("waypoints.json", wp)

        origins = {}
        for _p, pkg, e in misc(r"^Public/[^/]+/Origins/Origins\.lsx$"):
            for node in ET.fromstring(pkg.read(e)).iter("node"):
                if node.get("id") != "Origin":
                    continue
                oa: dict[str | None, str | None] = {
                    at.get("id"): (at.get("handle") or at.get("value"))
                    for at in node.findall("attribute")
                }
                origins[oa.get("UUID")] = {
                    "name": oa.get("Name"),
                    "display": tx(oa.get("DisplayName")),
                    "global_template": oa.get("GlobalTemplate"),
                    "class_uuid": oa.get("ClassUUID"),
                }
        dump("origins.json", origins)

        classes = {}
        for _p, pkg, e in misc(r"^Public/[^/]+/ClassDescriptions/ClassDescriptions\.lsx$"):
            for node in ET.fromstring(pkg.read(e)).iter("node"):
                if node.get("id") != "ClassDescription":
                    continue
                oa = {
                    at.get("id"): (at.get("handle") or at.get("value"))
                    for at in node.findall("attribute")
                }
                classes[oa.get("UUID")] = {
                    "name": oa.get("Name"),
                    "display": tx(oa.get("DisplayName")),
                    "parent": oa.get("ParentGuid"),
                }
        dump("classes.json", classes)

        react = {}
        for _p, pkg, e in misc(r"ApprovalRatings/Reactions/[0-9a-f-]+\.lsx$"):
            rid: str | None = None
            rname: str | None = None
            deltas: dict[str, int] = {}
            for node in ET.fromstring(pkg.read(e)).iter("node"):
                ra: dict[str | None, str | None] = {
                    at.get("id"): at.get("value") for at in node.findall("attribute")
                }
                if "UUID" in ra and rid is None:
                    rid, rname = ra["UUID"], ra.get("Name")
                if "id" in ra and "value" in ra:
                    deltas[ra["id"] or ""] = int(ra["value"] or 0)
            if rid:
                react[rid] = {"name": rname, "deltas": deltas}
        dump("approval_reactions.json", react)

        meta = {
            "schema_version": LOOKUP_SCHEMA_VERSION,
            "built": time.strftime("%Y-%m-%d %H:%M"),
            "sources": {
                pak_name: {
                    "entries": len(pkg.entries),
                    "bytes": os.path.getsize(Path(gamedir) / pak_name),
                }
                for pak_name, pkg in paks
            },
        }
        dump("_meta.json", meta)
        log.info("done in %.0fs", time.time() - t0)


_NEW_ENTRY = re.compile(r'new entry "(.+)"')
_TYPE_USING = re.compile(r'(type|using) "(.+)"')
_DATA = re.compile(r'data "(.+?)" "(.*)"')
_ALLSTATS_DATA = re.compile(r'data "(DisplayName|SpellType|Level|SpellSchool)" "(.*)"')


def _parse_stats(
    raw: bytes,
    into: dict[str, dict[str, str]],
    keep: Callable[[str, str], bool] | None,
    lang: dict[str, str] | None = None,
) -> None:
    """Parse a stats ``.txt``. ``keep`` selects item fields; without it, the 'allstats' rules."""
    cur: dict[str, str] | None = None
    for line in raw.decode("utf-8", "replace").splitlines():
        m = _NEW_ENTRY.match(line)
        if m:
            cur = into.setdefault(m.group(1), {})
            continue
        if cur is None:
            continue
        m = _TYPE_USING.match(line)
        if m:
            cur[m.group(1)] = m.group(2)
            continue
        if keep is not None:
            m = _DATA.match(line)
            if m and keep(m.group(1), m.group(2)):
                cur[m.group(1)] = m.group(2)
            continue
        m = _ALLSTATS_DATA.match(line)
        if m:
            v: str | None = m.group(2)
            if m.group(1) == "DisplayName":
                v = (lang or {}).get(m.group(2).split(";")[0])
            if v:
                cur[m.group(1)] = v

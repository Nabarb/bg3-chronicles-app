"""Decode the useful parts of the NewAge ECS block (LSMF) of a BG3 save.

Layouts found by inspection on BG3 4.1.1:

- ``core.v0.Level``: u64 entStart, entEnd, ownerStart, ownerEnd -> entity GUID list and
  per-component owner maps
- ``game.templates.v0.TemplateComponent``: string view (u64 off, u32 len) -> template GUID
- ``game.display_names.v2.Component``: u64 start, end -> 64-byte TranslatedString pair; custom
  name at +48 (u64 off, u32 len)
- ``game.experience.v0.ExperienceComponent``: i32 total, i32 ?, i32 ?
- ``game.stats.v0.HealthComponent``: i32 current, i32 max, ...
- ``game.stats.v0.LevelComponent``: i32 level
- ``game.stats.v3.StatsComponent``: u32 ?, u32 ?, i32 STR DEX CON INT WIS CHA, i32 proficiency
- ``game.stats.v0.ClassesComponent``: u64 start, end -> 40-byte entries: GUID class, GUID
  subclass, i32 level, ...
- ``game.approval.v0.Ratings``: u64 keysStart, keysEnd (= valsStart), ?, valsEnd, guidsStart,
  guidsEnd; keys are u64 pointers to player entity GUIDs, vals are i32 approval per player
- ``game.death.v4.DeathComponent``: presence = dead (global entities only)
- ``game.calendar.v0.DaysPassedComponent`` i32 days; ``game.camp.v0.TotalSuppliesComponent``
  i32 supplies
"""

from __future__ import annotations

import struct
from typing import Any

from bg3chronicles.formats.lsmf import LSMF, NONE

ABILITIES = ["STR", "DEX", "CON", "INT", "WIS", "CHA"]


class World:
    def __init__(self, blob: bytes) -> None:
        self.m = m = LSMF(blob)
        es, ee, os_, oe = struct.unpack("<4Q", next(m.rows("core.v0.Level")))
        self.ents = [m.guid(m.at(es + 16 * i, 16)) for i in range((ee - es) // 16)]
        self.idx = {g: i for i, g in enumerate(self.ents)}
        self.own: dict[int, list[int]] = {}
        for i in range((oe - os_) // 32):
            s, _e, ci, n = struct.unpack("<4Q", m.at(os_ + 32 * i, 32))
            if n:
                self.own[ci] = list(struct.unpack(f"<{n}I", m.at(s, 4 * n)))

    def comp(self, name: str) -> dict[int, bytes]:
        c = self.m.comps.get(name)
        if not c or c.index not in self.own:
            return {}
        return dict(zip(self.own[c.index], self.m.rows(name), strict=False))

    def sv(self, row: bytes, pos: int = 0) -> str | None:
        o, n = struct.unpack_from("<QI", row, pos)
        if o == NONE or not 0 < n < 4096:
            return None
        return self.m.at(o, n).decode("utf-8", "replace")

    def templates(self) -> dict[int, str | None]:
        return {k: self.sv(v) for k, v in self.comp("game.templates.v0.TemplateComponent").items()}

    def names(self) -> dict[int, str]:
        out = {}
        for k, v in self.comp("game.display_names.v2.Component").items():
            s, e = struct.unpack_from("<QQ", v, 0)
            if s == NONE or e - s < 64:
                continue
            nm = self.sv(self.m.at(s, 64), 48)
            if nm:
                out[k] = nm
        return out

    def idx_of(self, g: str) -> int | None:
        return self.idx.get(g)

    def decode(self, lookup: dict[str, Any] | None = None) -> dict[str, Any]:
        lk = lookup or {}
        chars, tmpls, classes = (
            lk.get("characters", {}),
            lk.get("templates", {}),
            lk.get("classes", {}),
        )
        tpl = self.templates()
        names = self.names()

        def who(ei: int) -> dict[str, Any]:
            t = tpl.get(ei)
            x = chars.get(t) or tmpls.get(t) or {}
            return {
                "entity": ei,
                "template": t,
                "name": names.get(ei) or x.get("name"),
                "internal": x.get("internal"),
            }

        xp = {
            k: struct.unpack_from("<i", v)[0]
            for k, v in self.comp("game.experience.v0.ExperienceComponent").items()
        }
        hp = {
            k: struct.unpack_from("<2i", v)
            for k, v in self.comp("game.stats.v0.HealthComponent").items()
        }
        lvl = {
            k: struct.unpack_from("<i", v)[0]
            for k, v in self.comp("game.stats.v0.LevelComponent").items()
        }
        stats = {
            k: struct.unpack_from("<6i", v, 8)
            for k, v in self.comp("game.stats.v3.StatsComponent").items()
        }
        cls: dict[int, list[dict[str, Any]]] = {}
        for k, v in self.comp("game.stats.v0.ClassesComponent").items():
            s, e = struct.unpack_from("<QQ", v)
            lst = []
            if s != NONE:
                for o in range(s, e, 40):
                    d = self.m.at(o, 40)
                    c, sc = self.m.guid(d[:16]), self.m.guid(d[16:32])
                    lst.append(
                        {
                            "cls": (classes.get(c) or {}).get("display") or c,
                            "sub": (classes.get(sc) or {}).get("display")
                            or (None if sc.startswith("00000000") else sc),
                            "level": struct.unpack_from("<i", d, 32)[0],
                        }
                    )
            cls[k] = lst
        players = list(self.comp("game.avatar.v0.AvatarComponent"))
        party = list(self.comp("game.party.v0.MemberComponent"))

        def sheet(ei: int) -> dict[str, Any]:
            d = who(ei)
            d.update(
                level=lvl.get(ei),
                xp=xp.get(ei),
                hp=list(hp[ei]) if ei in hp else None,
                abilities=dict(zip(ABILITIES, stats[ei], strict=True)) if ei in stats else None,
                classes=cls.get(ei),
            )
            return d

        approval = []
        for ei, row in self.comp("game.approval.v0.Ratings").items():
            p = struct.unpack("<6Q", row)
            if p[0] == NONE:
                continue
            keys = struct.unpack(f"<{(p[1] - p[0]) // 8}Q", self.m.at(p[0], p[1] - p[0]))
            vals = struct.unpack(f"<{(p[3] - p[1]) // 4}i", self.m.at(p[1], p[3] - p[1]))
            towards = {}
            for kptr, v in zip(keys, vals, strict=False):
                g = self.m.guid(self.m.at(kptr, 16))
                pe = self.idx.get(g)
                towards[(names.get(pe) if pe is not None else None) or g] = v
            approval.append(
                {"companion": who(ei)["name"], "internal": who(ei)["internal"], "towards": towards}
            )
        dead = [who(ei) for ei in self.comp("game.death.v4.DeathComponent")]

        def one(name: str, fmt: str = "<i") -> Any:
            r = next(self.m.rows(name), None) if name in self.m.comps else None
            return struct.unpack_from(fmt, r)[0] if r else None

        return {
            "players": [sheet(ei) for ei in players],
            "party": [sheet(ei) for ei in party],
            "approval": sorted(approval, key=lambda a: -sum(a["towards"].values())),
            "dead_globals": [{"name": d["name"], "internal": d["internal"]} for d in dead],
            "days_passed": one("game.calendar.v0.DaysPassedComponent"),
            "camp_supplies": one("game.camp.v0.TotalSuppliesComponent"),
        }

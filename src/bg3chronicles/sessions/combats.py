"""The fights of a session and its numbers, from the normalized Chronicle log (M4-06).

What the log says and how it is read here:

- **A fight** starts with ``combat_start`` and ends with ``combat_end``. Two can be open at once
  (the party split in two), and hits do not name theirs: a line belongs to the open fight its
  characters entered (``enter_combat``), else to the latest one opened. A fight that a load cut
  short has no end. Fights of two sittings are never the same one.
- **A down** is the ``DOWNED`` status on a party member, which the game applies once each time
  someone drops to 0 hit points. ``dying`` is not a down: the game says it 2 or 3 seconds before
  ``died``, when a character is about to die.
- **A hit** can be several lines with the same ``action``, one per damage type, at the same
  instant: the strongest hit adds them up. Damage of the party on itself is ``friendly``.
- **Undone** fights were lived again after a reload (:func:`undone_from`). They stay in the
  list, marked, and out of the totals: the same enemy would count twice.
- **The MVP** has the highest average of two shares: of the party's kills and of its damage.
"""

from __future__ import annotations

import collections
import datetime
from typing import Any

from bg3chronicles.sessions import intervals

SAME_HIT = datetime.timedelta(milliseconds=100)  # the lines of one hit, one per damage type
TOTALS = ("kills", "dealt", "taken", "friendly", "misses", "downed", "died", "resurrected", "gold")


def name(w: Any) -> str:
    if not isinstance(w, dict):
        return "?"
    return str(w.get("character") or w.get("name") or str(w.get("id") or "?")[:8])


def party(w: Any) -> bool:
    return isinstance(w, dict) and w.get("party") is True


def is_down(e: dict[str, Any]) -> bool:
    """Whether a line is a party member dropping to 0 hit points."""
    data = e.get("data") or {}
    k = e["kind"]
    return k == "status" and data.get("status") == "DOWNED" and party(data.get("who"))


# ------------------------------------------------------------------------------ reloads


def _fact(e: dict[str, Any]) -> tuple[str, ...] | None:
    """What can happen only once in a game's story: a quest step, the death of a character
    outside the party. Seen again in a later sitting, the game was reloaded from before it."""
    data = e.get("data") or {}
    if e["kind"] == "quest" and data.get("quest"):
        return ("quest", str(data["quest"]), str(data.get("step")))
    who = data.get("who")
    if e["kind"] == "died" and isinstance(who, dict) and who.get("id") and not party(who):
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


# ------------------------------------------------------------------------------- fights


class Fights:
    """Follows a log in time order and tells which fight each line belongs to, by the log and
    line number of its ``combat_start``."""

    def __init__(self) -> None:
        self._log: str | None = None
        self._open: dict[str, tuple[str, Any]] = {}  # combat id -> the fight
        self._entered: dict[str, str] = {}  # character id -> combat id

    def feed(self, e: dict[str, Any]) -> tuple[str, Any] | None:
        if e["log"] != self._log:  # another load of the game: what was open is over
            self._log, self._open, self._entered = e["log"], {}, {}
        k, data = e["kind"], e.get("data") or {}
        if data.get("combat"):
            combat = str(data["combat"])
            if k == "combat_start":
                self._open.pop(combat, None)
                self._open[combat] = (e["log"], e["n"])
            elif k == "enter_combat" and isinstance(data.get("who"), dict):
                self._entered[str(data["who"].get("id"))] = combat
            elif k == "combat_end":
                return self._open.pop(combat, None)
            return self._open.get(combat)
        for role in ("target", "who", "by"):
            who = data.get(role)
            if isinstance(who, dict):
                fight = self._open.get(self._entered.get(str(who.get("id")), ""))
                if fight:
                    return fight
        return next(reversed(self._open.values()), None)


def _creatures(evs: list[dict[str, Any]]) -> set[Any]:
    """Who takes turns or dies. Weapons on the ground, barrels and potions enter fights and are
    hit too, but do neither."""
    out = set()
    for e in evs:
        role = {"turn": "who", "died": "who", "kill": "target"}.get(e["kind"], "")
        who = e["data"].get(role)
        if isinstance(who, dict):
            out.add(who.get("id"))
    return out


def _new_fight(e: dict[str, Any], undone: bool) -> dict[str, Any]:
    return {
        "log": e["log"], "n": e["n"], "start": e["at"], "end": None, "last": e["at"],
        "undone": undone, "rounds": 0, "kills": 0, "killers": collections.Counter(),
        "foes": {}, "downed": [], "died": [], "dealt": collections.Counter(), "strongest": None,
    }  # fmt: skip


class _Hits:
    """The hits of the party on others, their lines added up."""

    def __init__(self) -> None:
        self._last: dict[str, Any] | None = None
        self._key: tuple[Any, ...] = ()
        self._part = 0

    def feed(self, e: dict[str, Any], dmg: int) -> dict[str, Any]:
        d = e["data"]
        key = (e["log"], d.get("action"), d["by"].get("id"), (d.get("target") or {}).get("id"))
        a, b = (intervals.parse(self._last["at"]) if self._last else None), intervals.parse(e["at"])
        if self._last and key == self._key and d.get("action") and a and b and b - a <= SAME_HIT:
            self._last["dmg"] += dmg
            if dmg > self._part:
                self._part, self._last["type"] = dmg, d.get("type")
        else:
            self._key, self._part = key, dmg
            self._last = {"at": e["at"], "who": name(d["by"]), "target": name(d.get("target")),
                          "dmg": dmg, "type": d.get("type")}  # fmt: skip
        return self._last


def _stronger(new: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    return new if old is None or new["dmg"] > old["dmg"] else old


def _mvp(kills: dict[str, int], dealt: dict[str, int]) -> dict[str, Any] | None:
    """Whoever did most, as the average share of the party's kills and damage."""
    parts = [counts for counts in (kills, dealt) if sum(counts.values())]
    if not parts:
        return None
    score = {
        who: sum(c.get(who, 0) / sum(c.values()) for c in parts) / len(parts)
        for who in {w for c in parts for w in c}
    }
    best = max(sorted(score), key=lambda who: (score[who], dealt.get(who, 0)))
    return {"who": best, "share": round(score[best], 3), "kills": kills.get(best, 0),
            "dealt": dealt.get(best, 0)}  # fmt: skip


def summary(evs: list[dict[str, Any]]) -> dict[str, Any]:
    """What a session's log says in numbers: per party member kills, damage dealt, taken and on
    friends, misses, downs, deaths, resurrections, gold; MVP, strongest hit, who went down most;
    the fights; the party's level-ups (a respec counts each level again) and approval changes.
    What a reload undid is only in its fights."""
    tot: dict[str, collections.Counter[str]] = {k: collections.Counter() for k in TOTALS}
    ignored: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    undone = undone_from(evs)
    creatures = _creatures(evs)
    tracker, hits = Fights(), _Hits()
    fights: dict[tuple[str, Any], dict[str, Any]] = {}
    strongest: dict[str, Any] | None = None
    levels, approval = [], []
    for e in evs:
        k, d = e["kind"], e["data"]
        since = undone.get(e["log"])
        counts = since is None or e["at"] <= since
        key = tracker.feed(e)
        if k == "combat_start":
            fights[e["log"], e["n"]] = _new_fight(e, not counts)
        cur = fights.get(key) if key else None
        if cur is not None:
            cur["last"] = e["at"]

        t = tot if counts else ignored
        by, target, who = d.get("by"), d.get("target"), d.get("who")
        if cur is not None and k in ("hit", "miss", "kill") and party(by) != party(target):
            foe = target if party(by) else by
            if isinstance(foe, dict) and foe.get("id") in creatures:
                cur["foes"][foe.get("id")] = name(foe)
        if k == "combat_end" and cur is not None:
            cur["end"] = e["at"]
        elif k == "round" and cur is not None:
            cur["rounds"] = max(cur["rounds"], int(d.get("round") or 0))
        elif k == "hit":
            dmg = int(d.get("dmg") or 0)
            if party(target):
                t["taken"][name(target)] += dmg
            if party(by) and party(target):
                t["friendly"][name(by)] += dmg
            elif party(by):
                t["dealt"][name(by)] += dmg
                hit = hits.feed(e, dmg)
                if counts:
                    strongest = _stronger(hit, strongest)
                if cur is not None:
                    cur["dealt"][name(by)] += dmg
                    cur["strongest"] = _stronger(hit, cur["strongest"])
        elif k == "miss" and party(by):
            t["misses"][name(by)] += 1
        elif k == "kill" and party(by) and not party(target):
            t["kills"][name(by)] += 1
            if cur is not None:
                cur["kills"] += 1
                cur["killers"][name(by)] += 1
        elif is_down(e):
            t["downed"][name(who)] += 1
            if cur is not None:
                cur["downed"].append(name(who))
        elif k == "died" and party(who):
            t["died"][name(who)] += 1
            if cur is not None:
                cur["died"].append(name(who))
        elif k == "resurrected" and party(who):
            t["resurrected"][name(who)] += 1
        elif k == "level_up" and party(who) and counts:  # the game levels NPCs up too
            levels.append({"at": e["at"], "who": name(who)})
        elif k == "approval" and counts:
            approval.append({"at": e["at"], "companion": name(d.get("companion")),
                             "toward": name(d.get("toward")),
                             "value": d.get("value")})  # fmt: skip
        elif k == "gold" and party(who):
            t["gold"][name(who)] += int(d.get("delta") or 0)
    for f in fights.values():
        a, b = intervals.parse(f["start"]), intervals.parse(f["end"] or f.pop("last"))
        f.pop("last", None)
        f["seconds"] = round((b - a).total_seconds()) if a and b else 0
        for key_ in ("killers", "dealt"):
            f[key_] = dict(f[key_].most_common())
        f["foes"] = dict(collections.Counter(f["foes"].values()).most_common())
    totals = {k: dict(v.most_common()) for k, v in tot.items()}
    most = max(totals["downed"].values(), default=0)
    return {
        "events": len(evs),
        "from": evs[0]["at"] if evs else None,
        "to": evs[-1]["at"] if evs else None,
        **totals,
        "mvp": _mvp(totals["kills"], totals["dealt"]),
        "strongest": strongest,
        "most_downed": {"who": [w for w, n in totals["downed"].items() if n == most],
                        "count": most} if most else None,
        "combats": list(fights.values()),
        "levels": levels,
        "approval": approval,
    }  # fmt: skip

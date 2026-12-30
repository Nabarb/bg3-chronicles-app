"""The Chronicle log of a session in a few hundred short rows, for the journal (M4-16).

A log is a line per hit point: some 140,000 tokens for an evening. Here one row tells one thing
that happened, in time order: a spell with everybody it hit, who went down and by whose hand, who
got them up, loot, rests, quests, dialogs, rolls. Each row keeps the numbers of its log lines
(``lines``), so what the journal cites can be checked against the log.

- **Undone** rows were lived again after a reload (:func:`.combats.undone_from`): they stay, marked.
- **Deaths.** On entering an area the game says ``died`` for every body already lying there. Only
  someone the log saw alive before (in a fight, hit, casting), or somebody killed, has died now
  (:func:`deaths`).
- **Weight** says what matters most, from 3 (the story: downs, deaths, rests, quests) to 1 (plain
  attacks, the enemies' turns). :func:`fit` drops the lightest rows until the rest fits.

The rows are in plain English whatever the journal's language, like the names of the facts.
"""

from __future__ import annotations

import datetime
import re
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any

from bg3chronicles.sessions import combats, intervals
from bg3chronicles.sessions.combats import AROUND, HEALING, name, party

Row = dict[str, Any]
QuestWords = Callable[[str, str], tuple[str, str | None] | None]

BURST = datetime.timedelta(seconds=90)  # loot picked up together
SAME = datetime.timedelta(seconds=3)  # one event told by several lines
RESPEC = datetime.timedelta(minutes=30)  # the levels chosen again at Withers
BIG_HIT = 20
MIN_GOLD = 10

_FORM = re.compile(r"^(?:Target|ProjectileStrike|Projectile|Shout|Zone|Throw|Rush|Wall|Cone"
                   r"|Teleportation|Interrupt)_")  # fmt: skip
_CODE = re.compile(r"^(?:[A-Z]{3}_)+")  # the part of the game it was made for: MAG_, UND_...
_LEVEL = re.compile(r"_\d+$")  # cast with a higher slot
_WORDS = re.compile(r"(?<=[a-z])(?=[A-Z])|_+")
_ATTACK = re.compile(r"^(?:MainHandAttack|OffhandAttack|UnarmedAttack|Throw|FrenziedThrow)$")
_NOISE = re.compile(r"^(?:Jump|Dash|End Rage|Disengage|Hide|Light|Dig|Guidance)$")
_GUID = re.compile(r"_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_CRIMES = {
    "Murder": "murder",
    "PickPocketFailed": "failed pickpocketing",
    "PickPocket": "pickpocketing",
    "Steal": "theft",
    "Theft": "theft",
    "Vandalise": "vandalism",
}
# what a status does to who has it; the others are noise or shown by the spell
_STATUS = {
    "KNOCKED_OUT": "knocked out", "FRIGHTENED": "frightened", "CHARMED": "charmed",
    "BANISHED": "banished", "PARALYZED": "paralysed", "STUNNED": "stunned",
    "SLEEPING": "asleep", "DOMINATED": "dominated", "POLYMORPHED": "polymorphed",
    "BLINDED": "blinded", "HOLD_PERSON": "held",
}  # fmt: skip


def spell_name(spell: Any) -> str:
    """``Projectile_MAG_MelfsMagicArrow_3`` -> ``Melfs Magic Arrow``."""
    text = _LEVEL.sub("", _CODE.sub("", _FORM.sub("", str(spell or ""))))
    if _ATTACK.match(text):
        return {"Throw": "throw", "FrenziedThrow": "frenzied throw",
                "OffhandAttack": "off-hand attack"}.get(text, "attack")  # fmt: skip
    return " ".join(w for w in _WORDS.split(text) if w) or "?"


def dialog_file(dialog: Any) -> str:
    """A dialog's name without the GUID the log adds, to match the save's."""
    return re.sub(r"\d+$", "", _GUID.sub("", str(dialog or "")))


def scene(file: Any) -> str:
    """Words for a dialog whose speaker nobody knows: ``CRE_Lance_Disarm`` -> ``Lance Disarm``."""
    return " ".join(w for w in _WORDS.split(re.sub(r"^[A-Z]{3,4}_", "", dialog_file(file))) if w)


def _id(w: Any) -> str:
    return str(w.get("id")) if isinstance(w, dict) else ""


def counted(names: Iterable[str]) -> list[str]:
    counts = Counter(names)
    return [f"{who} x{n}" if n > 1 else who for who, n in counts.items()]


# ------------------------------------------------------------------------------ deaths


def deaths(evs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ``died`` and ``kill`` lines of who really died while playing: killed, or seen alive
    in that sitting before. One line per death."""
    out: list[dict[str, Any]] = []
    alive: set[tuple[str, str]] = set()
    dead: set[tuple[str, str]] = set()
    for e in evs:
        k, d, log = e["kind"], e["data"], e["log"]
        victim = d.get("target") if k == "kill" else d.get("who") if k == "died" else None
        if isinstance(victim, dict):
            key = (log, _id(victim))
            if key not in dead and (k == "kill" or party(victim) or key in alive):
                out.append(e)
                dead.add(key)
            continue
        if k == "resurrected":
            dead.discard((log, _id(d.get("who"))))
        if k in ("hit", "miss", "spell", "cast", "turn", "enter_combat", "reaction", "resurrected"):
            alive |= {(log, _id(d.get(r))) for r in ("who", "by", "target") if d.get(r)}
    return out


# -------------------------------------------------------------------------------- rows


class _Condenser:
    def __init__(
        self,
        evs: list[dict[str, Any]],
        fights: dict[tuple[str, Any], Row],
        quest: QuestWords,
        dialogs: dict[tuple[str, Any], str],
    ) -> None:
        self.evs, self.fights, self.quest, self.dialogs = evs, fights, quest, dialogs
        self.rows: list[Row] = []
        self.undone = combats.undone_from(evs)
        self.dead = {(e["log"], e["n"]) for e in deaths(evs)}
        self.log: str | None = None
        self._sitting()
        self.got: set[tuple[str, str]] = set()  # what each member already picked up
        self.tracker = combats.Fights()
        self.rounds: dict[Any, int] = {}
        self.fight: Any = None

    def _sitting(self) -> None:
        """Another load of the game: nothing goes on from the one before."""
        self.actions: dict[tuple[Any, str], Row] = {}
        self.recent: dict[Any, Row] = {}
        self.last_hit: dict[str, tuple[str, str, int]] = {}
        self.down: dict[str, str] = {}
        self.dying: dict[str, Row] = {}

    # ----- making rows

    def add(self, e: dict[str, Any], kind: str, weight: float, text: str = "", **more: Any) -> Row:
        since = self.undone.get(e["log"])
        row = {"at": e["at"], "log": e["log"], "lines": [e["n"]], "kind": kind, "weight": weight,
               "text": text, "undone": since is not None and e["at"] > since,
               "round": self.rounds.get(self.fight) if self.fight else None,
               "last": e["at"], **more}  # fmt: skip
        self.rows.append(row)
        return row

    def again(self, e: dict[str, Any], key: Any, within: datetime.timedelta) -> Row | None:
        """The row of the same thing just before, which takes this line too."""
        row = self.recent.get(key)
        a, b = intervals.parse(row["last"] if row else None), intervals.parse(e["at"])
        if row is None or a is None or b is None or b - a > within:
            return None
        row["last"] = e["at"]
        row["lines"].append(e["n"])
        return row

    # ----- reading lines

    def run(self) -> list[Row]:
        for e in self.evs:
            if e["log"] != self.log:
                self.log = e["log"]
                self._sitting()
            key = self.tracker.feed(e)
            self.fight = key if key in self.fights else None
            if e["kind"] == "round" and self.fight:
                self.rounds[self.fight] = int(e["data"].get("round") or 0)
            read = getattr(self, f"_{e['kind']}", None)
            if read:
                read(e, e["data"])
        return [r for r in self.rows if self._finish(r)]

    def _combat_start(self, e: dict[str, Any], d: Any) -> None:
        fight = self.fights.get((e["log"], e["n"]))
        if fight:
            foes = ", ".join(fight["foes"]) or "?"
            self.add(e, "fight", 3, f"fight starts: {foes} [{fight['fact']}]")

    def _combat_end(self, e: dict[str, Any], d: Any) -> None:
        if self.fight:
            self.add(e, "fight", 3, f"fight ends [{self.fights[self.fight]['fact']}]")

    def _action(self, e: dict[str, Any], by: Any) -> Row | None:
        action = e["data"].get("action")
        return self.actions.get((action, _id(by))) if action else None

    def _new_action(self, e: dict[str, Any], by: Any, what: str | None, target: str | None) -> Row:
        return self.add(e, "action", 0, who=name(by), what=what, ours=party(by), target=target,
                        hits={}, missed=[], killed=[], effects=[], helped=[])  # fmt: skip

    def _spell(self, e: dict[str, Any], d: Any) -> None:
        by, target = d.get("by"), d.get("target")
        if not isinstance(by, dict):
            return
        spell = spell_name(d.get("spell"))
        aimed = name(target) if target and _id(target) != _id(by) else None
        row = self._new_action(e, by, spell, aimed)
        if d.get("action"):
            self.actions[d["action"], _id(by)] = row
        heals = HEALING.search(str(d.get("spell")))
        if party(by) and (heals or spell == "Help"):
            everyone = bool(heals and AROUND.search(str(d.get("spell"))))
            for who in [w for w in self.down if everyone or w == _id(target)]:
                row["helped"].append(self.down.pop(who))

    def _hit(self, e: dict[str, Any], d: Any) -> None:
        by, target, dmg = d.get("by"), d.get("target"), int(d.get("dmg") or 0)
        if not isinstance(target, dict):
            return
        row = self._action(e, by)
        self.last_hit[_id(target)] = (name(by), row["what"] if row else "", dmg)
        if row:
            row["lines"].append(e["n"])
        elif dmg and (party(by) or party(target)):
            key = ("hit", _id(by), _id(target))
            row = self.again(e, key, SAME)
            if row is None:
                row = self.recent[key] = self._new_action(e, by, None, None)
        if row and dmg:
            who, before = row["hits"].get(_id(target), (name(target), 0))
            row["hits"][_id(target)] = (who, before + dmg)

    def _miss(self, e: dict[str, Any], d: Any) -> None:
        row = self._action(e, d.get("by"))
        if row:
            row["lines"].append(e["n"])
            row["missed"].append(name(d.get("target")))

    def _kill(self, e: dict[str, Any], d: Any) -> None:
        by, target = d.get("by"), d.get("target")
        if (row := self.dying.pop(_id(target), None)) is not None:  # said after "died"
            row["lines"].append(e["n"])
            row["text"] += f" (killed by {name(by)})"
        elif (e["log"], e["n"]) not in self.dead:
            return
        elif (row := self._action(e, by)) is not None:
            row["lines"].append(e["n"])
            row["killed"].append(name(target))
        else:
            self.add(e, "death", 3, f"{name(by)} kills {name(target)}")
        self.down.pop(_id(target), None)

    def _died(self, e: dict[str, Any], d: Any) -> None:
        who = d.get("who")
        if (e["log"], e["n"]) in self.dead:
            self.dying[_id(who)] = self.add(e, "death", 3 if party(who) else 2.5,
                                            f"{name(who)} dies")  # fmt: skip
        self.down.pop(_id(who), None)

    def _resurrected(self, e: dict[str, Any], d: Any) -> None:
        self.add(e, "revival", 3, f"{name(d.get('who'))} is brought back to life")

    def _status(self, e: dict[str, Any], d: Any) -> None:
        who = d.get("who")
        if combats.is_down(e):
            by, what, dmg = self.last_hit.get(_id(who), ("", "", 0))
            how = f" ({by}{': ' + what if what else ''}, {dmg})" if by else ""
            self.add(e, "down", 3, f"{name(who)} goes down{how}")
            self.down[_id(who)] = name(who)
            return
        effect = _STATUS.get(str(d.get("status")))
        if not effect or not isinstance(who, dict):
            return
        row = self._action(e, d.get("by"))
        if row:
            row["lines"].append(e["n"])
            row["effects"].append(f"{name(who)} {effect}")
        elif party(who) and not self.again(e, key := ("status", _id(who), effect), BURST):
            self.recent[key] = self.add(e, "status", 2, f"{name(who)} is {effect}")

    def _reaction(self, e: dict[str, Any], d: Any) -> None:
        what, who = spell_name(d.get("what")), d.get("who")
        if what == "Attack Of Opportunity" or not isinstance(who, dict):
            return
        key = ("reaction", _id(who), what)
        if row := self.again(e, key, BURST):
            row["times"] += 1
        else:
            self.recent[key] = self.add(e, "reaction", 2 if party(who) else 1,
                                        f"{name(who)} reacts: {what}", times=1)  # fmt: skip

    def _loot(self, e: dict[str, Any], who: Any) -> Row:
        row = self.again(e, key := ("loot", _id(who)), BURST)
        if row is None:
            row = self.recent[key] = self.add(e, "loot", 0, who=name(who), items=[], gold=0)
        return row

    def _item(self, e: dict[str, Any], d: Any) -> None:
        who, item = d.get("who"), str(d.get("item") or "").strip()
        if not party(who) or not item or item == "Gold":
            return
        if (_id(who), item) in self.got:  # a thrown weapon comes back at every throw
            return
        self.got.add((_id(who), item))
        self._loot(e, who)["items"].append(item)

    def _gold(self, e: dict[str, Any], d: Any) -> None:
        if party(d.get("who")):
            self._loot(e, d["who"])["gold"] += int(d.get("delta") or 0)

    def _short_rest(self, e: dict[str, Any], d: Any) -> None:
        self._once(e, "rest", 3, "short rest", BURST)
        self.down.clear()

    def _long_rest(self, e: dict[str, Any], d: Any) -> None:
        self._once(e, "rest", 3, "long rest", BURST)
        self.down.clear()

    def _once(self, e: dict[str, Any], kind: str, weight: float, text: str,
              within: datetime.timedelta = SAME) -> None:  # fmt: skip
        if not self.again(e, (kind, text), within):
            self.recent[kind, text] = self.add(e, kind, weight, text)

    def _quest(self, e: dict[str, Any], d: Any) -> None:
        title, fact = self.quest(str(d.get("quest")), str(d.get("step"))) or (None, None)
        if not title:
            return
        row = self.again(e, key := ("quest", title), SAME)
        if row is None:
            row = self.recent[key] = self.add(e, "quest", 3, f"quest: {title}")
        if fact and f"[{fact}]" not in row["text"]:
            row["text"] += f" [{fact}]"

    def _dialog_start(self, e: dict[str, Any], d: Any) -> None:
        if text := self.dialogs.get((e["log"], e["n"])):
            self._once(e, "dialog", 2, f"dialog: {text}")

    def _approval(self, e: dict[str, Any], d: Any) -> None:
        toward = name(d.get("toward"))
        said = f"{name(d.get('companion'))} {d.get('value')}"
        if row := self.again(e, key := ("approval", toward), SAME):
            row["text"] += f", {said}"
        else:
            self.recent[key] = self.add(e, "approval", 2, f"approval of {toward} is now: {said}")

    def _roll(self, e: dict[str, Any], d: Any) -> None:
        if not party(d.get("who")):
            return
        critical = bool(d.get("criticality"))
        result = "passes" if d.get("result") in (1, True) else "fails"
        text = f"{name(d['who'])} {result} a roll{' (critical)' if critical else ''}"
        self.add(e, "roll", 2.5 if critical else 1.5, text)

    def _level_up(self, e: dict[str, Any], d: Any) -> None:
        if not party(d.get("who")):
            return
        if row := self.again(e, key := ("level", _id(d["who"])), RESPEC):
            # a respec gives every level again
            row["text"] = f"{name(d['who'])} is built again, level by level"
        else:
            self.recent[key] = self.add(e, "level", 3, f"{name(d['who'])} levels up")

    def _joined_party(self, e: dict[str, Any], d: Any) -> None:
        self._once(e, "party", 2.5, f"{name(d.get('who'))} joins the party")

    def _left_party(self, e: dict[str, Any], d: Any) -> None:
        self._once(e, "party", 2.5, f"{name(d.get('who'))} leaves the party")

    def _level(self, e: dict[str, Any], d: Any) -> None:
        self._once(e, "area", 2.5, "the party enters another area")

    def _crime(self, e: dict[str, Any], d: Any) -> None:
        guilty = [name(c) for c in d.get("criminals") or [] if party(c)]
        what = next((w for k, w in _CRIMES.items() if str(d.get("crime")).startswith(k)), None)
        if guilty and what:
            self._once(e, "crime", 2, f"crime: {what} ({', '.join(guilty)})", BURST)

    # ----- writing them

    def _finish(self, r: Row) -> bool:
        """Write the text of a row made of many lines; False for one that says nothing."""
        r["lines"] = sorted(set(r["lines"]))
        if r["kind"] == "loot":
            gold = f"{abs(r['gold'])} gold {'gained' if r['gold'] > 0 else 'given'}"
            said = [", ".join(counted(r["items"]))] if r["items"] else []
            said += [gold] if abs(r["gold"]) >= MIN_GOLD else []
            r["text"], r["weight"] = f"{r['who']} gets: {'; '.join(said)}", 2 if r["items"] else 1
            if not r["items"] and said:
                r["text"] = f"{r['who']}: {gold}"
            return bool(said)
        if r["kind"] == "action":
            return self._finish_action(r)
        if r.get("times", 1) > 1:
            r["text"] += f" x{r['times']}"
        return True

    @staticmethod
    def _finish_action(r: Row) -> bool:
        hits = [f"{who} {dmg}" for who, dmg in r["hits"].values()]
        most = max((dmg for _, dmg in r["hits"].values()), default=0)
        what = r["what"]
        plain = what is None or "attack" in what or "throw" in what
        noise = bool(what and _NOISE.match(what))
        acted = hits or r["killed"] or r["effects"] or r["helped"]
        if (noise or not r["ours"] or plain) and not (acted or r["missed"]):
            return False
        if what is None and not r["killed"] and most < BIG_HIT:
            return False
        text = f"{r['who']}: {what or 'hit'}"
        if hits:
            text += " -> " + ", ".join(hits)
        elif r["missed"]:  # the log says "miss" of any spell that does no damage, Hex too
            missed = ", ".join(counted(r["missed"]))
            text += f" -> misses {missed}" if plain else f" -> {missed}, no damage"
        elif r["target"]:
            text += f" -> {r['target']}"
        if r["killed"]:
            text += "; kills " + ", ".join(counted(r["killed"]))
        if r["effects"]:
            text += "; " + ", ".join(counted(r["effects"]))
        if r["helped"]:
            text += f"; {', '.join(r['helped'])} back up"
        weight = 1.0 if plain or not r["ours"] else 2.0
        if r["killed"] or r["effects"]:
            weight = max(weight, 2.2)
        if r["helped"]:
            weight = 3.0
        r["text"], r["weight"] = text, weight + min(most, 99) / 100
        return True


def rows(
    evs: list[dict[str, Any]],
    fights: dict[tuple[str, Any], Row] | None = None,
    quest: QuestWords = lambda quest, step: None,
    dialogs: dict[tuple[str, Any], str] | None = None,
) -> list[Row]:
    """The rows of a session's events, with ids ``E001``, ``E002``... in time order.

    ``fights`` gives the fact (``fact``, ``foes``) of each fight worth telling, by the log line of
    its start; ``quest`` the title of a quest's step and its fact, None to leave it out;
    ``dialogs`` the words for the dialogs that the saves know, by log line."""
    found = _Condenser(evs, fights or {}, quest, dialogs or {}).run()
    found.sort(key=lambda r: r["at"])
    width = max(3, len(str(len(found))))
    keep = ("at", "log", "lines", "kind", "text", "weight", "undone", "round")
    return [{"id": f"E{i:0{width}d}", **{k: r[k] for k in keep if r[k] is not None}}
            for i, r in enumerate(found, 1)]  # fmt: skip


def fit(found: list[Row], size: Callable[[Row], int], budget: int) -> list[Row]:
    """The heaviest rows that fit in ``budget``, in time order."""
    left, kept = budget, set()
    for r in sorted(found, key=lambda r: (-r["weight"], r["at"])):
        left -= size(r)
        if left < 0:
            break
        kept.add(r["id"])
    return [r for r in found if r["id"] in kept]

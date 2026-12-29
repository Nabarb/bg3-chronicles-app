"""Do the Osiris events the logger listens to still exist in the game? (M4-07)

``Chronicle.lua`` registers listeners by event name and number of parameters. When a game patch
removes an event or changes its parameters the listener never fires, with no error: the log goes
on without those lines. Every save holds the game's story, with the declaration of every event,
used or not (``formats.osiris``): a save written by the patched game tells which listeners died.

The list of listeners is read from the script (:func:`parse`). :data:`LISTENERS` is that of the
logger this app was built with, for when the script is not at hand; a test keeps it equal to
``legacy/BG3Chronicle/Chronicle.lua``.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal

from bg3chronicles.fileshare import open_shared
from bg3chronicles.formats import osiris
from bg3chronicles.formats.lspk import Package
from bg3chronicles.sessions.chronicle import KNOWN_VERSIONS

SCRIPT = "Chronicle.lua"

_ON = re.compile(r'^on\("(\w+)",\s*(\d+)', re.MULTILINE)
_LOG = re.compile(r'\bC\.log\("(\w+)"')
_VERSION = re.compile(r'^C\.version\s*=\s*"([^"]+)"', re.MULTILINE)
_COMMENT = re.compile(r"^\s*--.*$", re.MULTILINE)
# where the listeners stop: the next section of the script
_SECTION = re.compile(r"^-- -{5,}.*$", re.MULTILINE)
# the Script Extender captures these; not the calls to the engine
_CAPTURED = {osiris.EVENT, osiris.QUERY, osiris.DATABASE, osiris.PROC, osiris.SYS_QUERY,
             osiris.USER_QUERY}  # fmt: skip


class SignatureError(Exception):
    """``code``: ``signatures_unreadable`` (the save) or ``signatures_no_listeners`` (the
    script)."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


@dataclasses.dataclass(frozen=True)
class Listener:
    event: str
    arity: int
    kinds: tuple[str, ...]  # the lines it writes: what the log loses without it


@dataclasses.dataclass(frozen=True)
class Script:
    version: str | None
    listeners: tuple[Listener, ...]


@dataclasses.dataclass(frozen=True)
class Finding:
    """One listener against the story: ``ok``, ``arity`` (the event has other parameters now) or
    ``missing``. ``found`` are the signatures the game declares under that name."""

    listener: Listener
    status: Literal["ok", "arity", "missing"]
    found: tuple[tuple[str, ...], ...]


@dataclasses.dataclass(frozen=True)
class Check:
    game_version: str | None  # that wrote the save
    logger_version: str | None
    findings: tuple[Finding, ...]

    @property
    def problems(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.status != "ok")


LISTENERS: tuple[Listener, ...] = (
    Listener("CombatStarted", 1, ("combat_start",)),
    Listener("CombatEnded", 1, ("combat_end",)),
    Listener("CombatRoundStarted", 2, ("round",)),
    Listener("EnteredCombat", 2, ("enter_combat",)),
    Listener("TurnStarted", 1, ("turn",)),
    Listener("TurnEnded", 1, ("turn_end",)),
    Listener("AttackedBy", 7, ("miss", "hit")),
    Listener("HitpointsChanged", 2, ("hp",)),
    Listener("KilledBy", 4, ("kill",)),
    Listener("Dying", 1, ("dying",)),
    Listener("Died", 1, ("died",)),
    Listener("Resurrected", 1, ("resurrected",)),
    Listener("UsingSpellOnTarget", 6, ("spell",)),
    Listener("UsingSpellAtPosition", 8, ("spell",)),
    Listener("CastedSpell", 5, ("cast",)),
    Listener("ReactionInterruptUsed", 3, ("reaction",)),
    Listener("StatusApplied", 4, ("status",)),
    Listener("RollResult", 6, ("roll",)),
    Listener("DialogStarted", 2, ("dialog_start",)),
    Listener("DialogEnded", 2, ("dialog_end",)),
    Listener("ApprovalRatingChanged", 3, ("approval",)),
    Listener("LeveledUp", 1, ("level_up",)),
    Listener("LongRestFinished", 0, ("long_rest",)),
    Listener("ShortRested", 1, ("short_rest",)),
    Listener("CharacterJoinedParty", 1, ("joined_party",)),
    Listener("CharacterLeftParty", 1, ("left_party",)),
    Listener("GoldChanged", 2, ("gold",)),
    Listener("TemplateAddedTo", 4, ("item",)),
    Listener("QuestUpdateUnlocked", 3, ("quest",)),
    Listener("LevelGameplayStarted", 2, ("level",)),
    Listener("CrimeIsRegistered", 8, ("crime",)),
)
BUILT_IN = Script(KNOWN_VERSIONS[-1], LISTENERS)


def parse(text: str) -> Script:
    """The version and the listeners of a ``Chronicle.lua``: the ``on("Event", n, ...)`` at the
    start of a line, each with the kinds logged before the next one or the next section."""
    version = _VERSION.search(text)
    found = list(_ON.finditer(text))
    if not found:
        raise SignatureError("signatures_no_listeners")
    stops = sorted([m.start() for m in found] + [m.start() for m in _SECTION.finditer(text)])
    out = []
    for m in found:
        end = next((s for s in stops if s > m.start()), len(text))
        body = _COMMENT.sub("", text[m.start() : end])
        out.append(Listener(m[1], int(m[2]), tuple(dict.fromkeys(_LOG.findall(body)))))
    return Script(version[1] if version else None, tuple(out))


def read_script(path: str | os.PathLike[str]) -> Script:
    """The script at ``path``, only read; it may be the one the game is running."""
    with open_shared(path) as f:
        return parse(f.read().decode("utf-8", errors="replace"))


def compare(functions: Iterable[osiris.Function], listeners: Iterable[Listener]) -> list[Finding]:
    """Each listener against the functions a story declares."""
    declared: dict[str, list[tuple[str, ...]]] = {}
    for fn in functions:
        if fn.kind in _CAPTURED:
            declared.setdefault(fn.name, []).append(fn.params)
    out = []
    for ls in listeners:
        found = tuple(declared.get(ls.event, ()))
        status: Literal["ok", "arity", "missing"] = "missing"
        if found:
            status = "ok" if any(len(p) == ls.arity for p in found) else "arity"
        out.append(Finding(ls, status, found))
    return out


def check_save(save: str | os.PathLike[str], script: Script = BUILT_IN) -> Check:
    """Check a logger's listeners against the story in ``save`` (a ``.lsv``, only read). The save
    must have been written after the patch: it holds the story of the game that wrote it."""
    try:
        with Package(save) as pkg:
            functions = osiris.read_functions(pkg.read("StorySave.bin"))
            info = json.loads(pkg.read("SaveInfo.json"))
    except OSError:
        raise
    except Exception as err:  # each compression library has its own errors
        detail = f"{type(err).__name__}: {err}"
        raise SignatureError("signatures_unreadable", save=Path(save).name, detail=detail) from err
    game = info.get("Game Version") if isinstance(info, dict) else None
    return Check(
        game_version=game if isinstance(game, str) else None,
        logger_version=script.version,
        findings=tuple(compare(functions, script.listeners)),
    )

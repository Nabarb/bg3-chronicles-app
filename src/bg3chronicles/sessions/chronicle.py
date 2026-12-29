"""The Chronicle logs of a session (M3-08, ADR-014): what the BG3Chronicle Script Extender mod
wrote while playing, one folder per sitting (a load of the game), read from the game's folder,
copied into the session and normalized for the timeline.

The logger writes under ``%LOCALAPPDATA%\\Larian Studios\\Baldur's Gate 3\\Script Extender\\
chronicle\\<yyyymmddhhmmss>\\part-NNNN.jsonl``: one JSON object per line with ``k`` (kind),
``t`` (Unix seconds), ``clock`` (UTC, ``2026-12-10 21:08:35.7000698``), ``ms`` (monotonic
milliseconds of the game process), ``n`` (line number in the sitting) and the kind's fields.
Those folders are only read.

Layout in the campaign::

    sessions/<session id>/chronicle/<sitting>.jsonl   # the sitting's lines, by n, without doubles
    events/<session id>/chronicle.jsonl               # normalized, derived: rebuildable

``session.json`` lists the sittings in ``logs`` (see :func:`entry`); their first and last event
join the recording in the session's interval (``sessions.intervals``).

Normalized file: a header line ``{"schema_version", "session_id", "logs"}``, then one event per
line, sorted by time: ``at`` (UTC with milliseconds), ``log`` (the sitting), ``n``, ``kind`` (the
logger's ``k``) and ``data`` (the other fields). In ``data`` every character (``who``, ``by``,
``target``, ``via``, ``companion``, ``toward``, ``victim``, ``criminals``) gains ``template``,
``character`` and ``player`` from ``campaign.toml`` when it is known: by template GUID (origin
characters and companions), else by display name (the custom player characters, whose GUID in the
game differs from their template).
"""

from __future__ import annotations

import collections
import dataclasses
import datetime
import hashlib
import json
import os
import re
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any, Literal

from bg3chronicles.campaign import CampaignConfig
from bg3chronicles.fileshare import open_shared
from bg3chronicles.schemas import CHRONICLE_SCHEMA_VERSION
from bg3chronicles.sessions import intervals
from bg3chronicles.sessions.store import SessionError, SessionStore

DIR = "chronicle"
EVENTS = "events"
FILE = "chronicle.jsonl"
SITTING = re.compile(r"^\d{14}$")
PART = re.compile(r"^part-\d{4,}\.jsonl$")
# oldest first. 0.3.0 (M3-16): game_clock, shutdown, engine; 0.4.0 (M4-07): the game's version
KNOWN_VERSIONS = ("0.1.0", "0.2.0", "0.3.0", "0.4.0")
VersionStatus = Literal["known", "newer", "unknown"]
_RELEASE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
NEAR = intervals.EVENING_GAP  # a sitting this close to a session's interval belongs to it
ACTORS = ("who", "by", "target", "via", "companion", "toward", "victim")
_RAW = ("k", "t", "clock", "ms", "n")


class ChronicleError(SessionError):
    pass


def default_root(env: Mapping[str, str] = os.environ) -> Path | None:
    """The logger's folder in the game's Script Extender data, or None outside Windows."""
    base = env.get("LOCALAPPDATA")
    if not base:
        return None
    return Path(base) / "Larian Studios" / "Baldur's Gate 3" / "Script Extender" / DIR


def version_status(version: str | None) -> VersionStatus:
    """Whether this app knows the logger that wrote a log: ``newer`` than the last one it knows
    (update the app), or ``unknown`` (no version, or none ever released)."""
    if version in KNOWN_VERSIONS:
        return "known"
    m = _RELEASE.match(version or "")
    last = tuple(int(n) for n in KNOWN_VERSIONS[-1].split("."))
    return "newer" if m and tuple(int(n) for n in m.groups()) > last else "unknown"


def at(record: Mapping[str, Any]) -> datetime.datetime | None:
    """When a line was written: ``clock`` (UTC, fractions of a second), else ``t``."""
    clock = record.get("clock")
    if isinstance(clock, str):
        try:
            when = datetime.datetime.fromisoformat(clock.replace(" ", "T")[:26])
            return when.replace(tzinfo=datetime.UTC)
        except ValueError:
            pass
    t = record.get("t")
    if isinstance(t, int | float) and not isinstance(t, bool):
        return datetime.datetime.fromtimestamp(t, datetime.UTC)
    return None


def read_lines(folder: Path) -> list[tuple[dict[str, Any], str]]:
    """The lines of a sitting folder (``part-*.jsonl``), parsed, without broken lines or doubles
    (the same ``n`` twice), sorted by ``n``."""
    seen: dict[int, tuple[dict[str, Any], str]] = {}
    for part in sorted(p for p in folder.iterdir() if PART.match(p.name)):
        with open_shared(part) as f:  # the game may be writing in this folder
            text = f.read().decode("utf-8", errors="replace")
        for n, row in parse_lines(text):
            seen.setdefault(n, row)
    return [seen[n] for n in sorted(seen)]


def parse_lines(text: str) -> Iterator[tuple[int, tuple[dict[str, Any], str]]]:
    """The whole lines of a part: ``n``, then the record and its text."""
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            rec = json.loads(raw)
        except json.JSONDecodeError:
            continue
        n = rec.get("n") if isinstance(rec, dict) else None
        if isinstance(n, int):
            yield n, (rec, raw)


@dataclasses.dataclass
class Sitting:
    """One logger folder: a load of the game."""

    name: str
    folder: Path
    lines: int
    first: str | None
    last: str | None
    version: str | None
    saves: list[str]  # the "Running -> Save" markers, UTC with milliseconds
    game: str | None = None  # the game's version, from logger 0.4.0

    def entry(self, sha256: str | None = None) -> dict[str, Any]:
        return {"log": self.name, "lines": self.lines, "first": self.first, "last": self.last,
                "version": self.version, "game": self.game, "saves": self.saves,
                "sha256": sha256}  # fmt: skip


def sitting(folder: Path) -> Sitting:
    return describe(folder, read_lines(folder))


def describe(folder: Path, rows: list[tuple[dict[str, Any], str]]) -> Sitting:
    """A sitting from its lines, already read."""
    times = [w for rec, _ in rows if (w := at(rec)) is not None]
    start = next((r for r, _ in rows if r.get("k") == "session_start"), {})
    version, game = start.get("version"), start.get("game")
    marks = [rec for rec, _ in rows if rec.get("k") == "game_state" and rec.get("to") == "Save"]
    saves = [intervals.iso_ms(w) for rec in marks if (w := at(rec)) is not None]
    return Sitting(
        name=folder.name,
        folder=folder,
        lines=len(rows),
        first=intervals.iso_ms(min(times)) if times else None,
        last=intervals.iso_ms(max(times)) if times else None,
        version=version if isinstance(version, str) else None,
        saves=saves,
        game=game if isinstance(game, str) else None,
    )


def scan(root: str | os.PathLike[str] | None) -> list[Sitting]:
    """The sittings in the logger's folder, oldest first; none when it does not exist."""
    base = Path(root) if root else None
    if base is None or not base.is_dir():
        return []
    out = [sitting(d) for d in sorted(base.iterdir()) if d.is_dir() and SITTING.match(d.name)]
    return [s for s in out if s.lines and s.first]


# --------------------------------------------------------------------------- sessions


def owner(sit: Sitting, sessions: list[dict[str, Any]]) -> str | None:
    """The session a sitting belongs to: the one whose interval is nearest, within
    :data:`NEAR`; else the one played on the sitting's day of play; else None."""
    first, last = intervals.parse(sit.first), intervals.parse(sit.last)
    if first is None or last is None:
        return None
    best: tuple[datetime.timedelta, str] | None = None
    for s in sessions:
        iv = s.get("interval") or {}
        start, end = intervals.parse(iv.get("start")), intervals.parse(iv.get("end"))
        if start is None or end is None:
            continue
        gap = max(start - last, first - end, datetime.timedelta(0))
        if gap <= NEAR and (best is None or gap < best[0]):
            best = (gap, s["session_id"])
    if best is not None:
        return best[1]
    day = intervals.play_day(sit.first)
    return next((s["session_id"] for s in sessions if s.get("played_on") == day), None)


def available(store: SessionStore, root: str | os.PathLike[str] | None) -> list[dict[str, Any]]:
    """Every sitting in the logger's folder with ``session`` (where it was imported, else null)
    and ``proposed`` (the session it belongs to by time)."""
    sessions = store.sessions()
    taken = {log["log"]: s["session_id"] for s in sessions for log in _logs(store, s)}
    out = []
    for sit in scan(root):
        out.append({**sit.entry(), "session": taken.get(sit.name),
                    "proposed": owner(sit, sessions)})  # fmt: skip
    return out


def _logs(store: SessionStore, entry: dict[str, Any]) -> list[dict[str, Any]]:
    data = store.get(entry["session_id"])
    return list(data.get("logs") or [])


def copy_path(store: SessionStore, session_id: str, name: str) -> Path:
    return store.path(session_id) / DIR / f"{name}.jsonl"


def events_path(store: SessionStore, session_id: str) -> Path:
    return store.root / EVENTS / session_id / FILE


def import_logs(
    store: SessionStore,
    session_id: str,
    root: str | os.PathLike[str] | None,
    names: Iterable[str] | None = None,
    cfg: CampaignConfig | None = None,
) -> list[str]:
    """Copy sittings into a session (``names``, or those it owns by time and not yet in another
    session) and rebuild its normalized events; the logger's folder is only read. Returns the
    names imported. A sitting in another session raises ``chronicle_in_other_session``."""
    current = store.get(session_id)
    found = {s.name: s for s in scan(root)}
    taken = {log["log"]: s["session_id"] for s in store.sessions() for log in _logs(store, s)}
    if names is None:
        sessions = store.sessions()
        wanted = [n for n, s in found.items()
                  if owner(s, sessions) == session_id and n not in taken]  # fmt: skip
    else:
        wanted = list(dict.fromkeys(names))
        for name in wanted:
            if name not in found:
                raise ChronicleError("chronicle_not_found", log=name)
            if taken.get(name, session_id) != session_id:
                raise ChronicleError("chronicle_in_other_session", log=name,
                                     session=taken[name])  # fmt: skip
    logs = {log["log"]: log for log in current.get("logs") or []}
    for name in wanted:
        sit = found[name]
        logs[name] = sit.entry(_copy(store, session_id, name, read_lines(sit.folder)))
    if wanted:
        store.set_stage(session_id, "logs", [logs[k] for k in sorted(logs)])
        rebuild(store, session_id, cfg)
    return wanted


def _copy(store: SessionStore, session_id: str, name: str,
          rows: list[tuple[dict[str, Any], str]]) -> str:  # fmt: skip
    """Write a sitting's lines into the session; the hash of the copy."""
    text = "".join(raw + "\n" for _, raw in rows)
    target = copy_path(store, session_id, name)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def refresh(
    store: SessionStore,
    session_id: str,
    folder: Path,
    rows: list[tuple[dict[str, Any], str]],
    cfg: CampaignConfig | None = None,
) -> bool:
    """Bring a sitting that is already a log of the session up to date with the lines the game
    has written since (M4-02). False when it is not one, or has nothing new."""
    logs = list(store.get(session_id).get("logs") or [])
    i = next((i for i, lg in enumerate(logs) if lg["log"] == folder.name), None)
    if i is None or len(rows) <= logs[i]["lines"]:
        return False
    logs[i] = describe(folder, rows).entry(_copy(store, session_id, folder.name, rows))
    store.set_stage(session_id, "logs", logs)
    rebuild(store, session_id, cfg)
    return True


def remove(store: SessionStore, session_id: str, name: str,
           cfg: CampaignConfig | None = None) -> None:  # fmt: skip
    """Take a sitting out of a session: its copy goes, the logger's folder is not touched."""
    logs = [log for log in store.get(session_id).get("logs") or [] if log["log"] != name]
    if len(logs) == len(store.get(session_id).get("logs") or []):
        raise ChronicleError("chronicle_not_found", log=name)
    copy_path(store, session_id, name).unlink(missing_ok=True)
    store.set_stage(session_id, "logs", logs)
    rebuild(store, session_id, cfg)


# --------------------------------------------------------------------------- normalized


def people(cfg: CampaignConfig | None) -> tuple[dict[str, Any], dict[str, Any]]:
    by_template, by_name = {}, {}
    names = collections.Counter(c.name for c in cfg.characters) if cfg else {}
    for c in cfg.characters if cfg else []:
        by_template[c.template.lower()] = c
        if c.name and names[c.name] == 1:
            by_name[c.name] = c
    return by_template, by_name


def actor(value: Any, people: tuple[dict[str, Any], dict[str, Any]]) -> Any:
    if not isinstance(value, dict) or "id" not in value:
        return value
    by_template, by_name = people
    c = by_template.get(str(value.get("id")).lower()) or by_name.get(str(value.get("name")))
    if c is None:
        return value
    return {**value, "template": c.template, "character": c.name, "player": c.player}


def normalize(record: dict[str, Any], log: str, cfg_people: Any) -> dict[str, Any] | None:
    when = at(record)
    if when is None:
        return None
    data = {k: v for k, v in record.items() if k not in _RAW}
    for key in ACTORS:
        if key in data:
            data[key] = actor(data[key], cfg_people)
    if isinstance(data.get("criminals"), list):
        data["criminals"] = [actor(c, cfg_people) for c in data["criminals"]]
    return {"at": intervals.iso_ms(when), "log": log, "n": record.get("n"),
            "kind": record.get("k"), "data": data}  # fmt: skip


def rebuild(store: SessionStore, session_id: str, cfg: CampaignConfig | None = None) -> int:
    """Write ``events/<session id>/chronicle.jsonl`` from the session's copies; returns the
    number of events. Without logs the file is removed."""
    logs = store.get(session_id).get("logs") or []
    target = events_path(store, session_id)
    if not logs:
        target.unlink(missing_ok=True)
        return 0
    known = people(cfg)
    events = []
    for log in logs:
        path = copy_path(store, session_id, log["log"])
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="utf-8").splitlines():
            ev = normalize(json.loads(raw), log["log"], known) if raw.strip() else None
            if ev is not None:
                events.append(ev)
    events.sort(key=lambda e: (e["at"], e["log"], e["n"]))
    header = {"schema_version": CHRONICLE_SCHEMA_VERSION, "session_id": session_id,
              "logs": [log["log"] for log in logs]}  # fmt: skip
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(header, ensure_ascii=False)]
    lines += [json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in events]
    tmp = target.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return len(events)


def events(store: SessionStore, session_id: str) -> list[dict[str, Any]]:
    """The normalized events of a session (empty without logs); rebuilt when missing or from
    another schema."""
    store.get(session_id)
    path = events_path(store, session_id)
    for attempt in (0, 1):
        if path.is_file():
            rows = path.read_text(encoding="utf-8").splitlines()
            header = json.loads(rows[0]) if rows else {}
            if header.get("schema_version") == CHRONICLE_SCHEMA_VERSION:
                return [json.loads(r) for r in rows[1:] if r.strip()]
        if attempt == 0 and not rebuild(store, session_id, None):
            return []
    return []  # pragma: no cover - rebuild writes the current schema


# --------------------------------------------------------------------------- summary


def _name(w: Any) -> str:
    if not isinstance(w, dict):
        return "?"
    return str(w.get("character") or w.get("name") or str(w.get("id") or "?")[:8])


def _party(w: Any) -> bool:
    return isinstance(w, dict) and bool(w.get("party"))


def summary(evs: list[dict[str, Any]]) -> dict[str, Any]:
    """What the session's log says in numbers, as ``chronicle_events.py`` did: per party member
    kills, damage dealt and taken, misses, downs, deaths, resurrections; the combats with their
    times, rounds, kills and downs; the party's level-ups (a respec counts each level again),
    approval changes and gold."""
    tot: dict[str, collections.Counter[str]] = {
        k: collections.Counter()
        for k in ("kills", "dealt", "taken", "misses", "downed", "died", "resurrected", "gold")
    }
    combats: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    levels, approval = [], []
    for e in evs:
        k, d = e["kind"], e["data"]
        if k == "combat_start":
            cur = {"start": e["at"], "end": None, "rounds": 0, "kills": 0, "downed": [],
                   "dealt": collections.Counter()}  # fmt: skip
            combats.append(cur)
        elif k == "combat_end" and cur is not None:
            cur["end"] = e["at"]
            cur = None
        elif k == "round" and cur is not None:
            cur["rounds"] = max(cur["rounds"], int(d.get("round") or 0))
        elif k == "hit":
            dmg = int(d.get("dmg") or 0)
            if _party(d.get("by")):
                tot["dealt"][_name(d["by"])] += dmg
                if cur is not None:
                    cur["dealt"][_name(d["by"])] += dmg
            if _party(d.get("target")):
                tot["taken"][_name(d["target"])] += dmg
        elif k == "miss" and _party(d.get("by")):
            tot["misses"][_name(d["by"])] += 1
        elif k == "kill":
            if _party(d.get("by")):
                tot["kills"][_name(d["by"])] += 1
            if cur is not None:
                cur["kills"] += 1
        elif k in ("downed", "died", "resurrected"):
            if _party(d.get("who")) or k == "resurrected":
                tot[k][_name(d.get("who"))] += 1
                if k == "downed" and cur is not None:
                    cur["downed"].append(_name(d.get("who")))
        elif k == "level_up" and _party(d.get("who")):  # the game levels NPCs up too
            levels.append({"at": e["at"], "who": _name(d.get("who"))})
        elif k == "approval":
            approval.append({"at": e["at"], "companion": _name(d.get("companion")),
                             "toward": _name(d.get("toward")),
                             "value": d.get("value")})  # fmt: skip
        elif k == "gold" and _party(d.get("who")):
            tot["gold"][_name(d.get("who"))] += int(d.get("delta") or 0)
    for c in combats:
        c["dealt"] = dict(c["dealt"].most_common())
    return {
        "events": len(evs),
        "from": evs[0]["at"] if evs else None,
        "to": evs[-1]["at"] if evs else None,
        **{k: dict(v.most_common()) for k, v in tot.items()},
        "combats": combats,
        "levels": levels,
        "approval": approval,
    }

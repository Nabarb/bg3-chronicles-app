"""Logs of every logger version (M4-07): each kind of line the script can write goes through the
import, the index and the summary; what the app reads is what the script writes; unknown loggers
are reported. On the real sittings when there are some."""

from __future__ import annotations

import ast
import inspect
import json
import re
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import atlas, events, live
from bg3chronicles.campaign import config as cc
from bg3chronicles.sessions import SessionStore, combats
from bg3chronicles.sessions import chronicle as C
from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_api import AUTH, make
from tests.unit.test_chronicle import ANNIE_GAME, SHART, rec, who, write_sitting
from tests.unit.test_chronicle import store as store  # the fixture
from tests.unit.test_cli import run
from tests.unit.test_cli import saves as saves  # the fixture

LUA = Path(__file__).parents[2] / "legacy" / "BG3Chronicle" / "Chronicle.lua"
HERO, FRIEND = who(ANNIE_GAME, "Annie"), who(SHART, "Shadowheart")
FOE = who("ffff0000-0000-0000-0000-000000000001", "Goblin", None)

# one line of each kind, with the fields the script gives it
LINES: list[tuple[str, dict[str, Any]]] = [
    ("game_state", {"from": "LoadSession", "to": "Running"}),
    ("level", {"level": "SYN_Level"}),
    ("joined_party", {"who": FRIEND}),
    ("left_party", {"who": FRIEND}),
    ("dialog_start", {"dialog": "SYN_Dialog", "instance": 1}),
    ("roll", {"event": "SYN_Roll", "who": HERO, "subject": SHART, "result": 1}),
    ("approval", {"companion": FRIEND, "toward": HERO, "value": 6}),
    ("dialog_end", {"dialog": "SYN_Dialog", "instance": 1}),
    ("quest", {"who": HERO, "quest": "SYN_Quest", "step": "SYN_Step"}),
    ("enter_combat", {"who": HERO, "combat": "c1"}),
    ("combat_start", {"combat": "c1"}),
    ("round", {"combat": "c1", "round": 1}),
    ("turn", {"who": HERO, "hp": [10, 12]}),
    ("spell", {"by": HERO, "target": FOE, "spell": "SYN_Spell", "type": "Zone",
               "element": "None", "action": 1}),
    ("cast", {"by": HERO, "spell": "SYN_Spell", "type": "Zone", "element": "None", "action": 1}),
    ("reaction", {"who": HERO, "what": "SYN_Interrupt", "action": 1}),
    ("status", {"who": FOE, "status": "PRONE", "by": HERO, "action": 1}),
    ("hit", {"target": FOE, "by": HERO, "dmg": 7, "type": "Fire", "cause": "Attack",
             "action": 1, "hp": [0, 7]}),
    ("miss", {"target": HERO, "by": FOE, "action": 2}),
    ("turn_end", {"who": HERO, "hp": [10, 12]}),
    ("kill", {"target": FOE, "by": HERO, "action": 1}),
    ("status", {"who": FRIEND, "status": "DOWNED"}),
    ("dying", {"who": FRIEND}),
    ("died", {"who": FRIEND}),
    ("resurrected", {"who": FRIEND, "hp": [1, 9]}),
    ("combat_end", {"combat": "c1"}),
    ("level_up", {"who": HERO}),
    ("gold", {"who": HERO, "delta": 5}),
    ("item", {"who": HERO, "template": "t", "item": "Rope", "how": "Regular"}),
    ("crime", {"victim": FOE, "crime": "Steal", "criminals": [HERO]}),
    ("short_rest", {"who": HERO}),
    ("long_rest", {}),
    ("error", {"event": "Died", "err": "invented"}),
    ("game_state", {"from": "Running", "to": "Save"}),
]  # fmt: skip
CLOCK = {"engine": 12.5, "ticks": 300}


def sitting_of(version: str) -> list[dict[str, Any]]:
    """A sitting with every kind that version can write."""
    number = tuple(int(n) for n in version.split("."))
    start: dict[str, Any] = {"version": version, "session": "20261203212848"}
    lines = [(k, dict(d)) for k, d in LINES]
    if number >= (0, 3):
        lines = [(k, {**d, **CLOCK} if k == "game_state" else d) for k, d in lines]
        lines.append(("game_clock", {**CLOCK, "state": "Running"}))
        lines.append(("shutdown", {**CLOCK, "state": "Running"}))
    if number >= (0, 4):
        lines.append(("hp", {"who": HERO, "hp": [12, 12], "percent": 100.0}))
        start.update(game="v4.1.1.1", se=30)
        next(d for k, d in lines if k == "roll")["criticality"] = 0
    return [rec(i, f"2026-12-03 21:30:{i:02d}.0000000", k, **d)
            for i, (k, d) in enumerate([("session_start", start), *lines])]  # fmt: skip


def emitted() -> set[str]:
    text = re.sub(r"^\s*--.*$", "", LUA.read_text("utf-8"), flags=re.M)
    return set(re.findall(r'\bC\.log\("(\w+)"', text)) | set(re.findall(r'\bk = "(\w+)"', text))


def consumed() -> set[str]:
    """The kinds of line the app looks for: what ``k`` is compared with where logs are read."""
    out: set[str] = set()
    for part in (
        C.describe,
        combats.summary,
        combats.Fights,
        combats.is_down,
        combats._Healing,
        events.from_log,
        atlas.minor,
        atlas,
        live,
    ):
        for node in ast.walk(ast.parse(inspect.getsource(part))):  # type: ignore[arg-type]
            if not isinstance(node, ast.Compare):
                continue
            left = ast.unparse(node.left)
            if inspect.ismodule(part) and ".get(" not in left:
                continue  # there ["kind"] is the kind of an event of the index
            if left == "k" or left.endswith((".get('k')", ".get('kind')")):
                consts = [c for right in node.comparators for c in ast.walk(right)]
                out |= {c.value for c in consts
                        if isinstance(c, ast.Constant) and isinstance(c.value, str)}  # fmt: skip
    return out


def test_script_writes_what_the_app_reads() -> None:
    latest = {r["k"] for r in sitting_of(C.KNOWN_VERSIONS[-1])}
    assert latest == emitted()  # the synthetic log has every kind of the script, and no other
    reads = consumed()
    assert {"session_start", "game_state", "hit", "status", "dialog_start", "shutdown"} <= reads
    assert reads <= emitted()


@pytest.mark.parametrize("version", C.KNOWN_VERSIONS)
def test_every_kind_of_every_version(store: SessionStore, tmp_path: Path, version: str) -> None:
    root = tmp_path / "logs"
    rows = sitting_of(version)
    write_sitting(root, "20261203212848", rows)
    (sit,) = C.scan(root)
    assert sit.version == version and C.version_status(sit.version) == "known"
    assert sit.lines == len(rows) and len(sit.saves) == 1
    assert sit.game == ("v4.1.1.1" if version == "0.4.0" else None)
    sid = store.create(number=4, played_on="2026-12-03")["session_id"]
    C.import_logs(store, sid, root, cfg=cc.load(store.root))
    evs = C.events(store, sid)
    assert [e["kind"] for e in evs] == [r["k"] for r in rows]

    index = events.from_log(evs, sid)
    assert {e["kind"] for e in index} == {
        "area", "approval", "quest.step", "combat", "kill", "downed", "death", "resurrect",
        "level.up", "crime", "rest.long",
    }  # fmt: skip
    combat = next(e for e in index if e["kind"] == "combat")
    assert combat["data"]["end"] and combat["data"]["kills"] == combat["data"]["downed"] == 1
    assert {e["kind"] for e in atlas.minor(evs, sid, C.people(None))} >= {"dialog", "item"}
    s = C.summary(evs)
    assert s["kills"] == {"Annie": 1} and s["dealt"] == {"Annie": 7} and s["gold"] == {"Annie": 5}
    assert s["healed"] == {}


def test_version_status() -> None:
    assert [C.version_status(v) for v in C.KNOWN_VERSIONS] == ["known"] * len(C.KNOWN_VERSIONS)
    for newer in ("0.4.1", "0.10.0", "1.0.0"):
        assert C.version_status(newer) == "newer"
    for odd in (None, "", "0.2.5", "beta", "9.0"):
        assert C.version_status(odd) == "unknown"


def test_unknown_logger_is_reported(store: SessionStore, tmp_path: Path) -> None:
    root = tmp_path / "logs"
    for i, version in enumerate(("0.4.0", "9.0.0", "0.2.5", 7)):
        start = rec(0, "2026-12-03 21:28:48.0", "session_start", version=version, game=version)
        write_sitting(root, f"2026120321284{i}", [start, rec(1, "2026-12-03 21:30:00.0", "cast")])
    c, _ = make(tmp_path, campaign=store.snapshots, chronicle_root=lambda: root)
    sid = store.create(number=4, played_on="2026-12-03")["session_id"]
    got = c.post(f"/c/sessions/{sid}/chronicle", json={}, headers=AUTH).json()
    expected = ["known", "newer", "unknown", "unknown"]
    assert [lg["version_status"] for lg in got["logs"]] == expected
    assert [lg["version_status"] for lg in got["available"]] == expected
    assert [lg["game"] for lg in got["logs"]] == ["0.4.0", "9.0.0", "0.2.5", None]


def test_unknown_logger_in_the_cli(saves: Path, tmp_path: Path) -> None:
    root = tmp_path / "logs"
    for i, version in enumerate(("0.4.0", "9.0.0", None)):
        write_sitting(root, f"2026120321284{i}", [
            rec(0, "2026-12-03 21:28:48.0", "session_start", version=version),
            rec(1, "2026-12-03 21:30:00.0", "cast"),
        ])  # fmt: skip
    run("setup", "--ui-language", "en")
    run("campaign", str(tmp_path / "Onore"))
    snaps = SnapshotStore.open(tmp_path / "Onore")
    sid = SessionStore.open(snaps).create(number=4, played_on="2026-12-03")["session_id"]
    _, out, _ = run("session", "chronicle", sid, "--folder", str(root), "--list")
    assert out.count("newer than this app knows (0.4.0)") == 1
    assert out.count("does not know (version ?)") == 1


@pytest.mark.private
def test_real_sittings(private_fixtures: Path, store: SessionStore, tmp_path: Path) -> None:
    """The real logs: known versions, only documented kinds with the documented fields, whole
    numbering, and an import that keeps every line."""
    folders = sorted(p for p in private_fixtures.rglob("*") if p.is_dir()
                     and C.SITTING.match(p.name))  # fmt: skip
    if not folders:
        pytest.skip("no Chronicle log under BG3C_PRIVATE_FIXTURES")
    extra = {"spell": {"pos"}, "hit": {"via"}, "kill": {"via"}}
    for i, folder in enumerate(folders):
        rows = C.read_lines(folder)
        sit = C.describe(folder, rows)
        assert C.version_status(sit.version) == "known"
        assert [r["n"] for r, _ in rows] == list(range(len(rows)))  # nothing lost or broken
        shapes: dict[str, set[str]] = {}
        for r in sitting_of(sit.version or ""):
            shapes.setdefault(r["k"], set()).update(r)
        for r, _ in rows:
            assert r["k"] in shapes, r["k"]
            assert set(r) <= shapes[r["k"]] | extra.get(r["k"], set()), r["k"]
        assert not {r["k"] for r, _ in rows} & {"error", "downed"}
        sid = store.create(number=50 + i, played_on=f"2030-01-{i + 1:02d}")["session_id"]
        assert C.import_logs(store, sid, folder.parent, [folder.name]) == [folder.name]
        evs = C.events(store, sid)
        assert len(evs) == len(rows)
        index = events.from_log(evs, sid)
        fights = sum(r["k"] == "combat_start" for r, _ in rows)
        assert len(C.summary(evs)["combats"]) == fights
        assert sum(e["kind"] == "combat" for e in index) == fights
        json.dumps(index)

"""Chronicle logs of a session (M3-08): reading the logger's folders, matching sittings to
sessions, importing, normalizing, the summary; API and CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import events
from bg3chronicles.campaign import config as cc
from bg3chronicles.schemas import CHRONICLE_SCHEMA_VERSION
from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import chronicle as C
from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_api import AUTH, make
from tests.unit.test_sessions import add_snapshot

ANNIE_GAME = "1ac052fd-23c4-aea3-a72f-d30a2ebed787"  # the game's GUID of a custom character
ANNIE = "0c44cf75-a73c-4165-b57e-8a4af925214e"  # her template in campaign.toml
SHART = "3ed74f06-3c60-42dc-83f6-f034cb47c679"  # an origin character: GUID = template


def rec(n: int, clock: str, k: str, **data: Any) -> dict[str, Any]:
    return {"k": k, "n": n, "clock": clock, "t": 0, "ms": n * 1000, **data}


def who(gid: str, name: str, party: bool | None = True) -> dict[str, Any]:
    return {"id": gid, "name": name, "party": party}


EVENING = [
    rec(0, "2026-12-03 21:28:48.9770000", "session_start", version="0.2.0",
        session="20261203212848"),
    rec(1, "2026-12-03 21:30:00.0000000", "combat_start", combat="c1"),
    rec(2, "2026-12-03 21:30:05.0000000", "round", combat="c1", round=1),
    rec(3, "2026-12-03 21:30:10.1230000", "hit", by=who(ANNIE_GAME, "Annie"),
        target=who("ffff0000-0000-0000-0000-000000000001", "Goblin", None), dmg=7),
    rec(4, "2026-12-03 21:30:12.0000000", "hit", by=who("ffff0000-0000-0000-0000-000000000001",
        "Goblin", None), target=who(SHART, "Shadowheart"), dmg=3),
    rec(5, "2026-12-03 21:30:13.0000000", "miss", by=who(SHART, "Shadowheart")),
    rec(6, "2026-12-03 21:30:14.0000000", "kill", by=who(ANNIE_GAME, "Annie"),
        target=who("ffff0000-0000-0000-0000-000000000001", "Goblin", None)),
    rec(7, "2026-12-03 21:30:15.0000000", "status", status="DOWNED",
        who=who(SHART, "Shadowheart")),
    rec(8, "2026-12-03 21:30:20.0000000", "combat_end", combat="c1"),
    rec(9, "2026-12-03 21:31:00.0000000", "resurrected", who=who(SHART, "Shadowheart")),
    rec(10, "2026-12-03 21:32:00.0000000", "level_up", who=who(ANNIE_GAME, "Annie")),
    rec(11, "2026-12-03 21:32:01.0000000", "level_up",
        who=who("ffff0000-0000-0000-0000-000000000002", "Gremishka", None)),
    rec(12, "2026-12-03 21:33:00.0000000", "approval", companion=who(SHART, "Shadowheart"),
        toward=who(ANNIE_GAME, "Annie"), value=2),
    rec(13, "2026-12-03 21:34:00.0000000", "gold", who=who(ANNIE_GAME, "Annie"), delta=50),
    rec(14, "2026-12-03 21:35:00.0000000", "crime", victim=who("ffff0000-0000-0000-0000-00000000"
        "0003", "Guard", None), criminals=[who(ANNIE_GAME, "Annie")]),
    rec(15, "2026-12-03 23:58:00.5000000", "game_state", to="Save"),
    rec(16, "2026-12-03 23:58:05.0000000", "game_state", to="Running"),
    rec(17, "2026-12-03 23:59:00.0000000", "died", who=who(SHART, "Shadowheart")),
]  # fmt: skip


def write_sitting(root: Path, name: str, records: list[dict[str, Any]]) -> Path:
    """Two parts, with a broken line, an empty line and a line written twice."""
    folder = root / name
    folder.mkdir(parents=True)
    half = len(records) // 2
    lines = [json.dumps(r) for r in records]
    (folder / "part-0000.jsonl").write_text("\n".join(lines[:half]) + "\n{broken\n\n", "utf-8")
    (folder / "part-0001.jsonl").write_text("\n".join(lines[half - 1 :]) + "\n", "utf-8")
    return folder


@pytest.fixture
def logs(tmp_path: Path) -> Path:
    root = tmp_path / "chronicle"
    write_sitting(root, "20261203212848", EVENING)
    write_sitting(root, "20261210210835", [
        rec(0, "2026-12-10 21:08:35.7000698", "session_start", version="0.2.0"),
        rec(1, "2026-12-10 23:49:30.0664541", "game_state", to="Running"),
    ])  # fmt: skip
    write_sitting(root, "20261201203122", [rec(0, "2026-12-01 20:31:22.2180000", "session_start",
                                               version="0.1.0")])  # fmt: skip
    (root / "not-a-sitting").mkdir()
    (root / "20261101000000").mkdir()  # empty: left out
    (root / "Chronicle.lua").write_text("--", "utf-8")
    return root


@pytest.fixture
def store(tmp_path: Path) -> SessionStore:
    snaps = SnapshotStore.open(tmp_path / "campaign")
    add_snapshot(snaps, "s03", "2026-11-27T22:41:00Z", game_time=20)
    add_snapshot(snaps, "s04", "2026-12-03T23:58:03Z", game_time=30)
    add_snapshot(snaps, "s05", "2026-12-10T23:49:28Z", game_time=40)
    people = [cc.Character(ANNIE, "Annie", "player", "Calcalaida"),
              cc.Character(SHART, "Shadowheart", "companion")]  # fmt: skip
    cfg = cc.CampaignConfig(
        name="Onore", players=[cc.Player("Calcalaida", "calc")], characters=people
    )
    cc.save(cfg, snaps.root)
    return SessionStore.open(snaps)


def test_default_root_and_time() -> None:
    root = C.default_root({"LOCALAPPDATA": "L:/local"})
    assert root is not None and root.parts[-3:] == ("Baldur's Gate 3", "Script Extender",
                                                    "chronicle")  # fmt: skip
    assert C.default_root({}) is None
    when = C.at({"clock": "2026-12-10 23:49:25.6428430", "t": 1})
    assert when is not None and when.isoformat() == "2026-12-10T23:49:25.642843+00:00"
    fallback = C.at({"clock": "soon", "t": 1796936915})
    assert fallback is not None and fallback.hour == 21
    assert C.at({"t": True}) is None and C.at({}) is None


def test_scan(logs: Path) -> None:
    found = C.scan(logs)
    assert [s.name for s in found] == ["20261201203122", "20261203212848", "20261210210835"]
    s = found[1]
    assert s.lines == len(EVENING) and s.version == "0.2.0"  # the double and the broken line out
    assert (s.first, s.last) == ("2026-12-03T21:28:48.977Z", "2026-12-03T23:59:00.000Z")
    assert s.saves == ["2026-12-03T23:58:00.500Z"]
    assert C.scan(logs / "missing") == [] and C.scan(None) == []


def test_owner() -> None:
    sit = C.Sitting("x", Path("x"), 3, "2026-12-03T21:28:48.977Z", "2026-12-03T23:59:00.000Z",
                    "0.2.0", [])  # fmt: skip
    near = {
        "session_id": "a",
        "played_on": "2026-12-02",
        "interval": {"start": "2026-12-04T01:00:00Z", "end": "2026-12-04T03:00:00Z"},
    }
    far = {
        "session_id": "b",
        "played_on": "2026-12-10",
        "interval": {"start": "2026-12-10T21:00:00Z", "end": "2026-12-10T23:00:00Z"},
    }
    day = {"session_id": "c", "played_on": "2026-12-03", "interval": {"start": None, "end": None}}
    assert C.owner(sit, [far, near]) == "a"  # an hour after the log: the same evening
    assert C.owner(sit, [far, day]) == "c"  # nothing near: the day of play
    assert C.owner(sit, [far]) is None
    assert C.owner(C.Sitting("y", Path("y"), 0, None, None, None, []), [day]) is None


def test_import_normalize_and_summary(store: SessionStore, logs: Path) -> None:
    sid = store.create(number=4, played_on="2026-12-03")["session_id"]
    other = store.create(number=5, played_on="2026-12-10")["session_id"]
    before = store.get(sid)["interval"]
    assert before["precision"] == "saves"
    listed = {a["log"]: a for a in C.available(store, logs)}
    evening = listed["20261203212848"]
    assert evening["proposed"] == sid and evening["session"] is None
    assert listed["20261201203122"]["proposed"] is None

    cfg = cc.load(store.root)
    assert C.import_logs(store, sid, logs, cfg=cfg) == ["20261203212848"]
    s = store.get(sid)
    assert s["interval"] == {"start": "2026-12-03T21:28:48.977Z",
                             "end": "2026-12-03T23:59:00.000Z", "precision": "exact",
                             "sources": ["log"]}  # fmt: skip
    assert s["snapshots_inside"] == ["s04"] and s["logs"][0]["sha256"]
    copy = C.copy_path(store, sid, "20261203212848").read_text("utf-8").splitlines()
    assert [json.loads(line)["n"] for line in copy] == list(range(len(EVENING)))
    assert C.import_logs(store, sid, logs, cfg=cfg) == []  # already there

    evs = C.events(store, sid)
    assert [e["n"] for e in evs] == list(range(len(EVENING)))
    hit = evs[3]
    assert hit["at"] == "2026-12-03T21:30:10.123Z" and hit["kind"] == "hit"
    assert hit["data"]["by"] == {**who(ANNIE_GAME, "Annie"), "template": ANNIE,
                                 "character": "Annie", "player": "Calcalaida"}  # fmt: skip
    assert "template" not in hit["data"]["target"]  # the goblin is nobody's
    assert evs[4]["data"]["target"]["character"] == "Shadowheart"  # by template
    assert evs[14]["data"]["criminals"][0]["player"] == "Calcalaida"
    header = json.loads(C.events_path(store, sid).read_text("utf-8").splitlines()[0])
    assert header == {"schema_version": CHRONICLE_SCHEMA_VERSION, "session_id": sid,
                      "logs": ["20261203212848"]}  # fmt: skip

    summ = C.summary(evs)
    assert summ["events"] == len(EVENING) and summ["from"] == "2026-12-03T21:28:48.977Z"
    assert summ["kills"] == {"Annie": 1} and summ["dealt"] == {"Annie": 7}
    assert summ["taken"] == {"Shadowheart": 3} and summ["misses"] == {"Shadowheart": 1}
    assert summ["downed"] == {"Shadowheart": 1} and summ["died"] == {"Shadowheart": 1}
    assert summ["resurrected"] == {"Shadowheart": 1} and summ["gold"] == {"Annie": 50}
    assert summ["levels"] == [{"at": "2026-12-03T21:32:00.000Z", "who": "Annie"}]  # no NPCs
    assert summ["approval"][0]["value"] == 2
    hit = {"at": "2026-12-03T21:30:10.123Z", "who": "Annie", "target": "Goblin", "dmg": 7,
           "type": None}  # fmt: skip
    assert summ["combats"] == [{
        "log": "20261203212848", "n": 1, "start": "2026-12-03T21:30:00.000Z",
        "end": "2026-12-03T21:30:20.000Z", "seconds": 20, "undone": False, "rounds": 1,
        "kills": 1, "killers": {"Annie": 1}, "foes": {"Goblin": 1}, "downed": ["Shadowheart"],
        "died": [], "dealt": {"Annie": 7}, "healed": {}, "strongest": hit,
    }]  # fmt: skip
    assert summ["strongest"] == hit and summ["friendly"] == {}
    assert summ["mvp"] == {"who": "Annie", "share": 1.0, "kills": 1, "dealt": 7, "healed": 0}
    assert summ["most_downed"] == {"who": ["Shadowheart"], "count": 1}
    assert C.summary([])["from"] is None

    # by name, into the other session
    with pytest.raises(C.ChronicleError) as err:
        C.import_logs(store, other, logs, ["20261203212848"])
    assert err.value.code == "chronicle_in_other_session"
    with pytest.raises(C.ChronicleError, match="chronicle_not_found"):
        C.import_logs(store, other, logs, ["20990101000000"])
    assert C.import_logs(store, other, logs, ["20261210210835"]) == ["20261210210835"]
    assert store.get(other)["interval"]["sources"] == ["log"]

    # the derived file goes stale or missing: rebuilt (without players, as the API passes none)
    C.events_path(store, sid).write_text('{"schema_version": 0}\n', "utf-8")
    assert len(C.events(store, sid)) == len(EVENING)
    C.events_path(store, sid).unlink()
    assert len(C.events(store, sid)) == len(EVENING)

    C.remove(store, sid, "20261203212848")
    assert store.get(sid)["logs"] == [] and store.get(sid)["interval"]["precision"] == "saves"
    assert not C.events_path(store, sid).exists() and C.events(store, sid) == []
    with pytest.raises(C.ChronicleError, match="chronicle_not_found"):
        C.remove(store, sid, "20261203212848")


def test_logger_0_3(store: SessionStore, tmp_path: Path) -> None:
    """Logger 0.3.0 (M3-16): the engine clock on the state changes and every few minutes, the end
    of the Lua state; the import keeps them, the index of the events ignores them."""
    root = tmp_path / "chronicle3"
    write_sitting(root, "20261217210000", [
        rec(0, "2026-12-17 21:00:00.0000000", "session_start", version="0.3.0"),
        rec(1, "2026-12-17 21:00:00.0330000", "game_clock", engine=10.0, ticks=300, state=None),
        rec(2, "2026-12-17 21:05:00.0330000", "game_clock", engine=310.0, ticks=9300,
            state="Running"),
        rec(3, "2026-12-17 21:06:00.0000000", "game_state", to="Save", engine=370.0, ticks=11100),
        rec(4, "2026-12-17 21:06:01.5000000", "game_state", to="Running", engine=371.5),
        rec(5, "2026-12-17 21:07:00.0000000", "shutdown", state="Running", engine=430.0),
    ])  # fmt: skip
    (sit,) = C.scan(root)
    assert sit.version == "0.3.0" and sit.version in C.KNOWN_VERSIONS
    assert sit.saves == ["2026-12-17T21:06:00.000Z"] and sit.last == "2026-12-17T21:07:00.000Z"
    sid = store.create(number=6, played_on="2026-12-17")["session_id"]
    assert C.import_logs(store, sid, root) == ["20261217210000"]
    evs = C.events(store, sid)
    assert [e["kind"] for e in evs][-1] == "shutdown" and evs[3]["data"]["engine"] == 370.0
    assert events.from_log(evs, sid) == []  # nothing for the timeline


def test_logger_copies() -> None:
    """The two copies of the logger are the same and log a version the app knows."""
    base = Path(__file__).parents[2] / "legacy" / "BG3Chronicle"
    lua = (base / "Chronicle.lua").read_bytes()
    assert lua == (base / "Mods/BG3Chronicle/ScriptExtender/Lua/Chronicle.lua").read_bytes()
    assert f'C.version = "{C.KNOWN_VERSIONS[-1]}"'.encode() in lua


def test_recording_and_log_together(store: SessionStore, logs: Path) -> None:
    sid = store.create(number=4, played_on="2026-12-03")["session_id"]
    store.set_stage(sid, "recording", {"start_time": "2026-12-03T21:25:07.542Z",
                                       "duration_s": 3600})  # fmt: skip
    C.import_logs(store, sid, logs)
    iv = store.get(sid)["interval"]
    assert iv["start"] == "2026-12-03T21:25:07.542Z" and iv["end"] == "2026-12-03T23:59:00.000Z"
    assert iv["sources"] == ["recording", "log"]


# ----------------------------------------------------------------------------- API


def test_api(store: SessionStore, logs: Path, tmp_path: Path) -> None:
    c, _ = make(tmp_path, campaign=store.snapshots, chronicle_root=lambda: logs)
    sid = c.post("/c/sessions", json={"number": 4, "played_on": "2026-12-03"},
                 headers=AUTH).json()["session_id"]  # fmt: skip
    url = f"/c/sessions/{sid}/chronicle"
    got = c.get(url, headers=AUTH).json()
    assert got["logs"] == [] and got["summary"]["events"] == 0 and got["folder"] == str(logs)
    assert [a["proposed"] for a in got["available"]] == [None, sid, None]
    got = c.post(url, json={}, headers=AUTH).json()
    assert [entry["log"] for entry in got["logs"]] == ["20261203212848"]
    assert got["summary"]["kills"] == {"Annie": 1} and got["summary"]["from"]
    assert got["available"][1]["session"] == sid
    assert c.get(f"/c/sessions/{sid}", headers=AUTH).json()["interval"]["sources"] == ["log"]
    r = c.delete(f"{url}/nope", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "chronicle_not_found"
    assert c.delete(f"{url}/20261203212848", headers=AUTH).json()["logs"] == []
    assert c.get("/c/sessions/nope/chronicle", headers=AUTH).status_code == 404
    other = c.post("/c/sessions", json={"number": 5, "played_on": "2026-12-10"},
                   headers=AUTH).json()["session_id"]  # fmt: skip
    c.post(url, json={"logs": ["20261203212848"]}, headers=AUTH)
    r = c.post(f"/c/sessions/{other}/chronicle", json={"logs": ["20261203212848"]},
               headers=AUTH)  # fmt: skip
    assert r.status_code == 409 and r.json()["error"]["params"]["session"] == sid
    # a broken campaign.toml: imported all the same, without players
    (store.root / "campaign.toml").write_text("schema_version = [", "utf-8")
    assert c.post(f"/c/sessions/{other}/chronicle", json={"logs": None},
                  headers=AUTH).status_code == 200  # fmt: skip
    nowhere, _ = make(tmp_path, campaign=store.snapshots, chronicle_root=lambda: None)
    assert nowhere.get(url, headers=AUTH).json()["folder"] is None


# ----------------------------------------------------------------------------- CLI


@pytest.mark.usefixtures("saves")
def test_cli(logs: Path, tmp_path: Path) -> None:
    from tests.unit.test_cli import run

    run("setup", "--ui-language", "en")
    camp = tmp_path / "Onore"
    run("campaign", str(camp))
    snaps = SnapshotStore.open(camp)
    add_snapshot(snaps, "s04", "2026-12-03T23:58:03Z", game_time=30)
    sid = SessionStore.open(snaps).create(number=4, played_on="2026-12-03")["session_id"]
    code, out, _ = run("session", "chronicle", sid, "--folder", str(logs), "--list")
    assert code == 0 and "20261203212848" in out and "belongs to this session" in out
    assert "no session" in out
    code, out, _ = run("session", "chronicle", sid, "--folder", str(logs))
    assert code == 0 and out.startswith(f"Imported 1 Chronicle logs into {sid}.")
    assert "in this session" in out
    assert run("session", "show", sid)[1].splitlines()[2].endswith("(from the Chronicle log)")
    other = SessionStore.open(snaps).create(number=5, played_on="2026-12-10")["session_id"]
    code, out, _ = run("session", "chronicle", other, "--folder", str(logs), "--list")
    assert f"in session {sid}" in out
    code, _, err = run("session", "chronicle", other, "--folder", str(logs), "--log",
                       "20261203212848")  # fmt: skip
    assert code == 1 and "already in session" in err
    (camp / "campaign.toml").write_text("schema_version = [", "utf-8")
    assert run("session", "chronicle", other, "--folder", str(logs), "--log",
               "20261210210835")[0] == 0  # fmt: skip
    code, out, _ = run("session", "chronicle", sid, "--folder", str(tmp_path / "none"), "--list")
    assert "No Chronicle log in" in out


from tests.unit.test_cli import saves as saves  # noqa: E402  the fixture

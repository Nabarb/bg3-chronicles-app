"""The MCP server (M4-13, ADR-020): both switches, what a client reads, the delivery of a draft,
and that nothing else is written."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from bg3chronicles import config, facts, mcp_server, mcp_tools
from bg3chronicles.config import Config
from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import highlights as H
from bg3chronicles.write import drafts, journal, styles
from tests.unit.test_api import AUTH, make
from tests.unit.test_cli import run
from tests.unit.test_events import store as store  # three saves and two logs
from tests.unit.test_journal import campaign, session


def files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class Desk:
    """A client's questions, with the settings in a file as in the app."""

    def __init__(self, folder: Path, root: Path | None) -> None:
        self.path = folder / "cfg" / "config.toml"
        self.cfg = Config(ai_enabled=True, mcp_enabled=True, ui_language="en")
        if root:
            self.cfg.remember_campaign(str(root)).name = "Honour run"
        self.save()

    def save(self, **changes: Any) -> None:
        for key, value in changes.items():
            setattr(self.cfg, key, value)
        config.save(self.cfg, self.path)

    def ask(self, name: str, **args: Any) -> Any:
        return mcp_tools.call(self.path, None, name, args)

    def refused(self, name: str, **args: Any) -> str:
        with pytest.raises(facts.FactsError) as err:
            self.ask(name, **args)
        told = mcp_tools.refusal(self.path, err.value)
        assert told["message"] != f"cli_error_{told['error']}" and "{" not in told["message"]
        return str(told["error"])


@pytest.fixture
def played(tmp_path: Path) -> tuple[Desk, SessionStore, str]:
    sessions, sid = session(tmp_path)
    campaign(sessions.root)
    return Desk(tmp_path, sessions.root), sessions, sid


# --------------------------------------------------------------------------- the switches


def test_both_switches(played: tuple[Desk, SessionStore, str]) -> None:
    desk, _, _ = played
    assert desk.ask("campaigns")["campaigns"]
    desk.save(mcp_enabled=False)  # the server is already running: it reads them again
    assert {desk.refused(name) for name in mcp_tools.TOOLS} == {"mcp_off"}
    desk.save(mcp_enabled=True, ai_enabled=False)
    assert {desk.refused(name) for name in mcp_tools.TOOLS} == {"mcp_ai_off"}
    desk.path.unlink()
    assert desk.refused("campaigns") == "mcp_ai_off"  # no settings: off
    assert Config().mcp_enabled is False


def test_settings_api(tmp_path: Path, played: tuple[Desk, SessionStore, str]) -> None:
    c, ctx = make(tmp_path, config_path=tmp_path / "gui" / "c.toml")

    def put(**body: Any) -> Any:
        return c.put("/api/setup/config", json=body, headers=AUTH)

    assert c.get("/api/setup/status", headers=AUTH).json()["mcp_enabled"] is False
    r = put(mcp_enabled=True)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ai_disabled"
    assert put(ai_enabled=True, mcp_enabled=True).json()["mcp_enabled"] is True
    assert config.load(ctx.config_path or Path()).mcp_enabled is True
    assert put(mcp_enabled=None).json()["mcp_enabled"] is False
    how = c.get("/api/setup/mcp", headers=AUTH).json()
    entry = json.loads(how["config"])["mcpServers"]["bg3-chronicles"]
    assert entry == {"command": how["command"], "args": how["args"]} and how["args"][-1] == "mcp"
    assert how["claude_code"].startswith("claude mcp add --scope user bg3-chronicles -- ")


def test_command(monkeypatch: pytest.MonkeyPatch) -> None:
    assert mcp_server.command() == [sys.executable, "-m", "bg3chronicles.cli", "mcp"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert mcp_server.command() == [sys.executable, "mcp"]


def test_cli_switch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    path = config.default_path()
    config.save(Config(ui_language="en"), path)
    assert "AI features are off" in run("mcp", "on")[2]
    config.save(Config(ui_language="en", ai_enabled=True), path)
    assert "bg3c mcp on" in run("mcp", "status")[1]
    code, out, _ = run("mcp", "on")
    assert code == 0 and "goes to the company behind its model" in out and "cli mcp" in out
    assert config.load(path).mcp_enabled
    assert run("mcp", "off")[0] == 0 and not config.load(path).mcp_enabled
    started: list[Any] = []
    monkeypatch.setattr(mcp_server, "run", lambda *a: started.append(a) or 0)
    for extra in ((), ("--campaign", str(tmp_path))):
        with pytest.raises(SystemExit) as end:
            run("mcp", *extra)
        assert end.value.code == 0
    assert started == [(path, None), (path, tmp_path)]


# --------------------------------------------------------------------------- reading


def test_which_campaign(tmp_path: Path, played: tuple[Desk, SessionStore, str]) -> None:
    desk, store, sid = played
    (found,) = desk.ask("campaigns")["campaigns"]
    assert found["name"] == "Honour run" and found["open"] and not found["missing"]
    assert str(tmp_path) not in json.dumps(found)  # no path of this PC
    for key in (None, "", "Honour run", "honour RUN", found["id"]):
        assert desk.ask("sessions", campaign=key)["campaign"] == "Honour run"
    assert desk.refused("sessions", campaign="Other") == "mcp_no_such_campaign"
    desk.cfg.add_campaign(str(tmp_path / "gone")).name = "Gone"
    desk.save()
    assert desk.refused("party", campaign="Gone") == "mcp_campaign_missing"
    desk.save(campaign=None)
    assert desk.refused("sessions") == "mcp_no_campaign"

    # started for one campaign: only that one, whatever the library says
    def one(name: str, **args: Any) -> Any:
        return mcp_tools.call(desk.path, store.root, name, args)

    assert one("campaigns") == {"campaigns": [{"id": None, "name": "Honour run", "open": True}]}
    assert one("sessions")["sessions"][0]["session_id"] == sid
    with pytest.raises(facts.FactsError, match="mcp_one_campaign"):
        one("sessions", campaign="Honour run")


def test_the_question_of_the_card(tmp_path: Path, store: SessionStore) -> None:
    """Who has the most approval with Shadowheart, and since when: with the source."""
    desk = Desk(tmp_path, store.root)
    (found,) = desk.ask("approval", companion="shadowheart")["approval"]
    assert found["highest"]["who"] == ["Annie"] and found["highest"]["since"]["at"]
    assert found["highest"]["sources"]
    assert desk.refused("approval", companion="Nobody") == "facts_no_name"
    assert desk.refused("approval", colour="red") == "facts_bad_argument"
    assert desk.refused("nothing") == "facts_no_tool"


def test_compare(tmp_path: Path, store: SessionStore) -> None:
    desk = Desk(tmp_path, store.root)
    got = desk.ask("compare", before="s03", after="s04")
    kinds = {c["kind"] for c in got["changes"]}
    assert {"quest_new", "quest_completed", "party_joined", "approval", "death"} <= kinds
    assert (got["before"]["snapshot"], got["after"]["snapshot"]) == ("s03", "s04")
    assert all(c["sources"][0]["diff"] == ["s03", "s04"] and c["sources"][0]["path"]
               for c in got["changes"])  # fmt: skip
    assert not any({"id", "file", "path"} & set(c) for c in got["changes"])
    assert desk.ask("compare", before="s04", after="s03") == got  # in time order anyway
    assert desk.ask("compare", session=4)["after"]["snapshot"] == "s04"
    assert desk.ask("compare", before="s04")["after"]["snapshot"] == "s05"  # up to now
    assert desk.refused("compare") == "mcp_compare_what"
    (store.snapshots.path("s04") / "state.json").unlink()
    with pytest.raises(facts.FactsError) as err:
        mcp_tools._states(store, "s04")
    assert err.value.code == "snapshot_not_extracted"


def test_transcript(
    played: tuple[Desk, SessionStore, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    desk, _, sid = played
    whole = desk.ask("transcript", session=sid)
    rows = whole["text"].splitlines()
    assert rows[0].startswith("L0001 [0:00:00]") and whole["next"] is None
    assert any(r.startswith("~ [0:01:40] dialog: Halsin") for r in rows)
    assert whole["lines"] == desk.ask("sessions")["sessions"][0]["transcript_lines"]

    monkeypatch.setattr(mcp_tools, "PAGE_CHARS", 80)
    seen: list[str] = []
    page, pages = desk.ask("transcript", session=sid), 1
    while page["next"]:
        seen += page["text"].splitlines()
        page = desk.ask("transcript", session=sid, **page["next"])
        pages += 1
    assert seen + page["text"].splitlines() == rows and pages > 2  # nothing lost, nothing twice

    window = desk.ask("transcript", session=sid, start="0:01:00", end="0:02:00")
    assert "Halsin" in window["text"] and "L0001" not in window["text"]
    utc = desk.ask("transcript", session=sid, start="2026-12-03T21:26:07.542Z",
                   end="2026-12-03T21:27:07.542Z")  # fmt: skip
    assert utc["text"] == window["text"]
    for bad in ({"start": "soon"}, {"end": "2026-99-99T00:00:00Z"}, {"after": "L9999"}):
        assert desk.refused("transcript", session=sid, **bad) == "facts_bad_argument"
    assert desk.refused("transcript") == "mcp_session_needed"
    assert desk.refused("transcript", session="77") == "facts_no_session"


def test_without_transcript_or_saves(tmp_path: Path, store: SessionStore) -> None:
    desk = Desk(tmp_path, store.root)
    assert desk.refused("transcript", session=4) == "mcp_no_transcript"
    assert desk.refused("journal", session=4) == "mcp_no_journal"
    lonely = store.create(number=9, played_on="2027-03-01", snapshot_before=None,
                          snapshot_after=None)["session_id"]  # fmt: skip
    assert desk.refused("journal_material", session=lonely) == "journal_no_snapshot"
    assert desk.refused("compare", session=lonely) == "mcp_no_two_saves"


# --------------------------------------------------------------------------- the journal


def test_deliver(played: tuple[Desk, SessionStore, str]) -> None:
    desk, store, sid = played
    assert desk.refused("journal_material", session=4, kind="racconto") == "journal_no_chronicle"
    before = files(store.root)
    m = desk.ask("journal_material", session=4)
    assert files(store.root) == before  # reading the material writes nothing
    assert "transcript tool" in m["request"] and m["transcript_lines"] > 0
    assert "L0001 [" not in m["request"] and "F01" in m["request"]
    assert "Honour run" in m["instructions"]

    args: dict[str, Any] = {"session": sid, "kind": "cronaca", "material": m["material"]}
    note = "# S\n\n## The session\n- One. [L0001]\n- Two. [F01, L0002]\n- Three. [L9999]\n- Four."
    assert desk.refused("deliver_draft", **{**args, "material": "x"}, text=note) \
        == "mcp_material_changed"  # fmt: skip
    assert desk.refused("deliver_draft", **args, text="  ") == "review_empty"
    long = "x" * (mcp_tools.MAX_DRAFT + 1)
    assert desk.refused("deliver_draft", **args, text=long) == "mcp_draft_too_long"
    assert desk.refused("deliver_draft", **{**args, "kind": "racconto"}, text=note) \
        == "journal_no_chronicle"  # fmt: skip
    assert files(store.root) == before  # a refusal writes nothing

    done = desk.ask("deliver_draft", **args, text=note)
    check = done["check"]
    assert (check["claims"], check["sourced"], check["percent"]) == (4, 2, 50.0)
    assert check["unknown_refs"] == ["L9999"] and check["target"] == 90.0
    assert [c["text"] for c in check["without_source"]] == ["Three. [L9999]", "Four."]
    entry = drafts.latest(store, sid, "cronaca") or {}
    assert entry["provider"] == "mcp" and entry["sources"]["percent"] == 50.0
    assert journal.report(store, sid, entry["file"]).sourced == 2  # as the review shows it
    again = desk.ask("deliver_draft", **args, text=note + " [L0003]")
    assert again["saved"]["version"] == 2 and again["check"]["sourced"] == 3
    assert drafts.read(store, sid, "cronaca.v001.md").strip() == note

    # only drafts, the session's own file and the indexes changed
    after = files(store.root)
    changed = {k.replace("\\", "/") for k in after if after[k] != before.get(k)}
    own = {f"sessions/{sid}/session.json", "sessions/index.json", "sessions/.lock"}
    assert all(k.startswith(f"sessions/{sid}/drafts/") for k in changed - own)
    assert before.keys() <= after.keys()

    # then the chapter, from the chronicle
    m2 = desk.ask("journal_material", session=4, kind="racconto")
    assert "Three. [L9999]" in m2["request"]
    chapter = desk.ask("deliver_draft", session=sid, kind="racconto", material=m2["material"],
                       text="# Chapter\n\nOnce.")  # fmt: skip
    assert "check" not in chapter and chapter["saved"]["kind"] == "racconto"


def test_read_journal(played: tuple[Desk, SessionStore, str]) -> None:
    desk, store, sid = played
    m = desk.ask("journal_material", session=4)["material"]
    for text in ("# One [L0001]", "# Two [L0001]"):
        desk.ask("deliver_draft", session=4, kind="cronaca", material=m, text=text)
    H.add(store, sid, title="Fall", tag="fail", text="Down.", at="2026-12-03T21:26:00.000Z")
    got = desk.ask("journal", session=4)
    assert got["text"].strip() == "# Two [L0001]" and got["versions"] == [1, 2]
    assert got["highlights"][0]["title"] == "Fall"
    assert desk.ask("journal", session=4, version=1)["text"].strip() == "# One [L0001]"
    assert desk.refused("journal", session=4, version=3) == "mcp_no_journal"
    assert desk.refused("journal", session=4, kind="poem") == "facts_bad_argument"
    drafts.folder(store, sid).joinpath("cronaca.v002.md").unlink()
    assert desk.refused("journal", session=4) == "mcp_no_journal"


def test_unreadable_files(played: tuple[Desk, SessionStore, str], tmp_path: Path) -> None:
    desk, store, _ = played
    styles_file = store.root / styles.FILE
    styles_file.parent.mkdir(exist_ok=True)
    styles_file.write_text("{", "utf-8")
    assert desk.refused("journal_material", session=4) == "styles_unreadable"
    (store.root / "campaign.toml").write_text("[", "utf-8")
    with pytest.raises(facts.FactsError) as err:
        desk.ask("sessions")
    told = mcp_tools.refusal(desk.path, err.value)
    assert "campaign.toml" in told["message"] and str(tmp_path) not in told["message"]


def test_an_import_under_way_is_left_alone(played: tuple[Desk, SessionStore, str]) -> None:
    """The app may be importing a save: opening the campaign as the app does would clear it."""
    desk, store, _ = played
    working = store.snapshots.dir / ".importing-abc"
    working.mkdir()
    (working / "HonourMode.lsv").write_bytes(b"x")
    for name in ("sessions", "party", "quests"):
        desk.ask(name)
    assert (working / "HonourMode.lsv").exists()


# --------------------------------------------------------------------------- the server


def test_server(played: tuple[Desk, SessionStore, str], monkeypatch: pytest.MonkeyPatch) -> None:
    desk, _, sid = played
    settings = desk.path.read_bytes()

    async def talk() -> None:
        async with Client(mcp_server.build(desk.path)) as c:
            tools = {tool.name: tool for tool in (await c.list_tools()).tools}
            assert set(tools) == set(mcp_tools.TOOLS) and set(facts.TOOLS) < set(tools)
            writes = [n for n, x in tools.items()
                      if x.annotations and not x.annotations.read_only_hint]  # fmt: skip
            assert writes == ["deliver_draft"]
            assert "campaign" in tools["party"].input_schema["properties"]
            assert tools["transcript"].input_schema["required"] == ["session"]

            async def ask(name: str, **args: Any) -> tuple[Any, bool]:
                r = await c.call_tool(name, args)
                return json.loads(r.content[0].text), bool(r.is_error)  # type: ignore[union-attr]

            found, failed = await ask("sessions")
            assert not failed and found["sessions"][0]["session_id"] == sid
            for error, code in (
                (PermissionError(13, "no", "C:\\Users\\me\\x"), "mcp_unreadable"),
                (mcp_server.SessionError("session_not_found", id="x"), "session_not_found"),
            ):
                with monkeypatch.context() as patch:

                    def broken(*a: Any, error: Exception = error) -> Any:
                        raise error

                    patch.setattr(mcp_tools, "call", broken)
                    found, failed = await ask("party")
                assert failed and found["error"] == code and "Users" not in found["message"]
            desk.save(mcp_enabled=False)
            found, failed = await ask("sessions")
            assert failed and found["error"] == "mcp_off" and "Settings" in found["message"]

    asyncio.run(talk())
    desk.save(mcp_enabled=True)
    assert desk.path.read_bytes() == settings


def test_over_stdio(played: tuple[Desk, SessionStore, str], tmp_path: Path) -> None:
    """The real program, started as a client starts it."""
    desk, _, _ = played
    appdata = tmp_path / "appdata"
    config.save(desk.cfg, appdata / "BG3Chronicles" / config.FILENAME)
    program, *args = mcp_server.command()

    async def talk() -> Any:
        server = StdioServerParameters(command=program, args=args, env={"APPDATA": str(appdata)})
        async with Client(server) as c:
            return await c.call_tool("campaigns", {})

    r = asyncio.run(asyncio.wait_for(talk(), 60))
    assert not r.is_error and "Honour run" in r.content[0].text


def test_no_streams(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def closed(fd: int) -> Any:
        raise OSError

    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdin", None)
        patch.setattr(mcp_server.os, "fstat", closed)
        code = mcp_server.run(tmp_path / "c.toml")
    assert code == 2


def test_streams_of_a_windowed_program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server, "_stream", lambda fd, mode: (fd, mode))
    monkeypatch.setattr(sys, "stdin", None)
    monkeypatch.setattr(sys, "stdout", None)
    ready = mcp_server.ensure_streams()
    streams = (sys.stdin, sys.stdout)
    monkeypatch.undo()
    assert ready and streams == ((0, "r"), (1, "w"))

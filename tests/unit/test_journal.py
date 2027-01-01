"""Writing the journal (M2-09): material with ids, templates, plan and blocks, drafts, prompt
package; the language model is a fake that records what it is sent."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles.jobs import CancelToken
from bg3chronicles.schemas import STATE_TEXT_SCHEMA_VERSION
from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import transcript as T
from bg3chronicles.transcribe.engine import Options
from bg3chronicles.write import drafts, journal, material, package, pricing
from bg3chronicles.write.llm import Check, Prompt, Reply
from tests.synth.transcriber import FakeTranscriber
from tests.unit import test_timeline as TT

# the template set of TEMPLATE_VERSION: change both when a template changes
TEMPLATE_HASH = "7884c0ef8a749b1dcd0c6c4896c64332769844e48606132c5bd2b78a5fd74d48"

BEFORE: dict[str, Any] = {
    "game_time_s": 1000,
    "quests": {"Q_Egg": {"steps": ["s1"], "category": "Active"}},
    "quest_titles": {"Q_Egg": "Steal an Egg", "Q_New": "Find the Relic"},
    "ecs": {
        "party": [{"name": "Nab", "template": "t-nab", "level": 6,
                   "classes": [{"cls": "Barbarian", "level": 6}]}],
        "approval": [{"companion": "Shadowheart", "internal": "S", "towards": {"Nab": 10}}],
        "days_passed": 3,
        "camp_supplies": 40,
        "dead_globals": [],
    },
    "party": [{"name": "Nab", "cls": "Barbarian", "level": 6}],
    "inventory": {"o1": ["OBJ_Rock"]},
    "waypoints": [],
    "dialogs": [TT.DIALOGS[0], TT.DIALOGS[2]],  # "Unnamed" is not new in "after"
}  # fmt: skip


def after_state() -> dict[str, Any]:
    state = json.loads(json.dumps(BEFORE))
    dialogs = [d for d in TT.DIALOGS if isinstance(d, dict)]
    state.update(game_time_s=2000, game_day=4, dialogs=dialogs, waypoints=["WP_Creche"])
    state["quests"] = {
        "Q_Egg": {"steps": ["s1", "s2"], "category": "CompletedQuests"},
        "Q_New": {"steps": ["n1"], "category": "Active"},
        "HIDDEN_Book": {"steps": ["h"], "category": "Active"},
    }
    ecs = state["ecs"]
    ecs["party"] = [
        {"name": "Nab", "template": "t-nab", "level": 7,
         "classes": [{"cls": "Barbarian", "level": 7, "sub": "Berserker"}]},
        {"name": "Shadowheart", "template": "t-sh", "level": 7,
         "classes": [{"cls": "Cleric", "level": 7}]},
    ]  # fmt: skip
    ecs["approval"][0]["towards"] = {"Nab": 15}
    ecs.update(days_passed=4, camp_supplies=30, dead_globals=[{"name": "Gnome", "internal": "G"}])
    state["party"] = [{"name": "Nab", "cls": "Barbarian", "level": 7},
                      {"name": "Shadowheart", "cls": "Cleric", "level": 7}]  # fmt: skip
    state["inventory"] = {"o1": ["OBJ_Rock", "WPN_Sword", "WPN_Sword", "ARM_Nameless"]}
    return state


TEXT = {
    "schema_version": STATE_TEXT_SCHEMA_VERSION,
    "quests": {"Q_New": {"steps": [{"id": "n1", "text": "Someone hid the relic."}]}},
    "items": {"WPN_Sword": "Sword of Justice"},
}


class FakeBackend:
    provider = "anthropic"
    model = "claude-opus-5-5"

    def __init__(self) -> None:
        self.prompts: list[Prompt] = []

    def write(self, prompt: Prompt, on_text: Any, token: CancelToken) -> Reply:
        self.prompts.append(prompt)
        text = f"# Reply {len(self.prompts)}\n[L0001]"
        on_text(text[:5])
        on_text(text[5:])
        token.check()
        return Reply(text, self.model, 1_000, 200, truncated=len(self.prompts) == 3, seconds=1.5)

    def check(self) -> Check:
        return Check(self.model)


def campaign(root: Path) -> campaign_cfg.CampaignConfig:
    cfg = campaign_cfg.CampaignConfig(
        name="Honour run",
        players=[campaign_cfg.Player("nabarb", "nabarb#0"), campaign_cfg.Player("Calca", "")],
        characters=[
            campaign_cfg.Character("t-nab", "Nab", "player", "nabarb"),
            campaign_cfg.Character("t-var", "Varanna", "hireling", "nabarb"),
            campaign_cfg.Character("t-sh", "Shadowheart", "companion", None),
        ],
    )
    return campaign_cfg.save(cfg, root)


def session(tmp_path: Path, *, transcript: bool = True) -> tuple[SessionStore, str]:
    store, sid = TT.session(tmp_path)
    for snap, state in (("s03", BEFORE), ("s04", after_state())):
        folder = store.snapshots.path(snap)
        (folder / "state.json").write_text(json.dumps(state), "utf-8")
        (folder / "state_text.json").write_text(json.dumps(TEXT), "utf-8")
    if transcript:
        T.transcribe_session(store, sid, FakeTranscriber(), Options(model="small"))
    return store, sid


# --------------------------------------------------------------------------- material


def test_material(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    cfg = campaign(store.root)
    m = material.build(store, sid, cfg)
    assert m.session == {"campaign": "Honour run", "number": 4, "label": None,
                         "played_on": store.get(sid)["played_on"],
                         "duration_s": store.get(sid)["recording"]["duration_s"]}  # fmt: skip
    assert m.state["place"] == "Camp" and m.state["game_day"] == 4 and m.state["honour"]
    assert m.state["party"][0] == {"name": "Nab", "level": 7, "classes": "Barbarian 7 (Berserker)"}
    by_kind = {f["kind"]: f for f in m.facts}
    assert [f["id"] for f in m.facts] == [f"F{i:02d}" for i in range(1, len(m.facts) + 1)]
    assert set(by_kind) == {"quest_new", "quest_update", "quest_completed", "party_joined",
                            "level_up", "approval", "item_gained", "days_passed",
                            "camp_supplies", "waypoint", "dialog"}  # fmt: skip
    assert by_kind["quest_new"]["steps"] == ["Someone hid the relic."]
    assert "steps" not in by_kind["quest_update"]  # a step without text
    assert not any("HIDDEN" in json.dumps(f) for f in m.facts)
    assert by_kind["item_gained"] == {"id": by_kind["item_gained"]["id"], "kind": "item_gained",
                                      "item": "Sword of Justice", "count": 2, "owner": "o1",
                                      "path": "/inventory/o1/1"}  # fmt: skip
    assert by_kind["approval"]["delta"] == 5
    # the save calls the gnome dead, nobody saw it (M4-16)
    assert m.sources["deaths_unconfirmed"] == ["Gnome"]
    assert "Gnome" not in m.facts_json()
    halsin = next(f for f in m.facts if f.get("speaker") == "Halsin")
    assert halsin["rolls"] == [{"who": "Nab", "skill": "Persuasion", "success": True}]
    assert m.table == [
        {"player": "nabarb", "characters": ["Nab"], "guides": ["Varanna"]},
        {"player": "Calca", "characters": [], "guides": []},
        {"player": None, "characters": [], "guides": ["Shadowheart"]},
    ]

    text = m.transcript_text()
    first = text.splitlines()[0]
    assert first == "L0001 [0:00:00] nabarb#0: 1-nabarb 0"  # tracks not assigned yet
    assert f"~ [0:01:40] dialog: Halsin, Camp [{halsin['id']}]" in text
    facts = json.loads(m.facts_json())
    assert facts["session"]["number"] == 4 and "path" not in facts["facts"][0]
    assert all("file" not in f and "t" not in f for f in facts["facts"])
    saved = m.to_json()
    assert saved["facts"][0]["path"] and saved["previous"] is False
    assert saved["sources"]["snapshot_after"] == "s04" and m.has_transcript


def test_material_speaker_with_character(tmp_path: Path) -> None:
    store, sid = session(tmp_path, transcript=False)
    from bg3chronicles.sessions import recording as R

    cfg = campaign(store.root)
    R.assign(store, sid, {1: "nabarb"}, cfg.players)
    T.transcribe_session(store, sid, FakeTranscriber(), Options(model="small"))
    m = material.build(store, sid, cfg)
    assert m.transcript_text().splitlines()[0].startswith("L0001 [0:00:00] nabarb (Nab): ")


def test_material_without_transcript_or_before(tmp_path: Path) -> None:
    store, sid = session(tmp_path, transcript=False)
    shutil.rmtree(store.snapshots.path("s03"))  # no snapshot before: no "before"
    store.snapshots.rebuild_index()
    m = material.build(store, sid, None)
    assert not m.has_transcript and m.events == [] and m.table == []
    # without "before" every quest is new
    assert {f["kind"] for f in m.facts} == {"quest_new", "quest_completed", "dialog"}
    store.update(
        sid, interval={"start": "2027-01-01T20:00:00Z", "end": "2027-01-01T21:00:00Z"}
    )  # no snapshot inside: no "after"
    with pytest.raises(journal.JournalError, match="journal_no_snapshot"):
        material.build(store, sid, None)
    store.update(sid, snapshot_after="s04")
    (store.snapshots.path("s04") / "state.json").unlink()
    with pytest.raises(journal.JournalError, match="snapshot_not_extracted"):
        material.build(store, sid, None)


def test_previous_chronicle(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    drafts.add(store, sid, "cronaca", "# Session 1", run=1)
    second = store.create(number=5, snapshot_before="s03", snapshot_after="s04")["session_id"]
    assert material.build(store, second, None).previous == "# Session 1\n"
    assert material.build(store, sid, None).previous is None


# --------------------------------------------------------------------------- templates


def test_templates_are_versioned() -> None:
    """Changing a template changes what the drafts were written with: bump TEMPLATE_VERSION
    in write/journal.py and update TEMPLATE_HASH here."""
    assert journal.TEMPLATE_VERSION == 9  # 9: passages, Volo, the chapter's frame is the app's
    assert journal.template_hash() == TEMPLATE_HASH, journal.template_hash()


@pytest.mark.parametrize("lang", journal.LANGUAGES)
def test_render(tmp_path: Path, lang: journal.Language) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, campaign(store.root))
    m.previous = "# The session before"
    names = journal.note_names(m, lang)
    played = m.session["played_on"]
    word = "Sessione" if lang == "it" else "Session"
    assert names["cronaca"] == f"{played} {word} 04 - Camp"
    p = journal.render("cronaca", lang, m, transcript=m.transcript_text())
    assert p.max_output == journal.MAX_REPLY["cronaca"]
    assert "**nabarb**" in p.system and "Varanna" in p.system and "Honour run" in p.system
    assert f"[[{names['racconto']}]]" in p.system and "\n\n\n" not in p.system
    assert "L0001 [0:00:00]" in p.user and '"facts": [' in p.user
    assert "# The session before" in p.user
    s = journal.render("cronaca", lang, m, summaries=["- the egg [L0002]"])
    assert "- the egg [L0002]" in s.user and "L0001 [0:00:00]" not in s.user
    bare = journal.render("cronaca", lang, m)
    assert "L0001" not in bare.user
    r = journal.render("racconto", lang, m, chronicle="THE CHRONICLE", transcript="T")
    assert "THE CHRONICLE" in r.user and "[[" not in r.system  # the app adds it
    assert ("Capitolo IV" if lang == "it" else "Chapter IV") in r.system
    rs = journal.render("racconto", lang, m, chronicle="C", summaries=["SUM"])
    assert "SUM" in rs.user
    b = journal.render("blocco", lang, m, transcript="L0009 x", block=(2, 3))
    assert "L0009 x" in b.user and ("2 di 3" in b.user or "2 of 3" in b.user)


def test_names_and_numbers(tmp_path: Path) -> None:
    store, sid = session(tmp_path, transcript=False)
    m = material.build(store, sid, None)
    m.state["place"] = 'Moonrise: "Towers"?'
    m.session["number"] = 14
    assert journal.note_names(m, "en")["racconto"].endswith("Chapter XIV - Moonrise Towers")
    m.state["place"] = None
    assert journal.note_names(m, "it")["cronaca"].endswith("Sessione 14")
    assert [journal.roman(n) for n in (1, 4, 9, 40, 90, 400, 1994)] == [
        "I", "IV", "IX", "XL", "XC", "CD", "MCMXCIV",
    ]  # fmt: skip


def test_language_for() -> None:
    cfg = campaign_cfg.CampaignConfig(journal_language="en")
    assert journal.language_for(cfg, "it") == "en"
    assert journal.language_for(campaign_cfg.CampaignConfig(), "en") == "en"
    assert journal.language_for(None, None) == "it"


# --------------------------------------------------------------------------- plan


def test_plan(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, None)
    p = journal.plan(m, "anthropic", "claude-opus-5-5", "it")
    assert not p.blocks and [s.step for s in p.steps] == ["cronaca", "racconto"]
    assert p.output_tokens == journal.MAX_REPLY["cronaca"] + journal.MAX_REPLY["racconto"]
    price = pricing.price("anthropic", "claude-opus-5-5")
    assert price is not None
    assert p.cost_usd == pytest.approx(
        sum(pricing.cost(price, s.input_tokens, s.output_tokens) for s in p.steps), abs=1e-4
    )
    assert p.needs_confirmation
    data = p.to_json()
    assert data["blocks"] == 0 and data["kinds"] == ["cronaca", "racconto"]
    assert data["input_tokens"] == p.input_tokens and data["prices_checked"]
    free = journal.plan(m, "ollama", "qwen3", "en", ("cronaca",))
    assert free.cost_usd == 0 and not free.needs_confirmation
    unknown = journal.plan(m, "openai", "gpt-unknown", "en")
    assert unknown.cost_usd is None and unknown.needs_confirmation
    only = journal.plan(m, "anthropic", "claude-opus-5-5", "it", ("racconto",), "C" * 100)
    assert [s.step for s in only.steps] == ["racconto"]


def test_plan_in_blocks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, None)
    m.events = m.events * 40  # a long session
    monkeypatch.setitem(journal.BUDGET, "ollama", 5_000)
    p = journal.plan(m, "ollama", "qwen3", "it")
    assert len(p.blocks) > 1
    assert [s.step for s in p.steps] == ["blocco"] * len(p.blocks) + ["cronaca", "racconto"]
    assert sum(len(b) for b in p.blocks) == len(m.events)
    # export never splits: the user's chat decides
    assert not journal.plan(m, "export", None, "it").blocks
    one = journal.split(m, 10**9)
    assert len(one) == 1 and one[0] == m.events


# --------------------------------------------------------------------------- run


def test_run(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, campaign(store.root))
    p = journal.plan(m, "anthropic", "claude-opus-5-5", "en")
    backend = FakeBackend()
    seen: list[tuple[str, str]] = []
    phases: list[tuple[str, int, int]] = []

    def on_text(step: str, text: str) -> None:
        seen.append((step, text))
        assert journal.partial(store, sid) is not None

    entries = journal.run(store, sid, m, p, backend, on_text=on_text,
                          progress=lambda *a: phases.append(a))  # fmt: skip
    assert [e["file"] for e in entries] == ["cronaca.v001.md", "racconto.v001.md"]
    chron = entries[0]
    assert (
        chron["run"] == 1
        and chron["language"] == "en"
        and chron["template_version"] == journal.TEMPLATE_VERSION
    )
    assert chron["model"] == "claude-opus-5-5" and chron["input_tokens"] == 1_000
    assert chron["cost_usd"] == pytest.approx((1_000 * 4 + 200 * 20) / 1e6)
    assert chron["material"] == "material.v001.json" and chron["seconds"] == 1.5
    assert "THE CHRONICLE" not in backend.prompts[1].user
    assert "# Reply 1" in backend.prompts[1].user  # the chapter is written from the chronicle
    assert [s for s, _ in seen] == ["cronaca", "cronaca", "racconto", "racconto"]
    assert phases[0] == ("cronaca", 0, 2) and phases[-1] == ("racconto", 2, 2)
    assert journal.partial(store, sid) is None
    assert drafts.read(store, sid, "cronaca.v001.md") == "# Reply 1\n[L0001]\n"
    assert store.get(sid)["drafts"] == [{"kind": "cronaca", "version": 1},
                                        {"kind": "racconto", "version": 1}]  # fmt: skip
    assert store.get(sid)["stages"]["drafts"]
    saved = json.loads((drafts.folder(store, sid) / "material.v001.json").read_text("utf-8"))
    assert saved["schema_version"] == 1 and saved["facts"][0]["id"] == "F01"
    assert saved["lines"][0] == "L0001" and len(saved["lines"]) == m.sources["transcript_lines"]
    assert chron["sources"] == {"claims": 1, "sourced": 1, "percent": 100.0, "uncertain": 0,
                                "unknown": 0}  # fmt: skip
    assert "sources" not in entries[1]  # a chapter cites nothing

    # again, only the chapter: written from the latest chronicle, a new version
    p2 = journal.plan(m, "anthropic", "claude-opus-5-5", "en", ("racconto",))
    again = journal.run(store, sid, m, p2, FakeBackend())
    assert [e["file"] for e in again] == ["racconto.v002.md"] and again[0]["run"] == 2
    assert [d["file"] for d in drafts.index(store, sid)] == [
        "cronaca.v001.md", "racconto.v001.md", "racconto.v002.md"]  # fmt: skip


def test_run_in_blocks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, None)
    m.events = m.events * 40
    monkeypatch.setitem(journal.BUDGET, "ollama", 5_000)
    p = journal.plan(m, "ollama", "qwen3", "it")
    n = len(p.blocks)
    backend = FakeBackend()
    entries = journal.run(store, sid, m, p, backend)
    assert len(backend.prompts) == n + 2
    assert "Blocco 1 di" in backend.prompts[n].user  # the chronicle reads the summaries
    assert entries[0]["input_tokens"] == 1_000 * (n + 1) and entries[0]["cost_usd"] == 0
    assert entries[0]["summaries"] == "summaries.v001.json"
    summaries = json.loads((drafts.folder(store, sid) / "summaries.v001.json").read_text("utf-8"))
    assert len(summaries["summaries"]) == n
    assert entries[1]["input_tokens"] == 1_000


def test_run_needs_a_chronicle_and_can_stop(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, None)
    p = journal.plan(m, "openai", "gpt-unknown", "it", ("racconto",))
    with pytest.raises(journal.JournalError, match="journal_no_chronicle"):
        journal.run(store, sid, m, p, FakeBackend())
    token = CancelToken()
    token.cancel()
    from bg3chronicles.jobs import Cancelled

    with pytest.raises(Cancelled):
        journal.run(store, sid, m, journal.plan(m, "openai", "gpt-x", "it"), FakeBackend(),
                    token=token)  # fmt: skip
    assert journal.partial(store, sid) is None and drafts.index(store, sid) == []
    entry = journal.run(store, sid, m, journal.plan(m, "openai", "gpt-x", "it", ("cronaca",)),
                        FakeBackend())[0]  # fmt: skip
    assert entry["cost_usd"] is None


def test_job(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, None)
    job = journal.job(store, sid, m, journal.plan(m, "ollama", "q", "it", ("cronaca",)),
                      FakeBackend())  # fmt: skip
    job.start()
    job.wait(10)
    assert job.state == "done" and job.result and job.result[0]["kind"] == "cronaca"


# --------------------------------------------------------------------------- drafts, package


def test_drafts(tmp_path: Path) -> None:
    store, sid = session(tmp_path, transcript=False)
    assert drafts.index(store, sid) == [] and drafts.latest_text(store, sid, "cronaca") is None
    entry = drafts.add(store, sid, "cronaca", "text  \n\n", run=1)
    assert entry["chars"] == 8 and drafts.read(store, sid, entry["file"]) == "text\n"
    for bad in ("../session.json", "material.v001.json", "cronaca.md"):
        with pytest.raises(FileNotFoundError):
            drafts.read(store, sid, bad)
    (drafts.folder(store, sid) / entry["file"]).unlink()
    assert drafts.latest_text(store, sid, "cronaca") is None
    index = drafts.folder(store, sid) / drafts.INDEX
    index.write_text('{"schema_version": 99, "drafts": []}', "utf-8")
    assert drafts.index(store, sid) == []
    assert drafts.next_run(store, sid) == 1
    drafts.write_material(store, sid, 7, {"x": 1})
    assert drafts.next_run(store, sid) == 8


def test_package_round_trip(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, campaign(store.root))
    with pytest.raises(journal.JournalError, match="journal_no_chronicle"):
        journal.write_package(store, sid, m, "racconto", "it", "it")
    with pytest.raises(journal.JournalError, match="journal_no_package"):
        journal.import_reply(store, sid, "cronaca", "it")
    pkg = journal.write_package(store, sid, m, "cronaca", "it", "en")
    folder = Path(pkg["folder"])
    assert folder.name == "package.cronaca.v001" and "README.md" in pkg["files"]
    assert pkg["input_tokens"] > 100
    assert "L0001 [0:00:00]" in (folder / package.INSTRUCTIONS).read_text("utf-8")
    assert journal.latest_package(store, sid, "cronaca") == folder
    with pytest.raises(journal.JournalError, match="journal_reply_empty"):
        journal.import_reply(store, sid, "cronaca", "it")
    (folder / package.REPLY).write_text("# Sessione 04\n- [L0001]", "utf-8")
    entry = journal.import_reply(store, sid, "cronaca", "it")
    assert entry["file"] == "cronaca.v001.md" and entry["provider"] == "export"
    assert entry["material"] == "material.v001.json" and entry["model"] is None
    assert entry["sources"]["percent"] == 100.0
    chapter = journal.write_package(store, sid, m, "racconto", "it", "it")
    assert Path(chapter["folder"]).name == "package.racconto.v002"
    assert "# Sessione 04" in (Path(chapter["folder"]) / package.INSTRUCTIONS).read_text("utf-8")


def test_facts_edge_cases() -> None:
    before = {
        "quests": {"HIDDEN_A": {"steps": ["a"]}, "HIDDEN_B": {"steps": ["b"], "category": "X"}},
        "ecs": {"party": [{"name": "Nab", "template": "n"}, {"name": "Gale", "template": "g"}],
                "days_passed": 2, "camp_supplies": 5},
    }  # fmt: skip
    after = {
        "quests": {"HIDDEN_A": {"steps": ["a", "a2"]},
                   "HIDDEN_B": {"steps": ["b"], "category": "CompletedQuests"}},
        "ecs": {"party": [{"name": "Nab", "template": "n"}], "days_passed": 2,
                "camp_supplies": 5},
        "dialogs": [{"file": "D", "t": 5, "rolls": [{"who": "Nab", "success": None}]}],
    }  # fmt: skip
    found = material.facts(before, after, None, None)
    assert [f["kind"] for f in found] == ["party_left", "dialog"]
    assert found[1]["rolls"] == [{"who": "Nab"}]


def test_table_when_everyone_has_a_player() -> None:
    cfg = campaign_cfg.CampaignConfig(
        players=[campaign_cfg.Player("a")],
        characters=[campaign_cfg.Character("t", "Lae'zel", "companion", "a")],
    )
    assert material.table(cfg) == [{"player": "a", "characters": [], "guides": ["Lae'zel"]}]
    assert material._who(cfg, "a", "a#0") == "a"  # guides a companion, plays nobody


def test_sources_report(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    m = material.build(store, sid, campaign(store.root))

    class Cites(FakeBackend):
        def write(self, prompt: Prompt, on_text: Any, token: CancelToken) -> Reply:
            reply = super().write(prompt, on_text, token)
            text = "# S\n## Cronaca\n- a [L0001, F01]\n- b [L0002]\n- c *(?)*\n- d [F999]\n"
            return Reply(text, reply.model, reply.input_tokens, reply.output_tokens,
                         reply.truncated, reply.seconds)  # fmt: skip

    journal.run(store, sid, m, journal.plan(m, "export", None, "it"), Cites())
    report = journal.report(store, sid, "cronaca.v001.md")
    assert [c.sourced for c in report.claims] == [True, True, False, False]
    assert report.percent == 50.0 and report.unknown == ["F999"]
    assert drafts.latest(store, sid, "cronaca")["sources"]["percent"] == 50.0  # type: ignore[index]
    with pytest.raises(journal.JournalError, match="sources_chronicle_only"):
        journal.report(store, sid, "racconto.v001.md")
    with pytest.raises(FileNotFoundError):
        journal.report(store, sid, "cronaca.v009.md")

    # material written before M2-10, without line ids: the transcript as it is now
    path = drafts.folder(store, sid) / "material.v001.json"
    data = json.loads(path.read_text("utf-8"))
    del data["lines"]
    path.write_text(json.dumps(data), "utf-8")
    assert journal.report(store, sid, "cronaca.v001.md").percent == 50.0
    path.unlink()
    with pytest.raises(journal.JournalError, match="sources_no_material"):
        journal.report(store, sid, "cronaca.v001.md")
    assert drafts.read_material(store, sid, "../session.json") is None


@pytest.mark.parametrize("lang", ["it", "en"])
def test_the_app_frames_the_chapter(lang: Any) -> None:
    """Whatever a style asks for, the chapter has what the exports read (M4-15)."""
    data = {"session": {"number": 4, "label": None, "played_on": "2026-12-03", "campaign": "C"},
            "state": {"place": "Rosy: morn"}}  # fmt: skip
    place, link, title = {
        "it": ("luogo", "*Cronaca della sessione:*", "Capitolo"),
        "en": ("place", "*Session chronicle:*", "Chapter"),
    }[lang]
    plain = journal.frame("Once.[^1]\n\n[^1]: A note.", data, lang)
    assert plain.startswith("---\ntags: [bg3, ") and f'\n{place}: "Rosy: morn"\n' in plain
    assert f"\n---\n# {title} IV\n\nOnce.[^1]\n\n[^1]: A note.\n\n---\n{link} [[" in plain
    # written by the model all the same, before or after its notes, or in a fence: only once
    assert journal.frame(plain, data, lang) == plain
    assert journal.frame(f"```markdown\n{plain}```", data, lang) == plain
    other = f"---\nx: 1\n---\n# {title} IV\n\nOnce.[^1]\n\n---\n{link} [[x]]\n\n[^1]: A note."
    assert journal.frame(other, data, lang) == plain
    bare = journal.frame("# T\n\nA.\n\n---\n\nB.", {**data, "state": None}, lang)
    assert f"{place}:" not in bare and "A.\n\n---\n\nB." in bare

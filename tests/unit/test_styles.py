"""The journal styles (M4-11): what an option changes in the prompts and what no option can; the
campaign's file; the style a draft keeps; preview, API and command line."""

from __future__ import annotations

import dataclasses
import hashlib
import io
import itertools
import json
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import cli
from bg3chronicles.sessions import SessionStore
from bg3chronicles.write import drafts, journal, keys, llm, material, package, review, styles
from bg3chronicles.write.styles import BUILTIN, Options, Style, StyleError
from tests.unit import test_journal as TJ
from tests.unit.test_api import AUTH, make, wait
from tests.unit.test_llm import FakeStore

IRONIC, SOBER, EPIC = BUILTIN["ironic"], BUILTIN["sober"], BUILTIN["epic"]
SWEARS = {"it": "parolacc", "en": "swear"}


def system(kind: str, lang: str, m: material.Material, style: Style, **extra: Any) -> str:
    return journal.render(kind, lang, m, chronicle="C", style=style, **extra).system  # type: ignore[arg-type]


def custom(**changes: Any) -> Style:
    return Style("mine", "Mine", dataclasses.replace(Options(), **changes))


def test_the_default_writes_as_before_the_styles(tmp_path: Path) -> None:
    """The system prompts of template version 8, to the letter (up to 6 they were those from before
    the styles). A deliberate change to the ironic style changes these."""
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    got = {
        (kind, lang): hashlib.sha256(system(kind, lang, m, IRONIC).encode()).hexdigest()[:16]
        for kind in ("cronaca", "racconto")
        for lang in ("en", "it")
    }
    assert got == {
        ("cronaca", "en"): "e9d965790c1b6e47",
        ("cronaca", "it"): "822133763e9bb456",
        ("racconto", "en"): "f40b91de392b8da7",
        ("racconto", "it"): "e9da36ff9fb5fde4",
    }


@pytest.mark.parametrize("lang", ["it", "en"])
def test_no_option_touches_the_structure(tmp_path: Path, lang: str) -> None:
    """In every combination: what the validator, the highlights and the exports read."""
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    fixed = {
        "cronaca": {
            "it": ["## Fonti nella cronaca", "[L0123, L0130, F07]", "## Momenti salienti\n```",
                   "<highlights>", "Non inventare classi"],
            "en": ["## Sources in the chronicle", "[L0123, L0130, F07]", "## Highlights\n```",
                   "<highlights>", "Don't invent classes"],
        },
        "racconto": {
            "it": ["- **Fedeltà:**", "## Struttura della nota", "*Cronaca della sessione:* [["],
            "en": ["- **Fidelity:**", "## Structure of the note", "*Session chronicle:* [["],
        },
    }  # fmt: skip
    seen = set()
    flags = ("quotes", "swearing", "callbacks", "avoid_spoilers")
    for reg, voice, *on in itertools.product(
        ("ironic", "wry", "epic", "dry"), ("narrator", "witness"), *[(True, False)] * 4
    ):
        style = custom(register=reg, voice=voice, extra="Be {{ kind }}.",
                       **dict(zip(flags, on, strict=True)))  # fmt: skip
        for kind, wanted in fixed.items():
            text = system(kind, lang, m, style)
            assert all(w in text for w in wanted[lang]), (kind, style)
            assert text.count("Be {{ kind }}.") == 1  # the user's words, never a template
            # the rules come after them
            assert text.index("Be {{ kind }}.") < text.index(
                wanted[lang][0 if kind == "cronaca" else 1]
            )
            assert "\n\n\n" not in text
        seen.add(system("racconto", lang, m, style))
    assert len(seen) == 128  # every option changes the chapter's prompt


@pytest.mark.parametrize("lang", ["it", "en"])
def test_options(tmp_path: Path, lang: str) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    m.previous = "PREV"
    m.previous_highlights = [{"title": "The pike", "tag": "epic", "text": ""}]
    clean = custom(swearing=False)
    never = {"it": "nessuna parolaccia", "en": "no swear words anywhere"}[lang]
    for kind in ("cronaca", "racconto"):
        assert never in system(kind, lang, m, clean)
        assert never not in system(kind, lang, m, IRONIC)
        with_gags = journal.render(kind, lang, m, chronicle="C", style=IRONIC).user  # type: ignore[arg-type]
        without = journal.render(kind, lang, m, chronicle="C", style=SOBER).user  # type: ignore[arg-type]
        assert "The pike" in with_gags and "The pike" not in without and "PREV" in without
    lengths = {n: system("racconto", lang, m, custom(length=n)) for n in ("short", "long")}
    assert ("1.000" if lang == "it" else "1,000") in lengths["short"]
    assert ("4.000" if lang == "it" else "4,000") in lengths["long"]
    # a section written again takes the tone of its note
    s = review.prompt(m, "anthropic", lang, "racconto", TJ.CHAPTER if hasattr(TJ, "CHAPTER")
                      else "# T\n\n### One\n\nText.", 0, None, "C", SOBER)  # type: ignore[arg-type]  # fmt: skip
    assert s.system == system("racconto", lang, m, SOBER, transcript="T")


@pytest.mark.parametrize("lang", ["it", "en"])
def test_the_wry_storyteller(tmp_path: Path, lang: str) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    text = system("racconto", lang, m, BUILTIN["wry"])
    ironic = system("racconto", lang, m, IRONIC)
    own = {"it": ["colto e divagante", "Metà serio, metà ironico", "`[^1]`", "Esempio di tono",
                  "narratore onnisciente non lo dà a vedere"],
           "en": ["given to digression", "Half serious, half ironic", "`[^1]`",
                  "Example of the tone", "omniscient narrator doesn't let on"]}[lang]  # fmt: skip
    assert all(w in text and w not in ironic for w in own)
    witness = system("racconto", lang, m, custom(register="wry", voice="witness"))
    assert {"it": "onnisciente", "en": "omniscient"}[lang] not in witness
    plain = system("racconto", lang, m, custom(register="wry", quotes=False, swearing=False))
    assert {"it": "**Citazioni:**", "en": "**Quotes:**"}[lang] not in plain
    assert {"it": "Nessuna parolaccia", "en": "No swear words"}[lang] in plain


@pytest.mark.parametrize("lang", ["it", "en"])
def test_the_chapter_knows_how_to_read_its_transcript(tmp_path: Path, lang: str) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    rule = {"it": "- **Trascrizione**:", "en": "- **Transcript**:"}[lang]
    rebuild = {"it": "Ricostruisci la sessione", "en": "Rebuild the session"}[lang]
    assert rule not in system("racconto", lang, m, IRONIC)
    for given in ({"transcript": "L0001 x"}, {"summaries": ["L0001 x"]}):
        text = system("racconto", lang, m, IRONIC, **given)
        assert rule in text and rebuild not in text  # the chronicle's order stands
    assert rebuild in system("cronaca", lang, m, IRONIC)


# --------------------------------------------------------------------------- the file


def test_file(tmp_path: Path) -> None:
    assert styles.default(tmp_path) == IRONIC and not (tmp_path / "journal").exists()
    mine = styles.duplicate(tmp_path, "ironic", "  Clean   ironic ")
    assert (mine.name, mine.options, mine.builtin) == ("Clean ironic", Options(), False)
    assert mine.fingerprint == IRONIC.fingerprint  # they write alike
    new = dataclasses.replace(mine.options, swearing=False, extra=" One.\r\nTwo. ")
    changed = styles.update(tmp_path, mine.id, "Clean", new)
    assert changed.options.extra == "One.\nTwo." and changed.fingerprint != mine.fingerprint
    assert styles.set_default(tmp_path, mine.id) == changed == styles.get(tmp_path, None)
    assert [s.id for s in styles.styles(tmp_path)] == ["ironic", "wry", "sober", "epic", mine.id]
    data = json.loads((tmp_path / "journal" / "styles.json").read_text("utf-8"))
    assert data["schema_version"] == 1 and data["default"] == mine.id
    styles.remove(tmp_path, mine.id)
    assert styles.default(tmp_path) == IRONIC and len(styles.styles(tmp_path)) == 4


def test_refused(tmp_path: Path) -> None:
    mine = styles.duplicate(tmp_path, "epic", "Mine")
    for code, call in (
        ("style_builtin", lambda: styles.update(tmp_path, "ironic", "x", Options())),
        ("style_builtin", lambda: styles.remove(tmp_path, "sober")),
        ("style_not_found", lambda: styles.remove(tmp_path, "nope")),
        ("style_not_found", lambda: styles.set_default(tmp_path, "nope")),
        ("style_no_name", lambda: styles.duplicate(tmp_path, "epic", "  ")),
        ("style_extra_too_long",
         lambda: styles.update(tmp_path, mine.id, "x", Options(extra="x" * 2_001))),
    ):  # fmt: skip
        with pytest.raises(StyleError, match=code):
            call()
    assert styles.get(tmp_path, mine.id) == mine


@pytest.mark.parametrize("text", [
    "not json", "[]", '{"schema_version": 9}',
    '{"schema_version": 1, "default": "a", "styles": [{"id": "a", "name": "A", '
    '"options": {"register": "rude"}}]}',
    '{"schema_version": 1, "default": "a", "styles": [{"id": "a", "name": "A", '
    '"options": {"quotes": "yes"}}]}',
])  # fmt: skip
def test_a_file_it_cannot_read_is_never_written_over(tmp_path: Path, text: str) -> None:
    file = tmp_path / "journal" / "styles.json"
    file.parent.mkdir()
    file.write_text(text, "utf-8")
    for call in (lambda: styles.default(tmp_path), lambda: styles.duplicate(tmp_path, "epic", "x")):
        with pytest.raises(StyleError, match="styles_unreadable"):
            call()
    assert file.read_text("utf-8") == text


def test_a_default_that_is_gone(tmp_path: Path) -> None:
    file = tmp_path / "journal" / "styles.json"
    file.parent.mkdir()
    file.write_text('{"schema_version": 1, "default": "gone", "styles": []}', "utf-8")
    assert styles.default(tmp_path) == IRONIC


# --------------------------------------------------------------------------- the drafts


def write(store: SessionStore, sid: str, style: Style) -> tuple[Any, list[dict[str, Any]]]:
    m = material.build(store, sid, None)
    p = journal.plan(m, "anthropic", "claude-opus-5-5", "en", style=style)
    assert p.to_json()["style"] == style.id
    backend = TJ.FakeBackend()
    return backend, journal.run(store, sid, m, p, backend)


def test_a_draft_keeps_its_style(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    mine = styles.duplicate(store.root, "sober", "Mine")
    backend, entries = write(store, sid, mine)
    m = material.build(store, sid, None)
    assert [p.system for p in backend.prompts] == [
        system(k, "en", m, mine, transcript="T") for k in drafts.KINDS
    ]
    assert all(e["style"] == mine.record() for e in entries)
    # changed and deleted since: the draft's own options are still there, for its sections too
    styles.update(store.root, mine.id, "Other", Options())
    styles.remove(store.root, mine.id)
    kept = styles.recorded(review.entry_of(store, sid, "racconto.v001.md")["style"])
    assert kept == mine
    edited = review.save_edit(store, sid, "racconto.v001.md", "# T\n\n### One\n\nText.")
    assert edited["style"] == mine.record()
    p = review.plan(m, "anthropic", "claude-opus-5-5", "en", "racconto",
                    drafts.read(store, sid, edited["file"]), 0, None, "C", kept)  # fmt: skip
    again = TJ.FakeBackend()
    done = review.regenerate(store, sid, edited["file"], 0, None, m, p, again)
    assert done["style"] == mine.record()
    assert again.prompts[0].system == system("racconto", "en", m, mine, transcript="T")
    # a draft from before the styles was written by the default
    assert styles.recorded(None) == IRONIC


def test_a_package_remembers_its_style(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    pkg = journal.write_package(store, sid, m, "cronaca", "it", "it", SOBER)
    folder = Path(pkg["folder"])
    assert SWEARS["it"] in (folder / package.INSTRUCTIONS).read_text("utf-8")
    styles.set_default(store.root, "epic")  # the campaign's changed before the reply came back
    (folder / package.REPLY).write_text("# Nota", "utf-8")
    assert journal.import_reply(store, sid, "cronaca", "it")["style"] == SOBER.record()


def test_preview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    model = "claude-opus-5-5"
    seen = journal.preview(m, "anthropic", model, "en", "cronaca", None, SOBER)
    backend, _ = write(store, sid, SOBER)
    assert (seen["system"], seen["user"]) == (backend.prompts[0].system, backend.prompts[0].user)
    assert seen["pending"] == [] and seen["input_tokens"] > 0
    chapter = journal.preview(m, "anthropic", model, "en", "racconto", None, SOBER)
    assert chapter["pending"] == ["chronicle"]
    assert journal.PENDING["en"]["chronicle"] in chapter["user"]
    known = journal.preview(m, "anthropic", model, "en", "racconto", "THE ONE", SOBER)
    assert known["pending"] == [] and "THE ONE" in known["user"]
    monkeypatch.setitem(journal.BUDGET, "ollama", 10)
    split = journal.preview(m, "ollama", "q", "it", "cronaca", None, SOBER)
    assert split["pending"] == ["summaries"] and journal.PENDING["it"]["summary"] in split["user"]


# --------------------------------------------------------------------------- API and CLI


@pytest.fixture
def secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keys, "_store", FakeStore())


def test_api(tmp_path: Path, secrets: None, monkeypatch: pytest.MonkeyPatch) -> None:
    store, sid = TJ.session(tmp_path)
    c, ctx = make(tmp_path, campaign=store.snapshots)
    ctx.config.ai_enabled = False
    assert c.get("/c/journal-styles", headers=AUTH).json()["error"]["code"] == "ai_disabled"
    ctx.config.ai_enabled, ctx.config.ui_language = True, "en"
    got = c.get("/c/journal-styles", headers=AUTH).json()
    assert got["default"] == "ironic" and [s["builtin"] for s in got["styles"]] == [True] * 4
    new = c.post("/c/journal-styles", json={"source": "ironic", "name": "Clean"}, headers=AUTH)
    assert new.status_code == 201
    mine = new.json()
    url = f"/c/journal-styles/{mine['id']}"
    body = {"name": "Clean", "options": {**mine["options"], "swearing": False}}
    assert c.put(url, json=body, headers=AUTH).json()["options"]["swearing"] is False
    body["options"]["register"] = "rude"
    assert c.put(url, json=body, headers=AUTH).status_code == 422
    fixed = c.put("/c/journal-styles/epic", json={"name": "x", "options": mine["options"]},
                  headers=AUTH)  # fmt: skip
    assert fixed.status_code == 409 and fixed.json()["error"]["code"] == "style_builtin"

    # one session in another style, without changing the campaign's
    base = f"/c/sessions/{sid}/journal"
    assert c.get(base, headers=AUTH).json()["plan"]["style"] == "ironic"
    assert (
        c.get(base, params={"style": mine["id"]}, headers=AUTH).json()["plan"]["style"]
        == mine["id"]
    )
    lost = c.get(base, params={"style": "nope"}, headers=AUTH).json()
    assert lost["plan"] is None and lost["plan_error"]["code"] == "style_not_found"
    seen = c.get(f"{base}/prompt", params={"kind": "racconto", "style": mine["id"]}, headers=AUTH)
    assert "no swear words anywhere" in seen.json()["system"]
    assert c.get(f"{base}/prompt", params={"kind": "cronaca", "style": "nope"},
                 headers=AUTH).status_code == 404  # fmt: skip
    monkeypatch.setattr(llm, "from_config", lambda cfg: TJ.FakeBackend())
    job = c.post(base, json={"kinds": ["cronaca"], "confirmed_cost": 100, "style": mine["id"]},
                 headers=AUTH).json()  # fmt: skip
    assert wait(c, job["id"])["state"] == "done"
    drafted = c.get(base, headers=AUTH).json()["drafts"][-1]["style"]
    assert drafted["name"] == "Clean" and drafted["options"]["swearing"] is False
    pkg = c.post(f"{base}/package", json={"kind": "cronaca", "style": "sober"}, headers=AUTH)
    assert SWEARS["en"] in (Path(pkg.json()["folder"]) / package.INSTRUCTIONS).read_text("utf-8")

    choice = c.put("/c/journal-style", json={"style": mine["id"]}, headers=AUTH)
    assert choice.json() == {"style": mine["id"]}
    assert c.get(base, headers=AUTH).json()["plan"]["style"] == mine["id"]
    assert c.put("/c/journal-style", json={"style": "nope"}, headers=AUTH).status_code == 404
    assert c.delete(url, headers=AUTH).status_code == 204
    assert c.delete(url, headers=AUTH).status_code == 404
    assert c.get("/c/journal-styles", headers=AUTH).json()["default"] == "ironic"
    blank = c.post("/c/journal-styles", json={"source": "ironic", "name": " "}, headers=AUTH)
    assert blank.json()["error"]["code"] == "style_no_name"
    (store.root / "journal" / "styles.json").write_text("broken", "utf-8")
    broken = c.get("/c/journal-styles", headers=AUTH)
    assert broken.status_code == 409 and broken.json()["error"]["code"] == "styles_unreadable"
    assert c.get(base, headers=AUTH).json()["plan_error"]["code"] == "styles_unreadable"


def test_cli_finds_a_style_by_name(tmp_path: Path) -> None:
    store, _ = TJ.session(tmp_path)
    mine = styles.duplicate(store.root, "ironic", "Pulito")
    env = cli.Env.__new__(cli.Env)
    env.locale, env.out = "it", io.StringIO()
    assert cli._style(env, store, None) == IRONIC
    assert cli._style(env, store, "sobrio") == SOBER == cli._style(env, store, "sober")
    assert cli._style(env, store, "pulito") == mine
    with pytest.raises(cli.CliError, match="style_unknown") as err:
        cli._style(env, store, "boh")
    assert "Epico serio" in err.value.params["names"]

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
from bg3chronicles.write import (
    drafts,
    editor,
    journal,
    keys,
    llm,
    material,
    package,
    review,
    styles,
)
from bg3chronicles.write.styles import BUILTIN, Library, Options, Passage, Style, StyleError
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
    """The system prompts of template version 10, to the letter (up to 6 they were those from before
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
        ("racconto", "en"): "cc8099cd7f338ae0",
        ("racconto", "it"): "51fa4aeeb7a38a6f",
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
            "it": ["- **Fedeltà:**", "## Struttura della nota", "cominciando dal titolo"],
            "en": ["- **Fidelity:**", "## Structure of the note", "starting from its title"],
        },
    }  # fmt: skip
    seen = set()
    flags = ("quotes", "swearing", "callbacks", "avoid_spoilers")
    for reg, voice, *on in itertools.product(
        ("ironic", "wry", "volo", "epic", "dry"), ("narrator", "witness"), *[(True, False)] * 4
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
    # every option changes the chapter's prompt, but Volo always speaks for himself
    assert len(seen) == 4 * 32 + 16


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


# --------------------------------------------------------------------------- the library


def library(tmp_path: Path) -> Library:
    return Library(tmp_path / "app" / styles.FILE)


def test_library(tmp_path: Path) -> None:
    lib, one, two = library(tmp_path), tmp_path / "one", tmp_path / "two"
    assert lib.default(one) == IRONIC and not one.exists() and not lib.file.exists()
    mine = lib.create("  Clean   ironic ", "en", "ironic")
    assert (mine.name, mine.options, mine.builtin) == ("Clean ironic", Options(), False)
    assert mine.fingerprint == IRONIC.fingerprint  # they write alike
    new = dataclasses.replace(mine.options, swearing=False, extra=" One.\r\nTwo. ")
    changed = lib.update(mine.id, "Clean", new, "en", {})
    assert changed.options.extra == "One.\nTwo." and changed.fingerprint != mine.fingerprint
    assert [s.id for s in lib.all()] == ["ironic", "wry", "volo", "sober", "epic", mine.id]
    # the same for every campaign; each has its own default
    assert lib.set_default(one, mine.id) == changed == lib.resolve(one, None)
    assert lib.default(two) == IRONIC and lib.resolve(two, mine.id) == changed
    assert json.loads((one / styles.CHOICE).read_text("utf-8")) == {
        "schema_version": 1, "default": mine.id}  # fmt: skip
    blank = lib.create("New", "it")
    assert (blank.options, blank.texts, blank.language) == (Options(), {}, "it")
    lib.remove(mine.id)
    assert lib.default(one) == IRONIC and lib.own() == [blank]


def test_refused(tmp_path: Path) -> None:
    lib = library(tmp_path)
    mine = lib.create("Mine", "en", "epic")
    for code, call in (
        ("style_builtin", lambda: lib.update("ironic", "x", Options(), "en", {})),
        ("style_builtin", lambda: lib.remove("volo")),
        ("style_not_found", lambda: lib.remove("nope")),
        ("style_not_found", lambda: lib.create("x", "en", "nope")),
        ("style_not_found", lambda: lib.set_default(tmp_path, "nope")),
        ("style_no_name", lambda: lib.create("  ", "en")),
        ("style_extra_too_long",
         lambda: lib.update(mine.id, "x", Options(extra="x" * 2_001), "en", {})),
    ):  # fmt: skip
        with pytest.raises(StyleError, match=code):
            call()
    assert lib.get(mine.id) == mine


def old(root: Path, default: str, *own: dict[str, Any]) -> Path:
    file = root / styles.OLD
    file.parent.mkdir(parents=True)
    data = {"schema_version": 1, "default": default, "styles": list(own)}
    file.write_text(json.dumps(data), "utf-8")
    return file


def test_the_campaigns_styles_join_the_library_once(tmp_path: Path) -> None:
    lib, one, two, three = library(tmp_path), *(tmp_path / n for n in ("one", "two", "three"))
    a = {"id": "a", "name": "Clean", "options": {"swearing": False}}
    file = old(one, "a", a)
    before = file.read_bytes()
    old(two, "b", {**a, "id": "b"}, {"id": "c", "name": "Clean", "options": {}})
    old(three, "a", a)  # the campaign's folder was copied
    assert lib.default(one).id == "a" and file.read_bytes() == before
    assert lib.default(two).id == "a"  # made alike in both
    assert lib.default(three).id == "a"
    assert [s.id for s in lib.own()] == ["a", "c"]
    lib.remove("a")
    assert lib.default(one) == IRONIC and [s.id for s in lib.own()] == ["c"]  # not again


BROKEN = [
    "not json", "[]", '{"schema_version": 9}',
    *('{"schema_version": %d, "default": "a", "styles": [{"id": "a", "name": "A", "options": '
      + o + "}]}" for o in ('{"register": "rude"}', '{"quotes": "yes"}')),
]  # fmt: skip


@pytest.mark.parametrize("text", BROKEN)
def test_a_file_it_cannot_read_is_never_written_over(tmp_path: Path, text: str) -> None:
    lib, root = library(tmp_path), tmp_path / "one"
    lib.file.parent.mkdir()
    lib.file.write_text(text.replace("%d", "2"), "utf-8")
    for call in (lambda: lib.default(root), lambda: lib.create("x", "en")):
        with pytest.raises(StyleError, match="styles_unreadable"):
            call()
    assert lib.file.read_text("utf-8") == text.replace("%d", "2")
    lib.file.unlink()
    file = old(root, "a")
    file.write_text(text.replace("%d", "1"), "utf-8")
    with pytest.raises(StyleError, match="styles_unreadable"):
        lib.default(root)
    assert not lib.file.exists() and not (root / styles.CHOICE).exists()


# --------------------------------------------------------------------------- the texts


@pytest.mark.parametrize("lang", ["it", "en"])
def test_volo(tmp_path: Path, lang: Any) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    text = system("racconto", lang, m, BUILTIN["volo"])
    assert all(w in text for w in ("Volothamp Geddarm", "Elminster", "`[^1]`"))
    # a world and not a game, no punchline at the end, a manuscript with notes in the margin
    for words in {
        "it": ("È un mondo, non una partita", "Niente battuta in fondo", "manoscritto"),
        "en": ("It is a world, not a game", "No punchline at the end", "manuscript"),
    }[lang]:
        assert words in text
    assert {"it": "guida di viaggio>", "en": "travel guide>"}[lang] in text
    assert text == system("racconto", lang, m, custom(register="volo", voice="witness",
                                                      avoid_spoilers=True))  # fmt: skip
    assert editor.describe(BUILTIN["volo"].options, lang)["unused"] == ["voice"]
    assert all(editor.describe(s.options, lang)["unused"] == []
               for i, s in BUILTIN.items() if i != "volo")  # fmt: skip


@pytest.mark.parametrize("lang", ["it", "en"])
def test_own_texts_reach_the_prompt(tmp_path: Path, lang: Any) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    o = Options()
    given = {"racconto": {"rhythm": "- Verses {campaign} {capitolo}.\n", "ending": "",
                          "voice": editor.originals("racconto", lang, o)["voice"]}}  # fmt: skip
    texts = editor.prepare(o, lang, given)
    assert set(texts["racconto"]) == {"rhythm", "ending"}  # the same as the app's is not one
    mine = Style("m", "M", o, lang, texts)
    got, was = system("racconto", lang, m, mine), system("racconto", lang, m, IRONIC)
    chapter = journal.roman(m.session["number"])
    assert f"\n- Verses {m.session['campaign'] or ''} {chapter}.\n" in got
    rhythm, ending = ({"it": "- **Ritmo:**", "en": "- **Rhythm:**"}[lang],
                      {"it": "- **Finale:**", "en": "- **Ending:**"}[lang])  # fmt: skip
    assert rhythm in was and ending in was and rhythm not in got and ending not in got
    assert len(was.splitlines()) - 1 == len(got.splitlines())
    assert not any(c in got + was for c in "\x02\x03\x04")
    assert system("cronaca", lang, m, mine) == system("cronaca", lang, m, IRONIC)
    assert mine.fingerprint != IRONIC.fingerprint and styles.recorded(mine.record()) == mine
    # every passage shown can be replaced, and the app's texts are those of the prompts
    for kind in drafts.KINDS:
        for key, text in editor.originals(kind, lang, o).items():
            one = Style("m", "M", o, lang, editor.prepare(o, lang, {kind: {key: "XYZ"}}))
            assert system(kind, lang, m, one).count("XYZ") == 1, (kind, key)
            assert text.strip()


def test_what_can_be_replaced(tmp_path: Path) -> None:
    o = Options()
    chronicle = editor.describe(o, "en")["cronaca"]
    locked = "\n".join(p["text"] for p in chronicle if p["key"] is None)
    assert all(w in locked for w in ("## Sources in the chronicle", "## How to read",
                                     "## Structure of the note", "<highlights>"))  # fmt: skip
    for kind, key in (("cronaca", "structure"), ("cronaca", "reading"), ("racconto", "nope"),
                      ("blocco", "role")):  # fmt: skip
        with pytest.raises(StyleError, match="style_text_locked"):
            editor.prepare(o, "en", {kind: {key: "x"}})
    with pytest.raises(StyleError, match="style_text_too_long"):
        editor.prepare(o, "en", {"racconto": {"role": "x" * (styles.MAX_TEXT + 1)}})
    # a passage the options leave out is not kept
    assert editor.prepare(o, "en", {"racconto": {"callbacks": "x"}}) == {}
    assert editor.prepare(o, "en", {"racconto": {"role": "a\x02b\r\nc"}})["racconto"][
        "role"].text == "ab\nc"  # fmt: skip


def test_the_editor_says_what_each_option_writes() -> None:
    d = editor.describe(Options(), "en")
    by = {p["key"]: p["options"] for p in d["racconto"] if p["key"]}
    assert by["length"] == ["length"] and by["voice"] == ["register", "voice"]
    assert by["role"] == by["reading"] == [] and "swearing" in by["language"]
    texts = {"racconto": {"rhythm": Passage("x", "an old one")}}
    got = editor.describe(Options(), "en", texts)["racconto"]
    assert [p["key"] for p in got if p["outdated"]] == ["rhythm"]
    fresh = editor.prepare(Options(), "en", {"racconto": {"rhythm": "x"}})
    assert not any(p["outdated"] for p in editor.describe(Options(), "en", fresh)["racconto"])


# --------------------------------------------------------------------------- the drafts


def write(store: SessionStore, sid: str, style: Style) -> tuple[Any, list[dict[str, Any]]]:
    m = material.build(store, sid, None)
    p = journal.plan(m, "anthropic", "claude-opus-5-5", "en", style=style)
    assert p.to_json()["style"] == style.id
    backend = TJ.FakeBackend()
    return backend, journal.run(store, sid, m, p, backend)


def test_a_draft_keeps_its_style(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    lib = library(tmp_path)
    lib.create("Mine", "en", "sober")
    o = SOBER.options
    texts = editor.prepare(o, "en", {"racconto": {"rhythm": "- In rhyme."}})
    mine = lib.update(lib.own()[0].id, "Mine", o, "en", texts)
    backend, entries = write(store, sid, mine)
    m = material.build(store, sid, None)
    assert [p.system for p in backend.prompts] == [
        system(k, "en", m, mine, transcript="T") for k in drafts.KINDS
    ]
    assert all(e["style"] == mine.record() for e in entries)
    # changed and deleted since: the draft's own options are still there, for its sections too
    lib.update(mine.id, "Other", Options(), "en", {})
    lib.remove(mine.id)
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
    library(tmp_path).set_default(
        store.root, "epic"
    )  # the campaign's changed before the reply came back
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
    assert got["default"] == "ironic" and [s["builtin"] for s in got["styles"]] == [True] * 5
    new = c.post("/api/journal-styles", json={"source": "ironic", "name": "Clean"}, headers=AUTH)
    assert new.status_code == 201
    mine = new.json()
    url = f"/api/journal-styles/{mine['id']}"
    body = {"name": "Clean", "language": "en", "options": {**mine["options"], "swearing": False}}
    assert c.put(url, json=body, headers=AUTH).json()["options"]["swearing"] is False
    body["options"]["register"] = "rude"
    assert c.put(url, json=body, headers=AUTH).status_code == 422
    fixed = c.put("/api/journal-styles/epic",
                  json={"name": "x", "language": "en", "options": mine["options"]},
                  headers=AUTH)  # fmt: skip
    assert fixed.status_code == 409 and fixed.json()["error"]["code"] == "style_builtin"

    body = {"name": "Clean", "language": "en", "options": {**mine["options"], "swearing": False}}
    locked = c.put(url, json={**body, "texts": {"cronaca": {"sources": "x"}}}, headers=AUTH)
    assert locked.status_code == 422
    assert locked.json()["error"]["code"] == "style_text_locked"
    saved = c.put(url, json={**body, "texts": {"racconto": {"rhythm": "- In rhyme."}}},
                  headers=AUTH).json()  # fmt: skip
    assert saved["texts"] == {"racconto": {"rhythm": "- In rhyme."}}
    draft = {"options": body["options"], "language": "en", "style": mine["id"]}
    doc = c.post("/api/journal-styles/document", json=draft, headers=AUTH).json()
    assert any(p["key"] == "rhythm" and not p["outdated"] for p in doc["racconto"])
    draft["style"] = "nope"
    assert c.post("/api/journal-styles/document", json=draft, headers=AUTH).status_code == 404
    blank = c.post("/api/journal-styles", json={"name": "New"}, headers=AUTH).json()
    assert blank["language"] == "en" and blank["options"] == got["styles"][0]["options"]
    assert c.delete(f"/api/journal-styles/{blank['id']}", headers=AUTH).status_code == 204
    shared = c.get("/api/journal-styles", headers=AUTH).json()
    assert shared["unread"] == [] and shared["styles"][-1]["id"] == mine["id"]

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
    blank = c.post("/api/journal-styles", json={"source": "ironic", "name": " "}, headers=AUTH)
    assert blank.json()["error"]["code"] == "style_no_name"
    (store.root / styles.CHOICE).unlink()
    (store.root / styles.OLD).write_text("broken", "utf-8")  # the campaign's, not the library
    shared = c.get("/api/journal-styles", headers=AUTH).json()
    assert len(shared["unread"]) == 1 and len(shared["styles"]) == 5
    broken = c.get("/c/journal-styles", headers=AUTH)
    assert broken.status_code == 409 and broken.json()["error"]["code"] == "styles_unreadable"
    assert c.get(base, headers=AUTH).json()["plan_error"]["code"] == "styles_unreadable"
    ctx.styles.file.write_text("broken", "utf-8")
    assert c.get("/api/journal-styles", headers=AUTH).status_code == 409
    for call in (c.post("/api/journal-styles", json={"name": "x"}, headers=AUTH),
                 c.delete("/api/journal-styles/x", headers=AUTH)):  # fmt: skip
        assert call.json()["error"]["code"] == "styles_unreadable"


def test_cli_finds_a_style_by_name(tmp_path: Path) -> None:
    store, _ = TJ.session(tmp_path)
    mine = Library(tmp_path / styles.FILE).create("Pulito", "it", "ironic")
    env = cli.Env.__new__(cli.Env)
    env.locale, env.out = "it", io.StringIO()
    env.config_path = tmp_path / "config.toml"
    assert cli._style(env, store, None) == IRONIC
    assert cli._style(env, store, "sobrio") == SOBER == cli._style(env, store, "sober")
    assert cli._style(env, store, "pulito") == mine
    with pytest.raises(cli.CliError, match="style_unknown") as err:
        cli._style(env, store, "boh")
    assert "Epico serio" in err.value.params["names"]

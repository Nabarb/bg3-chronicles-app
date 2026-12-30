"""Reviewing the journal (M2-11): sections, edits as new versions, one section rewritten by the
model; the language model is the fake of the journal tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.jobs import CancelToken
from bg3chronicles.write import drafts, journal, material, review
from bg3chronicles.write.llm import Prompt, Reply
from tests.unit.test_journal import FakeBackend, campaign, session

CHRONICLE = """---
tags: [bg3, campagna, cronaca]
---
# Sessione 04 — Crèche
**Racconto:** [[Capitolo IV]]
---
## Cronaca della sessione
### 1. L'arrivo

- La compagnia arriva [L0001]
- Qualcuno cade *(?)*

### 2. L'uovo
- Rubano l'uovo [F01]

```
## non è una sezione
```
## Questioni aperte
- Chi ha il dado? [L0002]
"""

CHAPTER = """# Capitolo IV — Titolo

### L'arrivo
La compagnia arrivò.

### La rissa
Volarono sedie.
---
*Cronaca della sessione:* [[Sessione 04]]
"""


def test_sections() -> None:
    found = review.sections(CHRONICLE)
    assert [s.title for s in found] == [
        "Cronaca della sessione", "1. L'arrivo", "2. L'uovo", "Questioni aperte"]  # fmt: skip
    assert [s.level for s in found] == [2, 3, 3, 2]
    arrival = found[1]
    assert review.section_text(CHRONICLE, arrival) == (
        "### 1. L'arrivo\n\n- La compagnia arriva [L0001]\n- Qualcuno cade *(?)*"
    )
    assert arrival.to_json() == {"index": 1, "title": "1. L'arrivo", "level": 3, "line": 8,
                                 "end_line": 11}  # fmt: skip
    # a heading in a code block is not one; the last section runs to the end
    assert "non è una sezione" in review.section_text(CHRONICLE, found[2])
    assert review.section_text(CHRONICLE, found[3]).endswith("[L0002]")
    # a rule closes a section: the chapter's closing link stays out
    last = review.sections(CHAPTER)[-1]
    assert review.section_text(CHAPTER, last) == "### La rissa\nVolarono sedie."
    assert review.sections("no headings\n") == []
    assert review.sections("---\nunclosed frontmatter\n## Not a section") == []
    with pytest.raises(review.ReviewError) as err:
        review.section(CHAPTER, 2)
    assert err.value.code == "review_section_not_found" and err.value.params == {"index": 2}


def test_replace_section_and_clean_reply() -> None:
    new = review.replace_section(CHAPTER, 1, "### La rissa\n\nNessuna sedia.\n\n")
    assert new == CHAPTER.replace("Volarono sedie.", "\nNessuna sedia.")
    assert review.clean_reply("Solo testo", "### X") == "### X\n\nSolo testo"
    assert review.clean_reply("```markdown\n### Y\ntesto\n```", "### X") == "### Y\ntesto"
    assert review.clean_reply("```\nsenza fine", "## X") == "## X\n\nsenza fine"


def test_footnotes_stay_with_the_note() -> None:
    notes = "[^1]: Una digressione.\n\n[^2]: Un'altra."
    text = f"# T\n\n### Uno\nTesto.[^1]\n\n### Due\nAltro.[^2]\n\n{notes}\n\n---\nfine"
    last = review.sections(text)[-1]
    assert review.section_text(text, last) == "### Due\nAltro.[^2]"
    reply = review.clean_reply(f"### Due\nNuovo.[^2]\n\n{notes}", "### Due")
    assert reply == "### Due\nNuovo.[^2]"
    assert review.replace_section(text, 1, reply) == text.replace("Altro.", "Nuovo.")


def _with_drafts(tmp_path: Path) -> tuple[Any, str, material.Material]:
    store, sid = session(tmp_path)
    m = material.build(store, sid, campaign(store.root))
    run = drafts.next_run(store, sid)
    mat = drafts.write_material(store, sid, run, m.to_json())
    info: dict[str, Any] = {"run": run, "template_version": 1, "language": "it",
                            "provider": "anthropic", "material": mat, "model": "m",
                            "summaries": "summaries.v001.json"}  # fmt: skip
    drafts.add(store, sid, "cronaca", CHRONICLE, **info, **journal._checked(
        "cronaca", CHRONICLE, m.to_json()))  # fmt: skip
    drafts.add(store, sid, "racconto", CHAPTER, **info)
    return store, sid, m


def test_save_edit(tmp_path: Path) -> None:
    store, sid, _ = _with_drafts(tmp_path)
    edited = CHRONICLE.replace("Qualcuno cade *(?)*", "Nab cade [L0003]")
    entry = review.save_edit(store, sid, "cronaca.v001.md", edited.replace("\n", "\r\n"))
    assert entry["file"] == "cronaca.v002.md" and entry["provider"] == "edit"
    assert entry["based_on"] == "cronaca.v001.md" and entry["run"] == 1
    assert entry["material"] == "material.v001.json" and entry["model"] is None
    assert entry["summaries"] == "summaries.v001.json" and entry["cost_usd"] is None
    assert entry["sources"]["sourced"] == 4 and entry["sources"]["claims"] == 4
    assert drafts.read(store, sid, "cronaca.v001.md").rstrip() == CHRONICLE.rstrip()  # kept
    assert "\r" not in drafts.read(store, sid, "cronaca.v002.md")
    chapter = review.save_edit(store, sid, "racconto.v001.md", CHAPTER + "\nPS")
    assert chapter["file"] == "racconto.v002.md" and "sources" not in chapter
    for text, code in ((" \n", "review_empty"), (CHAPTER + "\n\n", "review_unchanged")):
        with pytest.raises(review.ReviewError) as err:
            review.save_edit(store, sid, "racconto.v001.md", text)
        assert err.value.code == code
    with pytest.raises(FileNotFoundError):
        review.save_edit(store, sid, "racconto.v009.md", "x")


def test_facts(tmp_path: Path) -> None:
    store, sid, m = _with_drafts(tmp_path)
    facts = review.facts(store, sid, "cronaca.v001.md")
    assert facts[0]["id"] == "F01" and len(facts) == len(m.facts)
    assert all("path" not in f and "file" not in f and "t" not in f for f in facts)


def test_prompt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _store, _sid, m = _with_drafts(tmp_path)
    p = review.prompt(m, "anthropic", "it", "cronaca", CHRONICLE, 1, " più breve ", None)
    whole = journal.render("cronaca", "it", m).system
    # the note's own instructions, but no moments to propose (M4-09)
    assert p.system == whole.split("\n\n## Momenti da proporre")[0] != whole
    assert "Riscrivi una sola sezione della cronaca" in p.user
    assert "## Cosa cambiare\npiù breve" in p.user
    assert "### 1. L'arrivo\n\n- La compagnia arriva [L0001]" in p.user
    assert "`### 1. L'arrivo`" in p.user and "estratto" not in p.user
    assert m.transcript_text() in p.user and p.max_output == journal.MAX_REPLY["sezione"]
    en = review.prompt(m, "anthropic", "en", "racconto", CHAPTER, 0, None, CHRONICLE)
    assert "Rewrite a single section of the chapter" in en.user
    assert "## The session's chronicle" in en.user and "What to change" not in en.user
    chapter = journal.render("racconto", "en", m, chronicle=CHRONICLE, transcript="T").system
    assert en.system == chapter and "footnotes" not in en.user
    noted = CHAPTER + "\n[^1]: A note.\n"
    en = review.prompt(m, "anthropic", "en", "racconto", noted, 0, None, CHRONICLE)
    assert "don't rewrite the notes" in en.user
    with pytest.raises(review.ReviewError) as err:
        review.prompt(m, "anthropic", "it", "cronaca", CHRONICLE, 1, "x" * 2_001, None)
    assert err.value.code == "review_instruction_too_long"


def test_prompt_with_a_long_transcript(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _store, _sid, m = _with_drafts(tmp_path)
    lines = [e for e in m.events if e["kind"] == "line"]
    m.events = [dict(e, id=f"L{n:04d}") for n, e in enumerate(lines * 60, 1)]  # a long session
    monkeypatch.setitem(journal.BUDGET, "ollama", 8_000)
    note = CHRONICLE.replace("[L0001]", "[L0100]")
    # a chronicle section: the lines around the ones it cites
    p = review.prompt(m, "ollama", "it", "cronaca", note, 1, None, None)
    assert "(estratto attorno alle righe citate nella sezione)" in p.user
    assert "L0060 [" in p.user and "L0140 [" in p.user
    assert "L0059 [" not in p.user and "L0141 [" not in p.user
    # trimmed until it fits
    monkeypatch.setitem(journal.BUDGET, "ollama", 6_000)
    small = review.prompt(m, "ollama", "it", "cronaca", note, 1, None, None)
    assert "L0100 [" in small.user and "L0060 [" not in small.user
    # a section citing no line, or a chapter: no transcript
    assert "## Trascrizione" not in review.prompt(m, "ollama", "it", "cronaca", note, 2,
                                                  None, None).user  # fmt: skip
    assert "## Trascrizione" not in review.prompt(m, "ollama", "it", "racconto", CHAPTER, 0,
                                                  None, CHRONICLE).user  # fmt: skip
    # no transcript at all
    m.events = []
    assert "## Trascrizione" not in review.prompt(m, "ollama", "it", "cronaca", note, 1,
                                                  None, None).user  # fmt: skip


def test_plan(tmp_path: Path) -> None:
    _store, _sid, m = _with_drafts(tmp_path)
    p = review.plan(m, "anthropic", "claude-opus-5-5", "it", "cronaca", CHRONICLE, 1, None, None)
    assert [s.step for s in p.steps] == ["sezione"] and p.kinds == ("cronaca",)
    assert p.steps[0].output_tokens == 4_000 and p.cost_usd and p.needs_confirmation
    assert p.to_json()["steps"][0]["step"] == "sezione"
    assert not review.plan(m, "ollama", "q", "it", "cronaca", CHRONICLE, 1, None,
                           None).needs_confirmation  # fmt: skip
    with pytest.raises(review.ReviewError) as err:
        review.plan(m, "export", None, "it", "cronaca", CHRONICLE, 1, None, None)
    assert err.value.code == "review_section_export"


class SectionBackend(FakeBackend):
    def write(self, prompt: Prompt, on_text: Any, token: CancelToken) -> Reply:
        self.prompts.append(prompt)
        text = "- Arrivano tutti [L0002]\n"
        on_text(text)
        return Reply(text, self.model, 2_000, 100, seconds=2.25)


def test_regenerate(tmp_path: Path) -> None:
    store, sid, m = _with_drafts(tmp_path)
    p = review.plan(m, "anthropic", "claude-opus-5-5", "it", "cronaca", CHRONICLE, 1, "x", None)
    backend = SectionBackend()
    phases: list[tuple[str, int, int]] = []
    entry = review.regenerate(store, sid, "cronaca.v001.md", 1, "x", m, p, backend,
                              progress=lambda *a: phases.append(a))  # fmt: skip
    assert entry["file"] == "cronaca.v002.md" and entry["based_on"] == "cronaca.v001.md"
    assert entry["section"] == "1. L'arrivo" and entry["run"] == 2
    assert entry["material"] == "material.v002.json" and entry["provider"] == "anthropic"
    assert entry["template_version"] == journal.TEMPLATE_VERSION
    assert entry["cost_usd"] == pytest.approx((2_000 * 4 + 100 * 20) / 1e6)
    assert entry["seconds"] == 2.2 or entry["seconds"] == 2.3
    text = drafts.read(store, sid, "cronaca.v002.md")
    assert "### 1. L'arrivo\n\n- Arrivano tutti [L0002]\n\n### 2. L'uovo" in text
    assert "Qualcuno cade" not in text and "Rubano l'uovo [F01]" in text
    assert entry["sources"]["claims"] == 3 and entry["sources"]["sourced"] == 3
    assert phases == [("sezione", 0, 1), ("sezione", 1, 1)]
    assert journal.partial(store, sid) is None

    # the chapter is rewritten with the latest chronicle; the job wraps it
    job = review.job(store, sid, "racconto.v001.md", 1, None, m,
                     review.plan(m, "anthropic", "m", "it", "racconto", CHAPTER, 1, None,
                                 None), SectionBackend())  # fmt: skip
    assert job.kind == "journal"
    out = job._body(lambda *a: None, CancelToken())
    assert out["file"] == "racconto.v002.md" and "sources" not in out
    chapter = drafts.read(store, sid, "racconto.v002.md")
    assert "### La rissa\n\n- Arrivano tutti [L0002]\n---\n*Cronaca" in chapter

    class Failing(FakeBackend):
        def write(self, prompt: Prompt, on_text: Any, token: CancelToken) -> Reply:
            on_text("par")
            raise RuntimeError("down")

    with pytest.raises(RuntimeError):
        review.regenerate(store, sid, "racconto.v001.md", 0, None, m, p, Failing())
    assert journal.partial(store, sid) is None
    assert len([d for d in drafts.index(store, sid) if d["kind"] == "racconto"]) == 2

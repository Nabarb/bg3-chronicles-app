"""Reviewing a session's journal (M2-11): edits saved as new versions, and one section of a
note rewritten by the language model.

A draft is never changed in place. Saving an edited text adds a version of the same note
(``provider`` ``edit``) that keeps the run and material of the version it was edited from
(``based_on``), so its citations are checked against the same ids. Rewriting a section sends
the note's own system instructions, the whole note, the section and what to change in it
(``sezione`` templates), in the style that wrote it (M4-11); the reply replaces that section only
and becomes a new version with a material file of its own, like any run.

A **section** starts at a ``##`` or ``###`` heading and ends before the next heading, a rule
(``---``, which keeps a chapter's closing link out) or the end of the note, without its trailing
blank lines. The frontmatter and the title before the first section are not a section.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from bg3chronicles.jobs import CancelToken, Job, ProgressFn, no_progress
from bg3chronicles.sessions.store import SessionStore
from bg3chronicles.write import drafts, journal, pricing, sources, styles
from bg3chronicles.write.drafts import Kind
from bg3chronicles.write.llm import LLMBackend, Prompt
from bg3chronicles.write.material import PROMPT_SKIP, Material, _clock

_HEADING = re.compile(r"^(#{2,3})\s+\S")
_RULE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")
_FOOTNOTE = re.compile(r"^\[\^[^\]\s]+\]:")  # the text of one, "[^1]: ..."
EXCERPT_PAD = 40  # transcript events kept around the lines a chronicle section cites
MAX_INSTRUCTION = 2_000


class ReviewError(Exception):
    """Codes: ``review_empty``, ``review_unchanged``, ``review_section_not_found``,
    ``review_section_export``, ``review_instruction_too_long``."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


@dataclass(frozen=True)
class Section:
    index: int
    heading: str  # the heading line, with its hashes
    level: int  # 2 or 3
    start: int  # 0-based line of the heading
    end: int  # one past its last line

    @property
    def title(self) -> str:
        return self.heading.lstrip("#").strip()

    def to_json(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "title": self.title,
            "level": self.level,
            "line": self.start + 1,
            "end_line": self.end,
        }


def _trim(lines: list[str], start: int, end: int) -> int:
    """The end without trailing blank lines and footnote texts: those belong to the whole
    chapter, so rewriting its last section must not lose them."""
    while end > start and (not lines[end - 1].strip() or _FOOTNOTE.match(lines[end - 1])):
        end -= 1
    return end


def sections(text: str) -> list[Section]:
    lines = text.split("\n")
    i = 0
    if lines and lines[0].strip() == "---":  # frontmatter
        i = next((j + 1 for j in range(1, len(lines)) if lines[j].strip() == "---"), len(lines))
    found: list[tuple[int, str, int]] = []  # (line, heading, level)
    stops: list[int] = []  # rules, which close a section
    code = False
    for n in range(i, len(lines)):
        s = lines[n].strip()
        if s.startswith("```"):
            code = not code
            continue
        if code:
            continue
        if m := _HEADING.match(s):
            found.append((n, s, len(m.group(1))))
        elif _RULE.match(s):
            stops.append(n)
    out: list[Section] = []
    for k, (start, heading, level) in enumerate(found):
        end = found[k + 1][0] if k + 1 < len(found) else len(lines)
        end = min([end, *(r for r in stops if start < r < end)])
        end = _trim(lines, start + 1, end)
        out.append(Section(k, heading, level, start, end))
    return out


def section(text: str, index: int) -> Section:
    found = sections(text)
    if not 0 <= index < len(found):
        raise ReviewError("review_section_not_found", index=index)
    return found[index]


def section_text(text: str, s: Section) -> str:
    return "\n".join(text.split("\n")[s.start : s.end])


def replace_section(text: str, index: int, new: str) -> str:
    s = section(text, index)
    lines = text.split("\n")
    return "\n".join([*lines[: s.start], *new.strip("\n").split("\n"), *lines[s.end :]])


def clean_reply(reply: str, heading: str) -> str:
    """The section in a reply: without a code fence around it, and with a heading."""
    text = reply.strip()
    if text.startswith("```"):
        body = text.split("\n")[1:]
        if body and body[-1].strip().startswith("```"):
            body = body[:-1]
        text = "\n".join(body).strip()
    if not _HEADING.match(text):
        text = f"{heading}\n\n{text}"
    lines = text.split("\n")  # the note keeps its footnotes: a copy here would double them
    return "\n".join(lines[: _trim(lines, 1, len(lines))])


def entry_of(store: SessionStore, session_id: str, file: str) -> dict[str, Any]:
    found = next((d for d in drafts.index(store, session_id) if d["file"] == file), None)
    if found is None:
        raise FileNotFoundError(file)
    return found


# ----------------------------------------------------------------------------- edits


def save_edit(store: SessionStore, session_id: str, base: str, text: str) -> dict[str, Any]:
    """Save an edited text of the draft ``base`` as the next version of its note."""
    entry = entry_of(store, session_id, base)
    text = text.replace("\r\n", "\n")
    if not text.strip():
        raise ReviewError("review_empty")
    if text.rstrip() == drafts.read(store, session_id, base).rstrip():
        raise ReviewError("review_unchanged", file=base)
    kind: Kind = entry["kind"]
    kept = {k: entry[k] for k in ("summaries", "style") if entry.get(k)}
    return drafts.add(
        store,
        session_id,
        kind,
        text,
        run=entry["run"],
        template_version=entry["template_version"],
        language=entry["language"],
        provider="edit",
        material=entry["material"],
        model=None,
        input_tokens=None,
        output_tokens=None,
        cost_usd=None,
        truncated=False,
        based_on=base,
        **kept,
        **journal._checked(kind, text, drafts.read_material(store, session_id, entry["material"])),
    )


# ----------------------------------------------------------------------------- sections


def _transcript(material: Material, kind: Kind, body: str, budget: int) -> tuple[str | None, bool]:
    """The transcript for a section, and whether it is an excerpt: all of it when it fits;
    otherwise, for a chronicle section, the events around the lines it cites."""
    if not material.has_transcript:
        return None, False
    whole = material.transcript_text()
    if pricing.tokens(whole) <= budget:
        return whole, False
    if kind != "cronaca":
        return None, False  # the chapter has the chronicle
    cited = {k for r in sources.refs(body) if (k := sources.key(r)) and k[0] == "L"}
    at = [
        n
        for n, e in enumerate(material.events)
        if e["kind"] == "line" and sources.key(e["id"]) in cited
    ]
    if not at:
        return None, False
    events = material.events[max(0, min(at) - EXCERPT_PAD) : max(at) + EXCERPT_PAD + 1]
    text = material.transcript_text(events)
    while len(events) > 2 and pricing.tokens(text) > budget:  # trim both ends
        half = max(1, len(events) // 20)
        events = events[half : len(events) - half] or events[:1]
        text = material.transcript_text(events)
    return text, True


def prompt(
    material: Material,
    provider: pricing.Provider,
    language: journal.Language,
    kind: Kind,
    note: str,
    index: int,
    instruction: str | None,
    chronicle: str | None,
    style: styles.Style = styles.BUILTIN[styles.DEFAULT],
) -> Prompt:
    s = section(note, index)
    body = section_text(note, s)
    if instruction and len(instruction) > MAX_INSTRUCTION:
        raise ReviewError("review_instruction_too_long", max=MAX_INSTRUCTION)

    def render(transcript: str | None, excerpt: bool) -> Prompt:
        return journal.render(
            "sezione",
            language,
            material,
            transcript=transcript,
            chronicle=chronicle if kind == "racconto" else None,
            kind=kind,
            note=note,
            section=body,
            heading=s.heading,
            instruction=(instruction or "").strip() or None,
            excerpt=excerpt,
            style=style,
            provider=provider,
        )

    room = journal.BUDGET[provider] - pricing.tokens(render(None, False).text())
    return render(*_transcript(material, kind, body, room - journal.MAX_REPLY["sezione"]))


def plan(
    material: Material,
    provider: pricing.Provider,
    model: str | None,
    language: journal.Language,
    kind: Kind,
    note: str,
    index: int,
    instruction: str | None,
    chronicle: str | None,
    style: styles.Style = styles.BUILTIN[styles.DEFAULT],
) -> journal.Plan:
    """What rewriting one section sends and the most it can cost; the prompt package cannot
    rewrite a section (its notes are edited by hand or written again whole)."""
    if provider == "export":
        raise ReviewError("review_section_export")
    p = prompt(material, provider, language, kind, note, index, instruction, chronicle,
               style)  # fmt: skip
    out = journal.Plan(provider, model, language, (kind,), [], style=style)
    out.steps.append(journal.StepPlan("sezione", pricing.tokens(p.text()), p.max_output))
    return out


def regenerate(
    store: SessionStore,
    session_id: str,
    base: str,
    index: int,
    instruction: str | None,
    material: Material,
    the_plan: journal.Plan,
    backend: LLMBackend,
    *,
    progress: ProgressFn = no_progress,
    token: CancelToken | None = None,
) -> dict[str, Any]:
    """Rewrite one section of the draft ``base``; returns the new version's index entry."""
    token = token or CancelToken()
    entry = entry_of(store, session_id, base)
    kind: Kind = entry["kind"]
    note = drafts.read(store, session_id, base)
    chronicle = drafts.latest_text(store, session_id, "cronaca") if kind == "racconto" else None
    p = prompt(
        material, the_plan.provider, the_plan.language, kind, note, index, instruction, chronicle,
        the_plan.style,
    )  # fmt: skip
    heading = section(note, index).heading
    progress("sezione", 0, 1)
    key = journal.partial_key(store, session_id)
    with journal._partial_lock:
        journal._partial[key] = {"step": "sezione", "text": ""}

    def piece(text: str) -> None:
        with journal._partial_lock:
            journal._partial[key]["text"] += text

    try:
        reply = backend.write(p, piece, token)
    finally:
        with journal._partial_lock:
            journal._partial.pop(key, None)
    progress("sezione", 1, 1)
    text = replace_section(note, index, clean_reply(reply.text, heading))
    data = material.to_json()
    number, material_file = drafts.start_run(store, session_id, data)
    return drafts.add(
        store,
        session_id,
        kind,
        text,
        run=number,
        template_version=journal.TEMPLATE_VERSION,
        language=the_plan.language,
        provider=the_plan.provider,
        material=material_file,
        model=reply.model,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
        cost_usd=journal._cost(the_plan.provider, the_plan.model, [reply]),
        truncated=reply.truncated,
        seconds=round(reply.seconds, 1),
        based_on=base,
        section=heading.lstrip("#").strip(),
        style=the_plan.style.record(),
        **journal._checked(kind, text, data),
    )


def job(
    store: SessionStore,
    session_id: str,
    base: str,
    index: int,
    instruction: str | None,
    material: Material,
    the_plan: journal.Plan,
    backend: LLMBackend,
) -> Job[dict[str, Any]]:
    def body(report: ProgressFn, token: CancelToken) -> dict[str, Any]:
        return regenerate(store, session_id, base, index, instruction, material, the_plan,
                          backend, progress=report, token=token)  # fmt: skip

    return Job("journal", body)


# ----------------------------------------------------------------------------- facts


def facts(store: SessionStore, session_id: str, file: str) -> list[dict[str, Any]]:
    """The facts a draft could cite (those of its run's material), without the fields only the
    validator needs; then the rows of the condensed log, as facts of kind ``log``."""
    entry = entry_of(store, session_id, file)
    material = drafts.read_material(store, session_id, entry["material"]) or {}
    found = [
        {k: v for k, v in f.items() if k not in PROMPT_SKIP} for f in material.get("facts") or []
    ]
    rows = [
        {"id": r["id"], "kind": "log", "at": _clock(r["offset_s"]), "text": r["text"]}
        | ({"reloaded": True} if r["undone"] else {})
        for r in material.get("log") or []
    ]
    return found + rows

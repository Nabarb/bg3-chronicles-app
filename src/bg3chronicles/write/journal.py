"""Writing a session's journal (M2-09): the chronicle, then the chapter from the chronicle.

The instructions are Jinja templates in ``templates/`` (``<kind>.<language>.md.j2``, each with
a ``system`` and a ``user`` block), versioned as a set by :data:`TEMPLATE_VERSION`; every draft
records the version it was written with. The journal's language is the campaign's
(``journal_language``), not the interface's.

A **plan** says what a run will send: one request per step, its tokens, and the most it can
cost with the backend chosen in the settings. When the material does not fit the backend's
budget (:data:`BUDGET`, small for a local Ollama model) the transcript is first split into
blocks, each summarised on its own; the chronicle and the chapter are then written from the
summaries (risk R7). A paid run needs the user's confirmation of the estimate.

The prompt package backend cannot chain steps: it writes one package per note
(:func:`write_package`), and the reply pasted into it becomes a draft (:func:`import_reply`).
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import jinja2

from bg3chronicles.campaign.config import CampaignConfig
from bg3chronicles.jobs import CancelToken, Job, ProgressFn, no_progress
from bg3chronicles.sessions import transcript as tr_mod
from bg3chronicles.sessions.store import SessionStore
from bg3chronicles.write import drafts, moments, package, passages, pricing, sources, styles
from bg3chronicles.write.drafts import Kind
from bg3chronicles.write.llm import LLMBackend, Prompt, Reply
from bg3chronicles.write.material import Material

TEMPLATES = Path(__file__).resolve().parent / "templates"
# bump when a template changes; the test of the hash below fails until it is bumped
TEMPLATE_VERSION = 10
Language = Literal["it", "en"]
LANGUAGES: tuple[Language, ...] = ("it", "en")
Step = Literal["blocco", "cronaca", "racconto", "sezione"]

# input tokens per request; above it the transcript is summarised block by block
BUDGET: dict[pricing.Provider, int] = {
    "anthropic": 150_000,
    "openai": 150_000,
    "ollama": 16_000,  # within llm.OLLAMA_CONTEXT, with room for the reply
    "export": 150_000,
}
# most tokens of the condensed log in a prompt (M4-16): every row of most evenings for the
# chronicle, the scenes for the chapter, the main ones for a small local model
LOG_BUDGET: dict[Kind, int] = {"cronaca": 6_500, "racconto": 4_000}
LOG_BUDGET_LOCAL = 1_500
# reply token limits per step, and what a reply usually takes (for the chapter's estimate)
MAX_REPLY: dict[Step, int] = {
    "blocco": 3_000,
    "cronaca": 8_000,
    "racconto": 10_000,
    "sezione": 4_000,  # one section of a note (M2-11)
}
TYPICAL_CHRONICLE = 3_000
# words in the note names, which the two notes use to link each other
NAME_WORDS = {"it": ("Sessione", "Capitolo"), "en": ("Session", "Chapter")}
_UNSAFE = re.compile(r'[\\/:*?"<>|#^\[\]]+')


class JournalError(Exception):
    """Codes: ``journal_no_snapshot``, ``snapshot_not_extracted``, ``journal_no_chronicle``,
    ``journal_not_confirmed``, ``journal_no_package``, ``journal_reply_empty``."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


def template_hash() -> str:
    """SHA-256 of every template file, to notice a change without a version bump."""
    h = hashlib.sha256()
    for path in sorted(TEMPLATES.glob("*.md.j2")):
        h.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


@functools.cache
def _env() -> jinja2.Environment:
    """One for the app: it keeps the compiled templates."""
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATES),
        autoescape=False,  # Markdown, not HTML
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
        undefined=jinja2.StrictUndefined,
    )
    env.globals["passage"] = passages.mark
    return env


def roman(n: int) -> str:
    out = ""
    for value, digits in (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    ):
        while n >= value:
            out, n = out + digits, n - value
    return out


def note_names(material: Material, language: Language) -> dict[str, str]:
    """The file names (without ``.md``) of the two notes, so each can link the other."""
    return names(material.session, material.state.get("place"), language)


def names(session: dict[str, Any], place: str | None, language: Language) -> dict[str, str]:
    """The note names of a session (``number``, ``played_on``) whose party ended in ``place``;
    the exports (M2-12) use them too."""
    s = session
    session_word, chapter_word = NAME_WORDS[language]
    place = " ".join(_UNSAFE.sub(" ", place or "").split())
    tail = f" - {place}" if place else ""
    return {
        "cronaca": f"{s['played_on']} {session_word} {s['number']:02d}{tail}",
        "racconto": f"{s['played_on']} {chapter_word} {roman(s['number'])}{tail}",
    }


def render(
    step: Step,
    language: Language,
    material: Material,
    *,
    transcript: str | None = None,
    summaries: list[str] | None = None,
    chronicle: str | None = None,
    block: tuple[int, int] | None = None,
    style: styles.Style = styles.BUILTIN[styles.DEFAULT],
    provider: pricing.Provider = "anthropic",
    marked: bool = False,
    **extra: Any,
) -> Prompt:
    """The prompt of one step. ``sezione`` (one section of a note, M2-11) has no system block of
    its own: it takes the one of its note, ``extra["kind"]``. ``style`` sets the tone (M4-11),
    with the passages the user wrote (M4-15); ``provider`` how much of the log and, for the
    chapter, of the facts there is room for. ``marked`` keeps the marks of the passages."""
    env = _env()
    kind: Kind = "racconto" if "racconto" in (step, extra.get("kind")) else "cronaca"
    local = provider == "ollama"
    room = LOG_BUDGET_LOCAL if local else LOG_BUDGET[kind]
    tpl = env.get_template(f"{step}.{language}.md.j2")
    values = {
        "session": material.session,
        "table": material.table,
        "facts_json": material.facts_json(brief=local and (step == "blocco" or kind == "racconto")),
        "log": material.log_text(room) if step != "blocco" else None,
        "combats": any(f["kind"] == "combat" for f in material.facts),
        "previous": material.previous,
        "previous_highlights": material.previous_highlights if style.options.callbacks else [],
        "style": style.options,
        "moments": step == "cronaca",  # not when one section is written again (M4-09)
        "transcript": transcript,
        "summaries": summaries,
        "chronicle": chronicle,
        "chapter": roman(material.session["number"]),
        "names": note_names(material, language),
        "block": {"number": block[0], "total": block[1]} if block else None,
        **extra,
    }

    own = style.texts.get(kind, {}) if step != "blocco" else {}

    def part(t: jinja2.Template, name: str) -> str:
        text = "".join(t.blocks[name](t.new_context(values)))
        if marked:
            return text.strip()
        text = passages.splice(text, {k: p.text for k, p in own.items()},
                               material.session["campaign"], values["chapter"])  # fmt: skip
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    system = (
        tpl if "system" in tpl.blocks else env.get_template(f"{extra['kind']}.{language}.md.j2")
    )
    return Prompt(part(system, "system"), part(tpl, "user"), max_output=MAX_REPLY[step])


# ----------------------------------------------------------------------------- the chapter's frame

# what the app writes around a chapter (M4-15): a style can change every word of its prompt, and
# the exports and the links between the notes still find what they read
FRAME = {
    "it": ("tags: [bg3, campagna, racconto]", "sessione", "capitolo", "data", "luogo",
           "*Cronaca della sessione:*"),
    "en": ("tags: [bg3, campaign, chapter]", "session", "chapter", "date", "place",
           "*Session chronicle:*"),
}  # fmt: skip
_FENCE = re.compile(r"\A```\w*\n(.*)\n```\Z", re.DOTALL)
_FRONTMATTER = re.compile(r"\A---\n.*?\n---[ \t]*(?:\n|\Z)", re.DOTALL)
_LINK = re.compile(
    r"\n\s*(?:-{3,}[ \t]*\n\s*)?"
    r"\*(?:Cronaca della sessione|Session chronicle):?\*:?[ \t]*\[\[[^\]\n]*\]\][ \t]*(?:\n\s*|\Z)"
)


def frame(text: str, material: dict[str, Any], language: Language) -> str:
    """A chapter as the model wrote it, with the session's data before and the link to the
    chronicle after. Its own, from a model that wrote them all the same, go."""
    body = text.replace("\r\n", "\n").strip()
    if m := _FENCE.match(body):
        body = m[1].strip()
    body = _LINK.sub("\n\n", _FRONTMATTER.sub("", body)).strip()
    body = re.sub(r"\n\s*-{3,}\Z", "", body)
    s, place = material["session"], (material.get("state") or {}).get("place")
    tags, session, chapter, date, where, link = FRAME[language]
    number = roman(s["number"])
    if not body.startswith("# "):
        body = f"# {NAME_WORDS[language][1]} {number}\n\n{body}"
    head = [tags, f"{session}: {s['number']}", f"{chapter}: {number}", f"{date}: {s['played_on']}"]
    if place:
        plain = re.fullmatch(r"\w[\w '.,()-]*", place)
        head.append(f"{where}: {place if plain else json.dumps(place, ensure_ascii=False)}")
    chronicle = names(s, place, language)["cronaca"]
    return "\n".join(["---", *head, "---", body, "", "---", f"{link} [[{chronicle}]]"]) + "\n"


# ----------------------------------------------------------------------------- plan


@dataclass(frozen=True)
class StepPlan:
    step: Step
    input_tokens: int
    output_tokens: int  # at most


@dataclass
class Plan:
    provider: pricing.Provider
    model: str | None
    language: Language
    kinds: tuple[Kind, ...]
    blocks: list[list[dict[str, Any]]]  # transcript events per block; empty if it fits
    steps: list[StepPlan] = field(default_factory=list)
    style: styles.Style = styles.BUILTIN[styles.DEFAULT]

    @property
    def input_tokens(self) -> int:
        return sum(s.input_tokens for s in self.steps)

    @property
    def output_tokens(self) -> int:
        return sum(s.output_tokens for s in self.steps)

    @property
    def cost_usd(self) -> float | None:
        """The most the run can cost; None when the model has no price."""
        p = pricing.price(self.provider, self.model or "")
        if p is None:
            return None
        return round(sum(pricing.cost(p, s.input_tokens, s.output_tokens) for s in self.steps), 4)

    @property
    def needs_confirmation(self) -> bool:
        cost = self.cost_usd
        return cost is None or cost > 0

    def to_json(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "language": self.language,
            "style": self.style.id,
            "kinds": list(self.kinds),
            "blocks": len(self.blocks),
            "steps": [
                {"step": s.step, "input_tokens": s.input_tokens, "output_tokens": s.output_tokens}
                for s in self.steps
            ],
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": self.cost_usd,
            "needs_confirmation": self.needs_confirmation,
            "prices_checked": pricing.PRICES_CHECKED,
        }


def split(material: Material, budget: int) -> list[list[dict[str, Any]]]:
    """Transcript events in blocks of at most ``budget`` tokens each, cut between events."""
    blocks: list[list[dict[str, Any]]] = [[]]
    size = 0
    for e in material.events:
        n = pricing.tokens(material.transcript_text([e])) + 1
        if blocks[-1] and size + n > budget:
            blocks.append([])
            size = 0
        blocks[-1].append(e)
        size += n
    return [b for b in blocks if b]


def plan(
    material: Material,
    provider: pricing.Provider,
    model: str | None,
    language: Language,
    kinds: tuple[Kind, ...] = drafts.KINDS,
    chronicle: str | None = None,
    style: styles.Style = styles.BUILTIN[styles.DEFAULT],
) -> Plan:
    """What a run sends. ``chronicle`` is the existing chronicle when only the chapter is
    written."""
    budget = BUDGET[provider]
    transcript = material.transcript_text() if material.has_transcript else None
    whole = render("cronaca", language, material, transcript=transcript, style=style,
                   provider=provider)  # fmt: skip
    blocks: list[list[dict[str, Any]]] = []
    if transcript and provider != "export" and pricing.tokens(whole.text()) > budget:
        empty = pricing.tokens(
            render(
                "blocco", language, material, transcript="", block=(1, 1), provider=provider
            ).text()
        )
        blocks = split(material, max(1_000, budget - empty - MAX_REPLY["blocco"]))
    out = Plan(provider, model, language, kinds, blocks, style=style)
    summaries: list[str] | None = None
    if blocks:
        for i, b in enumerate(blocks, 1):
            p = render(
                "blocco",
                language,
                material,
                transcript=material.transcript_text(b),
                block=(i, len(blocks)),
                provider=provider,
            )
            out.steps.append(StepPlan("blocco", pricing.tokens(p.text()), p.max_output))
        # a summary is as long as its reply at most
        summaries = ["x" * int(MAX_REPLY["blocco"] * pricing.CHARS_PER_TOKEN)] * len(blocks)
        transcript = None
    if "cronaca" in kinds:
        p = render("cronaca", language, material, transcript=transcript, summaries=summaries,
                   style=style, provider=provider)  # fmt: skip
        out.steps.append(StepPlan("cronaca", pricing.tokens(p.text()), p.max_output))
    if "racconto" in kinds:
        guess = chronicle or "x" * int(TYPICAL_CHRONICLE * pricing.CHARS_PER_TOKEN)
        p = render(
            "racconto",
            language,
            material,
            transcript=transcript,
            summaries=summaries,
            chronicle=guess,
            style=style,
            provider=provider,
        )
        out.steps.append(StepPlan("racconto", pricing.tokens(p.text()), p.max_output))
    return out


# shown in a preview in place of what is only written during the run
PENDING = {
    "it": {
        "chronicle": "(qui andrà la cronaca di questa sessione, appena scritta)",
        "summary": "(qui andrà il riassunto di questo blocco della trascrizione)",
    },
    "en": {
        "chronicle": "(this session's chronicle will go here, once written)",
        "summary": "(this transcript block's summary will go here)",
    },
}


def preview(
    material: Material,
    provider: pricing.Provider,
    model: str | None,
    language: Language,
    kind: Kind,
    chronicle: str | None,
    style: styles.Style,
) -> dict[str, Any]:
    """The whole prompt of one note, before spending anything (M4-11). ``pending`` says what is
    only known during the run and has a placeholder in its place."""
    blocks = plan(material, provider, model, language, (kind,), chronicle, style).blocks
    words, pending = PENDING[language], []
    if blocks:
        pending.append("summaries")
    if kind == "racconto" and chronicle is None:
        pending.append("chronicle")
    p = render(
        kind,
        language,
        material,
        transcript=material.transcript_text() if material.has_transcript and not blocks else None,
        summaries=[words["summary"]] * len(blocks) or None,
        chronicle=chronicle or words["chronicle"],
        style=style,
        provider=provider,
    )
    return {
        "kind": kind,
        "style": style.id,
        "system": p.system,
        "user": p.user,
        "input_tokens": pricing.tokens(p.text()),
        "pending": pending,
    }


# ----------------------------------------------------------------------------- run


# what each running journal job has written so far, for the interface, by campaign folder and
# session id (two campaigns can both have a session 05, M3-06)
_partial: dict[tuple[str, str], dict[str, Any]] = {}
_partial_lock = threading.Lock()


def partial_key(store: SessionStore, session_id: str) -> tuple[str, str]:
    return os.path.normcase(os.path.abspath(store.root)), session_id


def partial(store: SessionStore, session_id: str) -> dict[str, Any] | None:
    with _partial_lock:
        found = _partial.get(partial_key(store, session_id))
        # the note alone: the moments after it are shown once they are checked (M4-09)
        return {**found, "text": found["text"].split("<highlights>")[0]} if found else None


def _cost(provider: pricing.Provider, model: str | None, replies: list[Reply]) -> float | None:
    p = pricing.price(provider, model or "")
    if p is None:
        return None
    return round(sum(pricing.cost(p, r.input_tokens, r.output_tokens) for r in replies), 4)


def run(
    store: SessionStore,
    session_id: str,
    material: Material,
    the_plan: Plan,
    backend: LLMBackend,
    *,
    progress: ProgressFn = no_progress,
    token: CancelToken | None = None,
    on_text: Callable[[Step, str], None] | None = None,
) -> list[dict[str, Any]]:
    """Write the drafts of ``the_plan``; returns their index entries."""
    token = token or CancelToken()
    lang = the_plan.language
    chronicle = None
    if "cronaca" not in the_plan.kinds:
        chronicle = drafts.latest_text(store, session_id, "cronaca")
        if chronicle is None:
            raise JournalError("journal_no_chronicle")
    number, material_file = drafts.start_run(store, session_id, material.to_json())
    total, done = len(the_plan.steps), 0
    key = partial_key(store, session_id)

    def ask(step: Step, prompt: Prompt) -> Reply:
        nonlocal done
        progress(step, done, total)
        with _partial_lock:
            _partial[key] = {"step": step, "text": ""}

        def piece(text: str) -> None:
            with _partial_lock:
                _partial[key]["text"] += text
            if on_text:
                on_text(step, text)

        reply = backend.write(prompt, piece, token)
        done += 1
        progress(step, done, total)
        return reply

    info = {
        "run": number,
        "template_version": TEMPLATE_VERSION,
        "language": lang,
        "provider": the_plan.provider,
        "material": material_file,
        "style": the_plan.style.record(),
    }
    entries: list[dict[str, Any]] = []
    try:
        transcript = material.transcript_text() if material.has_transcript else None
        summaries: list[str] | None = None
        used: list[Reply] = []
        if the_plan.blocks:
            summaries = []
            for i, b in enumerate(the_plan.blocks, 1):
                prompt = render(
                    "blocco",
                    lang,
                    material,
                    transcript=material.transcript_text(b),
                    block=(i, len(the_plan.blocks)),
                    provider=the_plan.provider,
                )
                reply = ask("blocco", prompt)
                used.append(reply)
                summaries.append(reply.text.strip())
            info["summaries"] = drafts.write_material(
                store, session_id, number, {"summaries": summaries}, "summaries"
            )
            transcript = None

        def save(kind: Kind, replies: list[Reply]) -> dict[str, Any]:
            last = replies[-1]
            note = last.text
            proposed: dict[str, Any] = {}
            if kind == "cronaca":
                note, proposed = moments.extract(store, session_id, note, material.to_json())
            else:
                note = frame(note, material.to_json(), lang)
            checked = _checked(kind, note, material.to_json())
            return drafts.add(
                store,
                session_id,
                kind,
                note,
                **info,
                model=last.model,
                input_tokens=sum(r.input_tokens for r in replies),
                output_tokens=sum(r.output_tokens for r in replies),
                cost_usd=_cost(the_plan.provider, the_plan.model, replies),
                truncated=last.truncated,
                seconds=round(sum(r.seconds for r in replies), 1),
                **checked,
                **proposed,
            )

        if "cronaca" in the_plan.kinds:
            prompt = render("cronaca", lang, material, transcript=transcript, summaries=summaries,
                            style=the_plan.style, provider=the_plan.provider)  # fmt: skip
            reply = ask("cronaca", prompt)
            entries.append(save("cronaca", [*used, reply]))  # block summaries count here
            chronicle = moments.split(reply.text)[0]
        if "racconto" in the_plan.kinds:
            prompt = render(
                "racconto",
                lang,
                material,
                transcript=transcript,
                summaries=summaries,
                chronicle=chronicle,
                style=the_plan.style,
                provider=the_plan.provider,
            )
            reply = ask("racconto", prompt)
            entries.append(
                save("racconto", [reply] if "cronaca" in the_plan.kinds else [*used, reply])
            )
    finally:
        with _partial_lock:
            _partial.pop(key, None)
    return entries


def job(
    store: SessionStore, session_id: str, material: Material, the_plan: Plan, backend: LLMBackend
) -> Job[list[dict[str, Any]]]:
    def body(report: ProgressFn, token: CancelToken) -> list[dict[str, Any]]:
        return run(store, session_id, material, the_plan, backend, progress=report, token=token)

    return Job("journal", body)


# ----------------------------------------------------------------------------- prompt package


def _package_name(kind: Kind, number: int) -> str:
    return f"package.{kind}.v{number:03d}"


def latest_package(store: SessionStore, session_id: str, kind: Kind) -> Path | None:
    found = sorted(drafts.folder(store, session_id).glob(f"package.{kind}.v*"))
    return found[-1] if found else None


def write_package(
    store: SessionStore,
    session_id: str,
    material: Material,
    kind: Kind,
    language: Language,
    ui: Language,
    style: styles.Style = styles.BUILTIN[styles.DEFAULT],
) -> dict[str, Any]:
    """Write the prompt package of one note; the chapter needs a chronicle first."""
    chronicle = None
    if kind == "racconto":
        chronicle = drafts.latest_text(store, session_id, "cronaca")
        if chronicle is None:
            raise JournalError("journal_no_chronicle")
    transcript = material.transcript_text() if material.has_transcript else None
    prompt = render(kind, language, material, transcript=transcript, chronicle=chronicle,
                    style=style)  # fmt: skip
    # the style too: the reply comes back later, maybe after the campaign changed its own
    data = {**material.to_json(), "style": style.record()}
    number, _ = drafts.start_run(store, session_id, data)
    folder = drafts.folder(store, session_id) / _package_name(kind, number)
    files = package.write(prompt, folder, ui)
    return {
        "kind": kind,
        "folder": str(folder),
        "files": files,
        "input_tokens": pricing.tokens(prompt.text()),
    }


def import_reply(
    store: SessionStore, session_id: str, kind: Kind, language: Language
) -> dict[str, Any]:
    """Save the reply pasted into the latest package of ``kind`` as a draft."""
    folder = latest_package(store, session_id, kind)
    if folder is None:
        raise JournalError("journal_no_package", kind=kind)
    text = package.read_reply(folder)
    if text is None:
        raise JournalError("journal_reply_empty", file=str(folder / package.REPLY))
    number = int(folder.name.rsplit(".v", 1)[1])
    return save_reply(store, session_id, kind, text, run=number, provider="export",
                      material=f"material.v{number:03d}.json", language=language)  # fmt: skip


def save_reply(
    store: SessionStore,
    session_id: str,
    kind: Kind,
    text: str,
    *,
    run: int,
    material: str,
    language: Language,
    provider: Literal["export", "mcp"],
) -> dict[str, Any]:
    """Save a note written outside the app, from the prompt package or by an MCP client
    (M4-13), as a draft of the run whose material it was written from."""
    data = drafts.read_material(store, session_id, material)
    proposed: dict[str, Any] = {}
    if kind == "cronaca":
        text, proposed = moments.extract(store, session_id, text, data)
    elif data is not None:
        text = frame(text, data, language)
    return drafts.add(
        store,
        session_id,
        kind,
        text,
        run=run,
        template_version=TEMPLATE_VERSION,
        language=language,
        provider=provider,
        material=material,
        model=None,
        input_tokens=None,
        output_tokens=None,
        cost_usd=None,
        truncated=False,
        style=styles.recorded((data or {}).get("style")).record(),
        **_checked(kind, text, data),
        **proposed,
    )


# ----------------------------------------------------------------------------- sources (M2-10)


def _checked(kind: Kind, text: str, material: dict[str, Any] | None) -> dict[str, Any]:
    """The sources summary a chronicle draft keeps in the index; nothing for a chapter."""
    if kind != "cronaca" or material is None:
        return {}
    return {"sources": sources.check(text, *sources.material_ids(material)).summary()}


def report(store: SessionStore, session_id: str, file: str) -> sources.Report:
    """The sources of a chronicle draft, checked against the material of its run."""
    entry = next((d for d in drafts.index(store, session_id) if d["file"] == file), None)
    if entry is None:
        raise FileNotFoundError(file)
    if entry["kind"] != "cronaca":
        raise JournalError("sources_chronicle_only")
    material = drafts.read_material(store, session_id, entry["material"])
    if material is None:
        raise JournalError("sources_no_material", file=entry["material"])
    lines, facts = sources.material_ids(material)
    if "lines" not in material:  # written before M2-10: the transcript as it is now
        merged = tr_mod.read_merged(store, session_id) or {}
        lines = [ln["id"] for ln in merged.get("lines") or [] if ln.get("id")]
    return sources.check(drafts.read(store, session_id, file), lines, facts)


def language_for(cfg: CampaignConfig | None, ui: str | None) -> Language:
    """The campaign's journal language, else the interface's, else Italian."""
    for value in (cfg.journal_language if cfg else None, ui):
        for lang in LANGUAGES:
            if value == lang:
                return lang
    return "it"

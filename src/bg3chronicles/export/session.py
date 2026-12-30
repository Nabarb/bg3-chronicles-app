"""Exports of a session (M2-12): into the campaign's export folder (an Obsidian vault) and as
posts for Discord.

Every export is shown before it is written: its files, relative to the export folder, whether
they already exist, and their text. Folder names and labels follow the journal's language:

    <journal>/<transcripts>/<date> <Session NN> - <Transcript>.md   # corrected, no AI needed
    <journal>/<transcripts>/<date> <Session NN> - <Transcript>.srt
    <journal>/<chronicles>/<chronicle name>.md
    <journal>/<story>/<chapter name>.md
    <journal>/<saves>/...                                           # the M1-19 note of "after"
    <journal>/HTML/<date> <Session NN>.html                         # chronicle and chapter
    <journal>/<Campaign log>.md                                     # its row in the table (M2-13)

The transcript note gives every line an Obsidian block id (``^L0123``), so the exported
chronicle's citations become links to the line they cite. Discord gets the chapter (or the
chronicle, without its citations) in posts of at most 2000 characters, cut between
paragraphs, then lines, then sentences, then words.
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from bg3chronicles.campaign import CampaignConfig
from bg3chronicles.export import html, registry
from bg3chronicles.export.markdown import ExportError, _safe_name, render_note
from bg3chronicles.i18n import t
from bg3chronicles.sessions import transcript as tr_mod
from bg3chronicles.sessions.store import SessionStore
from bg3chronicles.write import drafts, journal, material, sources

Item = Literal["transcript", "cronaca", "racconto", "saves", "html", "registro"]
ITEMS: tuple[Item, ...] = ("transcript", "cronaca", "racconto", "saves", "html", "registro")
DISCORD_LIMIT = 2000
_CITATION = re.compile(r"[\[(]\s*((?:[LFE]\d+(?:\s*[-–]\s*[LFE]?\d+)?\s*[,;]?\s*)+)[\])]")  # noqa: RUF001
_LINE_ID = re.compile(r"\b(L)0*(\d+)\b")
_WIKILINK = re.compile(r"\[\[([^\]|]*\|)?([^\]]*)\]\]")


@dataclass
class File:
    relative: str  # "/" separated, under the export folder
    text: str | None = None  # what to write; None for a copy
    copy: Path | None = None  # a file to copy
    merge: bool = False  # an existing file updated in place, not replaced


@dataclass
class Export:
    item: Item
    files: list[File] = field(default_factory=list)
    missing: str | None = None  # why it cannot be made: an error code
    preview: str = ""  # the main text, as written
    change: str | None = None  # the campaign log: created, added, updated, unchanged

    @property
    def available(self) -> bool:
        return self.missing is None


def _clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _front(tags: list[str], **fields: Any) -> str:
    lines = ["---", f"tags: [{', '.join(tags)}]"]
    lines += [f"{k}: {v}" for k, v in fields.items() if v is not None]
    return "\n".join([*lines, "---"])


# ----------------------------------------------------------------------------- transcript


def transcript_name(session: dict[str, Any], language: journal.Language) -> str:
    word = journal.NAME_WORDS[language][0]
    title = t("export_transcript_title", language)
    return _safe_name(f"{session['played_on']} {word} {session['number']:02d} - {title}")


def transcript_note(
    merged: dict[str, Any],
    session: dict[str, Any],
    language: journal.Language,
    links: dict[str, str],
) -> str:
    """The corrected transcript as an Obsidian note: one list item per line, with the line's
    id as its block id."""
    word = journal.NAME_WORDS[language][0]
    lines = merged.get("lines") or []
    corrected = sum(1 for ln in lines if ln.get("original") is not None)
    head = [
        _front(
            [*t("export_tags", language).split(","), t("export_tag_transcript", language)],
            **{
                t("export_field_session", language): session["number"],
                t("export_field_date", language): session["played_on"],
            },
        ),
        f"# {word} {session['number']:02d} — {t('export_transcript_title', language)}",
    ]
    if links:
        head.append(" · ".join(f"**{label}:** [[{name}]]" for label, name in links.items()))
    head.append("> " + t("export_transcript_source", language, lines=len(lines),
                         corrected=corrected))  # fmt: skip
    body = [
        f"- `{_clock(ln['start'])}` **{ln.get('player') or ln['username']}:** "
        f"{' '.join(str(ln['text']).split())} ^{ln['id']}"
        for ln in lines
    ]
    return "\n".join([*head, "", *body]) + "\n"


def transcript_srt(merged: dict[str, Any]) -> str:
    """The merged transcript as subtitles, each with who speaks."""
    segments = [
        {"start": ln["start"], "end": ln["end"],
         "text": f"{ln.get('player') or ln['username']}: {ln['text']}"}
        for ln in merged.get("lines") or []
    ]  # fmt: skip
    return tr_mod.srt(segments)


# ----------------------------------------------------------------------------- notes


def link_sources(text: str, note: str, ids: list[str]) -> str:
    """The chronicle's citations of transcript lines as links to their block in the transcript
    note: ``[L0123, F07]`` becomes ``([[note#^L0123|L0123]], F07)``. Ids the transcript does
    not have stay as they are."""
    by_number = {k: i for i in ids if (k := sources.key(i))}

    def one(m: re.Match[str]) -> str:
        found = by_number.get((m.group(1), int(m.group(2))))
        return f"[[{note}#^{found}|{found}]]" if found else m.group(0)

    def group(m: re.Match[str]) -> str:
        linked = _LINE_ID.sub(one, m.group(1).strip())
        return f"({linked})" if "[[" in linked else m.group(0)

    return _CITATION.sub(group, text)


def plain(text: str, *, citations: bool = True) -> str:
    """A note for places without wikilinks: no frontmatter, links as their label, and
    optionally without citations."""
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            lines = lines[end + 1 :]
    out = "\n".join(lines)
    out = _WIKILINK.sub(r"\2", out)
    if not citations:
        out = re.sub(r"[ \t]*" + _CITATION.pattern, "", out)
    out = re.sub(r"(?m)^\s*(-{3,}|\*{3,}|_{3,})\s*$\n?", "", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def discord(text: str, limit: int = DISCORD_LIMIT) -> list[str]:
    """Posts of at most ``limit`` characters, cut at the largest unit that fits: paragraphs,
    lines, sentences, words, characters."""

    def pieces(block: str, level: int) -> list[str]:
        if len(block) <= limit:
            return [block]
        seps = ["\n\n", "\n", r"(?<=[.!?…»])\s+", r"\s+"]
        if level == len(seps):
            return [block[i : i + limit] for i in range(0, len(block), limit)]
        parts = [p for p in re.split(seps[level], block) if p.strip()]
        joiner = "\n\n" if level == 0 else "\n" if level == 1 else " "
        out: list[str] = []
        for part in parts:
            for p in pieces(part, level + 1):
                if out and len(out[-1]) + len(joiner) + len(p) <= limit:
                    out[-1] += joiner + p
                else:
                    out.append(p)
        return out

    text = text.strip()
    return pieces(text, 0) if text else []


# ----------------------------------------------------------------------------- the exports


def _folder(language: journal.Language, key: str) -> str:
    return f"{t('export_folder_journal', language)}/{t(key, language)}"


def build(
    store: SessionStore,
    session_id: str,
    cfg: CampaignConfig | None,
    language: journal.Language,
    picked: dict[str, str] | None = None,
) -> dict[Item, Export]:
    """Every export of a session, with its text; ``picked`` chooses a draft file per kind
    (default: the latest)."""
    session = store.get(session_id)
    names = journal.names(session, material.after_place(store, session), language)
    merged = tr_mod.read_merged(store, session_id)
    texts: dict[str, tuple[str, str] | None] = {}  # kind -> (file, text)
    for kind in drafts.KINDS:
        file = (picked or {}).get(kind) or (drafts.latest(store, session_id, kind) or {}).get(
            "file"
        )
        try:
            texts[kind] = (file, drafts.read(store, session_id, file)) if file else None
        except OSError as err:
            raise ExportError("draft_not_found", file=file) from err
    out: dict[Item, Export] = {}

    tname = transcript_name(session, language)
    ex = out["transcript"] = Export("transcript")
    if merged is None:
        ex.missing = "merged_missing"
    else:
        links = {
            t(f"export_label_{kind}", language): names[kind] for kind in drafts.KINDS
            if texts[kind]
        }  # fmt: skip
        ex.preview = transcript_note(merged, session, language, links)
        base = f"{_folder(language, 'export_folder_transcripts')}/{tname}"
        ex.files = [File(f"{base}.md", ex.preview), File(f"{base}.srt", transcript_srt(merged))]

    ids = [ln["id"] for ln in (merged or {}).get("lines") or []]
    for kind, folder in (("cronaca", "export_folder_chronicles"),
                         ("racconto", "export_folder_story")):  # fmt: skip
        ex = out[kind] = Export(kind)
        found = texts[kind]
        if found is None:
            ex.missing = "journal_no_chronicle" if kind == "cronaca" else "export_no_chapter"
            continue
        text = found[1]
        if kind == "cronaca" and merged is not None:
            text = link_sources(text, tname, ids)
        ex.preview = text
        ex.files = [File(f"{_folder(language, folder)}/{_safe_name(names[kind])}.md", text)]

    ex = out["saves"] = Export("saves")
    after = session.get("snapshot_after")
    if not after:
        ex.missing = "journal_no_snapshot"
    else:
        try:
            note = render_note(store.snapshots, after, cfg, language, include_portraits=True)
        except ExportError as err:
            ex.missing = err.code
        else:
            snap = store.snapshots.path(after)
            ex.preview = note.markdown
            ex.files = [File(note.note, note.markdown), File(note.data, copy=snap / "state.json")]
            ex.files += [File(dest, copy=snap / src) for src, dest in note.portraits]

    ex = out["html"] = Export("html")
    notes = [found[1] for kind in drafts.KINDS if (found := texts[kind])]
    if not notes:
        ex.missing = "journal_no_chronicle"
    else:
        word = journal.NAME_WORDS[language][0]
        title = f"{word} {session['number']:02d}" + (f" — {session['label']}"
                                                     if session.get("label") else "")  # fmt: skip
        ex.preview = html.page(
            title, notes, language, t("export_html_footer", language, date=session["played_on"])
        )
        name = _safe_name(f"{session['played_on']} {title}")
        ex.files = [File(f"{t('export_folder_journal', language)}/HTML/{name}.html", ex.preview)]

    def link(item: Item, target: str) -> str | None:
        return f"[[{target}]]" if out[item].available else None

    ex = out["registro"] = Export("registro")
    log = registry.name(language)
    path = Path(cfg.export_dir) / log if cfg and cfg.export_dir else None
    try:
        current = path.read_bytes().decode("utf-8") if path and path.is_file() else None
    except (OSError, UnicodeDecodeError) as err:
        raise ExportError("registry_unreadable", path=str(path), detail=repr(err)) from err
    saves = out["saves"].files[0].relative.rsplit("/", 1)[-1][:-3] if out["saves"].files else ""
    text, ex.change = registry.update(current, {
        "number": str(session["number"]), "date": session["played_on"],
        "place": material.after_place(store, session),
        "transcript": link("transcript", tname), "cronaca": link("cronaca", names["cronaca"]),
        "racconto": link("racconto", names["racconto"]), "saves": link("saves", saves),
    }, language)  # fmt: skip
    ex.preview = registry.section(text)
    ex.files = [File(log, text, merge=True)]
    return out


def discord_posts(
    store: SessionStore, session_id: str, kind: drafts.Kind, file: str | None = None
) -> list[str]:
    """A note as Discord posts: the chapter as it is, the chronicle without its citations."""
    file = file or (drafts.latest(store, session_id, kind) or {}).get("file")
    if not file:
        raise ExportError("journal_no_chronicle" if kind == "cronaca" else "export_no_chapter")
    try:
        text = drafts.read(store, session_id, file)
    except OSError as err:
        raise ExportError("draft_not_found", file=file) from err
    return discord(plain(text, citations=kind != "cronaca"))


def write(
    store: SessionStore,
    session_id: str,
    cfg: CampaignConfig | None,
    language: journal.Language,
    items: list[Item],
    *,
    overwrite: bool = False,
    picked: dict[str, str] | None = None,
) -> list[Path]:
    """Write the chosen exports; nothing is written when one of their files exists, unless
    ``overwrite``."""
    if not cfg or not cfg.export_dir:
        raise ExportError("no_export_dir")
    root = Path(cfg.export_dir)
    built = build(store, session_id, cfg, language, picked)
    chosen = [built[i] for i in ITEMS if i in items]
    for ex in chosen:
        if ex.missing:
            raise ExportError("export_unavailable", item=ex.item, reason=ex.missing)
    files = [f for ex in chosen for f in ex.files]
    existing = [str(root / f.relative) for f in files
                if not f.merge and (root / f.relative).exists()]  # fmt: skip
    if existing and not overwrite:
        raise ExportError("export_exists", path=existing[0])
    written: list[Path] = []
    for f in files:
        path = root / f.relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if f.copy is not None:
            shutil.copyfile(f.copy, path)
        else:
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_bytes((f.text or "").encode("utf-8"))
            os.replace(tmp, path)
        written.append(path)
    return written


def targets(root: str | None, ex: Export) -> list[dict[str, Any]]:
    """Where an export's files go, and whether they exist."""
    out = []
    for f in ex.files:
        path = Path(root) / f.relative if root else None
        out.append({"relative": f.relative, "path": str(path) if path else None,
                    "exists": bool(path and path.exists()), "merge": f.merge})  # fmt: skip
    return out

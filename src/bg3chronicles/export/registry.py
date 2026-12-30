"""The campaign log's table of sessions (M2-13): one row per session, added or updated in place.

The log is a note the players also edit by hand (party, relations, open questions), so only the
table under the "Sessions" heading changes, and in it only the row of one session. Columns are
found by their header, in either language; a column the app doesn't know keeps its cells, and a
cell the app has no value for keeps what it had. Rows stay ordered by session number.
"""

from __future__ import annotations

import re
from typing import Literal

from bg3chronicles.i18n import t
from bg3chronicles.write import journal

Column = Literal["number", "date", "place", "transcript", "cronaca", "racconto", "saves"]
Change = Literal["created", "added", "updated", "unchanged"]
COLUMNS: tuple[Column, ...] = ("number", "date", "place", "cronaca", "racconto", "saves")
HEADERS: dict[str, Column] = {
    "#": "number", "n": "number", "n.": "number", "nr": "number", "sessione": "number",
    "session": "number", "data": "date", "date": "date", "luogo": "place", "place": "place",
    "trascrizione": "transcript", "transcript": "transcript", "cronaca": "cronaca",
    "chronicle": "cronaca", "racconto": "racconto", "capitolo": "racconto", "chapter": "racconto",
    "narrative": "racconto", "story": "racconto", "salvataggio": "saves",
    "salvataggi": "saves", "save": "saves", "saves": "saves", "save state": "saves",
}  # fmt: skip
SECTIONS = ("sessioni", "sessions")
_ROW = re.compile(r"^\s*\|.*\|\s*$")
_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def _cells(line: str) -> list[str]:
    inner = line.strip()
    inner = inner[1:] if inner.startswith("|") else inner
    inner = inner[:-1] if inner.endswith("|") and not inner.endswith("\\|") else inner
    return [c.strip() for c in re.split(r"(?<!\\)\|", inner)]


def _line(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _number(line: str, at: int | None) -> int | None:
    cells = _cells(line)
    m = re.search(r"\d+", cells[at]) if at is not None and at < len(cells) else None
    return int(m.group()) if m else None


def cell(value: str | None) -> str:
    """A value fit for a table cell: one line, every pipe escaped (a wikilink's alias too, as
    Obsidian wants inside tables)."""
    text = " ".join((value or "").split())
    return re.sub(r"(?<!\\)\|", r"\\|", text)


def name(language: journal.Language) -> str:
    """The log's path under the export folder."""
    return f"{t('export_folder_journal', language)}/{t('registry_note', language)}.md"


def new_note(language: journal.Language) -> str:
    head = [t(f"registry_col_{c}", language) for c in COLUMNS]
    tags = [*t("export_tags", language).split(","), t("registry_tag", language)]
    return "\n".join([
        "---", f"tags: [{', '.join(tags)}]",
        "---", f"# {t('registry_note', language)}", "", f"## {t('registry_section', language)}", "",
        _line(head), _line(["---"] * len(head)), "",
    ])  # fmt: skip


def update(
    text: str | None, values: dict[Column, str | None], language: journal.Language
) -> tuple[str, Change]:
    """The log with the row of the session ``values["number"]`` added or updated."""
    created = text is None
    crlf = text is not None and "\r\n" in text
    lines = (text if text is not None else new_note(language)).replace("\r\n", "\n").split("\n")
    number = int(values["number"] or 0)
    # the section, then the first table in it (made when missing)
    start = next((i for i, ln in enumerate(lines)
                  if re.match(r"^#{1,3}\s+", ln)
                  and ln.lstrip("#").strip().lower() in SECTIONS), None)  # fmt: skip
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", f"## {t('registry_section', language)}", ""]
        start = len(lines) - 2
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^#{1,3}\s", lines[i])),
               len(lines))  # fmt: skip
    head = next((i for i in range(start + 1, end - 1)
                 if _ROW.match(lines[i]) and _RULE.match(lines[i + 1])), None)  # fmt: skip
    if head is None:
        labels = [t(f"registry_col_{c}", language) for c in COLUMNS]
        at = start + 1
        lines[at:at] = ["", _line(labels), _line(["---"] * len(labels))]
        head, end = at + 1, end + 3
    columns = [HEADERS.get(c.lower().strip("* ")) for c in _cells(lines[head])]
    rows = head + 2
    last = rows
    while last < end and _ROW.match(lines[last]):
        last += 1

    key = columns.index("number") if "number" in columns else None
    found = next((i for i in range(rows, last) if _number(lines[i], key) == number), None)
    old = _cells(lines[found]) if found is not None else []
    old += [""] * (len(columns) - len(old))
    na = t("registry_none", language)
    new = []
    for i, col in enumerate(columns):
        value = values.get(col) if col else None
        if col == "number":
            new.append(old[i] or f"{number:02d}")
        elif value:
            new.append(cell(value))
        else:
            new.append(old[i] or (na if col else ""))
    row = _line(new)
    if found is not None:
        change: Change = "unchanged" if _cells(lines[found]) == new else "updated"
        lines[found] = row
    else:
        change = "added"
        later = (i for i in range(rows, last) if (_number(lines[i], key) or 0) > number)
        lines.insert(next(later, last), row)
    out = "\n".join(lines)
    out = out if out.endswith("\n") else out + "\n"
    return (out.replace("\n", "\r\n") if crlf else out), ("created" if created else change)


def section(text: str) -> str:
    """The sessions section of a log, for a preview."""
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines)
                  if re.match(r"^#{1,3}\s+", ln)
                  and ln.lstrip("#").strip().lower() in SECTIONS), 0)  # fmt: skip
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^#{1,3}\s", lines[i])),
               len(lines))  # fmt: skip
    return "\n".join(lines[start:end]).strip()

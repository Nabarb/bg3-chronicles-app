"""Sources of a chronicle (M2-10): which claims cite the material they come from.

The chronicle's template asks every point to end with its sources in square brackets, ids of
transcript lines, of facts and of rows of the condensed log (M4-16): ``[L0123]``, ``[F07]``,
``[L0123, E042, F07]``. The validator
splits a chronicle into claims and checks each one:

- a **claim** is a list item or a paragraph of the note's body, from its first ``##`` section
  on (before it come the title, the header line and the link to the chapter); headings, rules,
  quotes (``>``), code blocks, ``**Label:** [[link]]`` lines, wikilink-only lines and list items
  that only introduce sub-items (ending with ``:``) are not claims;
- a claim is **sourced** when it cites at least one id of the material of its run (the facts and
  the transcript lines the prompt was written from);
- ids the material does not have are **unknown**: the model made them up or mistyped them;
- ``(?)`` marks a claim the model itself found uncertain.

Ids are compared by number, so ``L123`` and ``L0123`` are the same line. A range such as
``L0123-L0130`` cites both ends.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

TARGET = 90.0  # percent of sourced claims a chronicle should reach (M2-10)

_BRACKETS = re.compile(r"\[([^\[\]]*)\]|\(([^()]*)\)")
_ID = re.compile(r"\b([LFE])0*(\d+)\b")
_ITEM = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$")
_UNCERTAIN = re.compile(r"\(\s*\?\s*\)")
_WIKILINK = re.compile(r"\[\[[^\]]*\]\]")
_TABLE_RULE = re.compile(r"^\|?(\s*:?-+:?\s*\|)+\s*(:?-+:?\s*)?$")  # |---|:--:|
_LABEL = re.compile(r"^\*\*[^*]+:\*\*\s*(\[\[[^\]]*\]\])?$")  # **Racconto:** [[...]]


def key(ref: str) -> tuple[str, int] | None:
    """``("L", 123)`` for ``L0123``; None for anything else."""
    m = _ID.fullmatch(ref.strip())
    return (m.group(1), int(m.group(2))) if m else None


def refs(text: str) -> list[str]:
    """The ids cited in brackets or parentheses, as written, in order, without repeats."""
    found: list[str] = []
    for m in _BRACKETS.finditer(_WIKILINK.sub("", text)):
        for ident in _ID.finditer(m.group(1) if m.group(1) is not None else m.group(2)):
            if ident.group(0) not in found:
                found.append(ident.group(0))
    return found


@dataclass
class Claim:
    line: int  # 1-based, in the draft
    section: str | None  # the "##" heading it is under
    text: str
    refs: list[str]
    known: list[str]
    unknown: list[str]
    uncertain: bool

    @property
    def sourced(self) -> bool:
        return bool(self.known)

    def to_json(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "section": self.section,
            "text": self.text,
            "refs": self.refs,
            "unknown": self.unknown,
            "uncertain": self.uncertain,
            "sourced": self.sourced,
        }


@dataclass
class Report:
    claims: list[Claim] = field(default_factory=list)

    @property
    def sourced(self) -> int:
        return sum(1 for c in self.claims if c.sourced)

    @property
    def percent(self) -> float:
        return round(100 * self.sourced / len(self.claims), 1) if self.claims else 0.0

    @property
    def unknown(self) -> list[str]:
        out: list[str] = []
        for c in self.claims:
            out += [r for r in c.unknown if r not in out]
        return out

    def summary(self) -> dict[str, Any]:
        """What the drafts index keeps: counts and percentage."""
        return {
            "claims": len(self.claims),
            "sourced": self.sourced,
            "percent": self.percent,
            "uncertain": sum(1 for c in self.claims if c.uncertain),
            "unknown": len(self.unknown),
        }

    def to_json(self) -> dict[str, Any]:
        return {
            **self.summary(),
            "target": TARGET,
            "unknown_refs": self.unknown,
            "items": [c.to_json() for c in self.claims],
        }


def _blocks(text: str) -> list[tuple[int, str | None, str]]:
    """The claim candidates: (line, section, text), list items with their continuation lines
    and paragraphs joined; every table row but the header is a claim of its own."""
    lines = text.splitlines()
    i = 0
    if lines and lines[0].strip() == "---":  # frontmatter
        i = next((j + 1 for j in range(1, len(lines)) if lines[j].strip() == "---"), len(lines))
    section: str | None = None
    code = False
    out: list[list[Any]] = []  # [line, section, text, open]
    for n in range(i, len(lines)):
        raw = lines[n]
        s = raw.strip()
        if s.startswith("```"):
            code = not code
        if code or not s or s.startswith(("#", ">", "```")) or set(s) <= set("-*_ "):
            if not code and s.startswith("## "):
                section = s[3:].strip()
            if out:
                out[-1][3] = False  # a blank line or a heading closes the block
            continue
        if s.startswith("|"):
            if _TABLE_RULE.match(s):
                if out and out[-1][0] == n and out[-1][2].startswith("|"):
                    out.pop()  # the row above the rule is the header
                continue
            out.append([n + 1, section, s, False])
            continue
        item = _ITEM.match(raw)
        if item:
            out.append([n + 1, section, item.group(2).strip(), True])
        elif out and out[-1][3]:
            out[-1][2] += " " + s  # continuation of an item or a paragraph
        else:
            out.append([n + 1, section, s, True])
    return [(b[0], b[1], b[2]) for b in out]


def _is_claim(text: str) -> bool:
    if _LABEL.match(text):
        return False
    bare = _WIKILINK.sub("", text).strip(" *_·-")
    return bool(bare) and not bare.endswith(":")


def check(text: str, lines: set[str] | list[str], facts: set[str] | list[str]) -> Report:
    """The claims of a chronicle, checked against the ids of its material."""
    known = {k for k in map(key, [*lines, *facts]) if k}
    report = Report()
    blocks = _blocks(text)
    sectioned = any(section for _, section, _ in blocks)
    for line, section, body in blocks:
        if (sectioned and section is None) or not _is_claim(body):
            continue
        cited = refs(body)
        report.claims.append(
            Claim(
                line=line,
                section=section,
                text=body,
                refs=cited,
                known=[r for r in cited if key(r) in known],
                unknown=[r for r in cited if key(r) not in known],
                uncertain=bool(_UNCERTAIN.search(body)),
            )
        )
    return report


def material_ids(material: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The transcript line ids, and those of the facts and the log, of a saved material file."""
    rows = [*(material.get("facts") or []), *(material.get("log") or [])]
    return list(material.get("lines") or []), [r["id"] for r in rows]

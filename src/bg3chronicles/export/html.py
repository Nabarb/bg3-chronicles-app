"""A standalone HTML page from the journal's Markdown (M2-12): no scripts, no external files,
the style inline, so it opens anywhere and can be sent as one file.

Only what the journal templates produce is understood: headings, lists (nested by indent), quotes,
rules, pipe tables, paragraphs, ``**bold**``, ``*italic*``, ``[[wikilinks]]`` (their label as text)
and footnotes (``[^1]``, where the note has them). Everything is escaped first, so a draft cannot
inject markup.
"""

from __future__ import annotations

import html
import re

_ITEM = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_RULE = re.compile(r"^(-{3,}|\*{3,}|_{3,})$")
_FOOTNOTE = re.compile(r"^\[\^([^\]\s]+)\]:\s*(.*)$")
_TABLE_RULE = re.compile(r"^\|?(\s*:?-+:?\s*\|)+\s*(:?-+:?\s*)?$")

STYLE = """
:root { color-scheme: light dark; --text: #2a2119; --muted: #6b5d48; --gold: #8a6a24;
  --bg: #fbf6ec; --line: rgba(138, 106, 36, 0.3); }
@media (prefers-color-scheme: dark) {
  :root { --text: #efe6d6; --muted: #b3a690; --gold: #d4b062; --bg: #1b1612;
    --line: rgba(212, 176, 98, 0.28); } }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 17px/1.6 Georgia, 'Times New Roman', serif; }
main { max-width: 760px; margin: 0 auto; padding: 32px 20px 64px; }
h1, h2, h3, h4 { color: var(--gold); line-height: 1.25; }
h1 { font-size: 1.9em; } h2 { font-size: 1.4em; border-bottom: 1px solid var(--line); }
article + article { margin-top: 48px; padding-top: 24px; border-top: 3px double var(--line); }
blockquote { margin: 1em 0; padding-left: 14px; border-left: 3px solid var(--line);
  color: var(--muted); font-style: italic; }
hr { border: 0; border-top: 1px solid var(--line); margin: 1.5em 0; }
table { border-collapse: collapse; margin: 1em 0; font-size: 0.9em; }
td, th { border: 1px solid var(--line); padding: 4px 8px; text-align: left; }
.foot { color: var(--muted); font-size: 0.85em; margin: 0.4em 0; }
sup { line-height: 0; }
.ref { color: var(--muted); font-size: 0.8em; }
footer { margin-top: 48px; color: var(--muted); font-size: 0.85em; }
""".strip()


def inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"\[\[([^\]|]*\|)?([^\]]*)\]\]", r"\2", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<em>\1</em>", out)
    out = re.sub(r"\[\^([^\]\s]+)\]", r"<sup>\1</sup>", out)
    # the chronicle's citations, quieter than the text
    return re.sub(
        r"\[((?:[LFE]\d+(?:\s*[-–]\s*[LFE]?\d+)?\s*[,;]?\s*)+)\]",  # noqa: RUF001
        r'<span class="ref">[\1]</span>',
        out,
    )


def body(markdown: str) -> str:
    """The HTML of one note, without its frontmatter."""
    lines = markdown.replace("\r\n", "\n").split("\n")
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            lines = lines[end + 1 :]
    out: list[str] = []
    para: list[str] = []
    depth = -1  # open list levels, -1 for none
    table: list[str] = []

    def close_para() -> None:
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    def close_lists(to: int = -1) -> None:
        nonlocal depth
        while depth > to:
            out.append("</li></ul>")
            depth -= 1

    def close_table() -> None:
        if not table:
            return
        rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table]
        head, rest = (rows[0], rows[1:]) if len(rows) > 1 else (None, rows)
        out.append("<table>")
        if head:
            out.append("<tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr>")
        for r in rest:
            out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
        out.append("</table>")
        table.clear()

    for raw in lines:
        s = raw.strip()
        if s.startswith("|"):
            close_para()
            close_lists()
            if not _TABLE_RULE.match(s):
                table.append(s)
            continue
        close_table()
        if not s:
            close_para()
            continue
        item = _ITEM.match(raw)
        if item:
            close_para()
            level = len(item.group(1).replace("\t", "  ")) // 2
            level = min(level, depth + 1)
            if level > depth:  # one level deeper at most
                out.append("<ul><li>")
                depth = level
            else:
                close_lists(level)
                out.append("</li><li>")
            out.append(inline(item.group(2)))
            continue
        if depth >= 0 and raw.startswith((" ", "\t")) and not para:
            out.append(" " + inline(s))  # continuation of an item
            continue
        close_lists()
        if m := _HEADING.match(s):
            close_para()
            level = min(len(m.group(1)), 4)
            out.append(f"<h{level}>{inline(m.group(2))}</h{level}>")
        elif m := _FOOTNOTE.match(s):
            close_para()
            out.append(f'<p class="foot">{inline(f"[^{m.group(1)}] {m.group(2)}")}</p>')
        elif _RULE.match(s):
            close_para()
            out.append("<hr>")
        elif s.startswith(">"):
            close_para()
            out.append(f"<blockquote>{inline(s.lstrip('>').strip())}</blockquote>")
        else:
            para.append(s)
    close_para()
    close_lists()
    close_table()
    return "\n".join(out)


def page(title: str, notes: list[str], language: str, footer: str) -> str:
    """One page with every note as an article."""
    articles = "\n".join(f"<article>\n{body(n)}\n</article>" for n in notes)
    return (
        f'<!DOCTYPE html>\n<html lang="{html.escape(language)}">\n<head>\n<meta charset="utf-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n<style>\n{STYLE}\n</style>\n</head>\n<body>\n"
        f"<main>\n{articles}\n<footer>{html.escape(footer)}</footer>\n</main>\n</body>\n</html>\n"
    )

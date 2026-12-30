"""The campaign log's table of sessions (M2-13): one row added or updated, the rest kept."""

from __future__ import annotations

from typing import Any

from bg3chronicles.export import registry as R

LOG = """---
tags: [bg3, campagna]
---
# Registro della campagna

## La compagnia

| Personaggio | Giocatore |
|---|---|
| **Nab** | nabarb |

## Sessioni

| # | Data | Luogo | Cronaca | Racconto | Note | Salvataggio |
|---|---|---|---|---|---|---|
| 01 | 2026-11-21 | Grymforge | [[S01]] | [[C I]] | prima | n.d. |
| 03 | 2026-11-26 | Rosymorn | [[S03]] | [[C III]] |  | [[Stato 03]] |

Nota scritta a mano dopo la tabella.

## Questioni aperte
- Il dado.
"""

VALUES: dict[Any, str | None] = {
    "number": "2", "date": "2026-11-22", "place": "Forgia | Adamantina",
    "transcript": "[[T02]]", "cronaca": "[[S02]]", "racconto": None, "saves": "[[Stato 02|s]]",
}  # fmt: skip


def test_add_a_row_in_order() -> None:
    new, change = R.update(LOG, VALUES, "it")
    assert change == "added"
    row = "| 02 | 2026-11-22 | Forgia \\| Adamantina | [[S02]] | n.d. |  | [[Stato 02\\|s]] |"
    lines = new.split("\n")
    at = lines.index(row)
    assert lines[at - 1].startswith("| 01 ") and lines[at + 1].startswith("| 03 ")
    assert new.replace(row + "\n", "") == LOG  # nothing else changes
    assert R.update(new, VALUES, "it") == (new, "unchanged")


def test_update_a_row() -> None:
    new, change = R.update(LOG, {**VALUES, "number": "1", "racconto": "[[C I bis]]"}, "it")
    assert change == "updated"
    # the app's values replace, its missing ones keep the cell; unknown columns stay
    assert "| 01 | 2026-11-22 | Forgia \\| Adamantina | [[S02]] | [[C I bis]] | prima |" in new
    last, _ = R.update(LOG, {**VALUES, "number": "9"}, "it")
    assert last.split("\n")[last.split("\n").index("Nota scritta a mano dopo la tabella.") - 2]\
        .startswith("| 09 ")  # fmt: skip


def test_new_log_and_missing_section() -> None:
    fresh, change = R.update(None, VALUES, "en")
    assert change == "created"
    assert fresh.startswith("---\ntags: [bg3, campaign, log]\n---\n# Campaign log\n\n## Sessions\n")
    assert "| # | Date | Place | Chronicle | Narrative | Save |" in fresh
    assert "| 02 | 2026-11-22 | Forgia \\| Adamantina | [[S02]] | n/a | [[Stato 02\\|s]] |" in fresh
    bare, change = R.update("# Log\n\ntext\n\n\n", VALUES, "it")
    assert change == "added"
    assert bare.startswith("# Log\n\ntext\n\n## Sessioni\n\n| # | Data | Luogo |")
    # a heading without a table gets one, the text after it stays
    empty, _ = R.update("## Sessions\nWe play on Fridays.\n## Other\n", VALUES, "en")
    assert empty.startswith("## Sessions\n\n| # | Date |")
    assert "| 02 |" in empty and "We play on Fridays.\n## Other" in empty


def test_a_log_from_before_the_narrative() -> None:
    """The English column was "Chapter" until v0.3 (M4-17): the same column, its header kept."""
    fresh, _ = R.update(None, VALUES, "en")
    for header in ("Chapter", "Narrative"):
        log = fresh.replace("| Narrative |", f"| {header} |")
        new, change = R.update(log, {**VALUES, "racconto": "[[Chapter II]]"}, "en")
        assert change == "updated"
        assert new == log.replace("[[S02]] | n/a |", "[[S02]] | [[Chapter II]] |")


def test_odd_tables() -> None:
    # no number column: the row is always added, at the end
    log = "## Sessioni\n\n| Data | Cronaca |\n|---|---|\n| x | y |\n"
    new, change = R.update(log, VALUES, "it")
    assert change == "added" and new.endswith("| x | y |\n| 2026-11-22 | [[S02]] |\n")
    # windows line endings are kept
    crlf, _ = R.update(LOG.replace("\n", "\r\n"), VALUES, "it")
    assert "\r\n| 02 |" in crlf and "\n" not in crlf.replace("\r\n", "")
    assert R.section(LOG).startswith("## Sessioni") and R.section(LOG).endswith("tabella.")
    assert R.cell(" a\n b | c ") == "a b \\| c" and R.cell(None) == ""
    assert R.name("en") == "Campaign journal/Campaign log.md"

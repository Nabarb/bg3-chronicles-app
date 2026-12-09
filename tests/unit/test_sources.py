"""Sources of a chronicle (M2-10): claims, citations, coverage."""

# ruff: noqa: RUF001  (models write id ranges with an en dash)

from __future__ import annotations

from bg3chronicles.write import sources

CHRONICLE = """---
tags: [bg3, campagna, cronaca]
sessione: 4
---
# Sessione 04 — Grove
**Data** 2026-12-03 · **Durata** 3 h · **Compagnia** Nab, Annie
> Trascrizione Craig, affidabile.
**Racconto:** [[2026-12-03 Capitolo IV - Grove]]
---
## Cronaca della sessione
### Il Grove
- La compagnia entra nel Grove [L0001, F01].
- Nab parla con Zevlor [L12–L0014]
  e lo convince a lasciarli passare [F02].
- **Combattimento al cancello:**
  - Annie lancia una palla di fuoco [L0020].
  - Qualcuno cade dalle scale *(?)*
* Il goblin fugge (L0021).

Un paragrafo senza fonti
che continua qui.

## Bottino e oggetti chiave
1. Un anello [F99].
2. Una pozione [F03, L9999].

```
- dentro un blocco di codice [L0001]
```
"""

LINES = ["L0001", "L0012", "L0014", "L0020", "L0021"]
FACTS = ["F01", "F02", "F03"]


def test_refs() -> None:
    assert sources.refs("x [L0001, F07] and (L12) [[link L5]] [nota]") == ["L0001", "F07", "L12"]
    assert sources.refs("[L0001] again [L0001; L0002-L0004]") == ["L0001", "L0002", "L0004"]
    assert sources.key("L012") == ("L", 12) and sources.key("X1") is None


def test_check() -> None:
    report = sources.check(CHRONICLE, LINES, FACTS)
    texts = [c.text for c in report.claims]
    assert texts[0] == "La compagnia entra nel Grove [L0001, F01]."
    assert texts[1] == "Nab parla con Zevlor [L12–L0014] e lo convince a lasciarli passare [F02]."
    assert not any("Combattimento" in t or "Data" in t or "Racconto" in t for t in texts)
    assert texts[5] == "Un paragrafo senza fonti che continua qui."
    assert len(report.claims) == 8  # code blocks are skipped
    by_line = {c.line: c for c in report.claims}
    assert by_line[12].section == "Cronaca della sessione" and by_line[12].known == ["L0001", "F01"]
    assert by_line[13].refs == ["L12", "L0014", "F02"] and by_line[13].sourced
    uncertain = [c for c in report.claims if c.uncertain]
    assert len(uncertain) == 1 and not uncertain[0].sourced
    ring = next(c for c in report.claims if "anello" in c.text)
    assert (
        ring.unknown == ["F99"] and not ring.sourced and ring.section == "Bottino e oggetti chiave"
    )
    potion = next(c for c in report.claims if "pozione" in c.text)
    assert potion.sourced and potion.unknown == ["L9999"]

    assert report.sourced == 5 and report.percent == 62.5
    assert report.unknown == ["F99", "L9999"]
    assert report.summary() == {
        "claims": 8, "sourced": 5, "percent": 62.5, "uncertain": 1, "unknown": 2,
    }  # fmt: skip
    data = report.to_json()
    assert data["target"] == sources.TARGET and data["unknown_refs"] == ["F99", "L9999"]
    assert data["items"][0] == {
        "line": 12, "section": "Cronaca della sessione",
        "text": "La compagnia entra nel Grove [L0001, F01].", "refs": ["L0001", "F01"],
        "unknown": [], "uncertain": False, "sourced": True,
    }  # fmt: skip


def test_empty_and_without_frontmatter() -> None:
    assert sources.check("", [], []).percent == 0.0
    report = sources.check("# Titolo\n- uno [F01]\n- due\n---\n- tre [F01]", [], ["F01"])
    assert [c.sourced for c in report.claims] == [True, False, True]
    unclosed = sources.check("---\ntags: []\n- non chiuso [F01]", [], ["F01"])
    assert unclosed.claims == []  # an unclosed frontmatter swallows the note


def test_table_rows() -> None:
    text = (
        "## Bottino\n"
        "| Oggetto | Chi | Fonti |\n"
        "|---|:--:|---:|\n"
        "| Spada | Nab | [F01] |\n"
        "| Elmo | Annie | |\n"
        "- dopo la tabella [F01]\n"
    )
    report = sources.check(text, [], ["F01"])
    assert [(c.line, c.sourced) for c in report.claims] == [(4, True), (5, False), (6, True)]


def test_material_ids() -> None:
    lines, facts = sources.material_ids({"lines": ["L0001"], "facts": [{"id": "F01"}]})
    assert lines == ["L0001"] and facts == ["F01"]
    assert sources.material_ids({}) == ([], [])

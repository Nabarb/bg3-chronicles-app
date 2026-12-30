"""The exports of a session (M2-12): transcript note and subtitles, the chronicle with its sources
linked, the chapter, the save note, a standalone HTML page, and Discord posts."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bg3chronicles.api.context import AppContext
from bg3chronicles.campaign import config as campaign_cfg
from bg3chronicles.export import ExportError, html
from bg3chronicles.export import session as S
from bg3chronicles.write import drafts
from tests.unit.test_api import AUTH, make
from tests.unit.test_cli import run
from tests.unit.test_cli import saves as saves  # the fixture
from tests.unit.test_journal import campaign, session
from tests.unit.test_review import CHAPTER, _with_drafts


def _cfg(store: Any, vault: Path | None) -> campaign_cfg.CampaignConfig:
    cfg = campaign(store.root)
    if vault is not None:
        cfg = campaign_cfg.save(dataclasses.replace(cfg, export_dir=str(vault)), store.root)
    return cfg


# ----------------------------------------------------------------------------- pieces


def test_link_sources() -> None:
    ids = ["L0001", "L0012", "L0013"]
    text = "- a [L1, F07]\n- b (L12–L0013)\n- c [L0099]\n- [[x]] [F02]"  # noqa: RUF001
    assert S.link_sources(text, "T", ids) == (
        "- a ([[T#^L0001|L0001]], F07)\n"
        "- b ([[T#^L0012|L0012]]–[[T#^L0013|L0013]])\n"  # noqa: RUF001
        "- c [L0099]\n- [[x]] [F02]"
    )


def test_plain() -> None:
    note = "---\nx: 1\n---\n# T\n\n\n\n- p [L0001, F02]\n---\n*C:* [[A|B]] e [[D]]"
    assert S.plain(note) == "# T\n\n- p [L0001, F02]\n*C:* B e D"
    assert S.plain(note, citations=False) == "# T\n\n- p\n*C:* B e D"
    assert S.plain("---\nunclosed") == "unclosed"  # an unclosed frontmatter is a rule


def test_discord() -> None:
    assert S.discord("  ") == []
    assert S.discord("short") == ["short"]
    posts = S.discord("a" * 10 + "\n\n" + "Una frase. " * 400)
    assert all(len(p) <= 2000 for p in posts) and posts[0] == "a" * 10
    assert all(p.endswith("frase.") for p in posts[1:])  # cut between sentences
    assert S.discord("x" * 25, limit=10) == ["x" * 10, "x" * 10, "x" * 5]  # no space at all
    assert S.discord("uno due tre quattro", limit=8) == ["uno due", "tre", "quattro"]
    assert S.discord("riga uno\nriga due", limit=10) == ["riga uno", "riga due"]


def test_html_footnotes() -> None:
    body = html.body("Text.[^1]\n[^1]: A *small* aside <b>.\n[^2]: Two.\n\n---\nEnd [L0001]")
    assert body.split("\n") == [
        "<p>Text.<sup>1</sup></p>",
        '<p class="foot"><sup>1</sup> A <em>small</em> aside &lt;b&gt;.</p>',
        '<p class="foot"><sup>2</sup> Two.</p>',
        "<hr>",
        '<p>End <span class="ref">[L0001]</span></p>',
    ]


def test_html_body() -> None:
    body = html.body(
        "---\ntags: [x]\n---\n# T <b>\n- a\n  - b\n- c\n\n> q\n\n---\n"
        "| h | i |\n|---|---|\n| 1 | 2 |\npara **b** *i* [[N|label]] [L0001, F2]\n#### Four"
    )
    assert "tags" not in body and "<h1>T &lt;b&gt;</h1>" in body
    assert "<ul><li>\na\n<ul><li>\nb\n</li></ul>\n</li><li>\nc\n</li></ul>" in body
    assert "<blockquote>" in body and "<hr>" in body and "<th>h</th>" in body
    assert "<td>1</td><td>2</td>" in body and "<h4>Four</h4>" in body
    assert '<strong>b</strong> <em>i</em> label <span class="ref">[L0001, F2]</span>' in body
    page = html.page("S <1>", ["# A", "# B"], "en", "footer & co")
    assert page.startswith("<!DOCTYPE html>") and '<html lang="en">' in page
    assert "<title>S &lt;1&gt;</title>" in page and page.count("<article>") == 2
    assert "footer &amp; co" in page


# ----------------------------------------------------------------------------- build and write


def test_build(tmp_path: Path) -> None:
    store, sid, _ = _with_drafts(tmp_path)
    cfg = _cfg(store, None)
    built = S.build(store, sid, cfg, "it")
    assert list(built) == list(S.ITEMS) and all(ex.available for ex in built.values())
    tr = built["transcript"]
    name = "2026-12-03 Sessione 04 - Trascrizione"
    folder = "Diario campagna/Trascrizioni"
    assert [f.relative for f in tr.files] == [f"{folder}/{name}.md", f"{folder}/{name}.srt"]
    assert tr.preview.startswith("---\ntags: [bg3, campagna, trascrizione]\nsessione: 4\n")
    assert "**Cronaca:** [[2026-12-03 Sessione 04 - Camp]]" in tr.preview
    assert "- `0:00:00` **nabarb#0:** 1-nabarb 0 ^L0001" in tr.preview
    assert "nabarb#0: 1-nabarb 0" in (tr.files[1].text or "")
    chron = built["cronaca"]
    assert chron.files[0].relative == "Diario campagna/Cronache/2026-12-03 Sessione 04 - Camp.md"
    assert f"([[{name}#^L0001|L0001]])" in chron.preview and "[F01]" in chron.preview
    assert built["racconto"].preview == drafts.read(store, sid, "racconto.v001.md")
    assert built["saves"].files[1].copy == store.snapshots.path("s04") / "state.json"
    assert built["html"].files[0].relative == "Diario campagna/HTML/2026-12-03 Sessione 04.html"
    assert "Capitolo IV" in built["html"].preview
    # English folders and labels; a chosen version
    drafts.add(store, sid, "racconto", CHAPTER + "\nv2", run=1)
    en = S.build(store, sid, cfg, "en", {"racconto": "racconto.v001.md"})
    assert en["transcript"].files[0].relative.startswith("Campaign journal/Transcripts/")
    assert en["racconto"].preview.rstrip().endswith("[[Sessione 04]]")
    with pytest.raises(ExportError) as err:
        S.build(store, sid, cfg, "it", {"cronaca": "cronaca.v009.md"})
    assert err.value.code == "draft_not_found"


def test_build_without_drafts_or_transcript(tmp_path: Path) -> None:
    store, sid = session(tmp_path, transcript=False)
    cfg = _cfg(store, None)
    built = S.build(store, sid, cfg, "it")
    assert {k: ex.missing for k, ex in built.items()} == {
        "transcript": "merged_missing", "cronaca": "journal_no_chronicle",
        "racconto": "export_no_chapter", "saves": None, "html": "journal_no_chronicle",
        "registro": None}  # fmt: skip
    store.update(sid, interval={"start": "2027-01-01T20:00:00Z", "end": "2027-01-01T21:00:00Z"})
    assert S.build(store, sid, cfg, "it")["saves"].missing == "journal_no_snapshot"


def test_build_snapshot_not_extracted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, sid = session(tmp_path, transcript=False)

    def broken(*_a: Any, **_k: Any) -> Any:
        raise ExportError("snapshot_not_extracted", id="s04")

    monkeypatch.setattr(S, "render_note", broken)
    built = S.build(store, sid, _cfg(store, None), "it")
    assert built["saves"].missing == "snapshot_not_extracted"


def test_transcript_without_drafts(tmp_path: Path) -> None:
    store, sid = session(tmp_path)
    built = S.build(store, sid, _cfg(store, None), "it")
    assert built["transcript"].available and "**Cronaca:**" not in built["transcript"].preview


def test_write(tmp_path: Path) -> None:
    store, sid, _ = _with_drafts(tmp_path)
    with pytest.raises(ExportError, match="no_export_dir"):
        S.write(store, sid, _cfg(store, None), "it", ["transcript"])
    vault = tmp_path / "vault"
    cfg = _cfg(store, vault)
    written = S.write(store, sid, cfg, "it", ["html", "transcript"])
    assert [p.suffix for p in written] == [".md", ".srt", ".html"]
    assert all(p.is_file() for p in written) and not list(vault.rglob("*.tmp"))
    with pytest.raises(ExportError) as err:
        S.write(store, sid, cfg, "it", ["transcript"])
    assert err.value.code == "export_exists" and err.value.params["path"].endswith(".md")
    assert S.write(store, sid, cfg, "it", ["transcript"], overwrite=True) == written[:2]
    saved = S.write(store, sid, cfg, "it", ["saves"])
    assert saved[1].read_bytes() == (store.snapshots.path("s04") / "state.json").read_bytes()
    t = S.targets(str(vault), S.build(store, sid, cfg, "it")["html"])
    assert t == [{"relative": "Diario campagna/HTML/2026-12-03 Sessione 04.html",
                  "path": str(written[2]), "exists": True, "merge": False}]  # fmt: skip
    assert S.targets(None, S.build(store, sid, cfg, "it")["html"])[0]["path"] is None
    store.update(sid, interval={"start": "2027-01-01T20:00:00Z", "end": "2027-01-01T21:00:00Z"})
    with pytest.raises(ExportError) as err:
        S.write(store, sid, cfg, "it", ["saves"])
    assert err.value.code == "export_unavailable"
    assert err.value.params == {"item": "saves", "reason": "journal_no_snapshot"}


def test_registry(tmp_path: Path) -> None:
    """M2-13: the session's row in the campaign log, updated in place, never "existing"."""
    store, sid, _ = _with_drafts(tmp_path)
    vault = tmp_path / "vault"
    cfg = _cfg(store, vault)
    ex = S.build(store, sid, cfg, "it")["registro"]
    assert ex.change == "created" and ex.files[0].merge
    assert ex.files[0].relative == "Diario campagna/Registro della campagna.md"
    row = ("| 04 | 2026-12-03 | Camp | [[2026-12-03 Sessione 04 - Camp]] | "
           "[[2026-12-03 Capitolo IV - Camp]] | "
           "[[2026-12-03 Stato del salvataggio dopo Sessione 04]] |")  # fmt: skip
    assert ex.preview.startswith("## Sessioni") and row in ex.preview
    log = vault / "Diario campagna" / "Registro della campagna.md"
    assert S.write(store, sid, cfg, "it", ["registro"]) == [log]
    assert S.write(store, sid, cfg, "it", ["registro"]) == [log]  # no export_exists
    assert S.build(store, sid, cfg, "it")["registro"].change == "unchanged"
    assert S.targets(str(vault), ex)[0]["merge"] is True
    log.write_bytes(b"\xff\xfe")
    with pytest.raises(ExportError) as err:
        S.build(store, sid, cfg, "it")
    assert err.value.code == "registry_unreadable"
    # without a transcript or drafts the row has what there is
    bare, sid2 = session(tmp_path / "other", transcript=False)
    row = S.build(bare, sid2, _cfg(bare, None), "it")["registro"].preview.split("\n")[-1]
    assert row.startswith("| 04 |") and "| n.d. | n.d. | [[" in row


def test_discord_posts(tmp_path: Path) -> None:
    store, sid, _ = _with_drafts(tmp_path)
    chron = S.discord_posts(store, sid, "cronaca")
    assert "[L0001]" not in chron[0] and "La compagnia arriva\n" in chron[0]
    assert "tags" not in chron[0]
    assert S.discord_posts(store, sid, "racconto", "racconto.v001.md")[0].startswith("# Capitolo")
    with pytest.raises(ExportError, match="draft_not_found"):
        S.discord_posts(store, sid, "racconto", "racconto.v009.md")
    bare, sid2 = session(tmp_path / "other")
    for kind, code in (("cronaca", "journal_no_chronicle"), ("racconto", "export_no_chapter")):
        with pytest.raises(ExportError) as err:
            S.discord_posts(bare, sid2, kind)  # type: ignore[arg-type]
        assert err.value.code == code


# ----------------------------------------------------------------------------- API and CLI


@pytest.fixture
def app(tmp_path: Path) -> tuple[TestClient, AppContext, str, Path]:
    store, sid, _ = _with_drafts(tmp_path)
    vault = tmp_path / "vault"
    _cfg(store, vault)
    c, ctx = make(tmp_path, campaign=store.snapshots, config_path=tmp_path / "cfg" / "c.toml")
    return c, ctx, sid, vault


def test_api(app: tuple[TestClient, AppContext, str, Path]) -> None:
    c, _, sid, vault = app
    u = f"/c/sessions/{sid}/export"
    data = c.get(u, headers=AUTH).json()
    assert data["export_dir"] == str(vault) and data["language"] == "it"
    assert data["drafts"] == {"cronaca": "cronaca.v001.md", "racconto": "racconto.v001.md"}
    assert [i["item"] for i in data["items"]] == list(S.ITEMS)
    assert data["items"][0]["files"][0]["exists"] is False
    assert set(data["discord"]) == {"cronaca", "racconto"}
    r = c.post(u, json={"items": ["racconto"], "racconto": "racconto.v001.md"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["written"][0].endswith("Capitolo IV - Camp.md")
    r = c.post(u, json={"items": ["racconto"]}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "export_exists"
    r = c.post(u, json={"items": ["racconto"], "overwrite": True}, headers=AUTH)
    assert r.status_code == 200
    r = c.get(u, params={"cronaca": "cronaca.v009.md"}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "draft_not_found"
    (vault / "Diario campagna" / "HTML").mkdir(parents=True)
    (vault / "Diario campagna" / "HTML" / "2026-12-03 Sessione 04.html").mkdir()
    r = c.post(u, json={"items": ["html"], "overwrite": True}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "folder_not_writable"


@pytest.mark.usefixtures("saves")
def test_cli(tmp_path: Path) -> None:
    store, sid, _ = _with_drafts(tmp_path / "j")
    vault = tmp_path / "vault"
    _cfg(store, vault)
    root = str(store.root)
    run("setup", "--ui-language", "en")
    code, out, err = run("session", "export", sid, "--discord", "racconto", "--campaign", root)
    assert code == 0, err
    assert out.startswith("--- post 1 of 1") and "# Capitolo IV" in out
    code, out, err = run("session", "export", sid, "--only", "transcript", "--campaign", root)
    assert code == 0, err
    assert out.count("Written: ") == 2 and (vault / "Campaign journal" / "Transcripts").is_dir()
    code, _, err = run("session", "export", sid, "--only", "transcript", "--campaign", root)
    assert code == 1 and "--overwrite" in err
    code, out, err = run("session", "export", sid, "--overwrite", "--campaign", root)
    assert code == 0, err
    assert out.count("Written: ") == 8 and "Skipped" not in out
    code, _, err = run("session", "export", sid, "--discord", "cronaca", "--campaign", str(vault))
    assert code == 1


@pytest.mark.usefixtures("saves")
def test_cli_without_drafts(tmp_path: Path) -> None:
    store, sid = session(tmp_path / "j")
    _cfg(store, tmp_path / "vault")
    run("setup", "--ui-language", "en")
    code, out, err = run("session", "export", sid, "--campaign", str(store.root))
    assert code == 0, err
    assert out.count("Skipped") == 3 and "There is no narrative yet." in out
    _cfg(store, None)
    code, _, err = run("session", "export", sid, "--campaign", str(store.root))
    assert code == 1 and "export folder" in err.lower()

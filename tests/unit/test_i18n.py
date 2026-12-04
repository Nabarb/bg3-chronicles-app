"""i18n (M1-23, ADR-009): catalog parity, no literal text in components, Python helpers."""

from __future__ import annotations

import datetime
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from bg3chronicles import cli, i18n

ROOT = Path(__file__).resolve().parents[2]


def _checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_i18n", ROOT / "scripts" / "check_i18n.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


check = _checker()


def test_repository_passes_the_i18n_checks() -> None:
    """Fails CI when a key is missing in a catalog, a placeholder differs, a component uses
    an unknown key or shows literal text."""
    assert check.problems() == []


def _catalogs(tmp: Path, en: dict[str, str], it: dict[str, str]) -> Path:
    for loc, data in (("en", en), ("it", it)):
        (tmp / f"{loc}.json").write_text(json.dumps(data), encoding="utf-8")
    return tmp


def test_parity_reports_missing_extra_placeholders_and_empty(tmp_path: Path) -> None:
    folder = _catalogs(
        tmp_path,
        {"$schema": "x", "a": "A {n}", "b": "B", "c": "C"},
        {"a": "A {m}", "c": "", "d": "D"},
    )
    found = check.parity(folder)
    assert any("missing key b" in p for p in found)
    assert any("extra key d" in p for p in found)
    assert any("a has ['m'], en has ['n']" in p for p in found)
    assert any("empty text for c" in p for p in found)
    assert not any("$schema" in p for p in found)


@pytest.mark.parametrize(
    ("src", "expected"),
    [
        ("<p>{t('x')}</p>", []),
        ("<p>Hello</p>", [(1, "Hello")]),
        ('<button aria-label="Close">{t("x")}</button>', [(1, "Close")]),
        ("<input placeholder={t('x')} />", []),
        ("<span>×</span><span>— {a} / {b}</span>", []),  # noqa: RUF001 (symbols, no letters)
        (
            "<script>const s = 'text'</script>\n<style>p { color: red }</style>\n<p>Ciao</p>",
            [(3, "Ciao")],
        ),
        ("<!-- a comment -->\n{#if a}<b>{a ? 'x' : 'y'}</b>{:else}<i>no</i>{/if}", [(2, "no")]),
        ('<img alt="" src={u} />', []),
    ],
)
def test_literal_text_detection(src: str, expected: list[tuple[int, str]]) -> None:
    assert check.literal_text(src) == expected


def test_used_keys(tmp_path: Path) -> None:
    f = tmp_path / "a.svelte"
    f.write_text("{t('nav_saves')} {t(`job_kind_${k}`)} {t(\"x.y\")}", encoding="utf-8")
    assert [k for _, k in check.used_keys([f])] == ["nav_saves", "x.y"]


# ----------------------------------------------------------------------------- Python side


def test_t_and_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    assert i18n.t("cli_usage", "it") == "uso: "
    assert i18n.t("cli_gui_dev", "en", port=1) == (
        "development mode: API on port 1, page from the Vite server"
    )
    assert i18n.t("nope", "it") == "nope"
    monkeypatch.setitem(i18n.catalog("it"), "cli_usage", "")
    assert i18n.t("cli_usage", "it") == "usage: "  # empty or missing in Italian: English


@pytest.mark.parametrize(
    ("tag", "expected"),
    [("it_IT.UTF-8", "it"), ("it-CH", "it"), ("Italian_Italy", "it"), ("en_US", "en"),
     ("English_United Kingdom", "en"), ("de_DE", None), ("", None), (None, None)],
)  # fmt: skip
def test_normalize(tag: str | None, expected: str | None) -> None:
    assert i18n.normalize(tag) == expected


def test_system_language(monkeypatch: pytest.MonkeyPatch) -> None:
    assert i18n.system_language(langid=0x0410) == "it"  # Italian (Italy)
    assert i18n.system_language(langid=0x0810) == "it"  # Italian (Switzerland)
    assert i18n.system_language(langid=0x0409) == "en"
    assert i18n.system_language(langid=0x0407) == "en"  # German: not offered, English
    monkeypatch.setattr(i18n, "_windows_ui_language", lambda: None)
    assert i18n.system_language({"LANG": "it_IT.UTF-8"}) == "it"
    assert i18n.system_language({"LC_ALL": "en_GB", "LANG": "it_IT"}) == "en"
    monkeypatch.setattr(i18n._locale, "getlocale", lambda: ("Italian_Italy", "1252"))
    assert i18n.system_language({"LANG": "fr_FR"}) == "it"
    monkeypatch.setattr(i18n._locale, "getlocale", lambda: (None, None))
    assert i18n.system_language({}) == "en"


def test_windows_ui_language_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(i18n.sys, "platform", "linux")
    assert i18n._windows_ui_language() is None


@pytest.mark.skipif(i18n.sys.platform != "win32", reason="Windows API")
def test_windows_ui_language_on_windows() -> None:
    lid = i18n._windows_ui_language()
    assert isinstance(lid, int) and lid > 0


def test_formats() -> None:
    d = datetime.datetime(2025, 11, 27, 10, 40)
    assert i18n.format_date(d.date(), "it") == "27 nov 2025"
    assert i18n.format_date(d.date(), "en") == "Nov 27, 2025"
    assert "27 nov 2025" in i18n.format_datetime(d, "it")
    assert i18n.format_number(1234.5, "it") == "1.234,5"
    assert i18n.format_number(1234.5, "en") == "1,234.5"


def test_cli_help_is_localized(capsys: pytest.CaptureFixture[str]) -> None:
    it = cli.parser("it").format_help()
    assert it.startswith("uso: bg3c") and "opzioni:" in it and "comandi:" in it
    assert "apre la finestra" in it and "mostra questo aiuto" in it
    sub = cli.parser("en")._subparsers._group_actions[0].choices["gui"]  # type: ignore[union-attr]
    en = sub.format_help()
    assert en.startswith("usage: bg3c gui") and "port 8765" in en and "REPORT" in en
    with pytest.raises(SystemExit):
        cli.parser("it").parse_args(["--help"])
    assert capsys.readouterr().out.startswith("uso: ")

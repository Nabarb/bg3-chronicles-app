"""i18n checks (ADR-009), run by ``tests/unit/test_i18n.py`` in CI and usable by hand:

- the ``en`` and ``it`` catalogs (frontend and Python) have the same keys and placeholders;
- every key written literally in ``t('...')`` exists in the English catalog;
- no ``.svelte`` component shows literal text (text nodes, or ``aria-label``, ``title``,
  ``placeholder``, ``alt`` with a fixed value) instead of going through ``t()``.

Usage (repo root): ``uv run python scripts/check_i18n.py`` (exit status 1 on problems).
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_MESSAGES = ROOT / "frontend" / "messages"
PYTHON_MESSAGES = ROOT / "src" / "bg3chronicles" / "i18n"
SVELTE_ROOT = ROOT / "frontend" / "src"
LOCALES = ("en", "it")
TEXT_ATTRS = ("aria-label", "title", "placeholder", "alt", "label")

_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
_T_CALL = re.compile(r"""\bt\(\s*(['"`])([\w.]+)\1""")


def load(folder: Path, locale: str) -> dict[str, str]:
    data: dict[str, str] = json.loads((folder / f"{locale}.json").read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("$")}


def parity(folder: Path) -> list[str]:
    """Problems between the catalogs in ``folder``: keys or placeholders that differ."""
    cats = {loc: load(folder, loc) for loc in LOCALES}
    ref = cats["en"]
    out = []
    for loc in LOCALES[1:]:
        cat = cats[loc]
        out += [f"{folder.name}/{loc}.json: missing key {k}" for k in sorted(ref.keys() - cat)]
        out += [f"{folder.name}/{loc}.json: extra key {k}" for k in sorted(cat.keys() - ref)]
        for k in sorted(ref.keys() & cat.keys()):
            a, b = set(_PLACEHOLDER.findall(ref[k])), set(_PLACEHOLDER.findall(cat[k]))
            if a != b:
                out.append(f"{folder.name}/{loc}.json: {k} has {sorted(b)}, en has {sorted(a)}")
    for loc, cat in cats.items():
        out += [f"{folder.name}/{loc}.json: empty text for {k}" for k, v in cat.items() if not v]
    return out


def used_keys(files: Iterable[Path]) -> Iterator[tuple[Path, str]]:
    for f in files:
        for m in _T_CALL.finditer(f.read_text(encoding="utf-8")):
            yield f, m.group(2)


def _strip_blocks(src: str) -> str:
    """Remove ``<script>``/``<style>`` blocks and HTML comments, keeping line numbers."""

    def blank(m: re.Match[str]) -> str:
        return "\n" * m.group(0).count("\n")

    src = re.sub(r"<!--.*?-->", blank, src, flags=re.S)
    return re.sub(r"<(script|style)\b.*?</\1>", blank, src, flags=re.S | re.I)


def _strip_expressions(src: str) -> str:
    """Replace every ``{...}`` (nested braces included) with a space, keeping newlines."""
    out, depth = [], 0
    for ch in src:
        if ch == "{":
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            out.append(" ")
            continue
        if depth == 0 or ch == "\n":
            out.append(ch)
    return "".join(out)


def literal_text(src: str) -> list[tuple[int, str]]:
    """``(line, text)`` for each piece of literal visible text in a Svelte component."""
    found: list[tuple[int, str]] = []
    markup = _strip_expressions(_strip_blocks(src))
    names = "|".join(TEXT_ATTRS)
    attr = re.compile(rf"""\b({names})\s*=\s*(["'])(.*?)\2""", re.S)
    for tag in re.finditer(r"<[^<>]+>", markup):
        for a in attr.finditer(tag.group(0)):
            if _LETTER.search(a.group(3)):
                found.append((markup.count("\n", 0, tag.start()) + 1, a.group(3).strip()))
    text = re.sub(r"<[^<>]+>", lambda m: "\n" * m.group(0).count("\n"), markup)
    for n, line in enumerate(text.split("\n"), 1):
        if _LETTER.search(line):
            found.append((n, line.strip()))
    return sorted(found)


def problems() -> list[str]:
    out = parity(FRONTEND_MESSAGES) + parity(PYTHON_MESSAGES)
    svelte = sorted(SVELTE_ROOT.rglob("*.svelte"))
    ts = [p for p in SVELTE_ROOT.rglob("*.ts") if "paraglide" not in p.parts]
    front_keys = load(FRONTEND_MESSAGES, "en")
    for f, key in used_keys([*svelte, *ts]):
        if key not in front_keys:
            out.append(f"{f.relative_to(ROOT)}: unknown message {key}")
    py_keys = load(PYTHON_MESSAGES, "en")
    for f, key in used_keys(sorted((ROOT / "src" / "bg3chronicles").rglob("*.py"))):
        if key not in py_keys:
            out.append(f"{f.relative_to(ROOT)}: unknown message {key}")
    for f in svelte:
        for line, text in literal_text(f.read_text(encoding="utf-8")):
            out.append(f"{f.relative_to(ROOT)}:{line}: literal text {text!r}")
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # Windows console
    found = problems()
    for p in found:
        print(p)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

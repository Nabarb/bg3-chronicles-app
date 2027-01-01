"""The passages of a prompt (M4-15, ADR-022): the parts of the instructions a style can replace.

In the templates ``{% call passage("rhythm") %}…{% endcall %}`` marks one; while a prompt is
rendered its text sits between control characters, which :func:`splice` takes away, putting the
user's text in place of the app's where a style has one. What no mark surrounds (how to cite, the
structure of the chronicle…) cannot be replaced.

In the user's text ``{campaign}`` and ``{chapter}`` (``{campagna}`` and ``{capitolo}``) stand for
the campaign's name and the chapter's number.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping

_OPEN, _NAMED, _CLOSE = "\x02", "\x03", "\x04"
_MARKED = re.compile(f"{_OPEN}(\\w+){_NAMED}(.*?){_CLOSE}", re.DOTALL)
CAMPAIGN = ("{campaign}", "{campagna}")
CHAPTER = ("{chapter}", "{capitolo}")


def mark(key: str, caller: Callable[[], str]) -> str:
    """The ``passage`` of the templates."""
    return f"{_OPEN}{key}{_NAMED}{caller()}{_CLOSE}"


def split(text: str) -> list[tuple[str | None, str]]:
    """The rendered text as (passage, its text), None for what is between them."""
    out: list[tuple[str | None, str]] = []
    at = 0
    for m in _MARKED.finditer(text):
        out += [(None, text[at : m.start()]), (m[1], m[2])]
        at = m.end()
    return [*out, (None, text[at:])]


def splice(text: str, own: Mapping[str, str], campaign: str | None, chapter: str) -> str:
    """The text without marks, with the passages of ``own`` in place of the app's. One the app
    leaves out of this prompt stays out."""

    def choose(key: str | None, original: str) -> str:
        if key is None or key not in own or not original.strip():
            return original
        new = own[key].strip("\n")
        for names, value in ((CAMPAIGN, campaign or ""), (CHAPTER, chapter)):
            for name in names:
                new = new.replace(name, value)
        return new + "\n" if new and original.endswith("\n") else new

    return "".join(choose(key, original) for key, original in split(text))

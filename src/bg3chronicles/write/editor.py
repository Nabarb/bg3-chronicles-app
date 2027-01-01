"""What the editor of a style shows (M4-15, ADR-022): the instructions of the two notes, as the
passages a style can replace and the locked text between them.

The app's texts are the real templates, filled with a made-up session (:func:`_sample`): a
passage is compared, and its fingerprint taken, always on that, never on a real session.
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import re
from collections.abc import Mapping
from typing import Any

from bg3chronicles.write import drafts, journal, passages
from bg3chronicles.write.journal import Language
from bg3chronicles.write.material import Material
from bg3chronicles.write.styles import (
    _CHOICES,
    MAX_TEXT,
    Options,
    Passage,
    Style,
    StyleError,
    Texts,
)

# what each option can be, to find the passages it writes
VALUES: dict[str, tuple[Any, ...]] = {
    **_CHOICES,
    **dict.fromkeys(("quotes", "swearing", "callbacks", "avoid_spoilers"), (True, False)),
}
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f]")
_WORDS = {
    "it": ("{campagna}", "{capitolo}", "<giocatore>", "<personaggio>", "<data>"),
    "en": ("{campaign}", "{chapter}", "<player>", "<character>", "<date>"),
}


def _sample(language: Language) -> tuple[Material, str]:
    campaign, chapter, player, character, date = _WORDS[language]
    session = {"number": 1, "label": None, "played_on": date, "campaign": campaign}
    table = [{"player": player, "characters": [character], "guides": []}]
    log = [{"id": "E001", "at": 0.0, "offset_s": 0, "text": "", "undone": False, "weight": 1.0}]
    fact = {"id": "F01", "kind": "combat", "path": "log"}
    return Material(session, table, {"place": None}, [fact], [], log), chapter


@functools.lru_cache(maxsize=512)
def document(kind: drafts.Kind, language: Language, options: Options) -> tuple[
    tuple[str | None, str], ...
]:  # fmt: skip
    """The instructions of a note as (passage, the app's text); None for what is locked."""
    material, chapter = _sample(language)
    plain = dataclasses.replace(options, extra="")  # it has a field of its own
    text = journal.render(kind, language, material, transcript="L0001", marked=True,
                          chapter=chapter, style=Style("", "", plain)).system  # fmt: skip
    found = ((key, re.sub(r"\n{3,}", "\n\n", body).strip("\n"))
             for key, body in passages.split(text))  # fmt: skip
    return tuple((key, body) for key, body in found if body.strip() and key != "extra")


def originals(kind: drafts.Kind, language: Language, options: Options) -> dict[str, str]:
    return {key: text for key, text in document(kind, language, options) if key}


def _fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _writes(language: Language, options: Options) -> dict[tuple[str, str], list[str]]:
    """By (note, passage), the options that choose its text, given the others."""
    out: dict[tuple[str, str], list[str]] = {}
    for name, values in VALUES.items():
        others = [dataclasses.replace(options, **{name: v})
                  for v in values if v != getattr(options, name)]  # fmt: skip
        for kind in drafts.KINDS:
            now = originals(kind, language, options)
            for key, text in now.items():
                if any(originals(kind, language, o).get(key) != text for o in others):
                    out.setdefault((kind, key), []).append(name)
    return out


def describe(options: Options, language: Language, stored: Texts | None = None) -> dict[str, Any]:
    """The two notes for the editor. ``unused``: the options that change nothing with this tone.
    ``outdated`` marks a passage of ``stored`` whose original has changed since."""
    plain = dataclasses.replace(options, extra="")
    writes = _writes(language, plain)
    notes: dict[str, Any] = {}
    for kind in drafts.KINDS:
        own = (stored or {}).get(kind, {})
        notes[kind] = [
            {
                "key": key,
                "text": text,
                "options": writes.get((kind, key), []) if key else [],
                "outdated": key in own and own[key].base != _fingerprint(text),
            }
            for key, text in document(kind, language, plain)
        ]
    return {**notes, "unused": [n for n in VALUES if not _matters(n, language, plain)]}


def _matters(name: str, language: Language, options: Options) -> bool:
    """Whether another choice of an option would change a prompt."""
    if name == "callbacks":  # also what the previous session's highlights do
        return True
    return any(
        document(kind, language, dataclasses.replace(options, **{name: value}))
        != document(kind, language, options)
        for kind in drafts.KINDS
        for value in VALUES[name]
    )


@functools.cache
def _known(kind: drafts.Kind) -> frozenset[str]:
    """Every passage of a note, whatever the options."""
    found: set[str] = set()
    for register in VALUES["register"]:
        for on in (True, False):
            o = Options(register=register, callbacks=on, avoid_spoilers=not on, swearing=on)
            found |= originals(kind, "en", o).keys()
    return frozenset(found)


def prepare(options: Options, language: Language, texts: Mapping[Any, Mapping[str, str]]) -> Texts:
    """The user's texts as a style keeps them: without those the same as the app's and those of
    passages the options leave out; a locked part is refused."""
    out: Texts = {}
    plain = dataclasses.replace(options, extra="")
    for kind, given in texts.items():
        if kind not in drafts.KINDS:
            raise StyleError("style_text_locked", passage=kind)
        app = originals(kind, language, plain)
        own: dict[str, Passage] = {}
        for key, raw in given.items():
            if key not in _known(kind):
                raise StyleError("style_text_locked", passage=key)
            text = _CONTROL.sub("", raw.replace("\r\n", "\n")).strip("\n")
            if len(text) > MAX_TEXT:
                raise StyleError("style_text_too_long", max=MAX_TEXT)
            if key in app and text != app[key]:
                own[key] = Passage(text if text.strip() else "", _fingerprint(app[key]))
        if own:
            out[kind] = own
    return out

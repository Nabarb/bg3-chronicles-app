"""The styles of the journal (M4-11, ADR-021): the tone of the notes as a set of options.

A style changes only the parts of the prompts about tone. What the source validator (M2-10), the
highlights (M4-09) and the exports read stays in the templates, whatever the style: the
structure of the notes, the citations and the rules of fidelity.

:data:`BUILTIN` styles are the app's: fixed, and duplicated to make one's own. ``ironic`` is how
the app has always written; its prompts are those from before the styles existed. The user's are in
``journal/styles.json`` of the campaign folder, with the campaign's default::

    {"schema_version": 1, "default": "ironic",
     "styles": [{"id", "name", "options": {"register", "voice", "length", "quotes", "swearing",
                                           "callbacks", "avoid_spoilers", "extra"}}]}

Each draft records the style that wrote it (:meth:`Style.record`), options included, so a section
rewritten later keeps the note's style even if that was changed or deleted since.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

from bg3chronicles import atomic
from bg3chronicles.schemas import STYLES_SCHEMA_VERSION

FILE = Path("journal") / "styles.json"
DEFAULT = "ironic"
MAX_NAME = 60
MAX_EXTRA = 2_000

Register = Literal["ironic", "wry", "epic", "dry"]
Voice = Literal["narrator", "witness"]
Length = Literal["short", "medium", "long"]
_CHOICES: dict[str, tuple[str, ...]] = {
    "register": get_args(Register),
    "voice": get_args(Voice),
    "length": get_args(Length),
}


class StyleError(Exception):
    """Codes: ``style_not_found``, ``style_builtin``, ``style_no_name``, ``style_extra_too_long``,
    ``styles_unreadable``."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


@dataclass(frozen=True)
class Options:
    register: Register = "ironic"
    voice: Voice = "narrator"
    length: Length = "medium"  # of the chapter
    quotes: bool = True  # short real quotes from the table
    swearing: bool = True  # as spoken; False: none in the notes
    callbacks: bool = True  # running gags and kept highlights of the sessions before
    avoid_spoilers: bool = False  # nothing the party has not discovered
    extra: str = ""  # the user's own instructions


@dataclass(frozen=True)
class Style:
    id: str
    name: str | None  # None: built in, named by the interface
    options: Options

    @property
    def builtin(self) -> bool:
        return self.id in BUILTIN

    @property
    def fingerprint(self) -> str:
        """Of the options: two styles that write alike have the same one."""
        text = json.dumps(dataclasses.asdict(self.options), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()[:12]

    def record(self) -> dict[str, Any]:
        """What a draft keeps of the style that wrote it."""
        return {
            "id": self.id,
            "name": self.name,
            "fingerprint": self.fingerprint,
            "options": dataclasses.asdict(self.options),
        }

    def to_json(self) -> dict[str, Any]:
        return {**self.record(), "builtin": self.builtin}


BUILTIN: dict[str, Style] = {
    s.id: s
    for s in (
        Style("ironic", None, Options()),
        Style("wry", None, Options(register="wry", avoid_spoilers=True)),
        Style("sober", None, Options(register="dry", length="short", swearing=False,
                                     callbacks=False, avoid_spoilers=True)),
        Style("epic", None, Options(register="epic", swearing=False, avoid_spoilers=True)),
    )
}  # fmt: skip


def options(raw: dict[str, Any]) -> Options:
    """Options from JSON; a missing one takes its default, a wrong one is a ``ValueError``."""
    known = {f.name: raw[f.name] for f in dataclasses.fields(Options) if f.name in raw}
    for name, value in known.items():
        if name in _CHOICES:
            good = value in _CHOICES[name]
        else:
            good = isinstance(value, str if name == "extra" else bool)
        if not good:
            raise ValueError(name)
    return Options(**known)


def recorded(raw: dict[str, Any] | None) -> Style:
    """The style a draft was written with; the default for those from before the styles."""
    if not raw:
        return BUILTIN[DEFAULT]
    return Style(raw["id"], raw.get("name"), options(raw.get("options") or {}))


# ----------------------------------------------------------------------------- the file


def _load(root: Path) -> tuple[str, list[Style]]:
    """The default's id and the user's styles. A file the app cannot read is an error: writing
    over it would lose them, and writing the journal in another style can cost money."""
    path = root / FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["schema_version"] != STYLES_SCHEMA_VERSION:
            raise ValueError(data["schema_version"])
        own = [Style(str(s["id"]), str(s["name"]), options(s["options"])) for s in data["styles"]]
        return str(data["default"]), own
    except FileNotFoundError:
        return DEFAULT, []
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise StyleError("styles_unreadable", file=str(path)) from err


def _save(root: Path, default: str, own: list[Style]) -> None:
    data = {
        "schema_version": STYLES_SCHEMA_VERSION,
        "default": default,
        "styles": [
            {"id": s.id, "name": s.name, "options": dataclasses.asdict(s.options)} for s in own
        ],
    }
    path = root / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic.write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def styles(root: Path) -> list[Style]:
    """The built-in styles, then the user's as they were made."""
    return [*BUILTIN.values(), *_load(root)[1]]


def default(root: Path) -> Style:
    """The campaign's style; the app's own when the chosen one is gone."""
    chosen, own = _load(root)
    return next((s for s in [*BUILTIN.values(), *own] if s.id == chosen), BUILTIN[DEFAULT])


def get(root: Path, style_id: str | None) -> Style:
    """A style by id, the campaign's default for None."""
    if style_id is None:
        return default(root)
    found = next((s for s in styles(root) if s.id == style_id), None)
    if found is None:
        raise StyleError("style_not_found", id=style_id)
    return found


def set_default(root: Path, style_id: str) -> Style:
    found = get(root, style_id)
    _save(root, found.id, _load(root)[1])
    return found


def _name(name: str) -> str:
    clean = " ".join(name.split())[:MAX_NAME].strip()
    if not clean:
        raise StyleError("style_no_name")
    return clean


def duplicate(root: Path, style_id: str, name: str) -> Style:
    """A style of the user's, starting from any other."""
    chosen, own = _load(root)
    new = Style(uuid.uuid4().hex[:12], _name(name), get(root, style_id).options)
    _save(root, chosen, [*own, new])
    return new


def _own(own: list[Style], style_id: str) -> int:
    if style_id in BUILTIN:
        raise StyleError("style_builtin")
    at = next((i for i, s in enumerate(own) if s.id == style_id), None)
    if at is None:
        raise StyleError("style_not_found", id=style_id)
    return at


def update(root: Path, style_id: str, name: str, new: Options) -> Style:
    chosen, own = _load(root)
    at = _own(own, style_id)
    extra = new.extra.replace("\r\n", "\n").strip()
    if len(extra) > MAX_EXTRA:
        raise StyleError("style_extra_too_long", max=MAX_EXTRA)
    own[at] = Style(style_id, _name(name), dataclasses.replace(new, extra=extra))
    _save(root, chosen, own)
    return own[at]


def remove(root: Path, style_id: str) -> None:
    """Delete a style; if it was the campaign's, the app's own takes its place."""
    chosen, own = _load(root)
    del own[_own(own, style_id)]
    _save(root, DEFAULT if chosen == style_id else chosen, own)

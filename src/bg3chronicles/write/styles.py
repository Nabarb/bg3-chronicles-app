"""The styles of the journal (M4-11, M4-15; ADR-021, ADR-022): the tone of the notes.

A style is a set of options, which choose among the app's ready passages of the two prompts, and
the passages the user wrote in their place (:attr:`Style.texts`, by note and passage). What the
source validator (M2-10), the highlights (M4-09) and the exports read is not a passage, so no
style can change it: see :mod:`.passages` and :mod:`.editor`.

:data:`BUILTIN` styles are the app's: fixed, and duplicated to make one's own. ``ironic`` is how
the app has always written. The user's are the same for every campaign, in ``styles.json`` next to
the app's settings (:class:`Library`)::

    {"schema_version": 2,
     "styles": [{"id", "name", "language", "options": {"register", "voice", "length", "quotes",
                 "swearing", "callbacks", "avoid_spoilers", "extra"},
                 "texts": {"racconto": {"rhythm": {"text", "base"}}}}]}

``base`` is the fingerprint of the app's passage when it was replaced, to say when the app has a
newer one. A campaign keeps only its default, in ``journal/style.json``. Up to M4-15 it had its own
styles, in ``journal/styles.json``: they join the library the first time (:meth:`Library.adopt`),
and the old file stays as it was.

Each draft records the style that wrote it (:meth:`Style.record`), options and texts, so a section
rewritten later keeps the note's style even if that was changed or deleted since.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args

from bg3chronicles import atomic
from bg3chronicles.schemas import STYLE_CHOICE_SCHEMA_VERSION, STYLES_SCHEMA_VERSION

FILE = "styles.json"  # of the library, next to config.toml
CHOICE = Path("journal") / "style.json"  # of a campaign: its default
OLD = Path("journal") / "styles.json"  # of a campaign, up to M4-15 (schema 1)
DEFAULT = "ironic"
MAX_NAME = 60
MAX_EXTRA = 2_000
MAX_TEXT = 8_000  # of one passage

Register = Literal["ironic", "wry", "volo", "epic", "dry"]
Voice = Literal["narrator", "witness"]
Length = Literal["short", "medium", "long"]
_CHOICES: dict[str, tuple[str, ...]] = {
    "register": get_args(Register),
    "voice": get_args(Voice),
    "length": get_args(Length),
}


class StyleError(Exception):
    """Codes: ``style_not_found``, ``style_builtin``, ``style_no_name``, ``style_extra_too_long``,
    ``style_text_too_long``, ``style_text_locked``, ``styles_unreadable``."""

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
class Passage:
    """A passage of a prompt in the user's words."""

    text: str  # empty: the passage is left out
    base: str  # the fingerprint of the app's passage it replaced


Texts = dict[str, dict[str, Passage]]  # by note (``cronaca``, ``racconto``), then by passage


@dataclass(frozen=True)
class Style:
    id: str
    name: str | None  # None: built in, named by the interface
    options: Options
    language: str | None = None  # of the texts
    texts: Texts = field(default_factory=dict)

    @property
    def builtin(self) -> bool:
        return self.id in BUILTIN

    @property
    def fingerprint(self) -> str:
        """Of the options and texts: two styles that write alike have the same one."""
        what = dataclasses.asdict(self.options)
        if self.texts:
            what["texts"] = self.plain_texts()
        text = json.dumps(what, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()[:12]

    def plain_texts(self) -> dict[str, dict[str, str]]:
        return {note: {k: p.text for k, p in own.items()} for note, own in self.texts.items()}

    def stored(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "language": self.language,
            "options": dataclasses.asdict(self.options),
            "texts": {
                note: {k: dataclasses.asdict(p) for k, p in own.items()}
                for note, own in self.texts.items()
            },
        }

    def record(self) -> dict[str, Any]:
        """What a draft keeps of the style that wrote it."""
        return {**self.stored(), "fingerprint": self.fingerprint}

    def to_json(self) -> dict[str, Any]:
        return {**self.record(), "texts": self.plain_texts(), "builtin": self.builtin}


BUILTIN: dict[str, Style] = {
    s.id: s
    for s in (
        Style("ironic", None, Options()),
        Style("wry", None, Options(register="wry", avoid_spoilers=True)),
        Style("volo", None, Options(register="volo", avoid_spoilers=True)),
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
    return _style(raw)


def _style(raw: dict[str, Any]) -> Style:
    """A style from JSON, of this version or of the one before (no language, no texts)."""
    texts = {
        str(note): {str(k): Passage(str(p["text"]), str(p["base"])) for k, p in own.items()}
        for note, own in (raw.get("texts") or {}).items()
        if own
    }
    name, language = raw.get("name"), raw.get("language")
    return Style(str(raw["id"]), None if name is None else str(name),
                 options(raw.get("options") or {}),
                 None if language is None else str(language), texts)  # fmt: skip


# ----------------------------------------------------------------------------- the library


def _name(name: str) -> str:
    clean = " ".join(name.split())[:MAX_NAME].strip()
    if not clean:
        raise StyleError("style_no_name")
    return clean


def _read(path: Path, version: int) -> dict[str, Any] | None:
    """A JSON file of ours, None when there is none. One the app cannot read is an error: writing
    over it would lose styles, and writing the journal in another one can cost money."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["schema_version"] != version:
            raise ValueError(data["schema_version"])
        return dict(data)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise StyleError("styles_unreadable", file=str(path)) from err


def _styles(path: Path, data: dict[str, Any] | None) -> list[Style]:
    try:
        return [_style(s) for s in data["styles"]] if data else []
    except (ValueError, KeyError, TypeError, AttributeError) as err:
        raise StyleError("styles_unreadable", file=str(path)) from err


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic.write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


_lock = threading.RLock()


class Library:
    """The user's styles, the same for every campaign, and what each campaign chose."""

    def __init__(self, file: Path) -> None:
        self.file = file

    def own(self) -> list[Style]:
        return _styles(self.file, _read(self.file, STYLES_SCHEMA_VERSION))

    def _save(self, own: list[Style]) -> None:
        data = {"schema_version": STYLES_SCHEMA_VERSION, "styles": [s.stored() for s in own]}
        _write(self.file, data)

    def all(self) -> list[Style]:
        """The built-in styles, then the user's as they were made."""
        return [*BUILTIN.values(), *self.own()]

    def get(self, style_id: str) -> Style:
        found = next((s for s in self.all() if s.id == style_id), None)
        if found is None:
            raise StyleError("style_not_found", id=style_id)
        return found

    def create(self, name: str, language: str, source: str | None = None) -> Style:
        """A new style of the user's: the app's default tone and options, or those of another."""
        with _lock:
            new = Style(uuid.uuid4().hex[:12], _name(name), Options(), language)
            if source is not None:
                start = self.get(source)
                new = dataclasses.replace(new, options=start.options, texts=start.texts,
                                          language=start.language or language)  # fmt: skip
            self._save([*self.own(), new])
            return new

    def _at(self, own: list[Style], style_id: str) -> int:
        if style_id in BUILTIN:
            raise StyleError("style_builtin")
        at = next((i for i, s in enumerate(own) if s.id == style_id), None)
        if at is None:
            raise StyleError("style_not_found", id=style_id)
        return at

    def update(
        self, style_id: str, name: str, new: Options, language: str | None, texts: Texts
    ) -> Style:
        """``texts`` as :func:`.editor.prepare` made them."""
        with _lock:
            own = self.own()
            at = self._at(own, style_id)
            extra = new.extra.replace("\r\n", "\n").strip()
            if len(extra) > MAX_EXTRA:
                raise StyleError("style_extra_too_long", max=MAX_EXTRA)
            new = dataclasses.replace(new, extra=extra)
            own[at] = Style(style_id, _name(name), new, language, texts)
            self._save(own)
            return own[at]

    def remove(self, style_id: str) -> None:
        """Delete a style; the campaigns that had chosen it go back to the app's own."""
        with _lock:
            own = self.own()
            del own[self._at(own, style_id)]
            self._save(own)

    # ------------------------------------------------------------------------- campaigns

    def adopt(self, root: Path) -> None:
        """Bring the styles a campaign had of its own (M4-11) into the library, once: after it the
        campaign has a file with its choice. The old file is left as it is."""
        with _lock:
            if (root / CHOICE).exists():
                return
            data = _read(root / OLD, 1)
            if data is None:
                return
            own = self.own()
            chosen, before = str(data.get("default") or DEFAULT), len(own)
            for s in _styles(root / OLD, data):
                # the same style: this campaign's copy, or one made alike in another
                twin = next((o for o in own if o.id == s.id
                             or (o.name, o.options) == (s.name, s.options)), None)  # fmt: skip
                if twin is None:
                    own.append(s)
                elif chosen == s.id:
                    chosen = twin.id
            if len(own) > before:
                self._save(own)
            self._choose(root, chosen)

    def _choose(self, root: Path, style_id: str) -> None:
        data = {"schema_version": STYLE_CHOICE_SCHEMA_VERSION, "default": style_id}
        _write(root / CHOICE, data)

    def default(self, root: Path) -> Style:
        """The campaign's style; the app's own when the chosen one is gone."""
        self.adopt(root)
        data = _read(root / CHOICE, STYLE_CHOICE_SCHEMA_VERSION)
        chosen = data.get("default") if data else DEFAULT
        return next((s for s in self.all() if s.id == chosen), BUILTIN[DEFAULT])

    def resolve(self, root: Path, style_id: str | None) -> Style:
        """A style by id, the campaign's default for None."""
        if style_id is None:
            return self.default(root)
        self.adopt(root)
        return self.get(style_id)

    def set_default(self, root: Path, style_id: str) -> Style:
        found = self.resolve(root, style_id)
        self._choose(root, found.id)
        return found

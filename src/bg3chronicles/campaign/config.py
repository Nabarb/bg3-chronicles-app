"""``campaign.toml`` in the campaign folder: name, players, characters, export folder, glossary.

Players are the people at the table (nickname, Discord name for matching recordings in M2).
Characters are the save's characters, keyed by template GUID, marked as player characters,
companions or hirelings and assigned to a player. :func:`candidates` proposes them from the
roster of the latest snapshot (``characters.json``, see ``save.ecs.World.roster``).

``glossary`` and ``glossary_exclude`` (M2-05) are the names the user adds to, or removes from,
the transcription glossary built by :mod:`.glossary`; both are optional, so files without them
keep schema version 1. So does ``journal_language`` (M2-09), the language of the session
journal (``it`` or ``en``; absent: the interface's). And ``run_id`` (M2-16): the playthrough
the campaign follows, as ``run_id`` in the snapshots' ``meta.json``; absent, :func:`run_id`
proposes the first snapshot's.

Like the global configuration the file is written by hand (the standard library only reads
TOML) and replaced atomically.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from bg3chronicles.config import toml_value
from bg3chronicles.schemas import CAMPAIGN_SCHEMA_VERSION

FILENAME = "campaign.toml"
KINDS = ("player", "companion", "hireling")
MAX_TERM = 80  # characters of a glossary term
MAX_TERMS = 200
JOURNAL_LANGUAGES = ("it", "en")


class CampaignConfigError(ValueError):
    """An invalid or unreadable configuration; ``code`` and ``params`` name the problem in the
    API's error format."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


@dataclass
class Player:
    nickname: str
    discord: str = ""


@dataclass
class Character:
    template: str
    name: str
    kind: str = "player"
    player: str | None = None  # a player's nickname


@dataclass
class CampaignConfig:
    name: str = ""
    players: list[Player] = field(default_factory=list)
    characters: list[Character] = field(default_factory=list)
    export_dir: str | None = None
    glossary: list[str] = field(default_factory=list)
    glossary_exclude: list[str] = field(default_factory=list)
    journal_language: str | None = None
    run_id: str | None = None


def run_id(cfg: CampaignConfig | None, snapshots: list[dict[str, Any]]) -> str | None:
    """The playthrough of the campaign: the configured one, else the ``run_id`` of the oldest
    snapshot that has one (``snapshots`` as in the index, oldest first)."""
    if cfg and cfg.run_id:
        return cfg.run_id
    return next((e["run_id"] for e in snapshots if e.get("run_id")), None)


def current_run(root: str | os.PathLike[str], snapshots: list[dict[str, Any]]) -> str | None:
    """:func:`run_id` of the campaign in ``root``; an unreadable ``campaign.toml`` counts as one
    without ``run_id``."""
    try:
        cfg = load(root)
    except CampaignConfigError:
        cfg = None
    return run_id(cfg, snapshots)


def _terms(values: Any) -> list[str]:
    """Trimmed, non-empty, each once (case ignored); raise on a term too long or too many."""
    out: list[str] = []
    seen: set[str] = set()
    for v in values if isinstance(values, list) else []:
        text = _str(v)
        if not text or text.casefold() in seen:
            continue
        if len(text) > MAX_TERM:
            raise CampaignConfigError("glossary_term_too_long", term=text[:40], max=MAX_TERM)
        seen.add(text.casefold())
        out.append(text)
    if len(out) > MAX_TERMS:
        raise CampaignConfigError("glossary_too_many", max=MAX_TERMS)
    return out


def _strings(value: Any) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def validate(cfg: CampaignConfig) -> CampaignConfig:
    """Trim the texts and check the references; raise :class:`CampaignConfigError`."""
    players = [Player(_str(p.nickname), _str(p.discord)) for p in cfg.players]
    seen: set[str] = set()
    for p in players:
        if not p.nickname:
            raise CampaignConfigError("player_without_nickname")
        if p.nickname.casefold() in seen:
            raise CampaignConfigError("duplicate_player", nickname=p.nickname)
        seen.add(p.nickname.casefold())
    nicknames = {p.nickname for p in players}
    characters, templates = [], set()
    for c in cfg.characters:
        ch = Character(_str(c.template), _str(c.name), c.kind, _str(c.player) or None)
        if not ch.template or ch.template in templates:
            raise CampaignConfigError("duplicate_character", template=ch.template)
        if ch.kind not in KINDS:
            raise CampaignConfigError("unknown_character_kind", kind=ch.kind)
        if ch.player is not None and ch.player not in nicknames:
            raise CampaignConfigError("unknown_player", nickname=ch.player)
        templates.add(ch.template)
        characters.append(ch)
    export_dir = _str(cfg.export_dir) or None
    # Windows paths count on any OS: the file can be read on another machine
    absolute = export_dir and (
        PurePosixPath(export_dir).is_absolute() or PureWindowsPath(export_dir).is_absolute()
    )
    if export_dir and not absolute:
        raise CampaignConfigError("path_not_absolute", path=export_dir)
    return CampaignConfig(_str(cfg.name), players, characters, export_dir,
                          _terms(cfg.glossary), _terms(cfg.glossary_exclude),
                          cfg.journal_language if cfg.journal_language in JOURNAL_LANGUAGES
                          else None, _str(cfg.run_id).lower() or None)  # fmt: skip


def load(root: str | os.PathLike[str]) -> CampaignConfig | None:
    """The configuration of the campaign in ``root``; None if it has none yet."""
    path = Path(root) / FILENAME
    if not path.is_file():
        return None
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise CampaignConfigError("campaign_config_unreadable", path=str(path)) from err
    version = data.get("schema_version")
    if version != CAMPAIGN_SCHEMA_VERSION:
        raise CampaignConfigError("campaign_config_unreadable", path=str(path))

    def tables(key: str) -> list[dict[str, Any]]:
        value = data.get(key)
        return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []

    return validate(
        CampaignConfig(
            name=_str(data.get("name")),
            players=[
                Player(_str(p.get("nickname")), _str(p.get("discord"))) for p in tables("players")
            ],
            characters=[
                Character(
                    _str(c.get("template")),
                    _str(c.get("name")),
                    _str(c.get("kind")) if c.get("kind") in KINDS else "player",
                    _str(c.get("player")) or None,
                )
                for c in tables("characters")
            ],
            export_dir=_str(data.get("export_dir")) or None,
            glossary=_strings(data.get("glossary")),
            glossary_exclude=_strings(data.get("glossary_exclude")),
            journal_language=_str(data.get("journal_language")) or None,
            run_id=_str(data.get("run_id")) or None,
        )
    )


def dumps(cfg: CampaignConfig) -> str:
    lines = [
        "# BG3 Chronicles: campaign settings (edit with the app closed)",
        f"schema_version = {CAMPAIGN_SCHEMA_VERSION}",
        f"name = {toml_value(cfg.name)}",
    ]
    if cfg.export_dir:
        lines.append(f"export_dir = {toml_value(cfg.export_dir)}")
    if cfg.glossary:
        lines.append(f"glossary = {toml_value(cfg.glossary)}")
    if cfg.glossary_exclude:
        lines.append(f"glossary_exclude = {toml_value(cfg.glossary_exclude)}")
    if cfg.journal_language:
        lines.append(f"journal_language = {toml_value(cfg.journal_language)}")
    if cfg.run_id:
        lines.append(f"run_id = {toml_value(cfg.run_id)}")
    for p in cfg.players:
        lines += ["", "[[players]]", f"nickname = {toml_value(p.nickname)}"]
        lines.append(f"discord = {toml_value(p.discord)}")
    for c in cfg.characters:
        lines += ["", "[[characters]]", f"template = {toml_value(c.template)}"]
        lines += [f"name = {toml_value(c.name)}", f"kind = {toml_value(c.kind)}"]
        if c.player:
            lines.append(f"player = {toml_value(c.player)}")
    return "\n".join(lines) + "\n"


def save(cfg: CampaignConfig, root: str | os.PathLike[str]) -> CampaignConfig:
    """Validate and write ``campaign.toml``; returns the configuration as written."""
    cfg = validate(cfg)
    path = Path(root) / FILENAME
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(dumps(cfg), encoding="utf-8")
    os.replace(tmp, path)
    return cfg


def candidates(
    cfg: CampaignConfig | None, roster: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """Characters to show in the configuration: the configured ones (with the snapshot's level
    and classes when the roster has them), then the roster's new ones, unassigned.

    Each entry: ``template``, ``name``, ``kind``, ``player``, ``configured`` (in the file),
    ``in_snapshot``, ``level``, ``classes``.
    """
    by_template = {r["template"]: r for r in roster or [] if r.get("template")}
    out = []
    for c in cfg.characters if cfg else []:
        r = by_template.pop(c.template, None)
        out.append(
            {
                "template": c.template,
                "name": c.name,
                "kind": c.kind,
                "player": c.player,
                "configured": True,
                "in_snapshot": r is not None,
                "level": r.get("level") if r else None,
                "classes": r.get("classes") if r else None,
            }
        )
    for r in by_template.values():
        out.append(
            {
                "template": r["template"],
                "name": r.get("name") or r.get("internal") or r["template"],
                "kind": r.get("kind") if r.get("kind") in KINDS else "player",
                "player": None,
                "configured": False,
                "in_snapshot": True,
                "level": r.get("level"),
                "classes": r.get("classes"),
            }
        )
    return out

"""Global configuration: ``%APPDATA%\\BG3Chronicles\\config.toml`` (architecture, "Configurazione
globale"). It holds the choices of the first-run wizard (M1-14) and of Settings.

The file is small and flat, so it is written by hand (the standard library only reads TOML)
and replaced atomically. A missing or unreadable file gives the defaults: the wizard starts.
"""

from __future__ import annotations

import hashlib
import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from bg3chronicles.schemas import CONFIG_SCHEMA_VERSION

FILENAME = "config.toml"
DEVICES = ("auto", "cuda", "cpu")
LLM_PROVIDERS = ("anthropic", "openai", "ollama", "export")
LANGUAGE = re.compile(r"^[a-z]{2,3}$")
CAMPAIGN_ID = re.compile(r"^[0-9a-f]{8}(-[0-9]+)?$")


def folder_key(path: str) -> str:
    """How two spellings of one folder compare: absolute, case and separators normalized."""
    return os.path.normcase(os.path.abspath(path))


def default_path(env: Mapping[str, str] = os.environ) -> Path:
    """``%APPDATA%\\BG3Chronicles\\config.toml`` (``~/.config/...`` outside Windows)."""
    base = env.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / "BG3Chronicles" / FILENAME


@dataclass
class CampaignEntry:
    """A campaign of the library (ADR-017). ``name``, ``run_id`` and ``cover`` (a snapshot id)
    are copies of what the folder says, kept so the library shows a folder that is missing."""

    id: str
    path: str
    name: str = ""
    run_id: str | None = None
    cover: str | None = None
    last_opened: str | None = None  # UTC with milliseconds, e.g. 2026-12-11T20:15:02.123Z
    archived: bool = False
    capture: bool = True  # copy the Honour Mode slot into it while the app is open (M3-03)


@dataclass
class Config:
    ui_language: str | None = None  # "en" or "it"; None: follow Windows
    game_path: str | None = None  # chosen by hand; None: detect (Steam, GOG)
    game_language: str | None = None  # Localization .pak name, e.g. "English", "Italian"
    campaign: str | None = None  # folder of the open campaign, reopened at start
    setup_done: bool = False
    # transcription (M2-03): None means the default (large-v3-turbo, auto, detected per track)
    transcription_model: str | None = None
    transcription_device: str | None = None  # "auto", "cuda" or "cpu"
    audio_language: str | None = None  # ISO 639-1 code, e.g. "it"
    logger_watch: bool = True  # say when the game runs and the logger does not write (M4-04)
    logger_manual: bool = False  # the user copies the logger's files, not the app (M4-05)
    # the AI features (M4-10); None: never chosen, see write.ai.enabled
    ai_enabled: bool | None = None
    compare_sync: bool = True  # the two JSON of a comparison scroll together (M4-14)
    # the window forgets its browser storage at every start, so these are kept here
    theme: str | None = None  # "light" or "dark"; None: follow Windows
    saves_layout: str | None = None  # "list"; None: the grid
    recording_consent: bool = False  # the reminder before the first recording was accepted
    mcp_enabled: bool = False  # an AI client may read the campaigns (M4-13, ADR-020)
    # writing (M2-08): None means the defaults (anthropic, its default model, local Ollama)
    llm_provider: str | None = None  # "anthropic", "openai", "ollama" or "export"
    llm_model: str | None = None
    ollama_url: str | None = None
    campaigns: list[CampaignEntry] = field(default_factory=list)  # the library (M3-05)
    dismissed_runs: list[str] = field(default_factory=list)  # playthroughs not proposed (M3-07)

    def entry(self, campaign_id: str) -> CampaignEntry | None:
        return next((c for c in self.campaigns if c.id == campaign_id), None)

    def entry_for(self, folder: str) -> CampaignEntry | None:
        key = folder_key(folder)
        return next((c for c in self.campaigns if folder_key(c.path) == key), None)

    @property
    def current(self) -> CampaignEntry | None:
        """The entry of the open campaign, if any."""
        return self.entry_for(self.campaign) if self.campaign else None

    def add_campaign(self, folder: str) -> CampaignEntry:
        """The library entry of ``folder``, added (last) if missing. Its id comes from the path,
        so removing and adding the same folder again gives the same id."""
        found = self.entry_for(folder)
        if found is not None:
            return found
        base = hashlib.sha256(folder_key(folder).encode("utf-8")).hexdigest()[:8]
        taken = {c.id for c in self.campaigns}
        cid, n = base, 1
        while cid in taken:
            n += 1
            cid = f"{base}-{n}"
        entry = CampaignEntry(id=cid, path=os.path.abspath(folder), name=Path(folder).name)
        self.campaigns.append(entry)
        return entry

    def remember_campaign(self, folder: str, now: str | None = None) -> CampaignEntry:
        """Make ``folder`` the open campaign: in the library, not archived, opened ``now``."""
        entry = self.add_campaign(folder)
        entry.archived = False
        if now is not None:
            entry.last_opened = now
        self.campaign = entry.path
        return entry

    def close_campaign(self, campaign_id: str) -> None:
        """Forget that ``campaign_id`` is open (archived or removed)."""
        current = self.current
        if current is not None and current.id == campaign_id:
            self.campaign = None

    def remove_campaign(self, campaign_id: str) -> None:
        """Take the entry out of the library; the folder is not touched."""
        self.close_campaign(campaign_id)
        self.campaigns = [c for c in self.campaigns if c.id != campaign_id]

    def library(self) -> list[CampaignEntry]:
        """Entries, the one opened last first; never opened ones keep their order, at the end."""
        opened = sorted((c for c in self.campaigns if c.last_opened),
                        key=lambda c: c.last_opened or "", reverse=True)  # fmt: skip
        return opened + [c for c in self.campaigns if not c.last_opened]


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _entries(data: dict[str, Any]) -> list[CampaignEntry]:
    out: list[CampaignEntry] = []
    tables = data.get("campaigns")
    for t in tables if isinstance(tables, list) else []:
        if not isinstance(t, dict) or not _str(t.get("path")):
            continue
        cid = t.get("id")
        if not isinstance(cid, str) or not CAMPAIGN_ID.match(cid):
            continue
        if any(c.id == cid or folder_key(c.path) == folder_key(t["path"]) for c in out):
            continue
        out.append(CampaignEntry(
            id=cid,
            path=t["path"],
            name=t["name"] if isinstance(t.get("name"), str) else "",
            run_id=_str(t.get("run_id")),
            cover=_str(t.get("cover")),
            last_opened=_str(t.get("last_opened")),
            archived=t.get("archived") is True,
            capture=t.get("capture") is not False,
        ))  # fmt: skip
    return out


def load(path: Path) -> Config:
    """The configuration in ``path``. A schema 1 file has no library: its ``recent_campaigns``
    (newest first) and ``campaign`` become entries, in that order (ADR-017)."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Config()
    cfg = _load(data)
    if "campaigns" not in data:
        recent = data.get("recent_campaigns")
        for folder in recent if isinstance(recent, list) else []:
            if isinstance(folder, str) and folder:
                cfg.add_campaign(folder)
    if cfg.campaign:
        cfg.campaign = cfg.add_campaign(cfg.campaign).path
    return cfg


def needs_upgrade(path: Path) -> bool:
    """Whether the file exists in an older schema (to rewrite it once, at start)."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return data.get("schema_version") != CONFIG_SCHEMA_VERSION


def _load(data: dict[str, Any]) -> Config:
    return Config(
        ui_language=data["ui_language"] if data.get("ui_language") in ("en", "it") else None,
        game_path=_str(data.get("game_path")),
        game_language=_str(data.get("game_language")),
        campaign=_str(data.get("campaign")),
        setup_done=data.get("setup_done") is True,
        transcription_model=_str(data.get("transcription_model")),
        transcription_device=data["transcription_device"]
        if data.get("transcription_device") in DEVICES
        else None,
        audio_language=data["audio_language"]
        if isinstance(data.get("audio_language"), str) and LANGUAGE.match(data["audio_language"])
        else None,
        logger_manual=data.get("logger_manual") is True,
        logger_watch=data.get("logger_watch") is not False,
        ai_enabled=data["ai_enabled"] if isinstance(data.get("ai_enabled"), bool) else None,
        compare_sync=data.get("compare_sync") is not False,
        theme=data["theme"] if data.get("theme") in ("light", "dark") else None,
        saves_layout="list" if data.get("saves_layout") == "list" else None,
        recording_consent=data.get("recording_consent") is True,
        mcp_enabled=data.get("mcp_enabled") is True,
        llm_provider=data["llm_provider"] if data.get("llm_provider") in LLM_PROVIDERS else None,
        llm_model=_str(data.get("llm_model")),
        ollama_url=_str(data.get("ollama_url")),
        campaigns=_entries(data),
        dismissed_runs=[r for r in data.get("dismissed_runs") or [] if isinstance(r, str) and r]
        if isinstance(data.get("dismissed_runs"), list)
        else [],
    )


def toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    text = str(value)
    out = []
    for ch in text:
        if ch in ('"', "\\"):
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def dumps(config: Config) -> str:
    lines = ["# BG3 Chronicles: global settings (edit with the app closed)",
             f"schema_version = {CONFIG_SCHEMA_VERSION}"]  # fmt: skip
    for f in fields(config):
        value = getattr(config, f.name)
        if value is not None and value != [] and f.name != "campaigns":
            lines.append(f"{f.name} = {toml_value(value)}")
    for entry in config.campaigns:  # tables come after the plain keys
        lines += ["", "[[campaigns]]"]
        lines += [f"{k} = {toml_value(v)}" for k, v in asdict(entry).items() if v is not None]
    return "\n".join(lines) + "\n"


def save(config: Config, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(dumps(config), encoding="utf-8")
    os.replace(tmp, path)

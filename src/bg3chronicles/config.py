"""Global configuration: ``%APPDATA%\\BG3Chronicles\\config.toml`` (architecture, "Configurazione
globale"). It holds the choices of the first-run wizard (M1-14) and of Settings.

The file is small and flat, so it is written by hand (the standard library only reads TOML)
and replaced atomically. A missing or unreadable file gives the defaults: the wizard starts.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bg3chronicles.schemas import CONFIG_SCHEMA_VERSION

FILENAME = "config.toml"
MAX_RECENT = 8
DEVICES = ("auto", "cuda", "cpu")
LLM_PROVIDERS = ("anthropic", "openai", "ollama", "export")
LANGUAGE = re.compile(r"^[a-z]{2,3}$")


def default_path(env: Mapping[str, str] = os.environ) -> Path:
    """``%APPDATA%\\BG3Chronicles\\config.toml`` (``~/.config/...`` outside Windows)."""
    base = env.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / "BG3Chronicles" / FILENAME


@dataclass
class Config:
    ui_language: str | None = None  # "en" or "it"; None: follow Windows
    game_path: str | None = None  # chosen by hand; None: detect (Steam, GOG)
    game_language: str | None = None  # Localization .pak name, e.g. "English", "Italian"
    campaign: str | None = None  # campaign folder opened last
    recent_campaigns: list[str] = field(default_factory=list)
    setup_done: bool = False
    # transcription (M2-03): None means the default (large-v3-turbo, auto, detected per track)
    transcription_model: str | None = None
    transcription_device: str | None = None  # "auto", "cuda" or "cpu"
    audio_language: str | None = None  # ISO 639-1 code, e.g. "it"
    # writing (M2-08): None means the defaults (anthropic, its default model, local Ollama)
    llm_provider: str | None = None  # "anthropic", "openai", "ollama" or "export"
    llm_model: str | None = None
    ollama_url: str | None = None

    def remember_campaign(self, folder: str) -> None:
        self.campaign = folder
        rest = [c for c in self.recent_campaigns if os.path.normcase(c) != os.path.normcase(folder)]
        self.recent_campaigns = [folder, *rest][:MAX_RECENT]


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def load(path: Path) -> Config:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Config()
    recent = data.get("recent_campaigns")
    return Config(
        ui_language=data["ui_language"] if data.get("ui_language") in ("en", "it") else None,
        game_path=_str(data.get("game_path")),
        game_language=_str(data.get("game_language")),
        campaign=_str(data.get("campaign")),
        recent_campaigns=[r for r in recent if isinstance(r, str)][:MAX_RECENT]
        if isinstance(recent, list)
        else [],
        setup_done=data.get("setup_done") is True,
        transcription_model=_str(data.get("transcription_model")),
        transcription_device=data["transcription_device"]
        if data.get("transcription_device") in DEVICES
        else None,
        audio_language=data["audio_language"]
        if isinstance(data.get("audio_language"), str) and LANGUAGE.match(data["audio_language"])
        else None,
        llm_provider=data["llm_provider"] if data.get("llm_provider") in LLM_PROVIDERS else None,
        llm_model=_str(data.get("llm_model")),
        ollama_url=_str(data.get("ollama_url")),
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
    for key, value in asdict(config).items():
        if value is not None:
            lines.append(f"{key} = {toml_value(value)}")
    return "\n".join(lines) + "\n"


def save(config: Config, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(dumps(config), encoding="utf-8")
    os.replace(tmp, path)

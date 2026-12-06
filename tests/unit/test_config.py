"""Global configuration (M1-14): defaults when missing or broken, faithful round trip."""

from __future__ import annotations

import tomllib
from pathlib import Path

from bg3chronicles import config
from bg3chronicles.config import MAX_RECENT, Config
from bg3chronicles.schemas import CONFIG_SCHEMA_VERSION


def test_default_path() -> None:
    assert config.default_path({"APPDATA": "X:/roaming"}) == Path(
        "X:/roaming/BG3Chronicles/config.toml"
    )
    assert config.default_path({}).parts[-3:] == (".config", "BG3Chronicles", "config.toml")


def test_missing_or_broken_file_gives_defaults(tmp_path: Path) -> None:
    assert config.load(tmp_path / "none.toml") == Config()
    bad = tmp_path / "bad.toml"
    bad.write_text("ui_language = = 'it'", encoding="utf-8")
    assert config.load(bad) == Config()


def test_round_trip_with_awkward_paths(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "config.toml"
    odd = 'C:\\Giochi\\"BG3"\tcopia\x7f'
    cfg = Config(ui_language="it", game_path=odd, game_language="Italian", setup_done=True)
    cfg.remember_campaign(r"D:\Campagne\Tav")
    config.save(cfg, path)
    assert config.load(path) == cfg
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == CONFIG_SCHEMA_VERSION and "campaign" in raw
    assert not (path.parent / "config.toml.tmp").exists()


def test_unknown_or_wrong_values_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        'ui_language = "fr"\ngame_path = ""\nrecent_campaigns = ["a", 3]\nsetup_done = "yes"\n'
        "future = 1\n",
        encoding="utf-8",
    )
    assert config.load(path) == Config(recent_campaigns=["a"])
    path.write_text("recent_campaigns = 'a'\n", encoding="utf-8")
    assert config.load(path).recent_campaigns == []


def test_recent_campaigns_are_unique_and_bounded() -> None:
    cfg = Config()
    for i in range(MAX_RECENT + 3):
        cfg.remember_campaign(f"C:/c{i}")
    cfg.remember_campaign("C:/c5")
    assert cfg.campaign == "C:/c5" and cfg.recent_campaigns[0] == "C:/c5"
    assert len(cfg.recent_campaigns) == MAX_RECENT and cfg.recent_campaigns.count("C:/c5") == 1


def test_transcription_settings(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    config.save(Config(transcription_model="small", transcription_device="cpu",
                       audio_language="it"), path)  # fmt: skip
    got = config.load(path)
    assert (got.transcription_model, got.transcription_device, got.audio_language) == (
        "small",
        "cpu",
        "it",
    )
    path.write_text('transcription_device = "tpu"\naudio_language = "Italian"\n', encoding="utf-8")
    got = config.load(path)
    assert got.transcription_device is None and got.audio_language is None


def test_llm_settings(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    config.save(Config(llm_provider="ollama", llm_model="qwen3:8b",
                       ollama_url="http://pc:11434"), path)  # fmt: skip
    got = config.load(path)
    assert (got.llm_provider, got.llm_model, got.ollama_url) == (
        "ollama",
        "qwen3:8b",
        "http://pc:11434",
    )
    path.write_text('llm_provider = "gemini"\nllm_model = 3\n', encoding="utf-8")
    got = config.load(path)
    assert got.llm_provider is None and got.llm_model is None

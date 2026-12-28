"""The switch of the AI features (M4-10): off, nothing in the app calls a language model or
prepares material for one. Kept apart from :mod:`.llm`, whose SDKs are slow to import.

``ai_enabled`` in ``config.toml`` is the user's choice. Without it the features are off, unless
this PC already used them before the switch existed: a provider or a model in the settings, or a
key stored for the default provider."""

from __future__ import annotations

from bg3chronicles.config import Config
from bg3chronicles.write import keys

DEFAULT_PROVIDER = "anthropic"


def enabled(cfg: Config) -> bool:
    if cfg.ai_enabled is not None:
        return cfg.ai_enabled
    if cfg.llm_provider or cfg.llm_model:
        return True
    try:
        return keys.has(DEFAULT_PROVIDER)
    except keys.SecretError:
        return False


def settle(cfg: Config) -> bool:
    """Write down that the features are on when that was only inferred, before a change (a key
    removed) that would turn them off by surprise. True when ``cfg`` changed."""
    if cfg.ai_enabled is None and enabled(cfg):
        cfg.ai_enabled = True
        return True
    return False

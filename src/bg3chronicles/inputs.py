"""What an extraction reads besides the save: the game texts and the lookup tables of the game's
version, when the game and the cache exist. Shared by the API and the command line (M1-12)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from bg3chronicles.gamepaths import GameInstall
from bg3chronicles.lookup import cache_dir, cache_status
from bg3chronicles.save import load_lookup


def extraction_inputs(game: GameInstall | None, language: str, lookup_root: Path) -> dict[str, Any]:
    """``loca`` (the ``Localization/<language>.pak``) and ``lookup`` (the tables), each only
    when present; empty without a game."""
    if game is None:
        return {}
    out: dict[str, Any] = {}
    pak = game.localization / f"{language}.pak"
    if pak.is_file():
        out["loca"] = pak
    version = game.version or "unknown"
    if cache_status(lookup_root, version, language) == "ready":
        out["lookup"] = load_lookup(cache_dir(lookup_root, version, language))
    return out

"""The names Whisper should spell right (M2-05): the campaign's glossary.

Terms come, in this order, from ``campaign.toml`` (players, then player characters, companions
and hirelings), from the user's own terms (``glossary`` in ``campaign.toml``), and from a
snapshot: the speakers of its dialogs, most recent first, then the places of those dialogs.
Terms the user removed (``glossary_exclude``) stay listed but out of the prompt.

The prompt is the terms joined by commas, cut at a term boundary: Whisper keeps at most half of
its 448-token context for the initial prompt, about 600 characters of names.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bg3chronicles.campaign.config import CampaignConfig

MAX_PROMPT = 600
SOURCES = ("player", "character", "extra", "npc", "place")
SNAPSHOT_TERMS = 40  # at most this many speakers and places from a snapshot


@dataclass(frozen=True)
class Term:
    text: str
    source: str  # one of SOURCES
    excluded: bool = False


def _usable(text: str) -> bool:
    # U+FFFD: a name the save decoded badly would teach Whisper a wrong spelling
    return bool(text) and "�" not in text


def snapshot_terms(snapshot_dir: Path | None) -> list[tuple[str, str]]:
    """Speakers (``npc``) and places (``place``) of a snapshot's dialogs, most recent first."""
    if snapshot_dir is None:
        return []
    try:
        state = json.loads((snapshot_dir / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    dialogs = [d for d in state.get("dialogs") or [] if isinstance(d, dict)]
    dialogs.sort(key=lambda d: (d.get("day") or 0, d.get("t") or 0), reverse=True)
    out: list[tuple[str, str]] = []
    for key, source in (("speaker", "npc"), ("place", "place")):
        for d in dialogs:
            text = str(d.get(key) or "").strip()
            if _usable(text) and (text, source) not in out:
                out.append((text, source))
    return out[:SNAPSHOT_TERMS]


def terms(cfg: CampaignConfig | None, snapshot: list[tuple[str, str]]) -> list[Term]:
    """The glossary: each name once (case ignored), in the order of the module docstring."""
    found: list[tuple[str, str]] = []
    if cfg is not None:
        found += [(p.nickname, "player") for p in cfg.players]
        found += [(c.name, "character") for c in cfg.characters]
        found += [(t, "extra") for t in cfg.glossary]
    found += snapshot
    excluded = {t.casefold() for t in cfg.glossary_exclude} if cfg else set()
    out: list[Term] = []
    seen: set[str] = set()
    for text, source in found:
        text = text.strip()
        if not _usable(text) or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        out.append(Term(text, source, text.casefold() in excluded))
    return out


def _fit(glossary: list[Term], limit: int) -> list[str]:
    words: list[str] = []
    size = 0
    for t in glossary:
        if t.excluded:
            continue
        extra = len(t.text) + (2 if words else 0)
        if size + extra > limit:
            break
        words.append(t.text)
        size += extra
    return words


def prompt(glossary: list[Term], limit: int = MAX_PROMPT, frame: str = "{names}") -> str | None:
    """The initial prompt: the terms not excluded, as many as fit in ``limit`` characters, put
    in ``frame`` (a sentence in the language of the audio with a ``{names}`` slot: a bare list
    of capitalised names makes Whisper capitalise and comma-join everything it writes)."""
    names = _fit(glossary, limit - len(frame.replace("{names}", "")))
    return frame.replace("{names}", ", ".join(names)) if names else None


def view(glossary: list[Term], frame: str = "{names}") -> dict[str, Any]:
    """For the API: the terms, the prompt and how many terms it holds. ``max_chars`` is the
    room for names once the frame is counted."""
    room = MAX_PROMPT - len(frame.replace("{names}", ""))
    used = _fit(glossary, room)
    kept = [t for t in glossary if not t.excluded]
    return {
        "terms": [{"text": t.text, "source": t.source, "excluded": t.excluded} for t in glossary],
        "prompt": frame.replace("{names}", ", ".join(used)) if used else None,
        "in_prompt": len(used),
        "left_out": len(kept) - len(used),
        "max_chars": room,
    }

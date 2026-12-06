"""Segments Whisper invents (M2-05): to leave out of the merged transcript.

Whisper was trained on subtitled video, so over silence or noise it tends to write the credits
of a subtitler or the goodbye of a video ("Sottotitoli a cura di QTSS", "Thanks for watching"),
to repeat the line before, or to loop a few words. The track files keep everything Whisper wrote;
only the merged transcript leaves these out, and lists them with the reason.

Rules, in order:

- ``phrase``: the text is (or starts with) a known credit or video goodbye;
- ``weak_phrase``: a short goodbye that people also say ("Grazie a tutti") while Whisper
  thought the segment was likely silence (``no_speech`` at least ``WEAK_NO_SPEECH``);
- ``silence``: ``no_speech`` at least ``NO_SPEECH`` with low confidence, Whisper's own rule for
  silent windows, applied again because VAD can hand it noise;
- ``loop``: many words with very few distinct ones ("e poi e poi e poi ...");
- ``repeat``: the same text (at least ``REPEAT_WORDS`` words) as the previous kept segment of
  the same track, less than ``REPEAT_GAP`` seconds later.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

NO_SPEECH = 0.6
LOW_CONFIDENCE = 0.4
WEAK_NO_SPEECH = 0.3
LOOP_WORDS = 8
LOOP_RATIO = 0.3
REPEAT_WORDS = 3
REPEAT_GAP = 30.0

# normalised (see norm): lower case, no accents, no punctuation
PHRASES = (
    # Italian
    "sottotitoli a cura di",
    "sottotitoli creati dalla comunita amara org",
    "sottotitoli e revisione a cura di",
    "sottotitoli di",
    "a cura di qtss",
    "grazie per la visione",
    "grazie a tutti per la visione",
    "grazie per l attenzione e alla prossima",
    "iscriviti al canale",
    "iscrivetevi al canale",
    "non dimenticate di iscrivervi",
    "amara org",
    # English
    "thanks for watching",
    "thank you for watching",
    "thank you so much for watching",
    "subtitles by",
    "subtitles created by",
    "please subscribe",
    "like and subscribe",
    "don t forget to subscribe",
)
WEAK_PHRASES = (
    "grazie a tutti",
    "grazie",
    "grazie mille",
    "ciao a tutti",
    "alla prossima",
    "thank you",
    "thanks",
    "bye",
)


def norm(text: str) -> str:
    """Lower case, accents and punctuation removed, spaces collapsed."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^\w]+", " ", plain).split())


def reason(segment: dict[str, Any], previous: dict[str, Any] | None) -> str | None:
    """Why ``segment`` is left out (one of the rules above), or None to keep it.
    ``previous`` is the last kept segment of the same track."""
    text = norm(segment["text"])
    if not text:
        return "empty"
    if any(text == p or text.startswith(p + " ") for p in PHRASES):
        return "phrase"
    no_speech = segment.get("no_speech") or 0.0
    if text in WEAK_PHRASES and no_speech >= WEAK_NO_SPEECH:
        return "weak_phrase"
    if no_speech >= NO_SPEECH and (segment.get("confidence") or 0.0) < LOW_CONFIDENCE:
        return "silence"
    words = text.split()
    if len(words) >= LOOP_WORDS and len(set(words)) / len(words) < LOOP_RATIO:
        return "loop"
    if (
        previous is not None
        and len(words) >= REPEAT_WORDS
        and norm(previous["text"]) == text
        and segment["start"] - previous["end"] < REPEAT_GAP
    ):
        return "repeat"
    return None

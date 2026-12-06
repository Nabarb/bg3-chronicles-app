"""Local speech to text (M2-03, ADR-012): pinned Whisper models and cuBLAS downloaded on first
use, faster-whisper imported only when a transcription starts."""

from bg3chronicles.transcribe.download import DownloadError
from bg3chronicles.transcribe.engine import (
    Options,
    Result,
    Segment,
    Transcriber,
    WhisperTranscriber,
)
from bg3chronicles.transcribe.models import DEFAULT_MODEL, MODELS, TranscribeError

__all__ = ["DEFAULT_MODEL", "MODELS", "DownloadError", "Options", "Result", "Segment",
           "TranscribeError", "Transcriber", "WhisperTranscriber"]  # fmt: skip

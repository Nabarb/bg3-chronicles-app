r"""Real transcription (M2-03), skipped without private data: 60 seconds of one track of a real
Craig zip (``BG3C_PRIVATE_CRAIG``) with a model already downloaded under ``BG3C_WHISPER_ROOT``
(default ``%LOCALAPPDATA%\BG3Chronicles``). Nothing is downloaded here except cuBLAS on a GPU."""

from __future__ import annotations

import os
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from bg3chronicles.jobs import CancelToken
from bg3chronicles.transcribe import models
from bg3chronicles.transcribe.engine import Options, WhisperTranscriber

WINDOW = (1800.0, 60.0)  # from 30:00, as in the M2-15 spike


def _frames(data: bytes) -> Iterator[bytes]:
    i = 0
    while i + 7 <= len(data):
        n = ((data[i + 3] & 3) << 11) | (data[i + 4] << 3) | (data[i + 5] >> 5)
        if n < 7:
            return
        yield data[i : i + n]
        i += n


def _cut(zip_path: Path, out: Path) -> Path:
    """The biggest AAC track of the zip, cut to ``WINDOW`` (frames of 1024 samples at 48 kHz)."""
    with zipfile.ZipFile(zip_path) as z:
        tracks = [i for i in z.infolist() if re.match(r"^\d+-.+\.aac$", i.filename)]
        data = z.read(max(tracks, key=lambda i: i.file_size))
    per = 1024 / 48000
    a, b = int(WINDOW[0] / per), int(sum(WINDOW) / per)
    out.write_bytes(b"".join(f for k, f in enumerate(_frames(data)) if a <= k < b))
    return out


@pytest.mark.private
def test_real_track(tmp_path: Path) -> None:
    craig = os.environ.get("BG3C_PRIVATE_CRAIG")
    if not craig or not Path(craig).is_file():
        pytest.skip("BG3C_PRIVATE_CRAIG not set")
    root = Path(os.environ.get("BG3C_WHISPER_ROOT") or models.data_root())
    if not models.model_installed(models.DEFAULT_MODEL, root):
        pytest.skip(f"{models.DEFAULT_MODEL} is not downloaded under {root}")
    audio = _cut(Path(craig), tmp_path / "cut.aac")
    engine = WhisperTranscriber(root)
    options = Options(language="it")
    engine.prepare(options, cancel=CancelToken())
    seen: list[float] = []
    result = engine.transcribe(audio, options, seen.append, CancelToken())
    assert result.language == "it" and 59 <= result.duration_s <= 61
    assert result.segments and all(s.text for s in result.segments)
    assert all(0 <= s.start < s.end <= 61 for s in result.segments)
    assert seen == sorted(seen) and len(seen) == len(result.segments)

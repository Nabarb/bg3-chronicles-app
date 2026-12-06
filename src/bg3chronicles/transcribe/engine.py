"""Speech to text for one audio track (M2-03, ADR-012).

:class:`Transcriber` is the interface the session job uses; :class:`WhisperTranscriber` runs
faster-whisper in this process. faster-whisper and ctranslate2 are imported only when a model is
loaded, so the rest of the app starts without them.

On ``auto`` the device is the NVIDIA GPU when ctranslate2 sees one, else the CPU. On GPU the model
runs in float16 and needs cuBLAS (downloaded on first use, see :mod:`.models`); if cuBLAS does not
load, the track is transcribed on the CPU (int8) and a ``cuda_failed`` warning is kept.
"""

from __future__ import annotations

import math
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from bg3chronicles.jobs import CancelToken, ProgressFn, no_progress
from bg3chronicles.transcribe import models, runtime
from bg3chronicles.transcribe.download import Opener
from bg3chronicles.transcribe.models import TranscribeError

Device = Literal["auto", "cuda", "cpu"]
DEVICES: tuple[Device, ...] = ("auto", "cuda", "cpu")
COMPUTE = {"cuda": "float16", "cpu": "int8"}
# settings of the M2-15 spike (and of bg3-whisper before it)
BEAM_SIZE = 5
VAD = {"min_silence_duration_ms": 500}
# A Whisper segment can bracket utterances minutes apart once VAD has cut the silence out (seen
# on Session 04: 170 s for 47 words); with word timestamps a segment is split where two words
# are further apart than this (M2-05), so the merged transcript keeps the order of speech.
SPLIT_GAP = 3.0
Word = tuple[float, float, str]  # start, end, text with its leading space


@dataclass(frozen=True)
class Segment:
    start: float  # seconds from the start of the track
    end: float
    text: str
    confidence: float  # exp of the mean token log-probability, 0..1
    no_speech: float  # Whisper's probability that the segment is not speech


@dataclass(frozen=True)
class Options:
    model: str = models.DEFAULT_MODEL
    device: Device = "auto"
    language: str | None = None  # ISO 639-1; None: detected per track
    initial_prompt: str | None = None


@dataclass
class Result:
    segments: list[Segment]
    language: str
    duration_s: float
    device: str
    compute: str
    warnings: list[str] = field(default_factory=list)


SecondsFn = Callable[[float], None]  # seconds of audio done so far


class Transcriber(Protocol):
    def prepare(self, options: Options, progress: ProgressFn, cancel: CancelToken) -> list[str]:
        """Download what ``options`` need (model, cuBLAS); returns warnings."""
        ...

    def transcribe(self, audio: Path, options: Options, done: SecondsFn,
                   cancel: CancelToken) -> Result: ...  # fmt: skip


def split_words(words: list[Word], gap: float = SPLIT_GAP) -> list[tuple[float, float, str]]:
    """Group a segment's words where the pause between two words exceeds ``gap``: each group
    becomes (start of its first word, end of its last, text)."""
    groups: list[list[Word]] = []
    for w in words:
        if groups and w[0] - groups[-1][-1][1] <= gap:
            groups[-1].append(w)
        else:
            groups.append([w])
    out = []
    for g in groups:
        text = "".join(w[2] for w in g).strip()
        if text:
            out.append((round(g[0][0], 2), round(g[-1][1], 2), text))
    return out


def physical_cores() -> int:
    """Physical CPU cores (not threads): the number of CPU threads Whisper uses."""
    logical = os.cpu_count() or 1
    if sys.platform != "win32":  # pragma: no cover - the app runs on Windows
        return logical
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    length = wintypes.DWORD(0)
    kernel.GetLogicalProcessorInformationEx(0, None, ctypes.byref(length))
    buf = ctypes.create_string_buffer(length.value)
    if not length.value or not kernel.GetLogicalProcessorInformationEx(
        0, buf, ctypes.byref(length)
    ):
        return max(1, logical // 2)  # pragma: no cover
    count, offset = 0, 0
    while offset < length.value:
        size = int.from_bytes(buf.raw[offset + 4 : offset + 8], "little")
        if size <= 0:  # pragma: no cover
            break
        count, offset = count + 1, offset + size
    return max(1, count)


def gpu_count() -> int:
    """NVIDIA GPUs ctranslate2 can use (0 without a driver or without the engine)."""
    if not runtime.activate():
        return 0
    try:
        import ctranslate2  # type: ignore[import-untyped]

        return int(ctranslate2.get_cuda_device_count())
    except Exception:  # pragma: no cover - any loader error means no GPU
        return 0


def resolve_device(device: Device, gpus: Callable[[], int] = gpu_count) -> str:
    if device == "cpu":
        return "cpu"
    if gpus() > 0:
        return "cuda"
    if device == "cuda":
        raise TranscribeError("no_gpu")
    return "cpu"


def add_cuda_path(folder: Path) -> None:
    """Make the downloaded cuBLAS DLLs loadable by ctranslate2."""
    if hasattr(os, "add_dll_directory"):  # pragma: no branch - Windows
        os.add_dll_directory(str(folder))
    path = os.environ.get("PATH", "")
    if str(folder) not in path.split(os.pathsep):
        os.environ["PATH"] = str(folder) + os.pathsep + path


class WhisperTranscriber:  # pragma: no cover - needs the model; see the private test
    """faster-whisper in this process; a loaded model is kept for the next tracks."""

    def __init__(self, root: Path | None = None, opener: Opener | None = None) -> None:
        self.root = root
        self.opener = opener
        self._loaded: tuple[str, str, Any] | None = None  # model, device, WhisperModel
        self.device: str | None = None

    def prepare(self, options: Options, progress: ProgressFn = no_progress,
                cancel: CancelToken | None = None) -> list[str]:  # fmt: skip
        if not runtime.activate(self.root):
            raise TranscribeError("engine_missing")
        spec = models.spec(options.model)
        device = resolve_device(options.device)
        if device == "cpu" and spec.gpu_only:
            raise TranscribeError("model_needs_gpu", model=options.model)
        warnings: list[str] = []
        if device == "cuda":
            add_cuda_path(models.download_cublas(self.root, progress, cancel, self.opener))
        models.download_model(options.model, self.root, progress, cancel, self.opener)
        self.device = device
        return warnings

    def _model(self, name: str, device: str) -> Any:
        if self._loaded and self._loaded[:2] == (name, device):
            return self._loaded[2]
        from faster_whisper import WhisperModel  # type: ignore[import-untyped]

        model = WhisperModel(str(models.model_dir(name, self.root)), device=device,
                             compute_type=COMPUTE[device],
                             cpu_threads=physical_cores() if device == "cpu" else 0)  # fmt: skip
        self._loaded = (name, device, model)
        return model

    def _run(self, audio: Path, options: Options, device: str, done: SecondsFn,
             cancel: CancelToken) -> Result:  # fmt: skip
        model = self._model(options.model, device)
        segments, info = model.transcribe(
            str(audio), language=options.language, initial_prompt=options.initial_prompt,
            beam_size=BEAM_SIZE, vad_filter=True, vad_parameters=VAD,
            condition_on_previous_text=False, word_timestamps=True,
        )  # fmt: skip
        out = []
        for s in segments:
            cancel.check()
            confidence = round(math.exp(s.avg_logprob), 3)
            words = [(w.start, w.end, w.word) for w in s.words or []]
            parts = split_words(words, SPLIT_GAP) if words else [(s.start, s.end, s.text.strip())]
            for start, end, text in parts:
                out.append(Segment(round(start, 2), round(end, 2), text, confidence,
                                   round(s.no_speech_prob, 3)))  # fmt: skip
            done(s.end)
        return Result(out, info.language, round(info.duration, 2), device, COMPUTE[device])

    def transcribe(self, audio: Path, options: Options, done: SecondsFn,
                   cancel: CancelToken) -> Result:  # fmt: skip
        device = self.device or resolve_device(options.device)
        try:
            return self._run(audio, options, device, done, cancel)
        except RuntimeError as err:
            if device != "cuda" or isinstance(err, TranscribeError):
                raise
            # cuBLAS or the driver failed: this and the next tracks go to the CPU
            self.device = "cpu"
            result = self._run(audio, options, "cpu", done, cancel)
            result.warnings.append("cuda_failed")
            return result


def self_check(root: Path | None = None) -> dict[str, Any]:
    """What the packaged app needs to transcribe, short of a model: faster-whisper and
    ctranslate2 import (from the engine folder in the packaged app), PyAV decodes audio, the
    Silero VAD runs. For ``gui --selftest``."""
    import io
    import struct
    import time

    t0 = time.perf_counter()
    out: dict[str, Any] = {"ok": False, "installed": runtime.activate(root)}
    try:
        import ctranslate2
        import faster_whisper
        from faster_whisper.audio import decode_audio  # type: ignore[import-untyped]
        from faster_whisper.vad import get_speech_timestamps  # type: ignore[import-untyped]

        rate = 16000
        samples = bytes(rate * 2)  # one second of silence, 16-bit mono
        wav = (b"RIFF" + struct.pack("<I", 36 + len(samples)) + b"WAVEfmt "
               + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data"
               + struct.pack("<I", len(samples)) + samples)  # fmt: skip
        audio = decode_audio(io.BytesIO(wav), sampling_rate=rate)
        speech = get_speech_timestamps(audio)
        out.update(
            ok=len(audio) == rate and speech == [],
            faster_whisper=faster_whisper.__version__,
            ctranslate2=ctranslate2.__version__,
            cpu_compute=sorted(ctranslate2.get_supported_compute_types("cpu")),
            cpu_threads=physical_cores(),
            gpus=gpu_count(),
        )
    except Exception as err:  # pragma: no cover - reported, not raised
        out["error"] = repr(err)
    out["seconds"] = round(time.perf_counter() - t0, 2)
    return out

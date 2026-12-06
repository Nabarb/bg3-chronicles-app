"""A transcriber that reads nothing (M2-03): one segment per second of the track's duration,
saying which file it came from; ``fail_on`` raises on that track, ``cuda_failed`` adds the
warning a GPU fallback leaves."""

from __future__ import annotations

from pathlib import Path

from bg3chronicles.jobs import CancelToken, ProgressFn
from bg3chronicles.transcribe.engine import Options, Result, SecondsFn, Segment


class FakeTranscriber:
    def __init__(self, fail_on: str | None = None, warnings: list[str] | None = None,
                 cuda_failed: bool = False) -> None:  # fmt: skip
        self.fail_on = fail_on
        self.prepare_warnings = warnings or []
        self.cuda_failed = cuda_failed
        self.calls: list[str] = []
        self.prepared: list[Options] = []

    def prepare(self, options: Options, progress: ProgressFn, cancel: CancelToken) -> list[str]:
        self.prepared.append(options)
        progress("model", 1, 1)
        return list(self.prepare_warnings)

    def transcribe(self, audio: Path, options: Options, done: SecondsFn,
                   cancel: CancelToken) -> Result:  # fmt: skip
        self.calls.append(audio.name)
        if self.fail_on and self.fail_on in audio.name:
            raise RuntimeError("boom")
        n = max(1, audio.stat().st_size // 500)
        segments = []
        for i in range(n):
            cancel.check()
            segments.append(Segment(float(i), i + 0.9, f"{audio.stem} {i}", 0.9, 0.01))
            done(i + 0.9)
        return Result(segments, options.language or "it", float(n), "cpu", "int8",
                      ["cuda_failed"] if self.cuda_failed else [])  # fmt: skip

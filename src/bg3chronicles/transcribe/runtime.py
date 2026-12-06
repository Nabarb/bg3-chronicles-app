"""The optional transcription engine (M2-17, ADR-013).

The app package does not contain faster-whisper and the libraries it needs. When the user turns
transcription on, their wheels (pinned in ``engine_lock``) are downloaded and unpacked into
``<data root>/engine/<VERSION>``, which is then added at the end of ``sys.path``: modules the app
already has win, the others come from the engine folder. A development install has the engine
as a dev dependency and needs none of this.

Removing the engine also frees the models and cuBLAS. Files a running app has loaded cannot be
deleted on Windows: what is left is listed in ``_remove.json`` and deleted at the next start.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import shutil
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

from bg3chronicles.jobs import CancelToken, ProgressFn, no_progress
from bg3chronicles.transcribe import engine_lock, models
from bg3chronicles.transcribe.download import Opener, fetch

ENGINE = "engine"
WHEELS_DIR = "_wheels"
PENDING = "_remove.json"
MODULES = ("faster_whisper", "ctranslate2", "av")


def engine_root(root: Path | None = None) -> Path:
    return (root or models.data_root()) / ENGINE


def engine_dir(root: Path | None = None) -> Path:
    return engine_root(root) / engine_lock.VERSION


def size() -> int:
    """Bytes to download."""
    return sum(p.size for *_, p in engine_lock.WHEELS)


def _pending(root: Path) -> list[str]:
    try:
        names = json.loads((root / PENDING).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []


def installed(root: Path | None = None) -> bool:
    """The engine folder of this version is complete (and not waiting to be removed)."""
    root = root or models.data_root()
    folder = engine_dir(root)
    if ENGINE in _pending(root):
        return False
    try:
        marker = json.loads((folder / models.MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(marker, dict) and marker.get("version") == engine_lock.VERSION


def activate(root: Path | None = None) -> bool:
    """Make an installed engine importable; True when the engine can be imported (also when it
    comes with the environment, as in development)."""
    if installed(root):
        folder = str(engine_dir(root))
        if folder not in sys.path:
            sys.path.append(folder)
            importlib.invalidate_caches()
    return available()


def available() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in MODULES)


def _target(name: str) -> PurePosixPath | None:
    """Where a wheel member goes in the engine folder (None: not needed)."""
    path = PurePosixPath(name)
    parts = path.parts
    if not parts or path.is_absolute() or ".." in parts or ":" in parts[0]:
        return None
    if parts[0].endswith(".data"):
        if len(parts) > 2 and parts[1] in ("purelib", "platlib"):
            return PurePosixPath(*parts[2:])
        return None  # scripts, headers, data: not used by the app
    return path


def unpack(wheel: Path, dest: Path) -> None:
    """Unpack a wheel as pip would for the files the app imports (packages and ``.dist-info``)."""
    with zipfile.ZipFile(wheel) as zf:
        for info in zf.infolist():
            target = _target(info.filename)
            if target is None or info.is_dir():
                continue
            out = dest.joinpath(*target.parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def install(
    root: Path | None = None,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
    opener: Opener | None = None,
) -> Path:
    """Download and unpack the engine (phase ``engine``, in bytes); a stopped download resumes."""
    root = root or models.data_root()
    token = cancel or CancelToken()
    _forget_pending(root, ENGINE)
    folder = engine_dir(root)
    if installed(root):
        activate(root)
        return folder
    base = engine_root(root)
    wheels = base / WHEELS_DIR
    total, done = size(), 0
    progress("engine", 0, total)

    def tick(n: int) -> None:
        nonlocal done
        done += n
        progress("engine", done, total)

    files = [fetch(p, wheels / file, tick, token, opener) for _, _, file, p in engine_lock.WHEELS]
    part = base / (engine_lock.VERSION + ".part")
    shutil.rmtree(part, ignore_errors=True)
    for file in files:
        token.check()
        unpack(file, part)
    marker = {"version": engine_lock.VERSION, "platform": engine_lock.PLATFORM}
    (part / models.MARKER).write_text(json.dumps(marker), encoding="utf-8")
    shutil.rmtree(folder, ignore_errors=True)
    part.rename(folder)
    shutil.rmtree(wheels, ignore_errors=True)
    cleanup(root)
    activate(root)
    return folder


def _forget_pending(root: Path, name: str) -> None:
    names = _pending(root)
    if name in names:
        _write_pending(root, [n for n in names if n != name])


def _write_pending(root: Path, names: list[str]) -> None:
    path = root / PENDING
    if names:
        path.write_text(json.dumps(sorted(set(names))), encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


def remove(root: Path | None = None) -> bool:
    """Delete the engine, the models and cuBLAS. False when some files are in use: they go at
    the next start (``cleanup``) and the engine counts as removed already."""
    root = root or models.data_root()
    left = []
    for name in (ENGINE, "models", "cuda"):
        path = root / name
        shutil.rmtree(path, ignore_errors=True)
        if path.exists():
            left.append(name)
    _write_pending(root, left)
    folder = str(engine_dir(root))
    if folder in sys.path:  # modules already imported stay until the app restarts
        sys.path.remove(folder)
        importlib.invalidate_caches()
    return not left


def cleanup(root: Path | None = None) -> None:
    """At start: finish a removal, delete engine folders of other versions and interrupted
    unpacks (downloaded wheels stay, to resume)."""
    root = root or models.data_root()
    names = _pending(root)
    if names:
        for name in names:
            shutil.rmtree(root / name, ignore_errors=True)
        _write_pending(root, [n for n in names if (root / n).exists()])
    base = engine_root(root)
    if base.is_dir():
        for child in base.iterdir():
            if child.is_dir() and child.name not in (engine_lock.VERSION, WHEELS_DIR):
                shutil.rmtree(child, ignore_errors=True)


def pending(root: Path | None = None) -> list[str]:
    """Folders a removal could not delete yet (in use until the app restarts)."""
    return _pending(root or models.data_root())


def ready(root: Path | None = None) -> bool:
    """The engine can be used now: importable and not removed in this run of the app."""
    return ENGINE not in pending(root) and activate(root)


def enable(
    root: Path | None,
    model: str,
    device: str,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
    opener: Opener | None = None,
    gpus: Callable[[], int] | None = None,
) -> dict[str, Any]:
    """Turn transcription on: the engine, then cuBLAS if a GPU will be used, then the model
    (unless it needs a GPU there is not), so the first transcription starts at once."""
    spec = models.spec(model)
    install(root, progress, cancel, opener)
    if gpus is None:
        from bg3chronicles.transcribe.engine import gpu_count

        gpus = gpu_count
    cuda = device != "cpu" and gpus() > 0
    if cuda:
        models.download_cublas(root, progress, cancel, opener)
    with_model = cuda or not spec.gpu_only
    if with_model:
        models.download_model(model, root, progress, cancel, opener)
    return {"engine": engine_lock.VERSION, "cuda": cuda, "model": model if with_model else None}

"""Whisper models offered for transcription (M2-03, ADR-012) and the cuBLAS libraries for NVIDIA
GPUs, both downloaded on first use into ``%LOCALAPPDATA%\\BG3Chronicles``.

Models come from Hugging Face at a fixed revision, cuBLAS from its PyPI wheel at a fixed version;
sizes and SHA-256 are pinned here, so nothing else is asked of the network. A folder is complete
when its ``_complete.json`` marker names the pinned revision.
"""

from __future__ import annotations

import json
import os
import shutil
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from bg3chronicles.jobs import CancelToken, ProgressFn, no_progress
from bg3chronicles.transcribe.download import DownloadError, Opener, Pinned, fetch


class TranscribeError(RuntimeError):
    """``code`` and ``params`` as in the API: ``unknown_model``, ``model_needs_gpu``,
    ``no_gpu``, ``recording_missing``..."""

    def __init__(self, code: str, **params: object) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


MARKER = "_complete.json"
DEFAULT_MODEL = "large-v3-turbo"


@dataclass(frozen=True)
class ModelSpec:
    name: str
    repo: str
    revision: str
    files: tuple[tuple[str, int, str], ...]  # name, size, sha256
    gpu_only: bool = False  # offered on CPU too unless set

    @property
    def size(self) -> int:
        return sum(s for _, s, _ in self.files)

    def pinned(self) -> list[tuple[str, Pinned]]:
        base = f"https://huggingface.co/{self.repo}/resolve/{self.revision}/"
        return [(n, Pinned(base + n, s, h)) for n, s, h in self.files]


_TURBO = ModelSpec(
    "large-v3-turbo", "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
    (
        ("config.json", 2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
        ("model.bin", 1617884929,
         "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        ("preprocessor_config.json", 340,
         "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2710337,
         "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
        ("vocabulary.json", 1068114,
         "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    ),
)  # fmt: skip
_LARGE = ModelSpec(
    "large-v3", "Systran/faster-whisper-large-v3", "edaa852ec7e145841d8ffdb056a99866b5f0a478",
    (
        ("config.json", 2394, "a9306624f5ec14270a014b647e5c316b6e03a662c369758d1b90697a7b0655b9"),
        ("model.bin", 3087284237,
         "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1"),
        ("preprocessor_config.json", 340,
         "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2480617,
         "6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca"),
        ("vocabulary.json", 1068114,
         "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    ),
    gpu_only=True,
)  # fmt: skip
_SMALL = ModelSpec(
    "small", "Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120",
    (
        ("config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
        ("model.bin", 483546902,
         "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        ("tokenizer.json", 2203239,
         "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861,
         "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    ),
)  # fmt: skip
MODELS: dict[str, ModelSpec] = {m.name: m for m in (_TURBO, _LARGE, _SMALL)}

# cuBLAS for CUDA 12: only its two DLLs are kept from the wheel
CUBLAS_VERSION = "12.9.2.10"
CUBLAS = Pinned(
    "https://files.pythonhosted.org/packages/20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1"
    "a385724393e505ed/nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
    553162896,
    "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661",
)
_CUBLAS_DLLS = ("nvidia/cublas/bin/cublas64_12.dll", "nvidia/cublas/bin/cublasLt64_12.dll")


def data_root(env: Mapping[str, str] = os.environ) -> Path:
    """``%LOCALAPPDATA%\\BG3Chronicles`` (``~/.cache/BG3Chronicles`` outside Windows)."""
    base = env.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".cache") / "BG3Chronicles"


def model_dir(name: str, root: Path | None = None) -> Path:
    return (root or data_root()) / "models" / name


def cuda_dir(root: Path | None = None) -> Path:
    return (root or data_root()) / "cuda"


def _complete(folder: Path, revision: str) -> bool:
    try:
        data = json.loads((folder / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("revision") == revision


def _mark(folder: Path, revision: str) -> None:
    (folder / MARKER).write_text(json.dumps({"revision": revision}), encoding="utf-8")


def spec(name: str) -> ModelSpec:
    try:
        return MODELS[name]
    except KeyError:
        raise TranscribeError("unknown_model", model=name) from None


def model_installed(name: str, root: Path | None = None) -> bool:
    m = spec(name)
    return _complete(model_dir(name, root), m.revision)


def cublas_installed(root: Path | None = None) -> bool:
    return _complete(cuda_dir(root), CUBLAS_VERSION)


class _Bytes:
    """Byte progress across several files, reported as one phase."""

    def __init__(self, phase: str, total: int, progress: ProgressFn) -> None:
        self.phase, self.total, self.done, self.progress = phase, total, 0, progress
        progress(phase, 0, total)

    def __call__(self, n: int) -> None:
        self.done += n
        self.progress(self.phase, min(self.done, self.total), self.total)


def download_model(
    name: str,
    root: Path | None = None,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
    opener: Opener | None = None,
) -> Path:
    """Download a model (phase ``model``) unless it is already there; returns its folder."""
    m = spec(name)
    folder = model_dir(name, root)
    if _complete(folder, m.revision):
        return folder
    token = cancel or CancelToken()
    tick = _Bytes("model", m.size, progress)
    for file, item in m.pinned():
        fetch(item, folder / file, tick, token, opener)
    _mark(folder, m.revision)
    return folder


def download_cublas(
    root: Path | None = None,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
    opener: Opener | None = None,
) -> Path:
    """Download the cuBLAS wheel (phase ``cuda``) and keep its two DLLs; returns their folder."""
    folder = cuda_dir(root)
    if _complete(folder, CUBLAS_VERSION):
        return folder
    token = cancel or CancelToken()
    folder.mkdir(parents=True, exist_ok=True)
    wheel = folder / f"cublas-{CUBLAS_VERSION}.whl"
    fetch(CUBLAS, wheel, _Bytes("cuda", CUBLAS.size, progress), token, opener)
    try:
        with zipfile.ZipFile(wheel) as z:
            for member in _CUBLAS_DLLS:
                with z.open(member) as src, (folder / Path(member).name).open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
    except (KeyError, zipfile.BadZipFile) as err:
        raise DownloadError("download_corrupt", url=CUBLAS.url) from err
    wheel.unlink()
    _mark(folder, CUBLAS_VERSION)
    return folder

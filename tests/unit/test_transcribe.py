"""Local transcription (M2-03): pinned downloads, models, cuBLAS, device choice."""

from __future__ import annotations

import hashlib
import io
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.transcribe import download, engine, models
from bg3chronicles.transcribe.download import DownloadError, Pinned, fetch
from bg3chronicles.transcribe.models import TranscribeError


class FakeServer:
    """Serves ``files`` by URL, honouring ``Range`` unless ``ranges`` is false."""

    def __init__(self, files: dict[str, bytes], ranges: bool = True) -> None:
        self.files, self.ranges = files, ranges
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request) -> Any:
        self.requests.append(request)
        url = request.full_url
        if url not in self.files:
            raise urllib.error.URLError("not found")
        data, status = self.files[url], 200
        rng = request.get_header("Range")
        if rng and self.ranges:
            data, status = data[int(rng.split("=")[1].rstrip("-")) :], 206
        body = io.BytesIO(data)
        body.status = status  # type: ignore[attr-defined]
        return body


def pin(url: str, data: bytes) -> Pinned:
    return Pinned(url, len(data), hashlib.sha256(data).hexdigest())


def test_fetch_and_resume(tmp_path: Path) -> None:
    data = bytes(range(256)) * 50_000  # 12.8 MB: several chunks
    item = pin("https://x/f.bin", data)
    server = FakeServer({item.url: data})
    ticks: list[int] = []
    dest = tmp_path / "m" / "f.bin"
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "f.bin.part").write_bytes(data[:3_000_000])
    fetch(item, dest, ticks.append, CancelToken(), server)
    assert dest.read_bytes() == data and sum(ticks) == len(data)
    assert server.requests[0].get_header("Range") == "bytes=3000000-"
    assert server.requests[0].get_header("User-agent") == download.USER_AGENT
    # already there: no request
    fetch(item, dest, ticks.append, CancelToken(), server)
    assert len(server.requests) == 1


def test_fetch_server_without_ranges(tmp_path: Path) -> None:
    data = b"abc" * 1000
    item = pin("https://x/f", data)
    (tmp_path / "f.part").write_bytes(data[:100])
    ticks: list[int] = []
    fetch(item, tmp_path / "f", ticks.append, CancelToken(), FakeServer({item.url: data}, False))
    assert (tmp_path / "f").read_bytes() == data and sum(ticks) == len(data)


def test_fetch_errors(tmp_path: Path) -> None:
    item = pin("https://x/f", b"right")
    with pytest.raises(DownloadError) as err:
        fetch(item, tmp_path / "f", lambda n: None, CancelToken(), FakeServer({item.url: b"wrong"}))
    assert err.value.code == "download_corrupt" and not (tmp_path / "f.part").exists()
    with pytest.raises(DownloadError, match="download_corrupt"):
        fetch(item, tmp_path / "f", lambda n: None, CancelToken(),
              FakeServer({item.url: b"right and more"}))  # fmt: skip
    with pytest.raises(DownloadError, match="download_failed"):
        fetch(item, tmp_path / "f", lambda n: None, CancelToken(), FakeServer({}))
    (tmp_path / "f.part").write_bytes(b"far too long already")
    fetch(item, tmp_path / "f", lambda n: None, CancelToken(), FakeServer({item.url: b"right"}))
    assert (tmp_path / "f").read_bytes() == b"right"
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        fetch(pin("https://x/g", b"g"), tmp_path / "g", lambda n: None, token,
              FakeServer({"https://x/g": b"g"}))  # fmt: skip


@pytest.fixture
def tiny(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files = {"config.json": b"{}", "model.bin": b"\1" * 5000}
    spec = models.ModelSpec("tiny", "org/tiny", "rev1",
                            tuple((n, len(d), hashlib.sha256(d).hexdigest())
                                  for n, d in files.items()))  # fmt: skip
    monkeypatch.setitem(models.MODELS, "tiny", spec)
    return {f"https://huggingface.co/org/tiny/resolve/rev1/{n}": d for n, d in files.items()}


def test_download_model(tmp_path: Path, tiny: dict[str, bytes]) -> None:
    assert not models.model_installed("tiny", tmp_path)
    events: list[tuple[str, int, int]] = []
    folder = models.download_model("tiny", tmp_path, lambda *e: events.append(e),
                                   opener=FakeServer(tiny))  # fmt: skip
    assert folder == tmp_path / "models" / "tiny"
    assert (folder / "model.bin").read_bytes() == b"\1" * 5000
    assert models.model_installed("tiny", tmp_path)
    assert events[0] == ("model", 0, 5002) and events[-1] == ("model", 5002, 5002)
    # complete: nothing downloaded again
    assert models.download_model("tiny", tmp_path, opener=FakeServer({})) == folder
    (folder / models.MARKER).write_text("not json")
    assert not models.model_installed("tiny", tmp_path)
    with pytest.raises(TranscribeError) as err:
        models.model_installed("medium", tmp_path)
    assert err.value.code == "unknown_model" and err.value.params == {"model": "medium"}


def test_model_table() -> None:
    assert models.DEFAULT_MODEL in models.MODELS
    assert list(models.MODELS) == ["large-v3-turbo", "large-v3", "small"]
    assert models.MODELS["large-v3"].gpu_only and not models.MODELS["small"].gpu_only
    assert round(models.MODELS["large-v3-turbo"].size / 1e9, 2) == 1.62
    assert models.data_root({"LOCALAPPDATA": "C:/L"}) == Path("C:/L/BG3Chronicles")
    assert models.data_root({}).name == "BG3Chronicles"


def _wheel(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_download_cublas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_ = "nvidia/cublas/bin/"
    wheel = _wheel({bin_ + "cublas64_12.dll": b"A", bin_ + "cublasLt64_12.dll": b"B",
                    "nvidia/cublas/include/x.h": b"C"})  # fmt: skip
    monkeypatch.setattr(models, "CUBLAS", pin("https://pypi/cublas.whl", wheel))
    events: list[tuple[str, int, int]] = []
    server = FakeServer({"https://pypi/cublas.whl": wheel})
    folder = models.download_cublas(tmp_path, lambda *e: events.append(e), opener=server)
    assert sorted(p.name for p in folder.iterdir()) == [
        "_complete.json",
        "cublas64_12.dll",
        "cublasLt64_12.dll",
    ]
    assert models.cublas_installed(tmp_path) and events[-1][0] == "cuda"
    assert models.download_cublas(tmp_path, opener=FakeServer({})) == folder

    bad = _wheel({"other.dll": b""})
    monkeypatch.setattr(models, "CUBLAS", pin("https://pypi/bad.whl", bad))
    with pytest.raises(DownloadError, match="download_corrupt"):
        models.download_cublas(tmp_path / "b", opener=FakeServer({"https://pypi/bad.whl": bad}))


def test_resolve_device() -> None:
    assert engine.resolve_device("cpu", lambda: 1) == "cpu"
    assert engine.resolve_device("auto", lambda: 1) == "cuda"
    assert engine.resolve_device("auto", lambda: 0) == "cpu"
    assert engine.resolve_device("cuda", lambda: 2) == "cuda"
    with pytest.raises(TranscribeError, match="no_gpu"):
        engine.resolve_device("cuda", lambda: 0)


def test_add_cuda_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    added: list[str] = []
    monkeypatch.setattr(engine.os, "add_dll_directory", added.append, raising=False)
    other = str(tmp_path / "bin")  # no drive letter: ":" separates PATH entries on Linux
    monkeypatch.setenv("PATH", other)
    engine.add_cuda_path(tmp_path)
    engine.add_cuda_path(tmp_path)
    assert added == [str(tmp_path)] * 2
    assert engine.os.environ["PATH"].split(engine.os.pathsep) == [str(tmp_path), other]


def test_physical_cores() -> None:
    assert 1 <= engine.physical_cores() <= (engine.os.cpu_count() or 1)


def test_self_check() -> None:
    out = engine.self_check()
    assert out["ok"], out
    assert out["faster_whisper"].startswith("1.2") and "int8" in out["cpu_compute"]


def test_split_words() -> None:
    words = [(0.0, 0.4, " Andiamo"), (0.5, 0.9, " al"), (1.0, 1.3, " campo."),
             (100.0, 100.5, " Sì,"), (100.6, 101.0, " certo."), (200.0, 200.1, " ")]  # fmt: skip
    assert engine.split_words(words) == [(0.0, 1.3, "Andiamo al campo."),
                                         (100.0, 101.0, "Sì, certo.")]  # fmt: skip
    assert engine.split_words(words[:3], gap=0.05) == [(0.0, 0.4, "Andiamo"), (0.5, 0.9, "al"),
                                                       (1.0, 1.3, "campo.")]  # fmt: skip
    assert engine.split_words([]) == []

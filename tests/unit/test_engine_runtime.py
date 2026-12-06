"""The optional transcription engine (M2-17, ADR-013): the wheel list, install, remove."""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.transcribe import engine, engine_lock, models, runtime
from tests.unit.test_transcribe import FakeServer, _wheel, pin

ROOT = Path(__file__).resolve().parents[2]


def test_engine_lock_is_current() -> None:
    spec = importlib.util.spec_from_file_location(
        "gen_engine_lock", ROOT / "scripts" / "gen_engine_lock.py"
    )
    assert spec and spec.loader
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen.OUT.read_text(encoding="utf-8") == gen.render(), (
        "run: uv run python scripts/gen_engine_lock.py"
    )


def test_engine_lock_content() -> None:
    names = {name for name, *_ in engine_lock.WHEELS}
    assert {"faster-whisper", "ctranslate2", "av", "numpy", "onnxruntime"} <= names
    assert "hf-xet" not in names  # not needed with local model folders
    assert not names & {"fastapi", "anyio", "click"}  # the app has those
    assert "anyio" in engine_lock.SHARED_MODULES
    for _, _, file, pinned in engine_lock.WHEELS:
        assert file.endswith(("-win_amd64.whl", "-none-any.whl")), file
        assert "cp312" in file or "abi3" in file or "none-any" in file
        assert pinned.url.endswith(file) and len(pinned.sha256) == 64
    assert runtime.size() == sum(p.size for *_, p in engine_lock.WHEELS)


@pytest.fixture
def fake_lock(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeServer]:
    """Two small wheels: a package with a ``.data/purelib`` part, and a module."""
    one = _wheel({
        "fakepkg_m217/__init__.py": b"VALUE = 1\n",
        "fakepkg_m217-1.0.dist-info/METADATA": b"Name: fakepkg-m217\nVersion: 1.0\n",
        "fakepkg_m217-1.0.data/purelib/fakepkg_m217_extra.py": b"X = 2\n",
        "fakepkg_m217-1.0.data/scripts/tool.exe": b"no",
        "../evil.py": b"no",
        "/abs.py": b"no",
        "C:/drive.py": b"no",
        "fakepkg_m217/sub/": b"",
    })  # fmt: skip
    two = _wheel({"fakemod_m217.py": b"Y = 3\n"})
    server = FakeServer({"https://x/one.whl": one, "https://x/two.whl": two})
    monkeypatch.setattr(engine_lock, "VERSION", "v1")
    monkeypatch.setattr(engine_lock, "WHEELS", (
        ("fakepkg-m217", "1.0", "one.whl", pin("https://x/one.whl", one)),
        ("fakemod-m217", "1.0", "two.whl", pin("https://x/two.whl", two)),
    ))  # fmt: skip
    monkeypatch.setattr(runtime, "MODULES", ("fakepkg_m217", "fakemod_m217"))
    saved = list(sys.path)
    yield server
    sys.path[:] = saved
    for name in ("fakepkg_m217", "fakepkg_m217_extra", "fakemod_m217"):
        sys.modules.pop(name, None)


def test_install_activate_remove(tmp_path: Path, fake_lock: FakeServer) -> None:
    root = tmp_path / "data"
    assert not runtime.installed(root) and not runtime.activate(root)
    seen: list[tuple[str, int, int]] = []
    folder = runtime.install(root, lambda p, d, t: seen.append((p, d, t)), opener=fake_lock)
    assert folder == root / "engine" / "v1"
    assert seen[0] == ("engine", 0, runtime.size()) and seen[-1][1] == runtime.size()
    assert (folder / "fakepkg_m217" / "__init__.py").is_file()
    assert (folder / "fakepkg_m217_extra.py").is_file()  # from .data/purelib
    assert (folder / "fakepkg_m217-1.0.dist-info" / "METADATA").is_file()
    assert not (folder / "tool.exe").exists() and not (folder.parent / "evil.py").exists()
    assert not (folder / "abs.py").exists() and not (folder / "drive.py").exists()
    assert not (root / "engine" / "_wheels").exists()
    assert runtime.installed(root) and runtime.ready(root)
    assert sys.path[-1] == str(folder) and sys.path.count(str(folder)) == 1
    import fakemod_m217  # type: ignore[import-not-found]

    assert fakemod_m217.Y == 3
    assert runtime.install(root, opener=fake_lock) == folder  # already there
    assert len(fake_lock.requests) == 2
    assert runtime.activate(root) and sys.path.count(str(folder)) == 1

    (root / "models").mkdir()
    (root / "cuda").mkdir()
    assert runtime.remove(root)
    assert not (root / "engine").exists() and not (root / "models").exists()
    assert str(folder) not in sys.path and not runtime.installed(root)
    assert runtime.pending(root) == []


def test_marker_checks(tmp_path: Path, fake_lock: FakeServer) -> None:
    folder = runtime.engine_dir(tmp_path)
    folder.mkdir(parents=True)
    (folder / models.MARKER).write_text("not json")
    assert not runtime.installed(tmp_path)
    (folder / models.MARKER).write_text(json.dumps({"version": "old"}))
    assert not runtime.installed(tmp_path)
    (folder / models.MARKER).write_text(json.dumps({"version": "v1"}))
    assert runtime.installed(tmp_path)


def test_install_cancelled_keeps_wheels(tmp_path: Path, fake_lock: FakeServer) -> None:
    token = CancelToken()

    def progress(phase: str, done: int, total: int) -> None:
        if done >= engine_lock.WHEELS[0][3].size:
            token.cancel()

    with pytest.raises(Cancelled):
        runtime.install(tmp_path, progress, token, fake_lock)
    assert (tmp_path / "engine" / "_wheels" / "one.whl").is_file()
    assert not runtime.installed(tmp_path)
    runtime.install(tmp_path, opener=fake_lock)
    assert runtime.installed(tmp_path)


def test_remove_in_use_finishes_at_next_start(
    tmp_path: Path, fake_lock: FakeServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.install(tmp_path, opener=fake_lock)
    real = shutil.rmtree

    def locked(path: object, ignore_errors: bool = False) -> None:
        if Path(str(path)).name != "engine":
            real(str(path), ignore_errors=ignore_errors)

    monkeypatch.setattr(runtime.shutil, "rmtree", locked)
    assert not runtime.remove(tmp_path)
    assert runtime.pending(tmp_path) == ["engine"]
    assert not runtime.installed(tmp_path) and not runtime.ready(tmp_path)
    runtime.cleanup(tmp_path)  # still in use
    assert runtime.pending(tmp_path) == ["engine"]
    monkeypatch.setattr(runtime.shutil, "rmtree", real)
    runtime.cleanup(tmp_path)  # next start
    assert runtime.pending(tmp_path) == [] and not (tmp_path / "engine").exists()

    # turning it on again forgets a pending removal of the engine (and finishes the others)
    (tmp_path / "cuda").mkdir()
    runtime._write_pending(tmp_path, ["engine", "cuda"])
    runtime.install(tmp_path, opener=fake_lock)
    assert runtime.pending(tmp_path) == [] and runtime.installed(tmp_path)
    assert not (tmp_path / "cuda").exists()


def test_pending_file_tolerates_junk(tmp_path: Path) -> None:
    (tmp_path / runtime.PENDING).write_text("{bad")
    assert runtime.pending(tmp_path) == []
    (tmp_path / runtime.PENDING).write_text('{"a": 1}')
    assert runtime.pending(tmp_path) == []
    (tmp_path / runtime.PENDING).write_text('["engine", 3]')
    assert runtime.pending(tmp_path) == ["engine"]


def test_cleanup_old_versions(tmp_path: Path, fake_lock: FakeServer) -> None:
    base = tmp_path / "engine"
    for name in ("old1", "v1.part", "v1", "_wheels"):
        (base / name).mkdir(parents=True)
    (base / "stray.txt").write_text("x")
    runtime.cleanup(tmp_path)
    assert sorted(p.name for p in base.iterdir()) == ["_wheels", "stray.txt", "v1"]
    runtime.cleanup(tmp_path / "nothing")  # no engine folder at all


def test_enable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(runtime, "install", lambda *a, **k: calls.append("engine"))
    monkeypatch.setattr(models, "download_cublas", lambda *a, **k: calls.append("cuda"))
    monkeypatch.setattr(models, "download_model", lambda name, *a, **k: calls.append(name))

    out = runtime.enable(tmp_path, "large-v3-turbo", "auto", gpus=lambda: 1)
    assert calls == ["engine", "cuda", "large-v3-turbo"]
    assert out == {"engine": engine_lock.VERSION, "cuda": True, "model": "large-v3-turbo"}
    calls.clear()
    out = runtime.enable(tmp_path, "large-v3-turbo", "cpu", gpus=lambda: 1)
    assert calls == ["engine", "large-v3-turbo"] and not out["cuda"]
    calls.clear()
    out = runtime.enable(tmp_path, "large-v3", "auto", gpus=lambda: 0)  # GPU-only model
    assert calls == ["engine"] and out["model"] is None
    calls.clear()
    monkeypatch.setattr(engine, "gpu_count", lambda: 0)
    runtime.enable(tmp_path, "small", "auto")  # default GPU check
    assert calls == ["engine", "small"]


def test_gpu_count_without_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime, "activate", lambda root=None: False)
    assert engine.gpu_count() == 0


def test_whisper_needs_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bg3chronicles.transcribe import Options
    from bg3chronicles.transcribe.models import TranscribeError

    monkeypatch.setattr(runtime, "activate", lambda root=None: False)
    with pytest.raises(TranscribeError) as err:
        engine.WhisperTranscriber(tmp_path).prepare(Options("small", "cpu", None, None))
    assert err.value.code == "engine_missing"

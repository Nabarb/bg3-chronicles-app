"""Run the untouched legacy tools (``legacy/bg3save``) as an oracle for the port.

The legacy code loads ``libzstd.so.1``/``liblz4.so.1`` with ctypes at import time and opens text
files with the platform encoding. To run it on Windows without editing it:

- ``ctypes.CDLL`` is stubbed during import, then the three functions that used it
  (``lspk.zstd_decompress``, ``lspk.lz4_fast``, ``lsf.lz4_frame``) are replaced by the wheels;
  the pure-Python LZ4 code of ``lspk`` (file table, frames in packages) stays legacy;
- ``open`` inside the legacy modules defaults to UTF-8 for text, as on the Linux machine that
  produced the archived outputs;
- the per-entry ``print`` of ``lspk.extract`` is silenced.
"""

from __future__ import annotations

import contextlib
import ctypes
import importlib
import io
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import lz4.block
import zstandard

LEGACY_DIR = Path(__file__).resolve().parents[1] / "legacy" / "bg3save"
MODULES = ("lspk", "lsf", "loca", "lsmf", "ecs", "bg3save", "build_lookup")


def _utf8_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
    if "b" not in mode:
        kwargs.setdefault("encoding", "utf-8")
        kwargs.setdefault("newline", "\n")
    return io.open(file, mode, *args, **kwargs)  # noqa: UP020


def _lz4_frame_with_dict(src: bytes) -> bytes:
    from bg3chronicles.formats.compression import lz4_frame_decompress

    return lz4_frame_decompress(src)


def load_legacy() -> dict[str, ModuleType]:
    """Import the legacy modules from ``legacy/bg3save`` (cached in ``sys.modules``)."""
    if "bg3save" in sys.modules and getattr(sys.modules["bg3save"], "_oracle", False):
        return {m: sys.modules[m] for m in MODULES}
    sys.path.insert(0, str(LEGACY_DIR))
    try:
        with mock.patch.object(ctypes, "CDLL", return_value=mock.MagicMock()):
            mods = {m: importlib.import_module(m) for m in MODULES}
    finally:
        sys.path.remove(str(LEGACY_DIR))
    lspk = mods["lspk"]
    lspk.zstd_decompress = lambda data, usize: zstandard.ZstdDecompressor().decompress(
        data, max_output_size=usize
    )
    lspk.lz4_fast = lambda data, usize: lz4.block.decompress(data, uncompressed_size=usize)
    mods["lsf"].lz4_frame = _lz4_frame_with_dict
    for m in mods.values():
        m.open = _utf8_open  # type: ignore[attr-defined]
    real_extract = lspk.extract

    def quiet_extract(path: str, outdir: str) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            real_extract(path, outdir)

    lspk.extract = quiet_extract
    mods["bg3save"]._oracle = True  # type: ignore[attr-defined]
    return mods


def legacy_extract(lsv: Path, outdir: Path, loca: Path | None, lookup: Path | None) -> None:
    mods = load_legacy()
    with contextlib.redirect_stdout(io.StringIO()):
        mods["bg3save"].extract(
            str(lsv), str(outdir), str(loca) if loca else None, str(lookup) if lookup else None
        )

"""Reader for Larian LSPK v18 packages (BG3 ``.lsv`` saves and ``.pak`` data files)."""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from bg3chronicles.fileshare import open_shared
from bg3chronicles.formats.compression import decompress, lz4_block_decompress

_ENTRY_SIZE = 272


@dataclass(frozen=True)
class Entry:
    name: str
    offset: int
    part: int
    flags: int
    size: int
    usize: int

    @property
    def method(self) -> int:
        return self.flags & 0x0F


class Package:
    """An open LSPK package. Use as a context manager; entries are read lazily."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)
        # shared: the game may rename the save we are reading (ADR-018)
        self._f: BinaryIO = open_shared(self.path)
        try:
            self.entries = _read_index(self._f)
        except Exception:
            self._f.close()
            raise

    def __enter__(self) -> Package:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._f.close()

    def find(self, name: str) -> Entry:
        for e in self.entries:
            if e.name == name:
                return e
        raise KeyError(name)

    def read(self, entry: Entry | str) -> bytes:
        """Return the decompressed bytes of one entry."""
        e = self.find(entry) if isinstance(entry, str) else entry
        if e.part != 0:
            raise ValueError("multi-part packages not supported")
        self._f.seek(e.offset)
        return decompress(self._f.read(e.size), e.method, e.usize or e.size)

    def read_all(self) -> dict[str, bytes]:
        return {e.name: self.read(e) for e in self.entries}


def _read_index(f: BinaryIO) -> list[Entry]:
    hdr = f.read(40)
    if hdr[:4] != b"LSPK":
        raise ValueError("not an LSPK package")
    ver, file_list_offset, _ = struct.unpack_from("<IQI", hdr, 4)
    if ver != 18:
        raise ValueError(f"unsupported LSPK version {ver}")
    f.seek(file_list_offset)
    nfiles, csize = struct.unpack("<II", f.read(8))
    raw = lz4_block_decompress(f.read(csize), nfiles * _ENTRY_SIZE)
    entries = []
    for k in range(nfiles):
        e = raw[k * _ENTRY_SIZE : (k + 1) * _ENTRY_SIZE]
        name = e[:256].split(b"\0")[0].decode("utf-8")
        o1, o2, part, flags, size, usize = struct.unpack_from("<IHBBII", e, 256)
        entries.append(Entry(name, o1 | (o2 << 32), part, flags, size, usize))
    return entries


def extract(path: str | os.PathLike[str], outdir: str | os.PathLike[str]) -> list[Path]:
    """Write every entry of the package under ``outdir`` (the package itself is only read)."""
    written = []
    with Package(path) as pkg:
        for e in pkg.entries:
            out = Path(outdir) / e.name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(pkg.read(e))
            written.append(out)
    return written

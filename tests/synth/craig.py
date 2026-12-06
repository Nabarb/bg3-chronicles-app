"""Synthetic Craig zips (M2-02): ``info.txt`` and tracks whose containers carry a known length
(ADTS AAC frames, FLAC STREAMINFO, Ogg Opus pages, WAV), with silent or empty payloads."""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path

START = "2026-12-03T21:25:07.542Z"
USERS = [("nabarb#0", "1001"), ("calcalaida#0", "1002"), ("elven91#0", "1003")]


def info_txt(users: list[tuple[str, str]] = USERS, start: str = START) -> str:
    tracks = "".join(f"\t{u} ({i})\r\n" for u, i in users)
    return (
        "Recording SynthRec01\r\n\r\nGuild:\t\tTest Guild (900)\r\nChannel:\tVoice (901)\r\n"
        f"Requester:\t{users[0][0]} ({users[0][1]})\r\nStart time:\t{start}\r\n\r\n"
        f"Tracks:\r\n{tracks}"
    )


def adts(seconds: float, rate_index: int = 3) -> bytes:
    """ADTS frames of 1024 samples at 48 kHz (index 3), each 15 bytes long."""
    frames = round(seconds * 48000 / 1024)
    length = 15
    head = bytes([
        0xFF, 0xF1, 0x40 | (rate_index << 2), 0x80 | (length >> 11), (length >> 3) & 0xFF,
        ((length & 7) << 5) | 0x1F, 0xFC,
    ])  # fmt: skip
    return (head + bytes(length - 7)) * frames


def flac(seconds: float, rate: int = 48000) -> bytes:
    total = round(seconds * rate)
    packed = (rate << 44) | (0 << 41) | (15 << 36) | total  # rate, channels-1, bits-1, samples
    info = struct.pack(">HH", 4096, 4096) + bytes(6) + packed.to_bytes(8, "big") + bytes(16)
    return b"fLaC" + bytes([0x80, 0, 0, len(info)]) + info


def _page(granule: int, payload: bytes, flags: int = 0) -> bytes:
    return (b"OggS" + bytes([0, flags]) + struct.pack("<qIII", granule, 1, 0, 0)
            + bytes([1, len(payload)]) + payload)  # fmt: skip


def opus(seconds: float, pre_skip: int = 312) -> bytes:
    head = b"OpusHead" + bytes([1, 1]) + struct.pack("<HIhB", pre_skip, 48000, 0, 0)
    return (
        _page(0, head, 2)
        + _page(0, b"OpusTags" + bytes(8))
        + _page(round(seconds * 48000) + pre_skip, bytes(20), 4)
    )


def wav(seconds: float, rate: int = 16000) -> bytes:
    data = bytes(round(seconds * rate) * 2)
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE" + b"LIST" + struct.pack("<I", 4)
            + b"INFO" + b"fmt " + struct.pack("<I", 16) + fmt + b"data"
            + struct.pack("<I", len(data)) + data)  # fmt: skip


def build_craig_zip(
    path: Path,
    tracks: dict[str, bytes] | None = None,
    info: str | None = None,
    extra: dict[str, bytes] | None = None,
    with_info: bool = True,
) -> Path:
    """A Craig zip at ``path``; by default three AAC tracks of 3, 5 and 4 seconds."""
    tracks = tracks if tracks is not None else {
        "1-nabarb.aac": adts(3), "2-calcalaida.aac": adts(5), "3-elven91.aac": adts(4),
    }  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        if with_info:
            z.writestr("info.txt", info if info is not None else info_txt())
        for name, data in tracks.items():
            z.writestr(name, data)
        z.writestr("raw.dat", b"\0" * 64)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return path

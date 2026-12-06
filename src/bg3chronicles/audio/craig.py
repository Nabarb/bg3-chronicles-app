"""Craig multi-track recordings (M2-02): the zip Craig's download page gives for a Discord voice
call, one audio file per speaker.

Layout of the zip::

    info.txt            # recording id, guild, channel, requester, start time (UTC), tracks
    1-nabarb.aac        # one file per track, numbered in the order of ``info.txt``
    2-calcalaida.aac
    raw.dat             # Craig's raw data: not needed, never read

Every track starts at the recording's start time (Craig pads the silence before someone joins),
so a time inside a track is an offset from ``start_time``.

Durations are read from the containers without decoding: ADTS AAC (frame headers), FLAC
(STREAMINFO) and Ogg (granule position of the last page). Other formats get ``None``.
"""

from __future__ import annotations

import datetime
import re
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

INFO = "info.txt"
FORMATS = ("aac", "flac", "ogg", "opus", "wav", "m4a")
# no folders in a track name: the name is used as a file name in the session folder
TRACK = re.compile(r"^(\d{1,3})-([^/\\:]{1,80})\.(" + "|".join(FORMATS) + r")$", re.IGNORECASE)
_TRACK_LINE = re.compile(r"^\s*(.+?)\s*\((\d+)\)\s*$")
_ADTS_RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000,
               7350)  # fmt: skip
MAX_INFO = 64 * 1024


class CraigZipError(ValueError):
    """Not a Craig zip, or one that cannot be read; ``code`` and ``params`` as in the API."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


@dataclass(frozen=True)
class CraigTrack:
    number: int
    member: str  # name inside the zip
    username: str  # Discord name as in info.txt (``nabarb#0``), else from the file name
    discord_id: str | None
    format: str
    size: int


@dataclass(frozen=True)
class CraigZip:
    recording_id: str | None
    guild: str | None
    channel: str | None
    requester: str | None
    start_time: str | None  # ISO 8601 UTC, to the millisecond as Craig writes it
    tracks: list[CraigTrack] = field(default_factory=list)


def discord_key(name: str) -> str:
    """How a Discord name is compared: without ``@``, the ``#0`` (or old ``#1234``)
    discriminator and case."""
    name = name.strip().lstrip("@")
    return re.sub(r"#\d+$", "", name).casefold()


def _field(text: str, key: str) -> str | None:
    m = re.search(rf"^{key}:\s*(.+?)\s*$", text, re.MULTILINE)
    return m.group(1) if m else None


def _name(value: str | None) -> str | None:
    """``Love Room <3 (191972649168142336)`` -> ``Love Room <3``."""
    if value is None:
        return None
    m = _TRACK_LINE.match(value)
    return m.group(1) if m else value


def _start(value: str | None) -> str | None:
    if not value:
        return None
    try:
        when = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.UTC)
    return when.astimezone(datetime.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_info(text: str) -> tuple[dict[str, str | None], list[tuple[str, str]]]:
    """The header fields and the ``(name, discord id)`` of each track listed in ``info.txt``."""
    fields = {
        "recording_id": (m.group(1) if (m := re.search(r"^Recording\s+(\S+)", text, re.M))
                         else None),
        "guild": _name(_field(text, "Guild")),
        "channel": _name(_field(text, "Channel")),
        "requester": _name(_field(text, "Requester")),
        "start_time": _start(_field(text, "Start time")),
    }  # fmt: skip
    tracks: list[tuple[str, str]] = []
    after = re.split(r"^Tracks:\s*$", text, maxsplit=1, flags=re.MULTILINE)
    if len(after) == 2:
        for line in after[1].splitlines():
            m = _TRACK_LINE.match(line)
            if m:
                tracks.append((m.group(1), m.group(2)))
            elif tracks or line.strip():
                break  # the list ends at the first line that is not a track
    return fields, tracks


def inspect(path: str | Path) -> CraigZip:
    """Read ``info.txt`` and the track list of a Craig zip; raise :class:`CraigZipError`
    (``not_a_zip``, ``not_a_craig_zip``, ``craig_zip_without_tracks``)."""
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as err:
        raise CraigZipError("not_a_zip") from err
    with zf:
        names = {i.filename: i for i in zf.infolist() if not i.is_dir()}
        info = names.get(INFO)
        if info is None or info.file_size > MAX_INFO:
            raise CraigZipError("not_a_craig_zip")
        text = zf.read(info).decode("utf-8", "replace")
        fields, listed = parse_info(text)
        if fields["start_time"] is None:
            raise CraigZipError("not_a_craig_zip")
        tracks = []
        for name, item in names.items():
            m = TRACK.match(name)
            if not m:
                continue
            number = int(m.group(1))
            username, discord_id = (
                listed[number - 1] if 0 < number <= len(listed) else (m.group(2), None)
            )
            tracks.append(CraigTrack(number, name, username, discord_id, m.group(3).lower(),
                                     item.file_size))  # fmt: skip
        if not tracks:
            raise CraigZipError("craig_zip_without_tracks")
        tracks.sort(key=lambda t: t.number)
        return CraigZip(tracks=tracks, **fields)


def is_craig_zip(path: str | Path) -> bool:
    try:
        inspect(path)
    except CraigZipError:
        return False
    return True


# ----------------------------------------------------------------------------- durations


def _adts(f: IO[bytes]) -> float | None:
    samples, rate = 0, 0
    while True:
        head = f.read(7)
        if len(head) < 7:
            break
        if head[0] != 0xFF or head[1] & 0xF0 != 0xF0:
            return None if samples == 0 else samples / rate
        index = (head[2] >> 2) & 0x0F
        if index >= len(_ADTS_RATES):
            return None
        rate = _ADTS_RATES[index]
        length = ((head[3] & 0x03) << 11) | (head[4] << 3) | (head[5] >> 5)
        blocks = (head[6] & 0x03) + 1
        if length < 7:
            return None
        samples += 1024 * blocks
        f.seek(length - 7, 1)
    return samples / rate if rate else None


def _flac(f: IO[bytes]) -> float | None:
    if f.read(4) != b"fLaC":
        return None
    head = f.read(4)
    if len(head) < 4 or head[0] & 0x7F != 0:  # STREAMINFO comes first
        return None
    info = f.read(18)
    if len(info) < 18:
        return None
    packed = int.from_bytes(info[10:18], "big")
    rate = packed >> 44
    total = packed & ((1 << 36) - 1)
    return total / rate if rate and total else None


def _ogg(f: IO[bytes], size: int) -> float | None:
    first = f.read(4096)
    if not first.startswith(b"OggS"):
        return None
    if b"OpusHead" in first:
        rate, pre_skip = 48000, struct.unpack_from("<H", first, first.index(b"OpusHead") + 10)[0]
    elif b"\x01vorbis" in first:
        rate, pre_skip = struct.unpack_from("<I", first, first.index(b"\x01vorbis") + 12)[0], 0
    elif b"\x7fFLAC" in first:
        at = first.index(b"\x7fFLAC") + 9 + 4 + 4  # mapping header, "fLaC", block header
        rate, pre_skip = int.from_bytes(first[at + 10 : at + 13], "big") >> 4, 0
    else:
        return None
    tail_size = min(size, 65536)
    f.seek(size - tail_size)
    tail = f.read(tail_size)
    at = tail.rfind(b"OggS")
    if at < 0 or at + 14 > len(tail) or not rate:
        return None
    granule: int = struct.unpack_from("<q", tail, at + 6)[0]
    return float(max(0, granule - int(pre_skip)) / int(rate))


def _wav(f: IO[bytes]) -> float | None:
    head = f.read(12)
    if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    rate_bytes = 0
    while True:
        chunk = f.read(8)
        if len(chunk) < 8:
            return None
        kind, length = chunk[:4], struct.unpack("<I", chunk[4:])[0]
        if kind == b"fmt ":
            fmt = f.read(length)
            rate_bytes = struct.unpack_from("<I", fmt, 8)[0]
        elif kind == b"data":
            return length / rate_bytes if rate_bytes else None
        else:
            f.seek(length + (length & 1), 1)


def duration(path: str | Path, fmt: str) -> float | None:
    """Length in seconds of an audio file, from its container; None when unknown."""
    p = Path(path)
    try:
        with p.open("rb") as f:
            if fmt == "aac":
                d = _adts(f)
            elif fmt == "flac":
                d = _flac(f)
            elif fmt in ("ogg", "opus"):
                d = _ogg(f, p.stat().st_size)
            elif fmt == "wav":
                d = _wav(f)
            else:
                d = None
    except (OSError, struct.error, ValueError):
        return None
    return round(d, 2) if d is not None else None

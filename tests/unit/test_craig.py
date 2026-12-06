"""Craig zips (M2-02): info.txt, track list, durations from the containers."""

from __future__ import annotations

from pathlib import Path

import pytest

from bg3chronicles.audio import craig
from tests.synth.craig import START, adts, build_craig_zip, flac, info_txt, opus, wav


def test_inspect(tmp_path: Path) -> None:
    z = craig.inspect(build_craig_zip(tmp_path / "rec.zip"))
    assert (z.recording_id, z.guild, z.channel) == ("SynthRec01", "Test Guild", "Voice")
    assert z.requester == "nabarb#0" and z.start_time == START
    assert [(t.number, t.member, t.username, t.discord_id, t.format) for t in z.tracks] == [
        (1, "1-nabarb.aac", "nabarb#0", "1001", "aac"),
        (2, "2-calcalaida.aac", "calcalaida#0", "1002", "aac"),
        (3, "3-elven91.aac", "elven91#0", "1003", "aac"),
    ]
    assert craig.is_craig_zip(tmp_path / "rec.zip")


def test_track_without_info_line(tmp_path: Path) -> None:
    path = build_craig_zip(tmp_path / "rec.zip", {"1-a.aac": adts(1), "7-Late One.flac": flac(1)},
                           extra={"notes/1-x.aac": b"", "readme.md": b""})  # fmt: skip
    z = craig.inspect(path)
    assert [(t.number, t.username, t.discord_id) for t in z.tracks] == [
        (1, "nabarb#0", "1001"),
        (7, "Late One", None),
    ]


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"with_info": False}, "not_a_craig_zip"),
        ({"info": "Recording X\r\nTracks:\r\n"}, "not_a_craig_zip"),
        ({"info": info_txt(start="yesterday")}, "not_a_craig_zip"),
        ({"tracks": {"raw.aac": adts(1)}}, "craig_zip_without_tracks"),
    ],
)
def test_not_craig(tmp_path: Path, kwargs: dict[str, object], code: str) -> None:
    path = build_craig_zip(tmp_path / "rec.zip", **kwargs)  # type: ignore[arg-type]
    with pytest.raises(craig.CraigZipError) as err:
        craig.inspect(path)
    assert err.value.code == code
    assert not craig.is_craig_zip(path)


def test_not_a_zip(tmp_path: Path) -> None:
    (tmp_path / "x.zip").write_bytes(b"nope")
    with pytest.raises(craig.CraigZipError, match="not_a_zip"):
        craig.inspect(tmp_path / "x.zip")
    with pytest.raises(craig.CraigZipError, match="not_a_zip"):
        craig.inspect(tmp_path / "missing.zip")


def test_parse_info_details() -> None:
    fields, tracks = craig.parse_info(
        "Recording R\nStart time:\t2026-01-01T10:00:00\nTracks:\n\ta#0 (1)\n\nlater (2)\n"
    )
    assert fields["start_time"] == "2026-01-01T10:00:00.000Z" and tracks == [("a#0", "1")]
    assert craig.parse_info("Start time: 2026-01-01T11:00:00+01:00\n")[0]["start_time"] == (
        "2026-01-01T10:00:00.000Z"
    )
    assert craig.parse_info("Guild: plain\n")[0]["guild"] == "plain"
    assert craig.parse_info("Tracks:\n\ta#0 (1)\nnot a track\n\tb#0 (2)\n")[1] == [("a#0", "1")]


def test_discord_key() -> None:
    assert craig.discord_key(" @Nabarb#0 ") == "nabarb"
    assert craig.discord_key("old#1234") == "old"
    assert craig.discord_key("plain") == "plain"


@pytest.mark.parametrize(
    ("data", "fmt", "seconds"),
    [
        (adts(3), "aac", 3.01),  # 141 frames of 1024 samples
        (adts(0.5, rate_index=8), "aac", 1.47),  # 23 frames at 16 kHz
        (flac(12.5), "flac", 12.5),
        (opus(7.25), "ogg", 7.25),
        (opus(2), "opus", 2.0),
        (wav(1.5), "wav", 1.5),
        (b"", "aac", None),
        (b"\0" * 20, "aac", None),
        (adts(1)[:7] + b"\0" * 2, "aac", 0.02),  # a cut last frame still counts
        (adts(1) + b"junk1234", "aac", 1.0),  # trailing garbage after valid frames
        (bytes([0xFF, 0xF1, 0x40 | (14 << 2), 0x80, 0x01, 0xFF, 0xFC]), "aac", None),
        (bytes([0xFF, 0xF1, 0x4C, 0x80, 0x00, 0x1F, 0xFC]), "aac", None),  # frame length 0
        (b"fLaX" + bytes(40), "flac", None),
        (b"fLaC" + bytes([0x84, 0, 0, 34]) + bytes(34), "flac", None),  # first block not STREAMINFO
        (b"fLaC" + bytes([0x80, 0, 0, 34]) + bytes(10), "flac", None),
        (flac(0), "flac", None),
        (b"OggS" + bytes(60), "ogg", None),  # unknown codec
        (b"NotOgg", "ogg", None),
        (b"RIFF\0\0\0\0WAVEdata", "wav", None),
        (b"RIFX" + bytes(20), "wav", None),
        (b"RIFF\0\0\0\0WAVEdata\x08\0\0\0" + bytes(8), "wav", None),  # data before fmt
        (b"\0" * 10, "m4a", None),
    ],
)
def test_duration(tmp_path: Path, data: bytes, fmt: str, seconds: float | None) -> None:
    path = tmp_path / f"t.{fmt}"
    path.write_bytes(data)
    assert craig.duration(path, fmt) == seconds


def test_duration_ogg_vorbis_and_flac(tmp_path: Path) -> None:
    import struct

    def page(granule: int, payload: bytes) -> bytes:
        return (b"OggS" + bytes(2) + struct.pack("<qIII", granule, 1, 0, 0)
                + bytes([1, len(payload)]) + payload)  # fmt: skip

    vorbis = b"\x01vorbis" + struct.pack("<IBI", 0, 1, 44100) + bytes(13)
    (tmp_path / "v.ogg").write_bytes(page(0, vorbis) + page(44100 * 3, bytes(4)))
    assert craig.duration(tmp_path / "v.ogg", "ogg") == 3.0
    info = (4096).to_bytes(2, "big") * 2 + bytes(6) + ((32000 << 44) | 64000).to_bytes(8, "big")
    oggflac = b"\x7fFLAC" + bytes(4) + b"fLaC" + bytes(4) + info + bytes(16)
    (tmp_path / "f.ogg").write_bytes(page(0, oggflac) + page(64000, bytes(4)))
    assert craig.duration(tmp_path / "f.ogg", "ogg") == 2.0
    assert craig.duration(tmp_path / "missing.ogg", "ogg") is None

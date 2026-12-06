"""The recording of a session (M2-02): the tracks of a Craig zip, copied into the session folder,
with the player who speaks on each track.

Layout::

    sessions/<session id>/recording/recording.json
    sessions/<session id>/recording/info.txt
    sessions/<session id>/recording/tracks/<n>-<name>.<ext>

Only ``info.txt`` and the audio tracks are copied, not the zip itself nor Craig's ``raw.dat``;
``recording.json`` keeps the zip's SHA-256 so the same recording is recognised if imported again.
The import works in ``recording/../.importing-*`` and swaps the folder in only when complete; the
zip given is only read.

``session.json`` gets a short summary in ``recording`` (see :func:`summary`).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import uuid
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from bg3chronicles.audio import craig
from bg3chronicles.campaign import Player
from bg3chronicles.jobs import CancelToken, Job, ProgressFn, no_progress
from bg3chronicles.schemas import RECORDING_SCHEMA_VERSION
from bg3chronicles.sessions.store import SessionError, SessionStore
from bg3chronicles.snapshots.store import _dump, iso_utc

DIR = "recording"
FILE = "recording.json"
TRACKS = "tracks"
_CHUNK = 1 << 20


def recording_path(store: SessionStore, session_id: str) -> Path:
    return store.path(session_id) / DIR


def read(store: SessionStore, session_id: str) -> dict[str, Any] | None:
    """``recording.json`` of a session, or None when it has no recording."""
    store.get(session_id)
    path = recording_path(store, session_id) / FILE
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def match_players(tracks: list[dict[str, Any]], players: list[Player]) -> None:
    """Fill each track's ``player`` from the players' Discord names, where it is still empty; a
    player without a Discord name matches by nickname."""
    by_key = {craig.discord_key(p.nickname): p.nickname for p in players if not p.discord.strip()}
    by_key.update({craig.discord_key(p.discord): p.nickname for p in players if p.discord.strip()})
    for t in tracks:
        if not t.get("player"):
            t["player"] = by_key.get(craig.discord_key(t["username"]))


def summary(rec: dict[str, Any]) -> dict[str, Any]:
    """What ``session.json`` keeps of the recording."""
    durations = [t["duration_s"] for t in rec["tracks"] if t["duration_s"] is not None]
    return {
        "sha256": rec["source"]["sha256"],
        "start_time": rec["start_time"],
        "tracks": len(rec["tracks"]),
        "assigned": sum(1 for t in rec["tracks"] if t["player"]),
        "duration_s": max(durations) if durations else None,
    }


def _hash(path: Path, progress: ProgressFn, token: CancelToken) -> str:
    total = path.stat().st_size
    h = hashlib.sha256()
    done = 0
    progress("zip_hash", 0, total)
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            token.check()
            h.update(chunk)
            done += len(chunk)
            progress("zip_hash", done, total)
    return h.hexdigest()


def import_recording(
    store: SessionStore,
    session_id: str,
    zip_path: str | os.PathLike[str],
    *,
    players: list[Player] | None = None,
    replace: bool = False,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
) -> dict[str, Any]:
    """Copy the tracks of a Craig zip into a session and return the new ``recording.json``.

    Raises :class:`SessionError` ``recording_exists`` (the session has one and ``replace`` is
    false) or ``recording_in_other_session`` (the same zip is the recording of another session),
    and :class:`craig.CraigZipError` for a zip that is not Craig's.
    """
    token = cancel or CancelToken()
    session = store.get(session_id)
    if session["recording"] is not None and not replace:
        raise SessionError("recording_exists", id=session_id)
    source = Path(zip_path)
    found = craig.inspect(source)
    sha = _hash(source, progress, token)
    for other in store.sessions():
        rec = other.get("recording")
        if other["session_id"] != session_id and rec and rec.get("sha256") == sha:
            raise SessionError("recording_in_other_session", id=other["session_id"])

    folder = store.path(session_id)
    tmp = folder / f".importing-{uuid.uuid4().hex[:8]}"
    try:
        (tmp / TRACKS).mkdir(parents=True)
        total = sum(t.size for t in found.tracks)
        done = 0
        tracks = []
        progress("tracks", 0, total)
        with zipfile.ZipFile(source) as zf:
            (tmp / craig.INFO).write_bytes(zf.read(craig.INFO))
            for t in found.tracks:
                name = t.member  # checked by craig.TRACK: no folders
                dst = tmp / TRACKS / name
                with zf.open(t.member) as fi, dst.open("wb") as fo:
                    while chunk := fi.read(_CHUNK):
                        token.check()
                        fo.write(chunk)
                        done += len(chunk)
                        progress("tracks", done, total)
                tracks.append({
                    "number": t.number,
                    "file": f"{TRACKS}/{name}",
                    "username": t.username,
                    "discord_id": t.discord_id,
                    "format": t.format,
                    "size": t.size,
                    "duration_s": craig.duration(dst, t.format),
                    "player": None,
                })  # fmt: skip
        match_players(tracks, players or [])
        rec = {
            "schema_version": RECORDING_SCHEMA_VERSION,
            "source": {"file": source.name, "sha256": sha, "size": source.stat().st_size},
            "imported_at": iso_utc(datetime.datetime.now(datetime.UTC)),
            "recording_id": found.recording_id,
            "guild": found.guild,
            "channel": found.channel,
            "requester": found.requester,
            "start_time": found.start_time,
            "tracks": tracks,
        }
        _dump(rec, tmp / FILE)
        token.check()
        target = recording_path(store, session_id)
        if target.exists():
            old = folder / f".replaced-{uuid.uuid4().hex[:8]}"
            os.replace(target, old)
            os.replace(tmp, target)
            shutil.rmtree(old, ignore_errors=True)
        else:
            os.replace(tmp, target)
        store.set_stage(session_id, "recording", summary(rec))
        if session.get("transcript") is not None:  # made from the old recording
            store.set_stage(session_id, "transcript", None)
        progress("done", 1, 1)
        return rec
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def import_job(store: SessionStore, session_id: str, zip_path: str | os.PathLike[str],
               *, delete_zip: bool = False, **kwargs: Any) -> Job[dict[str, Any]]:  # fmt: skip
    """A background job running :func:`import_recording`; with ``delete_zip`` the zip (an
    upload in a temporary file) is removed when the job ends."""

    def body(report: ProgressFn, token: CancelToken) -> dict[str, Any]:
        try:
            return import_recording(store, session_id, zip_path, progress=report, cancel=token,
                                    **kwargs)  # fmt: skip
        finally:
            if delete_zip:
                Path(zip_path).unlink(missing_ok=True)

    return Job("recording", body)


def assign(
    store: SessionStore,
    session_id: str,
    players: Mapping[int, str | None],
    known: list[Player],
) -> dict[str, Any]:
    """Set the player of tracks by number (None clears it); players must be in ``known``."""
    rec = read(store, session_id)
    if rec is None:
        raise SessionError("recording_missing", id=session_id)
    nicknames = {p.nickname for p in known}
    numbers = {t["number"] for t in rec["tracks"]}
    for number, player in players.items():
        if number not in numbers:
            raise SessionError("track_not_found", number=number)
        if player is not None and player not in nicknames:
            raise SessionError("player_not_found", player=player)
    for t in rec["tracks"]:
        if t["number"] in players:
            t["player"] = players[t["number"]]
    _dump(rec, recording_path(store, session_id) / FILE)
    store.set_stage(session_id, "recording", summary(rec))
    return rec


def remember_discord(players: list[Player], rec: dict[str, Any]) -> list[Player]:
    """Players with the Discord name of their assigned track, for ``campaign.toml``; a name
    already set is replaced only when it no longer matches."""
    by_player = {t["player"]: t["username"] for t in rec["tracks"] if t["player"]}
    out = []
    for p in players:
        name = by_player.get(p.nickname)
        if name and craig.discord_key(p.discord) != craig.discord_key(name):
            out.append(Player(p.nickname, craig.discord_key(name)))
        else:
            out.append(p)
    return out

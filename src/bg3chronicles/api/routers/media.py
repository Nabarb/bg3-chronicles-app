"""Audio of a session's recording for the transcript view (M2-06).

An ``<audio>`` element cannot send the session token, so ``/api`` hands out a signed address
(:func:`signed_url`) that is valid for one track and a few hours; the address itself carries no
token. The track is served with Range requests, so the player can seek without reading the file
from the start. An ADTS ``.aac`` track is served as the MP4 file :mod:`~bg3chronicles.audio.mp4`
makes of it, once, in ``recording/playback/``: browsers cannot seek a raw ADTS stream exactly.
"""

from __future__ import annotations

import hashlib
import hmac
import mimetypes
import threading
import time
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from bg3chronicles.api.deps import Ctx, campaign_scope
from bg3chronicles.api.errors import ApiError
from bg3chronicles.audio import mp4
from bg3chronicles.sessions import SessionError
from bg3chronicles.sessions import recording as rec_mod

LIFETIME_S = 12 * 3600
_TYPES = {".aac": "audio/aac", ".flac": "audio/flac", ".ogg": "audio/ogg", ".opus": "audio/ogg",
          ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav"}  # fmt: skip

router = APIRouter(prefix="/media", tags=["media"], include_in_schema=False)


PLAYBACK = "playback"
_making = threading.Lock()  # the player asks for several ranges at once


def playable(path: Path) -> Path:
    """The file to serve for a track: for ADTS, its MP4 copy (made when missing or older than
    the track); the track itself otherwise, or when it cannot be rewritten."""
    if path.suffix.lower() != ".aac":
        return path
    copy = path.parent.parent / PLAYBACK / f"{path.stem}.m4a"
    try:
        with _making:
            if not copy.is_file() or copy.stat().st_mtime < path.stat().st_mtime:
                mp4.adts_to_mp4(path, copy)
    except (mp4.AdtsError, OSError):
        return path
    return copy


def _sign(token: str, campaign: str, session_id: str, number: int, expires: int) -> str:
    msg = f"track:{campaign}:{session_id}:{number}:{expires}".encode()
    return hmac.new(token.encode(), msg, hashlib.sha256).hexdigest()


def signed_url(
    token: str, campaign: str, session_id: str, number: int, now: float | None = None
) -> tuple[str, int]:
    """The address of a track of a session of the library campaign ``campaign`` and the time
    (epoch seconds) it stops working."""
    expires = int(now if now is not None else time.time()) + LIFETIME_S
    sig = _sign(token, campaign, session_id, number, expires)
    path = f"/media/campaigns/{campaign}/sessions/{session_id}/tracks/{number}"
    return f"{path}?expires={expires}&sig={sig}", expires


@router.get("/campaigns/{campaign}/sessions/{session_id}/tracks/{number}")
def track_audio(
    campaign: str, session_id: str, number: int, expires: int, sig: str, ctx: Ctx
) -> FileResponse:
    good = hmac.compare_digest(sig, _sign(ctx.token, campaign, session_id, number, expires))
    if not good or expires < time.time():
        raise ApiError(401, "unauthorized")
    store = campaign_scope(campaign, ctx).sessions()  # only once the address is known good
    try:
        rec = rec_mod.read(store, session_id)
    except SessionError as err:
        raise ApiError(404, err.code, **err.params) from err
    track = next((t for t in (rec or {}).get("tracks", []) if t["number"] == number), None)
    if rec is None or track is None:
        raise ApiError(404, "track_not_found", number=number)
    path = rec_mod.recording_path(store, session_id) / track["file"]
    if not path.is_file():
        raise ApiError(404, "track_not_found", number=number)
    path = playable(path)
    kind = _TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
    return FileResponse(path, media_type=kind or "application/octet-stream")

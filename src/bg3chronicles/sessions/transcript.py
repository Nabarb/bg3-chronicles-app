"""The transcript of a session's recording (M2-03): one file per Craig track, from a
:class:`~bg3chronicles.transcribe.engine.Transcriber`.

Layout::

    sessions/<session id>/transcript/<n>-<name>.json   # named after the track: 1-nabarb.json
    sessions/<session id>/transcript/<n>-<name>.srt

Files are named after the track, not the player, so a later change of player does not orphan
them; the player at transcription time is kept inside, but :mod:`.recording` stays the reference.
A track is transcribed once: a file made from the same recording with the same model is kept, so
a cancelled or failed job resumes at the first track not done. ``session.json`` gets a summary in
``transcript`` (see :func:`summary`) only when every track is done.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
from typing import Any

from bg3chronicles.campaign import CampaignConfig
from bg3chronicles.config import Config
from bg3chronicles.jobs import CancelToken, Job, ProgressFn, no_progress
from bg3chronicles.schemas import TRACK_TRANSCRIPT_SCHEMA_VERSION
from bg3chronicles.sessions import recording as rec_mod
from bg3chronicles.sessions.store import SessionError, SessionStore
from bg3chronicles.snapshots.store import _dump, iso_utc
from bg3chronicles.transcribe.engine import Device, Options, Result, Transcriber
from bg3chronicles.transcribe.models import DEFAULT_MODEL, MODELS

DIR = "transcript"
MAX_PROMPT = 600  # characters: Whisper keeps at most half its context for the prompt


def name_prompt(campaign: CampaignConfig | None) -> str | None:
    """The names Whisper should spell right: players and characters of ``campaign.toml``.
    M2-05 extends it into the full glossary (places, NPCs)."""
    if campaign is None:
        return None
    names: list[str] = []
    for n in [p.nickname for p in campaign.players] + [c.name for c in campaign.characters]:
        if n.strip() and n.strip() not in names:
            names.append(n.strip())
    return ", ".join(names)[:MAX_PROMPT] or None


def options_for(config: Config, campaign: CampaignConfig | None) -> Options:
    """Transcription options from the global settings and the campaign."""
    model = config.transcription_model if config.transcription_model in MODELS else DEFAULT_MODEL
    device: Device = "auto"
    if config.transcription_device == "cuda":
        device = "cuda"
    elif config.transcription_device == "cpu":
        device = "cpu"
    return Options(model=model, device=device, language=config.audio_language,
                   initial_prompt=name_prompt(campaign))  # fmt: skip


def transcript_path(store: SessionStore, session_id: str) -> Path:
    return store.path(session_id) / DIR


def track_stem(track: dict[str, Any]) -> str:
    """``tracks/1-nabarb.aac`` -> ``1-nabarb``."""
    return Path(track["file"]).stem


def _timestamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt(segments: list[dict[str, Any]]) -> str:
    blocks = [f"{i}\n{_timestamp(s['start'])} --> {_timestamp(s['end'])}\n{s['text']}\n"
              for i, s in enumerate(segments, 1)]  # fmt: skip
    return "\n".join(blocks)


def read_track(
    store: SessionStore, session_id: str, track: dict[str, Any]
) -> dict[str, Any] | None:
    path = transcript_path(store, session_id) / f"{track_stem(track)}.json"
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data


def _current(data: dict[str, Any] | None, rec: dict[str, Any], model: str) -> bool:
    return (data is not None and data.get("schema_version") == TRACK_TRANSCRIPT_SCHEMA_VERSION
            and data.get("source", {}).get("recording_sha256") == rec["source"]["sha256"]
            and data.get("model") == model)  # fmt: skip


def status(store: SessionStore, session_id: str) -> dict[str, Any]:
    """Each track of the recording with its transcript, if any (without the segments)."""
    rec = rec_mod.read(store, session_id)
    if rec is None:
        raise SessionError("recording_missing", id=session_id)
    tracks = []
    for t in rec["tracks"]:
        data = read_track(store, session_id, t)
        done = (
            data is not None
            and data.get("source", {}).get("recording_sha256") == (rec["source"]["sha256"])
        )
        tracks.append({
            "number": t["number"], "player": t["player"], "username": t["username"],
            "duration_s": t["duration_s"], "done": done,
            "model": data.get("model") if done and data else None,
            "language": data.get("language") if done and data else None,
            "segments": len(data["segments"]) if done and data else 0,
        })  # fmt: skip
    return {"tracks": tracks, "summary": store.get(session_id)["transcript"]}


def summary(results: list[dict[str, Any]], model: str, warnings: list[str]) -> dict[str, Any]:
    """What ``session.json`` keeps of a complete transcript."""
    return {
        "model": model,
        "tracks": len(results),
        "segments": sum(len(r["segments"]) for r in results),
        "languages": sorted({r["language"] for r in results}),
        "devices": sorted({r["device"] for r in results}),
        "warnings": sorted(set(warnings)),
        "finished_at": iso_utc(datetime.datetime.now(datetime.UTC)),
    }


def _write(folder: Path, stem: str, data: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    _dump(data, folder / f"{stem}.json")
    tmp = folder / f"{stem}.srt.tmp"
    tmp.write_text(srt(data["segments"]), encoding="utf-8")
    os.replace(tmp, folder / f"{stem}.srt")


def _track_file(rec: dict[str, Any], track: dict[str, Any], options: Options,
                result: Result) -> dict[str, Any]:  # fmt: skip
    return {
        "schema_version": TRACK_TRANSCRIPT_SCHEMA_VERSION,
        "track": {k: track[k] for k in ("number", "file", "username", "player")},
        "source": {"recording_sha256": rec["source"]["sha256"]},
        "model": options.model,
        "device": result.device,
        "compute": result.compute,
        "language": result.language,
        "initial_prompt": options.initial_prompt,
        "duration_s": result.duration_s,
        "created_at": iso_utc(datetime.datetime.now(datetime.UTC)),
        "warnings": result.warnings,
        "segments": [{"start": s.start, "end": s.end, "text": s.text,
                      "confidence": s.confidence, "no_speech": s.no_speech}
                     for s in result.segments],
    }  # fmt: skip


def transcribe_session(
    store: SessionStore,
    session_id: str,
    transcriber: Transcriber,
    options: Options,
    *,
    redo: bool = False,
    progress: ProgressFn = no_progress,
    cancel: CancelToken | None = None,
) -> dict[str, Any]:
    """Transcribe every track not done yet (all with ``redo``) and return the summary.

    Phases: ``model`` and ``cuda`` (downloads, in bytes, only the first time), then
    ``transcribe`` in seconds of audio across all tracks."""
    token = cancel or CancelToken()
    rec = rec_mod.read(store, session_id)
    if rec is None:
        raise SessionError("recording_missing", id=session_id)
    warnings = list(transcriber.prepare(options, progress, token))
    folder = transcript_path(store, session_id)
    lengths = [max(1.0, t["duration_s"] or 0.0) for t in rec["tracks"]]
    total, base = round(sum(lengths)), 0.0
    progress("transcribe", 0, total)
    results = []
    for track, length in zip(rec["tracks"], lengths, strict=True):
        token.check()
        data = None if redo else read_track(store, session_id, track)
        if not _current(data, rec, options.model):
            audio = rec_mod.recording_path(store, session_id) / track["file"]
            start = base

            def done(seconds: float, start: float = start, length: float = length) -> None:
                progress("transcribe", min(total, round(start + min(seconds, length))), total)

            result = transcriber.transcribe(audio, options, done, token)
            data = _track_file(rec, track, options, result)
            _write(folder, track_stem(track), data)
        assert data is not None
        warnings.extend(data.get("warnings", []))
        results.append(data)
        base += length
        progress("transcribe", min(total, round(base)), total)
    out = summary(results, options.model, warnings)
    store.set_stage(session_id, "transcript", out)
    progress("done", 1, 1)
    return out


def transcribe_job(store: SessionStore, session_id: str, transcriber: Transcriber,
                   options: Options, *, redo: bool = False) -> Job[dict[str, Any]]:  # fmt: skip
    def body(report: ProgressFn, token: CancelToken) -> dict[str, Any]:
        return transcribe_session(store, session_id, transcriber, options, redo=redo,
                                  progress=report, cancel=token)  # fmt: skip

    return Job("transcript", body)

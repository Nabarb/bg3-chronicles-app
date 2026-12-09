"""The transcript of a session's recording (M2-03): one file per Craig track, from a
:class:`~bg3chronicles.transcribe.engine.Transcriber`, and the tracks merged in time (M2-05).

Layout::

    sessions/<session id>/transcript/<n>-<name>.json   # named after the track: 1-nabarb.json
    sessions/<session id>/transcript/<n>-<name>.srt
    sessions/<session id>/transcript/transcript.json   # every track, in time order
    sessions/<session id>/transcript/merged.txt        # the same, for reading

Files are named after the track, not the player, so a later change of player does not orphan
them; the player at transcription time is kept inside, but :mod:`.recording` stays the reference.
A track is transcribed once: a file made from the same recording with the same model is kept, so
a cancelled or failed job resumes at the first track not done. ``session.json`` gets a summary in
``transcript`` (see :func:`summary`) only when every track is done.

The merged transcript is written when every track is done and again when the players of the
tracks change. Its lines have stable ids (``L0001``...) in time order, the player from
``recording.json``, and leave out what :mod:`~bg3chronicles.transcribe.hallucinations` flags
(listed in ``dropped`` with the reason). The track files are never rewritten: the corrections of
:mod:`.corrections` (M2-06) are applied here, each corrected line keeping Whisper's text in
``original``, so the timeline, the journal and the exports read the corrected text.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
from typing import Any

from bg3chronicles.campaign import CampaignConfig
from bg3chronicles.campaign import glossary as gloss
from bg3chronicles.config import Config
from bg3chronicles.i18n import Locale
from bg3chronicles.i18n import t as tr
from bg3chronicles.jobs import CancelToken, Job, ProgressFn, no_progress
from bg3chronicles.schemas import TRACK_TRANSCRIPT_SCHEMA_VERSION, TRANSCRIPT_SCHEMA_VERSION
from bg3chronicles.sessions import corrections as fix
from bg3chronicles.sessions import recording as rec_mod
from bg3chronicles.sessions.store import SessionError, SessionStore
from bg3chronicles.snapshots.store import _dump, iso_utc
from bg3chronicles.transcribe import hallucinations
from bg3chronicles.transcribe.engine import Device, Options, Result, Transcriber
from bg3chronicles.transcribe.models import DEFAULT_MODEL, MODELS

DIR = "transcript"
MERGED = "transcript.json"
MERGED_TXT = "merged.txt"


def session_glossary(store: SessionStore, session_id: str,
                     campaign: CampaignConfig | None) -> list[gloss.Term]:  # fmt: skip
    """The glossary for a session: ``campaign.toml`` and the session's snapshot ("after",
    else "before", else the campaign's latest)."""
    session = store.get(session_id)
    ids = [session.get("snapshot_after"), session.get("snapshot_before")]
    known = [e["snapshot_id"] for e in store.snapshots.snapshots()]
    chosen = next((i for i in ids if i in known), known[-1] if known else None)
    folder = store.snapshots.path(chosen) if chosen else None
    return gloss.terms(campaign, gloss.snapshot_terms(folder))


def prompt_frame(config: Config) -> str:
    """The sentence the glossary goes in, in the language of the audio (English when it is
    detected or neither English nor Italian)."""
    lang: Locale = "it" if config.audio_language == "it" else "en"
    return tr("transcribe_prompt_frame", lang)


def options_for(
    config: Config,
    campaign: CampaignConfig | None,
    store: SessionStore | None = None,
    session_id: str | None = None,
) -> Options:
    """Transcription options from the global settings, and the glossary of the campaign (and of
    the session, when given) as Whisper's initial prompt."""
    model = config.transcription_model if config.transcription_model in MODELS else DEFAULT_MODEL
    device: Device = "auto"
    if config.transcription_device == "cuda":
        device = "cuda"
    elif config.transcription_device == "cpu":
        device = "cpu"
    if store is not None and session_id is not None:
        terms = session_glossary(store, session_id, campaign)
    else:
        terms = gloss.terms(campaign, [])
    return Options(model=model, device=device, language=config.audio_language,
                   initial_prompt=gloss.prompt(terms, frame=prompt_frame(config)))  # fmt: skip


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
    write_merged(store, session_id)
    store.set_stage(session_id, "transcript", out)
    progress("done", 1, 1)
    return out


def _clock(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def merge(store: SessionStore, session_id: str) -> dict[str, Any] | None:
    """The tracks merged in time, or None while a track is not transcribed."""
    rec = rec_mod.read(store, session_id)
    if rec is None:
        return None
    items: list[tuple[float, int, dict[str, Any], dict[str, Any]]] = []
    models: set[str] = set()
    for track in rec["tracks"]:
        data = read_track(store, session_id, track)
        if (
            data is None
            or data.get("source", {}).get("recording_sha256") != (rec["source"]["sha256"])
        ):
            return None
        models.add(data.get("model", ""))
        items += [(seg["start"], track["number"], track, seg) for seg in data["segments"]]
    items.sort(key=lambda i: (i[0], i[1]))
    kept: list[tuple[dict[str, Any], dict[str, Any]]] = []
    dropped: list[dict[str, Any]] = []
    last: dict[int, dict[str, Any]] = {}
    for _, number, track, seg in items:
        why = hallucinations.reason(seg, last.get(number))
        if why:
            dropped.append({"track": number, "start": seg["start"], "end": seg["end"],
                            "text": seg["text"], "reason": why})  # fmt: skip
        else:
            last[number] = seg
            kept.append((track, seg))
    width = max(4, len(str(len(kept))))
    lines = [
        {"id": f"L{i:0{width}d}", "start": seg["start"], "end": seg["end"],
         "track": track["number"], "player": track["player"], "username": track["username"],
         "text": seg["text"], "confidence": seg.get("confidence")}
        for i, (track, seg) in enumerate(kept, 1)
    ]  # fmt: skip
    applied = fix.apply(lines, fix.read(store, session_id))
    reasons: dict[str, int] = {}
    for d in dropped:
        reasons[d["reason"]] = reasons.get(d["reason"], 0) + 1
    return {
        "schema_version": TRANSCRIPT_SCHEMA_VERSION,
        "source": {"recording_sha256": rec["source"]["sha256"], "models": sorted(models)},
        "created_at": iso_utc(datetime.datetime.now(datetime.UTC)),
        "lines": lines,
        "dropped": dropped,
        "dropped_by_reason": dict(sorted(reasons.items())),
        "corrections": applied,
    }


def merged_text(merged: dict[str, Any]) -> str:
    """``merged.txt``: one line per line of speech, ``[0:12:34] Player: text``."""
    out = []
    for line in merged["lines"]:
        who = line["player"] or line["username"]
        out.append(f"[{_clock(line['start'])}] {who}: {line['text']}")
    return "\n".join(out) + ("\n" if out else "")


def write_merged(store: SessionStore, session_id: str) -> dict[str, Any] | None:
    """Write ``transcript.json`` and ``merged.txt`` if every track is done (else remove stale
    ones); returns the merged transcript."""
    folder = transcript_path(store, session_id)
    merged = merge(store, session_id)
    if merged is None:
        for name in (MERGED, MERGED_TXT):
            (folder / name).unlink(missing_ok=True)
        return None
    folder.mkdir(parents=True, exist_ok=True)
    _dump(merged, folder / MERGED)
    tmp = folder / (MERGED_TXT + ".tmp")
    tmp.write_text(merged_text(merged), encoding="utf-8")
    os.replace(tmp, folder / MERGED_TXT)
    return merged


def read_merged(store: SessionStore, session_id: str) -> dict[str, Any] | None:
    try:
        data: dict[str, Any] = json.loads(
            (transcript_path(store, session_id) / MERGED).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    rec = rec_mod.read(store, session_id)
    current = (
        rec is not None
        and data.get("source", {}).get("recording_sha256") == (rec["source"]["sha256"])
    )
    return data if current and data.get("schema_version") == TRANSCRIPT_SCHEMA_VERSION else None


def merged_or_error(store: SessionStore, session_id: str) -> dict[str, Any]:
    """The merged transcript; ``merged_missing`` while a track is not transcribed."""
    merged = read_merged(store, session_id) or write_merged(store, session_id)
    if merged is None:
        raise SessionError("merged_missing", id=session_id)
    return merged


def replace(store: SessionStore, session_id: str, find: str, new: str) -> dict[str, Any]:
    """Replace ``find`` everywhere (whole word, case ignored) and merge again."""
    merged_or_error(store, session_id)
    fix.add_replacement(store, session_id, find, new)
    return _rewrite(store, session_id)


def unreplace(store: SessionStore, session_id: str, index: int) -> dict[str, Any]:
    """Remove a replacement (by its position) and merge again."""
    merged_or_error(store, session_id)
    fix.remove_replacement(store, session_id, index)
    return _rewrite(store, session_id)


def edit_line(store: SessionStore, session_id: str, line_id: str, text: str) -> dict[str, Any]:
    """Set the text of one line (Whisper's text removes the edit) and merge again."""
    merged = merged_or_error(store, session_id)
    line = next((x for x in merged["lines"] if x["id"] == line_id), None)
    if line is None:
        raise SessionError("line_not_found", line=line_id)
    fix.set_edit(store, session_id, line, text)
    return _rewrite(store, session_id)


def _rewrite(store: SessionStore, session_id: str) -> dict[str, Any]:
    merged = write_merged(store, session_id)
    if merged is None:  # pragma: no cover - a track vanished between the two reads
        raise SessionError("merged_missing", id=session_id)
    return merged


def transcribe_job(store: SessionStore, session_id: str, transcriber: Transcriber,
                   options: Options, *, redo: bool = False) -> Job[dict[str, Any]]:  # fmt: skip
    def body(report: ProgressFn, token: CancelToken) -> dict[str, Any]:
        return transcribe_session(store, session_id, transcriber, options, redo=redo,
                                  progress=report, cancel=token)  # fmt: skip

    return Job("transcript", body)

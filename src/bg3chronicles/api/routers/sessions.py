"""Play sessions of the open campaign (M2-01): list, propose, create, edit, delete; their
Craig recording (M2-02): import a zip as a job, read it, assign tracks to players; its
transcript (M2-03): transcribe as a job, the state of each track, one track's text; its
corrections (M2-06): replacements, line edits and the audio of each track; its Chronicle logs
(M3-08): import from the game's folder, remove, summary; evenings without a session as
proposals, merge and split (M3-04)."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles import library, sorting
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import CampaignScope, Ctx, Scope
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import (
    AudioUrl,
    ChronicleImport,
    Corrections,
    JobView,
    LineUpdate,
    MergedTranscript,
    Occurrences,
    ProposalAccept,
    Recording,
    RecordingAssign,
    ReplacementCreate,
    Session,
    SessionChronicle,
    SessionCreate,
    SessionDeleted,
    SessionEntry,
    SessionEvening,
    SessionEveningDismissed,
    SessionMerge,
    SessionSplit,
    SessionUpdate,
    Timeline,
    TrackTranscript,
    TranscriptStatus,
)
from bg3chronicles.api.routers.media import signed_url
from bg3chronicles.api.routers.snapshots import ZIP_BODY, receive_zip
from bg3chronicles.api.routers.transcription import running
from bg3chronicles.audio import craig
from bg3chronicles.audio.craig import CraigZipError
from bg3chronicles.sessions import SessionError, SessionStore, evenings
from bg3chronicles.sessions import chronicle as chron
from bg3chronicles.sessions import corrections as fix
from bg3chronicles.sessions import recording as rec_mod
from bg3chronicles.sessions import timeline as tl_mod
from bg3chronicles.sessions import transcript as tr_mod
from bg3chronicles.transcribe import runtime

MAX_RECORDING_BYTES = 16 << 30  # four hours of FLAC from a big group fit

router = APIRouter(prefix="/sessions", tags=["sessions"])
_STATUS = {
    "session_not_found": 404,
    "recording_missing": 404,
    "recording_exists": 409,
    "recording_in_other_session": 409,
    "merged_missing": 404,
    "line_not_found": 404,
    "correction_not_found": 404,
    "session_overlap": 409,
    "chronicle_not_found": 404,
    "chronicle_in_other_session": 409,
    "proposal_not_found": 404,
    "dismissed_not_found": 404,
    "session_merge_material": 409,
}


def foreign(ctx: AppContext, scope: Scope) -> set[str]:
    """The logs in the logger's folder that belong to another campaign of the library (M3-07):
    not proposed in this one."""
    others = [library.snapshots_index(Path(e.path)) for e in ctx.config.campaigns
              if e.id != scope.id]  # fmt: skip
    if not any(others):
        return set()
    return sorting.foreign_logs(chron.scan(ctx.chronicle_root()), scope.store.snapshots(), others)


def _error(err: SessionError) -> ApiError:
    return ApiError(_STATUS.get(err.code, 422), err.code, **err.params)


def _players(store: SessionStore) -> list[campaign_cfg.Player]:
    try:
        cfg = campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(422, err.code, **err.params) from err
    return cfg.players if cfg else []


@router.get("", response_model=list[SessionEntry])
def sessions(ctx: Ctx, scope: CampaignScope) -> list[dict[str, Any]]:
    """Sessions of the open campaign by number."""
    return scope.sessions().sessions()


@router.get("/proposals", response_model=list[SessionEvening])
def proposals(ctx: Ctx, scope: CampaignScope) -> list[dict[str, Any]]:
    """The evenings of play without a session, from the snapshots and the Chronicle logs in the
    game's folder (ADR-014); replaces ``/proposal``."""
    return evenings.proposals(scope.sessions(), ctx.chronicle_root(), foreign(ctx, scope))


@router.get("/proposals/dismissed", response_model=list[SessionEveningDismissed])
def dismissed_proposals(ctx: Ctx, scope: CampaignScope) -> list[dict[str, Any]]:
    """The dismissed evenings that are still the same (M3-17)."""
    return evenings.dismissed(scope.sessions(), ctx.chronicle_root(), foreign(ctx, scope))


@router.post("/proposals/{key}/dismiss", response_model=SessionEveningDismissed)
def dismiss_proposal(key: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Stop proposing an evening; only ``sessions/dismissed.json`` is written."""
    try:
        return evenings.dismiss(scope.sessions(), key, ctx.chronicle_root(), foreign(ctx, scope))
    except SessionError as err:
        raise _error(err) from err


@router.delete("/proposals/dismissed/{key}", status_code=204)
def restore_proposal(key: str, ctx: Ctx, scope: CampaignScope) -> None:
    """Propose a dismissed evening again."""
    try:
        evenings.restore(scope.sessions(), key)
    except SessionError as err:
        raise _error(err) from err


@router.post("/proposals/{key}", response_model=Session, status_code=201)
def accept_proposal(
    key: str, req: ProposalAccept, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Create the session of an evening, with its Chronicle logs."""
    store = scope.sessions()
    try:
        return evenings.accept(store, key, ctx.chronicle_root(), _campaign(store), req.number,
                               foreign(ctx, scope))  # fmt: skip
    except SessionError as err:
        raise _error(err) from err


@router.post("/{session_id}/merge", response_model=Session)
def merge(session_id: str, req: SessionMerge, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Merge another session into this one (its logs and time); the other goes to the recycle
    bin. It must have no recording, transcript or drafts."""
    store = scope.sessions()
    try:
        return evenings.merge(store, session_id, req.other, _campaign(store))
    except SessionError as err:
        raise _error(err) from err


@router.post("/{session_id}/split", response_model=Session, status_code=201)
def split(session_id: str, req: SessionSplit, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Split this session at ``at``; returns the new session with what came after."""
    store = scope.sessions()
    try:
        return evenings.split(store, session_id, req.at.isoformat(), _campaign(store))
    except SessionError as err:
        raise _error(err) from err


@router.post("", response_model=Session, status_code=201)
def create(req: SessionCreate, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    store = scope.sessions()
    fields: dict[str, Any] = {
        k: v for k, v in req.model_dump(exclude_unset=True).items() if v is not None
    }
    for key in ("snapshot_before", "snapshot_after"):
        if key in req.model_fields_set:
            fields[key] = getattr(req, key)
    if "played_on" in fields:
        fields["played_on"] = fields["played_on"].isoformat()
    try:
        return store.create(**fields)
    except SessionError as err:
        raise _error(err) from err


@router.get("/{session_id}", response_model=Session)
def get(session_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    try:
        return scope.sessions().get(session_id)
    except SessionError as err:
        raise _error(err) from err


@router.patch("/{session_id}", response_model=Session)
def update(session_id: str, req: SessionUpdate, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    changes = {k: getattr(req, k) for k in req.model_fields_set}
    if changes.get("interval") is not None:
        iv = changes["interval"]
        changes["interval"] = {"start": iv.start.isoformat(), "end": iv.end.isoformat()}
    if changes.get("played_on") is not None:
        changes["played_on"] = changes["played_on"].isoformat()
    for key in ("number", "played_on"):
        if key in changes and changes[key] is None:
            del changes[key]
    try:
        return scope.sessions().update(session_id, **changes)
    except SessionError as err:
        raise _error(err) from err


@router.delete("/{session_id}", response_model=SessionDeleted)
def delete(session_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Delete a session (to the recycle bin when possible); its snapshots stay."""
    store = scope.sessions()
    try:
        trashed = store.delete(session_id)
    except SessionError as err:
        raise _error(err) from err
    except OSError as err:
        raise ApiError(
            422, "folder_not_writable", path=str(store.path(session_id)), detail=repr(err)
        ) from err
    return {"session_id": session_id, "trashed": trashed}


@router.get("/{session_id}/recording", response_model=Recording)
def recording(session_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """``recording.json`` of the session; 404 ``recording_missing`` when it has none."""
    store = scope.sessions()
    try:
        data = rec_mod.read(store, session_id)
    except SessionError as err:
        raise _error(err) from err
    if data is None:
        raise ApiError(404, "recording_missing", id=session_id)
    return data


@router.post(
    "/{session_id}/recording", response_model=JobView, status_code=202, openapi_extra=ZIP_BODY
)
async def import_recording(
    session_id: str, request: Request, ctx: Ctx, scope: CampaignScope, replace: bool = False
) -> dict[str, Any]:
    """Import a Craig zip (the request body) as the session's recording. The zip is checked at
    once (422 ``not_a_zip``, ``not_a_craig_zip``, ``craig_zip_without_tracks``; 409
    ``recording_exists`` unless ``replace``); copying runs in the job, whose result is
    ``recording.json``. Tracks are matched to players by their Discord name."""
    store = scope.sessions()
    try:
        session = store.get(session_id)
    except SessionError as err:
        raise _error(err) from err
    if session["recording"] is not None and not replace:
        raise ApiError(409, "recording_exists", id=session_id)
    players = _players(store)
    path = await receive_zip(request, MAX_RECORDING_BYTES)
    try:
        await run_in_threadpool(craig.inspect, path)
    except CraigZipError as err:
        path.unlink(missing_ok=True)
        raise ApiError(422, err.code, **err.params) from err
    job = rec_mod.import_job(store, session_id, path, delete_zip=True, players=players,
                             replace=replace)  # fmt: skip
    ctx.jobs.add(job, describe=lambda r: r, campaign=scope.id, session=session_id)
    return ctx.jobs.view(job)


@router.patch("/{session_id}/recording", response_model=Recording)
def assign_tracks(
    session_id: str, req: RecordingAssign, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Set who speaks on each track; with ``remember`` also save the Discord names in
    ``campaign.toml``."""
    store = scope.sessions()
    players = _players(store)
    try:
        data = rec_mod.assign(store, session_id, req.tracks, players)
    except SessionError as err:
        raise _error(err) from err
    if req.remember:
        cfg = campaign_cfg.load(store.root)
        if cfg is not None:
            cfg.players = rec_mod.remember_discord(cfg.players, data)
            campaign_cfg.save(cfg, store.root)
    tr_mod.write_merged(store, session_id)  # the merged transcript names the players
    return data


@router.get("/{session_id}/transcript", response_model=TranscriptStatus)
def transcript(session_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Each track of the recording with its transcript state; the summary once all are done."""
    store = scope.sessions()
    try:
        data = tr_mod.status(store, session_id)
    except SessionError as err:
        raise _error(err) from err
    # the card finds the job again after leaving the page, to follow or cancel it (M3-18)
    mine = (j for j in ctx.jobs.all() if j.kind == "transcript" and j.finished is None
            and j.campaign == scope.id and j.session == session_id)  # fmt: skip
    data["job"] = next((j.id for j in mine), None)
    return data


@router.get("/{session_id}/transcript/merged", response_model=MergedTranscript)
def merged_transcript(session_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Every track merged in time (M2-05), corrections applied (M2-06); 404 ``merged_missing``
    until all are done."""
    store = scope.sessions()
    try:
        return tr_mod.merged_or_error(store, session_id)
    except SessionError as err:
        raise _error(err) from err


@router.get("/{session_id}/transcript/corrections", response_model=Corrections)
def corrections(session_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """``corrections.json``: the replacements in the order applied and the line edits."""
    store = scope.sessions()
    try:
        return fix.read(store, session_id)
    except SessionError as err:
        raise _error(err) from err


@router.get("/{session_id}/transcript/occurrences", response_model=Occurrences)
def occurrences(session_id: str, find: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """How many times ``find`` occurs now (whole word, case ignored): a replacement's preview."""
    store = scope.sessions()
    try:
        return fix.occurrences(tr_mod.merged_or_error(store, session_id)["lines"], find)
    except SessionError as err:
        raise _error(err) from err


@router.post("/{session_id}/transcript/replacements", response_model=MergedTranscript)
def add_replacement(
    session_id: str, req: ReplacementCreate, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Replace a word or phrase everywhere; returns the transcript merged again."""
    store = scope.sessions()
    try:
        return tr_mod.replace(store, session_id, req.find, req.replace)
    except SessionError as err:
        raise _error(err) from err


@router.delete("/{session_id}/transcript/replacements/{index}", response_model=MergedTranscript)
def remove_replacement(
    session_id: str, index: int, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Remove a replacement by its position; the lines it changed read as before."""
    store = scope.sessions()
    try:
        return tr_mod.unreplace(store, session_id, index)
    except SessionError as err:
        raise _error(err) from err


@router.put("/{session_id}/transcript/lines/{line_id}", response_model=MergedTranscript)
def edit_line(
    session_id: str, line_id: str, req: LineUpdate, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Set the text of one line; Whisper's text (or an empty one) removes the edit."""
    store = scope.sessions()
    try:
        return tr_mod.edit_line(store, session_id, line_id, req.text)
    except SessionError as err:
        raise _error(err) from err


@router.get("/{session_id}/recording/{number}/audio", response_model=AudioUrl)
def audio_url(session_id: str, number: int, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """A signed address of the track for an ``<audio>`` element (valid for a few hours)."""
    store = scope.sessions()
    try:
        rec = rec_mod.read(store, session_id)
    except SessionError as err:
        raise _error(err) from err
    if rec is None:
        raise ApiError(404, "recording_missing", id=session_id)
    if not any(t["number"] == number for t in rec["tracks"]):
        raise ApiError(404, "track_not_found", number=number)
    url, expires = signed_url(ctx.token, scope.id, session_id, number)
    return {"url": url, "expires_at": datetime.datetime.fromtimestamp(expires, datetime.UTC)
            .isoformat().replace("+00:00", "Z")}  # fmt: skip


def _chronicle(ctx: AppContext, store: SessionStore, session_id: str) -> dict[str, Any]:
    folder = ctx.chronicle_root()

    def known(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{**lg, "version_status": chron.version_status(lg.get("version"))} for lg in logs]

    return {
        "folder": str(folder) if folder else None,
        "logs": known(store.get(session_id).get("logs") or []),
        "available": known(chron.available(store, folder)),
        "summary": chron.summary(chron.events(store, session_id)),
    }


def _campaign(store: SessionStore) -> campaign_cfg.CampaignConfig | None:
    try:
        return campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError:
        return None  # the log is imported all the same, without players


@router.get("/{session_id}/chronicle", response_model=SessionChronicle)
def chronicle(session_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """The session's Chronicle logs, their summary and the sittings in the game's folder."""
    store = scope.sessions()
    try:
        return _chronicle(ctx, store, session_id)
    except SessionError as err:
        raise _error(err) from err


@router.post("/{session_id}/chronicle", response_model=SessionChronicle)
def chronicle_import(
    session_id: str, req: ChronicleImport, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Copy sittings from the game's folder into the session (only read there) and rebuild its
    normalized events; the interval takes in their first and last event."""
    store = scope.sessions()
    try:
        chron.import_logs(store, session_id, ctx.chronicle_root(), req.logs, _campaign(store))
        return _chronicle(ctx, store, session_id)
    except SessionError as err:
        raise _error(err) from err


@router.delete("/{session_id}/chronicle/{log}", response_model=SessionChronicle)
def chronicle_remove(session_id: str, log: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Take a sitting out of the session; the game's folder is not touched."""
    store = scope.sessions()
    try:
        chron.remove(store, session_id, log, _campaign(store))
        return _chronicle(ctx, store, session_id)
    except SessionError as err:
        raise _error(err) from err


@router.get("/{session_id}/timeline", response_model=Timeline)
def timeline(session_id: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """Transcript, saves and game dialogs in the time of the recording (M2-07); rebuilt and
    written to ``timeline.json`` at each call."""
    store = scope.sessions()
    try:
        return tl_mod.write(store, session_id)
    except SessionError as err:
        raise _error(err) from err


@router.get("/{session_id}/transcript/{number}", response_model=TrackTranscript)
def track_transcript(
    session_id: str, number: int, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """The transcript of one track, with its segments."""
    store = scope.sessions()
    try:
        rec = rec_mod.read(store, session_id)
    except SessionError as err:
        raise _error(err) from err
    if rec is None:
        raise ApiError(404, "recording_missing", id=session_id)
    track = next((t for t in rec["tracks"] if t["number"] == number), None)
    if track is None:
        raise ApiError(404, "track_not_found", number=number)
    data = tr_mod.read_track(store, session_id, track)
    if data is None:
        raise ApiError(404, "transcript_missing", number=number)
    return data


@router.post("/{session_id}/transcript", response_model=JobView, status_code=202)
def transcribe(
    session_id: str, ctx: Ctx, scope: CampaignScope, redo: bool = False
) -> dict[str, Any]:
    """Transcribe the tracks not done yet (all with ``redo``) with the settings of
    ``/api/transcription``; the model and, on an NVIDIA GPU, cuBLAS are downloaded first if
    missing. 409 ``transcription_running`` while another transcription or download runs."""
    store = scope.sessions()
    try:
        session = store.get(session_id)
    except SessionError as err:
        raise _error(err) from err
    if session["recording"] is None:
        raise ApiError(404, "recording_missing", id=session_id)
    if running(ctx):
        raise ApiError(409, "transcription_running")
    if not runtime.ready(ctx.data_root):
        raise ApiError(409, "engine_missing")
    try:
        campaign = campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError:
        campaign = None  # the names are a help, not a need
    options = tr_mod.options_for(ctx.config, campaign, store, session_id)
    job = tr_mod.transcribe_job(store, session_id, ctx.transcriber, options, redo=redo)
    ctx.jobs.add(job, describe=lambda r: r, campaign=scope.id, session=session_id)
    return ctx.jobs.view(job)

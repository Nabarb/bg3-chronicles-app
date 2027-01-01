"""Request and response models: they make the OpenAPI schema the typed client is generated from
(``frontend/src/lib/api/schema.d.ts``, ``scripts/gen_api.py``)."""

from __future__ import annotations

import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    code: str
    params: dict[str, Any] = {}


class ErrorBody(BaseModel):
    error: ErrorDetail


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    frozen: bool


class PageReport(BaseModel):
    """Sent once by the page after its first successful call (used by ``--selftest``)."""

    checks: dict[str, Any] = {}


# ----------------------------------------------------------------------------- jobs


class JobProgress(BaseModel):
    phase: str
    done: int
    total: int


class JobView(BaseModel):
    id: str
    kind: str
    state: Literal["pending", "running", "done", "failed", "cancelled"]
    progress: JobProgress | None
    error: str | None
    error_code: str | None = Field(default=None, description="Catalog code of a known error")
    error_params: dict[str, Any] = Field(default_factory=dict)
    campaign: str | None = Field(
        default=None, description="Library id of the campaign the job works in (M3-06)"
    )
    session: str | None = Field(default=None, description="The session, for a session's job")
    result: dict[str, Any] | None = None


class DemoRequest(BaseModel):
    steps: int = Field(default=20, ge=1, le=1000)
    delay_ms: int = Field(default=100, ge=0, le=5000)
    fail_at: int | None = Field(default=None, ge=1)
    campaign: str | None = Field(default=None, description="A label only: the demo writes nothing")


# ----------------------------------------------------------------------------- setup


class GameInfo(BaseModel):
    root: str
    source: Literal["manual", "steam", "gog"]
    version: str | None
    languages: list[str]


class LookupInfo(BaseModel):
    root: str
    language: str
    status: Literal["ready", "missing", "outdated"]


class SetupStatus(BaseModel):
    game: GameInfo | None
    detected_game: str | None = Field(description="Game folder found by Steam or GOG")
    savegames_dir: str | None
    lookup: LookupInfo | None
    setup_done: bool
    ui_language: Literal["en", "it"] | None = Field(description="None: follow Windows")
    system_language: Literal["en", "it"]
    game_path: str | None = Field(description="Game folder chosen by hand, if any")
    game_language: str
    campaign: str | None
    ai_enabled: bool = Field(description="The features that use a language model are on")
    mcp_enabled: bool = Field(description="An AI client may read the campaigns (M4-13)")
    logger_watch: bool = Field(description="Say when the logger is not recording (M4-04)")
    logger_manual: bool = Field(description="The user copies the logger's files by hand (M4-05)")
    compare_sync: bool = Field(description="A comparison's two JSON scroll together (M4-14)")
    theme: Literal["light", "dark"] | None = Field(description="None: follow Windows")
    saves_layout: Literal["grid", "list"]
    recording_consent: bool = Field(description="The recording reminder was accepted once")


class ConfigUpdate(BaseModel):
    """Only the fields sent change; ``null`` resets one to its default."""

    ui_language: Literal["en", "it"] | None = None
    game_path: str | None = None
    game_language: str | None = None
    ai_enabled: bool | None = None
    mcp_enabled: bool | None = None
    logger_watch: bool | None = None
    logger_manual: bool | None = None
    compare_sync: bool | None = None
    theme: Literal["light", "dark"] | None = None
    saves_layout: Literal["grid", "list"] | None = None
    recording_consent: bool | None = None


class McpSetup(BaseModel):
    """How to connect an AI client to the campaigns (M4-13, ADR-020)."""

    command: str
    args: list[str]
    config: str = Field(description="The JSON for Claude Desktop and the clients like it")
    claude_code: str = Field(description="The command that adds it to Claude Code")


class LookupRequest(BaseModel):
    language: str | None = None


# ----------------------------------------------------------------------------- campaign


class CampaignOpen(BaseModel):
    root: str = Field(min_length=1)
    campaign_id: str | None = None


class CampaignInfo(BaseModel):
    root: str
    campaign_id: str | None
    snapshots: int
    id: str | None = Field(description="id in the campaign library (ADR-017)")
    name: str = Field(description="name in campaign.toml, else the folder's")


# ----------------------------------------------------------------------------- library


class LibraryEntry(BaseModel):
    """A campaign of the library; ``name``, ``run_id`` and ``cover`` are copies of what its
    folder says, the last known ones when the folder is missing."""

    id: str
    path: str
    name: str
    run_id: str | None
    has_cover: bool
    last_opened: str | None = Field(description="UTC with milliseconds; null: never opened")
    archived: bool
    capture: bool = Field(description="the Honour Mode slot is captured into it (M3-03)")
    missing: bool = Field(description="the folder is not there (moved, drive unplugged)")
    snapshots: int | None = Field(description="null when the folder is missing")
    last_save: str | None = Field(description="save time of the latest snapshot")


class LibraryView(BaseModel):
    current: str | None = Field(description="id of the open campaign")
    campaigns: list[LibraryEntry] = Field(description="the one opened last first")


class LibraryAdd(BaseModel):
    root: str = Field(min_length=1, description="absolute folder; created if missing")
    name: str = Field(default="", max_length=200, description="written to a new campaign.toml")


class LibraryUpdate(BaseModel):
    archived: bool | None = None
    capture: bool | None = Field(default=None, description="capture the slot into it (M3-03)")


class Playthrough(BaseModel):
    """A playthrough in the game's save folder that no campaign follows (M3-07)."""

    run_id: str
    leader: str | None
    honour: bool | None
    first_save: datetime.datetime
    last_save: datetime.datetime
    saves: int
    newest: str = Field(description="save folder of the newest save")
    cover: str | None = Field(description="save folder of the newest save with a thumbnail")
    name: str = Field(description="name proposed for a new campaign")


class PlaythroughAccept(BaseModel):
    """Give the playthrough a campaign: ``campaign`` (a library id, a campaign with no
    playthrough yet) or a new one in ``root`` (absolute; created if missing), opened at once."""

    campaign: str | None = None
    root: str | None = Field(default=None, min_length=1)
    name: str = Field(default="", max_length=200)


class PlaythroughAccepted(BaseModel):
    campaign: str = Field(description="library id of the campaign that follows it now")
    library: LibraryView
    job: JobView | None = Field(description="import of its newest save")


class CaptureEvent(BaseModel):
    at: str = Field(description="UTC with milliseconds")
    slot: str = Field(description="folder of the Honour Mode slot")
    status: str = Field(description="imported, duplicate, unassigned, failed or error")
    campaign: str | None = None
    snapshot_id: str | None = None
    job: str | None = None
    detail: str | None = None


class CaptureStatus(BaseModel):
    """The capture of the Honour Mode slot (M3-03, ADR-018)."""

    running: bool
    savegames_dir: str | None
    slots: list[str] = Field(description="Honour Mode slots being watched")
    events: list[CaptureEvent] = Field(description="last outcomes, newest last")


CharacterKind = Literal["player", "companion", "hireling"]


class CampaignPlayer(BaseModel):
    nickname: str
    discord: str = ""


class CampaignCharacter(BaseModel):
    template: str = Field(description="template GUID, as in characters.json")
    name: str
    kind: CharacterKind = "player"
    player: str | None = Field(default=None, description="a player's nickname")


class CampaignSettings(BaseModel):
    """The content of ``campaign.toml``."""

    name: str = ""
    players: list[CampaignPlayer] = []
    characters: list[CampaignCharacter] = []
    export_dir: str | None = None
    glossary: list[str] = Field(default=[], description="Names added to the transcription glossary")
    glossary_exclude: list[str] = Field(
        default=[], description="Glossary names kept out of the transcription prompt"
    )
    journal_language: Literal["it", "en"] | None = Field(
        default=None, description="Language of the session journal; null: the interface's"
    )
    run_id: str | None = Field(
        default=None,
        description="Playthrough the campaign follows (M2-16); proposed from the first snapshot",
    )


class ClassLevel(BaseModel):
    cls: str | None = None
    sub: str | None = None
    level: int | None = None


class CampaignCandidate(CampaignCharacter):
    configured: bool = Field(description="already in campaign.toml")
    in_snapshot: bool = Field(description="found in the latest snapshot")
    level: int | None
    classes: list[ClassLevel] | None


class GlossaryTerm(BaseModel):
    text: str
    source: Literal["player", "character", "extra", "npc", "place"]
    excluded: bool


class Glossary(BaseModel):
    """Names given to Whisper as its initial prompt (M2-05)."""

    terms: list[GlossaryTerm]
    prompt: str | None
    in_prompt: int = Field(description="Terms that fit in the prompt")
    left_out: int = Field(description="Terms not excluded that do not fit")
    max_chars: int


class CampaignConfigView(BaseModel):
    exists: bool = Field(description="campaign.toml exists (else: proposed defaults)")
    settings: CampaignSettings
    candidates: list[CampaignCandidate] = Field(
        description="configured characters, then the latest snapshot's new ones"
    )
    snapshot_id: str | None = Field(description="snapshot the candidates come from")
    export_preview: list[str] = Field(
        description="files the Markdown export writes, relative to export_dir"
    )
    glossary: Glossary = Field(description="Transcription glossary from the latest snapshot")


# ----------------------------------------------------------------------------- saves


class SaveItem(BaseModel):
    folder: str
    name: str
    size: int
    modified: datetime.datetime
    saved_at: datetime.datetime | None
    honour: bool | None
    party_level: int | None
    party_size: int | None
    game_version: str | None
    level: str | None
    leader: str | None
    difficulty: list[str]
    has_thumbnail: bool
    error: str | None
    snapshot_id: str | None = Field(description="Snapshot of the open campaign holding it")
    run_id: str | None = Field(
        default=None, description="Playthrough (GameSessionID in meta.lsf), M2-16"
    )
    other_run: bool = Field(
        default=False, description="From another playthrough than the open campaign's"
    )
    campaign: str | None = Field(
        default=None, description="Library id of the campaign following its playthrough (M3-07)"
    )
    campaign_name: str | None = None


# ----------------------------------------------------------------------------- snapshots


class SnapshotEntry(BaseModel):
    snapshot_id: str
    save_time: str | None
    session_label: str | None
    save_name: str | None
    game_version: str | None
    lsv_sha256: str
    honour: bool | None
    party_level: int | None
    run_id: str | None = Field(default=None, description="Playthrough of the save, M2-16")
    origin: str = Field(
        default="import", description="import, zip, capture or capture_log (M3-01, M3-03)"
    )


class SnapshotFiles(BaseModel):
    meta: dict[str, Any]
    state: dict[str, Any] | None
    texts: dict[str, Any] | None = Field(description="state_text.json (game text, local only)")
    dialogs: dict[str, Any] | None = Field(description="dialogs_text.json (game text)")
    portraits: dict[str, Any] | None = Field(
        default=None, description="portraits.json: the character portraits (M1-28)"
    )


class ImportRequest(BaseModel):
    save: str = Field(min_length=1, description="Save folder name, as listed by /api/saves")
    session_label: str | None = None
    regenerate: bool = Field(
        default=False,
        description="If the save is already a snapshot (same hash), regenerate that snapshot",
    )


class SnapshotDeleted(BaseModel):
    snapshot_id: str
    trashed: bool = Field(description="Moved to the recycle bin (false: deleted for good)")


class ExportRequest(BaseModel):
    snapshot_id: str = Field(min_length=1)
    lang: Literal["en", "it"] | None = Field(
        default=None, description="Language of the note (default: the interface's)"
    )
    include_texts: bool = Field(
        default=False, description="Write quest step texts (game text) into the note"
    )
    include_portraits: bool = Field(
        default=False, description="Copy the party's portraits next to the note and show them"
    )


class ExportWrite(ExportRequest):
    overwrite: bool = False


class ExportTarget(BaseModel):
    relative: str = Field(description="Path under the export folder, '/' separated")
    path: str | None = Field(description="Absolute path; null without an export folder")
    exists: bool
    merge: bool = Field(False, description="Updated in place (the campaign log), not replaced")


class ExportPreview(BaseModel):
    markdown: str
    note: ExportTarget
    data: ExportTarget
    export_dir: str | None


SessionExportItem = Literal["transcript", "cronaca", "racconto", "saves", "html", "registro"]


class SessionExport(BaseModel):
    """One export of a session (M2-12): its files, whether it can be made, its text."""

    item: SessionExportItem
    available: bool
    missing: str | None = Field(description="Why it cannot be made: an error code")
    files: list[ExportTarget]
    preview: str = Field(description="The main file's text, as it would be written")
    change: Literal["created", "added", "updated", "unchanged"] | None = Field(
        None, description="The campaign log: what happens to the session's row"
    )


class SessionExports(BaseModel):
    export_dir: str | None
    language: Literal["it", "en"] = Field(description="The journal's: folders and labels")
    drafts: dict[str, str | None] = Field(description="The draft file exported, per kind")
    items: list[SessionExport]
    discord: dict[str, list[str]] = Field(
        description="Posts of at most 2000 characters, per kind with a draft"
    )


class SessionExportWrite(BaseModel):
    items: list[SessionExportItem]
    overwrite: bool = False
    cronaca: str | None = Field(None, description="The chronicle draft; default the latest")
    racconto: str | None = Field(None, description="The chapter draft; default the latest")


class SessionExportResult(BaseModel):
    written: list[str]


class ExportResult(BaseModel):
    note: str
    data: str


class SessionStages(BaseModel):
    snapshots: bool = Field(description="Both snapshots chosen and still in the campaign")
    recording: bool
    transcript: bool
    drafts: bool


class SessionInterval(BaseModel):
    """The real time of a session (ADR-014): UTC with milliseconds."""

    start: str | None
    end: str | None
    precision: Literal["exact", "saves", "day"] = Field(
        description="exact: recording or set by hand; saves: first and last save; day: neither"
    )
    sources: list[Literal["recording", "log", "saves", "manual"]]


class SessionSnapshots(BaseModel):
    snapshot_before: str | None
    snapshot_after: str | None


class SessionEntry(BaseModel):
    session_id: str
    number: int
    label: str | None
    played_on: str = Field(description="Day of play, YYYY-MM-DD")
    snapshot_before: str | None = Field(description="In effect: the override, else derived")
    snapshot_after: str | None = Field(description="In effect: the override, else derived")
    interval: SessionInterval
    snapshots_inside: list[str] = Field(description="Snapshots saved during the session")
    derived: SessionSnapshots = Field(description="Before and after from the rules (ADR-014)")
    overrides: SessionSnapshots = Field(description="Chosen by hand; null: derived")
    stages: SessionStages
    missing: list[str] = Field(description="Snapshot ids the session points to that are gone")


class Session(SessionEntry):
    created_at: str | None = None
    recording: dict[str, Any] | None = None
    transcript: dict[str, Any] | None = None
    drafts: list[dict[str, Any]] = []


class SessionEvening(BaseModel):
    """An evening of play without a session (M3-04, ADR-014): a proposal."""

    key: str = Field(
        description="The start in UTC and a digest of the evening's content: "
        "it changes when a save or a log joins the evening"
    )
    start: str
    end: str
    played_on: str
    snapshots: list[str] = Field(description="Snapshots saved that evening")
    logs: list[str] = Field(description="Chronicle logs of that evening")
    number: int = Field(description="Proposed number: the next free one, the same for all")


class SessionEveningDismissed(SessionEvening):
    """An evening no longer proposed (M3-17)."""

    dismissed_at: str | None = Field(description="When it was dismissed (UTC)")


class ProposalAccept(BaseModel):
    number: int | None = Field(default=None, ge=1, description="Null: the proposed one")


class SessionMerge(BaseModel):
    other: str = Field(description="The session merged into this one, then deleted")


class SessionSplit(BaseModel):
    at: datetime.datetime = Field(description="This session keeps what came before")


class SessionCreate(BaseModel):
    """Number and day left out are proposed: the next number, the day of the latest save.
    Snapshots left out are derived from the session's interval (ADR-014)."""

    number: int | None = Field(default=None, ge=1)
    label: str | None = Field(default=None, max_length=80)
    played_on: datetime.date | None = None
    snapshot_before: str | None = None
    snapshot_after: str | None = None


class SessionIntervalEdit(BaseModel):
    start: datetime.datetime
    end: datetime.datetime


class SessionUpdate(BaseModel):
    """Only the fields sent change. A snapshot becomes an override (null: back to the derived
    one); ``interval`` is set by hand (null: back to the derived one); null clears the label."""

    number: int | None = Field(default=None, ge=1)
    label: str | None = Field(default=None, max_length=80)
    played_on: datetime.date | None = None
    snapshot_before: str | None = None
    snapshot_after: str | None = None
    interval: SessionIntervalEdit | None = None


class SessionDeleted(BaseModel):
    session_id: str
    trashed: bool = Field(description="Moved to the recycle bin (false: deleted for good)")


class RecordingTrack(BaseModel):
    number: int
    file: str = Field(description="Path under the recording folder, '/' separated")
    username: str = Field(description="Discord name as Craig wrote it")
    discord_id: str | None
    format: str
    size: int
    duration_s: float | None
    player: str | None = Field(description="Nickname of the player speaking on this track")


class RecordingSource(BaseModel):
    file: str
    sha256: str
    size: int


class Recording(BaseModel):
    schema_version: int
    source: RecordingSource
    imported_at: str | None
    recording_id: str | None
    guild: str | None
    channel: str | None
    requester: str | None
    start_time: str | None = Field(description="Start of every track, ISO 8601 UTC")
    tracks: list[RecordingTrack]


class RecordingAssign(BaseModel):
    """Players by track number (null clears); with ``remember``, each assigned player's Discord
    name is saved in ``campaign.toml`` so the next recording matches by itself."""

    tracks: dict[int, str | None]
    remember: bool = False


# ----------------------------------------------------------------------------- transcription


class TranscriptionModel(BaseModel):
    name: str
    size: int = Field(description="Download size in bytes")
    installed: bool
    gpu_only: bool = Field(description="Offered only with an NVIDIA GPU (too slow on CPU)")
    default: bool


class TranscriptionSettings(BaseModel):
    model: str
    device: Literal["auto", "cuda", "cpu"]
    language: str | None = Field(description="ISO 639-1 code of the audio; null: detected")


class EngineStatus(BaseModel):
    """The transcription engine (ADR-013): downloaded when the user turns transcription on."""

    ready: bool = Field(description="Transcription can start (the engine can be imported)")
    installed: bool = Field(
        description="The downloaded engine is on this PC (false when it "
        "comes with the environment, as in development)"
    )
    size: int = Field(description="Download size of the engine in bytes")
    restart_needed: bool = Field(description="A removal finishes when the app restarts")


class TranscriptionStatus(BaseModel):
    settings: TranscriptionSettings
    engine: EngineStatus
    models: list[TranscriptionModel]
    gpus: int = Field(description="NVIDIA GPUs usable for transcription")
    cublas_installed: bool
    cublas_size: int


class TranscriptionSettingsUpdate(BaseModel):
    """Only the fields sent change; ``null`` resets one to its default."""

    model: str | None = None
    device: Literal["auto", "cuda", "cpu"] | None = None
    language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}$")


class LlmModel(BaseModel):
    id: str
    input: float | None = Field(description="US dollars per million input tokens")
    output: float | None = Field(description="US dollars per million output tokens")
    long_from: int | None = Field(description="Above this many input tokens the long prices apply")
    long_input: float | None
    long_output: float | None
    default: bool


class LlmProvider(BaseModel):
    id: Literal["anthropic", "openai", "ollama", "export"]
    models: list[LlmModel]
    needs_key: bool
    key_stored: bool
    pricing_url: str | None


class LlmSettings(BaseModel):
    provider: Literal["anthropic", "openai", "ollama", "export"]
    model: str | None
    ollama_url: str


class LlmStatus(BaseModel):
    """Which language model writes the journal (M2-08); keys are never returned, only whether
    one is stored in the Windows Credential Manager."""

    settings: LlmSettings
    providers: list[LlmProvider]
    prices_checked: str


class LlmSettingsUpdate(BaseModel):
    """Only the fields sent change; ``null`` resets one to its default."""

    provider: Literal["anthropic", "openai", "ollama", "export"] | None = None
    model: str | None = Field(default=None, max_length=100)
    ollama_url: str | None = Field(default=None, max_length=300)


class LlmKey(BaseModel):
    key: str = Field(min_length=1, max_length=512)


class LlmCheck(BaseModel):
    provider: str
    model: str
    detail: dict[str, Any]


class TranscriptTrack(BaseModel):
    number: int
    player: str | None
    username: str
    duration_s: float | None
    done: bool
    model: str | None
    language: str | None
    segments: int


class TranscriptSummary(BaseModel):
    model: str
    tracks: int
    segments: int
    languages: list[str]
    devices: list[str]
    warnings: list[str] = Field(description="cuda_failed: the GPU did not work, the CPU was used")
    finished_at: str


class TranscriptStatus(BaseModel):
    tracks: list[TranscriptTrack]
    summary: TranscriptSummary | None
    job: str | None = Field(
        default=None, description="The transcription of this session still running: its job id"
    )


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str
    confidence: float
    no_speech: float


class MergedLine(BaseModel):
    id: str = Field(description="Stable id in time order: L0001...")
    start: float
    end: float
    track: int
    player: str | None
    username: str
    text: str = Field(description="The text with the corrections (M2-06) applied")
    confidence: float | None
    original: str | None = Field(
        default=None, description="What Whisper wrote, when a correction changed the line"
    )


class CorrectionsApplied(BaseModel):
    replacements: int = 0
    edits: int = Field(default=0, description="Line edits applied")
    stale: list[str] = Field(
        default_factory=list, description="Edited lines whose original text changed: not applied"
    )


class DroppedSegment(BaseModel):
    track: int
    start: float
    end: float
    text: str
    reason: str = Field(description="phrase, weak_phrase, silence, loop, repeat or empty")


class MergedTranscript(BaseModel):
    """Every track of the recording in time order, without the segments Whisper invents."""

    schema_version: int
    source: dict[str, Any]
    created_at: str
    lines: list[MergedLine]
    dropped: list[DroppedSegment]
    dropped_by_reason: dict[str, int]
    corrections: CorrectionsApplied = Field(default_factory=CorrectionsApplied)


class Replacement(BaseModel):
    find: str
    replace: str
    created_at: str


class LineEdit(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: str = Field(alias="from", description="What Whisper wrote")
    text: str
    edited_at: str


class Corrections(BaseModel):
    """``corrections.json``: replacements in the order applied, then line edits by id."""

    schema_version: int
    replacements: list[Replacement]
    edits: dict[str, LineEdit]


class ReplacementCreate(BaseModel):
    find: str = Field(min_length=1, max_length=200, description="Whole word or phrase, any case")
    replace: str = Field(max_length=200)


class LineUpdate(BaseModel):
    text: str = Field(max_length=4000, description="Whisper's text, or empty, removes the edit")


class Occurrences(BaseModel):
    find: str
    count: int
    lines: list[str] = Field(description="Ids of the lines where it occurs")


class AudioUrl(BaseModel):
    url: str = Field(description="Address of the track for an audio element, Range requests")
    expires_at: str


class TimelineEvent(BaseModel):
    kind: Literal["line", "save", "dialog"]
    offset_s: float = Field(description="Seconds from the start of the recording")
    at: str = Field(description="The same moment in UTC")
    estimated: bool = Field(description="Dialogs: estimated from the game time of the save")
    source: dict[str, Any] = Field(
        description="transcript line id, snapshot id, or snapshot, dialog file and game time"
    )
    end_s: float | None = None
    player: str | None = None
    username: str | None = None
    text: str | None = None
    role: Literal["before", "after"] | None = None
    label: str | None = None
    game_time_s: int | None = None
    day: int | None = None
    speaker: str | None = None
    place: str | None = None
    rolls: list[dict[str, Any]] | None = None
    before_save_s: int | None = None


class ChronicleLog(BaseModel):
    """One sitting of the Chronicle logger (a load of the game), M3-08."""

    log: str = Field(description="The logger's folder name, yyyymmddhhmmss")
    lines: int
    first: str | None = Field(description="First event, UTC with milliseconds")
    last: str | None = Field(description="Last event, UTC with milliseconds")
    version: str | None = Field(description="Logger version")
    version_status: Literal["known", "newer", "unknown"] = Field(
        description="Whether this app knows that logger; newer: than the last it knows (M4-07)"
    )
    game: str | None = Field(default=None, description="Game version, from logger 0.4.0")
    saves: list[str] = Field(description="Times of the game's save markers")
    sha256: str | None = Field(default=None, description="Of the copy in the session")


class ChronicleSitting(ChronicleLog):
    session: str | None = Field(description="The session it was imported into")
    proposed: str | None = Field(description="The session it belongs to by time")


class ChronicleHit(BaseModel):
    at: str
    who: str
    target: str
    dmg: int = Field(description="All the damage types of the hit")
    type: str | None = Field(description="The damage type that did most")


class ChronicleMvp(BaseModel):
    who: str
    share: float = Field(
        description="Average share of the party's kills, damage and healing, 0 to 1"
    )
    kills: int
    dealt: int
    healed: int


class ChronicleMost(BaseModel):
    who: list[str] = Field(description="More than one on a tie")
    count: int


class ChronicleCombat(BaseModel):
    """A fight (M4-06)."""

    log: str
    n: int = Field(description="Line of its start in the log")
    start: str
    end: str | None = Field(description="Null when a load of the game cut it short")
    seconds: int
    undone: bool = Field(description="Fought again after a reload: not in the totals")
    rounds: int
    kills: int = Field(description="By the party")
    killers: dict[str, int]
    foes: dict[str, int] = Field(description="Name and how many")
    downed: list[str]
    died: list[str]
    dealt: dict[str, int]
    healed: dict[str, int]
    strongest: ChronicleHit | None


class ChronicleLevel(BaseModel):
    at: str
    who: str


class ChronicleApproval(BaseModel):
    at: str
    companion: str
    toward: str
    value: int | float | None


class ChronicleSummary(BaseModel):
    """The log in numbers, per party member (character name)."""

    events: int
    from_: str | None = Field(alias="from")
    to: str | None
    kills: dict[str, int]
    dealt: dict[str, int]
    healed: dict[str, int] = Field(description="Hit points given back with spells")
    taken: dict[str, int]
    friendly: dict[str, int] = Field(description="Damage to the party's own")
    misses: dict[str, int]
    downed: dict[str, int]
    died: dict[str, int]
    resurrected: dict[str, int]
    gold: dict[str, int]
    mvp: ChronicleMvp | None
    strongest: ChronicleHit | None
    most_downed: ChronicleMost | None
    combats: list[ChronicleCombat]
    levels: list[ChronicleLevel]
    approval: list[ChronicleApproval]

    model_config = ConfigDict(populate_by_name=True)


class SessionChronicle(BaseModel):
    """The Chronicle logs of a session and those in the game's folder."""

    folder: str | None = Field(description="The logger's folder; null outside Windows")
    logs: list[ChronicleLog]
    available: list[ChronicleSitting]
    summary: ChronicleSummary


class ChronicleImport(BaseModel):
    """``logs``: the sittings to import; null imports those that belong to the session by time."""

    logs: list[str] | None = None


class Timeline(BaseModel):
    """The session's transcript, saves and game dialogs in the time of the recording (M2-07)."""

    schema_version: int
    session_id: str
    recording: dict[str, Any]
    transcript: bool = Field(description="Whether the merged transcript is in it")
    anchor: dict[str, Any] | None = Field(
        description="The save the dialog times are counted back from"
    )
    created_at: str
    events: list[TimelineEvent]


class TrackTranscript(BaseModel):
    schema_version: int
    track: dict[str, Any]
    model: str
    device: str
    language: str
    duration_s: float
    created_at: str
    warnings: list[str]
    segments: list[TranscriptSegment]


DraftKind = Literal["cronaca", "racconto"]
JournalLanguage = Literal["it", "en"]


class DraftSources(BaseModel):
    """How many claims of a chronicle cite the material they come from (M2-10)."""

    claims: int
    sourced: int
    percent: float
    uncertain: int = Field(description="Claims the model marked (?)")
    unknown: int = Field(description="Cited ids the material does not have")


class StyleOptions(BaseModel):
    """The tone of the journal (M4-11); the structure and the sources are not options."""

    model_config = ConfigDict(protected_namespaces=())

    register_: Literal["ironic", "wry", "volo", "epic", "dry"] = Field(alias="register")
    voice: Literal["narrator", "witness"]
    length: Literal["short", "medium", "long"] = Field(description="Of the chapter")
    quotes: bool = Field(description="Short real quotes from the table")
    swearing: bool = Field(description="As spoken; false: none in the notes")
    callbacks: bool = Field(description="Running gags from the sessions before")
    avoid_spoilers: bool
    extra: str = Field(max_length=2000, description="The user's own instructions")


class DraftStyle(BaseModel):
    """The style that wrote a draft, as it was then."""

    id: str
    name: str | None = Field(description="null: built in, named by the interface")
    fingerprint: str = Field(description="Of the options and the texts")
    options: StyleOptions


StyleLanguage = Literal["it", "en"]
# by note, then by passage
StyleTexts = dict[Literal["cronaca", "racconto"], dict[str, str]]


class JournalStyle(DraftStyle):
    language: StyleLanguage | None = Field(description="Of the texts; null: the app's styles")
    texts: StyleTexts = Field(description="The passages in the user's words")
    builtin: bool = Field(description="Fixed: duplicate it to change it")


class JournalStyles(BaseModel):
    default: str = Field(description="The campaign's style")
    styles: list[JournalStyle]


StyleName = Field(min_length=1, max_length=60)


class StyleLibrary(BaseModel):
    styles: list[JournalStyle]
    unread: list[str] = Field(description="Campaigns whose own styles could not be read")


class StyleNew(BaseModel):
    name: str = StyleName
    source: str | None = Field(None, description="The style to copy; null: the app's default tone")
    language: StyleLanguage | None = Field(None, description="null: the interface's")


class StyleEdit(BaseModel):
    name: str = StyleName
    options: StyleOptions
    language: StyleLanguage
    texts: StyleTexts = Field(default_factory=dict)


class StyleDraft(BaseModel):
    """A style as it is in the editor, maybe not saved."""

    options: StyleOptions
    language: StyleLanguage
    style: str | None = None


class StylePassage(BaseModel):
    key: str | None = Field(description="null: locked")
    text: str = Field(description="The app's")
    options: list[str] = Field(description="The options that choose it")
    outdated: bool = Field(description="The app's has changed since the user replaced it")


class StyleDocument(BaseModel):
    cronaca: list[StylePassage]
    racconto: list[StylePassage]
    unused: list[str] = Field(description="Options that change nothing with this tone")


class StyleChoice(BaseModel):
    style: str


class Draft(BaseModel):
    kind: DraftKind
    version: int
    file: str
    created_at: str
    chars: int
    run: int
    template_version: int
    language: JournalLanguage
    provider: str
    model: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None = Field(description="Estimated from the tokens used, in US dollars")
    truncated: bool
    seconds: float | None = None
    material: str
    summaries: str | None = None
    sources: DraftSources | None = Field(None, description="Chronicles only")
    based_on: str | None = Field(None, description="The draft this version was edited from")
    section: str | None = Field(None, description="The section rewritten by the model")
    style: DraftStyle | None = Field(None, description="null: written before the styles (M4-11)")


HighlightTag = Literal["funny", "epic", "drama", "fail"]


class HighlightProposal(BaseModel):
    """A moment the model proposed with a chronicle (M4-09): not a highlight until accepted."""

    id: str
    title: str
    tag: HighlightTag
    text: str
    at: str = Field(description="UTC with milliseconds: of the first line it cites")
    refs: list[str] = Field(description="The transcript lines and facts it cites")
    draft: str | None = Field(description="The chronicle whose material the facts belong to")


class Highlight(HighlightProposal):
    """A moment the user kept."""

    origin: Literal["llm", "manual"]


class Highlights(BaseModel):
    start: str = Field(description="Of the recording, else of the session: the times' zero")
    highlights: list[Highlight] = Field(description="By time")
    proposals: list[HighlightProposal] = Field(description="Of the latest chronicle, to judge")


class HighlightNew(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    tag: HighlightTag
    text: str = Field(default="", max_length=500)
    at: str = Field(description="UTC, ISO 8601")


class HighlightEdit(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    tag: HighlightTag
    text: str = Field(default="", max_length=500)


class HighlightAccept(HighlightEdit):
    proposal: str


class HighlightDismiss(BaseModel):
    proposal: str


class SourceClaim(BaseModel):
    line: int = Field(description="1-based line of the draft")
    section: str | None
    text: str
    refs: list[str]
    unknown: list[str]
    uncertain: bool
    sourced: bool


class SourceReport(DraftSources):
    target: float = Field(description="Percent of sourced claims a chronicle should reach")
    unknown_refs: list[str]
    items: list[SourceClaim] = Field(description="Every claim, in the order of the draft")


class DraftText(BaseModel):
    file: str
    text: str


class JournalStep(BaseModel):
    step: Literal["blocco", "cronaca", "racconto", "sezione"]
    input_tokens: int
    output_tokens: int = Field(description="At most: the reply's token limit")


class JournalPlan(BaseModel):
    provider: str
    model: str | None
    language: JournalLanguage
    style: str
    kinds: list[DraftKind]
    blocks: int = Field(description="Transcript blocks summarised first; 0 when it fits")
    steps: list[JournalStep]
    input_tokens: int
    output_tokens: int
    cost_usd: float | None = Field(description="The most the run can cost; null without a price")
    needs_confirmation: bool
    prices_checked: str


class JournalStatus(BaseModel):
    language: JournalLanguage
    language_set: bool = Field(description="The campaign chose it (else the interface's)")
    drafts: list[Draft]
    has_transcript: bool
    facts: int
    previous: bool = Field(description="The chronicle of the session before is included")
    plan: JournalPlan | None = Field(
        description="Writing both notes now; null on error and with the AI features off"
    )
    plan_error: dict[str, Any] | None = None
    packages: dict[str, str | None] = Field(description="Latest prompt package folder per kind")


class JournalRequest(BaseModel):
    kinds: list[DraftKind] = ["cronaca", "racconto"]
    confirmed_cost: float | None = Field(
        default=None, description="The estimate the user accepted, needed for a paid run"
    )
    style: str | None = Field(default=None, description="null: the campaign's")


class JournalPrompt(BaseModel):
    """What writing a note would send, whole (M4-11)."""

    kind: DraftKind
    style: str
    system: str
    user: str
    input_tokens: int
    pending: list[Literal["chronicle", "summaries"]] = Field(
        description="Only written during the run: the text has a placeholder in their place"
    )


class JournalPartial(BaseModel):
    step: Literal["blocco", "cronaca", "racconto", "sezione"]
    text: str


class DraftSection(BaseModel):
    """A section of a note: from a ``##`` or ``###`` heading to the next heading or rule."""

    index: int
    title: str
    level: int
    line: int = Field(description="1-based line of the heading")
    end_line: int = Field(description="1-based last line")


class DraftEdit(BaseModel):
    text: str = Field(description="The whole edited note, in Markdown")


class SectionRequest(BaseModel):
    instruction: str | None = Field(None, description="What to change, in the user's words")
    confirmed_cost: float | None = Field(
        default=None, description="The estimate the user accepted, needed for a paid run"
    )


class JournalKind(BaseModel):
    kind: DraftKind


class JournalPackageRequest(JournalKind):
    style: str | None = Field(default=None, description="null: the campaign's")


class JournalPackage(BaseModel):
    kind: DraftKind
    folder: str
    files: list[str]
    input_tokens: int


class JournalLanguageUpdate(BaseModel):
    language: JournalLanguage | None = Field(description="null: follow the interface")


# ----------------------------------------------------------------------------- events (M3-09)


class EventActor(BaseModel):
    name: str
    template: str | None = None
    character: str | None = None
    player: str | None = None


class CampaignEvent(BaseModel):
    """One event of the campaign's index (ADR-014): ids and numbers, no sentences."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(description="Stable across rebuilds: source and hash of the reference")
    kind: str = Field(description="quest.new, quest.step, quest.done, level.up, party.join, "
                      "party.leave, approval, death, downed, resurrect, rest.long, roll, "
                      "combat, kill, crime, area, highlight")  # fmt: skip
    at: str = Field(description="UTC with milliseconds")
    at_from: str | None = Field(default=None, description="Windows only: it happened between")
    time_quality: Literal["exact", "estimated", "window"]
    game_time_s: int | None = None
    game_day: int | None = None
    session_id: str | None
    actors: list[EventActor]
    salience: int = Field(ge=1, le=3)
    undone: bool = Field(
        default=False, description="Lived, then undone by reloading an earlier save"
    )
    data: dict[str, Any]
    sources: list[dict[str, Any]]


class CampaignEvents(BaseModel):
    events: list[CampaignEvent]
    quest_titles: dict[str, str] = Field(description="Titles of the events' quests, when known")


class LoggerHealth(BaseModel):
    """Whether the logger records while the game runs (M4-04)."""

    watch: bool = Field(description="The user wants to be told")
    game_running: bool
    problem: Literal["missing", "not_started", "stopped", "outdated", "unknown"] | None
    since: str | None = Field(description="From when nothing is recorded, UTC")
    version: str | None = Field(description="Of the sitting being written")
    latest: str = Field(description="The newest logger this app knows")
    log: str | None
    bootstrap: str = Field(description="The line to type in the Script Extender console")


class LoggerSetup(BaseModel):
    """What the logger needs on this PC and what is there (M4-05)."""

    ready: bool = Field(description="Nothing keeps the logger from being started")
    game: str | None = Field(description="The game's folder")
    game_running: bool = Field(description="Nothing is written while it runs")
    extender: Literal["present", "other", "missing"] = Field(
        description="other: a DWrite.dll that is not Script Extender's"
    )
    bin: str | None = Field(description="The folder Script Extender's DWrite.dll goes in")
    script: Literal["missing", "outdated", "different", "newer", "current"] = Field(
        description="The installed Chronicle.lua against the app's; different: same version, "
        "other content"
    )
    script_folder: str | None = Field(description="Where Chronicle.lua goes")
    script_path: str | None
    script_version: str | None = Field(description="Of the installed script")
    shipped_version: str | None = Field(description="Of the app's script")
    console: Literal["on", "off", "missing", "broken"] = Field(
        description="CreateConsole in ScriptExtenderSettings.json; missing: no such file"
    )
    settings_path: str | None
    settings_error: str | None = Field(description="Why the settings file cannot be read")
    bootstrap: str = Field(description="The line to paste in the Script Extender console")
    extender_url: str = Field(description="The official download page")


class LoggerFolder(BaseModel):
    what: Literal["shipped", "script", "settings"] = Field(
        description="The app's own script, where it goes, or where the settings file is"
    )


class LoggerWritten(BaseModel):
    changed: bool = Field(description="False: it was already in place, nothing was written")
    path: str
    backup: str | None = Field(description="The file that was replaced, kept next to the new one")
    setup: LoggerSetup


class LiveCounts(BaseModel):
    combats: int
    kills: int
    downed: int
    deaths: int


class LiveView(BaseModel):
    """The sitting the game is writing now (M4-02)."""

    log: str
    version: str | None = Field(description="The logger's")
    started: str | None = Field(description="UTC with milliseconds")
    last: str | None = Field(description="Last event written")
    ended: bool = Field(description="The game was closed, or a save loaded (logger 0.3.0)")
    saving: bool = Field(description="The game is writing a save")
    saves: int
    last_save: str | None
    lines: int
    session_id: str | None = Field(description="The session that has it among its logs")
    combat: CampaignEvent | None = Field(description="The combat under way")
    counts: LiveCounts = Field(description="Of the sitting: the party's")
    events: list[CampaignEvent] = Field(description="The latest ones, newest first")
    quest_titles: dict[str, str]


class AtlasEvent(CampaignEvent):
    game_s: float | None = Field(description="Game seconds, estimated from the saves")


class AtlasSession(BaseModel):
    session_id: str
    number: int
    label: str | None
    played_on: str
    start: str = Field(description="UTC with milliseconds")
    end: str
    nominal: bool = Field(description="No times known: an evening on the day of play")
    game_from: float | None = Field(description="Game seconds at the start, estimated")
    game_to: float | None
    game_days: list[int] | None = Field(description="First and last game day of its saves")
    snapshots: list[str] = Field(description="Snapshots saved during the session")


class AtlasSnapshot(BaseModel):
    snapshot_id: str
    at: str = Field(description="Save time, UTC with milliseconds")
    game_time_s: int | None
    game_day: int | None
    game_s: float | None = Field(description="Game seconds on the timeline (non-decreasing)")
    label: str | None
    party_level: int | None
    session_id: str | None


class LaneEvent(CampaignEvent):
    """An event of the session lanes: the index's (salience 2 and 3) or a minor one (1: dialog,
    rest.short, item), never written to the index."""

    t: float = Field(description="Seconds from the start of the session")
    t_from: float | None = Field(description="Windows: the start of the window, in seconds")
    t_end: float | None = Field(description="Combats and dialogs: their end, in seconds")


class LaneTrack(BaseModel):
    number: int
    player: str | None
    username: str


class LaneRecording(BaseModel):
    offset_s: float = Field(description="Start of the recording, in seconds from the session's")
    duration_s: float
    tracks: list[LaneTrack]


class LaneLine(BaseModel):
    track: int
    t: float
    end: float
    text: str


class LaneSave(BaseModel):
    t: float
    snapshot_id: str | None = Field(description="The campaign's snapshot of this save, if any")
    label: str | None
    game_day: int | None
    undone: bool = Field(description="A save of a sitting undone by reloading an earlier save")


class SessionLanes(BaseModel):
    """One session for the session lanes (M3-13); times in seconds from its start."""

    session_id: str
    number: int
    label: str | None
    start: str = Field(description="UTC with milliseconds")
    end: str
    nominal: bool
    duration_s: float
    recording: LaneRecording | None
    speech: list[LaneLine]
    saves: list[LaneSave]
    events: list[LaneEvent]
    has_log: bool = Field(description="The session has Chronicle logs")
    quest_titles: dict[str, str]


class InstantSnapshot(BaseModel):
    snapshot_id: str
    at: str = Field(description="Save time, UTC with milliseconds")
    t: float = Field(description="Seconds from the start of the session (negative: before it)")
    label: str | None


class InstantNearest(InstantSnapshot):
    game_day: int | None
    game_time_s: int | None


class InstantLevel(BaseModel):
    name: str | None
    level: int | None


class InstantItem(BaseModel):
    name: str
    count: int


class InstantApproval(BaseModel):
    companion: str | None
    towards: str
    delta: int


class InstantChanges(BaseModel):
    """The semantic diff from the previous snapshot to the nearest, cut short."""

    summary: dict[str, int | None] = Field(description="As the semantic diff's summary")
    quests_new: list[str] = Field(description="Titles (or ids) of the new quests")
    quests_completed: list[str]
    level_ups: list[InstantLevel]
    joined: list[str | None]
    left: list[str | None]
    deaths: list[str] = Field(description="Names of the dead the save knows; see the summary")
    items: list[InstantItem] = Field(description="Items gained, the first few")
    items_more: int = Field(description="Items gained beyond those listed")
    approval: list[InstantApproval] = Field(description="Approval changes, the first few")


class InstantCitation(BaseModel):
    line: int = Field(description="1-based line of the cronaca's draft")
    section: str | None
    text: str


class InstantLine(BaseModel):
    id: str
    track: int
    player: str | None
    username: str | None
    t: float = Field(description="Seconds from the start of the session")
    end: float
    start_s: float = Field(description="Start in the track's audio, in seconds")
    text: str
    cited: list[InstantCitation] = Field(description="Claims of the latest cronaca citing it")


class Instant(BaseModel):
    """One instant of a session (M3-14): the nearest snapshot and what changed since the one
    before it, the events within five minutes, a minute of transcript either side."""

    session_id: str
    t: float
    at: str = Field(description="UTC with milliseconds")
    snapshot: InstantNearest | None = Field(description="The campaign's snapshot nearest in time")
    previous: InstantSnapshot | None = Field(description="The snapshot before the nearest")
    changes: InstantChanges | None = Field(description="Null when a state is missing")
    events: list[LaneEvent]
    speech: list[InstantLine]
    has_recording: bool
    cronaca: str | None = Field(description="The latest cronaca's draft file")
    quest_titles: dict[str, str]


class RecapSnapshot(BaseModel):
    snapshot_id: str
    save_time: str
    label: str | None
    level: str | None = Field(description="The save's area (level), as the game names it")
    game_day: int | None
    game_time_s: int | None
    has_thumbnail: bool


class RecapSession(BaseModel):
    session_id: str
    number: int
    label: str | None
    played_on: str
    snapshot_before: str | None
    snapshot_after: str | None


class RecapHighlight(BaseModel):
    id: str
    title: str
    tag: HighlightTag
    text: str


class RecapPreviously(BaseModel):
    source: Literal["cronaca", "events", "none"]
    items: list[str] = Field(description="Cronaca: the titles of its sections, in order")
    events: list[CampaignEvent] = Field(description="Without a cronaca: the key events")
    draft: str | None = Field(description="The cronaca's draft file")
    highlights: list[RecapHighlight] = Field(description="Kept by the user (M4-09)")


class Recap(BaseModel):
    """The top of the Campaign page (M3-10): the newest snapshot, the last session and what
    happened in it; no language model."""

    snapshot: RecapSnapshot | None
    session: RecapSession | None
    previously: RecapPreviously
    quest_titles: dict[str, str]


class Atlas(BaseModel):
    """The campaign timeline (M3-12): sessions, saves and events, salience 2 and 3."""

    sessions: list[AtlasSession]
    snapshots: list[AtlasSnapshot]
    events: list[AtlasEvent]
    quest_titles: dict[str, str]
    game_time: bool = Field(description="Whether any save knows its game time")

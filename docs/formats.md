# Output formats

Every JSON artefact written by the core carries `schema_version` (constants in
`src/bg3chronicles/schemas.py`). Changing a shape means bumping the version, adding a migration
and a test.

## Save extraction (`bg3chronicles.save`)

| File | Content | Shape |
|---|---|---|
| `state.json` | party, quests, flags, inventories, dialog log with rolls, `ecs` block (sheets, approval, deaths, calendar, supplies); with lookup tables also `inventory_names`, `quest_titles` | object, `schema_version` first, then the legacy keys in the legacy order |
| `state_text.json` | quest titles and step texts, item names (game text, local only) | `{"schema_version": 2, "quests": {<quest id>: {...}}, "items": {<item id>: <name>}}` |
| `dialogs_text.json` | last dialogs with every line and who chose it (game text, local only) | `{"schema_version": 1, "dialogs": [...]}` |
| `characters.json` | the campaign's characters from the ECS block (M1-15): template GUID, name, `internal`, `kind`, level, classes | `{"schema_version": 1, "characters": [...]}` |
| `portraits.json` + `portraits/<template>.webp` | character portraits from the ECS block (M1-28): template GUID, name, `internal`, `file` (relative path of the image) | `{"schema_version": 1, "portraits": [...]}` |

Formatting: UTF-8, `indent=1`, `ensure_ascii=False`, LF, no trailing newline (as the legacy tool).
The two text files were a bare object and a bare list in the legacy tool: the envelope is the
only structural change (ADR-011).

`legacy_diff()` reproduces the legacy `diff.json` (`--prev`), plus `schema_version`.

`inventory_names` in `state.json` keeps the legacy shape: each owner's names are sorted on their
own, so they are **not** aligned with `inventory`. Use `items` of `state_text.json` to name an
item id.

`characters.json` lists the player avatars, the party and every entity with a custom display
name (the players' characters, origin companions, hirelings such as a mercenary named at
Withers). `kind` is a proposal: `player` for avatars, `companion` for entities with approval
ratings, `hireling` for the rest; the campaign configuration can change it. It is a separate file
so that `state.json` keeps the legacy shape. Snapshots made before it existed have no
`characters.json`: the API reads the roster again from the snapshot's copy of the save.

The portraits are the WebP images (300x300 in game 4.1) the game keeps in the ECS component
`game.icon.v0.CharacterCreationCustomIconComponent`, one per entity: the player characters and
the companions recruited so far, as the game last rendered them (they change when the
appearance does). Rows without an image or with data that is not WebP are skipped; when no
portrait is left neither `portraits.json` nor `portraits/` is written, and a failure there never
fails the extraction. They are images of the user's characters, not game files, but they stay in
the campaign folder like the other outputs. Snapshots made before M1-28 get them when
regenerated.

### Migrations (`bg3chronicles.migrations`)

Readers upgrade a file right after loading it; files on disk are never rewritten.

| File | From | To | Change |
| --- | --- | --- | --- |
| `state_text.json` | 1 | 2 | adds `items` (id -> name); empty for version 1, whose names cannot be recovered: import the save again to get them |

## Lookup tables (`bg3chronicles.lookup`)

One JSON per table, compact separators, same content as the legacy `build_lookup.py`.
`schema_version` lives in `_meta.json` (with build time and source sizes), not in the tables,
which are plain id → record maps.

### Cache (`bg3chronicles.lookup.cache`, ADR-005)

`%LOCALAPPDATA%\BG3Chronicles\lookup\<game version>\<language>\` holds the tables and
`_cache.json`, written last:

```json
{"schema_version": 1, "game_version": "4.1.1.7631656", "language": "English", "built_at": "..."}
```

A folder without `_cache.json` is never used. Builds run in `.building-*` next to it and are
renamed when complete; `status()` says `ready`, `outdated` (tables only for another game version)
or `missing`. Languages are the `Data\Localization\*.pak` files that contain a `.loca`.

## Snapshots (`bg3chronicles.snapshots`, ADR-006)

```
<campaign>/snapshots/<snapshot id>/meta.json
<campaign>/snapshots/<snapshot id>/save/<save>.lsv      # copy, hashed while copying
<campaign>/snapshots/<snapshot id>/thumbnail.webp
<campaign>/snapshots/<snapshot id>/state.json (+ state_text.json, dialogs_text.json, characters.json)
<campaign>/snapshots/<snapshot id>/portraits.json, portraits/<template>.webp
<campaign>/index.json
```

Snapshot id: save time in UTC, `YYYY-MM-DDTHH-MM`, then `_<label slug>` and `-2`, `-3`... if taken.

`meta.json` (schema 1): `schema_version`, `snapshot_id`, `created_at`, `save_time` (ISO 8601 UTC,
from `meta.lsf` `SaveTime`), `game_version`, `lsv_sha256`, `session_label`, `campaign_id` (the
contract in the architecture note), plus `save_name`, `lsv_file`, `honour`, `party_level`,
`leader`, `run_id`, `load_id`, `origin`, `game_time_s`, `game_day` and `extraction`
(`{"status": "done" | "failed" | "skipped", "texts": bool, "lookup": bool, "error"?: str}`).

**Origin and game clock (M3-01).** `origin` says how the snapshot came in: `import` (a save
chosen in the app), `zip` (a zip of the save folder), `capture` and `capture_log` (taken by the
app or with the Chronicle log, M3-03 and M3-08); null for snapshots imported before M3-01, which
count as `import`. `game_time_s` and `game_day` are copied from `state.json` at import and on
every regeneration, so the index can show the game clock without reading each `state.json`;
snapshots imported before are filled in when the campaign opens
(`SnapshotStore.backfill_game_clock`, null when there is no readable `state.json`).

**Playthrough (M2-16).** `run_id` is `GameSessionID` of the `MetaData` node in the save's
`meta.lsf`, in lower case: the same in every save of one playthrough (the Honour Mode folder
`<GameSessionID>__HonourMode` is named after it) and different in a new one. `load_id` is
`GameID`, which changes on every load, so at most it names a sitting. `leader` is `LeaderName`.
All three are null when the save has no such field. They are optional, so `meta.json` stays at
schema 1: snapshots imported before M2-16 get them from their copy of the save when the
campaign opens (`SnapshotStore.backfill_save_ids`, which reads only `meta.lsf` and records null
when the copy is missing, so each snapshot is read once) and again on every regeneration.
`meta.lsf` `TimeStamp` equals `state.json` `game_time_s` (`CurrentGameTime`) in the snapshots
checked (144241 and 151469 s); `game_time_s` stays the source of the play time.

`same_run(before, after)` decides whether an earlier snapshot can be from the same playthrough
as a later one: when both have a `run_id`, they must be equal; otherwise the rule before M2-16
holds (same Honour Mode setting, no less play time). The Markdown export compares a snapshot
with the latest earlier one not known to be of another playthrough, and the session proposal
(below) leaves out snapshots of another playthrough than the campaign's.

`index.json` (schema 3): `{"schema_version": 3, "snapshots": [...]}`, one entry per snapshot with
`snapshot_id`, `save_time`, `session_label`, `save_name`, `game_version`, `lsv_sha256`, `honour`,
`party_level`, `run_id`, `load_id`, `game_time_s`, `game_day`, `origin`, sorted by save time.
Schema 2 added `run_id` (M2-16), schema 3 the last four (M3-01); an index of another schema is
rebuilt when the campaign opens. It is derived from the `meta.json` files alone, so deleting
it and reopening the campaign rebuilds the same bytes. A save whose hash is already in the store
is not imported again (`ImportResult.status == "duplicate"`).

**Delete (M1-26).** `SnapshotStore.delete` moves the snapshot folder to the recycle bin
(`send2trash`), or deletes it when that fails, then rewrites `index.json`; the save in the game
folder is never touched, so it can be imported again. `DELETE /api/campaigns/{c}/snapshots/{id}` returns
`{"snapshot_id", "trashed"}`.

**Regenerate (M1-27).** `SnapshotStore.regenerate` hashes the snapshot's copy of the save
(`snapshot_copy_missing`, `snapshot_copy_changed` if it no longer matches `lsv_sha256`), extracts
it in `snapshots/.regenerating-*` with the current parser, game texts and lookup tables, and only
on success replaces the outputs (removing those the new extraction does not write) and the
`extraction` field of `meta.json`; nothing else in `meta.json` changes. A failed extraction
(`extraction_failed`) keeps the old outputs. It is the only way to refresh an Honour Mode
snapshot, whose save the game has already overwritten. Outputs written by an older version (for
example `state_text.json` schema 1) come out at the current schema.
`POST /api/campaigns/{c}/snapshots/{id}/regenerate` and `POST /api/campaigns/{c}/snapshots/regenerate` (all; result
`{"regenerated", "failed": [{"snapshot_id", "code"}]}`) run as jobs. `POST /api/campaigns/{c}/snapshots/import`
with `"regenerate": true` regenerates the existing snapshot when the save's hash is already in the
store (status `regenerated`) and imports normally otherwise.

The result of an import job (`/api/campaigns/{c}/snapshots/import`, `/api/campaigns/{c}/snapshots/import-zip`) is
`{"status", "snapshot_id", "other_run"}`: `other_run` is `{"leader", "save_time"}` when the save
is of another playthrough than the campaign's (below), else null. It is a warning: the save is
imported all the same. `GET /api/campaigns/{c}/saves` marks each save with `run_id` and `other_run`; the CLI's
`saves` shows "other playthrough" in the mode column and `snapshot import` prints the warning.


## Sessions (`bg3chronicles.sessions`, M2-01)

A play session is an evening of play: an interval of real time, with the snapshots saved
before, during and after it, the recording, its transcript and the journal drafts. One folder per
session under the campaign folder:

```
sessions/<session id>/session.json     # e.g. sessions/2026-12-03_s04/
sessions/<session id>/session.v1.json  # the file as it was before schema 2, kept by the migration
sessions/index.json                    # derived from the session.json files and the snapshots
sessions/dismissed.json                # the evenings not to propose (M3-17)
```

**Time model (M3-01, ADR-014).** A snapshot is a point in time (its `save_time`), a session an
interval (`bg3chronicles.sessions.intervals`). The interval has a `precision`:

- `exact`: from the recording's `start_time` to the end of its longest track, and from the
  first to the last event of the Chronicle logs (M3-08), whichever starts first and ends last,
  stretched to the last save of the same evening (saves less than 3 hours apart) but never past
  the start of the next session; sources `recording` and `log`;
- `saves`: no recording; the first and last save of the `played_on` evening, leaving out saves
  inside another session's recording or hand-set interval; source `saves`;
- `day`: neither; `start` and `end` are null.

An interval set by hand (`PATCH` with `interval`) keeps its times and has the source `manual`;
it may not overlap another session (`session_overlap`) and must end after it starts
(`session_bad_interval`). Among the snapshots of the campaign's playthrough, **inside** are those
with `start <= save_time <= end + 15 min` (the save on quitting the game) and before the next
session's start; **after** is the last inside and **before** the last saved before `start`
(before the "after" chosen by hand, when there is one, and with precision `day`). Either can be
chosen by hand: an **override** wins over the derived value, an override equal to the derived
value is not stored, and null goes back to the derived one. A new session gets the proposal's
snapshots (below) as overrides only when its precision is `day`.

**Evenings without a session** (`bg3chronicles.sessions.evenings`, M3-04). Snapshots of the
campaign's playthrough with the same `load_id` form a sitting, however long the pauses inside;
each Chronicle log folder is one too, and joins the sitting of a `load_id` when one of its
`Save` markers falls within 2 minutes of one of its snapshots' `SaveTime`. Only what no session
holds counts: snapshots that are not `snapshots_inside` or "after" of a session (a session's
"before" belongs to the evening before) and logs neither imported nor owned by a session by
time. Sittings less than 3 hours apart make an evening, and each evening is a proposal:
`key` (the start in UTC, `YYYYMMDDTHHMMSS`, a dash and the first 6 hex digits of the SHA-256 of
the evening's end, snapshots and logs, so the key changes when a save or a log joins the
evening), `start`, `end`, `played_on`, `snapshots`, `logs`
and `number` (the next free one, the same for all). Accepting one creates the session and
imports its logs; when the derived interval would not hold the evening (two evenings on one
day), the interval is set by hand to the evening's. **Merge** moves another session's logs into
this one, sets the interval to span both when needed and sends the other to the recycle bin;
the other must have no recording, transcript or drafts. **Split** at a time inside the
interval: the later sessions move up by one number, a new session with the next number gets
the logs that start after the time, and both intervals are set by hand; a recording that goes
past the time or a log that spans it refuses the split.

**Dismissed evenings** (M3-17). An evening that should not become a session (a lone save, a test
log) can be dismissed: its key is written to `sessions/dismissed.json` and the evening is no
longer proposed; restoring removes the key. Since the key holds the evening's content, an evening
that gains a save or a log has a new key and is proposed again; a key that no longer matches an
evening stays in the file and does nothing. An unreadable file, or one of another
`schema_version`, dismisses nothing. Nothing but this file is written:

```json
{
 "schema_version": 1,
 "dismissed": [
  {"key": "20261125T235700-3fa2c1", "played_on": "2026-11-25",
   "start": "2026-11-25T23:57:00.000Z", "end": "2026-11-25T23:57:00.000Z",
   "dismissed_at": "2026-12-15T10:12:00Z"}
 ]
}
```

| Field | Meaning |
| --- | --- |
| `schema_version` | `SESSION_DISMISSED_SCHEMA_VERSION`, 1 |
| `dismissed` | one entry per dismissed key, sorted by key |
| `key` | the evening's key as proposed; the only field read |
| `played_on`, `start`, `end` | the evening when it was dismissed, for whoever reads the file |
| `dismissed_at` | when, in UTC |

`session.json` (`SESSION_SCHEMA_VERSION` 2):

| Key | Meaning |
|---|---|
| `schema_version`, `session_id` | the id is `<played_on>_s<number>` (two digits), with `-2`, `-3`... if taken; it stays when the number or the day change |
| `number` | from 1, unique in the campaign |
| `label` | optional title, at most 80 characters |
| `played_on` | day of play, `YYYY-MM-DD`; proposed from the "after" save, where a save made before 06:00 counts for the evening before |
| `created_at` | UTC, to the second |
| `interval` | `{start, end, precision, sources}`, times in UTC with milliseconds: set by hand, or the derived one as last computed (a cache) |
| `overrides` | `{snapshot_before, snapshot_after}`: snapshot ids chosen by hand, or null for the derived ones; "before" must not be saved after "after" |
| `logs` | the Chronicle logs of the session (M3-08); empty until then |
| `recording` | null, or the summary of the recording: `sha256` of the zip, `start_time`, `tracks`, `assigned` (tracks with a player), `duration_s` (longest track) |
| `transcript` | null, or once every track is transcribed: `model`, `tracks`, `segments`, `languages`, `devices`, `warnings` (`cuda_failed`: the GPU did not work and the CPU was used), `finished_at` |
| `drafts` | empty until M2-09 |

A new session is proposed with the latest snapshot of the campaign's playthrough as "after"
(snapshots whose `run_id` differs from the campaign's are left out, M2-16; when none is left,
all count). "Before" is the last session's "after" when it is an earlier snapshot of the same
playthrough, else the snapshot just before "after" when it can be from the same playthrough
(`same_run`, as the export). Then the next number (for the first session, the trailing number of the
latest snapshot's label) and the day of the "after" save. A session points to snapshots and never
copies them: deleting a snapshot chosen by hand leaves its id in the overrides, and the API and the
CLI report it in `missing`. Deleting a session sends its folder to the recycle bin and keeps the
snapshots.

**Migration from schema 1.** When the campaign opens, every `session.json` of schema 1 is copied
to `session.v1.json` and rewritten at schema 2: `snapshot_before` and `snapshot_after` leave the
file, and each one that differs from the derived value becomes an override, so every session
keeps the snapshots it had. A snapshot left empty in schema 1 takes the derived one.

`sessions/index.json` (`SESSION_INDEX_SCHEMA_VERSION` 2) holds `number`, `label`, `played_on`,
`overrides`, `recording`, `transcript` and `drafts` of each session plus the derived values:
`interval`, `snapshots_inside`, `derived` (`snapshot_before` and `snapshot_after` from the rules)
and `snapshot_before`/`snapshot_after` in effect (the override, else the derived one), ordered by
number. Its `key` is a hash of the snapshots' ids, save times and playthroughs, the campaign's
playthrough and the `session.json` modification times: when it no longer matches, the index is
rebuilt. API: `GET/POST /api/campaigns/{c}/sessions`, `GET /api/campaigns/{c}/sessions/proposals`,
`POST /api/campaigns/{c}/sessions/proposals/{key}` (`{number}` or null), `POST /api/campaigns/{c}/sessions/{id}/merge`
(`{other}`), `POST /api/campaigns/{c}/sessions/{id}/split` (`{at}`, 201 with the new session),
`GET/PATCH/DELETE /api/campaigns/{c}/sessions/{id}`; each session in a response carries the derived values,
`overrides`, `stages` (`snapshots`, `recording`, `transcript`, `drafts`: done or not) and
`missing`. `PATCH` takes `snapshot_before`/`snapshot_after` as overrides and `interval` as
`{start, end}` or null. CLI: `bg3c session list|new|show|delete|proposals|merge|split`;
`show` prints when the session was played, `split` reads a time without offset as local.

### Recording (`bg3chronicles.sessions.recording`, M2-02)

The Craig recording of the voice call: the zip from Craig's download page (any format Craig
offers: AAC, FLAC, Ogg/Opus, WAV), with `info.txt` and one numbered file per speaker. Only
`info.txt` and the tracks are copied, never Craig's `raw.dat` nor the zip itself; the zip given
is only read.

```
sessions/<session id>/recording/recording.json
sessions/<session id>/recording/info.txt
sessions/<session id>/recording/tracks/1-nabarb.aac   # names as in the zip
sessions/<session id>/recording/playback/1-nabarb.m4a # ADTS tracks rewritten for the player (M2-06)
```

`recording.json` (`RECORDING_SCHEMA_VERSION` 1):

| Key | Meaning |
|---|---|
| `source` | `file` (name of the zip), `sha256`, `size`: the same zip cannot be the recording of two sessions |
| `imported_at` | UTC, to the second |
| `recording_id`, `guild`, `channel`, `requester` | from `info.txt`, names without the Discord ids |
| `start_time` | start of every track (Craig pads the silence before someone joins), ISO 8601 UTC to the millisecond |
| `tracks` | `number`, `file` (under `recording/`), `username` (as in `info.txt`, e.g. `nabarb#0`), `discord_id`, `format`, `size`, `duration_s` (from the container, without decoding; null when unknown), `player` (nickname from `campaign.toml` or null) |

A track gets its player from the Discord names in `campaign.toml` (compared without `@`, the
`#0` discriminator and case), or, for a player with no Discord name, from the nickname. The
import works in a hidden folder and swaps it in only when complete; replacing a recording
replaces the whole folder. API: `POST /api/campaigns/{c}/sessions/{id}/recording` (the zip as the body,
`?replace=true` to replace; a job whose result is `recording.json`), `GET` and `PATCH` (players
by track number; `remember` saves each assigned track's Discord name in `campaign.toml`). CLI:
`bg3c session recording <id> <zip> [--replace]` and `bg3c session assign <id> 2=Cala
[--remember]`. In the GUI, a Craig zip dropped on the window goes into the session open on
screen, or into a new one.

### Transcript (`bg3chronicles.sessions.transcript`, M2-03, ADR-012)

Each track of the recording, transcribed on this PC by faster-whisper:

```
sessions/<session id>/transcript/1-nabarb.json   # named after the track file, not the player
sessions/<session id>/transcript/1-nabarb.srt
sessions/<session id>/transcript/transcript.json  # every track merged (M2-05)
sessions/<session id>/transcript/merged.txt
sessions/<session id>/transcript/corrections.json # replacements and line edits (M2-06)
```

The track JSON (`TRACK_TRANSCRIPT_SCHEMA_VERSION` 1):

| Key | Meaning |
|---|---|
| `track` | `number`, `file`, `username`, `player` at transcription time (`recording.json` stays the reference for players) |
| `source.recording_sha256` | the recording it was made from: a new recording makes it stale |
| `model`, `device`, `compute` | e.g. `large-v3-turbo`, `cuda`, `float16` (`cpu`: `int8`) |
| `language`, `initial_prompt` | language given or detected; the sentence with the glossary names passed to Whisper (below) |
| `duration_s`, `created_at`, `warnings` | |
| `segments` | `start`, `end` (seconds from the start of the track, so from the recording's `start_time`), `text`, `confidence` (exp of the mean log-probability), `no_speech` |

Settings: beam 5, Silero VAD (minimum silence 500 ms), no conditioning on the previous text,
word timestamps: a Whisper segment is split where two words are more than 3 s apart
(`SPLIT_GAP`), since without it one segment can cover minutes of a track.
A track already transcribed from the same recording with the same model is kept, so a stopped
job continues; `redo` transcribes everything again. Models (`large-v3-turbo`, `large-v3` GPU
only, `small`) are downloaded from Hugging Face at a pinned revision into
`%LOCALAPPDATA%\BG3Chronicles\models\<name>\`; on an NVIDIA GPU the two cuBLAS DLLs of the
`nvidia-cublas-cu12` wheel (pinned version and SHA-256) go into `%LOCALAPPDATA%\BG3Chronicles\cuda\`.
Downloads resume after an interruption and are checked by SHA-256. Global settings in
The engine (faster-whisper and the packages it needs, M2-17, ADR-013) is not in the app package:
turning transcription on downloads its wheels for CPython 3.12 on 64-bit Windows, pinned in
`bg3chronicles/transcribe/engine_lock.py` (generated from `uv.lock` by
`scripts/gen_engine_lock.py`), and unpacks them into
`%LOCALAPPDATA%\BG3Chronicles\engine\<VERSION>\` with a `_complete.json` marker; the folder is
appended to `sys.path`. At start the app deletes engine folders of other versions. Removing
transcription deletes `engine`, `models` and `cuda`; folders in use are listed in
`%LOCALAPPDATA%\BG3Chronicles\_remove.json` and deleted at the next start.

`config.toml`: `transcription_model`, `transcription_device` (`auto`, `cuda`, `cpu`),
`audio_language`. API: `GET /api/transcription`, `PUT /api/transcription/settings`,
`POST /api/transcription/models/{name}`, `POST /api/transcription/engine` (job `engine`: engine,
cuBLAS on a GPU, model), `DELETE /api/transcription/engine`, `GET/POST /api/campaigns/{c}/sessions/{id}/transcript`
(409 `engine_missing` without the engine),
`GET /api/campaigns/{c}/sessions/{id}/transcript/{number}`; one transcription or download at a time (409
`transcription_running`). CLI: `bg3c session transcribe <id> [--model --device --language --redo]`,
`bg3c engine status|install [--engine-only]|remove`.

#### Glossary and prompt (M2-05)

`bg3chronicles.campaign.glossary` lists the names Whisper should spell right, in this order:
players, characters (`campaign.toml`), the user's `glossary`, then the speakers (`npc`) and
places of the dialogs in the session's snapshot (after, else before, else the latest), most
recent first, at most 40. Duplicates are dropped case-insensitively, names with an undecoded
character (U+FFFD) are skipped, and `glossary_exclude` keeps a name listed but out of the
prompt. The names that fit in 600 characters go into a sentence in the audio language
(`transcribe_prompt_frame`: "Una partita a Baldur's Gate 3 tra amici, con …"): a bare list makes
Whisper write Title Case and run-on lines.

#### Merged transcript (M2-05)

Once every track is transcribed, `transcript.json` (`TRANSCRIPT_SCHEMA_VERSION` 1) puts all
segments in one conversation, rewritten after each transcription and each change of players:

| Key | Meaning |
|---|---|
| `source` | `recording_sha256` as in the track files (a new recording makes it stale), `models` used |
| `lines` | `id` (`L0001`…), `start`, `end` (seconds from the recording's start), `track`, `player` (from `recording.json`, null when unassigned), `username`, `text` (corrections applied), `confidence`; `original`, Whisper's text, only on lines a correction changed |
| `dropped` | segments left out, with `track`, `start`, `end`, `text` and `reason` |
| `dropped_by_reason` | count per reason |
| `corrections` | what `corrections.json` changed: `replacements` and `edits` applied, `stale` (ids of edits not applied, see below); absent in files written before M2-06 |

Lines are sorted by start, then track. `bg3chronicles.transcribe.hallucinations` leaves out the
text Whisper invents over silence; the track files keep everything. Reasons, in order:
`empty`; `phrase` (a subtitle credit or video goodbye, or text starting with one);
`weak_phrase` (a short goodbye such as "Grazie a tutti" with `no_speech` ≥ 0.3); `silence`
(`no_speech` ≥ 0.6 and confidence < 0.4); `loop` (≥ 8 words, fewer than 30% distinct);
`repeat` (≥ 3 words, the same text as the previous kept line of the track, less than 30 s
later). `merged.txt` has one line per entry: `[h:mm:ss] Player: text` (the Discord name when unassigned). API:
`GET /api/campaigns/{c}/sessions/{id}/transcript/merged` (404 `merged_missing` until every track is done);
CLI: `bg3c session transcript <id>`.

#### Corrections (`bg3chronicles.sessions.corrections`, M2-06)

`corrections.json` (`CORRECTIONS_SCHEMA_VERSION` 1) keeps the corrections apart from what Whisper
wrote; they are applied each time the tracks are merged, so `transcript.json`, `merged.txt`, the
timeline, the journal's material and the exports read the corrected text, and removing a
correction gives back the original.

| Key | Meaning |
|---|---|
| `replacements` | in the order applied: `find`, `replace`, `created_at`. `find` matches as a whole word or phrase (no letter or digit just before or after), case ignored, any run of spaces between its words; `replace` is literal. At most 200 characters each |
| `edits` | by line id: `from` (Whisper's text of the line), `text`, `edited_at`. Applied after the replacements, only while the line's text is still `from`: after a new transcription an edit of a line that changed is kept but not applied (`stale` in `transcript.json`). Setting a line back to Whisper's text, or to what the replacements alone give, removes its edit |

API: `GET /api/campaigns/{c}/sessions/{id}/transcript/corrections`;
`GET …/transcript/occurrences?find=` (`count` and line ids, on the text as it reads now: the
preview of a replacement); `POST …/transcript/replacements` `{find, replace}`;
`DELETE …/transcript/replacements/{index}`; `PUT …/transcript/lines/{line_id}` `{text}`. Each
change returns the transcript merged again. Errors: 404 `merged_missing`, `line_not_found`,
`correction_not_found`; 422 `correction_empty`, `correction_too_long`. CLI:
`bg3c session replace <id> <find> <new> [--preview]`, `bg3c session line <id> <line> <text>`.

**Audio for the player.** `GET /api/campaigns/{c}/sessions/{id}/recording/{n}/audio` returns `url` and
`expires_at`: an address under `/media/…` signed with an HMAC of the session token, valid for one
track and 12 hours, because an `<audio>` element cannot send the token header; the address itself
carries no token. It answers Range requests. An ADTS `.aac` track is served as an MP4 copy made
once in `recording/playback/` by `bg3chronicles.audio.mp4` (the same AAC frames, not re-encoded,
with a sample table): a browser seeks a raw ADTS stream by guessing its bitrate, and Craig's
mostly silent tracks are far from an even bitrate (Chromium read a 2 h 46 min track as 4 h 42
min and seeked minutes off). Other formats are served as they are.

### Chronicle logs (`bg3chronicles.sessions.chronicle`, M3-08)

The BG3Chronicle Script Extender mod (`legacy/BG3Chronicle/Chronicle.lua`) logs the game while
playing. It runs in the host's game only and writes one folder per **sitting** (a load of the
game; an evening often has several):

```
%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Script Extender\chronicle\<yyyymmddhhmmss>\part-NNNN.jsonl
```

**Log format, logger 0.2.0.** One JSON object per line, flushed every 25 lines, every 20 seconds
and on every change of the game's state (a save writes its block). Common fields: `k` (kind),
`t` (Unix seconds), `clock` (UTC, `2026-12-10 21:08:35.7000698`), `ms` (monotonic milliseconds of
the game process), `n` (line number from 0 in the sitting). Characters are `{id, name, party}`:
`id` is the game's GUID, which for origin characters and companions is their template and for
custom characters is not. Kinds: `session_start` (`version`, `session`), `combat_start`,
`combat_end`, `round`, `enter_combat`, `turn`, `turn_end`, `hit` (`by`, `target`, `via`, `dmg`,
`type`, `cause`, `hp`), `miss`, `kill`, `downed`, `dying`, `died`, `resurrected`, `spell`,
`cast`, `reaction`, `status`, `roll`, `dialog_start`, `dialog_end`, `approval` (`companion`,
`toward`, `value`), `level_up`, `long_rest`, `short_rest`, `joined_party`, `left_party`, `gold`
(`delta`), `item`, `quest` (`quest`, `step`), `level`, `crime` (`victim`, `criminals`),
`game_state` (`from`, `to`: `Running -> Save` is a save, ADR-014), `error`.

**Logger 0.3.0 (M3-16)** adds, to the lines above:

- `game_clock` (`engine`, `ticks`, `state`): the engine clock, at the first tick and then every
  5 minutes. `engine` is `Ext.Events.Tick`'s time in seconds (3 decimals), `ticks` its tick count,
  `state` the last game state seen. Both start again with every Lua state (every load).
- `engine` and `ticks` on every `game_state` line, so each save marker carries the engine clock.
- `shutdown` (`state`, `engine`, `ticks`): the Lua state ends, written at once. That is quitting
  the game, going back to the menu or loading a save; a load starts a new sitting, so the last
  `shutdown` of an evening is the exit from the game.
- In quiet stretches the buffer reaches the disk within 20 seconds even when no new line comes.

The save's game time (`CurrentGameTime` in the journal, `game_time_s` in a snapshot) is not
reachable from Lua: neither the Script Extender nor Osiris exposes it. `engine` is logged so that
the app can line it up with the game time of the saves (the first `game_state` to `Save` after a
load gives the offset); how closely it follows the game time is checked on the first evening
played with 0.3.0.

**Logger 0.4.0 (M4-07)** changes:

- `session_start` gains `game`, the game's version as `Ext.Utils.GameVersion()` gives it (a string
  whose format the Script Extender does not document), and `se`, the Script Extender's API version
  (`Ext.Utils.Version()`, an integer). Either is absent when the Script Extender returns nothing.
- `roll` (`event`, `who`, `subject`, `result`, `criticality`) is written at last: 0.1.0 to 0.3.0
  listened to `RollResult` with 4 parameters while the game has 6, so no log of theirs has a
  `roll`. `criticality` is the number of the game's `CRITICALITYTYPE`. Not played yet with 0.4.0.
- `hp` (`who`, `hp`, `percent`): a party member's hit points at every change, from the game's
  `HitpointsChanged`. How much a spell healed is no longer an estimate. Not played yet.
- `downed` is gone: the game has no `Downed` event and no logger ever wrote one.

**Downs (M4-06).** A character dropping to 0 hit points is a `status` line with `DOWNED`, in every
version of the logger: the game applies it once each time. `dying` (party only) is something else:
in the real logs it comes 2 or 3 seconds before `died`, when a character is about to die, and never
when someone goes down and gets up again.

**Versions.** The app knows the versions in `chronicle.KNOWN_VERSIONS` (0.1.0, the first test, has
the format of 0.2.0). A log from another one is imported all the same, and the session page and
`bg3c session chronicle` say so: `version_status` in the API is `known`, `newer` (than the last
one known: update the app) or `unknown`. It is worked out when asked, not stored.

**Osiris signatures (`bg3chronicles.signatures`, M4-07).** The logger registers its listeners by
event name and number of parameters. If a game patch removes an event or changes its parameters,
the listener never fires and the log silently loses those lines. Every save holds the game's
compiled story, `StorySave.bin`, and `formats.osiris` reads the function table at its start: name,
kind and parameter types of every event, query, call, database and procedure (the layout is in
that module; format 1.15). `check_save(save, script)` compares it with the `on("Event", n, …)` of a
`Chronicle.lua` and gives for each listener `ok`, `arity` or `missing`, the signatures the game
has, and the kinds of line that get lost. A table that cannot be read is an error, never "all
missing".

How far it can be trusted, on 25 real saves of 4 game builds (4.1.1.6995620 to 4.1.1.7854485):
each declares the same 320 events, 46 of them used by no rule of the story, so the table lists
what the game offers and not only what the story uses. The two listeners it reports for logger
0.3.0 (`Downed/1`, `RollResult/4`) are the two whose lines are in none of the six real logs. It
does not check what a parameter means, only how many there are.

CLI: `bg3c logger check-signatures SAVE [--script PATH]`; the script is the given one, else the
one in the game's Script Extender folder, else the list this app was built with. Exit status 1
when something does not fit.

**After a game patch:**

1. Update the Script Extender, start the game, load the campaign and save once: the check needs a
   save written by the patched game.
2. `bg3c logger check-signatures <save>`. The game version it prints must be the new one.
3. Everything fits: play. In the Script Extender console look for `[Chronicle] cannot listen to`.
4. An event has other parameters: change `on("Event", n, …)` and its function in `Chronicle.lua`
   (both copies), checking the new types. An event is missing: look for its replacement, or remove
   the listener.
5. Raise `C.version`, add the version to `KNOWN_VERSIONS`, update `signatures.LISTENERS` and the
   synthetic log in `tests/unit/test_logger_versions.py`; the tests fail until they agree.
6. "The story cannot be read": the save format changed, start from `formats.osiris`.
7. After the first evening, run the private tests with the new log and save in
   `BG3C_PRIVATE_FIXTURES`: they check every line's kind and fields.

**Import.** The app only reads those folders. A sitting goes to the session whose interval is
nearest, within 3 hours, else to the session played on its day of play; one already in a session
is not proposed again. Its lines are copied, sorted by `n`, without broken lines and without
doubles (the same `n` twice), to `sessions/<session id>/chronicle/<sitting>.jsonl`, and
`session.json` lists it in `logs`:

| Key | Meaning |
|---|---|
| `log` | the folder's name |
| `lines` | lines copied |
| `first`, `last` | first and last event, UTC with milliseconds (from `clock`, else `t`) |
| `version` | the logger's, from `session_start` |
| `game` | the game's version, from `session_start` (logger 0.4.0); null or absent before |
| `saves` | the times of its `Running -> Save` markers |
| `sha256` | of the copy |

The logs join the recording in the session's interval: `start` is the earliest of the recording's
start and the first event, `end` the latest of the recording's end and the last event (then the
saves of the same evening, ADR-014); `sources` gains `log`.

**Normalized events**, `events/<session id>/chronicle.jsonl` (`CHRONICLE_SCHEMA_VERSION` 1),
derived from the copies and `campaign.toml`, rebuilt after every import or removal and when
missing or of another schema. A header line `{"schema_version", "session_id", "logs"}`, then one
event per line sorted by time: `at` (UTC with milliseconds), `log`, `n`, `kind` (the logger's
`k`) and `data` (the other fields but `t`, `clock`, `ms`). Every character in `data` (`who`,
`by`, `target`, `via`, `companion`, `toward`, `victim`, `criminals`) gains `template`,
`character` and `player` when `campaign.toml` knows it: by template GUID, else by its unique
name.

**The session in numbers (`sessions/combats.py`, M4-06)**, computed from the normalized events and
never stored. Per party member: `kills`, damage `dealt` to others and `taken`, `friendly` (damage to
the party's own), `misses`, `downed`, `died`, `resurrected`, `gold`. Then:

- `healed`: hit points given back by a party member's healing spell to the party, themselves
  included. The logger has no line for healing: it is how much the hit points rose after the spell.
  Up to 0.3.0 they are read only on turns and hits, so a heal undone before the next reading is
  missed or counted for less, and a potion drunk meanwhile can count as the spell's; from 0.4.0 it
  is the `hp` line within 8 seconds of the spell. Potions, rests and Help are nobody's healing.
- `mvp`: the highest average of three shares, of the party's kills, damage and healing (`share`,
  0 to 1). Kills and damage weigh 1; healing weighs as much as the part of the damage taken that it
  gave back, at most 1: a lone healing word does not outweigh a fight.
- `strongest`: the strongest hit on someone outside the party. A hit is all the lines with the same
  `action`, characters and instant (100 ms), one per damage type; `type` is the one that did most.
- `most_downed`: who went down most, several on a tie.
- `combats`: one per `combat_start`, with times, `seconds`, `rounds`, `foes` (name and how many;
  only who takes turns or dies: weapons on the ground and barrels enter fights too),
  `killers`, `downed`, `died`, `dealt`, `healed` and `strongest`. Fights can overlap when the party splits:
  hits and kills do not name theirs, so a line goes to the open fight its characters entered
  (`enter_combat`), else to the latest one opened. `end` is null when a load cut the fight short.
- `levels` (a respec counts each level again; the game's level-ups of other characters are left
  out) and `approval` changes.

What a reload undid (`undone_from`, as on the timeline) does not count in the totals; its fights stay
in `combats` with `undone`.

API: `GET /api/campaigns/{c}/sessions/{id}/chronicle` (the session's logs, the summary and every sitting in the
logger's folder with `session` and `proposed`), `POST` with `{"logs": [...]}` or `null` for the
evening's, `DELETE /api/campaigns/{c}/sessions/{id}/chronicle/{log}` (the copy goes, the game's folder is
untouched). Errors `chronicle_not_found` (404), `chronicle_in_other_session` (409). CLI:
`bg3c session chronicle ID [--log NAME]... [--folder PATH] [--list]`.

#### The log while playing (`bg3chronicles.live`, M4-02)

While the window is open a thread looks at the logger's folder every 2 seconds. Every flush of the
logger is a new part that is never written again, so only the parts not read yet are opened, with a
shared handle (as the capture does); the newest part waits until it ends with a newline.

- **The sitting** is the newest folder, if its last part is less than 10 minutes old; older ones are
  not opened. It is over with a `shutdown` line (logger 0.3.0) or after 10 minutes of silence (in a
  quiet stretch 0.3.0 writes every 5 minutes; 0.2.0 was silent for up to 7).
- **Its session**, when the sitting is already among a session's `logs`, is brought up to date (copy,
  `logs` entry, normalized events) at most once a minute and when the sitting ends; the event index
  follows, since its key holds the logs' hashes. A sitting in no session stays a proposal: nothing is
  created while playing.

**Is it recording? (`bg3chronicles.health`, M4-04)** Every 10 seconds the page asks
`GET /api/logger/health`, which looks at the list of processes (`bg3.exe`, `bg3_dx11.exe`: name and
start time, nothing else) and at the logger's folder. With the game running, `problem` is `missing`
(nothing written and no `Chronicle.lua`), `not_started` (110 s after the game started, or after the
logger's `shutdown`, nothing new is written; it may be the main menu), `stopped` (6 minutes without
a line, 10 for 0.2.0, or a save captured from the slot more than a minute after the last line, which
the log should have announced), `outdated` (a known version, not the newest) or `unknown`; else
null. `since` says from when nothing is recorded, `bootstrap` is the console line. With
`logger_watch = false` in `config.toml` nothing is looked at.

API: `GET /api/campaigns/{c}/live`: null when nothing is being played or when the sitting is another
campaign's (as for the proposals, M3-07); else `log`, `version`, `started`, `last`, `ended`, `saving`,
`saves`, `last_save`, `lines`, `session_id`, `combat` (the one under way), `counts` of the party
(`combats`, `kills`, `downed`, `deaths`) and the 12 latest `events` with their `quest_titles`: the
kinds of the event index plus `dialog` and `rest.short`. Nothing is written for it. An approval
change counts from the pair's previous total in the sitting; the first total is left out.

#### Installing the logger (`bg3chronicles.logger_install`, M4-05)

The app ships `Chronicle.lua` and the bootstrap line from the one source in `legacy/BG3Chronicle/`
(packaged as `bg3chronicles/logger/`). Two files are written in the game's folders, the only ones the
app ever writes there: on an explicit request, never while the game is running, in one step
(temporary file, then rename), with the replaced file kept next to it as
`<name>.<YYYYMMDD>-<HHMMSS>.bak`.

- `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Script Extender\chronicle\Chronicle.lua`: the
  app's script. Its version is the `C.version = "…"` line. State against the app's: `missing`,
  `outdated`, `newer`, `current` (same content, line endings aside) or `different` (same version,
  other content).
- `<game>\bin\ScriptExtenderSettings.json`: only `"CreateConsole": true` is set; the other settings,
  their order and the indentation stay. It belongs to Script Extender, so it has no
  `schema_version`. State: `on`, `off`, `missing` (optional file: Ctrl+F12 opens the console too) or
  `broken`. Script Extender reads strict JSON (a byte order mark and an empty file are fine, a
  comment is not) and stops on anything else, so the app refuses to touch a file it cannot read;
  a name written twice is refused too.

Script Extender is `bin\DWrite.dll` with `ProductName` "BG3 Script Extender": `present`, `missing`, or
`other` for a `DWrite.dll` of something else. The app never downloads it.

With `logger_manual = true` in `config.toml` the page offers no writing: it explains the copy by hand,
and `POST /api/logger/setup/open` `{what: shipped | script | settings}` shows the folders in Explorer
(none is created).

API: `GET /api/logger/setup` (reads only; `ready` when nothing keeps the logger from being started),
`POST /api/logger/setup/script`, `POST /api/logger/setup/console`: `{changed, path, backup, setup}`, or
409 `logger_game_running`, `logger_no_folder`, `logger_settings_broken`, `logger_write_failed`,
`game_not_found`. CLI: `bg3c logger status|install [--script-only]`.

### Timeline (`bg3chronicles.sessions.timeline`, M2-07)

`sessions/<session id>/timeline.json` (`TIMELINE_SCHEMA_VERSION` 1) puts the merged transcript,
the session's saves and the game's dialogs in the time of the recording. It is rebuilt from
those sources each time it is asked for, so it never goes stale.

| Key | Meaning |
|---|---|
| `recording` | `start_time` (Craig, UTC), `sha256`, `duration_s` |
| `transcript` | whether the merged transcript was complete and is in it |
| `anchor` | the save the dialog times are counted back from: `snapshot`, `offset_s`, `game_time_s`; null without an "after" snapshot with a game time |
| `events` | sorted by `offset_s` (at the same second: saves, dialogs, lines) |

Every event has `kind`, `offset_s` (seconds from the start of the recording, negative before
it), `at` (the same moment in UTC), `estimated` and `source`:

| `kind` | Fields | `source` |
|---|---|---|
| `line` | `end_s`, `player`, `username`, `text` | `{"transcript": "L0001"}` |
| `save` | `role` (`before`, `after`), `label`, `game_time_s` | `{"snapshot": id}` |
| `dialog` | `day`, `speaker`, `place` (when the texts were extracted), `rolls` (`who`, `skill`, `success`), `before_save_s` | `{"snapshot": id, "dialog": file, "t": game time}` |

The game logs dialogs in game time, not in real time, so a dialog's time is estimated from the
"after" save: `offset(save) - (game_time_s(save) - t)`. Only dialogs since the "before" save are
kept (without one, those inside the recording). Game time stops while the game is closed or
loading, and for parts of play, so the dialog happened at the estimated moment or earlier, and the gap grows with
`before_save_s`: on Session 04 a fight 45 minutes before the save was placed within seconds,
a dialog 2.5 hours before it about 45 minutes late. The order of the dialogs is always right.
API: `GET /api/campaigns/{c}/sessions/{id}/timeline` (404 `recording_missing`); CLI:
`bg3c session timeline <id> [--json]`.

## Campaign events (`bg3chronicles.events`, M3-09)

What happened in the campaign, from every source, in one small index for the timeline
(ADR-014). Derived and rebuildable: deleting `events/` loses nothing.

```
events/meta.json             # schema_version (EVENTS_SCHEMA_VERSION 2), key, sources, counts
events/index.jsonl           # one event per line, sorted by at, then id
events/diffs/<a>__<b>.json   # cache: events of the diff between two snapshots, their approval
```

**Sources.**
- *Diff between consecutive snapshots* of the campaign's playthrough: `quest.new` (with its
  `steps`), `quest.step`, `quest.done`, `level.up` (`before`, `after`), `party.join`,
  `party.leave`, `approval` (`companion`, `towards`, `before`, `after`, `delta`; only changes of 5
  points or more), `death` of a named character (`ecs.dead_globals`), `rest.long` (`count`, from
  `days_passed`). The diff only says the fact happened between the two saves: `at_from` is the
  first save, `at` the second, `time_quality` `window`.
- *Dialog rolls*: the dialogs of the second snapshot that the first has not, one `roll` per roll
  (`skill`, `ability`, `success`, `passive`, `dialog`, `speaker`, `place`), timed as in the session
  timeline: counted back from the second save by game time (`estimated`, with `game_time_s` and
  `game_day`), else the window.
- *Chronicle logs* of the sessions (`events/<session id>/chronicle.jsonl`), `exact`: `combat`
  (`combat`, `end` or null when the log has no end, `rounds`, `kills`, `downed`), `kill` by the
  party (actors: killer, then target), `downed`, `death` and `resurrect` of party members,
  `level.up` of the party (level-ups of one character less than 2 minutes apart, as in a respec,
  are one event with `count`), `quest.step` (`quest`, `step`), `approval`, `crime` of the party
  (`crime`; actors: the criminals, then the victim), `rest.long`, `area` (`area`, the game's level
  name). The logger writes approval as the new total: the change is counted from the pair's
  previous total in the log, else from the newest snapshot before.
- Transcript lines, hits, spells, turns and statuses stay in the session's own sources, for the
  zoom (ADR-014).

**Fusion.** The same fact seen by a diff and by a log becomes one event when the log's time falls
inside the diff's window, with 2 minutes of tolerance: the diff's `id` and data, the log's `at`,
`exact`, both `sources`. New quests and steps match by quest and step; a completed quest takes the
time of the quest's last step in the log (the step stays an event of its own); level-ups match by
character (template, else name) and approval by companion and character, the last change giving
the time; a long rest of the diff is dropped when the log has one in the window. A log level-up
inside a window whose diff shows no level gained for that character was a respec and is left out.

**Undone.** Closing the game after a lost fight and reloading an earlier save undoes what was
played since, but it happened at the table. Save markers cannot tell (quitting writes one too), so
the index looks for the replay: when a later sitting of the same session lives again a fact that
can happen only once in the story (a quest step, the death of a character outside the party), the
earlier sitting's events after its last save before that fact get `undone: true` (from the
sitting's start when it has no save before). They stay in the index, for the timeline to draw as
a branch, never fuse with a diff, and their approval totals are not the base of later changes.
On the test campaign this finds both abandoned attempts against the Inquisitor of Session 04.

**Highlights** the user kept (`sessions/<id>/highlights.json`, below) are a source too: `highlight`
with `title`, `tag`, `text` and `origin`; `exact`, never fused and never undone.

**Salience** (only 2 and 3 enter the index): 3 for `highlight`, `quest.new`, `quest.done`, `level.up`,
`resurrect` and the `death` of a party member; 2 for everything else listed above, including the
`death` of a named character seen by the diff.

**Event**: `id` (`diff:`, `dialog:` or `log:` and a hash of the reference: the same on every
rebuild), `kind`, `at` (UTC with milliseconds), `at_from` (windows only), `time_quality`
(`exact`, `estimated`, `window`), `game_time_s` and `game_day` (rolls), `session_id` (the session
whose interval, plus 15 minutes, holds `at`; null otherwise and for sessions of precision `day`),
`undone` (only when true), `actors` (`name`, and `template`, `character`, `player` from `campaign.toml` as it is when the
index is built: by the log's game id or the diff's template, else by name), `salience`, `data`
(ids and numbers only: text is composed where it is shown, in the user's language) and `sources`
(`{"diff": [a, b], "section"}`, `{"dialog", "t", "snapshot"}`, `{"log", "n", "session"}`).

**Up to date.** The index is checked whenever it is read: its `key` hashes the snapshots of the
playthrough (ids and save times), each session's interval and logs (`sha256`), `campaign.toml`
and the schema. When it differs the index is rebuilt, computing only the diffs of pairs of
snapshots not in the cache. Quest titles are game text and never stored: the API returns them
apart, from the newest snapshot (`quest_titles`, when the save was extracted with the lookup
tables). API: `GET /api/campaigns/{c}/events?from=&to=&session=&kind=&min_salience=` (`{events,
quest_titles}`; a time without offset is UTC), `POST /api/campaigns/{c}/events/rebuild`. CLI:
`bg3c events list [--session ID] [--kind K]... [--min-salience N] [--from T] [--to T]` (local
times; `~` marks an estimated time, `…` a window, `(undone)` an undone event) and `bg3c events rebuild`.

### Structured facts (`bg3chronicles.facts`, M4-12)

Read-only questions on the campaign, the same for the MCP server (M4-13) and the local assistant (M5).
Nothing on disk, no language model. `TOOLS` has each question's name, description and arguments (as a JSON
Schema, `Tool.schema`); `call(store, name, args)` checks the arguments and answers. A refusal is a
`FactsError` with a `facts_*` code.

| Question | Arguments | Answer |
|---|---|---|
| `approval` | `companion`, `character`, `at` | each companion's approval, its known changes, who has the most and since when |
| `relationships` | `companion`, `at` | `dating`, `partnered`, `night_together`; `with` is always null, the flags do not say it |
| `party` | `at` | members with player, level, classes, hit points; joins, leaves, level-ups |
| `quests` | `quest`, `status`, `at` | open and `done` quests with the latest step; every step with `quest` |
| `choices` | `session`, `at` | flags that name an outcome, with the save they are true since |
| `deaths` | `at` | the party's, with `resurrected` and `undone`; named characters |
| `fights` | `session` | the numbers of the logs, as in the session's combat card |

- `at`: nothing (now), a session's id or number (its end), a snapshot id or a UTC time. The state is
  the newest save's at or before it (`moment.snapshot`); `later` has what the logs say came after that save.
- `time_quality`: as in the events, plus `before`: already so in the campaign's first save.
- `sources` are those of the events, plus `{"snapshot", "path"}`, a JSON Pointer in that snapshot's `state.json`.
- Flags are the game's internal names. Many true ones tell what the table has not found out yet, so
  only those whose last part names an outcome (`Saved`, `Betrayed`, `Defeated`...) are given; false ones never.
  It is a filter on words, not a guarantee against spoilers.

CLI: `bg3c facts <question> [key=value]...`, e.g. `bg3c facts approval companion=Shadowheart at=3`; JSON.

### MCP server (`bg3chronicles.mcp_tools`, `bg3chronicles.mcp_server`, M4-13, ADR-020)

`BG3Chronicles.exe mcp` (`bg3c mcp`) talks MCP over stdio. The client starts it and it ends with the
client; no port, no model calls, no sampling. `--campaign` limits it to one campaign.

- **Allowed** only with both `ai_enabled` and `mcp_enabled`, read again at every call: turned off, a
  running server refuses with `mcp_ai_off` or `mcp_off` and a message in the app's language. The tools are listed anyway.
- **Never writes the settings**: Claude Desktop is a Windows package and may give the programs it
  starts a private copy of what they write in AppData.
- **Opens a campaign without `open()`**, which clears interrupted imports: the app's could be under way.
- Every tool but `campaigns` takes `campaign` (id or name; absent: the open one). Refusals are errors with
  `{"error": code, "message"}`; paths of the PC never go out.

| Tool | Answer |
|---|---|
| `campaigns`, `sessions` | the library; the evenings with their saves, transcript length and notes |
| the seven structured facts | as above |
| `compare` | the journal's facts between two moments, or for a `session`; source `{"diff": [before, after], "path"}`, a JSON Pointer in the later save, or in the earlier one for what is gone |
| `transcript` | the journal's transcript text, by `start`/`end`, in pages of about 40,000 characters (`next`) |
| `journal` | a note, its versions, the highlights kept |
| `journal_material` | the prompt of a note without the transcript, and `material`, a fingerprint of what can be cited |
| `deliver_draft` | saves a new draft (`provider` `mcp`) and says which claims have no source |

`deliver_draft` is the only one that writes: the material of the run, the draft, `drafts.json` and the
session's `drafts`. It refuses when `material` is not the current fingerprint (`mcp_material_changed`).
Drafts and `session.json` are changed under a lock file (`.lock`, `atomic.lock`), as the app may be writing too.

### Recap (`bg3chronicles.recap`, M3-10)

Nothing on disk: `GET /api/campaigns/{c}/recap` returns the top of the Campaign page. `snapshot`: the
newest snapshot of the playthrough (save time, label, the save's area `level`, `game_day`,
`game_time_s`, `has_thumbnail`; the screenshot is `GET /api/campaigns/{c}/snapshots/{id}/thumbnail`, 404
`thumbnail_not_found`); the page reads its party and open quests from the snapshot's files.
`session`: the last session played, by start, with its snapshots before and after.
`previously`: from the newest cronaca of that session, the `###` titles of its first `##` part
(numbers, `(00:21–00:44)` times and `[L0001, F01]` sources removed, at most 12; `source:
"cronaca"`); without one, its key events of the index, salience 3 first then 2, at most 8, undone
ones left out, in time order (`source: "events"`); else `"none"`. No language model.
`quest_titles` names the quests of those events and of the newest snapshot.

Quest titles (`events.quest_titles`, also for the timeline) come from the newest snapshot's
`state.json` `quest_titles`, then from the newest `state_text.json`, where the extraction writes
the game's texts; the game's `%%%` placeholders are left out.

### Campaign timeline (`bg3chronicles.atlas`, M3-12)

Nothing on disk: `GET /api/campaigns/{c}/events/timeline` reads the store and the events index and returns
what the campaign line draws (ADR-015): `sessions` (number, label, `start` and `end` in UTC,
`nominal` when only the day of play is known, then drawn as an evening from 19:00 UTC, the game
days of its saves, its snapshots), `snapshots` of the playthrough (save time, `game_time_s` and
`game_day` from `state.json`, session) and `events` of salience 2 and 3 as in the index, plus
`quest_titles` and `game_time` (whether any save knows its game time).

**Game time.** Every session bound, save and event has `game_s`, game seconds estimated from
anchors: each save, and each session's start with the game time of the save before it (the
game was closed in between). Between two anchors game time is interpolated linearly (slower than
real time when the table reloaded, still across the days between sessions); before the first
and after the last anchor it runs with real time. Anchors are made non-decreasing first, so the
order on the game axis is the order on the real one.

**The line** (Campaign page). Real time, about a month in view, the days between sessions
compressed to a break with `+N d`; or game time, 8 game days in view (a game day ends with a
long rest, so its length comes from the saves: game time between the first and last save over
the days between them). Sessions are bars, saves diamonds, events circles coloured by group;
salience 3 by default, 2 and 3 with "All"; filters by group; undone events hang above the line
on a dashed branch and can be hidden. Buttons, drag, the horizontal wheel or Shift + wheel slide
the window (the vertical wheel scrolls the page). Keyboard: ←/→ between marks, ↑/↓ between
sessions, Page Up/Down a week (with Shift a month), Home/End, Enter opens the session's lanes
below the line (an event opens them at its time, a save opens its snapshot); announcements go to
a live region. Salience 1 is left to the session lanes.

### Session lanes (`bg3chronicles.atlas.lanes`, M3-13)

Nothing on disk either: `GET /api/campaigns/{c}/events/sessions/{id}` (404 `session_not_found`) returns one
session in seconds from its start (`t`): `start`, `end`, `duration_s`, `nominal`; `recording`
(`offset_s` of the recording from the session's start, `duration_s`, `tracks` with number,
player and username) and `speech`, the merged transcript's lines (`track`, `t`, `end`, `text`);
`saves`, the Chronicle log's save markers (`game_state` to `Save`), each with the campaign's
snapshot saved within 2 minutes of it (`snapshot_id`, `label`, `game_day`) or none, then the
snapshots of the session that no marker has, and `undone` for the markers of a sitting a reload
undid; `events`, the index's events of the session plus the **minor events** (salience 1), read
from the session's sources and never written to the index (ADR-014), each with `t`, `t_from`
(windows) and `t_end` (combats and dialogs); `has_log` and `quest_titles`.

Minor events, from the Chronicle log: `dialog` (`dialog_start` to `dialog_end` of the same
instance; `data.dialog` is the dialog's resource without its GUID), `rest.short` (the party's
short rests within 2 minutes are one, with every member) and `item` (picked up by the party,
gold aside). They carry `undone` like the index's. Without a log, `dialog` comes from the "after"
save as in the session timeline (estimated; the dialogs with rolls are the index's `roll`).

**The lanes** (Campaign page, `#/campaign/<session id>`, `…/at/<second>` to open at an instant):
speech per player (a lane for each track with lines, and for each player's track before its
transcript), dialogs and rolls (failed rolls in red), combats (windows; kills, downs, deaths,
resurrections, crimes), quests and progress (quests, levels, party, approval, areas, items),
saves and rests (a filled diamond for a save with a snapshot, hollow for one only in the log,
dashed when undone). Speech is drawn as density, single lines under 30 minutes in view. Drag
pans, Ctrl + wheel (or a pinch) zooms down to a minute, the horizontal wheel or Shift + wheel
pans; the vertical wheel scrolls the page. A click places the cursor and opens the inspector
of that instant (below); **Play** plays the players' tracks together from the cursor, kept in step, each
lane's speaker button mutes its track, and the view follows the cursor. Keyboard: ←/→ pan, ↑/↓
or +/− zoom, N/P between the events of salience 2 and 3 and the saves, Home the whole session,
Space plays or pauses, Enter opens the inspector of the focused event or save (or of the
cursor), Esc closes it (or drops the focus).

### Instant inspector (`bg3chronicles.atlas.instant`, M3-14)

Nothing on disk: `GET /api/campaigns/{c}/events/sessions/{id}/instant?t=<seconds>` (404 `session_not_found`,
422 without `t`) describes one second of a session, `t` seconds from its start (`at` in UTC):

- `snapshot`: the campaign's snapshot (of its current playthrough) saved nearest in time, before
  or after, with `t` (negative: before the session), `label`, `game_day`, `game_time_s`;
  `previous`: the snapshot saved before it, or null for the first one;
- `changes`: the semantic diff from `previous` to `snapshot` (as `GET /api/campaigns/{c}/diff`), cut short:
  its `summary`, the titles of the quests new and completed (from the save's texts, else the
  ids), `level_ups` (name and new level), `joined`, `left`, the names of the `deaths` the save
  knows (the summary counts them all), the first 8 `items` gained (`items_more` the rest) and
  the first 8 `approval` changes (companion, towards, delta); null when a state is missing;
- `events`: the session lanes' events (salience 1 to 3) within 5 minutes of `t`, and the
  windows (combats, dialogs) that contain it;
- `speech`: the merged transcript's lines within a minute either side (`id`, `track`, `player`,
  `username`, `t`, `end`, `start_s` in the track's audio, `text`), each with `cited`, the claims
  of the session's latest cronaca that cite it (`line` of the draft, `section`, `text`); ids are
  compared by number, as in the source check (M2-10);
- `has_recording`, `cronaca` (the latest cronaca's draft file, or null), `quest_titles`.

**The inspector** opens below the lanes, a plain region after their widget (ADR-015): headings,
lists, links and buttons that Tab reaches; Esc closes it and gives the focus back to the lanes,
and the lanes' live region says when it opens and closes. Each event re-opens the inspector at
its time; each line plays the players' tracks from it, with the lanes' player; links open the
snapshot, the comparison with the previous one, the journal and the transcript at a line.

## Language model (`bg3chronicles.write`, M2-08)

The journal is written by a language model behind one interface, `LLMBackend`
(`write(prompt, on_text, token) -> Reply`, streamed; `check() -> Check`). A `Prompt` is
`system`, `user` and `attachments`; each attachment is sent before the request in a
`<document name="...">` block. Every failure is an `LLMError` with a code (`llm_auth`,
`llm_rate_limit`, `llm_refused`, ...) the interface translates.

| Provider | How | Default model | Connection test |
|---|---|---|---|
| `anthropic` | official `anthropic` SDK, Messages API, streamed; server-side fallback for refusals on Opus 5.5, Sonnet 5.5 and Fable | `claude-opus-5-5` | counts the tokens of one word (free) |
| `openai` | official `openai` SDK, Responses API, streamed | `gpt-6.2-sol` | reads the model |
| `ollama` | `POST /api/chat` on the local server, newline-delimited JSON | none: the user names one | lists the installed models |
| `export` | no backend: a prompt package (below) | - | - |

**Keys** are in the Windows Credential Manager (ADR-007): service `BG3Chronicles`, user name the
provider. They never go into `config.toml`, the logs or an API response, which only says whether
one is stored (`bg3chronicles.write.keys`).

**Prices** (`bg3chronicles.write.pricing`) are a table in the code with the date they were checked
(`PRICES_CHECKED`) and the providers' pricing pages. `estimate(provider, model, text,
max_output)` gives the input tokens (characters / 3.5), the reply's token limit and the most the
request can cost in US dollars; Anthropic can also count the exact input tokens for free.
Local and exported prompts cost nothing.

**Prompt package** (`bg3chronicles.write.package`): a folder with `LEGGIMI.md` or `README.md`
(what to do, in the interface language), `istruzioni.md` (system prompt, `---`, request), each
attachment as its own file and an empty `risposta.md`, where the user pastes the reply;
`read_reply` reads it back. The file names do not change with the language.

API: `GET /api/llm` (settings, providers with models, prices and whether a key is stored),
`PUT /api/llm/settings` (only the fields sent change; another provider resets the model),
`PUT|DELETE /api/llm/keys/{provider}`, `POST /api/llm/check` (409 for a missing key or model,
502 for the provider's errors). CLI: `bg3c llm status|on|off|use|key|check`.

**Switch** (`bg3chronicles.write.ai`, M4-10): `ai_enabled` in `config.toml`, read as `ai_enabled`
in `GET /api/setup/status` and changed with `PUT /api/setup/config` (409 `ai_busy` while a journal
is being written). Off, the routes that call a model or prepare material for one answer 409
`ai_disabled` (the `AI` dependency in `api/deps.py`: new ones must use it), `llm.from_config`
refuses as a last barrier, the CLI does the same and the pages hide what would use them. Settings,
keys and drafts stay; reading, editing and exporting drafts keep working.

## Session journal (`bg3chronicles.write.journal`, M2-09)

The journal of a session is two notes in the campaign's journal language (`it` or `en`,
`journal_language` in `campaign.toml`, independent of the interface): the **cronaca**, a factual
chronicle where every bullet cites its sources, and the **racconto**, the session told in
prose, written from the chronicle, the facts and the log ("Narrative" in the English interface; one narrative is still a
chapter, as in its file name `… Chapter IV - …`). The writing instructions are Jinja templates in `write/templates/`
(`cronaca`, `racconto`, `blocco`, each `.it.md.j2` and `.en.md.j2`, with `common` macros), each
with a `system` and a `user` block; `TEMPLATE_VERSION` (8) changes whenever their text does, and
every draft records it.

**Material** (`write/material.py`) is what a run writes from:

- `facts`: the session's facts from the semantic diff of its snapshots, each with an id
  (`F01`, `F02`...) and the JSON Pointer of its diff entry (`path`). Kinds: `quest_new`,
  `quest_update`, `quest_completed`, `party_joined`, `party_left`, `level_up`, `approval`,
  `item_gained` (named items only, at most 60), `death`, `days_passed`, `camp_supplies`,
  `waypoint`, `dialog` (speaker, place, day, rolls). Without a "before" snapshot only the
  dialogs. The prompt gets them as a JSON block, one fact per line, without `path`, `snapshot`,
  `step_ids` and the dialog's file and time.
- **Saves in the middle of the evening** (M4-16): each snapshot of `snapshots_inside` is compared with
  the next, and a fact says `between` which two moments it happened (`["0:41:10", "1:32:05"]` from the
  start of the recording; `start` for the save before the evening) and in which `snapshot`. Items and
  supplies are what the whole evening left. A save with quest steps or a game time that the last one
  does not have was undone by a reload and is skipped. With one save there is no `between`.
- **Deaths** (M4-16): a save also marks as dead characters nobody met. A `death` is a fact only if the
  log saw it, and no reload undid it (`at`), or a transcript line tells it by name (`lines`); the other
  names stay in `sources.deaths_unconfirmed` of the material file and never reach the model.
- **Dialogs** without a speaker take it from who said their lines (`dialogs_text.json`; only the names
  are used, never the lines); `players` are the party members who spoke. When nothing names anybody
  `speaker` is `unknown` and `scene` has the words of the file name. With a log, `at` is their exact
  time.
- With a Chronicle log (M4-06), after those: one `combat` per fight (`at` from the start of the
  recording, minutes, rounds, foes, kills, downs, deaths, damage, healing, strongest hit; `unfinished`;
  `reloaded` when it was fought again after a load) and one `session_stats` (MVP, most downs,
  strongest hit, kills, damage, healing, downs, deaths, friendly fire). Their `path` names the log lines
  (`log/<sitting>/<n>`). The chronicle then has a section for the fights and the statistics.
- `log` (M4-16, `sessions/condensed.py`): the Chronicle log in short rows, `E001`, `E002`..., in time
  order: an action with all its hits, kills and effects, who goes down and gets up, reactions, fights,
  loot, rests, quests, dialogs, approval, rolls. Each has `at`, `offset_s`, `kind`, `text`, `weight`,
  `round` in a fight, `undone` when a reload undid it (`(reloaded)` in the prompt), and `log` and
  `lines`, the lines it comes from. The heaviest that fit are sent: about 6500 tokens for the
  chronicle, 4000 for the narrative, 1500 for Ollama, which also gets only the main facts with the
  narrative. Block summaries do not get the log.
- `events`: the merged transcript lines with their ids (`L0001 [0:03:41] Nick (Character):
  text`), the game's dialogs with their fact id, at the time in the log or else estimated (M2-07), and
  the fights at their exact one.
- `table`: players and the characters they play, from `campaign.toml`; `state`: place, game
  day, Honour Mode and party after the session; `previous`: the latest chronicle of the session
  before, for continuity.

**Plan and cost.** `plan()` renders the prompts and estimates input tokens, reply limits
(`cronaca` 8000, `racconto` 10000, `blocco` 3000) and the most they can cost. When the chronicle
prompt exceeds the provider's budget (150K input tokens online, 16K for Ollama, which runs with a
32K context), the transcript is split into blocks: one summary per block, then the chronicle from
the summaries (risk R7). The export provider is never split. A paid run needs
`confirmed_cost` at least equal to the estimate (`journal_not_confirmed`).

**Drafts** live in `sessions/<id>/drafts/` and are never overwritten:

```
drafts.json            # index: schema_version, drafts[] (kind, version, file, created_at,
                       # chars, run, template_version, language, provider, model, material,
                       # input/output tokens, cost_usd, truncated, seconds)
cronaca.v001.md        # one file per version
racconto.v001.md
material.v001.json     # the material of run 1, with schema_version
summaries.v001.json    # the block summaries of run 1, when the transcript was split
package.cronaca.v001/  # a prompt package (M2-08) and its risposta.md
```

`session.json` keeps the latest version of each kind in its `drafts` stage. The material file
also lists the transcript line ids the prompt was written from (`lines`), so a chronicle's
citations are checked against what the model saw, even after a new transcription.

### Sources (`bg3chronicles.write.sources`, M2-10)

The validator splits a chronicle into **claims**: list items, paragraphs and table rows (the header
excluded) from its first `##` section on. Headings, rules, quotes, code blocks,
`**Label:** [[link]]` lines and items that only introduce sub-items (ending with `:`) are not
claims. Ids are read in square brackets or
parentheses (`[L0123, F07, E042]`, `(L0123)`, `[L0123-L0130]` cites both ends) and compared by number,
so `L123` is `L0123`. A claim is **sourced** when it cites at least one id of its run's material;
ids the material lacks are **unknown**; `(?)` marks a claim as **uncertain**. The target is 90 %
of claims sourced.

Each chronicle entry of `drafts.json` keeps `sources`: `claims`, `sourced`, `percent`,
`uncertain`, `unknown`. `GET /api/campaigns/{c}/sessions/{id}/drafts/{file}/sources` returns the full report:
those counts, `target`, `unknown_refs` and `items` (every claim with `line`, `section`, `text`,
`refs`, `unknown`, `uncertain`, `sourced`); 422 `sources_chronicle_only` for a chapter, 404
`sources_no_material`. CLI: `bg3c session sources <id> [file]`.

### Review (`bg3chronicles.write.review`, M2-11)

**Styles (M4-11, M4-15; ADR-021, ADR-022).** The user's styles are the same for every campaign:
`styles.json` next to `config.toml` (`STYLES_SCHEMA_VERSION` 2) has `styles`, each with `id`, `name`,
`language`, `options` and `texts`. The built-in `ironic`, `wry`, `volo`, `sober` and `epic` are in the app
and not in the file. Options: `register` (`ironic`, `wry`, `volo`, `epic`, `dry`), `voice` (`narrator`,
`witness`), `length` (`short`, `medium`, `long`), `quotes`, `swearing`, `callbacks`, `avoid_spoilers`
(booleans) and `extra` (at most 2000 characters): they choose among the app's ready passages
(`style.*.md.j2`). `texts` are the passages in the user's words, by note (`cronaca`, `racconto`) and
passage: `{"text", "base"}`, at most 8000 characters, an empty one leaves the passage out; `base` is the
fingerprint of the app's passage it replaced, to tell when that changes. In a text `{campaign}` and
`{chapter}` (`{campagna}`, `{capitolo}`) become the campaign's name and the chapter's number.

In the templates `{% call passage("rhythm") %}…{% endcall %}` marks a passage; what no mark surrounds
cannot be replaced (`style_text_locked`): in the chronicle the sources, the rules for reading the
material, the structure and the highlights. In the chapter every instruction is a passage, so the app
writes the frontmatter, the closing rule and the link to the chronicle itself (`journal.frame`),
taking away any the model wrote.

A campaign keeps its default only: `journal/style.json`, `{"schema_version": 1, "default": "<id>"}`
(`STYLE_CHOICE_SCHEMA_VERSION`). `journal/styles.json` is from before M4-15 (schema 1, the styles of one
campaign): they join the library the first time the campaign's style is read, without doubles, and the
file is left as it is. The app does not write over a file it cannot read.

Each entry of `drafts.json` keeps `style`: `id`, `name` (null when built in), `fingerprint` (of options
and texts), `language`, `options` and `texts`, the style as it was then, used again when one of its
sections is rewritten; entries without it were written before the styles, in `ironic`. The material file
of a prompt package has the same `style`.

API: `GET`/`POST /api/journal-styles`, `PUT`/`DELETE /api/journal-styles/{id}`, `POST
/api/journal-styles/document` (the prompts of a style, passage by passage, for the editor); under
`/api/campaigns/{c}`: `GET /journal-styles` (with the campaign's default), `PUT /journal-style` (to choose
it), `style` in the requests that write, and `GET /sessions/{id}/journal/prompt?kind=&style=` for the
whole prompt. They need the AI on.

**Highlights (M4-09).** In the same reply, after the note, the model proposes three to five moments as
JSON between `<highlights>` and `</highlights>`: `title`, `tag` (`funny`, `epic`, `drama`, `fail`),
`text` and `sources`. They are taken out of the draft and checked: at most 5; one that cites nothing
or an id the material does not have is dropped, like one with no time (the time of the first line it
cites, else of the first fact that has one). What is left stays with the chronicle's entry of
`drafts.json` as `highlights` (`n`, `title`, `tag`, `text`, `refs`, `at`): proposals only.

`sessions/<id>/highlights.json` (`HIGHLIGHTS_SCHEMA_VERSION` 1) is what the user kept. It is not
derived: no rebuild and no new chronicle changes it, and the app does not write over a file it
cannot read.

- `highlights`: `id`, `title`, `tag`, `text`, `at` (UTC with milliseconds), `origin` (`llm` or
  `manual`), `refs`, `draft` (the chronicle its facts belong to), `proposal` (`<draft>#<n>`),
  `created_at`.
- `dismissed`: the proposals turned down.

API, under `/api/campaigns/{c}/sessions/{id}/highlights`: `GET` (`start`, `highlights`, and the
`proposals` still to judge, from the latest chronicle that has some), `POST` (by hand, with `at`),
`POST /accept`, `POST /dismiss`, `PUT /{highlight}`, `DELETE /{highlight}`. None needs the AI on.
The recap has them as `previously.highlights`; the next session's prompts get them after the previous
chronicle.

A draft is never changed in place: the review adds versions of the same note to `drafts.json`.

- **Edited by hand:** the whole text saved as the next version, `provider` `edit`, `based_on` the
  file it was edited from, with that version's `run`, `material` and `summaries`, so its
  citations are checked against the same ids (422 `review_empty`, `review_unchanged`).
- **One section rewritten:** a section starts at a `##` or `###` heading (not in a code block, not
  in the frontmatter) and ends before the next heading, a rule (`---`, which keeps a chapter's
  closing link out) or the end of the note. The model gets the note's own system instructions
  and the `sezione` template (`sezione.it.md.j2`, `sezione.en.md.j2`): the whole note, the
  section, what to change in it (at most 2000 characters), the facts and, for the chapter, the
  latest chronicle. The transcript goes in whole when it fits the provider's budget; otherwise a
  chronicle section gets the lines around the ones it cites (40 events each side, trimmed to fit)
  and a chapter section none. The reply replaces that section only (a code fence around it is
  removed, a missing heading put back) and becomes a new version with its own run and material
  file, `based_on` and `section` (its title). The reply limit is 4000 tokens. The prompt
  package cannot rewrite a section (409 `review_section_export`). `TEMPLATE_VERSION` is 2.

API: `POST /api/campaigns/{c}/sessions/{id}/drafts/{file}/versions` `{text}` (201, the new entry);
`GET .../drafts/{file}/sections` (`index`, `title`, `level`, `line`, `end_line`);
`GET .../drafts/{file}/facts` (the facts of its run's material, without `path`, `file`, `t`);
`GET .../drafts/{file}/sections/{index}/plan?instruction=` (the estimate, as for the journal);
`POST .../drafts/{file}/sections/{index}` `{instruction, confirmed_cost}` (202, a `journal` job:
one per session; 404 `review_section_not_found`, 409 `journal_not_confirmed`). CLI:
`bg3c session edit <id> <file> <path>`, `bg3c session rewrite <id> <file> [section] [--note TEXT]
[--yes]` (without a section, the sections are listed).

The review page is `#/sessions/<id>/journal`; a line of the transcript opens at
`#/sessions/<id>/transcript/<line id>`.

API: `GET /api/campaigns/{c}/sessions/{id}/journal` (language, drafts, material counts, plan or
`plan_error`, latest packages), `POST` the same path (`kinds`, `confirmed_cost`; 202 with a
`journal` job; 409 `journal_running`, `journal_no_chronicle`, `journal_not_confirmed`),
`GET .../journal/partial` (the text streamed so far), `GET /api/campaigns/{c}/sessions/{id}/drafts/{file}`,
`POST .../journal/package`, `.../journal/package/open`, `.../journal/import` and
`PUT /api/campaigns/{c}/journal-language`. CLI: `bg3c session write <id> [--only cronaca|racconto]
[--yes]`, `bg3c session drafts|sources|package|import`.

## Semantic diff (M1-11)

`bg3chronicles.diff.semantic_diff(before, after, after_text=None)` compares any two `state.json`
(`GET /api/campaigns/{c}/diff?before=<id>&after=<id>` for two snapshots). `schema_version` is 1.
`before_text` and `after_text` (their `state_text.json`) give quest step texts and item names.

| Section | Content |
| --- | --- |
| `quests` | `new` (with their steps), `updated` (`steps_new`), `completed` (moved to `CompletedQuests`); `title` from `quest_titles`, step `text` from `state_text.json` of `after` |
| `flags` | `added`, `removed`; `resolved` is false when the flag is still a GUID |
| `party` | `changed` (per member, matched by template GUID: `level`, `xp`, `hp`, `classes` as `{before, after}`), `joined`, `left`; from `ecs.party`, else `party` |
| `approval` | one entry per companion and target whose value changed: `before`, `after`, `delta` |
| `inventory` | `added`, `removed` per owner with item id, `name` (from `items` of `state_text.json`, null without it) and `count` |
| `deaths` | new `ecs.dead_globals` |
| `calendar` | `days_passed` and `game_day` as `{before, after, delta}` |
| `camp_supplies` | `{before, after, delta}` |
| `dialogs` | dialogs of `after` missing in `before` (same file and game time), with speaker, place and rolls |
| `waypoints` | `new` |
| `summary` | counts for the comparison header |

Every entry has `path`, a JSON Pointer into the state it comes from, and `in` (`after`, or
`before` for what disappeared). `legacy_view(diff, after)` rebuilds the legacy `diff.json`
(`bg3save.py --prev`) and must equal it: on the Session 03 -> 04 saves it does, key by key.

## Global configuration (M1-14)

`%APPDATA%\BG3Chronicles\config.toml` (`BG3C_CONFIG` overrides the path), read by
`bg3chronicles.config.load` and replaced atomically by `save`. `schema_version` is 2 (2: the
campaign library, M3-05). A missing or unreadable file gives the defaults, so the first-run
wizard starts; unknown keys are ignored.

| Key | Meaning |
| --- | --- |
| `ui_language` | `en` or `it`; absent: follow Windows |
| `game_path` | game folder chosen by hand; absent: Steam, then GOG |
| `game_language` | name of a `Localization/<name>.pak` for the game texts; absent: `English` |
| `campaign` | folder of the open campaign, reopened at start; absent when none is open |
| `setup_done` | the wizard reached its end |
| `transcription_model` | `large-v3-turbo` (absent: default), `large-v3` or `small` (M2-03) |
| `transcription_device` | `cuda` or `cpu`; absent: `auto` (the NVIDIA GPU if ctranslate2 sees one) |
| `audio_language` | ISO 639-1 code of the recordings; absent: detected per track |
| `ai_enabled` | the switch of the AI features (M4-10); absent: off, unless a provider, a model or an Anthropic key was already there |
| `compare_sync` | a comparison's two JSON scroll together (M4-14); absent: yes |
| `theme` | `light` or `dark`; absent: follow Windows |
| `saves_layout` | `list`; absent: the saves as a grid |
| `recording_consent` | the reminder shown before the first recording was accepted; absent: no |
| `mcp_enabled` | AI clients may read the campaigns through the MCP server (M4-13); absent: no |
| `llm_provider` | who writes the journal: `anthropic` (absent: default), `openai`, `ollama` or `export` (M2-08) |
| `llm_model` | model id as the provider spells it; absent: the provider's default (none for Ollama) |
| `ollama_url` | address of the Ollama server; absent: `http://localhost:11434` |

API keys are never in this file: see the language model section below.

### Campaign library (`bg3chronicles.library`, M3-05, ADR-017)

After the plain keys, one `[[campaigns]]` table per campaign folder the app knows. Each campaign
stays a folder of its own: the library writes nothing into it.

| Key | Meaning |
| --- | --- |
| `id` | 8 hex digits, the start of the SHA-256 of the folder's normalized path (`os.path.normcase` of the absolute path) when it was added; then fixed. `-2`, `-3`... when taken. Removing and adding the same folder again gives the same id. Local to this PC |
| `path` | the campaign folder, absolute |
| `name` | copy of `name` in `campaign.toml`, else the folder's name |
| `run_id` | copy of the campaign's playthrough (`campaign.current_run`, M2-16) |
| `cover` | snapshot id of the cover: the latest snapshot of the campaign's playthrough that has a `thumbnail.webp` (with no playthrough, or none of it with one, the latest with one); absent if none |
| `last_opened` | UTC with milliseconds (`2026-12-11T20:15:02.123Z`); absent if never opened from the library |
| `archived` | `true` when archived; absent means `false` |
| `capture` | `false` when the Honour Mode slot is not captured into it (M3-03); absent means `true` |

`name`, `run_id` and `cover` are copies: the folder stays the source. They are refreshed when the
campaign opens, when `campaign.toml` is saved and each time the library is listed, reading only
`campaign.toml` and `index.json`; a missing folder keeps its last copies. Entries without a valid
`id` or `path`, or repeating one, are dropped; a `campaign` folder not in the library is added.
Entries are listed by `last_opened`, newest first, then the ones never opened in file order.

Archiving hides a campaign from the main list; opening an archived one restores it. Removing
takes the entry out; the folder is never deleted. Archiving or removing the open campaign closes
it (`campaign` empties).

**Migration from schema 1.** Each folder of `recent_campaigns` (newest first), then `campaign`
if it was not among them, becomes an entry in that order, without `last_opened`. At start the
app reads the copies from the folders and rewrites the file in schema 2. An older version reading
schema 2 still finds `campaign` and ignores `[[campaigns]]`.

**API.** `GET /api/library` (`current`, the open campaign's id, and `campaigns`, each with
`has_cover`, `missing`, `snapshots` and `last_save` read from its folder); `POST /api/library`
`{root, name?}` creates the folder if needed, writes `name` to a new `campaign.toml`, adds it and
opens it; `POST /api/library/{id}/open`; `PATCH /api/library/{id}` `{archived?, capture?}`;
`DELETE /api/library/{id}`; `GET /api/library/{id}/cover` (`image/webp`). Errors:
`campaign_not_found` (404), `campaign_missing` (409, folder not there), `cover_not_found` (404),
`path_not_absolute`, `not_a_folder`, `folder_not_writable` (422). Opening a campaign replaces
the one `GET /api/campaign` returns, which the page shows; jobs already running keep the
campaign they started in. `POST /api/campaign/open` still works and goes through the library;
`GET /api/campaign` adds `id` and `name`.

**Capture of the Honour Mode slot (M3-03, ADR-018).** While the app is open a thread watches
every `Savegames/Story/*__HonourMode/` slot once a second with `stat` only. The game saves by
renaming `HonourMode.lsv` to `HonourMode.lsv.old` and writing the new file 4 to 5 s later, so a
`.lsv.old`, or no `.lsv`, means "wait". A `.lsv` that differs from the last one handled and has
not changed for 2 s is copied to a staging folder (`%TEMP%\bg3c-capture-*`) through a read that
lets the game rename or delete it, hashed while copied, then checked as a whole: LSPK index and
every entry decompressed. A copy that changed meanwhile or does not pass is thrown away and tried
again at the next poll; after 3 failed checks of the same save it is given up. The slot as found
at start is not captured. A verified copy goes to the campaign of the library that follows its
playthrough (`run_id`), with `capture` on, not archived and its folder there (the open one first
among several); with none, to the open campaign if it has no playthrough yet; otherwise nowhere
(`unassigned`). There it is imported as a `capture` job like a save from the browser, with
`origin: capture`; a save already in the campaign is a `duplicate`. With the logger (M4-03) the
`Running -> Save` marker says that a save is coming: for 30 s the slots are looked at every 250 ms
and the snapshot gets `origin: capture_log`. The marker never decides, since the file is complete
only 6 to 9 s after it: the rules above hold as they are, and are all there is without a log. Captured snapshots are kept
like the others and never deleted automatically: about 25 MB each, 4–5 per session.
`GET /api/capture`: `running`, `savegames_dir`, `slots` (watched) and `events` (the last 20:
`at`, `slot`, `status` `imported` | `duplicate` | `importing` | `unassigned` | `failed` | `error`,
`campaign`, `job`, `snapshot_id`, `detail`).

**Sorting by playthrough (M3-07).** Saves go by playthrough. `GET /api/saves` and
`GET /api/campaigns/{c}/saves` give each save `campaign` and `campaign_name`: the library
campaign following its `run_id` (a non-archived one first), else null; the Saves page offers
"Import into …" for a save of another campaign's playthrough. `GET /api/playthroughs` lists the
playthroughs of the saves in the game's folder that no campaign follows (archived ones included)
and that were not dismissed, newest last save first: `run_id`, `leader`, `honour`,
`first_save`, `last_save`, `saves`, `newest` and `cover` (save folders) and `name`, proposed for a
new campaign (`Leader · date of the first save`). `POST /api/playthroughs/{run_id}/campaign`
`{campaign}` gives it a campaign of the library that has no playthrough yet (409
`campaign_other_run` otherwise), `{root, name?}` a new one, created and opened like
`POST /api/library`; either way `run_id` is written to its `campaign.toml` and the newest save is
imported as a job (`{campaign, library, job}`; 422 `playthrough_target` with both or neither,
404 `playthrough_not_found`). `POST /api/playthroughs/{run_id}/dismiss` adds it to
`dismissed_runs`, a top-level list in `config.toml`; `GET /api/playthroughs/dismissed` lists those
still in the folder, `DELETE /api/playthroughs/dismissed/{run_id}` proposes it again. Chronicle
logs have no playthrough: the logger's folder is one for every campaign, so the evening proposals
of a campaign leave out a log that belongs to another campaign of the library, one whose save
marker falls within 2 minutes of a snapshot of that campaign and of none of this one (a log with
no marker: within 3 hours of that campaign's snapshots and not of this one's). Craig zips always
go into the session they are imported into. The snapshot list gives each snapshot `origin`
(`import` when the snapshot predates M3-01); captured ones are marked.

**Routes and jobs per campaign (M3-06).** What belongs to one campaign is under
`/api/campaigns/{c}/…`, where `{c}` is its library `id`: `snapshots`, `sessions` (with the
journal and the exports of a session), `events`, `diff`, `export`, `saves` (the list with the
marks of that campaign), `recap`, `config` and `journal-language`. The campaign need not be the
open one, and an archived one answers too: a request, or a job, started in one campaign never
lands in another after a switch. `campaign_not_found` (404) for an id outside the library,
`campaign_missing` (409) when its folder is gone. The routes of M3-05 without the prefix
(`/api/snapshots`, `/api/sessions`, `/api/campaign/config`…) are gone: the page is the only
client and is built with the API. What is not a campaign's stays where it was: `/api/library`,
`/api/campaign` (the open one), `/api/setup`, `/api/saves` (the save folder, without marks) and
`/api/saves/{name}/thumbnail`, `/api/transcription`, `/api/llm`, `/api/jobs`. A track of a
recording plays from `/media/campaigns/{c}/sessions/{id}/tracks/{n}`, signed for that campaign.

The jobs are one list for the whole app (`GET /api/jobs`): each `JobView` adds `campaign`, the
library id of the campaign it works in (null for the engine, the models and the lookup tables),
and `session`, for the job of a session (recording, transcript, journal). A job keeps its
campaign when another one is opened, and the page shows every job in the sidebar.

**CLI.** `bg3c campaign <folder>` adds the folder to the library and opens it;
`bg3c library list [--all]`, `bg3c library open|archive|restore|remove <campaign>` with the
campaign given by id, name or folder. `--campaign` of the other commands takes a folder, or an
id or name of the library (M3-06), and does not change the library.

The API exposes it through `GET /api/setup/status`, `PUT /api/setup/config` (only the fields
sent change, `null` resets one) and `POST /api/setup/complete`.

## Campaign configuration (M1-15)

`<campaign>/campaign.toml`, read by `bg3chronicles.campaign.load` (None when missing) and written
atomically by `save` after `validate`. `schema_version` is 1; a file with another version or
invalid TOML is refused (`campaign_config_unreadable`) rather than overwritten.

```toml
schema_version = 1
name = "Onore"
export_dir = 'C:\Users\…\Obsidian\BG3'

[[players]]
nickname = "nabarb"      # unique, case-insensitive
discord = "nabarb"       # matches the Craig track (M2-02)

[[characters]]
template = "d61d12ad-dc80-4805-8c6e-fb876da196cd"   # as in characters.json
name = "Varanna Sunblossom"
kind = "hireling"        # player | companion | hireling
player = "nabarb"        # a nickname above; absent: unassigned
```

`journal_language` (`it` or `en`, optional) is the language of the session journal (M2-09);
without it the journal follows the interface language.

`run_id` (optional, M2-16) is the playthrough the campaign follows, as `run_id` in the snapshots'
`meta.json`. Without it, `campaign.run_id` proposes the `run_id` of the oldest snapshot that has
one; `GET /api/campaign/config` returns that proposal in `settings.run_id`, and `PUT` writes it
(a request without `run_id` keeps the file's). Saves of another playthrough get a warning when
imported and an "other playthrough" badge in the saves browser, and are left out of the session
proposal.

Two optional lists feed the transcription glossary (M2-05, above): `glossary`, names to add
(at most 200, 80 characters each: `glossary_too_many`, `glossary_term_too_long`), and
`glossary_exclude`, automatic names to keep out of Whisper's prompt. `GET` also returns
`glossary`: every `terms` entry (`text`, `source`, `excluded`), the `prompt`, `in_prompt`,
`left_out` and `max_chars`.

`GET /api/campaign/config?lang=` returns the settings (or defaults named after the folder), the
candidates (configured characters first, then the latest snapshot's new ones, with level and
classes) and `export_preview`, the files the Markdown export (below) writes for the latest
snapshot, relative to `export_dir`. `PUT /api/campaign/config` validates and writes; errors are
`player_without_nickname`, `duplicate_player`, `duplicate_character`, `unknown_character_kind`,
`unknown_player`, `path_not_absolute`.

The extraction still names party members and dialog choosers with the legacy constants of
`save/legacy_campaign.py`, so that `state.json` stays equal to the legacy output; the exports
(M1-19) and the session diary (M2) read the names from `campaign.toml`.

## Markdown export (M1-19)

`bg3chronicles.export` renders the note "Save state after <session>" of one snapshot from the
Jinja template `export/templates/save_note.<en|it>.md.j2` (bundled by `packaging/build.py`) and
writes two files under `export_dir`, with folder names in the note's language:

```
<export_dir>/Campaign journal/Saves/<YYYY-MM-DD> Save state after <session>.md
<export_dir>/Campaign journal/data/<snapshot id>/state.json      # copy of the snapshot's file
```

The date is the save time in this computer's time zone. The note has a frontmatter (`tags`,
`save_date`, `after_session` when the label ends with a number, `place`, `snapshot`), a header
line linking the session chronicle (`[[name|Session NN]]`, the first note in `export_dir` whose
name contains the label), the mods, then: the party (names and players from `campaign.toml`;
companions show who guides them), the characters at camp, notable equipment (item ids starting
with `OBJ_`, `ALCH_`, `CONS_`, `LOOT_`, `SCL_`, `Toy_` are only counted), what changed since the
previous snapshot, quests in progress (without `HIDDEN_*`) and completed, the dice rolls of the
dialog log, companion approval and notes on the data.

"What changed" uses the semantic diff with the snapshot just before in the index, only when it
can belong to the same playthrough (same Honour Mode setting, no more play time). Quest step
texts are game text: they are written only with `include_texts`.

`POST /api/campaigns/{c}/export/preview` `{snapshot_id, lang?, include_texts}` returns the Markdown and both
targets (`relative`, absolute `path` or null without `export_dir`, `exists`). `POST /api/campaigns/{c}/export`
takes the same body plus `overwrite` and returns the written paths; the note is written through a
temporary file. Errors: `snapshot_not_found` (404), `snapshot_not_extracted`, `no_export_dir`,
`export_exists` with `path` (409), `folder_not_writable`, `campaign_config_unreadable`.

### Session exports (`bg3chronicles.export.session`, M2-12)

A session's exports go under `export_dir`, with folder names and labels in the journal's
language (`Diario campagna/Trascrizioni`, `Cronache`, `Racconto`, `Salvataggi` in Italian):

```
<export_dir>/Campaign journal/Transcripts/<date> Session NN - Transcript.md
<export_dir>/Campaign journal/Transcripts/<date> Session NN - Transcript.srt
<export_dir>/Campaign journal/Chronicles/<chronicle name>.md      # names as in the journal
<export_dir>/Campaign journal/Story/<chapter name>.md
<export_dir>/Campaign journal/Saves/...                            # the M1-19 note of "after"
<export_dir>/Campaign journal/HTML/<date> Session NN[ - label].html
<export_dir>/Campaign journal/Campaign log.md                     # one row updated (M2-13)
```

- **Transcript:** the merged, corrected transcript, also without drafts: a frontmatter (`tags`,
  `session`, `date`), links to the chronicle and the chapter when they exist, then one list
  item per line, `` - `h:mm:ss` **Player:** text ^L0123 ``, whose Obsidian block id is the
  line's id. The `.srt` has each line as `Player: text`.
- **Chronicle:** the chosen version (default the latest), with every transcript id in a
  citation group linked to its block: `[L0123, F07]` becomes
  `([[<transcript note>#^L0123|L0123]], F07)`. Ids the transcript doesn't have stay as text.
- **Chapter:** as written. **Saves:** the M1-19 note of the session's `snapshot_after`, with
  the portraits and a copy of `state.json`, without game texts.
- **HTML:** one standalone file (no scripts or outside resources, light and dark themes) with
  the chronicle and the chapter, wikilinks as their label.
- **Campaign log** (`bg3chronicles.export.registry`, M2-13; `Registro della campagna.md` in
  Italian): the session's row in the first table under the heading `Sessions`/`Sessioni`
  (levels 1–3). Columns are matched by header in either language (`#`, `Date`/`Data`,
  `Place`/`Luogo`, `Transcript`/`Trascrizione`, `Chronicle`/`Cronaca`, `Narrative`/`Racconto` (or `Chapter`,
  as the app wrote until v0.3),
  `Save`/`Salvataggio`, …); others keep their cells. The row with the session's number is
  updated, else a row is inserted in number order. A cell the app has no value for keeps what it
  had (`n.d.`/`n/a` in a new row). Links go to the notes this export makes when they can be
  made; pipes are escaped, wikilink aliases included. A missing log is created with a
  frontmatter, a title and the table; a log without the section gets it at the end; line
  endings are kept. Its file is updated in place, so it never counts as existing; `change` says
  `created`, `added`, `updated` or `unchanged`, and the preview is the section.

Discord posts: the chapter, or the chronicle without its citations, with no frontmatter, rules
or wikilinks, cut into posts of at most 2000 characters between paragraphs, then lines,
sentences, words.

`GET /api/campaigns/{c}/sessions/{id}/export?cronaca=&racconto=` returns `export_dir`, `language`, the drafts
used, every item (`item`, `available`, `missing` as an error code, `files` as targets,
`preview`, `change` for the log; targets also carry `merge`) and `discord` (posts per kind
with a draft). `POST /api/campaigns/{c}/sessions/{id}/export`
`{items, overwrite, cronaca?, racconto?}` writes the chosen items and returns `written`; it
checks every target first and writes nothing if one exists without `overwrite`. Errors:
`no_export_dir`, `export_exists` (409), `export_unavailable` with `item` and `reason`,
`draft_not_found` (404), `folder_not_writable`, `registry_unreadable` (422).

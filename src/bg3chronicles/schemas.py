"""Schema versions of the JSON artefacts written by the core (ADR-001).

Bump a version only together with a migration and a test (CONTRIBUTING.md, "Rules").
"""

STATE_SCHEMA_VERSION = 1
STATE_TEXT_SCHEMA_VERSION = 2  # 2: adds ``items`` (see migrations.py)
DIALOGS_TEXT_SCHEMA_VERSION = 1
CHARACTERS_SCHEMA_VERSION = 1
PORTRAITS_SCHEMA_VERSION = 1
CAMPAIGN_SCHEMA_VERSION = 1
LEGACY_DIFF_SCHEMA_VERSION = 1
LOOKUP_SCHEMA_VERSION = 1
LOOKUP_CACHE_SCHEMA_VERSION = 1
SNAPSHOT_META_SCHEMA_VERSION = 1
SNAPSHOT_INDEX_SCHEMA_VERSION = 3  # 2: run_id (M2-16); 3: load_id, game time, origin (M3-01)
SEMANTIC_DIFF_SCHEMA_VERSION = 1
CONFIG_SCHEMA_VERSION = 2  # 2: the campaign library (M3-05)
SESSION_SCHEMA_VERSION = 2  # 2: interval and overrides, before/after derived (M3-01)
SESSION_INDEX_SCHEMA_VERSION = 2  # 2: derived values, keyed to the snapshots (M3-01)
RECORDING_SCHEMA_VERSION = 1
SESSION_DISMISSED_SCHEMA_VERSION = 1  # sessions/dismissed.json, the evenings not to propose (M3-17)
CHRONICLE_SCHEMA_VERSION = 1  # events/<session id>/chronicle.jsonl, its header line (M3-08)
TRACK_TRANSCRIPT_SCHEMA_VERSION = 1
TRANSCRIPT_SCHEMA_VERSION = 1  # the merged transcript.json (M2-05)
TIMELINE_SCHEMA_VERSION = 1  # sessions/<id>/timeline.json (M2-07)
# events/index.jsonl, meta.json and diffs/ of the campaign (M3-09), rebuilt when it changes;
# 2: downs from the DOWNED status, lines of overlapping fights (M4-06)
EVENTS_SCHEMA_VERSION = 2
CORRECTIONS_SCHEMA_VERSION = 1  # sessions/<id>/transcript/corrections.json (M2-06)
HIGHLIGHTS_SCHEMA_VERSION = 1  # sessions/<id>/highlights.json, what the user kept (M4-09)
STYLES_SCHEMA_VERSION = 2  # styles.json next to config.toml (M4-15); 1 was the campaign's
STYLE_CHOICE_SCHEMA_VERSION = 1  # journal/style.json of the campaign (M4-15)
DRAFTS_SCHEMA_VERSION = 1  # sessions/<id>/drafts/drafts.json and material files (M2-09)

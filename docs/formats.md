# Output formats

Every JSON artefact written by the core carries `schema_version` (constants in
`src/bg3chronicles/schemas.py`). Changing a shape means bumping the version, adding a migration
and a test.

## Save extraction (`bg3chronicles.save`)

| File | Content | Shape |
|---|---|---|
| `state.json` | party, quests, flags, inventories, dialog log with rolls, `ecs` block (sheets, approval, deaths, calendar, supplies); with lookup tables also `inventory_names`, `quest_titles` | object, `schema_version` first, then the legacy keys in the legacy order |
| `state_text.json` | quest titles and step texts (game text, local only) | `{"schema_version": 1, "quests": {<quest id>: {...}}}` |
| `dialogs_text.json` | last dialogs with every line and who chose it (game text, local only) | `{"schema_version": 1, "dialogs": [...]}` |

Formatting: UTF-8, `indent=1`, `ensure_ascii=False`, LF, no trailing newline (as the legacy tool).
The two text files were a bare object and a bare list in the legacy tool: the envelope is the
only structural change (ADR-011).

`legacy_diff()` reproduces the legacy `diff.json` (`--prev`), plus `schema_version`.

## Lookup tables (`bg3chronicles.lookup`)

One JSON per table, compact separators, same content as the legacy `build_lookup.py`.
`schema_version` lives in `_meta.json` (with build time and source sizes), not in the tables,
which are plain id → record maps.

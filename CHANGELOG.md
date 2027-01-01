# Changelog

All notable changes to BG3 Chronicles. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/) (0.x: anything may still change).

## [Unreleased]

### Added

- **Sessions:** a play session ties together the snapshots before and after an evening of play,
  proposed from the latest two; number, title and day can be changed, and the session links to
  the comparison of its snapshots. Recording, transcript and journal will join it in the next
  versions. Also from the command line: `bg3c session list|new|show|delete`.
- **Recording:** import the Craig zip of the voice call into a session, from the session page or
  by dropping it on the window; the tracks are copied into the campaign folder and each one is
  matched to its player by Discord name, which you can correct and remember for the next
  sessions. Also `bg3c session recording` and `bg3c session assign`.
- **Transcription:** the recording is transcribed on your PC with Whisper (faster-whisper),
  on an NVIDIA graphics card when there is one, else on the processor. The model (1.6 GB by
  default) and, for NVIDIA cards, the cuBLAS library are downloaded once, the first time; the app
  goes online only then. A stopped transcription continues where it was. Model, device and audio
  language are in Settings; also `bg3c session transcribe`.
- **Optional transcription:** the speech recognition engine is no longer in the installer, which
  stays as small as before (about 70 MB installed instead of 310). Turn transcription on in the
  first-run wizard, in Settings or on a session page: the engine (about 90 MB), the model and,
  for NVIDIA cards, cuBLAS are downloaded in one go; **Remove transcription** deletes them all.
  Also `bg3c engine install|remove|status`.
- **Whole conversation:** once every track is transcribed, the session page shows them merged
  in time order, each line with its player; the lines Whisper invents over silence (subtitle
  credits, video goodbyes, loops, repeats) are left out and listed apart. Long segments are
  split at pauses. Also `bg3c session transcript`.
- **Session timeline:** the transcript, the saves and the game's dialogs on one timeline, in
  the time of the recording; dialog times are estimated from the game time of the save after
  the session. For now from the command line: `bg3c session timeline`.
- **Transcription glossary:** Whisper receives the names of players, characters and the
  people and places met in the game, so it spells them better; on the campaign page you can
  add names or leave some out.
- **Who writes the journal:** Settings → Writing the journal chooses the language model that
  will write the session journal: Claude (Anthropic), OpenAI, a model on your PC with Ollama, or
  a prompt package to paste into any chat. API keys go into the Windows Credential Manager;
  prices per million tokens are shown with the date they were checked, and **Test the connection**
  checks the key or the address for free. The app goes online for this only when you ask for a
  journal. Also `bg3c llm status|use|key|check`.
- **Session journal:** the session page writes the journal with the chosen language model: a
  **chronicle** whose every point cites the transcript line or save fact it comes from, then a
  comic prose **chapter** from it. Before sending you see the material, the model and the most it
  may cost, and a paid model asks for confirmation; the text appears while it is written. Every
  run is a new version in the session's `drafts` folder. The journal language (Italian or
  English) is a campaign setting, separate from the interface. Long sessions are summarised in
  blocks when they don't fit the model. With the prompt package, prepare the folder and import
  the reply. Also `bg3c session write|drafts|package|import`.
- **Sources of the chronicle:** each chronicle draft shows how many of its points cite a
  transcript line or a save fact (the goal is 90 %); reading it lists the points without
  sources and the ids the model made up. Also `bg3c session sources`.
- **Export a session:** from the session page, into the campaign's export folder (an Obsidian
  vault): the corrected transcript as a note, one entry per line with its id, and as subtitles
  (SRT), even without the journal; the chronicle, whose sources become links to their line in
  the transcript note; the chapter; the save note; a single HTML page with chronicle and chapter
  to send to whoever wasn't there. Each export shows its files, whether they exist, and a
  preview before anything is written. The chapter or the chronicle can also be copied as
  Discord posts of at most 2000 characters, cut between paragraphs. Also `bg3c session export`.
- **Campaign log:** the export also adds or updates the session's row in the Sessions table of
  the campaign log (`Campaign log.md` in the journal folder, created if missing), with the date,
  the place and links to the chronicle, the chapter and the save note. Only that row changes:
  the rest of the log, edited by hand, stays as it is.
- **Review the journal:** the chronicle and the chapter side by side, any version of each. A
  click on a chronicle point or on an id shows the transcript line it cites (with its audio and
  a link to the transcript) or the fact from the saves. Rewrite a single section with the model,
  saying what to change, after seeing the cost; edit the Markdown by hand. Every change is a new
  version, and the chronicle's sources are checked again. Also `bg3c session edit` and
  `bg3c session rewrite`.
- **Read and correct the transcript:** a page for the whole conversation, each player with a
  colour, with the recording's audio: click a line's time to hear it, the line playing is
  highlighted and followed. Search the text, replace a word or a name everywhere (whole words,
  any case, with the count first) and correct single lines. Whisper's text is kept: every
  correction can be undone, and the timeline and the journal read the corrected text. Craig's
  AAC tracks are rewritten once for the player, so a click lands on the right second. Also
  `bg3c session replace` and `bg3c session line`.
- **Playthrough of each save:** snapshots remember which playthrough their save belongs to (the
  game's `GameSessionID`, read again from older snapshots' copies when the campaign opens), and
  the campaign remembers its own (**Campaign → Playthrough**, proposed from the first snapshot).
  Saves of another playthrough get an **Other playthrough** badge in the save browser and a
  warning with party leader and date when imported (they are imported all the same); the session
  proposal and the export's "what changed" leave them out. The session proposal now starts from
  the previous session's "after" snapshot.
- Errors of a background job (such as a recording that is already in another session) are now
  shown with their own message.
- **Campaign library:** a **Library** page lists your campaigns with the screenshot of their
  latest save as cover, the number of snapshots and when you last opened them. Create a campaign
  in a new folder, add an existing one, open another one without restarting (every page then
  shows only its data), archive the ones you no longer play or remove them from the list: their
  folders always stay on disk. The app opens the last campaign at start, the library when there
  is none. Also `bg3c library list|open|archive|restore|remove`.
- **Jobs of every campaign:** a transcription, an import or a journal started in one campaign
  goes on when you open another, and its result ends up in the campaign where it started. The
  sidebar lists every job running in the app with its campaign and session, and can cancel it.
  On the command line `--campaign` also takes a campaign of the library by id or name.
- **Chronicle log:** the session page imports what the Chronicle mod recorded in the game that
  evening (every load of the game is a separate log), read from the game's folder and never
  changed there. The session shows the combats, kills, downs, deaths and level-ups, each character
  matched to its player, and the log's times sharpen when the session was played. Also
  `bg3c session chronicle`.
- **Chronicle mod 0.3.0** (`legacy/BG3Chronicle/Chronicle.lua`): records leaving the game,
  writes its last lines to disk within 20 seconds even when nothing happens, and notes the game
  engine's clock at every save and every 5 minutes, to estimate game time between saves. The
  save's own game time cannot be read from the mod.
- **Evenings without a session:** the Sessions page lists the evenings of play that no session
  holds yet, worked out from the saves (one load of the game is one sitting, even across a long
  pause) and the Chronicle logs; one click creates the session, with its logs. When the app
  guessed the evenings wrong, the session page merges another session into this one or splits
  it at a time. Also `bg3c session proposals|merge|split`.
- **Dismiss an evening:** an evening that should not become a session (a lone save, a test log)
  can be dismissed from the Sessions page and is no longer proposed, also after a restart; the
  dismissed evenings are listed apart and can be restored. An evening that gains a save or a log
  is proposed again. Nothing is deleted. Also `bg3c session proposals --dismiss|--restore KEY`
  and `--dismissed`.
- **Campaign events:** one index of what happened in the campaign, for the coming timeline:
  quests, level-ups, deaths, combats, kills, rolls in dialogs, approval changes, rests and more,
  from the differences between saves and from the Chronicle logs, with the same fact seen by
  both counted once at the log's exact time. Each event has its session, its characters and
  players, and a salience from 1 to 3. What a reload undid (closing the game after a lost fight)
  is kept apart as undone. For now from the command line: `bg3c events list|rebuild`.
- **Campaign timeline:** on the Campaign page, one line with the sessions, the saves and the key
  events, about a month at a time, in real time or game time. Filters by kind of event, the undone
  attempts on a branch of their own, details on hover or keyboard focus; a click opens the session.
- **Recap:** the Campaign page opens on where the story stands: the screenshot of the latest save
  with its area, game day and time played, the party with portraits, levels and classes,
  "Previously on" from the last session's cronaca (or, without one, its key events), the open
  quests, and shortcuts to the session, the comparison of its saves, its export and the snapshot.
- **Session lanes:** a click on a session of the campaign line opens it below, minute by minute:
  who was speaking, dialogs and rolls, combats, quests and progress, saves and rests, with the
  minor events too (every dialog, short rests, items picked up). Zoom down to a minute, details on
  hover, and the players' audio from any point, all tracks together, each one mutable.
- **Moment inspector:** a click on an event or on any point of the session lanes (or Enter on
  it) opens that moment below them: the nearest snapshot and what changed since the one before,
  the events within five minutes, a minute of transcript before and after with its audio, and
  the claims of the cronaca that cite those lines; with links to the snapshot, the comparison,
  the journal and the transcript.
- **In game:** with the BG3Chronicle logger installed, the campaign page follows the game while you
  play: the combat under way, kills, downs and deaths, the latest events and the last save. A
  session that already has the evening's log follows it too, without importing it again.
  When the log says that the game is saving, the capture of the Honour Mode slot watches closely.
- **Is the logger recording?** When the game is running and the event logger is missing or not
  started, the app says so within two minutes on every page, with the console line ready to copy;
  if it goes quiet later, within a few minutes. It can be turned off in Settings.
- **Logger and game patches:** `bg3c logger check-signatures SAVE` tells, from a save written after
  a game patch, which events the BG3Chronicle logger listens to are gone or have other parameters,
  and what the log loses. The session page and `bg3c session chronicle` say when a log was written
  by a logger the app does not know, or a newer one.
- **Chronicle mod 0.4.0:** notes the versions of the game and of the Script Extender, and listens to
  dice rolls with the parameters the game really has (before, no roll was ever recorded). It also
  writes the party's hit points at every change, which tells how much each spell healed. Copy the
  new `Chronicle.lua` over the old one; older logs are read as before.
- **Logger assistant:** Settings → Set up the logger walks the host through the event logger: game,
  Script Extender (from its official page; the app never downloads it), the `Chronicle.lua` script,
  the console, the line to paste after every load, and what crossplay friends need (nothing). The
  app installs and updates the script and turns the console on, only on a click and with the game
  closed, keeping a copy of any file it replaces. Or choose **I'll do it myself**: the app writes
  nothing, shows what to copy and where, and checks the result. Also `bg3c logger status|install`.
- **Fights and statistics:** with a Chronicle log, the session page shows the evening's MVP, strongest
  hit, who went down most, a table per character (kills, damage, healing, misses, downs, deaths,
  friendly fire) and every fight with its enemies. The chronicle gets a section on the fights, written from
  those numbers and citing them. The MVP counts healing beside kills and damage, for as much as it
  gave back of the damage taken. Fights replayed after a reload are marked and not counted twice.
- **Highlights:** with the chronicle, the model proposes up to five moments of the evening, funny,
  epic, dramatic or disastrous, each with its sources. On the review page you keep, retitle or
  discard them; or add your own on any instant of the session timeline, even with the AI off. Those
  you keep are stars on the campaign timeline, with a filter by tag, and appear in the recap and in
  the next session's prompt. Rewriting the journal never changes them.
- **More for the journal to write from:** the chronicle and the narrative now also receive the game's
  log in short rows, who did what to whom in every fight, who went down and who got them up, loot,
  rests and quests, each row citable (`E042`) and shown on the review page. With more than one save in
  an evening, every change says between which moments it happened. Only deaths that the log or the
  table confirms reach the model, and dialogs without a speaker get their name from who spoke in them,
  or say it is unknown. Models on your PC get a shorter version. A run costs a little more; the
  estimate includes it.
- **Journal styles:** choose the tone the journal is written in. The ironic chronicler is the one from
  before; there are also a wry storyteller, half serious and half ironic, with footnotes, Volo, who
  turns the evening into one of his travel guides with Elminster's notes, a sober one and a serious epic
  one. Under Settings → Journal styles, duplicate any of them or make a new one, for every campaign:
  tone, narrator, narrative length, quotes, swearing, running gags, spoilers and your own instructions.
  Each campaign has its style, a single draft can use another, and every draft says which one wrote
  it. The whole prompt can be read and copied before sending it.
- **Editable prompts:** in a style of yours you can rewrite the instructions the model gets, passage by
  passage: all of them for the narrative; for the chronicle all but those that keep its sources
  checkable. A passage you changed is marked, can be restored, and tells you when the app's original
  changes. The app itself now writes the narrative's properties and its link to the chronicle.
- **Facts on demand:** `bg3c facts` answers from the saves and the logs, without AI: approval and since
  when, romances, party, quests, outcomes, deaths and fights at any moment of the campaign, each with
  its sources.
- **AI clients (MCP):** ask about your campaign, or have a journal written, from an assistant you
  already use, such as Claude Desktop or Claude Code, with your subscription there and no API key. Off
  until you allow it in Settings → AI features → AI clients, which says what leaves your PC and to whom.
  The client reads campaigns, sessions, journals, transcripts and facts, with their sources; it can only
  write new journal drafts, with citations checked, for you to review. Also `bg3c mcp on|off|status`.

### Changed

- **Comparing saves, JSON side by side:** equal lines stay on the same row, with a blank where a
  save lacks the line, and the two sides scroll together. **Scroll together** turns that off; the
  choice is remembered (`compare_sync` in `config.toml`).
- **"Chapter" is now "Narrative"** where the app names the kind of note written from the chronicle.
  A single one is still a chapter: file names, properties and links stay, and notes and campaign
  logs exported before are updated in place.
- **AI switch:** the features that use a language model are behind one switch in Settings → AI
  features (`bg3c llm on|off`), off on a new install and on for whoever already used one. Off,
  nothing calls a model or offers to; settings, keys and journals stay.
- The light or dark theme, the grid or list of saves and the reminder accepted before the first
  recording are remembered after closing the app; before, every start forgot them.
- Quest titles on the timeline come from the saves' texts: before, real saves showed the quests'
  ids.

- The list of recent campaigns in `config.toml` (`recent_campaigns`, at most 8) becomes the
  campaign library (`[[campaigns]]`, schema 2); the old list is converted the first time the app
  starts. Opening a campaign folder moves from the **Campaign** page to the **Library**.
- The local API names the campaign in the address: what belongs to a campaign moves under
  `/api/campaigns/{id}/…` (snapshots, sessions, events, diff, export, saves, recap, config) and
  the old addresses of the open campaign are gone. Jobs carry their campaign and session.
- **When a session was played:** a session now knows its hours of play, from the recording or,
  without one, from the saves of that evening, and the snapshots before and after it follow from
  them: "after" is the last save made while playing (or within 15 minutes of the end), "before"
  the last one saved earlier. They update by themselves when a recording or a save is added. You
  can still choose either by hand on the session page; **Automatic** goes back to the rules.
  Existing sessions keep their snapshots: their files are converted when the campaign opens, and
  the old version is kept beside them as `session.v1.json`.
- **Stopping a transcription:** «Cancel» on the transcript card now asks first, and the card
  finds a transcription still running after you leave the session page and come back, so it can
  be followed and stopped. Stopped, the card is as before: finished tracks are kept and the next
  run does only the rest.

### Fixed

- **Downs** were wrong: always 0 on the session page, and only the deaths on the timeline and the In
  game card. They now count every time a party member drops to 0 hit points.
- Two pages asking for the sessions at the same moment could end in an error on Windows, when both
  rebuilt the index.

## [0.1.0] - 2026-12-05

First public preview, milestone "Save Insight": read your Baldur's Gate 3 saves, keep a
snapshot of each session and see what changed. Tested on game version 4.1.1.

### Added

- **Save browser:** every save of the game, newest first, as a grid or a list, with thumbnail,
  level, location and Honour Mode marker; filters for Honour Mode and the other modes. A save
  someone sent you is imported by dropping its zip on the window.
- **Snapshots:** importing copies the save into the campaign folder (hashed while copying) and
  extracts from the copy: party with classes, levels, HP and abilities, character portraits,
  quests, companion approval, inventory, flags, dialogs with their rolls, waypoints, days
  passed. Snapshots can be regenerated from their copy (for example after building the game
  tables or after an update of the app), reimported, and deleted to the Recycle Bin.
- **Compare:** what changed between two snapshots: quests completed and new steps, level-ups,
  items gained and lost, approval, flags, deaths, days passed; summary on top and a filter.
- **Obsidian export:** a "Save state" note per snapshot in English or Italian, with front
  matter, the party (optionally with portraits), notable equipment, what changed since the
  previous snapshot of the same playthrough, quests, dialog log and approval. Game texts stay
  out unless asked for.
- **Campaign settings:** players, their characters and companions, export folder.
- **First-run wizard:** finds the game on Steam and GOG, picks the language of the game texts,
  builds the game data tables from the installed game (once per game version) and opens a
  campaign folder.
- **Command line** (`bg3c`, from a development checkout): setup, campaign, saves, snapshot
  import, regenerate and delete, diff and export.
- **Interface in English and Italian**, switchable in Settings without restarting.
- **Per-user installer** (no administrator rights) and portable zip. Uninstalling keeps
  configuration, tables and campaigns.
- README, quick guide with FAQ in both languages, and an About card with the disclaimer.
- Logo (light and dark variants in the sidebar) and application icon for the window, the
  executable, the installer and the page.

### Safety

- Saves and the game installation are only read; everything is extracted from a copy.
- No network access: the window talks only to a local server on `127.0.0.1` with a token.

[0.1.0]: https://github.com/Nabarb/bg3-chronicles-app/releases/tag/v0.1.0

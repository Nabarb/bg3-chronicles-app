<img src="packaging/icon/bg3c_icon.svg" alt="" width="96" align="right">

# BG3 Chronicles

*[Leggi in italiano](README.it.md)*

A desktop app for Windows that reads your Baldur's Gate 3 saves, keeps a snapshot of each play
session and shows what changed between two of them: quests, levels, approval, items, flags,
dialogs and rolls. It can write each snapshot as a Markdown note for an Obsidian vault.

It is made for co-op campaigns played in sessions, Honour Mode included, but works for any
playthrough.

> A fan project, not affiliated with or endorsed by Larian Studios or Wizards of the Coast.
> Baldur's Gate 3 is a trademark of its owners.

![The save browser](docs/img/it-saves.jpg)

## What it does

- **Save browser:** every save of the game, newest first, with thumbnail, level, location and
  Honour Mode marker. Saves received from a friend can be imported by dropping their zip on the
  window.
- **Snapshots:** importing a save copies it into your campaign folder and extracts its state:
  party (portraits, classes, levels, HP, abilities), quests, companion approval, inventory, flags,
  dialogs with their rolls, waypoints, days passed.
- **Compare:** what changed between two snapshots, with a summary on top and a filter.
- **Obsidian export:** one note per snapshot, in English or Italian, with front matter and a
  "what changed" section.
- **Sessions:** an evening of play tied to the snapshots before and after it, with the Craig
  recording of the Discord call.
- **Transcription on your PC:** Whisper, on an NVIDIA card when you have one; read and correct the
  whole conversation with the audio alongside.
- **Session journal (optional):** a chronicle whose every point cites its source and a comic
  chapter, written by the language model you choose (Claude, OpenAI, Ollama on your PC, or a
  prompt package for any chat), reviewed side by side and exported to Obsidian or Discord.
- **CLI:** the whole flow without the window (`bg3c`), for scripts and for people who prefer a
  terminal.
- Interface in English and Italian; game texts in any language the game ships.

| Snapshot | Compare |
| --- | --- |
| ![Snapshot party](docs/img/it-snapshot.jpg) | ![Compare](docs/img/it-compare.jpg) |

## Install

1. Download `BG3Chronicles-<version>-setup.exe` from the
   [Releases](https://github.com/Nabarb/bg3-chronicles-app/releases) page.
2. Run it. It installs for your user only and does not ask for administrator rights.
3. Start **BG3 Chronicles** from the Start menu. A short wizard asks for the game folder (found
   by itself on Steam and GOG), the language of the game texts, builds the game data tables
   (a few minutes, once per game version) and asks for a campaign folder.

A portable zip is published next to the installer. Windows 10 or 11 with WebView2 (already
present on current systems) is needed. Transcription is optional and takes about 2 GB more when
you turn it on.

The [quick guide](docs/guide.en.md) goes from installing to the first comparison step by step,
with an FAQ.

## Your saves are safe

- Saves and the game installation are **only read**. A save is copied into the campaign folder
  before it is opened, and everything is extracted from the copy.
- **Everything stays on your PC.** No account, no telemetry, no updates checked in the
  background. Transcription is optional: the app goes online only when you turn it on (first
  start or Settings) or ask for another model. It then downloads the speech recognition engine
  (about 90 MB of Python packages from PyPI), the Whisper model from Hugging Face and, on NVIDIA
  graphics cards, the cuBLAS library from PyPI, all pinned to a version and checked by SHA-256.
  Recordings and transcripts stay local. The journal is written by the language
  model you choose: with Claude or OpenAI the session's material goes to them, and only when you
  ask for a journal; with Ollama it stays on your PC; or the app writes a prompt package you paste
  into any chat. API keys stay in the Windows Credential Manager. The window talks only to a
  local server bound to `127.0.0.1` and protected by a token.
- Deleting a snapshot sends its files to the Recycle Bin; the original save is never touched.

## Command line

The `bg3c` command runs from a development checkout (see Development below) with `uv run bg3c`;
the installed app is the window only, for now. In the examples, `bg3c` stands for `uv run bg3c`.

```powershell
bg3c setup --game "C:\Program Files (x86)\Steam\steamapps\common\Baldurs Gate 3" --game-language English
bg3c campaign "C:\Users\me\Documents\BG3 campaign"
bg3c saves --honour
bg3c snapshot import HonourMode --label "Session 05"
bg3c session new               # a play session with the last two snapshots
bg3c session recording 2026-12-03_s04 craig.zip   # its Craig recording
bg3c engine install                               # turn transcription on (engine and model)
bg3c session transcribe 2026-12-03_s04            # transcribed on this PC (Whisper)
bg3c session transcript 2026-12-03_s04            # the whole conversation, in time order
bg3c session timeline 2026-12-03_s04              # with the saves and the game's dialogs
bg3c session replace 2026-12-03_s04 Lazel "Lae'zel"  # correct a name everywhere
bg3c llm use anthropic                            # who writes the journal
bg3c llm key anthropic                            # API key, into the Credential Manager
bg3c llm check                                    # free connection test
bg3c session write 2026-12-03_s04                 # the chronicle and the chapter
bg3c session drafts 2026-12-03_s04                # every version written
bg3c session sources 2026-12-03_s04               # which claims cite their sources
bg3c session rewrite 2026-12-03_s04 racconto.v001.md 3 --note "shorter"  # one section again
bg3c session export 2026-12-03_s04                # transcript, journal, HTML into the vault
bg3c diff                      # the last two snapshots
bg3c export --print            # the note of the latest snapshot
```

`bg3c --help` and `bg3c <command> --help` list every option. The CLI speaks the interface
language set in the configuration.

## Where your data lives

| What | Where |
| --- | --- |
| Configuration | `%APPDATA%\BG3Chronicles\config.toml` |
| Game data tables | `%LOCALAPPDATA%\BG3Chronicles\lookup` |
| Snapshots, notes | the campaign folder you choose |

Uninstalling removes the program only: configuration, tables and campaigns stay.

## Development

Windows or Linux, nothing installed system-wide: `uv`, Python and Node live inside the
repository. From the repository root, in PowerShell:

```powershell
. .\scripts\dev.ps1          # dot-source: puts the repo-local uv on PATH for this shell
uv sync
uv run pytest
cd frontend; uv run npm ci; uv run npm run build; cd ..
uv run bg3c gui
```

Git Bash: `source scripts/dev.sh`. `CONTRIBUTING.md` lists every command (lint, types, typed API
client, golden tests, packaging) and `docs/formats.md` describes the extracted files.

License: MIT.

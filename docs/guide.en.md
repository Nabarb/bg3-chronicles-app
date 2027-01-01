# Quick guide

*[Italiano](guida.it.md)* · back to the [README](../README.md)

From installing BG3 Chronicles to your first comparison between two sessions, in about ten
minutes. You need Windows 10 or 11 and Baldur's Gate 3 installed (Steam or GOG).

## 1. Install

1. Download `BG3Chronicles-<version>-setup.exe` from the
   [Releases](https://github.com/Nabarb/bg3-chronicles-app/releases) page.
2. Run it. It installs for your user only, without administrator rights. Windows SmartScreen
   may warn about an unknown publisher: choose **More info** and then **Run anyway**.
3. Leave **Launch BG3 Chronicles** ticked at the end, or open it later from the Start menu.

## 2. First start

A wizard walks you through five steps. Every choice can be changed later in **Settings**.

1. **Welcome:** what the app does and what it never does (it never changes your saves).
2. **Game:** the game folder is found by itself on Steam and GOG. Change it only if you play
   another copy; the folder you choose must contain `bin` and `Data`.
3. **Game texts:** the language for quest titles, item names and dialogs. It can differ from
   the interface language.
4. **Tables:** press the button to build the game data tables. They turn the codes in the
   saves into names and take a few minutes, once per game version. You can skip this and build
   them later from Settings: until then you see internal codes instead of names.
5. **Campaign:** choose a folder for this campaign, for example
   `Documents\BG3 campaign`. An empty folder starts a new campaign; it is created if it does not
   exist. Snapshots and notes live there. Campaigns you already have show up below the field.

Press **Go to the saves**.

## 3. Take your first snapshot

The **Saves** page lists every save of the game, newest first.

1. In **Session label for imports**, type a name for what you just played, for example
   `Session 01`.
2. Press **Import** on the save you want. The app copies the save into the campaign folder and
   extracts its state from the copy; a progress bar shows the phases.
3. When it is done the save shows **Imported** and the snapshot opens from the **Snapshots**
   page.

![Saves](img/it-saves.jpg)

The snapshot has one tab per topic: party, quests, approval, inventory, flags, dialogs (with
rolls), world, raw JSON and export.

**Honour Mode capture.** If the app stays open while you play, every Honour Mode save becomes a
snapshot of the campaign that follows that playthrough on its own: it shows in the jobs panel as
**Save capture**. A new campaign takes the first save if it is the open one. Turn it off per
campaign with the switch on its card in the campaigns page. Captured snapshots are never deleted
automatically: about 25 MB each, 4–5 per session.

**Playthroughs without a campaign.** The campaigns page proposes the playthroughs in the save
folder that no campaign follows, with party leader, dates and cover: give one a new campaign, or
one that has no playthrough yet, and its newest save becomes the first snapshot; or dismiss it.
On the **Saves** page a save of another campaign's playthrough shows that campaign and imports
there with one click.

![Snapshot](img/it-snapshot.jpg)

## 4. Your first comparison

You need two snapshots. Play a session (or pick an older save), then import the new save with a
new label, for example `Session 02`.

Open **Compare**. It proposes the last two snapshots; change **A (before)** and **B (after)**
if you want others, or swap them with the arrows. On top you see the summary (quests completed,
level-ups, items, flags, deaths, days passed), below every change grouped by topic. Type in the
filter to find one quest, item or character. **JSON side by side**, at the bottom, shows the raw
data of both saves with equal lines on the same row; untick **Scroll together** to move each side
on its own.

![Compare](img/it-compare.jpg)

That's it. After each session: import the latest save with the session label, then compare.

## 5. Optional: Obsidian notes

In **Campaign** set an **Export folder**, for example your vault. In a snapshot, the
**Export** tab shows a preview of the note and writes it with **Write to the vault**. Game texts
(quest step descriptions) are left out by default, so the note can go in a shared vault;
tick **Include game texts** for a private one. With **Include the portraits** (on by default)
the party's portraits are copied next to the note and shown above the party table.

## 6. Optional: the event logger

The logger writes down fights, kills, level-ups and saves while you play. Only the **host** needs it,
on PC; friends install nothing, on PS5 either, and nothing is added to the mod list.

**Settings → Set up the logger** shows the steps and what your PC already has:

1. **The game** is found by the app.
2. **Script Extender** (by Norbyte) comes from its
   [official page](https://github.com/Norbyte/bg3se/releases): with the game closed, copy `DWrite.dll`
   from the zip into the game's `bin` folder, then start the game once. The app does not download it.
3. **Install the script** copies `Chronicle.lua` into Script Extender's folder. When a new version of
   the app brings a newer script, the same button updates it.
4. **Open it with the game** turns the Script Extender console on (`CreateConsole` in
   `ScriptExtenderSettings.json`; your other settings stay). Without it, Ctrl+F12 opens the console.
5. **After every load**, in the console: Enter, `server`, Enter, then paste the line from **Copy the
   line** and press Enter. `[Chronicle]` with the version means it is writing.

If you would rather not let the app write in the game's folders, choose **I'll do it myself** at the
top of the page: it opens the folders and tells you what to copy, then checks the result.

Otherwise the app writes only when you click, never while the game is running, and keeps the file it replaces
next to the new one (`.bak`). To undo everything, take `DWrite.dll` out of the `bin` folder.

## FAQ

**Does it work with Honour Mode?**
Yes. Honour Mode keeps one save that the game overwrites at every save, so import it at the end
of each session: the snapshot keeps its own copy. Snapshots from Honour Mode wear an
**Honour** marker. Before deleting one, the app reminds you that its copy may be the only one
left.

**Can it damage my saves or my game?**
No. Saves and the game installation are only read (the one exception, if you ask for it, is
[setting up the event logger](#6-optional-the-event-logger): two files, never a save). A save is copied first and everything is
read from the copy; the app never writes in the game's folders. Deleting a snapshot sends its
copy to the Recycle Bin and leaves the original save alone.

**Does it send anything over the internet?**
No. There is no account and no telemetry. The app goes online in one case only, when you ask
it to: turning transcription on downloads the speech recognition engine from PyPI (about 90 MB),
the Whisper model from Hugging Face (1.6 GB for the default model) and, on an NVIDIA graphics
card, NVIDIA's cuBLAS library from PyPI (530 MB), once. Recordings and transcripts never leave
your PC, unless you choose Claude or OpenAI to write the journal: then, when you ask for a
journal, the session's material goes to them. The same goes for an AI client, if you allow one: what
it reads goes to the company behind its model. The window talks only to a server inside the app,
on `127.0.0.1`, protected by a token.

**Which language model should write the journal?**
The features that use a language model are off until you turn them on in **Settings → AI
features**; if you already used one they stay on. Turned off, the app calls no model and hides
what would use it, while your settings, keys and journals stay; transcription works either way.
Once on, the same page offers four choices. **Claude** (Anthropic) and **OpenAI**
write the best text and cost a little per session: the settings show the price per million
tokens, and before sending the app tells you how much it may cost. They need an API key: from
the Claude Console (platform.claude.com) or platform.openai.com; paste it in the settings, it is
kept in the Windows Credential Manager and never shown again. **Ollama** runs a model on your PC
(install it from ollama.com, then `ollama pull` a model and write its name): free and private, but
slower and less fluent. **Prompt package** needs nothing: the app writes the instructions and the
material into a folder, you paste them into the chat you prefer and paste the reply back.
**Test the connection** checks the key or the address without paying for anything.

**Can I use the assistant I already pay for?**
Yes, if it supports MCP servers on your PC, as Claude Desktop and Claude Code do. In **Settings → AI
features → AI clients**, allow it and follow the instructions to connect it. Then ask, for example, who
has the most approval with Shadowheart and since when, or to write the journal of a session: the
draft appears in the session's review with its citations checked. The client can read every campaign
in your library, transcripts included, and what it reads goes to the company behind its model. It
can only write new drafts. It is asked not to spoil the story, but a model may know the game anyway.
Close the client before updating the app.

**How is the journal written?**
On the session page, **Journal** shows what the model will receive (the session's facts from
the saves and the game's log, the transcript, the previous session's chronicle), with whom it will be written and
the most it may cost; a paid model asks before sending. It writes the **chronicle** first, a
factual account where each point cites the transcript line, the save fact or the log row it comes from, then
the **narrative**, the session told in prose, written from the chronicle. Every run keeps a new
version: nothing is overwritten. Reading a chronicle shows how many of its points cite their
sources (the goal is 90 %), the points without any and the ids the model made up. The journal's language is a campaign setting, separate from the
interface's. A long session on a local model is summarised in blocks first. With the prompt
package, **Prepare the package** opens a folder: paste its files into any chat, paste the reply
into `risposta.md` and choose **Import the reply**.

**How do I review the journal?**
**Review and edit**, under the drafts, shows the chronicle and the narrative side by side, any
version of each. Click the marker of a chronicle point (● with sources, ○ without) or an id
such as `L0123`, `F07` or `E042`: the panel on the right shows the transcript line, who said it and
when, with a button to hear it and a link to the transcript, or the fact from the saves or the game's log.
**Rewrite**, beside a section's heading, has the model write that section again, optionally with
what to change, after showing the cost; **Edit** opens the note's Markdown. Either way the
result is a new version: nothing is overwritten, and the chronicle's sources are checked again.
With the prompt package the notes are edited by hand.

**Which snapshots does a session use?**
A session knows when it was played: from the recording, or without one from the saves of that
evening (the session page shows the hours). "After" is the last save made while playing, or
within 15 minutes of the end; "before" is the last one saved earlier. They follow by themselves
when you add a recording or import a save. To use another snapshot, choose it on the session
page (it is marked *chosen by hand*); **Automatic** goes back to the rules.

**What is the Chronicle log?**
If the host plays with the [event logger](#6-optional-the-event-logger) (Script Extender), the game writes down combats, hits,
kills, level-ups and saves while you play. On the session page, **Chronicle log** imports the
logs of that evening from the game's folder (it only reads them); the session then shows the
evening in numbers (MVP, from kills, damage and healing, strongest hit, who went down most, a table per character, every fight),
and the logs' times tell when it started and ended. While you play, the
Campaign page shows an **In game** card that follows the log on the PC of whoever hosts. If the game is running
and the logger is not recording, the app says so at the top of every page, with the line to paste;
the notice can be turned off in **Settings**. The journal gets those numbers too: the chronicle has a
section on the fights, with their sources.

**What are the highlights?**
The moments of the evening worth remembering. When it writes the chronicle, the model proposes up to
five, each with a tag (funny, epic, drama, fail) and its sources: on the journal's review page you
keep, retitle or discard them. You can also add your own, even without the AI: click an instant of
the session timeline, then **Add a highlight here**. Those you keep are stars on the timeline and
come back in the recap and in the next session's journal.

**Can I change how the journal is written?**
Yes. **Settings → Journal styles** has the app's styles, including Volo with Elminster's notes, and your
own, the same for every campaign. Duplicate one or make a new one: you can change tone, narrator, length,
quotes, swearing, running gags and spoilers, and rewrite the instructions given to the model. All of the
narrative's can be changed; in the chronicle the parts needed to check the sources stay locked. When you
rewrite a passage its option says **Customised**: choosing it again brings back the app's text. On a
session's page you choose the style of the next draft, or of the whole campaign, and preview the prompt.

**The game was updated: does the logger still work?**
Update the Script Extender, load the campaign and save once, then run
`bg3c logger check-signatures` with that save's folder name (`bg3c saves` lists them). It says
which events the game no longer has, or has changed, and what the log loses without them.

**Do I have to create every session by hand?**
No. The Sessions page lists the **evenings without a session**: saves and Chronicle logs less
than three hours apart make one evening. **Create session** makes it a session with its logs. If
two evenings ended up in one session, or one evening in two, use **Merge or split** on the
session page: merging moves the other session's logs and time into this one and sends it to
the recycle bin (only a session without recording, transcript or journal can be merged);
splitting at a time makes a new session with what came after.

**How do I export a session?**
**Export**, at the top of the session page, lists what can go into the campaign's export folder
(set it in **Campaign**; an Obsidian vault works well): the corrected transcript as a note and as
subtitles, even before the journal is written; the chronicle, whose sources become links to the
transcript lines; the narrative; the save note; one HTML page with chronicle and narrative for
whoever wasn't there; the session's row in the campaign log's Sessions table, which leaves
the rest of the log as you wrote it. Each shows its files and a preview before you export; existing files are
replaced only if you say so. **For Discord** cuts the narrative (or the chronicle, without its
source ids) into posts of at most 2000 characters, each with a copy button.

**How do I transcribe a session?**
Record the voice call with the Craig bot on Discord, download its zip (any format) and drop it
on the window, or import it from the session page. Say which player speaks on each track, then
press **Transcribe**. The first time, turn transcription on (in the first-run wizard, in
**Settings** or right there on the session page): it downloads what it needs once. With an NVIDIA
graphics card a 3.5-hour session takes about a quarter of an
hour; on the processor alone, a couple of hours. You can stop and continue later: finished
tracks are kept. Model, device and audio language are in **Settings**. When every track is
done, **Read and correct** opens the whole conversation in time order, each player with a colour,
without the lines Whisper invents over silence (listed apart, with the reason).

**How do I correct the transcript?**
In **Read and correct**, click the time of a line to hear it from there: the line playing is
highlighted and the page follows the audio. **Replace everywhere** changes a word or a name in
every line (whole words, upper or lower case alike) and tells you first how many times it
occurs; **Correct**, beside each line, changes the text of that line. What Whisper wrote is kept:
every replacement can be undone, and a corrected line can go back to Whisper's text. The
timeline and the journal use the corrected text.

**Whisper gets the names wrong: what can I do?**
**Campaign → Transcription glossary** lists the names Whisper receives: players, characters
and the people and places of the latest snapshot. Add the names it gets wrong, remove the ones
nobody says (only the first 600 characters or so fit), then transcribe again.

**How do I free the space taken by transcription?**
**Settings → Transcription → Remove transcription** deletes the engine, the models and the
NVIDIA libraries (about 2 GB with the default model, more with a GPU). Transcripts already made
stay in the campaign folder. Uninstalling the app keeps the engine and the models, like the game
tables: remove transcription first if you want the space back.

**The game was patched. What now?**
**Settings** shows the tables as *Built for an older game version*. Press **Build tables**,
then **Regenerate all** on the **Snapshots** page to extract every snapshot again from its
copy. Snapshots taken before the patch keep working in the meantime.

**I see codes instead of names.**
The tables are not built yet, or were built for another language. Build them in **Settings**,
then **Regenerate all**.

**A friend hosts the game. Can I snapshot their save?**
Ask them for the save folder as a zip and drop it anywhere on the app window: it is imported
into the open campaign with the current session label.

**A save has the "Other playthrough" badge. What does it mean?**
Every Baldur's Gate 3 playthrough has its own id, the same in all of its saves. The campaign
remembers the id of its playthrough (**Campaign → Playthrough**, proposed from the first
snapshot): saves of another playthrough wear the badge in the browser and, if you import them,
get a warning with the party leader and the date. They are imported all the same, but those
snapshots are left out of the session proposal and of the export's comparisons. If the campaign
follows the wrong playthrough, change the id in **Campaign → Playthrough**.

**How do I play two campaigns, for example an Honour Mode run and a normal one?**
Open **Library**, at the top of the menu. Each campaign is a card with the screenshot of its
latest save; the open one is marked and its name is under the logo. To start another campaign,
choose an empty folder and a name under **New or existing campaign**; to bring back one you
already have, choose its folder. **Open** switches the whole app to that campaign without
restarting: saves, snapshots, sessions and comparisons then show only its data. A job already
running (an import, a transcription) finishes in the campaign it started in. **Archive** hides
a campaign you no longer play in the **Archived** section; **Remove from list** forgets it. In
both cases its folder stays on disk, untouched, and you can add it again any time. The app
reopens the last campaign at start; if its folder was moved or its drive is unplugged, it starts
from the library, which shows that campaign as **Folder not found**.

**Where is my data?**
Configuration (with the campaign library) in `%APPDATA%\BG3Chronicles\config.toml`, game tables in
`%LOCALAPPDATA%\BG3Chronicles\lookup`, snapshots and notes in the campaign folder. Back up the
campaign folder to keep the history.

**How do I uninstall?**
From Windows **Settings > Apps**. Uninstalling removes the program only: configuration, tables
and campaign folders stay, so reinstalling picks up where you left off. Delete them by hand if
you want them gone.

**Is it made by Larian?**
No. BG3 Chronicles is a fan project, not affiliated with or endorsed by Larian Studios or
Wizards of the Coast.

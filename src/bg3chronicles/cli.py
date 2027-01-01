"""``bg3c``: command line entry point (M1-12). The whole M1 flow runs without the GUI: ``setup``
(game, texts, lookup tables), ``campaign`` (open a campaign folder), ``saves``, ``snapshot``
(list, import, regenerate, delete), ``diff`` and ``export``. Every text, help included, comes
from the catalogs in ``bg3chronicles.i18n``, in the configured interface language or else the
Windows display language.

Without arguments (the packaged app's shortcut) it opens the GUI. The commands use the core
only; the API is imported by ``gui`` alone.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles import config as config_mod
from bg3chronicles import events as campaign_events
from bg3chronicles import facts, gamepaths, gameprocess, library, logger_install, signatures
from bg3chronicles.audio.craig import CraigZipError
from bg3chronicles.campaign import CampaignConfigError
from bg3chronicles.campaign import load as load_campaign
from bg3chronicles.diff import semantic_diff
from bg3chronicles.export import ExportError, render_note, write_note
from bg3chronicles.i18n import Locale, normalize, system_language, t
from bg3chronicles.inputs import extraction_inputs
from bg3chronicles.jobs import ProgressFn
from bg3chronicles.lookup import build_cache, cache_status, default_root, languages
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.save import list_saves
from bg3chronicles.sessions import SessionError, SessionStore, evenings, intervals
from bg3chronicles.sessions import chronicle as chron
from bg3chronicles.sessions import corrections as fix_mod
from bg3chronicles.sessions import recording as rec_mod
from bg3chronicles.sessions import timeline as tl_mod
from bg3chronicles.sessions import transcript as tr_mod
from bg3chronicles.snapshots import SnapshotError, SnapshotStore, other_run
from bg3chronicles.snapshots.store import iso_utc
from bg3chronicles.transcribe import DownloadError, TranscribeError, WhisperTranscriber, runtime
from bg3chronicles.transcribe.engine import DEVICES
from bg3chronicles.transcribe.models import DEFAULT_MODEL, MODELS, model_installed

if TYPE_CHECKING:
    from bg3chronicles.write import styles

DEV_PORT = 8765  # same as bg3chronicles.api.gui.DEV_PORT (not imported: the API loads lazily)
COMMANDS = (
    "gui", "setup", "campaign", "library", "saves", "snapshot", "session", "events", "facts",
    "diff", "export", "logger", "mcp",
)  # fmt: skip


class CliError(Exception):
    """A failure shown as ``cli_error_<code>`` on stderr, exit status 1."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


# ----------------------------------------------------------------------------- parser


def _formatter(locale: Locale) -> type[argparse.HelpFormatter]:
    class Formatter(argparse.HelpFormatter):
        def add_usage(self, usage: Any, actions: Any, groups: Any, prefix: Any = None) -> None:
            # argparse passes prefix="" to build a subcommand's prog: keep that one empty
            label = t("cli_usage", locale) if prefix is None else prefix
            super().add_usage(usage, actions, groups, label)

    return Formatter


def _localize(p: argparse.ArgumentParser, locale: Locale) -> None:
    p._positionals.title = t("cli_commands", locale)
    p._optionals.title = t("cli_options", locale)
    p.add_argument("-h", "--help", action="help", help=t("cli_help", locale))


def parser(locale: Locale | None = None) -> argparse.ArgumentParser:
    loc = locale or system_language()
    fmt = _formatter(loc)

    def command(sub: Any, name: str, key: str) -> argparse.ArgumentParser:
        p: argparse.ArgumentParser = sub.add_parser(
            name, help=t(key, loc), description=t(key, loc), formatter_class=fmt, add_help=False
        )
        _localize(p, loc)
        return p

    def campaign_option(p: argparse.ArgumentParser) -> None:
        p.add_argument("--campaign", metavar=t("cli_campaign_key", loc),
                       help=t("cli_campaign_opt", loc))  # fmt: skip

    p = argparse.ArgumentParser(prog="bg3c", description=t("cli_description", loc),
                                formatter_class=fmt, add_help=False)  # fmt: skip
    _localize(p, loc)
    sub = p.add_subparsers(dest="command", metavar="{" + ",".join(COMMANDS) + "}")

    gui = command(sub, "gui", "cli_gui")
    gui.add_argument("--dev", action="store_true", help=t("cli_gui_dev", loc, port=DEV_PORT))
    metavar = t("cli_report", loc)
    gui.add_argument("--selftest", metavar=metavar,
                     help=t("cli_gui_selftest", loc, metavar=metavar))  # fmt: skip

    setup = command(sub, "setup", "cli_setup")
    setup.add_argument("--game", metavar=t("cli_folder", loc), help=t("cli_setup_game", loc))
    setup.add_argument("--game-language", metavar=t("cli_language", loc),
                       help=t("cli_setup_game_language", loc))  # fmt: skip
    setup.add_argument("--ui-language", choices=("en", "it"), help=t("cli_setup_ui_language", loc))
    setup.add_argument("--lookup", action="store_true", help=t("cli_setup_lookup", loc))

    camp = command(sub, "campaign", "cli_campaign")
    camp.add_argument("folder", nargs="?", metavar=t("cli_folder", loc),
                      help=t("cli_campaign_folder", loc))  # fmt: skip

    lib = command(sub, "library", "cli_library")
    lactions = lib.add_subparsers(dest="action", metavar="{list,open,archive,restore,remove}")
    lactions.required = True
    llist = command(lactions, "list", "cli_library_list")
    llist.add_argument("--all", action="store_true", help=t("cli_library_all", loc))
    for name in ("open", "archive", "restore", "remove"):
        command(lactions, name, f"cli_library_{name}").add_argument(
            "campaign", metavar=t("cli_library_key", loc), help=t("cli_library_key_help", loc)
        )

    saves = command(sub, "saves", "cli_saves")
    which = saves.add_mutually_exclusive_group()
    which.add_argument("--honour", action="store_true", help=t("cli_saves_honour", loc))
    which.add_argument("--normal", action="store_true", help=t("cli_saves_normal", loc))
    campaign_option(saves)

    snap = command(sub, "snapshot", "cli_snapshot")
    actions = snap.add_subparsers(dest="action", metavar="{list,import,regenerate,delete}")
    actions.required = True
    campaign_option(command(actions, "list", "cli_snapshot_list"))
    imp = command(actions, "import", "cli_snapshot_import")
    imp.add_argument("save", metavar=t("cli_save", loc), help=t("cli_snapshot_import_save", loc))
    imp.add_argument("--label", help=t("cli_snapshot_import_label", loc))
    imp.add_argument("--regenerate", action="store_true",
                     help=t("cli_snapshot_import_regenerate", loc))  # fmt: skip
    campaign_option(imp)
    regen = command(actions, "regenerate", "cli_snapshot_regenerate")
    regen.add_argument("ids", nargs="*", metavar=t("cli_snapshot_id", loc),
                       help=t("cli_snapshot_regenerate_ids", loc))  # fmt: skip
    regen.add_argument("--all", action="store_true", help=t("cli_snapshot_regenerate_all", loc))
    campaign_option(regen)
    delete = command(actions, "delete", "cli_snapshot_delete")
    delete.add_argument("id", metavar=t("cli_snapshot_id", loc))
    delete.add_argument("--yes", action="store_true", help=t("cli_snapshot_delete_yes", loc))
    campaign_option(delete)

    sess = command(sub, "session", "cli_session")
    sactions = sess.add_subparsers(
        dest="action",
        metavar="{list,new,show,delete,proposals,merge,split,recording,assign,chronicle,transcribe,"
        "transcript,replace,line,timeline,write,drafts,sources,edit,rewrite,package,import,export}",
    )
    sactions.required = True
    campaign_option(command(sactions, "list", "cli_session_list"))
    new = command(sactions, "new", "cli_session_new")
    new.add_argument("--number", type=int, help=t("cli_session_number", loc))
    new.add_argument("--label", help=t("cli_session_label", loc))
    new.add_argument("--date", metavar=t("cli_date", loc), help=t("cli_session_date", loc))
    new.add_argument("--before", metavar=t("cli_snapshot_id", loc),
                     help=t("cli_session_before", loc))  # fmt: skip
    new.add_argument("--after", metavar=t("cli_snapshot_id", loc),
                     help=t("cli_session_after", loc))  # fmt: skip
    campaign_option(new)
    show = command(sactions, "show", "cli_session_show")
    show.add_argument("id", metavar=t("cli_session_id", loc))
    campaign_option(show)
    sdel = command(sactions, "delete", "cli_session_delete")
    sdel.add_argument("id", metavar=t("cli_session_id", loc))
    sdel.add_argument("--yes", action="store_true", help=t("cli_session_delete_yes", loc))
    campaign_option(sdel)
    spr = command(sactions, "proposals", "cli_session_proposals")
    sprx = spr.add_mutually_exclusive_group()
    sprx.add_argument("--accept", metavar="KEY", help=t("cli_proposals_accept_help", loc))
    sprx.add_argument("--dismiss", metavar="KEY", help=t("cli_proposals_dismiss_help", loc))
    sprx.add_argument("--restore", metavar="KEY", help=t("cli_proposals_restore_help", loc))
    sprx.add_argument("--dismissed", action="store_true",
                      help=t("cli_proposals_dismissed_help", loc))  # fmt: skip
    spr.add_argument("--number", type=int, help=t("cli_session_number", loc))
    spr.add_argument("--folder", help=t("cli_chronicle_folder_help", loc))
    campaign_option(spr)
    smg = command(sactions, "merge", "cli_session_merge")
    smg.add_argument("id", metavar=t("cli_session_id", loc))
    smg.add_argument("other", metavar="OTHER", help=t("cli_session_merge_other", loc))
    campaign_option(smg)
    ssp = command(sactions, "split", "cli_session_split")
    ssp.add_argument("id", metavar=t("cli_session_id", loc))
    ssp.add_argument("at", metavar="TIME", help=t("cli_session_split_at", loc))
    campaign_option(ssp)
    srec = command(sactions, "recording", "cli_session_recording")
    srec.add_argument("id", metavar=t("cli_session_id", loc))
    srec.add_argument("zip", metavar=t("cli_zip", loc), help=t("cli_session_zip", loc))
    srec.add_argument("--replace", action="store_true", help=t("cli_session_replace", loc))
    campaign_option(srec)
    sas = command(sactions, "assign", "cli_session_assign")
    sas.add_argument("id", metavar=t("cli_session_id", loc))
    sas.add_argument("pairs", nargs="*", metavar=t("cli_track_pair", loc),
                     help=t("cli_session_pairs", loc))  # fmt: skip
    sas.add_argument("--remember", action="store_true", help=t("cli_session_remember", loc))
    campaign_option(sas)
    sch = command(sactions, "chronicle", "cli_session_chronicle")
    sch.add_argument("id", metavar=t("cli_session_id", loc))
    sch.add_argument("--log", action="append", metavar="YYYYMMDDHHMMSS",
                     help=t("cli_chronicle_log_help", loc))  # fmt: skip
    sch.add_argument("--folder", help=t("cli_chronicle_folder_help", loc))
    sch.add_argument("--list", action="store_true", help=t("cli_chronicle_list_help", loc))
    campaign_option(sch)
    stx = command(sactions, "transcribe", "cli_session_transcribe")
    stx.add_argument("id", metavar=t("cli_session_id", loc))
    stx.add_argument("--model", choices=list(MODELS), help=t("cli_transcribe_model", loc))
    stx.add_argument("--device", choices=list(DEVICES), help=t("cli_transcribe_device", loc))
    stx.add_argument("--language", metavar="it", help=t("cli_transcribe_language", loc))
    stx.add_argument("--redo", action="store_true", help=t("cli_transcribe_redo", loc))
    campaign_option(stx)
    stt = command(sactions, "transcript", "cli_session_transcript")
    stt.add_argument("id", metavar=t("cli_session_id", loc))
    campaign_option(stt)
    srp = command(sactions, "replace", "cli_session_replace_words")
    srp.add_argument("id", metavar=t("cli_session_id", loc))
    srp.add_argument("find", metavar=t("cli_find", loc), help=t("cli_replace_find", loc))
    srp.add_argument("new", metavar=t("cli_new_text", loc), help=t("cli_replace_new", loc))
    srp.add_argument("--preview", action="store_true", help=t("cli_replace_preview", loc))
    campaign_option(srp)
    sln = command(sactions, "line", "cli_session_line")
    sln.add_argument("id", metavar=t("cli_session_id", loc))
    sln.add_argument("line", metavar="L0001", help=t("cli_line_id", loc))
    sln.add_argument("text", metavar=t("cli_new_text", loc), help=t("cli_line_text", loc))
    campaign_option(sln)
    stl = command(sactions, "timeline", "cli_session_timeline")
    stl.add_argument("id", metavar=t("cli_session_id", loc))
    stl.add_argument("--json", action="store_true", help=t("cli_timeline_json", loc))
    campaign_option(stl)
    swr = command(sactions, "write", "cli_session_write")
    swr.add_argument("id", metavar=t("cli_session_id", loc))
    swr.add_argument("--only", choices=["cronaca", "racconto"], help=t("cli_write_only", loc))
    swr.add_argument("--style", help=t("cli_write_style", loc))
    swr.add_argument("--yes", action="store_true", help=t("cli_write_yes", loc))
    campaign_option(swr)
    sdr = command(sactions, "drafts", "cli_session_drafts")
    sdr.add_argument("id", metavar=t("cli_session_id", loc))
    campaign_option(sdr)
    ssr = command(sactions, "sources", "cli_session_sources")
    ssr.add_argument("id", metavar=t("cli_session_id", loc))
    ssr.add_argument("file", nargs="?", help=t("cli_sources_file", loc))
    campaign_option(ssr)
    sed = command(sactions, "edit", "cli_session_edit")
    sed.add_argument("id", metavar=t("cli_session_id", loc))
    sed.add_argument("file", help=t("cli_edit_file", loc))
    sed.add_argument("path", type=Path, help=t("cli_edit_path", loc))
    campaign_option(sed)
    srw = command(sactions, "rewrite", "cli_session_rewrite")
    srw.add_argument("id", metavar=t("cli_session_id", loc))
    srw.add_argument("file", help=t("cli_rewrite_file", loc))
    srw.add_argument("section", type=int, nargs="?", help=t("cli_rewrite_section", loc))
    srw.add_argument("--note", help=t("cli_rewrite_note", loc))
    srw.add_argument("--yes", action="store_true", help=t("cli_write_yes", loc))
    campaign_option(srw)
    spk = command(sactions, "package", "cli_session_package")
    spk.add_argument("id", metavar=t("cli_session_id", loc))
    spk.add_argument("kind", choices=["cronaca", "racconto"])
    spk.add_argument("--style", help=t("cli_write_style", loc))
    campaign_option(spk)
    sim = command(sactions, "import", "cli_session_import")
    sim.add_argument("id", metavar=t("cli_session_id", loc))
    sim.add_argument("kind", choices=["cronaca", "racconto"])
    campaign_option(sim)

    sex = command(sactions, "export", "cli_session_export")
    sex.add_argument("id", metavar=t("cli_session_id", loc))
    items = ["transcript", "cronaca", "racconto", "saves", "html", "registro"]
    sex.add_argument("--only", nargs="+", choices=items, help=t("cli_sexport_only", loc))
    sex.add_argument("--overwrite", action="store_true", help=t("cli_export_overwrite", loc))
    sex.add_argument(
        "--discord", choices=["cronaca", "racconto"], help=t("cli_sexport_discord", loc)
    )
    campaign_option(sex)

    eng = command(sub, "engine", "cli_engine")
    eactions = eng.add_subparsers(dest="action", metavar="{status,install,remove}")
    eactions.required = True
    command(eactions, "status", "cli_engine_status")
    einst = command(eactions, "install", "cli_engine_install")
    einst.add_argument("--engine-only", action="store_true", help=t("cli_engine_only", loc))
    command(eactions, "remove", "cli_engine_remove")

    llm_cmd = command(sub, "llm", "cli_llm")
    lactions = llm_cmd.add_subparsers(dest="action", metavar="{status,on,off,use,key,check}")
    lactions.required = True
    command(lactions, "status", "cli_llm_status")
    command(lactions, "on", "cli_llm_on")
    command(lactions, "off", "cli_llm_off")
    luse = command(lactions, "use", "cli_llm_use")
    luse.add_argument("provider", choices=["anthropic", "openai", "ollama", "export"])
    luse.add_argument("--model", help=t("cli_llm_model", loc))
    luse.add_argument("--url", help=t("cli_llm_url", loc))
    lkey = command(lactions, "key", "cli_llm_key")
    lkey.add_argument("provider", choices=["anthropic", "openai"])
    lkey.add_argument("--remove", action="store_true", help=t("cli_llm_key_remove", loc))
    command(lactions, "check", "cli_llm_check")

    logger = command(sub, "logger", "cli_logger")
    gactions = logger.add_subparsers(dest="action", metavar="{status,install,check-signatures}")
    gactions.required = True
    command(gactions, "status", "cli_logger_status")
    ginst = command(gactions, "install", "cli_logger_install")
    ginst.add_argument("--script-only", action="store_true", help=t("cli_logger_only", loc))
    gsig = command(gactions, "check-signatures", "cli_logger_signatures")
    gsig.add_argument("save", help=t("cli_logger_signatures_save", loc))
    gsig.add_argument("--script", help=t("cli_logger_signatures_script", loc))

    evc = command(sub, "events", "cli_events")
    evactions = evc.add_subparsers(dest="action", metavar="{list,rebuild}")
    evl = command(evactions, "list", "cli_events_list")
    evl.add_argument(
        "--session", metavar=t("cli_session_id", loc), help=t("cli_events_session", loc)
    )
    evl.add_argument("--kind", action="append", metavar="KIND", help=t("cli_events_kind", loc))
    evl.add_argument("--min-salience", type=int, choices=(1, 2, 3), default=2,
                     help=t("cli_events_salience", loc))  # fmt: skip
    evl.add_argument("--from", dest="start", metavar="TIME", help=t("cli_events_from", loc))
    evl.add_argument("--to", dest="end", metavar="TIME", help=t("cli_events_to", loc))
    campaign_option(evl)
    evr = command(evactions, "rebuild", "cli_events_rebuild")
    campaign_option(evr)

    fct = command(sub, "facts", "cli_facts")
    fct.add_argument("tool", choices=tuple(facts.TOOLS), metavar="{" + ",".join(facts.TOOLS) + "}",
                     help=t("cli_facts_tool", loc))  # fmt: skip
    fct.add_argument("args", nargs="*", metavar="KEY=VALUE", help=t("cli_facts_args", loc))
    campaign_option(fct)

    mcp = command(sub, "mcp", "cli_mcp")
    mcp.add_argument("action", nargs="?", choices=("serve", "on", "off", "status"),
                     default="serve", help=t("cli_mcp_action", loc))  # fmt: skip
    campaign_option(mcp)

    diff = command(sub, "diff", "cli_diff")
    diff.add_argument("ids", nargs="*", metavar=t("cli_snapshot_id", loc),
                      help=t("cli_diff_ids", loc))  # fmt: skip
    diff.add_argument("--json", action="store_true", help=t("cli_diff_json", loc))
    campaign_option(diff)

    export = command(sub, "export", "cli_export")
    export.add_argument("id", nargs="?", metavar=t("cli_snapshot_id", loc),
                        help=t("cli_export_id", loc))  # fmt: skip
    export.add_argument("--lang", choices=("en", "it"), help=t("cli_export_lang", loc))
    export.add_argument("--texts", action="store_true", help=t("cli_export_texts", loc))
    export.add_argument("--portraits", action="store_true", help=t("cli_export_portraits", loc))
    export.add_argument("--overwrite", action="store_true", help=t("cli_export_overwrite", loc))
    export.add_argument("--print", action="store_true", dest="stdout",
                        help=t("cli_export_print", loc))  # fmt: skip
    campaign_option(export)
    return p


# ----------------------------------------------------------------------------- environment


def locate_game(manual: str | None) -> gamepaths.GameInstall | None:
    return gamepaths.find_game(manual)  # pragma: no cover - tests replace it


def savegames() -> Path | None:
    return gamepaths.savegames_dir()  # pragma: no cover - tests replace it


def game_running() -> bool:
    return gameprocess.running_since() is not None  # pragma: no cover - tests replace it


class Env:
    """The configuration and what the commands share; ``out`` and ``err`` are the streams."""

    def __init__(self, locale: Locale, out: TextIO, err: TextIO) -> None:
        self.config_path = config_mod.default_path()
        self.config = config_mod.load(self.config_path)
        self.locale = normalize(self.config.ui_language) or locale
        self.lookup_root = default_root()
        self.out, self.err = out, err

    def say(self, key: str, **params: Any) -> None:
        print(t(key, self.locale, **params), file=self.out)

    @property
    def language(self) -> str:
        return self.config.game_language or "English"

    def game(self) -> gamepaths.GameInstall | None:
        return locate_game(self.config.game_path)

    def store(self, campaign: str | None) -> SnapshotStore:
        return SnapshotStore.open(self.root(campaign))

    def root(self, campaign: str | None) -> Path:
        """The folder of ``--campaign`` (a folder, or a library id or name, M3-06), else the open
        campaign's. Naming a campaign does not change the library."""
        root = campaign or self.config.campaign
        if not root:
            raise CliError("no_campaign")
        if campaign and not Path(campaign).is_dir():
            try:
                root = library.find(self.config, campaign).path
            except library.LibraryError:
                if Path(campaign).is_absolute():
                    raise CliError("campaign_missing", path=campaign) from None
                raise CliError("campaign_not_found", campaign=campaign) from None
        if not Path(root).is_dir():
            raise CliError("campaign_missing", path=root)
        return Path(root)

    def inputs(self) -> dict[str, Any]:
        return extraction_inputs(self.game(), self.language, self.lookup_root)

    def progress(self) -> ProgressFn:
        """Progress on stderr: one line per phase, rewritten in place until the phase ends."""

        def report(phase: str, done: int, total: int) -> None:
            key = f"cli_phase_{phase}"
            name = t(key, self.locale)
            pct = f" {100 * done // total}%" if total else ""
            end = "\n" if done >= total else ""
            print(f"\r{phase if name == key else name}{pct}", end=end, file=self.err, flush=True)

        return report


def _when(iso: str | None) -> str:
    """A snapshot time (UTC) in this computer's time zone."""
    if not iso:
        return "—"
    when = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    return f"{when:%Y-%m-%d %H:%M}"


def _table(rows: list[list[str]], out: TextIO) -> None:
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for r in rows:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip(), file=out)


# ----------------------------------------------------------------------------- commands


def cmd_setup(env: Env, args: argparse.Namespace) -> None:
    cfg = env.config
    changed = False
    if args.game is not None:
        if args.game and not gamepaths.is_game_dir(Path(args.game)):
            raise CliError("not_a_game_folder", path=args.game)
        cfg.game_path = args.game or None
        changed = True
    if args.game_language is not None:
        game = env.game()
        if args.game_language and (game is None or args.game_language not in languages(game)):
            raise CliError("language_not_available", language=args.game_language)
        cfg.game_language = args.game_language or None
        changed = True
    if args.ui_language is not None:
        cfg.ui_language = args.ui_language
        env.locale = args.ui_language
        changed = True
    if changed:
        config_mod.save(cfg, env.config_path)
    game = env.game()
    if game is None:
        env.say("cli_setup_no_game")
    else:
        env.say("cli_setup_game_found", path=game.root, source=game.source,
                version=game.version or "?")  # fmt: skip
        env.say("cli_setup_texts", language=env.language,
                available=", ".join(languages(game)) or "—")  # fmt: skip
    saves = savegames()
    env.say("cli_setup_saves", path=saves or t("cli_not_found", env.locale))
    if args.lookup:
        if game is None:
            raise CliError("game_not_found")
        if env.language not in languages(game):
            raise CliError("language_not_available", language=env.language)
        build_cache(game, env.language, env.lookup_root, progress=env.progress())
    if game is not None:
        status = cache_status(env.lookup_root, game.version or "unknown", env.language)
        env.say("cli_setup_lookup_status", status=t(f"cli_lookup_{status}", env.locale))
    env.say("cli_setup_campaign", path=cfg.campaign or "—")
    env.say("cli_setup_config", path=env.config_path)


def cmd_campaign(env: Env, args: argparse.Namespace) -> None:
    if args.folder:
        folder = Path(args.folder).resolve()
        try:
            library.open_folder(env.config, folder)
        except library.LibraryError as err:
            raise CliError(err.code, **err.params) from err
        except OSError as err:
            raise CliError("folder_not_writable", path=str(folder)) from err
        config_mod.save(env.config, env.config_path)
    store = env.store(None)
    env.say("cli_campaign_open", path=store.root, count=len(store.snapshots()))
    try:
        cfg = load_campaign(store.root)
    except CampaignConfigError as err:
        raise CliError(err.code, **err.params) from err
    if cfg is None:
        env.say("cli_campaign_no_config", path=store.root / "campaign.toml")
    else:
        env.say("cli_campaign_config", players=", ".join(p.nickname for p in cfg.players) or "—",
                characters=len(cfg.characters), export=cfg.export_dir or "—")  # fmt: skip


def cmd_library(env: Env, args: argparse.Namespace) -> None:
    """The campaign library (ADR-017): list it, open, archive, restore or remove a campaign.
    Removing only takes it out of the list; the folder is not touched."""
    cfg = env.config
    if args.action == "list":
        current = cfg.current
        rows = [[t(f"cli_col_{c}", env.locale)
                 for c in ("id", "name", "snapshots", "opened", "state", "path")]]  # fmt: skip
        for entry in cfg.library():
            info = library.refresh(entry)
            if entry.archived and not args.all:
                continue
            state = ("missing" if info["missing"] else "open" if entry is current
                     else "archived" if entry.archived else "")  # fmt: skip
            rows.append([entry.id, entry.name, "—" if info["missing"] else str(info["snapshots"]),
                         _when(entry.last_opened), t(f"cli_library_state_{state}", env.locale)
                         if state else "", entry.path])  # fmt: skip
        config_mod.save(cfg, env.config_path)  # the copies of names and covers
        if len(rows) == 1:
            env.say("cli_library_empty")
            return
        _table(rows, env.out)
        return
    try:
        entry = library.find(cfg, args.campaign)
        if args.action == "open":
            library.open_entry(cfg, entry)
        elif args.action == "remove":
            cfg.remove_campaign(entry.id)
        else:
            if args.action == "archive":
                cfg.close_campaign(entry.id)
            entry.archived = args.action == "archive"
    except library.LibraryError as err:
        raise CliError(err.code, **err.params) from err
    except OSError as err:
        raise CliError("folder_not_writable", path=entry.path) from err
    config_mod.save(cfg, env.config_path)
    env.say(f"cli_library_{args.action}_done", name=entry.name, path=entry.path)


def _known(store: SnapshotStore | None) -> dict[tuple[Any, Any], str]:
    if store is None:
        return {}
    return {(e["save_name"], e["save_time"]): e["snapshot_id"] for e in store.snapshots()}


def cmd_saves(env: Env, args: argparse.Namespace) -> None:
    folder = savegames()
    if folder is None:
        raise CliError("savegames_not_found")
    try:
        store: SnapshotStore | None = env.store(args.campaign)
    except CliError:
        store = None
    known = _known(store)
    run = campaign_cfg.current_run(store.root, store.snapshots()) if store else None
    rows = [
        [t(f"cli_col_{c}", env.locale) for c in ("folder", "date", "level", "mode", "snapshot")]
    ]
    for s in list_saves(folder):
        if (args.honour and s.honour is not True) or (args.normal and s.honour is True):
            continue
        rows.append([
            s.folder,
            _when(iso_utc(s.saved_at)) if s.saved_at else "—",
            str(s.party_level or "—"),
            " ".join(filter(None, (
                t("cli_honour", env.locale) if s.honour else "",
                t("cli_other_run", env.locale) if run and s.run_id and s.run_id != run else "",
            ))),
            known.get((s.name, iso_utc(s.saved_at)), "") if s.saved_at else "",
        ])  # fmt: skip
    if len(rows) == 1:
        env.say("cli_saves_none")
        return
    _table(rows, env.out)


def _find_save(name: str) -> Path:
    """A save folder name in the game's save folder, or a path to a ``.lsv`` or its folder."""
    path = Path(name)
    if path.suffix.lower() == ".lsv" and path.is_file():
        return path
    candidates = [path] if path.is_dir() else []
    folder = savegames()
    if folder is not None and Path(name).name == name:
        candidates.append(folder / name)
    for c in candidates:
        lsvs = sorted(c.glob("*.lsv")) if c.is_dir() else []
        if lsvs:
            return lsvs[0]
    raise CliError("save_not_found", save=name)


def cmd_snapshot(env: Env, args: argparse.Namespace) -> None:
    store = env.store(args.campaign)
    if args.action == "list":
        entries = store.snapshots()
        if not entries:
            env.say("cli_snapshot_none")
            return
        rows = [[t(f"cli_col_{c}", env.locale) for c in ("snapshot", "label", "date", "level")]]
        for e in entries:
            rows.append([e["snapshot_id"], e.get("session_label") or e.get("save_name") or "",
                         _when(e.get("save_time")), str(e.get("party_level") or "—")])  # fmt: skip
        _table(rows, env.out)
    elif args.action == "import":
        res = store.import_save(_find_save(args.save), args.label, regenerate=args.regenerate,
                                progress=env.progress(), **env.inputs())  # fmt: skip
        env.say(f"cli_import_{res.status}", id=res.meta["snapshot_id"])
        run = campaign_cfg.current_run(store.root, store.snapshots())
        if other_run(res.meta, {"run_id": run}):
            env.say("cli_import_other_run", leader=res.meta.get("leader") or "—",
                    date=_when(res.meta.get("save_time")))  # fmt: skip
    elif args.action == "regenerate":
        if args.all:
            out = store.regenerate_all(progress=env.progress(), **env.inputs())
            env.say("cli_regenerated_all", count=out["regenerated"])
            for f in out["failed"]:
                print(t(f"cli_error_{f['code']}", env.locale, id=f["snapshot_id"], error=""),
                      file=env.err)  # fmt: skip
            if out["failed"]:
                raise CliError("some_failed", count=len(out["failed"]))
            return
        if not args.ids:
            raise CliError("regenerate_what")
        inputs = env.inputs()
        for sid in args.ids:
            store.regenerate(sid, progress=env.progress(), **inputs)
            env.say("cli_import_regenerated", id=sid)
    else:
        if not args.yes:
            raise CliError("delete_needs_yes", id=args.id)
        trashed = store.delete(args.id)
        env.say("cli_deleted_trash" if trashed else "cli_deleted_gone", id=args.id)


def _state(store: SnapshotStore, sid: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if not any(e["snapshot_id"] == sid for e in store.snapshots()):
        raise CliError("snapshot_not_found", id=sid)
    folder = store.path(sid)
    if not (folder / "state.json").is_file():
        raise CliError("snapshot_not_extracted", id=sid)
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    text = folder / "state_text.json"
    texts = upgrade_state_text(json.loads(text.read_text("utf-8"))) if text.is_file() else None
    return state, texts


def _pick(store: SnapshotStore, ids: list[str], count: int) -> list[str]:
    """The ids given, or the last ``count`` snapshots."""
    if ids:
        return ids
    entries = [e["snapshot_id"] for e in store.snapshots()]
    if len(entries) < count:
        raise CliError("not_enough_snapshots", count=count)
    return entries[-count:]


def _campaign_or_none(store: SessionStore) -> campaign_cfg.CampaignConfig | None:
    try:
        return campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError:
        return None


def _local_to_utc(text: str) -> str:
    """A time typed by the user: local unless it says its offset."""
    try:
        when = datetime.datetime.fromisoformat(text)
    except ValueError:
        return text  # the split reports it as outside the session
    return (when if when.tzinfo else when.astimezone()).astimezone(datetime.UTC).isoformat()


def _proposals(env: Env, store: SessionStore, args: argparse.Namespace) -> None:
    """The evenings without a session (M3-04), or create the session of one; dismiss one,
    list the dismissed ones or restore one (M3-17)."""
    folder = Path(args.folder) if args.folder else chron.default_root()
    if args.accept:
        s = evenings.accept(store, args.accept, folder, _campaign_or_none(store), args.number)
        env.say("cli_proposals_created", number=s["number"], id=s["session_id"])
        return
    if args.dismiss:
        evenings.dismiss(store, args.dismiss, folder)
        env.say("cli_proposals_dismissed_done", evening=args.dismiss)
        return
    if args.restore:
        evenings.restore(store, args.restore)
        env.say("cli_proposals_restored", evening=args.restore)
        return
    rows = (evenings.dismissed if args.dismissed else evenings.proposals)(store, folder)
    if not rows:
        env.say("cli_proposals_dismissed_none" if args.dismissed else "cli_proposals_none")
    for p in rows:
        env.say("cli_proposals_row", evening=p["key"], day=p["played_on"],
                start=_local(p["start"]), end=_local(p["end"]),
                snapshots=len(p["snapshots"]), logs=len(p["logs"]), number=p["number"])  # fmt: skip


def _chronicle(env: Env, store: SessionStore, args: argparse.Namespace) -> None:
    """Import a session's Chronicle logs (M3-08), or list those in the logger's folder."""
    folder = Path(args.folder) if args.folder else chron.default_root()
    if not args.list:
        done = chron.import_logs(store, args.id, folder, args.log, _campaign_or_none(store))
        env.say("cli_chronicle_imported", count=len(done), id=args.id)
    rows = chron.available(store, folder)
    if not rows:
        env.say("cli_chronicle_none", folder=str(folder))
    for row in rows:
        if row["session"] == args.id:
            where = t("cli_chronicle_here", env.locale)
        elif row["session"]:
            where = t("cli_chronicle_other", env.locale, session=row["session"])
        elif row["proposed"] == args.id:
            where = t("cli_chronicle_proposed", env.locale)
        else:
            where = t("cli_chronicle_free", env.locale)
        env.say("cli_chronicle_row", log=row["log"], first=_local(row["first"]),
                last=_local(row["last"]), lines=row["lines"], where=where)  # fmt: skip
        status = chron.version_status(row["version"])
        if status == "newer":
            env.say("cli_chronicle_newer", version=row["version"], latest=chron.KNOWN_VERSIONS[-1])
        elif status == "unknown":
            env.say("cli_chronicle_unknown", version=row["version"] or "?")


def _local(iso: str | None) -> str:
    when = intervals.parse(iso)
    return f"{when.astimezone():%Y-%m-%d %H:%M}" if when else "—"


def _interval(env: Env, iv: dict[str, Any]) -> None:
    """When the session was played (ADR-014), in local time."""
    start, end = intervals.parse(iv["start"]), intervals.parse(iv["end"])
    if start is None or end is None:
        env.say("cli_session_interval_day")
        return
    measured = "_".join(s for s in ("recording", "log") if s in iv["sources"])
    source = "manual" if "manual" in iv["sources"] else measured or "saves"
    env.say("cli_session_interval", start=f"{start.astimezone():%H:%M}",
            end=f"{end.astimezone():%H:%M}",
            source=t(f"cli_session_interval_{source}", env.locale))  # fmt: skip


def _snapshot_opt(value: str | None) -> Any:
    """``--before``/``--after``: an id, ``none`` for no snapshot, or left out (proposed)."""
    if value is None:
        return _PROPOSED
    return None if value.lower() == "none" else value


_PROPOSED: Any = object()


def _players(store: SessionStore) -> list[campaign_cfg.Player]:
    cfg = campaign_cfg.load(store.root)
    return cfg.players if cfg else []


def _pairs(pairs: list[str]) -> dict[int, str | None]:
    """``2=Cala`` assigns track 2, ``2=`` clears it."""
    out: dict[int, str | None] = {}
    for pair in pairs:
        number, sep, player = pair.partition("=")
        if not sep or not number.strip().isdigit():
            raise CliError("bad_track_pair", pair=pair)
        out[int(number)] = player.strip() or None
    return out


def _tracks(env: Env, session_id: str, rec: dict[str, Any]) -> None:
    durations = [t["duration_s"] for t in rec["tracks"] if t["duration_s"] is not None]
    minutes = round(max(durations) / 60) if durations else 0
    env.say("cli_recording_summary", id=session_id, tracks=len(rec["tracks"]), minutes=minutes)
    for tr in rec["tracks"]:
        env.say("cli_recording_track", number=tr["number"], username=tr["username"],
                player=tr["player"] or t("cli_recording_nobody", env.locale))  # fmt: skip


def _transcribe(env: Env, store: SessionStore, args: argparse.Namespace) -> None:
    try:
        campaign = load_campaign(store.root)
    except CampaignConfigError:
        campaign = None  # the names are a help, not a need
    options = tr_mod.options_for(env.config, campaign, store, args.id)
    options = dataclasses.replace(
        options,
        model=args.model or options.model,
        device=args.device or options.device,
        language=args.language or options.language,
    )
    if not runtime.ready():
        raise CliError("engine_missing", size=f"{runtime.size() / 1e6:.0f}")
    if not model_installed(options.model):
        size = MODELS[options.model].size / 1e9
        env.say("cli_transcribe_download_note", model=options.model, size=f"{size:.1f}")
    transcriber = WhisperTranscriber()  # models under %LOCALAPPDATA%\BG3Chronicles
    out = tr_mod.transcribe_session(store, args.id, transcriber, options, redo=args.redo,
                                    progress=env.progress())  # fmt: skip
    env.say("cli_transcript_summary", id=args.id, tracks=out["tracks"], segments=out["segments"],
            model=out["model"], devices=", ".join(out["devices"]))  # fmt: skip
    if "cuda_failed" in out["warnings"]:
        env.say("cli_transcript_cuda_failed")


def cmd_session(env: Env, args: argparse.Namespace) -> None:
    store = SessionStore.open(env.store(args.campaign))
    if args.action == "list":
        entries = store.sessions()
        if not entries:
            env.say("cli_session_none")
            return
        cols = ("session", "number", "day", "before", "after", "stages")
        rows = [[t(f"cli_col_{c}", env.locale) for c in cols]]
        for e in entries:
            done = [t(f"cli_stage_{k}", env.locale) for k, v in e["stages"].items() if v]
            rows.append([e["session_id"], str(e["number"]), e["played_on"],
                         e["snapshot_before"] or "—", e["snapshot_after"] or "—",
                         ", ".join(done) or "—"])  # fmt: skip
        _table(rows, env.out)
    elif args.action == "new":
        fields: dict[str, Any] = {"number": args.number, "label": args.label,
                                  "played_on": args.date}  # fmt: skip
        for key, value in (("snapshot_before", args.before), ("snapshot_after", args.after)):
            opt = _snapshot_opt(value)
            if opt is not _PROPOSED:
                fields[key] = opt
        s = store.create(**fields)
        env.say("cli_session_created", id=s["session_id"], number=s["number"],
                before=s["snapshot_before"] or "—", after=s["snapshot_after"] or "—")  # fmt: skip
    elif args.action == "show":
        s = store.get(args.id)
        env.say("cli_session_header", number=s["number"], label=s["label"] or "",
                day=s["played_on"])  # fmt: skip
        env.say("cli_session_snapshots", before=s["snapshot_before"] or "—",
                after=s["snapshot_after"] or "—")  # fmt: skip
        _interval(env, s["interval"])
        for sid in s["missing"]:
            env.say("cli_session_missing", id=sid)
        for key, done in s["stages"].items():
            status = t("cli_stage_done" if done else "cli_stage_todo", env.locale)
            env.say("cli_session_stage", stage=t(f"cli_stage_{key}", env.locale), status=status)
    elif args.action == "recording":
        env.say("cli_recording_consent")
        players = _players(store)
        rec = rec_mod.import_recording(store, args.id, args.zip, players=players,
                                       replace=args.replace, progress=env.progress())  # fmt: skip
        _tracks(env, args.id, rec)
    elif args.action == "chronicle":
        _chronicle(env, store, args)
    elif args.action == "proposals":
        _proposals(env, store, args)
    elif args.action == "merge":
        evenings.merge(store, args.id, args.other, _campaign_or_none(store))
        env.say("cli_session_merged", other=args.other, id=args.id)
    elif args.action == "split":
        new = evenings.split(store, args.id, _local_to_utc(args.at), _campaign_or_none(store))
        env.say("cli_session_split_done", id=args.id, new=new["session_id"])
    elif args.action == "assign":
        players = _players(store)
        rec = rec_mod.assign(store, args.id, _pairs(args.pairs), players)
        if args.remember:
            cfg = campaign_cfg.load(store.root) or campaign_cfg.CampaignConfig()
            cfg.players = rec_mod.remember_discord(cfg.players, rec)
            campaign_cfg.save(cfg, store.root)
            env.say("cli_recording_remembered")
        tr_mod.write_merged(store, args.id)
        _tracks(env, args.id, rec)
    elif args.action == "transcribe":
        _transcribe(env, store, args)
    elif args.action == "transcript":
        merged = tr_mod.read_merged(store, args.id) or tr_mod.write_merged(store, args.id)
        if merged is None:
            raise CliError("merged_missing", id=args.id)
        print(tr_mod.merged_text(merged), end="", file=env.out)
    elif args.action == "replace":
        merged = tr_mod.merged_or_error(store, args.id)
        found = fix_mod.occurrences(merged["lines"], args.find)
        if args.preview:
            env.say("cli_replace_count", find=args.find, count=found["count"],
                    lines=len(found["lines"]))  # fmt: skip
        else:
            tr_mod.replace(store, args.id, args.find, args.new)
            env.say("cli_replace_done", find=args.find, new=args.new, count=found["count"])
    elif args.action == "line":
        merged = tr_mod.edit_line(store, args.id, args.line, args.text)
        line = next(x for x in merged["lines"] if x["id"] == args.line)
        env.say("cli_line_done", line=args.line, text=line["text"])
    elif args.action == "timeline":
        data = tl_mod.write(store, args.id)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=1), file=env.out)
        else:
            labels = {
                "save": t("cli_timeline_save", env.locale),
                "dialog": t("cli_timeline_dialog", env.locale),
            }
            print(tl_mod.text(data, labels), end="", file=env.out)
    elif args.action in (
        "write",
        "drafts",
        "sources",
        "edit",
        "rewrite",
        "package",
        "import",
        "export",
    ):
        _journal(env, store, args)
    else:
        if not args.yes:
            raise CliError("session_delete_needs_yes", id=args.id)
        trashed = store.delete(args.id)
        env.say("cli_session_deleted_trash" if trashed else "cli_session_deleted_gone", id=args.id)


def _sources(env: Env, store: SessionStore, args: argparse.Namespace) -> None:
    """``session sources``: the claims of a chronicle without sources (M2-10)."""
    from bg3chronicles.write import drafts, journal

    file = args.file
    if file is None:
        latest = drafts.latest(store, args.id, "cronaca")
        if latest is None:
            raise CliError("journal_no_chronicle")
        file = latest["file"]
    try:
        report = journal.report(store, args.id, file)
    except journal.JournalError as err:
        raise CliError(err.code, **err.params) from err
    except OSError as err:
        raise CliError("draft_not_found", file=file) from err
    data = report.to_json()
    env.say("cli_sources_summary", file=file, **{k: data[k] for k in ("claims", "sourced")},
            percent=data["percent"], target=data["target"])  # fmt: skip
    missing = [c for c in report.claims if not c.sourced]
    if missing:
        env.say("cli_sources_missing")
        for c in missing:
            env.say("cli_sources_claim", line=c.line, text=c.text)
    if report.unknown:
        env.say("cli_sources_unknown", ids=", ".join(report.unknown))


def _require_ai(env: Env) -> None:
    from bg3chronicles.write import ai

    if not ai.enabled(env.config):
        raise CliError("ai_disabled")


def _journal(env: Env, store: SessionStore, args: argparse.Namespace) -> None:
    """``session write|drafts|sources|package|import`` (M2-09, M2-10); the SDKs load only
    here."""
    from bg3chronicles.write import drafts, journal, keys, llm, material, styles

    store.get(args.id)  # session_not_found before anything else
    if args.action == "drafts":
        entries = drafts.index(store, args.id)
        if not entries:
            env.say("cli_drafts_none")
        for d in entries:
            cost = "-" if d.get("cost_usd") is None else f"{d['cost_usd']:.2f} $"
            checked = d.get("sources")
            sourced = t("cli_draft_sources", env.locale, **checked) if checked else ""
            env.say("cli_draft_line", file=d["file"], created=d["created_at"],
                    model=d.get("model") or d["provider"], cost=cost, sources=sourced)  # fmt: skip
        return
    if args.action == "sources":
        _sources(env, store, args)
        return
    if args.action == "edit":
        _edit(env, store, args)
        return
    try:
        cfg = load_campaign(store.root)
    except CampaignConfigError as err:
        raise CliError(err.code, **err.params) from err
    if args.action == "export":
        _export(env, store, args, cfg)
        return
    try:
        cfg = load_campaign(store.root)
    except CampaignConfigError as err:
        raise CliError(err.code, **err.params) from err
    language = journal.language_for(cfg, env.locale)
    try:
        if args.action != "rewrite" or args.section is not None:  # listing sections is free
            _require_ai(env)
        if args.action == "import":
            entry = journal.import_reply(store, args.id, args.kind, language)
            env.say("cli_draft_saved", file=entry["file"])
            return
        if args.action == "rewrite":
            _rewrite(env, store, args, cfg)
            return
        style = _style(env, store, args.style)
        m = material.build(store, args.id, cfg)
        provider, model, _ = llm.chosen(env.config)
        if args.action == "package" or provider == "export":
            wanted = getattr(args, "kind", None) or args.only
            kind: drafts.Kind = "racconto" if wanted == "racconto" else "cronaca"
            pkg = journal.write_package(store, args.id, m, kind, language, env.locale, style)
            env.say("cli_journal_package", folder=pkg["folder"], kind=kind)
            return
        kinds = (args.only,) if args.only else drafts.KINDS
        chronicle = None if "cronaca" in kinds else drafts.latest_text(store, args.id, "cronaca")
        plan = journal.plan(m, provider, model, language, kinds, chronicle, style)
        cost = "?" if plan.cost_usd is None else f"{plan.cost_usd:.2f} $"
        env.say("cli_journal_plan", provider=provider, model=model or "-",
                steps=len(plan.steps), blocks=len(plan.blocks),
                input=plan.input_tokens, output=plan.output_tokens, cost=cost)  # fmt: skip
        if plan.needs_confirmation and not args.yes:
            raise CliError("journal_needs_yes", cost=cost)
        backend = llm.from_config(env.config)
        current: list[str] = []

        def show(step: str, text: str) -> None:
            if current != [step]:
                current[:] = [step]
                print(f"\n--- {step} ---", file=env.out)
            print(text, end="", file=env.out, flush=True)

        written = journal.run(store, args.id, m, plan, backend, on_text=show)
        print(file=env.out)
        for entry in written:
            env.say("cli_draft_saved", file=entry["file"])
    except (journal.JournalError, styles.StyleError, llm.LLMError, keys.SecretError) as err:
        raise CliError(err.code, **err.params) from err


def _style(env: Env, store: SessionStore, wanted: str | None) -> styles.Style:
    """``--style``: an id or a name, the campaign's style when left out (M4-11)."""
    from bg3chronicles.write import styles

    library = styles.Library(env.config_path.with_name(styles.FILE))
    if wanted is None:
        return library.default(store.root)
    library.adopt(store.root)
    found = library.all()
    names = {s.id: s.name or t(f"cli_style_{s.id}", env.locale) for s in found}
    for s in found:
        if wanted == s.id or wanted.casefold() == names[s.id].casefold():
            return s
    raise CliError("style_unknown", style=wanted, names=", ".join(names.values()))


def _export(
    env: Env, store: SessionStore, args: argparse.Namespace, cfg: campaign_cfg.CampaignConfig | None
) -> None:
    """``session export``: the session's exports into the export folder, or Discord posts
    (M2-12)."""
    from bg3chronicles.export import session as session_export
    from bg3chronicles.write import journal

    language = journal.language_for(cfg, env.locale)
    try:
        if args.discord:
            posts = session_export.discord_posts(store, args.id, args.discord)
            for n, post in enumerate(posts, 1):
                env.say("cli_sexport_post", n=n, total=len(posts), chars=len(post))
                print(post, file=env.out)
            return
        built = session_export.build(store, args.id, cfg, language)
        items = args.only or [i for i, ex in built.items() if ex.available]
        for i, ex in built.items():
            if ex.missing and i not in items:
                env.say("cli_sexport_skipped", item=i, reason=t(f"cli_error_{ex.missing}",
                         env.locale, id=args.id))  # fmt: skip
        written = session_export.write(store, args.id, cfg, language, items,
                                       overwrite=args.overwrite)  # fmt: skip
    except ExportError as err:
        raise CliError(err.code, **err.params) from err
    except OSError as err:
        raise CliError("folder_not_writable", path=cfg.export_dir if cfg else "",
                       detail=repr(err)) from err  # fmt: skip
    for path in written:
        env.say("cli_sexport_written", path=str(path))


def _edit(env: Env, store: SessionStore, args: argparse.Namespace) -> None:
    """``session edit``: a Markdown file saved as the next version of a draft (M2-11)."""
    from bg3chronicles.write import review

    try:
        text = args.path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        raise CliError("edit_unreadable", path=str(args.path)) from err
    try:
        entry = review.save_edit(store, args.id, args.file, text)
    except review.ReviewError as err:
        raise CliError(err.code, **err.params) from err
    except OSError as err:
        raise CliError("draft_not_found", file=args.file) from err
    env.say("cli_draft_saved", file=entry["file"])


def _rewrite(
    env: Env, store: SessionStore, args: argparse.Namespace, cfg: campaign_cfg.CampaignConfig | None
) -> None:
    """``session rewrite``: the sections of a draft, or one of them rewritten (M2-11)."""
    from bg3chronicles.write import drafts, llm, material, review, styles

    try:
        note = drafts.read(store, args.id, args.file)
        entry = review.entry_of(store, args.id, args.file)
    except OSError as err:
        raise CliError("draft_not_found", file=args.file) from err
    if args.section is None:
        for sec in review.sections(note):
            indent = "  " * (sec.level - 2)
            print(f"{sec.index:>3}  {indent}{sec.title}", file=env.out)
        return
    m = material.build(store, args.id, cfg)
    provider, model, _ = llm.chosen(env.config)
    kind = entry["kind"]
    chronicle = drafts.latest_text(store, args.id, "cronaca") if kind == "racconto" else None
    try:
        plan = review.plan(m, provider, model, entry["language"], kind, note, args.section,
                           args.note, chronicle, styles.recorded(entry.get("style")))  # fmt: skip
    except review.ReviewError as err:
        raise CliError(err.code, **err.params) from err
    cost = "?" if plan.cost_usd is None else f"{plan.cost_usd:.2f} $"
    env.say("cli_journal_plan", provider=provider, model=model or "-", steps=1, blocks=0,
            input=plan.input_tokens, output=plan.output_tokens, cost=cost)  # fmt: skip
    if plan.needs_confirmation and not args.yes:
        raise CliError("journal_needs_yes", cost=cost)
    written = review.regenerate(store, args.id, args.file, args.section, args.note, m, plan,
                                llm.from_config(env.config))  # fmt: skip
    env.say("cli_draft_saved", file=written["file"])


_MARK = {"exact": " ", "estimated": "~", "window": "…"}


def _event_text(env: Env, ev: dict[str, Any], titles: dict[str, str]) -> str:
    """One event in the user's language, composed from its kind and data (ADR-014)."""
    data, names = ev["data"], [a.get("character") or a["name"] for a in ev["actors"]]
    detail = ""
    if data.get("before") is not None and data.get("after") is not None:
        detail = f"{data['before']} → {data['after']}"
    elif data.get("delta") is not None:
        detail = f"{data['delta']:+d}"
    elif (data.get("count") or 1) > 1:
        detail = f"×{data['count']}"  # noqa: RUF001  a times sign, as in the GUI
    params = {
        "who": ", ".join(names[:1] if ev["kind"] == "kill" else names) or "—",
        "target": names[1] if len(names) > 1 else "—",
        "quest": titles.get(data.get("quest") or "") or data.get("quest") or "—",
        "step": data.get("step") or "—", "detail": detail,
        "companion": data.get("companion") or "—", "towards": data.get("towards") or "—",
        "skill": data.get("skill") or data.get("ability") or "—",
        "result": t("cli_event_passed" if data.get("success") else "cli_event_failed", env.locale),
        "rounds": data.get("rounds", 0), "kills": data.get("kills", 0),
        "downed": data.get("downed", 0), "crime": data.get("crime") or "—",
        "area": data.get("area") or "—", "title": data.get("title") or "—",
        "tag": t(f"cli_highlight_{data['tag']}", env.locale) if data.get("tag") else "—",
    }  # fmt: skip
    key = "cli_event_" + ev["kind"].replace(".", "_")  # one message per kind in events.KINDS
    return t(key, env.locale, **params)


def cmd_events(env: Env, args: argparse.Namespace) -> None:
    store = SessionStore.open(env.store(args.campaign))
    if args.action == "rebuild":
        env.say("cli_events_rebuilt", count=len(campaign_events.rebuild(store)))
        return
    found = campaign_events.query(
        campaign_events.index(store), _local_to_utc(args.start) if args.start else None,
        _local_to_utc(args.end) if args.end else None, args.session, args.kind,
        args.min_salience)  # fmt: skip
    if not found:
        env.say("cli_events_none")
        return
    env.say("cli_events_legend")
    titles = campaign_events.quest_titles(store)
    for ev in found:
        env.say("cli_events_row", time=_local(ev["at"]), mark=_MARK[ev["time_quality"]],
                session=ev.get("session_id") or "—", salience=ev["salience"],
                text=_event_text(env, ev, titles)
                + (t("cli_events_undone", env.locale) if ev.get("undone") else ""))  # fmt: skip


def cmd_facts(env: Env, args: argparse.Namespace) -> None:
    store = SessionStore.open(env.store(args.campaign))
    given = dict(a.partition("=")[::2] for a in args.args)
    try:
        found = facts.call(store, args.tool, given)
    except facts.FactsError as err:
        raise CliError(err.code, **err.params) from err
    print(json.dumps(found, ensure_ascii=False, indent=1), file=env.out)


def cmd_mcp(env: Env, args: argparse.Namespace) -> None:
    """Serve the campaigns to an AI client (M4-13, ADR-020), or allow it. Serving reads the
    settings and never writes them."""
    from bg3chronicles import mcp_server

    if args.action == "serve":
        root = env.root(args.campaign) if args.campaign else None
        raise SystemExit(mcp_server.run(env.config_path, root))
    if args.action == "on":
        _require_ai(env)
    if args.action in ("on", "off"):
        env.config.mcp_enabled = args.action == "on"
        config_mod.save(env.config, env.config_path)
    if not env.config.mcp_enabled:
        env.say("cli_mcp_is_off")
        return
    env.say("mcp_about")
    env.say("cli_mcp_command", command=subprocess.list2cmdline(mcp_server.command()))


def cmd_diff(env: Env, args: argparse.Namespace) -> None:
    store = env.store(args.campaign)
    if len(args.ids) not in (0, 2):
        raise CliError("diff_needs_two")
    a_id, b_id = _pick(store, args.ids, 2)
    a, a_text = _state(store, a_id)
    b, b_text = _state(store, b_id)
    d = semantic_diff(a, b, b_text, a_text)
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=1), file=env.out)
        return
    s = d["summary"]
    env.say("cli_diff_header", before=a_id, after=b_id)
    env.say("cli_diff_summary", **s)
    for q in d["quests"]["completed"]:
        env.say("cli_diff_quest_completed", quest=q["title"] or q["id"])
    for q in d["quests"]["new"]:
        env.say("cli_diff_quest_new", quest=q["title"] or q["id"])
    for m in d["party"]["changed"]:
        if "level" in m["changes"]:
            lv = m["changes"]["level"]
            env.say("cli_diff_level", name=m["name"], before=lv["before"], after=lv["after"])
    for m in d["party"]["joined"]:
        env.say("cli_diff_joined", name=m["name"])
    for m in d["party"]["left"]:
        env.say("cli_diff_left", name=m["name"])
    for ap in d["approval"]:
        before = ap["before"] if ap["before"] is not None else "—"
        env.say("cli_diff_approval", companion=ap["companion"], towards=ap["towards"],
                before=before, after=ap["after"])  # fmt: skip
    for x in d["deaths"]:
        env.say("cli_diff_death", name=x["name"] or x["internal"])


def cmd_engine(env: Env, args: argparse.Namespace) -> None:
    """The optional transcription engine (M2-17, ADR-013), under %LOCALAPPDATA%\\BG3Chronicles."""
    runtime.cleanup()
    if args.action == "install" and args.engine_only:
        env.say("cli_engine_installed_here", path=runtime.install(None, env.progress()))
    elif args.action == "install":
        cfg = env.config
        model = cfg.transcription_model if cfg.transcription_model in MODELS else DEFAULT_MODEL
        out = runtime.enable(None, model, cfg.transcription_device or "auto", env.progress())
        env.say("cli_engine_installed", model=out["model"] or "—",
                device="cuda" if out["cuda"] else "cpu")  # fmt: skip
    elif args.action == "remove":
        env.say("cli_engine_removed" if runtime.remove() else "cli_engine_removed_restart")
    else:
        ready, installed = runtime.ready(), runtime.installed()
        key = "cli_engine_installed_here" if installed else "cli_engine_bundled"
        env.say(key if ready else "cli_engine_missing", size=f"{runtime.size() / 1e6:.0f}",
                path=runtime.engine_dir())  # fmt: skip


def cmd_llm(env: Env, args: argparse.Namespace) -> None:
    """The language model that writes the journal (M2-08); keys in the Credential Manager."""
    from bg3chronicles.write import ai, keys, llm  # the SDKs are slow to import

    cfg = env.config
    if args.action in ("on", "off"):
        cfg.ai_enabled = args.action == "on"
        config_mod.save(cfg, env.config_path)
    elif args.action == "key" and args.remove and ai.settle(cfg):
        config_mod.save(cfg, env.config_path)
    try:
        if args.action == "use":
            if args.model is not None:
                cfg.llm_model = llm.valid_model(args.model)
            elif args.provider != cfg.llm_provider:
                cfg.llm_model = None  # another provider's model makes no sense
            cfg.llm_provider = args.provider
            if args.url is not None:
                cfg.ollama_url = llm.valid_url(args.url)
            config_mod.save(cfg, env.config_path)
        elif args.action == "key" and args.remove:
            gone = keys.delete(args.provider)
            env.say("cli_llm_key_removed" if gone else "cli_llm_key_none", provider=args.provider)
            return
        elif args.action == "key":
            if sys.stdin.isatty():  # pragma: no cover - interactive
                import getpass

                key = getpass.getpass(t("cli_llm_key_prompt", env.locale, provider=args.provider))
            else:
                key = sys.stdin.readline()
            keys.put(args.provider, key)
            env.say("cli_llm_key_stored", provider=args.provider)
            return
        elif args.action == "check":
            backend = llm.from_config(cfg)
            result = backend.check()
            env.say("cli_llm_check_ok", provider=backend.provider, model=result.model)
            return
    except (llm.LLMError, keys.SecretError) as err:
        raise CliError(err.code, **err.params) from err
    if not ai.enabled(cfg):
        env.say("cli_llm_is_off")
        return
    provider, model, url = llm.chosen(cfg)
    if provider == "export":
        env.say("cli_llm_export")
        return
    env.say("cli_llm_current", provider=provider, model=model or "-")
    if provider == "ollama":
        env.say("cli_llm_ollama_at", url=url)
    else:
        try:
            stored = keys.has(provider)
        except keys.SecretError as err:
            raise CliError(err.code, **err.params) from err
        env.say("cli_llm_key_here" if stored else "cli_llm_key_none", provider=provider)


def cmd_logger(env: Env, args: argparse.Namespace) -> None:
    """The Chronicle logger: what is in place, installing it (M4-05), its listeners (M4-07)."""
    if args.action == "check-signatures":
        return _check_signatures(env, args)
    game, root, running = env.game(), chron.default_root(), game_running()
    if args.action == "install":
        found = logger_install.status(game, root, running)
        if not args.script_only and not running:  # refuse before writing half of it
            if found.game is None:
                raise CliError("game_not_found")
            if found.console == "broken":
                raise CliError("logger_settings_broken", path=found.settings_path,
                               detail=found.settings_error)  # fmt: skip
        written = [logger_install.install_script(root, running)]
        if not args.script_only:
            written.append(logger_install.enable_console(game, running))
        for w in written:
            env.say("cli_logger_written" if w.changed else "cli_logger_unchanged", path=w.path)
            if w.backup:
                env.say("cli_logger_backup", path=w.backup)
    found = logger_install.status(game, root, running)
    env.say("cli_logger_game", path=found.game or t("cli_not_found", env.locale))
    env.say(f"cli_logger_extender_{found.extender}", url=found.extender_url)
    env.say(f"cli_logger_script_{found.script}", version=found.script_version or "?",
            shipped=found.shipped_version, path=found.script_path or "—")  # fmt: skip
    env.say(f"cli_logger_console_{found.console}", path=found.settings_path or "—",
            detail=found.settings_error or "")  # fmt: skip
    if found.ready:
        env.say("cli_logger_start", line=found.bootstrap)


def cmd_export(env: Env, args: argparse.Namespace) -> None:
    store = env.store(args.campaign)
    sid = args.id or _pick(store, [], 1)[0]
    try:
        cfg = load_campaign(store.root)
    except CampaignConfigError as err:
        raise CliError(err.code, **err.params) from err
    locale: Locale = args.lang or env.locale
    if args.stdout:
        note = render_note(store, sid, cfg, locale, args.texts, include_portraits=args.portraits)
        print(note.markdown, end="", file=env.out)
        return
    written = write_note(store, sid, cfg, locale, args.texts, overwrite=args.overwrite,
                         include_portraits=args.portraits)  # fmt: skip
    env.say("cli_export_written", note=written["note"], data=written["data"])


def _check_signatures(env: Env, args: argparse.Namespace) -> None:
    """The logger's listeners against the story in a save (M4-07): of the given script, else the
    one in the game's folder, else the one this app was built with."""
    save = _find_save(args.save)
    root = chron.default_root()
    installed = root / signatures.SCRIPT if root else None
    path = Path(args.script) if args.script else installed
    try:
        if path is not None and (args.script or path.is_file()):
            script, source = signatures.read_script(path), str(path)
        else:
            script, source = signatures.BUILT_IN, t("cli_logger_built_in", env.locale)
        check = signatures.check_save(save, script)
    except signatures.SignatureError as err:
        raise CliError(err.code, **{"path": path, **err.params}) from err
    env.say("cli_logger_checked", version=check.logger_version or "?", source=source,
            game=check.game_version or "?")  # fmt: skip
    for f in check.problems:
        name, kinds = f.listener.event, ", ".join(f.listener.kinds)
        if f.status == "missing":
            env.say("cli_logger_missing", event=name, kinds=kinds)
        else:
            now = " / ".join(f"({', '.join(p)})" for p in f.found)
            env.say("cli_logger_arity", event=name, arity=f.listener.arity, now=now, kinds=kinds)
    if check.problems:
        raise CliError("signatures_changed", count=len(check.problems), total=len(check.findings))
    env.say("cli_logger_ok", total=len(check.findings))


HANDLERS: dict[str, Callable[[Env, argparse.Namespace], None]] = {
    "setup": cmd_setup,
    "campaign": cmd_campaign,
    "library": cmd_library,
    "saves": cmd_saves,
    "snapshot": cmd_snapshot,
    "session": cmd_session,
    "engine": cmd_engine,
    "llm": cmd_llm,
    "events": cmd_events,
    "facts": cmd_facts,
    "mcp": cmd_mcp,
    "diff": cmd_diff,
    "export": cmd_export,
    "logger": cmd_logger,
}


def main(argv: Sequence[str] | None = None, out: TextIO | None = None,
         err: TextIO | None = None) -> int:  # fmt: skip
    out, err = out or sys.stdout, err or sys.stderr
    for stream in (out, err):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:  # UTF-8 also when redirected to a file (Windows: cp1252)
            reconfigure(encoding="utf-8", errors="replace")
    locale = normalize(config_mod.load(config_mod.default_path()).ui_language) or system_language()
    args = parser(locale).parse_args(argv)
    if args.command in (None, "gui"):
        from bg3chronicles.api.gui import run  # the core never imports the API at load time

        return run(dev=getattr(args, "dev", False), selftest=getattr(args, "selftest", None))
    env = Env(locale, out, err)
    try:
        HANDLERS[args.command](env, args)
    except CliError as e:
        print(t(f"cli_error_{e.code}", env.locale, **e.params), file=err)
        return 1
    except (SnapshotError, ExportError, SessionError, CraigZipError, CampaignConfigError,
            TranscribeError, DownloadError, logger_install.LoggerInstallError) as e:  # fmt: skip
        print(t(f"cli_error_{e.code}", env.locale, **{"error": "", **e.params}), file=err)
        return 1
    except OSError as e:
        print(t("cli_error_os", env.locale, detail=e), file=err)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

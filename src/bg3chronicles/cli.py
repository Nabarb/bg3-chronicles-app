"""``bg3c``: command line entry point. It provides only ``gui`` for now; M1-12 adds the commands
for snapshots and diffs. Help texts come from the catalogs in ``bg3chronicles.i18n``, in the
Windows display language.

Without arguments (the packaged app's shortcut) it opens the GUI.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from typing import Any

from bg3chronicles.i18n import Locale, system_language, t

DEV_PORT = 8765  # same as bg3chronicles.api.gui.DEV_PORT (not imported: the API loads lazily)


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
    p = argparse.ArgumentParser(prog="bg3c", description=t("cli_description", loc),
                                formatter_class=fmt, add_help=False)  # fmt: skip
    _localize(p, loc)
    sub = p.add_subparsers(dest="command", metavar="gui")
    gui = sub.add_parser("gui", help=t("cli_gui", loc), description=t("cli_gui", loc),
                         formatter_class=fmt, add_help=False)  # fmt: skip
    _localize(gui, loc)
    gui.add_argument("--dev", action="store_true", help=t("cli_gui_dev", loc, port=DEV_PORT))
    metavar = t("cli_report", loc)
    gui.add_argument("--selftest", metavar=metavar,
                     help=t("cli_gui_selftest", loc, metavar=metavar))  # fmt: skip
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command in (None, "gui"):
        from bg3chronicles.api.gui import run  # the core never imports the API at load time

        return run(dev=getattr(args, "dev", False), selftest=getattr(args, "selftest", None))
    return 2  # pragma: no cover - argparse rejects unknown commands first


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

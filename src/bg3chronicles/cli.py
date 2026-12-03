"""``bg3c``: command line entry point. M1-13 provides only ``gui``; M1-12 adds the commands
for snapshots and diffs, with their help texts from the i18n catalogs (M1-23).

Without arguments (the packaged app's shortcut) it opens the GUI.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bg3c")
    sub = p.add_subparsers(dest="command")
    gui = sub.add_parser("gui")
    gui.add_argument("--dev", action="store_true")
    gui.add_argument("--selftest", metavar="REPORT")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command in (None, "gui"):
        from bg3chronicles.api.gui import run  # the core never imports the API at load time

        return run(dev=getattr(args, "dev", False), selftest=getattr(args, "selftest", None))
    return 2  # pragma: no cover - argparse rejects unknown commands first


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

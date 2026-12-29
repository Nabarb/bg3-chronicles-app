"""Is the logger writing while the game runs? (M4-04)

The logger lives in the game's Lua state: loading a save ends it, and without the bootstrap line
typed again nothing is written, silently. So with the game running this looks at the logger's
folder and says what is wrong:

- ``missing``: nothing is written, and there is no ``Chronicle.lua`` in the folder, or no folder;
- ``not_started``: :data:`START_S` after the game started, or after the logger said it was closing,
  no sitting is being written. The game may simply be in its main menu: the page says so;
- ``stopped``: the sitting being written went quiet. Logger 0.3.0 writes at least every 5 minutes,
  0.2.0 was silent for up to 7, hence :data:`QUIET_S` and :data:`QUIET_OLD_S`. A save captured
  from the slot that the log did not announce proves it at once;
- ``outdated``: it writes, but it is an older version than the newest this app knows;
- ``unknown``: it writes, with a version this app does not know.

Nothing is said when the game is not running.
"""

from __future__ import annotations

import dataclasses
import re
import time
from pathlib import Path
from typing import Literal

from bg3chronicles.live import Tail, newest, parts
from bg3chronicles.sessions.chronicle import KNOWN_VERSIONS

START_S = 110.0  # within the two minutes of the exit criterion, polling included
QUIET_S = 360.0
QUIET_OLD_S = 600.0
SAVE_S = 60.0  # a captured save this much later than the last line was not announced
SCRIPT = "Chronicle.lua"
# what to type in the Script Extender console after every load (legacy/BG3Chronicle)
BOOTSTRAP = (
    'local s = Ext.IO.LoadFile("chronicle/Chronicle.lua"); local f, e = load(s); '
    'if f then f() else Ext.Utils.Print("[Chronicle] load failed: " .. tostring(e)) end'
)

Problem = Literal["missing", "not_started", "stopped", "outdated", "unknown"]


@dataclasses.dataclass(frozen=True)
class Health:
    game_running: bool
    problem: Problem | None = None
    since: float | None = None  # Unix seconds: from when nothing is recorded
    version: str | None = None  # of the sitting being written
    log: str | None = None


def _number(version: str | None) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version or ""))


def check(
    root: Path | None,
    game_since: float | None,
    tail: Tail | None,
    unannounced: float | None = None,
    now: float | None = None,
) -> Health:
    """``game_since`` as :func:`bg3chronicles.gameprocess.running_since`; ``tail`` the sitting
    the live reader follows, if any; ``unannounced`` when the last save without a marker in the
    log was captured."""
    if game_since is None:
        return Health(False)
    now = time.time() if now is None else now
    folder = tail.folder if tail else newest(root)
    if tail is not None:
        written = tail.written
    else:
        written = max((m for _, m in parts(folder)), default=0.0) if folder else 0.0
    if written < game_since or not written:  # nothing since the game was started
        if root is None or not (root / SCRIPT).is_file():
            return Health(True, "missing", game_since or None)
        late = now - game_since >= START_S
        return Health(True, "not_started" if late else None, game_since or None)
    version = tail.version if tail else None
    name = folder.name if folder else None
    if tail is not None and tail.ended:
        late = now - written >= START_S
        return Health(True, "not_started" if late else None, written, version, name)
    old = _number(version) < (0, 3)
    if now - written >= (QUIET_OLD_S if old else QUIET_S) or (
        unannounced is not None and unannounced > written + SAVE_S
    ):
        return Health(True, "stopped", written, version, name)
    if version and version not in KNOWN_VERSIONS:
        return Health(True, "unknown", None, version, name)
    if version and version != KNOWN_VERSIONS[-1]:
        return Health(True, "outdated", None, version, name)
    return Health(True, None, None, version, name)

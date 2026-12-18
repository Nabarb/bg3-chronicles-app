"""Measurements for the save capture (spike M3-02, ADR-018). Every command only reads the game's
folders: the save folder, the Chronicle logs and the campaign are never written. Copies go only
into the ``--out`` folder you give (keep it outside the repository: saves are never committed).

Commands (repo root, after ``source scripts/dev.sh``)::

    uv run python scripts/measure_capture.py logs              # Save state length from the logs
    uv run python scripts/measure_capture.py store CAMPAIGN    # size of the snapshots kept
    uv run python scripts/measure_capture.py copy --out DIR    # copy + hash + LSPK check timing
    uv run python scripts/measure_capture.py watch --out DIR   # watch the folder while you save

How the game writes the slot (measured 2026-12-16, ADR-018): at ``Running → Save`` it writes the
``.WebP``; at ``Save → Running`` it renames ``HonourMode.lsv`` to ``HonourMode.lsv.old``; 4 to
5 s later the new ``HonourMode.lsv`` appears at its full size, ``.lsv.old`` is gone, and a few
tenths of a second later the game sets its mtime to the save time (whole seconds).

``watch`` polls the Honour Mode slot every ``--interval`` seconds and prints one JSON line per
change: the files of the slot (size, mtime, ctime, read with ``stat`` only) and whether a brief,
fully shared open of the ``.lsv`` fails (sharing violation = the game holds it exclusively). When
the slot has been still for ``--settle`` seconds after a burst of changes it prints the burst's
span and copies the save into ``--out`` with its LSPK check. Every open uses
``FILE_SHARE_READ | WRITE | DELETE``, so it never stops the game writing, renaming or deleting the
file once the game has it open; a game open that wants exclusive access can still fail in the
instant the probe holds its handle, which ``--no-probe`` avoids. Stop it with Ctrl+C.

Every line of output is JSON with ``schema_version``.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import statistics
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bg3chronicles import gamepaths
from bg3chronicles.formats.lspk import Package
from bg3chronicles.sessions.chronicle import default_root

SCHEMA_VERSION = 1
_CHUNK = 1 << 20


def emit(kind: str, **fields: Any) -> None:
    print(json.dumps({"schema_version": SCHEMA_VERSION, "kind": kind, **fields}), flush=True)


def honour_slots(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_dir() and p.name.endswith("__HonourMode"))


# --------------------------------------------------------------------------- shared reads


def _open_shared(path: Path) -> Any:
    """A read handle that lets the game write, rename and delete the file meanwhile (Windows),
    wrapped as a Python file; elsewhere a plain ``open``."""
    if sys.platform != "win32":
        return open(path, "rb")
    import msvcrt

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    generic_read, share_all, open_existing = 0x80000000, 0x7, 3
    h = k32.CreateFileW(str(path), generic_read, share_all, None, open_existing, 0x80, None)
    if h in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "CreateFileW failed", str(path))
    fd = msvcrt.open_osfhandle(h, 0)
    return open(fd, "rb")


def copy_and_check(src: Path, dst: Path) -> dict[str, Any]:
    """Copy ``src`` to ``dst`` with a shared handle, hash it, open the copy as LSPK and read
    every entry. Returns timings (seconds) and the outcome."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    h = hashlib.sha256()
    with _open_shared(src) as f, open(dst, "wb") as out:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
            out.write(chunk)
    t1 = time.perf_counter()
    try:
        with Package(dst) as pkg:
            n = len(pkg.entries)
            t_index = time.perf_counter()
            usize = sum(len(pkg.read(e)) for e in pkg.entries)
        ok, error = True, None
    except Exception as ex:  # a half-written save: the point of the check
        n, usize, ok, error, t_index = 0, 0, False, repr(ex), time.perf_counter()
    t2 = time.perf_counter()
    return {
        "bytes": dst.stat().st_size,
        "sha256": h.hexdigest(),
        "copy_hash_s": round(t1 - t0, 3),
        "index_s": round(t_index - t1, 3),
        "check_s": round(t2 - t1, 3),
        "entries": n,
        "unpacked_bytes": usize,
        "lspk_ok": ok,
        "error": error,
    }


# --------------------------------------------------------------------------- logs


def save_states(root: Path) -> Iterator[dict[str, Any]]:
    """``Running → Save → Running`` spans of the ``game_state`` events, per sitting."""
    for sitting in sorted(p for p in root.iterdir() if p.is_dir()):
        lines = []
        for part in sorted(sitting.glob("part-*.jsonl")):
            for raw in part.read_text(encoding="utf-8").splitlines():
                ev = json.loads(raw)
                if ev.get("k") == "game_state":
                    lines.append(ev)
        lines.sort(key=lambda e: e["n"])
        start = None
        for ev in lines:
            if ev.get("to") == "Save":
                start = ev
            elif ev.get("from") == "Save" and start is not None:
                yield {
                    "sitting": sitting.name,
                    "start": start["clock"],
                    "save_s": round((ev["ms"] - start["ms"]) / 1000, 3),
                }
                start = None


def cmd_logs(args: argparse.Namespace) -> None:
    root = Path(args.root) if args.root else default_root()
    if root is None or not root.is_dir():
        sys.exit("Chronicle log folder not found")
    spans = list(save_states(root))
    for s in spans:
        emit("save_state", **s)
    values = [s["save_s"] for s in spans]
    if values:
        emit("save_state_summary", count=len(values), min_s=min(values), max_s=max(values),
             median_s=statistics.median(values))  # fmt: skip


# --------------------------------------------------------------------------- store


def cmd_store(args: argparse.Namespace) -> None:
    snaps = Path(args.campaign) / "snapshots"
    for d in sorted(p for p in snaps.iterdir() if p.is_dir() and not p.name.startswith(".")):
        total = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        lsv = sum(f.stat().st_size for f in (d / "save").glob("*.lsv"))
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        emit("snapshot", id=d.name, total_bytes=total, lsv_bytes=lsv,
             game_time_s=meta.get("game_time_s"), save_time=meta.get("save_time"))  # fmt: skip


# --------------------------------------------------------------------------- copy


def _slot_lsv(args: argparse.Namespace) -> Path:
    folder = Path(args.saves) if args.saves else gamepaths.savegames_dir()
    if folder is None:
        sys.exit("save folder not found")
    slots = honour_slots(folder)
    if not slots:
        sys.exit("no Honour Mode slot")
    lsv = next(slots[-1].glob("*.lsv"), None)
    if lsv is None:
        sys.exit("no .lsv in the slot")
    return lsv


def cmd_copy(args: argparse.Namespace) -> None:
    lsv = _slot_lsv(args)
    out = Path(args.out)
    for k in range(args.repeat):
        emit("copy", round=k, src=lsv.name, **copy_and_check(lsv, out / f"copy-{k}.lsv"))


# --------------------------------------------------------------------------- watch


def _stamp(t: float) -> str:
    return datetime.fromtimestamp(t, UTC).isoformat(timespec="milliseconds")


def _listing(slot: Path) -> dict[str, list[Any]]:
    st = slot.stat()  # the folder's mtime moves when an entry is created, renamed or deleted
    out: dict[str, list[Any]] = {".": [0, _stamp(st.st_mtime), _stamp(st.st_ctime)]}
    for p in slot.iterdir():
        try:
            st = p.stat()
        except OSError:  # gone between iterdir and stat
            continue
        out[p.name] = [st.st_size, _stamp(st.st_mtime), _stamp(st.st_ctime)]
    return out


def _locked(lsv: Path) -> str | None:
    try:
        with _open_shared(lsv) as f:
            f.read(4)
    except FileNotFoundError:
        return "missing"
    except OSError as ex:
        return f"{type(ex).__name__}:{getattr(ex, 'winerror', None) or ex.errno}"
    return None


def cmd_watch(args: argparse.Namespace) -> None:
    lsv = _slot_lsv(args)
    slot, out = lsv.parent, Path(args.out)
    emit("watch_start", slot=slot.name, at=_stamp(time.time()), interval_s=args.interval,
         settle_s=args.settle)  # fmt: skip
    prev: dict[str, list[Any]] | None = None
    prev_lock: str | None = None
    first_change: float | None = None  # first change of the current burst
    last_change = 0.0
    copies = 0
    try:
        while True:
            now = time.time()
            try:
                cur = _listing(slot)  # stat only: no handle that could conflict with the game
            except OSError as ex:
                emit("listing_error", at=_stamp(now), error=repr(ex))
                time.sleep(args.interval)
                continue
            lock = _locked(lsv) if args.probe else None
            if cur != prev or lock != prev_lock:
                emit("change", at=_stamp(now), files=cur, lsv_open_error=lock)
                if prev is not None:
                    first_change = first_change or now
                    last_change = now
                prev, prev_lock = cur, lock
            elif first_change is not None and now - last_change >= args.settle:
                if lsv.name not in cur:  # the game moved the old one aside (.lsv.old): wait
                    time.sleep(args.interval)
                    continue
                emit("burst", start=_stamp(first_change), end=_stamp(last_change),
                     span_s=round(last_change - first_change, 3))  # fmt: skip
                if copies < args.max_copies and lock is None:
                    try:
                        res = copy_and_check(lsv, out / f"watch-{copies:03d}.lsv")
                    except OSError as ex:
                        emit("copy_error", at=_stamp(time.time()), error=repr(ex))
                    else:
                        emit("copy", at=_stamp(time.time()), n=copies, **res)
                        copies += 1
                first_change = None
            time.sleep(args.interval)
    except KeyboardInterrupt:
        emit("watch_stop", at=_stamp(time.time()), copies=copies)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("logs", help="Save state length from the Chronicle logs")
    p.add_argument("--root", help="Chronicle log folder (default: the game's)")
    p.set_defaults(fn=cmd_logs)
    p = sub.add_parser("store", help="size of the snapshots of a campaign")
    p.add_argument("campaign")
    p.set_defaults(fn=cmd_store)
    for name, fn in (("copy", cmd_copy), ("watch", cmd_watch)):
        p = sub.add_parser(name)
        p.add_argument("--saves", help="save folder (default: the game's)")
        p.add_argument("--out", required=True, help="where copies go (outside the repository)")
        p.set_defaults(fn=fn)
    sub.choices["copy"].add_argument("--repeat", type=int, default=3)
    sub.choices["watch"].add_argument("--interval", type=float, default=0.05)
    sub.choices["watch"].add_argument("--max-copies", type=int, default=20)
    sub.choices["watch"].add_argument(
        "--settle", type=float, default=2.0, help="seconds without changes before copying"
    )
    sub.choices["watch"].add_argument(
        "--no-probe",
        dest="probe",
        action="store_false",
        help="never open the .lsv while it may be written",
    )
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()

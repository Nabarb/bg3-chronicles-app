"""Whether the game is running, and since when. Only the list of processes and their start times
are asked of Windows: the game's memory and files are not touched."""

from __future__ import annotations

import sys
from collections.abc import Iterable

from bg3chronicles.gamepaths import GAME_EXES

_SNAP_PROCESS = 0x2
_QUERY_LIMITED = 0x1000
_EPOCH = 116_444_736_000_000_000  # 1970 in FILETIME units (100 ns since 1601)


def _processes() -> list[tuple[int, str]]:
    """Ids and executable names of the running processes; none outside Windows."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]  # fmt: skip

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(Entry)]  # fmt: skip
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(_SNAP_PROCESS, 0)
    if snap is None or snap == wintypes.HANDLE(-1).value:
        return []
    out = []
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        more = k32.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            out.append((int(entry.th32ProcessID), str(entry.szExeFile)))
            more = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


def _started(pid: int) -> float | None:
    """When a process started (Unix seconds), or None when Windows does not say."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.OpenProcess(_QUERY_LIMITED, False, pid)
    if not handle:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if not k32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return None
        ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        return float((ticks - _EPOCH) / 1e7)
    finally:
        k32.CloseHandle(handle)


def running_since(names: Iterable[str] = GAME_EXES) -> float | None:
    """When the running game was started (Unix seconds); 0.0 when it runs but Windows does not
    say since when; None when it does not run."""
    wanted = {n.lower() for n in names}
    found = [_started(pid) or 0.0 for pid, name in _processes() if name.lower() in wanted]
    return max(found) if found else None

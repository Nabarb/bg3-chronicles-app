"""Read a file of the game without getting in the game's way (ADR-018).

When BG3 saves the Honour Mode slot it renames ``HonourMode.lsv`` to ``HonourMode.lsv.old``,
writes the new package, then deletes ``.lsv.old``. On Windows a handle from Python's ``open()``
shares reading and writing but not deleting, and a rename counts as a delete: while the app
holds such a handle the game's rename fails with a sharing violation, and so may that save.

:func:`open_shared` opens read-only with ``FILE_SHARE_READ | FILE_SHARE_WRITE |
FILE_SHARE_DELETE``: the game can rename or delete the file meanwhile, and the handle keeps
reading the same bytes (a renamed file is the same file under another name; a deleted one goes
away when the last handle closes). Elsewhere it is a plain ``open(path, "rb")``, which never
blocks a rename.
"""

from __future__ import annotations

import os
import sys
from typing import BinaryIO

_GENERIC_READ = 0x80000000
_SHARE_ALL = 0x1 | 0x2 | 0x4  # FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE
_OPEN_EXISTING = 3
_FILE_ATTRIBUTE_NORMAL = 0x80


def open_shared(path: str | os.PathLike[str]) -> BinaryIO:
    """Open ``path`` for binary reading, letting others write, rename and delete it."""
    if sys.platform != "win32":
        return open(path, "rb")

    import ctypes
    import msvcrt
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = k32.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]  # fmt: skip
    create.restype = wintypes.HANDLE
    name = os.fspath(path)
    handle = create(name, _GENERIC_READ, _SHARE_ALL, None, _OPEN_EXISTING,
                    _FILE_ATTRIBUTE_NORMAL, None)  # fmt: skip
    if handle is None or handle == wintypes.HANDLE(-1).value:
        code = ctypes.get_last_error()
        # winerror picks the subclass: FileNotFoundError, PermissionError, ...
        raise OSError(None, ctypes.FormatError(code).strip(), name, code)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        k32.CloseHandle(wintypes.HANDLE(handle))
        raise
    return open(fd, "rb")

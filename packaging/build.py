"""Build the Windows app: the Svelte page, PyInstaller one-folder (windowed), and optionally the
Inno Setup installer (M1-20).

Usage (repo root, after scripts/dev.ps1):
    uv run --group packaging python packaging/build.py [--skip-web] [--installer]

``--skip-web`` reuses an existing ``src/bg3chronicles/web`` (CI builds the page in the dev
environment, then runs PyInstaller from one without dev dependencies). ``--installer`` runs
``ISCC.exe`` (Inno Setup 6: ``ISCC`` environment variable, or its usual folders).

Output: ``build/app/dist/BG3Chronicles/BG3Chronicles.exe`` and
``build/installer/BG3Chronicles-<version>-setup.exe``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FRONTEND = ROOT / "frontend"
WEB = ROOT / "src" / "bg3chronicles" / "web"
I18N = ROOT / "src" / "bg3chronicles" / "i18n"
TEMPLATES = ROOT / "src" / "bg3chronicles" / "export" / "templates"
ASSETS = ROOT / "src" / "bg3chronicles" / "assets"
ICON = ASSETS / "bg3chronicles.ico"
OUT = ROOT / "build" / "app"
NAME = "BG3Chronicles"


def version() -> str:
    init = (ROOT / "src" / "bg3chronicles" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__ = "([^"]+)"', init)
    if not m:
        sys.exit("cannot read __version__")
    return m.group(1)


def build_web() -> None:
    npm = shutil.which("npm") or "npm"
    win = sys.platform == "win32"
    subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True, shell=win)


def pyinstaller() -> Path:
    if not (WEB / "index.html").is_file():
        sys.exit(f"{WEB / 'index.html'} is missing: build the page first (npm run build)")
    t0 = time.perf_counter()
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller",
            "--noconfirm", "--clean", "--onedir", "--windowed",
            "--name", NAME,
            "--icon", str(ICON),
            "--paths", str(ROOT / "src"),
            "--collect-submodules", "bg3chronicles",
            "--add-data", f"{WEB}{os.pathsep}bg3chronicles/web",
            "--add-data", f"{I18N}{os.pathsep}bg3chronicles/i18n",
            "--add-data", f"{TEMPLATES}{os.pathsep}bg3chronicles/export/templates",
            "--add-data", f"{ASSETS}{os.pathsep}bg3chronicles/assets",
            # transcription (ADR-012): the Silero VAD model and ctranslate2's DLLs (cuDNN
            # included); cuBLAS is downloaded on first GPU use, never bundled
            "--collect-data", "faster_whisper",
            "--collect-binaries", "ctranslate2",
            "--exclude-module", "nvidia",
            "--exclude-module", "onnxruntime.training",
            "--distpath", str(OUT / "dist"),
            "--workpath", str(OUT / "work"),
            "--specpath", str(OUT),
            str(HERE / "entry.py"),
        ],
        check=True,
    )  # fmt: skip
    dist = OUT / "dist" / NAME
    files = [f for f in dist.rglob("*") if f.is_file()]
    size = sum(f.stat().st_size for f in files)
    print(f"build_s={time.perf_counter() - t0:.1f} size_mb={size / 2**20:.1f} files={len(files)}")
    return dist


def find_iscc() -> Path:
    candidates = [os.environ.get("ISCC", "")]
    for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        root = os.environ.get(base)
        if root:
            candidates.append(str(Path(root) / "Inno Setup 6" / "ISCC.exe"))
            candidates.append(str(Path(root) / "Programs" / "Inno Setup 6" / "ISCC.exe"))
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c)
    sys.exit("ISCC.exe (Inno Setup 6) not found: set the ISCC environment variable")


def installer(dist: Path) -> None:
    subprocess.run(
        [
            str(find_iscc()),
            f"/DAppVersion={version()}",
            f"/DSourceDir={dist}",
            f"/O{ROOT / 'build' / 'installer'}",
            str(HERE / "installer.iss"),
        ],
        check=True,
    )


def main() -> None:
    args = sys.argv[1:]
    if "--skip-web" not in args:
        build_web()
    dist = pyinstaller()
    if "--installer" in args:
        installer(dist)


if __name__ == "__main__":
    main()

"""Build the M1-03 spike: Vite page, then PyInstaller one-folder (windowed).

Usage (repo root, after scripts/dev.ps1):
    uv run --group packaging python spikes/m1_03_packaging/build.py
``--skip-web`` reuses an existing ``web/`` (CI builds it first, then runs PyInstaller from an
environment without dev dependencies).
Output: build/spike/dist/bg3c-spike/bg3c-spike.exe
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "build" / "spike"


def main() -> None:
    if "--skip-web" in sys.argv[1:]:
        if not (HERE / "web" / "index.html").is_file():
            sys.exit("--skip-web: web/index.html is missing, run npm run build first")
    else:
        npm = shutil.which("npm") or "npm"
        subprocess.run(
            [npm, "run", "build"], cwd=HERE / "web-src", check=True, shell=sys.platform == "win32"
        )
    t0 = time.perf_counter()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onedir",
            "--windowed",
            "--name",
            "bg3c-spike",
            "--add-data",
            f"{HERE / 'web'};web",
            "--distpath",
            str(OUT / "dist"),
            "--workpath",
            str(OUT / "work"),
            "--specpath",
            str(OUT),
            str(HERE / "app.py"),
        ],
        check=True,
    )
    dist = OUT / "dist" / "bg3c-spike"
    size = sum(f.stat().st_size for f in dist.rglob("*") if f.is_file())
    files = sum(1 for f in dist.rglob("*") if f.is_file())
    print(f"build_s={time.perf_counter() - t0:.1f} size_mb={size / 2**20:.1f} files={files}")


if __name__ == "__main__":
    main()

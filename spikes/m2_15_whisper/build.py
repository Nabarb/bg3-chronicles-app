"""Build the probe as a PyInstaller one-folder app, without the NVIDIA wheels (see README)."""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "build" / "spike-whisper"

subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--console",
        "--name",
        "probe",
        "--distpath",
        str(OUT / "dist"),
        "--workpath",
        str(OUT / "work"),
        "--specpath",
        str(OUT),
        "--collect-data",
        "faster_whisper",
        "--collect-binaries",
        "ctranslate2",
        "--exclude-module",
        "nvidia",
        "--exclude-module",
        "onnxruntime.training",
        str(HERE / "probe.py"),
    ],
    check=True,
)

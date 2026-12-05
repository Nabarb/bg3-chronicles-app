"""Build the Windows icon (``src/bg3chronicles/assets/bg3chronicles.ico``) from
``packaging/icon/bg3c_icon_512.png``. Pillow is not a dependency of the project:

    uv run --no-project --with pillow python scripts/make_icon.py
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "packaging" / "icon" / "bg3c_icon_512.png"
TARGET = ROOT / "src" / "bg3chronicles" / "assets" / "bg3chronicles.ico"
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

image = Image.open(SOURCE).convert("RGBA")
image.save(TARGET, format="ICO", sizes=[(s, s) for s in SIZES])
print(TARGET, TARGET.stat().st_size)

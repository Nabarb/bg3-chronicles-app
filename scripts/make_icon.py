"""Build every raster icon from the vector ``packaging/icon/bg3c_icon.svg``, on a transparent
background: the 512 px PNG, the README image, the favicon and the Windows icon
(``src/bg3chronicles/assets/bg3chronicles.ico``: window, executable, installer).

The SVG is rendered by headless Microsoft Edge, which Windows already has. Pillow is not a
dependency of the project:

    uv run --no-project --with pillow python scripts/make_icon.py
"""

import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "packaging" / "icon" / "bg3c_icon.svg"
PNGS = {
    ROOT / "packaging" / "icon" / "bg3c_icon_512.png": 512,
    ROOT / "docs" / "img" / "icon.png": 256,
    ROOT / "frontend" / "public" / "favicon.png": 64,
}
ICO = ROOT / "src" / "bg3chronicles" / "assets" / "bg3chronicles.ico"
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
RENDER_SIZE = 2048  # rendered once, large, then scaled down


def find_edge() -> Path:
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(var, "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if edge.is_file():
            return edge
    raise SystemExit("Microsoft Edge not found: it is needed to render the SVG")


def render(svg: Path, size: int) -> Image.Image:
    # Edge's helper processes can hold the profile folder for a moment after it exits.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        page = Path(tmp) / "icon.html"
        shot = Path(tmp) / "icon.png"
        page.write_text(
            "<!DOCTYPE html><style>*{margin:0}html{overflow:hidden}img{display:block}</style>"
            f'<img src="{svg.as_uri()}" width="{size}" height="{size}">',
            encoding="utf-8",
        )
        subprocess.run(
            [
                str(find_edge()),
                "--headless",
                "--disable-gpu",
                "--no-first-run",
                f"--user-data-dir={Path(tmp) / 'profile'}",
                "--force-device-scale-factor=1",
                "--force-color-profile=srgb",  # not the profile of this monitor
                "--default-background-color=00000000",
                f"--window-size={size},{size}",
                f"--screenshot={shot}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        with Image.open(shot) as image:
            result = image.convert("RGBA")
    if result.size != (size, size) or result.getpixel((0, 0))[3] != 0:
        raise SystemExit(f"unexpected render: {result.size}, corner {result.getpixel((0, 0))}")
    return result


def scale(image: Image.Image, size: int) -> Image.Image:
    # Pillow scales RGBA with premultiplied alpha: transparent pixels do not bleed into the edge.
    small = image.resize((size, size), Image.Resampling.LANCZOS)
    # Below about 40 px the rounding is smaller than two pixels and the corner pixel is partly
    # covered: clear it, so that the corner still reads as round.
    for corner in ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)):
        small.putpixel(corner, (0, 0, 0, 0))
    return small


def main() -> None:
    image = render(SOURCE, RENDER_SIZE)
    for path, size in PNGS.items():
        scale(image, size).save(path, optimize=True)
        print(path, path.stat().st_size)
    images = [scale(image, size) for size in ICO_SIZES]
    images[-1].save(ICO, format="ICO", sizes=[(s, s) for s in ICO_SIZES], append_images=images[:-1])
    print(ICO, ICO.stat().st_size)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Render the icon sources in assets/ to the PNG files Home Assistant and the README use.

Usage: python3 scripts/render_icons.py  (needs resvg-py, Pillow; pyoxipng is optional)

The SVG files are the source of truth. Their viewBox is already trimmed to the shape and
square, as the Home Assistant brand guidelines ask, so they render 1:1.
"""

import io
import pathlib

from PIL import Image
import resvg_py

try:
    import oxipng
except ImportError:  # optional
    oxipng = None

ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

# (source, target path relative to the repository, size in pixels)
TARGETS = [
    ("icon-light.svg", "custom_components/notifier_for_github/brand/icon.png", 256),
    (
        "icon-light.svg",
        "custom_components/notifier_for_github/brand/icon@2x.png",
        512,
    ),
    (
        "icon-dark.svg",
        "custom_components/notifier_for_github/brand/dark_icon.png",
        256,
    ),
    (
        "icon-dark.svg",
        "custom_components/notifier_for_github/brand/dark_icon@2x.png",
        512,
    ),
]


def render(svg: pathlib.Path, size: int) -> bytes:
    """Render one SVG to an optimised PNG of size x size pixels."""
    png = bytes(resvg_py.svg_to_bytes(svg_path=str(svg), width=size, height=size))
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    data = out.getvalue()
    if oxipng is not None:
        data = oxipng.optimize_from_memory(
            data, level=4, strip=oxipng.StripChunks.safe()
        )
    return data


def main() -> None:
    """Render every target."""
    for source, target, size in TARGETS:
        path = ROOT / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(render(ASSETS / source, size))
        print(f"{target}: {size}x{size}")


if __name__ == "__main__":
    main()

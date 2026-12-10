#!/usr/bin/env python3
"""Convert a still picture into an animated ASCII-art GIF.

The picture is rendered through the same glyph pipeline as the video
converter (per-cell colour, fill ramp vs Sobel strokes, inner shading, double
glow) with a left-to-right light band, vertical hover, and breathing glow.

Requires: numpy, Pillow.
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from video_to_ascii import BT709, Renderer


def square(img, trim=0.004):
    """Centre-crop to a square: the cell grid is 9x14, so odd aspects distort.
    A hair is trimmed from the edges — screenshots often carry a 1-2 px white
    border, which the glow turns into a bright line down the side."""
    w, h = img.size
    s = min(w, h)
    x, y = (w - s) // 2, (h - s) // 2
    img = img.crop((x, y, x + s, y + s))
    pad = round(s * trim)
    return img.crop((pad, pad, s - pad, s - pad)) if pad else img


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="picture (jpg/png/webp)")
    ap.add_argument("output", nargs="?", help="output .gif")
    ap.add_argument("--cols", type=int, default=180)
    ap.add_argument("--mode", choices=["hybrid", "fill"], default="hybrid")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--glow", type=float, default=1.0)
    ap.add_argument("--inner", type=float, default=0.6)
    ap.add_argument("--sat", type=float, default=2.2)
    ap.add_argument("--bright", type=float, default=1.4)
    ap.add_argument("--gamma", type=float, default=1.0)
    ap.add_argument("--edge-pct", type=float, default=82.0)
    ap.add_argument("--colour-mode", choices=["mean", "mix", "peak"], default="mix")
    ap.add_argument("--frames", type=int, default=36, help="loop length in frames")
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--hover", type=float, default=14.0, help="vertical float amplitude in px")
    ap.add_argument("--size", type=int, default=800, help="GIF edge length in px")
    ap.add_argument("--still", help="also write a single preview PNG here")
    a = ap.parse_args()

    if not (a.output or a.still):
        ap.error("output path required (or use --still)")
    if any(Path(path).resolve() == Path(a.input).resolve()
           for path in (a.output, a.still) if path):
        ap.error("input and output must be different files")
    if a.output and (Path(a.output).suffix.lower() != ".gif" or a.frames < 2):
        ap.error("an animated output requires a .gif path and at least two frames")
    if a.fps <= 0 or a.size <= 0:
        ap.error("fps and size must be positive")

    src = square(Image.open(a.input).convert("RGB"))
    frame = np.asarray(src)
    print(f"picture {src.width}x{src.height} -> square | cols {a.cols} | gif {a.size}px "
          f"{a.frames}f @{a.fps}fps")

    r = Renderer(a.cols, a.mode, a.width, a.height, 1.0, a.glow, a.inner, a.sat,
                 a.edge_pct, "mean", a.bright, 1.0, "", a.colour_mode, a.gamma)
    lum = (r.grids(frame) @ BT709).ravel()               # contrast from the picture itself
    lo, hi = np.percentile(lum, 1), np.percentile(lum, 99)
    print(f"grid {r.cols}x{r.rows} cells {r.cw}x{r.ch}px | contrast lo={lo:.3f} hi={hi:.3f}")

    size = a.size
    out = []
    total = 1 if (a.still and not a.output) else a.frames
    for i in range(total):
        arr = r.render(frame, lo, hi, phase=i / max(a.frames, 1))
        if a.hover:                                       # the art floats over its own glow
            dy = int(round(a.hover * np.sin(2 * np.pi * i / max(a.frames, 1))))
            if dy:
                layer = Image.fromarray(arr)
                plate = Image.new("RGB", layer.size, (0, 0, 0))
                plate.paste(layer, (0, dy))
                arr = np.asarray(plate)
        im = Image.fromarray(arr).resize((size, size), Image.LANCZOS)
        out.append(im)
        if (i + 1) % 12 == 0:
            print(f"frame {i + 1}/{total} ...", flush=True)

    if a.still:
        Path(a.still).parent.mkdir(parents=True, exist_ok=True)
        out[0].save(a.still)
        print("wrote", a.still)

    if not a.output:
        return

    # one palette for the whole loop: per-frame palettes make the glow flicker
    picks = out[::max(1, len(out) // 3)][:3]
    sheet = Image.new("RGB", (size, size * len(picks)))
    for j, im in enumerate(picks):
        sheet.paste(im, (0, size * j))
    pal = sheet.quantize(colors=255, method=Image.MEDIANCUT, dither=Image.NONE)
    frames = [im.quantize(palette=pal, dither=Image.FLOYDSTEINBERG) for im in out]

    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(a.output, save_all=True, append_images=frames[1:],
                   duration=max(20, round(1000 / a.fps / 10) * 10), loop=0,
                   optimize=True, disposal=1)
    mb = Path(a.output).stat().st_size / 1e6
    print(f"done: {len(frames)} frames -> {a.output} ({mb:.2f} MB)")


if __name__ == "__main__":
    main()

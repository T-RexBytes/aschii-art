#!/usr/bin/env python3
"""Lain holding the black cat (EU-star flag), ASCII-rendered and gently animated.

Lain, the cat and the stars keep stable glyphs; only the blue flag background
shimmers (per-frame glyph re-pick within its brightness level plus a small
brightness jitter, the same technique as lain/lain_to_ascii.py), and each
yellow star twinkles on its own phase with a fixed sparkle that fades in and
out. The picture converter's left-to-right laminar band runs underneath.
Nothing moves up or down and there is no hover/bob: the artwork stays locked
in place and its pose never changes (AGENTS.md rule 10).

Outputs an animated looping GIF (single shared palette) plus a silent MP4.
Requires: numpy, Pillow, ffmpeg on PATH (MP4 only).
"""
import argparse
import sys
from collections import deque
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from image_to_ascii import square  # noqa: E402
from video_to_ascii import BT709, Renderer, encode_silent_video  # noqa: E402

SPARKLE_RGB = np.array([255.0, 214.0, 64.0], dtype=np.float32)


def star_clusters(col):
    """Label yellow cells on the cell grid; return (id grid, cluster centres).

    The mask is dilated by one cell before labelling so a star whose thin
    points barely miss the threshold stays one cluster; specks smaller than
    20 cells (skin highlights, star fragments hidden behind the cat) drop out.
    """
    r, g, b = col[..., 0], col[..., 1], col[..., 2]
    yellow = (r > 0.45) & (g > 0.35) & ((r - b) > 0.28) & ((g - b) > 0.15)
    grown = yellow.copy()
    pad = np.pad(yellow, 1)
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        grown |= pad[1 + dy:1 + dy + yellow.shape[0], 1 + dx:1 + dx + yellow.shape[1]]
    ids = np.full(yellow.shape, -1, int)
    centres = []
    for y0 in range(yellow.shape[0]):
        for x0 in range(yellow.shape[1]):
            if not grown[y0, x0] or ids[y0, x0] >= 0:
                continue
            cells, queue = [], deque([(y0, x0)])
            ids[y0, x0] = -2
            while queue:
                y, x = queue.popleft()
                cells.append((y, x))
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < yellow.shape[0] and 0 <= nx < yellow.shape[1] \
                            and grown[ny, nx] and ids[ny, nx] == -1:
                        ids[ny, nx] = -2
                        queue.append((ny, nx))
            real = [c for c in cells if yellow[c]]
            if len(real) < 20:
                continue
            cid = len(centres)
            for cy, cx in cells:
                ids[cy, cx] = cid
            centres.append(np.mean(real, axis=0))  # (row, col) centroid
    ids[ids == -2] = -1
    return ids, centres


def sparkle_sprite(px):
    """A four-point sparkle (long vertical/horizontal points, narrow waist)."""
    sprite = Image.new("L", (px, px), 0)
    c = px / 2
    waist = px * 0.07
    points = [(c, 0), (c + waist, c - waist), (px, c), (c + waist, c + waist),
              (c, px), (c - waist, c + waist), (0, c), (c - waist, c - waist)]
    ImageDraw.Draw(sprite).polygon(points, fill=255)
    return np.asarray(sprite, np.float32) / 255.0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", nargs="?", default=str(Path(__file__).parent / "lain-cat.jpg"))
    ap.add_argument("--output", nargs="?", default=str(Path(__file__).parent / "lain-cat_ascii.gif"))
    ap.add_argument("--cols", type=int, default=180)
    ap.add_argument("--frames", type=int, default=36)
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--size", type=int, default=800)
    ap.add_argument("--sat", type=float, default=2.0)
    ap.add_argument("--bright", type=float, default=2.0)
    ap.add_argument("--gamma", type=float, default=0.80)
    ap.add_argument("--edge-pct", type=float, default=88.0)
    ap.add_argument("--glow", type=float, default=1.15)
    ap.add_argument("--inner", type=float, default=0.6)
    ap.add_argument("--shimmer", type=float, default=0.11,
                    help="blue-background brightness jitter half-range (0.11 -> 0.89..1.11)")
    ap.add_argument("--shimmer-hold", type=int, default=3,
                    help="frames each shimmer re-roll is held (1 = boil every frame)")
    ap.add_argument("--twinkle", type=float, default=0.30,
                    help="star brightness pulse amplitude")
    ap.add_argument("--sparkle", type=float, default=0.85,
                    help="star-centre sparkle strength (0 disables)")
    ap.add_argument("--mp4-fps", type=int, default=15)
    ap.add_argument("--no-mp4", action="store_true", help="skip the silent MP4 beside the GIF")
    ap.add_argument("--still-phase", type=float, default=None,
                    help="write one preview PNG at this loop phase instead of the GIF")
    a = ap.parse_args()

    if Path(a.output).resolve() == Path(a.input).resolve():
        ap.error("input and output must be different files")

    src = square(Image.open(a.input).convert("RGB"))
    frame = np.asarray(src)
    r = Renderer(a.cols, "hybrid", 1080, 1080, 1.0, a.glow, a.inner, a.sat,
                 a.edge_pct, "mean", a.bright, 1.0, "", "mix", a.gamma)
    col = r.grids(frame)
    lum = (col @ BT709).ravel()
    lo, hi = np.percentile(lum, 1), np.percentile(lum, 99)
    print(f"source {src.width}x{src.height} -> square | grid {r.cols}x{r.rows} "
          f"cells {r.cw}x{r.ch}px | contrast lo={lo:.3f} hi={hi:.3f}")

    # Zones from the source's own cell colours: blue flag (shimmers), yellow
    # stars (twinkle, glyphs stable), everything else (Lain/cat: fully stable).
    blue = (col[..., 2] > col[..., 0] + 0.08) & (col[..., 2] > col[..., 1] + 0.03) & (col[..., 2] > 0.15)
    star_ids, centres = star_clusters(col)
    blue &= star_ids < 0
    offsets = np.array([(i * 0.381966) % 1.0 for i in range(len(centres))])  # golden-ratio stagger
    print(f"shimmer (blue) cells: {blue.mean():.0%} | stars: {len(centres)}")
    base_hash = r.hash.copy()
    sparkle = sparkle_sprite(110) if a.sparkle > 0 else None
    rng = np.random.default_rng(2027)

    shimmer_cache = {}

    def render_frame(i):
        phase = i / a.frames
        # Background-only shimmer: re-pick glyphs within each cell's level and
        # jitter brightness a little; subject and star glyphs never change.
        # Re-rolls are held for --shimmer-hold frames so the flag churns
        # gently instead of boiling at full frame rate.
        r.hash = base_hash.copy()
        block = i // max(1, a.shimmer_hold)
        if blue.any() and shimmer_cache.get("block") != block:
            cells = np.ones((r.rows, r.cols), np.float32)
            cells[blue] = rng.uniform(1 - a.shimmer, 1 + a.shimmer, int(blue.sum()))
            shimmer_cache.update(block=block,
                                 hash=rng.integers(0, 9973, int(blue.sum())),
                                 cells=cells)
        if blue.any():
            r.hash[blue] = shimmer_cache["hash"]
        arr = r.render(frame, lo, hi, phase=phase).astype(np.float32)
        view = arr[:r.gh, :r.gw]
        if a.shimmer > 0 and blue.any():
            cells = shimmer_cache["cells"]
            view *= np.repeat(np.repeat(cells, r.ch, axis=0), r.cw, axis=1)[..., None]
        # Stars: smooth pulse, two full cycles per loop (seamless), per-star phase.
        if len(centres) and a.twinkle > 0:
            mult = np.ones((r.rows, r.cols), np.float32)
            for cid, off in enumerate(offsets):
                s = np.sin(2 * np.pi * (2 * phase + off))
                mult[star_ids == cid] = 1.0 + a.twinkle * s
            view *= np.repeat(np.repeat(mult, r.ch, axis=0), r.cw, axis=1)[..., None]
        # Sparkles sit fixed on each star centre; only their opacity breathes.
        if sparkle is not None:
            sh, sw = sparkle.shape
            for (cy, cx), off in zip(centres, offsets):
                pulse = (0.5 + 0.5 * np.sin(2 * np.pi * (2 * phase + off))) ** 2
                if pulse <= 0.02:
                    continue
                px, py = int(cx * r.cw), int(cy * r.ch)
                x0, y0 = max(0, px - sw // 2), max(0, py - sh // 2)
                x1, y1 = min(r.gw, x0 + sw), min(r.gh, y0 + sh)
                s = sparkle[y0 - (py - sh // 2):y1 - (py - sh // 2),
                            x0 - (px - sw // 2):x1 - (px - sw // 2)]
                view[y0:y1, x0:x1] += s[..., None] * SPARKLE_RGB * (a.sparkle * pulse)
        return np.clip(arr, 0, 255).astype(np.uint8)

    if a.still_phase is not None:
        i = int(round(a.still_phase * (a.frames - 1)))
        out = Path(__file__).parent / f"still_{a.still_phase}.png"
        Image.fromarray(render_frame(i)).resize((a.size, a.size), Image.LANCZOS).save(out)
        print("wrote", out)
        return

    full = [render_frame(i) for i in range(a.frames)]

    output = Path(a.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if not a.no_mp4:
        mp4 = output.with_suffix(".mp4")
        n = encode_silent_video(full, mp4, 1080, 1080, a.mp4_fps, 17)
        print(f"done: {n} frames -> {mp4} ({mp4.stat().st_size / 1e6:.2f} MB, silent)")

    small = [Image.fromarray(f).resize((a.size, a.size), Image.LANCZOS) for f in full]
    # One palette for the whole loop: per-frame palettes would flicker.
    picks = small[::max(1, len(small) // 3)][:3]
    sheet = Image.new("RGB", (a.size, a.size * len(picks)))
    for j, im in enumerate(picks):
        sheet.paste(im, (0, a.size * j))
    pal = sheet.quantize(colors=255, method=Image.MEDIANCUT, dither=Image.NONE)
    frames = [im.quantize(palette=pal, dither=Image.FLOYDSTEINBERG) for im in small]

    with TemporaryDirectory(prefix=".ascii-", dir=output.parent) as directory:
        staged = Path(directory) / output.name
        frames[0].save(staged, save_all=True, append_images=frames[1:],
                       duration=max(20, round(1000 / a.fps / 10) * 10), loop=0,
                       optimize=True, disposal=1)
        staged.replace(output)
    print(f"done: {len(frames)} frames -> {output} ({output.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()

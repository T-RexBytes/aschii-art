#!/usr/bin/env python3
"""Club Cyberia Lain, ASCII-rendered in the blue style of lain/style.mp4.

Two zones, one mask: Lain (and the foreground table/hands/bottle) render in
warm monochrome with stable glyphs; the crowd behind her renders in the
reference's cyan-blue with per-frame glyph shimmer. The top-left title block
is painted out on a copy first (the source file is never touched). Animation
is the picture converter's laminar band only — no vertical motion, ever
(AGENTS.md rule 10) — looped seamlessly.

Outputs a silent MP4 plus a looping GIF preview (single shared palette).
Requires: numpy, Pillow, ffmpeg on PATH.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_to_ascii import BT709, Renderer, encode_silent_video, find_font
from PIL import ImageFont

# Lain's outline in normalised source coordinates (traced from lain.jpg):
# hair/head, shoulders, jacket body down to where the table starts.
LAIN_OUTLINE = [
    (0.485, 0.235), (0.555, 0.245), (0.585, 0.290), (0.592, 0.360),
    (0.586, 0.435), (0.572, 0.475), (0.600, 0.505), (0.640, 0.535),
    (0.662, 0.560), (0.682, 0.630), (0.676, 0.760), (0.666, 0.878),
    (0.535, 0.878), (0.372, 0.878), (0.302, 0.862), (0.306, 0.700),
    (0.316, 0.582), (0.356, 0.536), (0.396, 0.506), (0.416, 0.475),
    (0.406, 0.420), (0.400, 0.350), (0.422, 0.272),
]
TEXT_BLOCK = (0.0, 0.565, 0.0, 0.278)   # title block to paint out (x0,x1,y0,y1)
BLUE = np.array([0.20, 1.02, 1.45], dtype=np.float32)    # style.mp4 bright glyphs ~ (35,160,225)
WARM = np.array([1.06, 0.97, 0.86], dtype=np.float32)    # Lain's warm monochrome
# The reference's randomness, measured from style.mp4 crops: a coarse grid
# (~25 cols across) of symbols re-rolled completely every frame — Latin,
# digits, punctuation and dingbats (hearts, notes, blocks, arrows) — bright
# cyan over a dim blue image. Segoe UI Symbol covers the dingbats; Consolas
# (find_font) does not, so the atlas mixes both.
OVERLAY_LATIN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789#$%&*+/<=>?@[]^_~|"
OVERLAY_SYMBOLS = "♥♪♣♦▲■●◆★←↑→↓↔☰✚✖⚡☠♞⌘☯☺♠♥"
OVERLAY_BRIGHT = np.array([0.16, 0.84, 1.0], dtype=np.float32) * 255.0


def centre_square(arr):
    """Centre-crop a square from an HxW[xC] array (same box for frame and mask)."""
    h, w = arr.shape[:2]
    s = min(h, w)
    y, x = (h - s) // 2, (w - s) // 2
    return arr[y:y + s, x:x + s]


def build_mask(frame):
    """1.0 on Lain/foreground (non-blue), 0.0 on the crowd (blue)."""
    h, w = frame.shape[:2]
    f = frame.astype(np.float32) / 255.0
    poly = Image.new("L", (w, h), 0)
    ImageDraw.Draw(poly).polygon(
        [(round(px * w), round(py * h)) for px, py in LAIN_OUTLINE], fill=255)
    mask = np.asarray(poly, np.float32) / 255.0
    lum = f @ BT709
    warm = ((f[..., 0] - f[..., 1] > 0.035) & (f[..., 1] - f[..., 2] > 0.018)
            & (lum > 0.28))                       # her peach skin/jacket, hands, paper
    mask = np.maximum(mask, warm.astype(np.float32))
    mask[int(0.855 * h):, :] = 1.0                # foreground plane: table, hands
    mask[int(0.61 * h):, :int(0.118 * w)] = 1.0   # the bottle, held in the foreground
    return mask


def clean(frame):
    """Paint the top-left title block black on a copy (background there is ~black)."""
    out = frame.copy()
    h, w = frame.shape[:2]
    x0, x1, y0, y1 = (round(v) for v in (TEXT_BLOCK[0] * w, TEXT_BLOCK[1] * w,
                                         TEXT_BLOCK[2] * h, TEXT_BLOCK[3] * h))
    out[y0:y1, x0:x1] = 0
    return out


def boost_detail(frame, mask01, gain, radius=10):
    """Local-contrast detail boost inside the Lain zone only.

    Her eyes are a thin iris band barely darker than the flat skin, so at
    cell scale they vanish. Expanding luminance around a local blur darkens
    the iris/outlines against the skin; flat jacket areas (no detail) are
    unchanged. This is a grade on the source pixels, not drawn features.
    """
    if gain <= 0:
        return frame
    f = frame.astype(np.float32)
    grey = f @ BT709
    blur = np.asarray(Image.fromarray(grey.astype(np.uint8))
                      .filter(ImageFilter.GaussianBlur(radius)), np.float32)
    boosted = np.clip(grey + gain * (grey - blur) * mask01, 0, 255)
    scale = np.where(grey > 1, boosted / np.maximum(grey, 1), 1.0)
    return np.clip(f * scale[..., None], 0, 255).astype(np.uint8)


def tint(arr, mask_px, jitter_px=None):
    """Recolour a monochrome render: blue crowd, warm Lain, feathered between.

    The crowd's source luminance is very low (silhouettes on black), so its
    blue gets a shadow lift the warm zone does not: faint crowd detail must
    read at the reference's brightness, while Lain's flat jacket must not clip.
    """
    a = arr.astype(np.float32)
    lum = (a @ BT709)[..., None]
    lifted = 255.0 * np.clip((lum / 255.0 - 0.015) / 0.985, 0, 1) ** 0.50
    if jitter_px is not None:                     # per-cell crowd flicker (glyph re-pick alone is subtle)
        lifted = lifted * jitter_px[..., None]
    blue = np.clip(lifted * (BLUE * 0.92), 0, 255)
    warm = np.clip(lum * WARM, 0, 255)
    m = mask_px[..., None]
    return np.clip(warm * m + blue * (1 - m), 0, 255).astype(np.uint8)


def build_overlay_atlas(pw, ph):
    """Pre-render one sprite per overlay symbol; drop any with no ink (missing glyphs)."""
    latin_font = find_font(max(10, round(ph * 0.66)))
    try:
        sym_font = ImageFont.truetype(r"C:\Windows\Fonts\seguisym.ttf", round(ph * 0.66))
    except OSError:
        sym_font = latin_font
    atlas = []
    for ch in OVERLAY_LATIN:
        atlas.append((ch, latin_font))
    for ch in OVERLAY_SYMBOLS:
        atlas.append((ch, sym_font))
    sprites = []
    for ch, font in atlas:
        cell = Image.new("L", (pw, ph), 0)
        d = ImageDraw.Draw(cell)
        bb = d.textbbox((0, 0), ch, font=font)
        d.text(((pw - (bb[2] - bb[0])) / 2 - bb[0], (ph - (bb[3] - bb[1])) / 2 - bb[1]),
               ch, font=font, fill=255)
        a = np.asarray(cell, np.float32) / 255.0
        if (a > 0.04).sum() >= 6:
            sprites.append(a)
    return np.stack(sprites)                      # (N, ph, pw)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", nargs="?", default=str(Path(__file__).parent / "lain.jpg"))
    ap.add_argument("--out-dir", default=str(Path(__file__).parent))
    ap.add_argument("--cols", type=int, default=180)
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--frames", type=int, default=72, help="loop length in frames")
    ap.add_argument("--gif-fps", type=int, default=15)
    ap.add_argument("--mp4-fps", type=int, default=24)
    ap.add_argument("--hover", type=float, default=0.0,
                    help="vertical bob amplitude in px; project rule: keep 0 (AGENTS.md rule 10)")
    ap.add_argument("--bright", type=float, default=1.4)
    ap.add_argument("--gamma", type=float, default=0.55)
    ap.add_argument("--glow", type=float, default=0.8)
    ap.add_argument("--inner", type=float, default=0.95)
    ap.add_argument("--edge-pct", type=float, default=72.0)
    ap.add_argument("--sample", choices=["mean", "point"], default="mean",
                    help="mean: cell-average sampling (point aliases on the bang fringe)")
    ap.add_argument("--hi-scale", type=float, default=1.2,
                    help="multiply the 99th-percentile hi so flat bright areas keep detail")
    ap.add_argument("--detail", type=float, default=5.0,
                    help="local-detail boost inside the Lain zone (eyes/outlines vs flat skin)")
    ap.add_argument("--detail-radius", type=int, default=26,
                    help="blur radius for detail boost; wide enough to ignore canvas grain")
    ap.add_argument("--overlay-pitch", type=int, default=36,
                    help="style.mp4 symbol-overlay cell width in px (coarse grid, crowd only)")
    ap.add_argument("--overlay-strength", type=float, default=0.95)
    ap.add_argument("--still", help="write one preview PNG here instead of the full render")
    ap.add_argument("--still-phase", type=float, default=0.25)
    a = ap.parse_args()

    src = Image.open(a.input).convert("RGB")
    frame0 = clean(np.asarray(src))
    mask0 = centre_square(build_mask(frame0))
    frame = boost_detail(centre_square(frame0), mask0, a.detail, a.detail_radius)
    print(f"source {src.width}x{src.height} -> square {frame.shape[1]}x{frame.shape[0]} "
          f"| cols {a.cols} | frames {a.frames}")

    r = Renderer(a.cols, "hybrid", a.width, a.width, 1.0, a.glow, a.inner, 0.0,
                 a.edge_pct, a.sample, a.bright, 1.0, "", "mean", a.gamma)
    lum = (r.grids(frame) @ BT709).ravel()
    lo, hi = np.percentile(lum, 1), np.percentile(lum, 99) * a.hi_scale
    print(f"grid {r.cols}x{r.rows} cells {r.cw}x{r.ch}px | contrast lo={lo:.3f} hi={hi:.3f}")

    # Cell mask -> feathered pixel mask on the render canvas.
    cell_img = Image.fromarray((mask0 * 255).astype(np.uint8)).resize((r.cols, r.rows), Image.BOX)
    cell = np.asarray(cell_img, np.float32) / 255.0
    # Dilate by ~7 cells so Lain's wide glow halo stays in the warm zone
    # (the shimmer mask below keeps using the undilated cell grid).
    cell_img = cell_img.filter(ImageFilter.MaxFilter(15))
    px = Image.fromarray((cell * 255).astype(np.uint8)).resize((r.gw, r.gh), Image.BILINEAR)
    px = px.filter(ImageFilter.GaussianBlur(max(2, r.cw)))
    # Soft-threshold the feather so the warm zone swallows Lain's glow halo
    # instead of leaving a blue fringe around her silhouette.
    soft = np.clip((np.asarray(px, np.float32) / 255.0 - 0.30) / 0.35, 0, 1)
    canvas_mask = np.zeros((a.width, a.width), np.float32)
    canvas_mask[:r.gh, :r.gw] = soft
    crowd_cells = cell < 0.5
    base_hash = r.hash.copy()
    print(f"crowd (blue, shimmer) cells: {crowd_cells.mean():.0%} of grid")

    # style.mp4 symbol overlay: coarse grid, random symbols re-rolled each frame,
    # crowd zone only, gated by source luminance so the black background stays empty.
    pw = a.overlay_pitch
    ph = round(pw * 1.35)
    cols_o, rows_o = int(np.ceil(a.width / pw)), int(np.ceil(a.width / ph))
    atlas_o = build_overlay_atlas(pw, ph)
    lum_o = np.asarray(Image.fromarray(np.clip(frame @ BT709, 0, 255).astype(np.uint8))
                       .resize((cols_o, rows_o), Image.BOX), np.float32) / 255.0
    crowd_o = np.asarray(Image.fromarray((cell * 255).astype(np.uint8))
                         .resize((cols_o, rows_o), Image.BOX), np.float32) / 255.0
    active_o = (crowd_o < 0.5) & (lum_o > 0.038)
    inten_base = np.where(active_o,
                          0.22 + 0.78 * np.clip((lum_o - 0.038) / 0.30, 0, 1) ** 0.6, 0.0)
    print(f"symbol overlay: {cols_o}x{rows_o} grid, {atlas_o.shape[0]} symbols, "
          f"{active_o.mean():.0%} cells active")

    rng = np.random.default_rng(7)

    def render_frame(i):
        # Crowd glyphs re-picked within their brightness level each frame (the
        # reference shimmer); Lain's glyphs stay fixed.
        r.hash = base_hash.copy()
        r.hash[crowd_cells] = rng.integers(0, 9973, int(crowd_cells.sum()))
        # Per-cell brightness jitter on the crowd only, re-rolled every frame:
        # together with the glyph re-pick this is the reference's boiling noise.
        cells = rng.uniform(0.75, 1.25, (r.rows, r.cols)).astype(np.float32)
        cells[~crowd_cells] = 1.0
        jpx = np.asarray(Image.fromarray(cells).resize((r.gw, r.gh), Image.NEAREST),
                         np.float32)
        jitter = np.ones((a.width, a.width), np.float32)
        jitter[:r.gh, :r.gw] = jpx
        arr = r.render(frame, lo, hi, phase=i / a.frames)
        arr = tint(arr, canvas_mask, jitter)
        # Random-symbol overlay (the reference's per-frame character boiling):
        # every active crowd cell gets a brand-new random symbol each frame.
        idx = rng.integers(0, atlas_o.shape[0], (rows_o, cols_o))
        glyph_o = atlas_o[idx].transpose(0, 2, 1, 3).reshape(rows_o * ph, cols_o * pw)
        inten = inten_base * rng.uniform(0.5, 1.2, (rows_o, cols_o)) * a.overlay_strength
        inten_up = np.repeat(np.repeat(inten, ph, axis=0), pw, axis=1)
        h_o, w_o = min(a.width, glyph_o.shape[0]), min(a.width, glyph_o.shape[1])
        add = (glyph_o[:h_o, :w_o] * inten_up[:h_o, :w_o])[..., None] * OVERLAY_BRIGHT
        arr = arr.astype(np.float32)
        arr[:h_o, :w_o] = np.clip(arr[:h_o, :w_o] + add, 0, 255)
        arr = arr.astype(np.uint8)
        if a.hover:                                # the art floats over its own glow
            dy = int(round(a.hover * np.sin(2 * np.pi * i / a.frames)))
            if dy:
                plate = Image.new("RGB", (a.width, a.width), (0, 0, 0))
                plate.paste(Image.fromarray(arr), (0, dy))
                arr = np.asarray(plate)
        return arr

    if a.still:
        i = int(round(a.still_phase * (a.frames - 1)))
        Image.fromarray(render_frame(i)).save(a.still)
        print("wrote", a.still)
        return

    frames = [render_frame(i) for i in range(a.frames)]
    out_dir = Path(a.out_dir)

    mp4 = out_dir / "lain-ascii.mp4"
    n = encode_silent_video([f for f in frames], mp4, a.width, a.width, a.mp4_fps, 17)
    print(f"done: {n} frames -> {mp4} ({mp4.stat().st_size / 1e6:.2f} MB, silent)")

    size = 800
    small = [Image.fromarray(f).resize((size, size), Image.LANCZOS) for f in frames]
    picks = small[::max(1, len(small) // 3)][:3]
    sheet = Image.new("RGB", (size, size * len(picks)))
    for j, im in enumerate(picks):
        sheet.paste(im, (0, size * j))
    pal = sheet.quantize(colors=255, method=Image.MEDIANCUT, dither=Image.NONE)
    gif_frames = [im.quantize(palette=pal, dither=Image.FLOYDSTEINBERG) for im in small]
    gif = out_dir / "lain-ascii.gif"
    gif_frames[0].save(gif, save_all=True, append_images=gif_frames[1:],
                       duration=max(20, round(1000 / a.gif_fps / 10) * 10), loop=0,
                       optimize=True, disposal=1)
    print(f"done: {len(gif_frames)} frames -> {gif} ({gif.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()

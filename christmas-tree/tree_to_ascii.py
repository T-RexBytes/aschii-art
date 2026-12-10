#!/usr/bin/env python3
"""Animate one decorated tree: plain tree first, decorations in sequence.

Built on the shared Renderer from video_to_ascii. One representative frame of
the source clip supplies all detail: the foliage silhouette is isolated, the
existing ornaments are inpainted away for a plain tree, then the real source
pixels are revealed in order - lights spiralling bottom->top, baubles one
after another, bows, and the star last - each frame through the ASCII renderer.

Output is a silent square MP4. Requires: numpy, Pillow, ffmpeg.
"""
import argparse
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_to_ascii import BT709, Renderer, decode_at, encode_silent_video

CW, CH = 720, 1280          # canonical working size for the segmentation geometry
TOP, BOT = 92, 1042         # foliage span inside the crop (crop starts at y=32)
TURNS = 3.0                 # light spiral turns over the full height


def dilate(m, r):
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dy == 0 and dx == 0:
                continue
            out |= np.roll(np.roll(m, dy, 0), dx, 1)
    return out


def smooth_extents(a, medw=31, avgw=21, passes=2):
    a = a.copy()
    idx = np.arange(len(a)); good = ~np.isnan(a)
    a = np.interp(idx, idx[good], a[good])
    for _ in range(passes):
        b = a.copy(); h = medw // 2
        for i in range(len(a)):
            b[i] = np.median(a[max(0, i - h):i + h + 1])
        a = b; b = a.copy(); h = avgw // 2
        for i in range(len(a)):
            b[i] = np.mean(a[max(0, i - h):i + h + 1])
        a = b
    return a


def silhouette(crop):
    """Tree outline: candidate foliage/hot pixels inside an expanding cone,
    robust per-row extents, smoothed, kept within a sane cone envelope."""
    H, W = crop.shape[:2]
    R, G, B = crop[..., 0], crop[..., 1], crop[..., 2]
    lum = crop @ BT709
    fol = (G >= R - 16) & (G >= B - 3) & (lum > 12) & (lum < 190)
    cand = fol | ((lum > 105) & (B < R + 38))
    yy, xx = np.mgrid[0:H, 0:W]
    t = np.clip((yy - TOP) / (BOT - TOP), 0, 1)
    half = 14 + 365 * t
    cx = 360 + 8 * np.sin(t * np.pi)
    allow = np.abs(xx - cx) <= half * 1.22 + 18
    L = np.full(H, np.nan); Rr = np.full(H, np.nan)
    for y in range(TOP, BOT + 1):
        xs = np.flatnonzero(cand[y] & allow[y])
        if len(xs) >= 8:
            L[y] = np.percentile(xs, 1.5); Rr[y] = np.percentile(xs, 98.5)
    L2 = smooth_extents(L); R2 = smooth_extents(Rr)
    c = cx[:, 0]; h = half[:, 0]
    L2 = np.clip(L2, c - h * 1.18 - 14, c - h * 0.82)
    R2 = np.clip(R2, c + h * 0.82, c + h * 1.18 + 14)
    mask = np.zeros((H, W), bool)
    for y in range(TOP, BOT + 1):
        mask[y, int(max(0, np.floor(L2[y]))):int(min(W, np.ceil(R2[y]) + 1))] = True
    return mask, L2, R2


def components(mask, cell=5, min_cells=3):
    """Connected components on a coarse grid (pure numpy/PIL-free BFS)."""
    H, W = mask.shape
    gh, gw = H // cell, W // cell
    grid = mask[:gh * cell, :gw * cell].reshape(gh, cell, gw, cell).mean(axis=(1, 3)) > 0.18
    cid = -np.ones((gh, gw), np.int32)
    comps = []
    for gy in range(gh):
        for gx in range(gw):
            if grid[gy, gx] and cid[gy, gx] < 0:
                idx = len(comps)
                q = deque([(gy, gx)]); cid[gy, gx] = idx; pts = []
                while q:
                    y, x = q.popleft(); pts.append((y, x))
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < gh and 0 <= nx < gw and grid[ny, nx] and cid[ny, nx] < 0:
                            cid[ny, nx] = idx; q.append((ny, nx))
                if len(pts) >= min_cells:
                    ys = np.array([p[0] for p in pts]) * cell
                    xs = np.array([p[1] for p in pts]) * cell
                    comps.append(dict(cx=float(xs.mean()), cy=float(ys.mean()),
                                      w=int(xs.max() - xs.min() + cell),
                                      h=int(ys.max() - ys.min() + cell), n=len(pts)))
                else:
                    cid[gy, gx] = -2
    # components that were filtered out keep id -2 cells; renumber kept ones stay valid
    return comps, cid


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input"); ap.add_argument("output")
    ap.add_argument("--time", type=float, default=3.0, help="representative source frame (s)")
    ap.add_argument("--seconds", type=float, default=9.0)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--cols", type=int, default=180)
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--sat", type=float, default=1.9)
    ap.add_argument("--bright", type=float, default=1.9)
    ap.add_argument("--gamma", type=float, default=1.0)
    ap.add_argument("--glow", type=float, default=1.25)
    ap.add_argument("--inner", type=float, default=0.6)
    ap.add_argument("--edge-pct", type=float, default=90.0)
    ap.add_argument("--crf", type=int, default=17)
    a = ap.parse_args()
    if Path(a.input).resolve() == Path(a.output).resolve():
        ap.error("input and output must be different files")

    raw = decode_at(a.input, a.time, CW, CH)
    src = np.asarray(Image.fromarray(raw).resize((CW, CH), Image.LANCZOS), float)
    crop = src[32:1088]                                   # star to just above the planter
    H, W = crop.shape[:2]
    R, G, B = crop[..., 0], crop[..., 1], crop[..., 2]
    lum = crop @ BT709
    sat = crop.max(-1) - crop.min(-1)

    mask, L, Rr = silhouette(crop)

    # --- decoration categories (disjoint, real source pixels) -----------------
    red = mask & ((((R > 42) & (R - G > 27) & (R - B > 22) & (lum > 18)) |
                   ((R > G + 20) & (R > B + 14) & (lum > 10) & (lum < 130))))
    gold = mask & (R > 88) & (G > 58) & (B < 108) & (R - B > 36) & (G - B > 6) & (lum < 215) & ~red
    lights = mask & (lum > 142) & (sat < 110) & ~red & ~gold
    foliage_keep = mask & (G >= R - 18) & (G >= B - 4) & (lum > 10) & (lum < 155) & ((R - G) < 30)
    other = mask & ~foliage_keep & ~lights & ~red & ~gold & ((((lum > 85) & (sat > 28)) | ((sat > 55) & (lum > 35))))
    star = np.zeros((H, W), bool)
    star[:98, :] = True
    star &= (lum > 95) & (sat > 18) & (np.abs(np.arange(W)[None, :] - 365) < 85)
    star = dilate(star, 2) & (np.indices((H, W))[0] < 108)

    # --- plain tree: source everywhere except decorations, holes inpainted ---
    decor = lights | red | gold | other | star
    known = mask & ~dilate(decor, 5)
    known_img = Image.fromarray((crop * known[..., None]).clip(0, 255).astype(np.uint8))
    kmask = Image.fromarray((known * 255).astype(np.uint8))
    num = np.asarray(known_img.filter(ImageFilter.GaussianBlur(28)), float)
    den = np.asarray(kmask.filter(ImageFilter.GaussianBlur(28)), float) / 255.0
    # per-row foliage colour as a fallback for the middle of large bows
    rowcol = np.zeros((H, 3))
    for y in range(H):
        rowcol[y] = np.median(crop[y][known[y]], axis=0) if known[y].sum() >= 4 else [30, 40, 26]
    fill = num / np.maximum(den, 0.04)[..., None]
    fill = np.where((den < 0.06)[..., None], rowcol[:, None, :], fill)
    base = np.where(known[..., None], crop, fill)
    base = np.where(mask[..., None], base, np.array([2.0, 3.0, 5.0]))
    base = np.clip(base * 1.25, 0, 255)

    # --- reveal schedule -------------------------------------------------------
    T_FADE, T_LIGHT0 = 0.8, 0.8
    T_LIGHT1, T_BAUB0, T_BAUB1 = 4.0, 4.0, 6.2
    T_BOW0, T_BOW1, T_STAR0 = 6.2, 7.8, 7.8
    reveal = np.full((H, W), np.inf, np.float32)
    kind = np.zeros((H, W), np.uint8)                     # 1 light 2 bauble 3 bow 4 star

    # lights: helical score, bottom (h=0) -> top (h=1), wraps TURNS times
    ys, xs = np.nonzero(lights)
    cen = (L[ys] + Rr[ys]) / 2; half = np.maximum((Rr[ys] - L[ys]) / 2, 1)
    q = np.clip((xs - cen) / half, -0.98, 0.98)
    hgt = np.clip((BOT - ys) / (BOT - TOP), 0, 1)
    score = (hgt * TURNS + (np.arcsin(q) + np.pi) / (2 * np.pi)) / (TURNS + 1)
    lt = T_LIGHT0 + np.clip(score, 0, 1) * (T_LIGHT1 - T_LIGHT0)
    reveal[ys, xs] = lt; kind[ys, xs] = 1

    def assign_coords(cys, cxs, comp_id_of_cell, comps, kinds, t0, t1, pop, reverse_y=True):
        """Reveal one component at a time (bottom-to-top), pixels centre-out."""
        if len(cys) == 0 or not comps:
            return
        cell = 5
        ids = comp_id_of_cell[np.clip(cys // cell, 0, comp_id_of_cell.shape[0] - 1),
                              np.clip(cxs // cell, 0, comp_id_of_cell.shape[1] - 1)]
        order = sorted(range(len(comps)), key=lambda i: -comps[i]["cy"] if reverse_y else comps[i]["cy"])
        rank = {ci: r for r, ci in enumerate(order)}
        for ci, comp in enumerate(comps):
            sel = ids == ci
            if not sel.any():
                continue
            start = t0 + (rank[ci] / max(len(order) - 1, 1)) * (t1 - t0) * 0.85
            d = np.sqrt(((cxs[sel] - comp["cx"]) / max(comp["w"] / 2, 1)) ** 2 +
                        ((cys[sel] - comp["cy"]) / max(comp["h"] / 2, 1)) ** 2)
            yy, xx = cys[sel], cxs[sel]
            reveal[yy, xx] = start + np.clip(d, 0, 1) * pop
            kind[yy, xx] = kinds
        # pixels in no kept component: reveal by height (bottom first)
        sel = ids < 0
        if sel.any():
            hh = np.clip((BOT - cys[sel]) / (BOT - TOP), 0, 1)
            reveal[cys[sel], cxs[sel]] = t0 + hh * (t1 - t0) * 0.85
            kind[cys[sel], cxs[sel]] = kinds

    # bows: large red components; baubles: small red + gold + other
    red_comps, red_cid = components(red)
    bow_idx = [i for i, c in enumerate(red_comps) if c["n"] >= 55 or (c["w"] >= 70 and c["h"] >= 55)]
    ys, xs = np.nonzero(red)
    bow_ids = set(bow_idx)
    # split coords by component class via a remapped id grid
    ys_all, xs_all = ys, xs
    cell = 5
    ids_all = red_cid[np.clip(ys_all // cell, 0, red_cid.shape[0] - 1),
                      np.clip(xs_all // cell, 0, red_cid.shape[1] - 1)]
    is_bow = np.array([i in bow_ids for i in ids_all])
    # bows
    if is_bow.any():
        bcomps = [red_comps[i] for i in bow_idx]
        remap = -np.ones(red_cid.shape, np.int32)
        for new, old in enumerate(bow_idx):
            remap[red_cid == old] = new
        bys, bxs = ys_all[is_bow], xs_all[is_bow]
        bids = remap[np.clip(bys // cell, 0, remap.shape[0] - 1), np.clip(bxs // cell, 0, remap.shape[1] - 1)]
        order = sorted(range(len(bcomps)), key=lambda i: -bcomps[i]["cy"])
        for r, ci in enumerate(order):
            sel = bids == ci
            if not sel.any():
                continue
            comp = bcomps[ci]
            start = T_BOW0 + (r / max(len(order) - 1, 1)) * (T_BOW1 - T_BOW0) * 0.8
            d = np.sqrt(((bxs[sel] - comp["cx"]) / max(comp["w"] / 2, 1)) ** 2 +
                        ((bys[sel] - comp["cy"]) / max(comp["h"] / 2, 1)) ** 2)
            reveal[bys[sel], bxs[sel]] = start + np.clip(d, 0, 1) * 0.35
            kind[bys[sel], bxs[sel]] = 3
    # baubles: small red components
    keep = ~is_bow
    if keep.any():
        remap = -np.ones(red_cid.shape, np.int32)
        small = [i for i in range(len(red_comps)) if i not in bow_ids]
        for new, old in enumerate(small):
            remap[red_cid == old] = new
        scomps = [red_comps[i] for i in small]
        bys, bxs = ys_all[keep], xs_all[keep]
        assign_coords(bys, bxs, remap, scomps, 2, T_BAUB0, T_BAUB1, 0.22)
    # baubles: gold components
    gold_comps, gold_cid = components(gold)
    gy, gx = np.nonzero(gold)
    assign_coords(gy, gx, gold_cid, gold_comps, 2, T_BAUB0, T_BAUB1, 0.22)
    # other ornaments: by height
    oy, ox = np.nonzero(other)
    if len(oy):
        hh = np.clip((BOT - oy) / (BOT - TOP), 0, 1)
        reveal[oy, ox] = T_BAUB0 + hh * (T_BAUB1 - T_BAUB0) * 0.85
        kind[oy, ox] = 2
    # star last, centre-out
    sy, sx = np.nonzero(star)
    if len(sy):
        d = np.sqrt(((sx - 365) / 85) ** 2 + ((sy - 58) / 48) ** 2)
        reveal[sy, sx] = T_STAR0 + np.clip(d, 0, 1) * 0.6
        kind[sy, sx] = 4

    # decor pixel lists for fast per-frame compositing
    lists = {}
    for k in (1, 2, 3, 4):
        yy2, xx2 = np.nonzero(kind == k)
        lists[k] = (yy2, xx2, reveal[yy2, xx2])

    # dark background gradient for the square canvas
    grad = np.zeros((a.height, a.width, 3))
    top_c = np.array([4, 5, 8], float); bot_c = np.array([1, 2, 3], float)
    for i in range(a.height):
        grad[i] = top_c + (bot_c - top_c) * (i / max(a.height - 1, 1))

    def build_canvas(t):
        img = base.copy()
        for k, (yy2, xx2, rt) in lists.items():
            if len(yy2) == 0:
                continue
            vis = t >= rt
            if not vis.any():
                continue
            age = np.maximum(t - rt[vis], 0)
            f = 1.0 + 0.55 * np.exp(-age * 3.5)
            if k == 1:
                ph = ((xx2[vis] * 73856093) ^ (yy2[vis] * 19349663)) % 1000 / 1000.0
                f += 0.10 * np.sin(2 * np.pi * (0.6 * t) + ph * 6.283)
            if k == 4:                                    # star: thicken the effect with a warm lift
                img[yy2[vis], xx2[vis]] = np.clip(
                    crop[yy2[vis], xx2[vis]] * (f[:, None] * 1.6) + np.array([70, 45, 10]), 0, 255)
            else:
                img[yy2[vis], xx2[vis]] = np.clip(crop[yy2[vis], xx2[vis]] * f[:, None], 0, 255)
        im = Image.fromarray(img.astype(np.uint8))
        target_h = a.height - 60                            # margin so the star never touches the edge
        tw = round(W * target_h / H)
        im = im.resize((tw, target_h), Image.LANCZOS)
        canvas = Image.fromarray(grad.astype(np.uint8))
        canvas.paste(im, ((a.width - tw) // 2, (a.height - target_h) // 2))
        arr = np.asarray(canvas, float)
        fade = np.clip(t / T_FADE, 0, 1); fade = fade * fade * (3 - 2 * fade)
        return (grad * (1 - fade) + arr * fade).clip(0, 255).astype(np.uint8)

    r = Renderer(a.cols, "hybrid", a.width, a.height, 1.0, a.glow, a.inner, a.sat,
                 a.edge_pct, "mean", a.bright, 1.0, "", "mix", a.gamma)
    final = build_canvas(a.seconds)
    lumg = (r.grids(final) @ BT709).ravel()
    lo, hi = np.percentile(lumg, 1), np.percentile(lumg, 99)
    print(f"tree mask {mask.sum()}px | decor light/bauble/bow/star "
          f"{[len(v[0]) for v in lists.values()]} | contrast lo={lo:.3f} hi={hi:.3f}")
    print(f"grid {r.cols}x{r.rows} cells {r.cw}x{r.ch}px | mean sample {a.time}s | "
          f"{a.seconds:g}s @{a.fps}fps (silent)")

    n = int(round(a.seconds * a.fps))

    def frames():
        for i in range(n):
            frame = build_canvas(i / a.fps)
            yield r.render(frame, lo, hi).astype(np.uint8)
            if (i + 1) % 30 == 0:
                print(f"frame {i + 1}/{n} ...", flush=True)

    encode_silent_video(frames(), a.output, a.width, a.height, a.fps, a.crf)
    print(f"done: {n} frames -> {a.output}")


if __name__ == "__main__":
    main()

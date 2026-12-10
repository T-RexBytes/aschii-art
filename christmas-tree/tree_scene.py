#!/usr/bin/env python3
"""A layered, illuminated winter fir, rendered entirely in ASCII.

A green cone tree (drooping branch whorls + dark inner cone) stands on a black
background from the first frame and spins slowly left to right while snow
falls. Lights then spiral up the tree bottom-to-top, the giant star bursts at
the top, and gifts pop in at the base. Every pixel is drawn with characters
from the shared glyph atlas, then given a soft two-layer glow.

Silent MP4 out. Requires: numpy, Pillow, ffmpeg.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_to_ascii import Renderer, encode_silent_video

TAU = 2 * np.pi
CX, BASE_Y, APEX_Y = 540.0, 890.0, 252.0
ROT_RATE = TAU / 18             # rad/s; near face moves left to right
T_LIGHT0, T_LIGHT1 = 1.0, 7.2   # lights spiral bottom -> top
T_STAR = 7.7                    # giant star
T_GIFT0, T_GIFT1 = 9.2, 11.0    # gifts pop at the base, left -> right
TURNS = 4.0
GIFT_BASE = 1028.0

FOLIAGE = [                       # dark -> bright greens (readable on black)
    (0.05, 0.24, 0.15), (0.07, 0.37, 0.21), (0.08, 0.50, 0.26),
    (0.12, 0.62, 0.28), (0.20, 0.75, 0.33), (0.38, 0.91, 0.46),
]


def canopy_radius(height):
    """The outer tips of seven overlapping skirts of branches."""
    skirt_position = np.mod(height * 7, 1)
    skirt = 1.04 - 0.30 * skirt_position
    return 20 + 385 * (1 - height) ** 0.86 * skirt


def build_tree(rng):
    """Fir made of drooping branch whorls + a dark inner cone.

    Each whorl is a fan of points from the trunk out to the tip, sagging as it
    goes, so tiers overlap and fill the cone instead of reading as stripes.
    """
    th, rr, yy, ss, snow, inner, rnd = [], [], [], [], [], [], []
    tiers = 34
    for i in range(tiers):
        u = i / (tiers - 1)                                # 0 bottom -> 1 top
        y_tier = BASE_Y - u * (BASE_Y - APEX_Y)
        radius = canopy_radius(u)
        nb = int(round(15 - 8 * u))
        for b in range(nb):
            th0 = (b + 0.5 * rng.random()) / nb * TAU + i * 0.62
            L = radius * rng.uniform(0.88, 1.12)
            npts = int(15 + 9 * (1 - u))
            droop = (50 + 18 * (1 - u)) * (0.55 + 0.45 * (1 - u))
            for j in range(npts):
                s = (j + 1) / npts                         # 0 trunk -> 1 tip
                th.append(th0 + 0.19 * s + rng.normal(0, 0.08))
                rr.append(L * s * rng.uniform(0.95, 1.04))
                yy.append(y_tier + droop * s * s + rng.normal(0, 6))
                ss.append(s)
                snow.append(s > 0.52 and rng.random() < 0.06 + 0.24 * u)
                inner.append(False); rnd.append(rng.random())
    for _ in range(2200):                                  # dark inner cone
        u = rng.random() ** 0.85
        radius = canopy_radius(u)
        th.append(rng.random() * TAU)
        rr.append(radius * 0.67 * np.sqrt(rng.random()))
        yy.append(BASE_Y - u * (BASE_Y - APEX_Y) + rng.normal(0, 4))
        ss.append(rng.random() * 0.5)
        snow.append(False); inner.append(True); rnd.append(rng.random())
    return (np.array(th), np.array(rr), np.array(yy), np.array(ss),
            np.array(snow), np.array(inner), np.array(rnd))


def ease_back(x):
    """Pop-in: overshoots slightly, then settles (scale 0 -> 1)."""
    return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", nargs="?")
    ap.add_argument("--seconds", type=float, default=13.0)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--cols", type=int, default=90)
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--glow", type=float, default=0.76)
    ap.add_argument("--bright", type=float, default=1.68)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--still", help="comma times: render still PNGs to --still-dir and exit")
    ap.add_argument("--still-dir", default="work/scene-samples")
    ap.add_argument("--crf", type=int, default=17)
    a = ap.parse_args()
    if a.width != a.height or a.width < 2 or a.width % 2:
        ap.error("the canvas must be square with an even side length")
    if a.cols < 8 or a.cols > a.width // 5 or a.seconds <= 0 or a.fps <= 0:
        ap.error("use 8 or more columns, at least 5 px per cell, and positive timing")

    rng = np.random.default_rng(a.seed)
    Rr = Renderer(a.cols, "fill", a.width, a.height, 1.0, a.glow, 0.0, 1.0, 82.0)
    rows, cols, cw, ch = Rr.rows, Rr.cols, Rr.cw, Rr.ch
    gw, gh = Rr.gw, Rr.gh
    print(f"grid {cols}x{rows} cells {cw}x{ch}px | canvas {a.width}x{a.height}")

    th, rr, yy, ss, snowpt, inner, rnd = build_tree(rng)
    u = np.linspace(0, 1, 720)
    light_height = 0.04 + 0.92 * u
    light_angle = 2.2 - TAU * TURNS * u
    light_radius = 24 + 329 * (1 - light_height) ** 0.87
    light_y = BASE_Y - (BASE_Y - APEX_Y) * light_height + 26
    light_start = T_LIGHT0 + u * (T_LIGHT1 - T_LIGHT0)
    ribbon_core = np.array([1.0, 0.85, 0.34])
    ribbon_edge = np.array([1.0, 0.24, 0.09])
    ribbon_highlight = np.array([1.0, 0.96, 0.66])
    ornament_colors = np.array([[1.0, 0.16, 0.30], [0.32, 0.77, 1.0], [1.0, 0.55, 0.19]])
    ornaments = np.arange(35, len(u) - 38, 41)

    # snow: three depths, faster = closer + brighter (falling all along)
    n_snow = 440
    sx0 = rng.uniform(-30, a.width + 30, n_snow)
    sy0 = rng.uniform(0, a.height + 160, n_snow)
    sspd = rng.uniform(30, 175, n_snow)
    sway = rng.uniform(5, 24, n_snow)
    sph = rng.uniform(0, TAU, n_snow)
    closeness = (sspd - 30) / 145
    sdep = -3.0 + 5.6 * closeness ** 2
    sbrt = 0.16 + 0.66 * closeness ** 1.5
    burst_angles = rng.uniform(0, TAU, 58)
    burst_speed = rng.uniform(100, 340, len(burst_angles))

    gifts = [  # (cx, w, h, box colour, ribbon colour), left -> right of the trunk
        (206, 133, 115, (0.76, 0.08, 0.21), (1.00, 0.78, 0.35)),
        (372, 108, 95, (0.09, 0.38, 0.72), (0.73, 0.92, 1.00)),
        (690, 125, 105, (0.91, 0.48, 0.10), (0.96, 0.16, 0.28)),
        (861, 135, 128, (0.52, 0.23, 0.89), (0.88, 0.85, 1.00)),
    ]

    star_cx, star_cy, star_sz = CX, APEX_Y - 91, 112.0
    star_poly = []
    for k in range(10):
        ang = -np.pi / 2 + k * np.pi / 5
        rad = star_sz if k % 2 == 0 else star_sz * 0.42
        star_poly.append((rad * np.cos(ang), rad * np.sin(ang)))

    def px2g(x, y):
        return int(np.floor(x * cols / 1080)), int(np.floor(y * rows / 1080))

    def build(t):
        codes = np.full((rows, cols), -1, np.int32)
        tint = np.zeros((rows, cols, 3))
        depth = np.full((rows, cols), -1e9)

        def stamp(gx, gy, code, color, dep):
            if 0 <= gx < cols and 0 <= gy < rows and dep >= depth[gy, gx]:
                depth[gy, gx] = dep; codes[gy, gx] = code - 32; tint[gy, gx] = color

        rot = -ROT_RATE * t - 0.28 * (1 - np.exp(-2.5 * t))

        # --- snow, behind the tree first so the near layer lands on top --------
        ys = (sy0 + sspd * t) % (a.height + 160) - 80
        xs = sx0 + sway * np.sin(t * 0.9 + sph) + 22 * closeness * np.sin(t * 1.65)
        gxs = np.floor(xs / a.width * cols).astype(int)
        gys = np.floor(ys / a.height * rows).astype(int)
        glyph = np.where(sspd < 75, ord("."), np.where(sspd < 118, ord("+"), ord("*")))
        for i in np.argsort(sdep):
            tw = 0.72 + 0.28 * np.sin(t * 2.1 + sph[i])
            b = float(sbrt[i] * tw)
            stamp(gxs[i], gys[i], glyph[i],
                  np.array([0.72, 0.82, 0.96]) * b, sdep[i])

        # --- tree ------------------------------------------------------------
        thr_ = th + rot
        sn = np.sin(thr_)
        xs = CX + rr * np.cos(thr_)
        ys = yy + sn * rr * 0.14
        dep = sn * rr / (65 + rr) + np.where(inner, 0.12, 0.0)
        key = np.clip(0.72 * sn - 0.69 * np.cos(thr_), 0, 1)
        b = (0.45 + 0.55 * key) * (0.65 + 0.35 * ss)
        b = b * (0.62 + 0.55 * rnd)
        # A soft sweep of emerald light introduces the branch texture before
        # the first garland lights. The tree is already lit at frame zero.
        sweep_x = -120 + 790 * t
        sweep = np.exp(-((xs - sweep_x + 0.16 * (ys - 540)) / 190) ** 2)
        intro = 1 + 0.65 * sweep * np.clip((1.65 - t) / 0.55, 0, 1)
        star_flash = 0.0 if t < T_STAR else np.exp(-3.1 * (t - T_STAR))
        spill = 0.70 * star_flash * np.exp(-(np.maximum(yy - APEX_Y, 0) / 245) ** 2)
        gxs = (xs / 1080 * cols).astype(int)
        gys = (ys / 1080 * rows).astype(int)
        for idx in np.argsort(dep):
            bb = float(b[idx])
            if snowpt[idx]:
                code, col = ord("*"), np.array([0.77, 0.91, 1.0]) * (0.32 + 0.65 * bb)
            elif inner[idx]:
                code = ord("^v+%x"[int(rnd[idx] * 5)])
                col = np.array([0.05, 0.29, 0.13]) * (0.34 + 0.55 * bb + 0.50 * rnd[idx])
            else:
                lv = min(int(bb * 5.999), 5)
                bright = 0.45 + 0.95 * bb
                if lv <= 1:
                    code = ord("^")
                elif lv == 2:
                    code = ord("v" if rnd[idx] < 0.5 else "x")
                elif lv == 3:
                    code = ord("%")
                elif lv == 4:
                    code = ord("&" if rnd[idx] < 0.5 else "#")
                else:
                    code = ord("W")
                col = np.array(FOLIAGE[lv]) * bright
            lit_color = col * intro[idx] + np.array([0.86, 0.47, 0.10]) * spill[idx]
            stamp(gxs[idx], gys[idx], code, lit_color, float(dep[idx]))

        # --- trunk / stump, visible under the lowest branches ------------------
        cx_cell, ty0 = px2g(CX, BASE_Y - 30)
        _, ty1 = px2g(CX, GIFT_BASE)
        for gy_ in range(ty0, ty1 + 1):
            f = (gy_ - ty0) / max(ty1 - ty0, 1)
            half = (38 + 16 * f + 16 * max(0.0, f - 0.82) / 0.18) * cols / 1080
            for dx_ in range(-int(round(half)), int(round(half)) + 1):
                e = abs(dx_) / max(half, 0.8)                             # 0 centre .. 1 edge
                shade = 0.72 + 0.55 * (1.0 - e * e)                       # cylinder light
                code = ord("|^%|"[(dx_ + gy_ // 3) % 4])
                stamp(cx_cell + dx_, gy_, code,
                      np.array([0.53, 0.30, 0.13]) * shade, 0.46)

        # --- lights spiralling bottom -> top ---------------------------------
        angle = light_angle + rot
        near = np.sin(angle)
        light_x = CX + light_radius * np.cos(angle)
        for idx in np.flatnonzero((t >= light_start) & (near > -0.06)):
            age = t - light_start[idx]
            gx, gy = px2g(light_x[idx], light_y[idx] + light_radius[idx] * near[idx] * 0.21)
            chase = (0.5 + 0.5 * np.cos(TAU * (idx / 136 - t * 0.78))) ** 5
            shine = 0.83 + 0.39 * chase + 0.73 * np.exp(-age * 4.2)
            face = float(np.clip((near[idx] + 0.06) / 0.42, 0, 1))
            layer = 1.22 + 0.12 * near[idx]
            # Two colored hems reinforce the band; its center wins where
            # projected samples overlap, so it stays unbroken as it turns.
            if face > 0.35:
                stamp(gx, gy - 1, ord("="), ribbon_highlight * (0.65 * face * shine), layer)
                stamp(gx, gy + 1, ord("~"), ribbon_edge * (1.04 * face * shine), layer)
            code = ord("@" if chase > 0.59 else "=")
            stamp(gx, gy, code, ribbon_core * (0.45 + 0.55 * face) * shine, layer + 0.18)

        for j, idx in enumerate(ornaments):
            age = t - light_start[idx] - 0.3
            if age < 0:
                continue
            angle = light_angle[idx] + 1.1 + rot
            face = np.sin(angle)
            if face < 0.12:
                continue
            gx, gy = px2g(CX + light_radius[idx] * np.cos(angle),
                          light_y[idx] + 44 + light_radius[idx] * face * 0.21)
            color = ornament_colors[j % len(ornament_colors)]
            power = (0.76 + 0.24 * face) * (1 + 0.28 * np.exp(-age * 5))
            stamp(gx, gy - 2, ord("+"), ribbon_highlight * power, 1.62)
            for dy, line in ((-1, "o#o"), (0, "O@O"), (1, "o%o")):
                for dx, letter in enumerate(line, -1):
                    if age < 0.14 and (dx or dy):
                        continue
                    ornament_tint = color * (0.78 + 0.18 * (dx == 0) - 0.16 * dy)
                    if dx == -1 and dy == -1:
                        ornament_tint = 0.65 * ornament_tint + 0.35 * ribbon_highlight
                    stamp(gx + dx, gy + dy, ord(letter), ornament_tint * power, 1.62)

        # --- gifts popping at the base, left -> right -------------------------
        for gi, (gcx, gw_px, gh_px, bcol, rcol) in enumerate(gifts):
            t0 = T_GIFT0 + gi * (T_GIFT1 - T_GIFT0) / max(len(gifts) - 1, 1)
            if t < t0:
                continue
            pop = float(np.clip((t - t0) / 0.45, 0, 1))
            sc = max(0.0, ease_back(pop))
            hh = gh_px * sc
            ww = gw_px * (0.35 + 0.65 * min(sc, 1.0))
            x0 = px2g(gcx - ww / 2, 0)[0]
            x1 = px2g(gcx + ww / 2, 0)[0]
            lift = 55 * np.sin(np.pi * pop) ** 2
            ybot = px2g(0, GIFT_BASE - (gi % 2) * 24 - lift)[1]
            ytop = ybot - max(1, round(hh / 1080 * rows))
            mid = (x0 + x1) // 2
            side = max(1, round((x1 - x0) * 0.22))
            box_color = np.array(bcol)
            ribbon_color = np.array(rcol)
            flash = 0.55 * float(np.clip(1 - (t - t0) / 0.5, 0, 1))
            for gy_ in range(ytop, ybot):
                for gx_ in range(x0, x1 + 1):
                    shaded = gx_ > x1 - side
                    is_ribbon = abs(gx_ - mid) <= 1 or gy_ in (ytop + 2, ytop + 3)
                    color = ribbon_color if is_ribbon else box_color
                    shade = 0.45 if shaded else 0.95
                    letter = "=" if is_ribbon else "%#&"[(gx_ + 2 * gy_) % 3]
                    if abs(gx_ - mid) <= 1:
                        letter = "#"
                    stamp(gx_, gy_, ord(letter), color * (shade + flash), 1.5)
            if sc >= 0.55:
                for gx_ in range(x0 + 1, x1 + 1):
                    lid_color = ribbon_color if abs(gx_ - mid) <= 1 else box_color
                    stamp(gx_, ytop - 1, ord("%"), lid_color * 1.05, 1.51)
                for gx_ in range(x0 + 2, x1 + 1):
                    lid_color = ribbon_color if abs(gx_ - mid - 1) <= 1 else box_color
                    stamp(gx_, ytop - 2, ord("-"), lid_color * 1.25, 1.51)
                for dx, letter in enumerate("(o@o)", -2):
                    stamp(mid + dx, ytop - 3, ord(letter), ribbon_color * 1.2, 1.52)
            if 0 < t - t0 < 0.35:                           # pop sparks
                for k in range(7):
                    ang = k * TAU / 7 + gi
                    r = gw_px * (0.55 + 0.5 * float(t - t0) / 0.35)
                    gx, gy = px2g(gcx + np.cos(ang) * r, GIFT_BASE - hh * 0.6 + np.sin(ang) * r * 0.7)
                    stamp(gx, gy, ord("*"), np.array([1.0, 0.92, 0.6]) * 0.85, 1.5)

        # --- giant star ------------------------------------------------------
        if t >= T_STAR:
            age = t - T_STAR
            grow = float(np.clip(age / 0.45, 0, 1))
            sc = 0.25 + 0.75 * (grow * grow * (3 - 2 * grow))
            flash = float(np.exp(-age * 2.4))
            gold = np.array([1.0, 0.80 + 0.16 * flash, 0.30 + 0.60 * flash]) * (0.85 + flash)
            if age < 1.8:
                radius = 52 + burst_speed * age * (1 - 0.18 * age)
                xs = star_cx + np.cos(burst_angles) * radius
                ys = star_cy + np.sin(burst_angles) * radius * 0.72 + 57 * age ** 2
                for i, (x, y) in enumerate(zip(xs, ys)):
                    gx, gy = px2g(x, y)
                    power = (1 - age / 1.8) ** 1.4
                    stamp(gx, gy, ord("*+."[(i + int(age * 5)) % 3]),
                          gold * power, 1.85)
            poly = [((x * sc + star_cx) / 1080 * cols,
                     (y * sc + star_cy) / 1080 * rows)
                    for x, y in star_poly]
            px_ = [p[0] for p in poly]; py_ = [p[1] for p in poly]
            gy0 = int(max(0, min(py_))); gy1 = int(min(rows - 1, max(py_)))
            gx0 = int(max(0, min(px_))); gx1 = int(min(cols - 1, max(px_)))
            core_x, core_y = star_cx / 1080 * cols, star_cy / 1080 * rows
            for gy in range(gy0, gy1 + 1):
                for gx in range(gx0, gx1 + 1):
                    inside = False
                    pxx, pyy = gx + 0.5, gy + 0.5
                    for i in range(len(poly)):
                        x1_, y1_ = poly[i]
                        x2_, y2_ = poly[(i + 1) % len(poly)]
                        if (y1_ > pyy) != (y2_ > pyy) and \
                                pxx < (x2_ - x1_) * (pyy - y1_) / (y2_ - y1_) + x1_:
                            inside = not inside
                    if inside:
                        d = np.hypot(gx + 0.5 - core_x, gy + 0.5 - core_y)
                        near = d < star_sz * sc / 1080 * cols * 0.55
                        stamp(gx, gy, ord("@" if near else "*"), gold * (1.0 if near else 0.82), 2.0)
            # rays: a sunburst out of the star, kept off the canvas edge
            for k in range(12):
                ang = -np.pi / 2 + k * np.pi / 6
                dx, dy = np.cos(ang), np.sin(ang)
                if abs(dx) < 0.25 or dy > 0.55:            # no vertical thread, no rays downward
                    continue
                room = 1e9
                if dy < 0:
                    room = min(room, (star_cy - 26) / -dy)
                if dx > 0:
                    room = min(room, (1080 - 26 - star_cx) / dx)
                if dx < 0:
                    room = min(room, (star_cx - 26) / -dx)
                length = min(star_sz * sc * (1.85 + 0.22 * np.sin(t * 2.6 + k * 1.1))
                             * (1 + 0.7 * flash), room)
                ch_ = "-/|\\"[int(round(np.degrees(ang) % 180) / 45) % 4]
                s = star_sz * sc * 1.16
                while s < length:
                    gx, gy = px2g(star_cx + dx * s, star_cy + dy * s)
                    fade = 0.75 * (1 - s / max(length, 1)) ** 0.8 + 0.15
                    stamp(gx, gy, ord(ch_), gold * fade, 1.95)
                    s += 5.0

        # --- compose through the shared atlas + double glow -------------------
        m = codes >= 0
        gl = np.zeros((rows, cols, ch, cw))
        gl[m] = Rr.atlas[codes[m]]
        gl = gl.transpose(0, 2, 1, 3).reshape(gh, gw)
        tint_up = np.repeat(np.repeat(tint, ch, axis=0), cw, axis=1)
        art = np.clip(tint_up * gl[..., None] * a.bright, 0, 1)
        img = Image.fromarray((art * 255).astype(np.uint8))
        tight = img.resize((gw // 4, gh // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(2))
        wide = tight.resize((gw // 8, gh // 8), Image.BILINEAR).filter(ImageFilter.GaussianBlur(3))
        arr = np.asarray(img, float)
        arr += np.asarray(tight.resize((gw, gh), Image.BILINEAR), float) * 0.75 * a.glow
        arr += np.asarray(wide.resize((gw, gh), Image.BILINEAR), float) * 0.45 * a.glow
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        canvas = Image.new("RGB", (a.width, a.height))
        canvas.paste(img, ((a.width - gw) // 2, (a.height - gh) // 2))
        return canvas

    if a.still:
        outdir = Path(a.still_dir); outdir.mkdir(parents=True, exist_ok=True)
        for ts in a.still.split(","):
            t = float(ts)
            img = build(t)
            img.save(outdir / f"scene_t{t:g}.png")
            print("wrote", outdir / f"scene_t{t:g}.png")
        return
    if not a.output:
        ap.error("output path required (or use --still)")

    n = int(round(a.seconds * a.fps))

    def frames():
        for i in range(n):
            yield build(i / a.fps)
            if (i + 1) % 30 == 0:
                print(f"frame {i + 1}/{n} ...", flush=True)

    encode_silent_video(frames(), a.output, a.width, a.height, a.fps, a.crf)
    print(f"done: {n} frames -> {a.output}")


if __name__ == "__main__":
    main()

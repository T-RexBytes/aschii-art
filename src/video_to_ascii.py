#!/usr/bin/env python3
"""Convert a video to ASCII art at 1:1 (square) aspect.

Pipeline: ffmpeg pipe (decode) -> per-cell colour/luma grids (NumPy)
-> glyph pick: brightness fill ramp vs Sobel-slope strokes (- / | \\)
-> glyph-atlas blit x cell colour tint x fine-detail inner shading
-> double-layer glow -> ffmpeg pipe (silent H.264 encode).

Technique: glyph atlas, slope-based strokes, density ramp, inner shading, double glow.
Requires: numpy, Pillow, ffmpeg on PATH.
"""
import argparse
import json
import subprocess
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BT709 = np.array([0.2126, 0.7152, 0.0722])
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\consolab.ttf", r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\courbd.ttf", r"C:\Windows\Fonts\cour.ttf",
    "DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf",
]
STROKE = {"-": 45, "/": 47, "|": 124, "\\": 92}


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True)
    v = next(s for s in json.loads(out.stdout)["streams"] if s["codec_type"] == "video")
    try:
        fps = float(Fraction(v["avg_frame_rate"]))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Invalid average frame rate for {path}") from exc
    if fps <= 0:
        raise ValueError(f"Invalid average frame rate for {path}")
    return v["width"], v["height"], fps


def encode_silent_video(frames, output, width, height, fps, crf):
    """Pipe RGB24 frames to H.264 and publish the file only on success."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".ascii-", dir=output.parent) as directory:
        staged = Path(directory) / output.name
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
               "-map", "0:v:0", "-an", "-c:v", "libx264", "-preset", "medium",
               "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart",
               str(staged)]
        count = 0
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
            try:
                for count, frame in enumerate(frames, 1):
                    encoder.stdin.write(frame.tobytes())
                encoder.stdin.close()
            except BrokenPipeError as exc:
                raise RuntimeError("ffmpeg stopped while encoding the video") from exc
            finally:
                if not encoder.stdin.closed and encoder.poll() is None:
                    encoder.kill()
            if encoder.wait():
                raise RuntimeError("ffmpeg failed to encode the video")
        if not count:
            raise ValueError("No frames to encode")
        staged.replace(output)
    return count


def decode_frames(path, w, h):
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-"]
    frame_size = w * h * 3
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as decoder:
        try:
            while chunk := decoder.stdout.read(frame_size):
                if len(chunk) != frame_size:
                    raise RuntimeError("ffmpeg produced an incomplete RGB frame")
                yield np.frombuffer(chunk, np.uint8).reshape(h, w, 3)
            if decoder.wait():
                raise RuntimeError("ffmpeg failed to decode the video")
        finally:
            if decoder.poll() is None:
                decoder.kill()


def decode_at(path, t, w, h):
    cmd = ["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out[:w * h * 3], np.uint8).reshape(h, w, 3)


def find_font(px):
    for c in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(c, px)
        except OSError:
            continue
    return ImageFont.load_default()


SANS_CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\impact.ttf", "DejaVuSans-Bold.ttf",
]


def find_sans(px):
    for c in SANS_CANDIDATES:
        try:
            return ImageFont.truetype(c, px)
        except OSError:
            continue
    return ImageFont.load_default()


def bilinear(img, xs, ys):
    h, w = img.shape[:2]
    x = np.clip(xs, 0, w - 1.001); y = np.clip(ys, 0, h - 1.001)
    x0, y0 = x.astype(int), y.astype(int)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    a = img[y0, x0] * (1 - fx) + img[y0, x0 + 1] * fx
    b = img[y0 + 1, x0] * (1 - fx) + img[y0 + 1, x0 + 1] * fx
    return a * (1 - fy) + b * fy


class Renderer:
    def __init__(self, cols, mode, out_w, out_h, ema, glow, inner, sat, edge_pct, sample="mean",
                 bright=1.4, text_boost=1.0, corner_text="", colour_mode="mix", gamma=0.85):
        self.cols, self.mode, self.sample = cols, mode, sample
        self.colour_mode = colour_mode
        self.gamma = gamma
        self.bright, self.text_boost = bright, text_boost
        self.corner_text = [t.strip() for t in corner_text.split("|")] if corner_text else []
        self.cw = max(5, round(out_w / cols))
        self.ch = max(7, round(self.cw * 14 / 9))          # ref cell aspect 9x14
        self.rows = max(1, round(cols * self.cw / self.ch))  # square source
        self.gw, self.gh = self.cols * self.cw, self.rows * self.ch
        self.out_w, self.out_h = out_w, out_h
        self.ema, self.glow, self.inner, self.sat, self.edge_pct = ema, glow, inner, sat, edge_pct
        self.state = None
        self._atlas(out_w)

    def _atlas(self, out_w):
        font_px = max(8, round(self.ch * 15 / 14))
        font = find_font(font_px)
        atlas = []
        for code in range(32, 127):
            cell = Image.new("L", (self.cw, self.ch), 0)
            d = ImageDraw.Draw(cell)
            ch = chr(code)
            bbox = d.textbbox((0, 0), ch, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            d.text(((self.cw - tw) / 2 - bbox[0], (self.ch - th) / 2 - bbox[1]),
                   ch, font=font, fill=255)
            atlas.append(np.asarray(cell, float) / 255.0)
        self.atlas = np.stack(atlas)                       # (95, ch, cw)
        # fill ramp: pick glyphs whose MEASURED ink coverage hits target levels
        cov = self.atlas.mean(axis=(1, 2))
        cand = [c for c in range(33, 127)]                 # printable, no space
        cand.sort(key=lambda c: cov[c - 32])
        levels = np.linspace(0.02, 0.90, 18)
        ramp, used = [], set()
        for lv in levels:
            best = min((c for c in cand if c not in used), key=lambda c: abs(cov[c - 32] - lv))
            used.add(best); ramp.append(best)
        self.ramp = np.array(sorted(ramp, key=lambda c: cov[c - 32]))
        self.stroke_codes = {k: v - 32 for k, v in STROKE.items()}
        self.densest = int(np.argmax(cov[1:]) + 1 + 32)     # ASCII code of highest-coverage glyph
        # brightness levels: several near-equal-coverage glyphs per level, picked
        # per cell by hash (organic texture, no repeated-letter stripes)
        sorted_cand = sorted(cand, key=lambda c: cov[c - 32])
        levels_g, used = [], set()
        for lv in np.linspace(0.03, 0.88, 12):
            near = sorted((c for c in sorted_cand if c not in used),
                          key=lambda c: abs(cov[c - 32] - lv))[:5]
            used.update(near)
            levels_g.append(sorted(near, key=lambda c: cov[c - 32]))
        maxn = max(len(g) for g in levels_g)
        self.level_glyphs = np.array([g + [g[-1]] * (maxn - len(g)) for g in levels_g])
        self.level_counts = np.array([len(g) for g in levels_g])
        rng = np.random.default_rng(14)
        self.hash = rng.integers(0, 9973, (self.rows, self.cols))

    def point_grid(self, frame):
        fh, fw = frame.shape[:2]
        xs = (np.arange(self.cols) + 0.5) * fw / self.cols - 0.5
        ys = (np.arange(self.rows) + 0.5) * fh / self.rows - 0.5
        return bilinear(frame.astype(float) / 255.0,
                        np.broadcast_to(xs, (self.rows, self.cols)),
                        np.broadcast_to(ys[:, None], (self.rows, self.cols)))

    def grids(self, frame):
        if self.sample == "point":                          # centre sample: thin lines stay lines
            return self.point_grid(frame)
        img = Image.fromarray(frame)
        small = img.resize((self.cols, self.rows), Image.BOX)
        return np.asarray(small, float) / 255.0            # rows, cols, 3

    def colour_grid(self, frame):
        """Colour of the BRIGHTEST pixel in each cell. Averaging thin bright lines
        against black desaturates them; the peak keeps the colour vivid."""
        f = frame.astype(np.float32) / 255.0
        fh, fw = f.shape[:2]
        rx, ry = max(1, fw // self.cols), max(1, fh // self.rows)
        if rx * self.cols != fw or ry * self.rows != fh:
            f = np.asarray(Image.fromarray((f * 255).astype(np.uint8)).resize(
                (self.cols * rx, self.rows * ry), Image.BOX), float) / 255.0
        b = f[:ry * self.rows, :rx * self.cols].reshape(self.rows, ry, self.cols, rx, 3)
        lum = (b @ BT709).transpose(0, 2, 1, 3).reshape(self.rows, self.cols, ry * rx)
        i = lum.argmax(axis=2)
        rr = np.arange(self.rows)[:, None]
        cc = np.arange(self.cols)[None, :]
        return b[rr, i // rx, cc, i % rx]

    def overlay_text(self, img, peak, ln):
        """Crisp typography inside the detected corner text boxes. A word only a few
        cells tall can never be rendered legibly by a character grid."""
        band = max(2, int(self.rows * 0.16))
        halves = [(0, self.cols // 2), (self.cols // 2, self.cols)]
        base = np.asarray(img, float)
        probe = ImageDraw.Draw(img)
        for idx, txt in enumerate(self.corner_text[:2]):
            c0, c1 = halves[idx]
            sub, sl = peak[:band, c0:c1], ln[:band, c0:c1]
            warm = ((sub[..., 0] - sub[..., 2] > 0.10) &
                    (sub[..., 1] - sub[..., 2] > 0.06) & (sl > 0.10))
            if warm.sum() < 4:
                continue
            rows, cols = np.flatnonzero(warm.any(1)), np.flatnonzero(warm.any(0))
            y0, y1 = rows[0] * self.ch, (rows[-1] + 1) * self.ch
            x0, x1 = (c0 + cols[0]) * self.cw, (c0 + cols[-1] + 1) * self.cw
            bw, bh = x1 - x0, y1 - y0
            tc = sub[warm].mean(0)                         # the source's own yellow
            tc = np.clip(tc / max(tc.max(), 1e-6), 0, 1)
            colr = tuple(int(v * 255) for v in tc)
            fit, px = None, max(10, int(bh * 1.45))
            while px > 8:
                f = find_sans(px)
                bb = probe.textbbox((0, 0), txt, font=f)
                w, h = bb[2] - bb[0], bb[3] - bb[1]
                if w <= bw * 1.06 and h <= bh * 1.9:
                    fit = (f, w, h, bb)
                    break
                px -= 2
            if not fit:
                continue
            f, w, h, bb = fit
            layer = Image.new("RGB", img.size, (0, 0, 0))
            ImageDraw.Draw(layer).text(
                (x0 - bb[0], y0 + (bh - h) / 2 - bb[1]), txt, font=f, fill=colr)
            bloom = layer.filter(ImageFilter.GaussianBlur(max(2, self.ch // 3)))
            base = (base + np.asarray(bloom, float) * 1.3 * self.text_boost
                    + np.asarray(layer, float) * 1.05)
        return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))

    def render(self, frame, lo, hi, phase=None):
        col = self.grids(frame)
        peak = self.colour_grid(frame)                     # vivid per-cell colour
        if self.state is None:
            self.state = col
        else:
            self.state = self.ema * col + (1 - self.ema) * self.state
        col = self.state
        luma = col @ BT709
        ln = np.clip((luma - lo) / max(hi - lo, 1e-6), 0, 1) ** self.gamma  # tone curve

        # glyph pick: fill level by brightness (hash-picked within level), strokes where gradient is strong
        lvl = np.clip(np.round(ln * 11).astype(int), 0, 11)
        grid = self.level_glyphs[lvl, self.hash % self.level_counts[lvl]] - 32
        if self.mode == "hybrid":
            p = np.pad(ln, 1, mode="edge")
            gx = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[1:-1, :-2] + p[2:, :-2])
            gy = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[:-2, 1:-1] + p[:-2, 2:])
            mag = np.hypot(gx, gy)
            thr = max(np.percentile(mag, self.edge_pct), 0.05)
            tx, ty = -gy, gx                                # edge tangent (screen y down)
            horiz = np.abs(tx) > 2.2 * np.abs(ty)
            vert = np.abs(ty) > 2.2 * np.abs(tx)
            diag = tx * ty > 0                              # down-right -> backslash
            stroke = np.where(horiz, self.stroke_codes["-"],
                        np.where(vert, self.stroke_codes["|"],
                        np.where(diag, self.stroke_codes["\\"], self.stroke_codes["/"])))
            strong = (mag > thr) & (ln > 0.04) & (ln < 0.92)
            grid = np.where(strong, stroke, grid)
        grid = np.where(ln <= 0.015, -1, grid)              # near-black -> space

        # colour: mean blended with the cell's brightest pixel, saturation pushed hard
        # (cell means alone lose ~30% of the chroma; pure peaks go pale and wash out)
        src = col if self.colour_mode == "mean" else (
            0.6 * col + 0.4 * peak if self.colour_mode == "mix" else peak)
        pk = src ** 0.92
        grey = (pk @ BT709)[..., None]
        tint = np.clip(grey + (pk - grey) * self.sat, 0, 1)
        tint = tint * (0.80 + 0.36 * ln)[..., None]

        # compose: atlas gather -> (gh, gw), upscaled tint, fine inner shading
        m = grid >= 0
        glyph = np.zeros((self.rows, self.cols, self.ch, self.cw))
        glyph[m] = self.atlas[grid[m]]
        glyph = glyph.transpose(0, 2, 1, 3).reshape(self.gh, self.gw)
        tint_up = np.repeat(np.repeat(tint, self.ch, axis=0), self.cw, axis=1)
        art = tint_up * glyph[..., None]
        if self.inner > 0:
            fine = np.asarray(Image.fromarray(frame).convert("L").resize(
                (self.gw, self.gh), Image.BILINEAR), float) / 255.0
            fn = np.clip((fine - lo) / max(hi - lo, 1e-6), 0, 1)
            shade = (1 - self.inner) + self.inner * (0.5 + fn)
            art = art * shade[..., None]
        art = art * self.bright
        if phase is not None:                               # picture loop: laminar flow
            yy, xx = np.mgrid[0:self.gh, 0:self.gw]
            # smooth horizontal bands travelling left -> right; the slight row
            # shear makes the layers slide past each other (laminar, not turbulent)
            f = xx / self.gw - phase - 0.15 * (yy / self.gh)
            bands = (0.5 + 0.5 * np.sin(2 * np.pi * f)) ** 2
            art = art * (0.84 + 0.30 * bands)[..., None]

        img = Image.fromarray(np.clip(art * 255, 0, 255).astype(np.uint8))
        if self.glow > 0:                                   # ref double glow
            g = self.glow * (1.0 if phase is None
                             else 0.88 + 0.24 * (0.5 + 0.5 * np.sin(2 * np.pi * phase)))
            tight = img.resize((self.gw // 4, self.gh // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(2))
            wide = tight.resize((self.gw // 8, self.gh // 8), Image.BILINEAR).filter(ImageFilter.GaussianBlur(3))
            arr = np.asarray(img, float)
            arr += np.asarray(tight.resize((self.gw, self.gh), Image.BILINEAR), float) * 0.75 * g
            arr += np.asarray(wide.resize((self.gw, self.gh), Image.BILINEAR), float) * 0.45 * g
            img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

        if self.corner_text and self.text_boost > 0:        # crisp typography over the art
            img = self.overlay_text(img, peak, ln)

        canvas = Image.new("RGB", (self.out_w, self.out_h), (0, 0, 0))
        canvas.paste(img, (0, 0))
        return np.asarray(canvas)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input"); ap.add_argument("output", nargs="?")
    ap.add_argument("--cols", type=int, default=120)
    ap.add_argument("--mode", choices=["hybrid", "fill"], default="hybrid")
    ap.add_argument("--width", type=int, default=1080); ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--ema", type=float, default=0.65, help="temporal smoothing (new-frame weight)")
    ap.add_argument("--glow", type=float, default=1.0)
    ap.add_argument("--inner", type=float, default=0.45, help="inner shading strength 0..1")
    ap.add_argument("--sat", type=float, default=1.08)
    ap.add_argument("--edge-pct", type=float, default=82.0)
    ap.add_argument("--sample", choices=["mean", "point"], default="mean")
    ap.add_argument("--bright", type=float, default=1.4, help="exposure multiplier")
    ap.add_argument("--text-boost", type=float, default=1.0, help="top-band bright-text boost")
    ap.add_argument("--corner-text", default="", help='e.g. "LEFT TEXT|RIGHT TEXT"')
    ap.add_argument("--colour-mode", choices=["mean", "mix", "peak"], default="mix")
    ap.add_argument("--gamma", type=float, default=0.85, help="tone curve; >1 deepens shadows")
    ap.add_argument("--crf", type=int, default=17)
    ap.add_argument("--still", help="comma timestamps: render still PNGs to --still-dir instead")
    ap.add_argument("--still-dir", default="work/samples")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()

    src_w, src_h, fps = probe(a.input)
    r = Renderer(a.cols, a.mode, a.width, a.height, a.ema, a.glow, a.inner, a.sat, a.edge_pct,
                 a.sample, a.bright, a.text_boost, a.corner_text, a.colour_mode, a.gamma)
    print(f"source {src_w}x{src_h} @{fps:g}fps (silent output) | grid {r.cols}x{r.rows} cells {r.cw}x{r.ch}px | canvas {a.width}x{a.height} | mode={a.mode}")

    if a.still:
        times = [float(t) for t in a.still.split(",")]
        frames = [decode_at(a.input, t, src_w, src_h) for t in times]
        lumas = np.concatenate([(f @ BT709).ravel() for f in
                                [np.asarray(Image.fromarray(fr).resize((r.cols, r.rows), Image.BOX), float) / 255 for fr in frames]])
        lo, hi = np.percentile(lumas, 1), np.percentile(lumas, 99)
        outdir = Path(a.still_dir); outdir.mkdir(parents=True, exist_ok=True)
        for t, fr in zip(times, frames):
            r.state = None
            img = r.render(fr, lo, hi)
            name = f"ascii_{a.tag}_t{t:g}.png" if a.tag else f"ascii_t{t:g}.png"
            Image.fromarray(img).save(outdir / name)
            print("wrote", outdir / name)
        return

    if not a.output:
        ap.error("output path required (or use --still)")
    if Path(a.input).resolve() == Path(a.output).resolve():
        ap.error("input and output must be different files")

    # pass 1: clip-wide fixed contrast percentiles (anti-flicker)
    samples = []
    for i, fr in enumerate(decode_frames(a.input, src_w, src_h)):
        if i % 10 == 0:
            samples.append((r.grids(fr) @ BT709).ravel())
    if not samples:
        ap.error("the source contains no decodable frames")
    lo, hi = np.percentile(np.concatenate(samples), [1, 99])
    print(f"contrast lo={lo:.3f} hi={hi:.3f}")

    # pass 2: render -> encode pipe (silent by rule: never map audio)
    def rendered_frames():
        for i, frame in enumerate(decode_frames(a.input, src_w, src_h), 1):
            yield r.render(frame, lo, hi).astype(np.uint8)
            if i % 60 == 0:
                print(f"frame {i} ...", flush=True)

    n = encode_silent_video(rendered_frames(), a.output, a.width, a.height, fps, a.crf)
    print(f"done: {n} frames -> {a.output}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Turn the snow-bear portrait into a stationary ASCII sculpture in moving snow."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_to_ascii import BT709, find_font

SIZE = 1200
FRAME_COUNT = 75
DELAY_MS = 80
TAU = 2 * np.pi


def square_atlas(cell):
    """Render printable glyphs into exact square cells (no tall rectangles)."""
    font = find_font(cell + 1)
    atlas = []
    for code in range(32, 127):
        tile = Image.new("L", (cell, cell))
        draw = ImageDraw.Draw(tile)
        box = draw.textbbox((0, 0), chr(code), font=font)
        draw.text(((cell - (box[2] - box[0])) / 2 - box[0],
                   (cell - (box[3] - box[1])) / 2 - box[1]),
                  chr(code), font=font, fill=255)
        atlas.append(np.asarray(tile, dtype=np.float32) / 255)
    return np.stack(atlas)


def portrait(source, cols, rows, atlas):
    """Sample the centered photo and assign a character and tint to every cell."""
    with Image.open(source) as image:
        image = image.convert("RGB")
        w, h = image.size
        crop = image.crop(tuple(round(p * dim / 736)
                                for p, dim in zip((0, 46, 676, 722), (w, h, w, h))))
        sampled = crop.resize((cols, rows), Image.BOX)
    rgb = np.asarray(sampled, dtype=np.float32) / 255
    luma = rgb @ BT709
    row, col = np.mgrid[:rows, :cols]
    x = (col + 0.5) * 676 / cols
    y = 46 + (row + 0.5) * 676 / rows
    rng = np.random.default_rng(44)
    jitter = rng.uniform(-0.065, 0.065, luma.shape)

    def region(points):
        mask = Image.new("1", (cols, rows))
        cell_points = [(round(px * cols / 676 - 0.5), round((py - 46) * rows / 676 - 0.5))
                       for px, py in points]
        ImageDraw.Draw(mask).polygon(cell_points, fill=1)
        return np.asarray(mask, dtype=bool)

    def ramp(chars, values):
        glyphs = np.array([ord(char) - 32 for char in chars])
        glyphs = glyphs[np.argsort(atlas[glyphs].mean(axis=(1, 2)))]
        levels = np.clip(((values + jitter) * len(glyphs)).astype(int), 0, len(glyphs) - 1)
        return glyphs[levels]

    def coverage_ramp(chars, desired):
        glyphs = np.array([ord(char) - 32 for char in chars])
        coverages = atlas[glyphs].mean(axis=(1, 2))
        order = np.argsort(coverages)
        glyphs, coverages = glyphs[order], coverages[order]
        wanted = np.clip(desired + rng.uniform(-0.09, 0.09, desired.shape), 0, 1)
        nearest = np.abs(wanted[..., None] - coverages).argmin(axis=-1)
        return glyphs[nearest]

    bear = region([(221, 144), (225, 120), (237, 108), (256, 108), (273, 122),
                   (312, 114), (370, 112), (384, 97), (399, 93), (418, 100),
                   (426, 116), (427, 140), (415, 169), (417, 207), (428, 222),
                   (439, 238), (445, 266), (442, 293), (462, 321), (483, 359),
                   (497, 403), (498, 445), (491, 479), (497, 513), (501, 574),
                   (483, 610), (434, 638), (371, 657), (307, 656), (259, 645),
                   (233, 622), (219, 592), (205, 543), (183, 513), (176, 489),
                   (174, 445), (185, 405), (174, 422), (162, 393), (156, 345),
                   (163, 319), (184, 300), (190, 268), (232, 234), (237, 205),
                   (235, 173)])
    scarf = region([(188, 269), (225, 242), (243, 246), (279, 260), (351, 266),
                    (395, 248), (416, 226), (429, 221), (443, 249), (446, 278),
                    (436, 302), (384, 322), (365, 334), (395, 359), (414, 392),
                    (443, 462), (441, 476), (401, 504), (366, 513), (347, 486),
                    (336, 450), (305, 407), (275, 351), (216, 356), (188, 389),
                    (174, 421), (162, 396), (156, 347), (163, 321), (183, 301)])

    # Keep the snowy field legible through its ridges, while letting the
    # original cast shadow and the open space around the ears stay dark.
    field = np.clip((luma - 0.13) / 0.55, 0, 1)
    foreground = np.clip((y - 300) / 360, 0, 1)
    blurred_luma = np.asarray(Image.fromarray((255 * luma).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(2)), dtype=np.float32) / 255
    ridges = np.clip((luma - blurred_luma) * 3.2, -1, 1)
    codes = coverage_ramp(" ..:-~+=xX%#",
                          0.10 + 0.34 * field ** 1.1 + 0.08 * foreground + 0.055 * ridges)
    colors = (0.30 + 0.48 * field ** 1.28 + 0.16 * foreground + 0.09 * ridges)[..., None] \
        * [92, 130, 166]
    snow = np.clip((luma - 0.28) / 0.64, 0, 1)
    eroded = np.asarray(Image.fromarray((255 * bear).astype(np.uint8)).filter(
        ImageFilter.MinFilter(3)), dtype=np.float32) > 0
    border = bear & ~eroded
    lower = bear * np.clip((y - 500) / 170, 0, 1)
    sculpted = coverage_ramp(
        ".:coO0%#@", np.clip(0.16 + 0.74 * snow ** 0.88 - 0.30 * border - 0.12 * lower, 0, 1))
    ivory = np.array([249, 240, 215]) * (0.45 + 0.55 * snow[..., None])
    ivory *= (1 - 0.30 * border - 0.13 * lower)[..., None]
    ivory[..., 2] += 22 * (1 - snow)
    codes[bear], colors[bear] = sculpted[bear], ivory[bear]

    # Sample the scarf from the source; the red panels, dark stripes and
    # narrow warm threads are carried through as separately colored glyphs.
    r, g, _ = rgb.transpose(2, 0, 1)
    red = np.clip((r - g * 1.22) * 3.2, 0, 1)
    thread = np.clip((luma - 0.18) * 4, 0, 1) * (1 - red)
    wool = (0.55 + 0.45 * np.clip(r / 0.74, 0, 1))[..., None] * [244, 43, 67]
    tartan = (0.50 + 0.50 * thread[..., None]) * [205, 150, 105]
    fabric = tartan + red[..., None] * (wool - tartan)
    scarf = scarf & bear
    codes[scarf] = coverage_ramp(
        ".:/x+#%@", 0.22 + 0.55 * np.maximum(red, thread) + 0.20 * luma)[scarf]
    colors[scarf] = fabric[scarf]

    dy, dx = np.gradient(luma)
    detail = np.hypot(dx, dy)
    angle = np.where(np.abs(dx) > 2 * np.abs(dy), "|",
                     np.where(np.abs(dy) > 2 * np.abs(dx), "-",
                              np.where(dx * dy > 0, "/", "\\")))
    strokes = np.vectorize(ord, otypes=[int])(angle) - 32
    edges = (((detail > 0.085) & bear & ~scarf & (luma > 0.40))
             | ((detail > 0.049) & scarf & (thread > 0.29)))
    codes[edges] = strokes[edges]

    # Reinforce the real scarf's thin threads where the cell average would
    # otherwise swallow them. The lines follow the folds in the reference.
    weave = (
        ([(224, 287), (270, 275), (323, 269), (365, 266), (405, 253)], "-", (221, 123, 108)),
        ([(225, 308), (270, 294), (321, 285), (365, 281), (407, 273)], "-", (177, 91, 82)),
        ([(349, 267), (352, 288), (355, 309)], "|", (222, 166, 113)),
        ([(375, 263), (379, 285), (382, 306)], "|", (190, 151, 114)),
        ([(292, 351), (316, 377), (337, 402)], "\\", (219, 145, 105)),
        ([(304, 345), (329, 370), (349, 395)], "\\", (176, 111, 86)),
        ([(309, 385), (336, 369), (361, 356)], "/", (199, 128, 100)),
    )
    for points, char, color in weave:
        line = Image.new("1", (cols, rows))
        ImageDraw.Draw(line).line([(round(px * cols / 676 - 0.5),
                                    round((py - 46) * rows / 676 - 0.5))
                                   for px, py in points], fill=1)
        threads = np.asarray(line, dtype=bool) & scarf
        codes[threads] = ord(char) - 32
        colors[threads] = color
    nose_x, nose_y = round(368 * cols / 676 - 0.5), round((208 - 46) * rows / 676 - 0.5)
    codes[nose_y, nose_x] = ord(".") - 32
    colors[nose_y, nose_x] = [245, 234, 215]

    # Separate torso from the lower body: a soft crease shadow across the
    # waist, with two faint grooves hinting at the legs in the base.
    torso = bear & ~scarf
    seam_y = 522 - 0.00030 * (x - 355) ** 2  # follows the bottom of the torso ball
    crease = np.exp(-((y - seam_y) / 22) ** 2)
    colors[torso] *= (1 - 0.46 * crease[torso, None])
    seam_band = torso & (np.abs(y - seam_y) < 11)
    codes[seam_band] = coverage_ramp(".:oO0", 0.16 + 0.30 * snow)[seam_band]
    colors[seam_band] *= 0.80
    for groove_x in (298, 412):
        groove = (np.exp(-((x - groove_x) / 9) ** 2)
                  * np.clip((y - 532) / 32, 0, 1) * np.clip((642 - y) / 42, 0, 1))
        colors[torso] *= (1 - 0.45 * groove[torso, None])

    # A dark contour inside the silhouette and a darkened halo outside it, so
    # the white body separates from the white snowfield at the base and sides.
    mask_grad_y, mask_grad_x = np.gradient(bear.astype(np.float32))
    tangent_x, tangent_y = -mask_grad_y, mask_grad_x
    contour = np.where(np.abs(tangent_x) > 2 * np.abs(tangent_y), "-",
                       np.where(np.abs(tangent_y) > 2 * np.abs(tangent_x), "|",
                                np.where(tangent_x * tangent_y > 0, "\\", "/")))
    contour_codes = np.vectorize(ord, otypes=[int])(contour) - 32
    inner_edge = bear & ~eroded
    codes[inner_edge] = contour_codes[inner_edge]
    colors[inner_edge] = [24, 38, 58]
    dilated = np.asarray(Image.fromarray((255 * bear).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(3)), dtype=np.float32) > 0
    halo = dilated & ~bear
    colors[halo] *= 0.40
    return codes, colors.astype(np.float32), bear


def falling_snow(atlas, cover):
    """Return a deterministic flurry with separate speeds for the two depths."""
    rng = np.random.default_rng(95)
    flakes = []
    for near, count in ((False, 172), (True, 46)):
        for _ in range(count):
            char = rng.choice(list(".+**" if near else "...+"))
            glyph = atlas[ord(char) - 32].astype(np.float32)
            if near:  # keep snapping to whole pixels so flakes stay crisp glyphs
                glyph = np.asarray(Image.fromarray(glyph).resize(
                    (glyph.shape[1] * 2, glyph.shape[0] * 2), Image.NEAREST))
            flakes.append((rng.random(), rng.random(), rng.random(),
                           rng.uniform(0.48, 1), near, glyph))

    def paint(art, phase):
        tint = np.array([145, 203, 255], dtype=np.float32)
        for start_x, start_y, drift, level, near, glyph in flakes:
            turns = 2 if near else 1
            x = int(start_x * SIZE + (18 if near else 11) * np.sin(TAU * (phase + drift)))
            y = int((start_y + turns * phase) % 1 * (SIZE + 40)) - 20
            h, w = glyph.shape
            if not (0 <= x <= SIZE - w and 0 <= y <= SIZE - h):
                continue
            occlusion = np.max(cover[y:y+h, x:x+w])
            visibility = (1 - occlusion) if not near else (1 - 0.89 * occlusion)
            shimmer = 0.82 + 0.18 * np.cos(TAU * (phase + drift))
            art[y:y+h, x:x+w] += glyph[..., None] * (tint * level * visibility * shimmer)

    return paint


def render(source):
    cols = 120
    cell = SIZE // cols
    rows = cols
    atlas = square_atlas(cell)
    codes, colors, bear = portrait(source, cols, rows, atlas)
    # Normalize each glyph's drawn ink to the tint its cell is meant to carry.
    # The shape stays a character, but the average tone no longer depends on
    # whether the chosen glyph happens to be sparse or dense.
    coverage = atlas[codes].mean(axis=(2, 3))
    target = colors.max(axis=2) / 255
    gain = np.clip(target / np.maximum(coverage, 0.015), 0.55, 1.9)
    ink = (atlas[codes] * gain[:, :, None, None]).astype(np.float32)[..., None] \
        * colors[:, :, None, None, :]
    base = ink.transpose(0, 2, 1, 3, 4).reshape(SIZE, SIZE, 3).copy()
    cover = np.repeat(np.repeat(bear, cell, axis=0), cell, axis=1)
    emission = np.clip(base * np.where(cover, 1, 0.34)[..., None], 0, 255).astype(np.uint8)
    glow = Image.fromarray(emission).resize((240, 240), Image.BOX)
    glow = glow.filter(ImageFilter.GaussianBlur(1.6)).resize((SIZE, SIZE), Image.BILINEAR)
    base += np.asarray(glow, dtype=np.float32) * 0.42
    paint_snow = falling_snow(atlas, cover)
    for i in range(FRAME_COUNT):
        art = base.copy()
        paint_snow(art, i / FRAME_COUNT)
        yield Image.fromarray(np.clip(art, 0, 255).astype(np.uint8))


def main():
    folder = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=folder / "chistmas-bear.jpg")
    parser.add_argument("--output", type=Path, default=folder / "christmas-bear_ascii.gif")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".gif" or args.input.resolve() == args.output.resolve():
        parser.error("use a .gif output path different from the source")

    frames = list(render(args.input))
    sample = Image.new("RGB", (4 * SIZE, SIZE))
    for i in range(4):
        sample.paste(frames[i * FRAME_COUNT // 4], (i * SIZE, 0))
    palette = sample.quantize(colors=256, method=Image.MEDIANCUT)
    indexed = [frame.quantize(palette=palette, dither=Image.NONE) for frame in frames]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as work:
        staged = Path(work) / args.output.name
        indexed[0].save(staged, save_all=True, append_images=indexed[1:],
                        duration=DELAY_MS, loop=0, disposal=1, optimize=True)
        staged.replace(args.output)
    print(f"Wrote {len(frames)} frames to {args.output}")


if __name__ == "__main__":
    main()

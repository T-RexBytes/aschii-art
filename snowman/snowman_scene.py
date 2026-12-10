#!/usr/bin/env python3
"""Animate the snowman photograph as a square ASCII winter postcard."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from image_to_ascii import square
from video_to_ascii import BT709, Renderer

SIZE = 960
FRAME_COUNT = 75
DELAY_MS = 80
TAU = 2 * np.pi


def prepare_scene(source, renderer):
    """Use the photo as a guide for fixed glyphs and their colors."""
    cols, rows = renderer.cols, renderer.rows
    left, top, span = 48, 69, 528  # The framing in coordinates of the 600 px reference.
    with Image.open(source) as photo:
        photo = square(photo.convert("RGB"), trim=0)
        scale = photo.width / 600
        box = tuple(round(v * scale) for v in (left, top, left + span, top + span))
        sampled = photo.crop(box).resize((cols, rows), Image.BOX)
    luma = (np.asarray(sampled, dtype=np.float32) / 255) @ BT709
    row, col = np.mgrid[:rows, :cols]
    x = left + span * (col + 0.5) / cols
    y = top + span * (row + 0.5) / rows
    rng = np.random.default_rng(27)

    def at(px, py):
        return round((px - left) * cols / span - 0.5), round((py - top) * rows / span - 0.5)

    def polygon(points):
        shape = Image.new("1", (cols, rows))
        ImageDraw.Draw(shape).polygon([at(px, py) for px, py in points], fill=1)
        return np.asarray(shape, dtype=bool)

    def ramp(chars, density):
        levels = np.array([ord(char) - 32 for char in chars])
        return levels[np.clip((density * len(levels)).astype(int), 0, len(levels) - 1)]

    # Rebuild the overlapping branch tiers and snowman's silhouette in type.
    tree = polygon([(415, 181), (436, 190), (445, 215), (444, 230), (456, 246),
                    (451, 254), (469, 279), (466, 295), (484, 320), (479, 329),
                    (501, 358), (493, 371), (519, 397), (511, 408), (535, 432),
                    (521, 451), (519, 464), (477, 479), (432, 485), (365, 475),
                    (332, 459), (327, 444), (342, 418), (339, 410), (353, 382),
                    (351, 371), (368, 341), (365, 327), (384, 299), (380, 283),
                    (399, 254), (394, 242), (403, 221), (402, 205)])
    person = polygon([(133, 245), (171, 214), (207, 237), (196, 248), (208, 253),
                      (221, 256), (210, 263), (218, 278), (229, 287), (240, 318),
                      (252, 368), (239, 375), (251, 406), (248, 444), (234, 461),
                      (163, 469), (130, 458), (119, 438), (121, 403), (139, 371),
                      (145, 354), (143, 327), (152, 302), (162, 287), (143, 270)])
    hat = polygon([(133, 245), (171, 214), (207, 237), (188, 248), (146, 285)])
    scarf = polygon([(151, 282), (179, 289), (214, 279), (229, 286), (238, 316),
                     (249, 366), (240, 372), (219, 302), (154, 306)])
    star = polygon([(420, 146), (427, 162), (444, 159), (434, 173), (444, 186),
                    (427, 184), (420, 198), (412, 183), (396, 187), (405, 172),
                    (396, 160), (413, 162)])
    ground = y > 463 + 12 * np.sin((x - 22) * 0.019)

    jitter = rng.uniform(-0.09, 0.09, luma.shape)
    codes = ramp("  .:';=", (luma - 0.035) * 2.4 + jitter)
    colors = (0.21 + 0.76 * luma)[..., None] * np.array([48, 76, 106])

    # Overlapping ridges: darker blue-gray in the distance, silver on the
    # nearer snow caps. All of the ridges are built from the same glyph grid.
    back_x = [45, 91, 125, 157, 188, 216, 247, 282, 306, 341, 380, 423, 462, 500, 541, 578]
    back_y = [189, 165, 131, 170, 142, 108, 143, 163, 137, 117, 148, 176, 139, 111, 154, 180]
    front_x = [45, 78, 109, 143, 174, 215, 247, 280, 325, 356, 393, 424, 456, 485, 517, 546, 578]
    front_y = [218, 194, 163, 192, 211, 186, 151, 176, 205, 172, 152, 191, 205, 182, 159, 192, 221]
    border = Image.fromarray((255 * (tree | person | star)).astype(np.uint8))
    protected = np.asarray(border.filter(ImageFilter.MaxFilter(9)), dtype=np.float32) / 255
    clearance = 1 - protected
    for ridge_x, ridge_y, fade_depth, palette in (
            (back_x, back_y, 73, np.array([126, 149, 181])),
            (front_x, front_y, 78, np.array([204, 214, 226]))):
        profile = np.interp(x, ridge_x, ridge_y)
        distance = y - profile
        visible = (distance >= 0) & (distance < fade_depth)
        slope = np.interp(x + 2, ridge_x, ridge_y) - np.interp(x - 2, ridge_x, ridge_y)
        face = np.where(slope > 0, 0.46, 0.96)
        ridges = 0.10 * np.sin(x * 0.34 + distance * 0.45) + jitter
        snow_cover = np.clip(1 - distance / fade_depth, 0, 1)
        strength = np.clip((0.61 + 0.39 * face + ridges) * snow_cover, 0, 1)
        rock = ramp(" .:^/X#@", strength)
        rock = np.where(distance < 6.5, np.where(slope > 0, ord("\\") - 32, ord("/") - 32), rock)
        codes[visible] = rock[visible]
        colors[visible] = (strength * clearance)[visible, None] * palette

    ground_tone = np.clip((luma - 0.07) / 0.39, 0, 1)
    codes[ground] = ramp(" ._-~=:", ground_tone + jitter)[ground]
    colors[ground] = (0.33 + 0.55 * ground_tone[ground, None]) * np.array([92, 133, 170])

    body_tone = np.clip((luma - 0.11) / 0.37, 0, 1)
    body_codes = ramp(".:oO#%@", 0.20 + 0.8 * body_tone + jitter)
    body_colors = (0.44 + 0.64 * body_tone[..., None]) * np.array([221, 237, 251])
    codes[person], colors[person] = body_codes[person], body_colors[person]
    codes[hat] = ramp(":/+xW", body_tone * 0.70 + jitter + 0.14)[hat]
    colors[hat] = (0.47 + 0.6 * body_tone[hat, None]) * np.array([122, 155, 184])
    codes[scarf] = ramp("x+%#@", body_tone + jitter)[scarf]
    colors[scarf] = (0.52 + 0.48 * body_tone[scarf, None]) * np.array([176, 78, 67])

    branch_tone = np.clip((luma - 0.11) / 0.69, 0, 1)
    snowy = np.clip((luma - 0.41) / 0.32, 0, 1) * 0.92
    foliage = np.array([69, 205, 109])
    snow = np.array([231, 242, 228])
    twigs = np.array([ord(char) - 32 for char in "/vY\\"])
    branch_codes = twigs[(col + row + rng.integers(0, 3, luma.shape)) % 3 + (x > 422)]
    branch_codes = np.where(branch_tone > 0.48, ramp("vYxA&#%", branch_tone + jitter), branch_codes)
    branch_color = foliage + snowy[..., None] * (snow - foliage)
    branch_color *= (0.53 + 0.68 * branch_tone)[..., None]
    codes[tree], colors[tree] = branch_codes[tree], branch_color[tree]

    def mark(px, py, text, color):
        gx, gy = at(px, py)
        for offset, char in enumerate(text, -(len(text) // 2)):
            codes[gy, gx + offset] = ord(char) - 32
            colors[gy, gx + offset] = color

    # Keep the face and twig legible, even before the tree lights animate.
    for px, py, char in ((193, 257, "o"), (207, 261, ">"), (201, 274, "."),
                         (212, 280, "."), (227, 382, "o"), (235, 410, "o")):
        mark(px, py, char, (64, 85, 105) if char != ">" else (237, 137, 57))
    for px, py in ((150, 277), (159, 270), (168, 263), (177, 257), (186, 251), (195, 245)):
        mark(px, py, "/", (152, 177, 198))
    for px, py, char in ((223, 288, "/"), (231, 282, "/"), (240, 277, "-"),
                         (249, 273, "-"), (257, 271, "+")):
        mark(px, py, char, (133, 110, 85))
    mark(266, 274, "oOo", (154, 185, 210))

    # The bright glyphs sit on peaks from the actual photograph.
    bulbs = np.zeros_like(tree)
    candidates = np.where(tree & ~star, luma, 0)
    for _ in range(27):
        gy, gx = np.unravel_index(candidates.argmax(), candidates.shape)
        if candidates[gy, gx] < 0.55:
            break
        bulbs[gy, gx] = True
        candidates[max(0, gy - 2):gy + 3, max(0, gx - 3):gx + 4] = 0
    codes[bulbs] = rng.choice([ord(char) - 32 for char in "*+@"], bulbs.sum())
    colors[bulbs] = [246, 176, 75]
    for px, py, color in ((413, 253, (241, 175, 71)), (441, 285, (239, 119, 128)),
                          (382, 306, (119, 195, 244)), (470, 350, (232, 97, 112)),
                          (415, 414, (243, 182, 81)), (377, 444, (207, 132, 197)),
                          (461, 429, (225, 101, 93)), (481, 406, (124, 190, 240))):
        mark(px, py - 6, " + ", tuple(channel * 0.66 for channel in color))
        mark(px, py + 1, "(O)", color)
    codes[star] = ramp("*#@", np.clip(1 - np.hypot(x - 420, y - 171) / 25, 0, 1))[star]
    colors[star] = [255, 221, 147]
    light_glyphs = [ord(char) - 32 for char in "*+@"]
    return codes, colors.astype(np.float32), x, y, bulbs & np.isin(codes, light_glyphs), star, tree | person


def snowfall(rng):
    """Seed far and near flakes that wrap outside the canvas."""
    flakes = []
    for count, turns, strength, glyphs in ((166, 1, 0.80, "..+"), (42, 2, 1.0, "+**.")):
        for _ in range(count):
            flakes.append((rng.random(), rng.random(), rng.random(),
                           turns, strength * rng.uniform(0.48, 1),
                           ord(rng.choice(list(glyphs))) - 32))
    return flakes


def paint_snow(rgb, glyphs, flakes, phase, subjects):
    color = np.array([145, 204, 255], dtype=np.float32)
    height, width = rgb.shape[:2]
    for start_x, start_y, sway, turns, level, code in flakes:
        x = int(start_x * width + (11 + 8 * turns) * np.sin(TAU * (phase + sway)))
        motion = start_y + turns * phase + 0.035 * np.sin(TAU * (phase + sway))
        glyph = glyphs[(turns, code)]
        rows, cols = glyph.shape
        y = int((motion % 1) * (height + 2 * rows)) - rows
        if not (0 <= x <= width - cols and 0 <= y <= height - rows):
            continue
        # The distant snow sits behind the snowman and tree; foreground flakes
        # are softened over their faces and silhouettes.
        cover = subjects[y, x]
        shimmer = 0.80 + 0.20 * np.sin(TAU * (2 * phase + sway))
        opacity = level * shimmer * (1 - (0.85 if turns == 1 else 0.42) * cover)
        alpha = glyph * opacity
        patch = rgb[y:y + rows, x:x + cols]
        patch += color * alpha[..., None]


def save_gif(frames, output):
    """Use one palette for the entire animation and publish after encoding."""
    palette_sheet = Image.new("RGB", (SIZE * 4, SIZE))
    for i in range(4):
        palette_sheet.paste(frames[i * len(frames) // 4], (i * SIZE, 0))
    palette = palette_sheet.quantize(colors=255, method=Image.MEDIANCUT)
    indexed = [frame.quantize(palette=palette, dither=Image.NONE) for frame in frames]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".snowman-", dir=output.parent) as work:
        staged = Path(work) / output.name
        indexed[0].save(staged, save_all=True, append_images=indexed[1:],
                        duration=DELAY_MS, loop=0, disposal=1, optimize=True)
        staged.replace(output)


def main():
    folder = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=folder / "chirstmas-snowman.jpg")
    parser.add_argument("--output", type=Path, default=folder / "snowman-winter-postcard.gif")
    parser.add_argument("--cols", type=int, choices=(96, 120, 160), default=120)
    parser.add_argument("--still", type=float, nargs="+", help="preview at these loop phases (0–1)")
    parser.add_argument("--still-dir", type=Path, default=Path("work/snowman"))
    args = parser.parse_args()
    if args.output.suffix.lower() != ".gif" or args.input.resolve() == args.output.resolve():
        parser.error("use a .gif output path different from the input")

    renderer = Renderer(args.cols, "fill", SIZE, SIZE, 1, 0, 0, 1, 90)
    codes, colors, x, y, bulbs, star, subjects = prepare_scene(args.input, renderer)
    cells = renderer.atlas[codes].astype(np.float32)[..., None]
    cover = np.repeat(np.repeat(subjects, renderer.ch, axis=0), renderer.cw, axis=1)
    flakes = snowfall(np.random.default_rng(19))
    glyphs = {}
    for turns, code in {(flake[3], flake[5]) for flake in flakes}:
        glyph = renderer.atlas[code].astype(np.float32)
        if turns == 2:
            glyph = np.asarray(Image.fromarray(glyph).resize(
                (round(renderer.cw * 2.2), round(renderer.ch * 2.2)), Image.BILINEAR))
        glyphs[(turns, code)] = glyph
    warm = np.array([255, 207, 122], dtype=np.float32)

    def frame(phase):
        travel = phase - 0.13 - (460 - y) / 640 - (x - 415) / 1550
        sweep = (0.5 + 0.5 * np.cos(TAU * travel)) ** 7
        twinkle = 0.5 + 0.5 * np.sin(TAU * (3 * phase + x / 47 + y / 75))
        pulse = (0.5 + 0.5 * np.cos(TAU * (phase - 0.64))) ** 5
        tint = colors.copy()
        tint[bulbs] = (0.48 + 0.53 * sweep[bulbs, None] + 0.16 * twinkle[bulbs, None]) * warm
        tint[star] *= 0.80 + 0.30 * pulse
        ink = cells * tint[:, :, None, None, :]
        art = ink.transpose(0, 2, 1, 3, 4).reshape(renderer.gh, renderer.gw, 3).copy()
        paint_snow(art, glyphs, flakes, phase, cover)
        image = Image.fromarray(np.clip(art, 0, 255).astype(np.uint8))
        halo = image.resize((renderer.gw // 4, renderer.gh // 4), Image.BOX)
        halo = halo.filter(ImageFilter.GaussianBlur(1.6)).resize(image.size, Image.BILINEAR)
        art += np.asarray(halo, dtype=np.float32) * (0.22 + 0.10 * pulse)
        canvas = Image.new("RGB", (SIZE, SIZE))
        canvas.paste(Image.fromarray(np.clip(art, 0, 255).astype(np.uint8)),
                     ((SIZE - renderer.gw) // 2, (SIZE - renderer.gh) // 2))
        return canvas

    if args.still:
        args.still_dir.mkdir(parents=True, exist_ok=True)
        for phase in args.still:
            frame(phase).save(args.still_dir / f"snowman-{args.cols}-{phase:g}.png")
        return

    frames = [frame(i / FRAME_COUNT) for i in range(FRAME_COUNT)]
    save_gif(frames, args.output)
    print(f"Wrote {len(frames)} frames to {args.output}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Grade the existing Christmas cat ASCII animation and add glyph snowfall."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageSequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_to_ascii import find_font


def composition(size):
    width, height = size
    y, x = np.mgrid[:height, :width].astype(np.float32)
    x /= width
    y /= height
    # Follow the portrait in the supplied square GIF, including the hat.
    outline = [(0.28, 0.12), (0.74, 0.11), (0.77, 0.27), (0.76, 0.45),
               (0.74, 0.61), (0.80, 0.77), (0.75, 1), (0.09, 1),
               (0.16, 0.76), (0.22, 0.64), (0.24, 0.48), (0.28, 0.35)]
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).polygon([(round(px * width), round(py * height))
                                 for px, py in outline], fill=255)
    subject = np.asarray(mask.filter(ImageFilter.GaussianBlur(0.044 * width)), np.float32) / 255
    face = np.exp(-((x - 0.50) / 0.19) ** 4 - ((y - 0.53) / 0.19) ** 4) * subject
    return subject, face


def snow_sprites():
    sprites = {}
    for near, size in ((False, 10), (True, 18)):
        font = find_font(size)
        for char in ".+*":
            sprite = Image.new("L", (size * 2, size * 2))
            ImageDraw.Draw(sprite).text((size, size), char, font=font, anchor="mm", fill=255)
            box = sprite.getbbox()
            if box:
                sprites[near, char] = np.asarray(sprite.crop(box), dtype=np.float32) / 255
    return sprites


def grade_frame(frame, subject, face):
    source = np.asarray(frame, dtype=np.float32) / 255
    red, green, blue = source.transpose(2, 0, 1)
    luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    # No blur or photographic underlay: color is applied to the existing ink.
    background = luma[..., None] * np.array([0.29, 0.46, 0.64], dtype=np.float32)
    base = source * (0.17 + 0.83 * subject[..., None]) + background * (1 - subject[..., None])
    crimson = subject * np.clip((red - green * 1.38 - 0.035) * 3.4, 0, 1)
    crimson[:int(0.07 * len(crimson))] = 0
    crimson[int(0.45 * len(crimson)):] = 0
    base *= (1.02 + face * (0.34 - 0.18 * luma))[..., None]
    base += crimson[..., None] * red[..., None] * np.array([0.16, 0.075, 0.105], dtype=np.float32)
    return base * 255


def add_snow(art, sprites, flakes, phase, subject, face):
    height, width = art.shape[:2]
    tint = np.array([169, 212, 251], dtype=np.float32)
    for x0, y0, drift, level, near, char in flakes:
        sprite = sprites[near, char]
        sh, sw = sprite.shape
        sway = 14 if near else 8
        x = round(x0 * width + sway * np.sin(2 * np.pi * (phase + drift)))
        y = round(((y0 + (2 if near else 1) * phase) % 1) * (height + 32)) - 16
        if not (0 <= x <= width - sw and 0 <= y <= height - sh):
            continue
        visibility = 1 - max((0.57 if near else 0.95) * subject[y, x], 0.95 * face[y, x])
        art[y:y + sh, x:x + sw] += sprite[..., None] * tint * level * visibility


def steady_portrait(frames):
    """Register the original hover to frame zero using the face's glyph edges."""
    width, height = frames[0].size
    top, bottom = round(0.36 * height), round(0.66 * height)
    left, right = round(0.31 * width), round(0.70 * width)
    search = round(0.023 * height)

    def edges(frame):
        sample = frame.convert("L").resize((max(1, width // 4), height), Image.BOX)
        return np.diff(np.asarray(sample, dtype=np.float32)[:, left // 4:right // 4], axis=0)

    reference = edges(frames[0])[top:bottom]
    for frame in frames:
        image_edges = edges(frame)

        def similarity(shift):
            patch = image_edges[top + shift:bottom + shift]
            return np.sum(reference * patch) / max(np.linalg.norm(patch), 1e-6)

        shift = max(range(-search, search + 1), key=similarity)
        if shift:
            # Frame zero supplies the narrow edge exposed by the correction.
            aligned = frames[0].copy()
            aligned.paste(frame, (0, -shift))
            frame = aligned
        yield frame


def main():
    folder = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="the original 36-frame cat GIF")
    parser.add_argument("--output", type=Path, default=folder / "christmas-cat_ascii.gif")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".gif" or args.output.resolve() == args.input.resolve():
        parser.error("choose a new .gif output path")

    with Image.open(args.input) as gif:
        frames, delays = [], []
        for frame in ImageSequence.Iterator(gif):
            frames.append(frame.convert("RGB"))
            delays.append(frame.info["duration"])
        loop = gif.info.get("loop", 0)
    frames = list(steady_portrait(frames))
    width, height = frames[0].size
    subject, face = composition(frames[0].size)
    sprites = snow_sprites()
    rng = np.random.default_rng(81)
    flakes = [(rng.random(), rng.random(), rng.random(), rng.uniform(0.36, 0.91),
               near, rng.choice(list("+**" if near else "...+")))
              for near, count in ((False, 104), (True, 23)) for _ in range(count)]
    # Two passes of the original hover give the snow time to drift.
    frames *= 2
    delays *= 2
    duration = sum(delays)
    elapsed = 0
    for i, (frame, delay) in enumerate(zip(frames, delays)):
        art = grade_frame(frame, subject, face)
        add_snow(art, sprites, flakes, elapsed / duration, subject, face)
        frames[i] = Image.fromarray(np.clip(art, 0, 255).astype(np.uint8))
        elapsed += delay

    palette_sheet = Image.new("RGB", (width, height * 4))
    for i in range(4):
        palette_sheet.paste(frames[len(frames) * i // 4], (0, i * height))
    palette = palette_sheet.quantize(colors=256, method=Image.MEDIANCUT)
    indexed = [frame.quantize(palette=palette, dither=Image.NONE) for frame in frames]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as scratch:
        staged = Path(scratch) / args.output.name
        indexed[0].save(staged, save_all=True, append_images=indexed[1:],
                        duration=delays, loop=loop, disposal=1, optimize=True)
        staged.replace(args.output)
    print(f"Wrote {len(frames)} frames to {args.output}")


if __name__ == "__main__":
    main()

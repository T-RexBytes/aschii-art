# ASCII Video

Converts any video into a square, colour ASCII-art video: one glyph per cell,
chosen by brightness with slope-matched stroke characters on edges, coloured per
cell, inner-shaded, and finished with a double-layer glow.

Everything runs locally: `ffmpeg` pipes decoded frames in, NumPy builds the
character grid, Pillow composites the glyphs, and `ffmpeg` encodes the result
with the original audio.

## Requirements

- Python 3.10+
- `numpy`, `Pillow` (`pip install -r requirements.txt`)
- `ffmpeg` and `ffprobe` on `PATH`

## Quick start

```
python src\video_to_ascii.py input\video.mp4 output\video_ascii.mp4 --cols 180
```

Output is 1080x1080 @ 30 fps, H.264 with AAC audio from the source.

## Settings that matter

| Flag | Default | What it does |
|---|---|---|
| `--cols` | 120 | Grid columns. 150–200 keeps fine detail; low values look retro but blur faces. |
| `--mode` | hybrid | `hybrid` = fill letters + `/ \ | -` strokes on edges; `fill` = brightness only. |
| `--sample` | mean | `mean` averages each cell (stable); `point` samples the centre (crisper, can shimmer). |
| `--sat` | 1.08 | Saturation push. 2.0+ restores colour lost to cell averaging. |
| `--bright` | 1.4 | Exposure multiplier. |
| `--gamma` | 0.85 | Tone curve; above 1 deepens shadows. |
| `--glow` | 1.0 | Strength of the two-layer bloom. |
| `--inner` | 0.45 | Per-pixel shading inside each glyph, so detail reads through the letters. |
| `--colour-mode` | mix | `mean`, `mix` (mean + brightest pixel) or `peak`. |
| `--corner-text` | none | `"LEFT TEXT\|RIGHT TEXT"` — renders crisp typography over small, bright corner text that a character grid cannot resolve. |

## How it works

1. **Decode** — frames stream from `ffmpeg` as raw RGB, no temp files.
2. **Sample** — each frame is reduced to a grid of cells; per cell we keep mean
   colour, peak colour and luminance.
3. **Pick glyphs** — brightness selects a density level; within a level the exact
   glyph varies per cell by hash so the texture stays organic. Where a Sobel
   gradient is strong, the glyph becomes the stroke that follows the edge.
4. **Colour** — mean blended with peak, saturation pushed, tone-curved.
5. **Composite** — glyphs are gathered from a pre-rendered font atlas, tinted,
   multiplied by fine inner shading, then bloomed and upscaled to 1080x1080.

Brightness is normalised with fixed clip-wide percentiles (computed once, in a
first pass) so the picture cannot pump or flicker between frames.

## Still frames

```
python src\video_to_ascii.py input\video.mp4 --still 0,2.5,5 --tag preview --cols 180
```

## Layout

- `src\video_to_ascii.py` — the converter (`--help` lists every flag)
- `input\` — source videos (not tracked)
- `output\` — rendered videos (not tracked)
- `work\` — scratch space for samples and logs (not tracked)

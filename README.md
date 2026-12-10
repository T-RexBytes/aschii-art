# ASCII Video

Convert any video into a square (1:1) colour ASCII-art video.

One glyph per cell, chosen by brightness, with slope-matched stroke characters
on edges, vivid per-cell colour, inner shading inside the glyphs, a soft
double glow, and the original audio.

## Artworks

<table>
  <tr>
    <td align="center" valign="top">
      <a href="currents-cover/"><img src="currents-cover/currents-cover_preview.gif" width="360" height="360" alt="CURRENTS COVER"></a><br>
      <a href="currents-cover/"><b>CURRENTS COVER</b></a>
    </td>
  </tr>
</table>

Each artwork folder holds its preview GIF and the rendered MP4.

```
video.mp4 ──ffmpeg──► raw frames ──► character grid ──► glyph atlas ──► ffmpeg ──► ascii.mp4
                                      (numpy)            (Pillow)
```

## Requirements

- Python 3.10+
- `numpy` and `Pillow` — `pip install -r requirements.txt`
- `ffmpeg` + `ffprobe` on `PATH`

## Quick start

```
python src\video_to_ascii.py input\video.mp4 output\video_ascii.mp4 --cols 180
```

Output: 1080x1080, 30 fps, H.264 video with AAC audio copied from the source.

## Still previews (check before a full render)

```
python src\video_to_ascii.py input\video.mp4 --still 0,2.5,5,7.5,9.5 --cols 180
```

## Options

| Flag | Default | Meaning |
|---|---|---|
| `--cols` | 120 | Grid columns. 150–200 for fine detail, lower for a chunkier look. |
| `--mode` | hybrid | `hybrid` adds `/ \ | -` edge strokes, `fill` is brightness only. |
| `--sample` | mean | `mean` = stable cell average, `point` = centre sample (crisper, can shimmer). |
| `--colour-mode` | mix | `mean`, `mix` (mean + brightest pixel), `peak`. |
| `--sat` | 1.08 | Saturation. Raise to ~2.2 when the artwork's colour looks washed out. |
| `--bright` | 1.4 | Exposure multiplier. |
| `--gamma` | 0.85 | Tone curve. Above 1 deepens shadows. |
| `--glow` | 1.0 | Two-layer bloom strength. |
| `--inner` | 0.45 | Fine detail shaded inside each glyph. |
| `--ema` | 0.65 | Temporal smoothing weight (anti-flicker). |
| `--edge-pct` | 82 | Edge-stroke threshold percentile. |
| `--crf` | 17 | H.264 quality (lower = bigger file). |
| `--corner-text` | — | `"LEFT\|RIGHT"` renders crisp words over small bright corner text, which a character grid cannot resolve. Boxes are auto-detected. |
| `--width/--height` | 1080 | Output canvas. Keep 1:1. |

## How it works

1. **Decode** — `ffmpeg` streams raw RGB frames through a pipe. No temp files.
2. **Pass 1 (contrast)** — sampled frames give fixed brightness percentiles for
   the whole clip, so exposure cannot pump between frames.
3. **Sample** — each frame becomes a grid: mean colour, brightest-pixel colour,
   and luminance per cell.
4. **Pick glyphs** — brightness selects a density level from a ramp ordered by
   *measured* font ink coverage; the exact glyph varies per cell by hash.
   Strong Sobel gradients override with the stroke matching the edge direction.
5. **Colour** — mean blended with peak, saturation pushed, gamma applied.
6. **Composite** — glyphs are gathered from a pre-rendered atlas, tinted per
   cell, shaded with the frame's fine detail, then given a tight + wide glow.
7. **Encode** — piped to `ffmpeg` as H.264 `yuv420p` with the source audio
   re-encoded to AAC.

Corner text (`--corner-text`) is drawn last, with real typography in the
source's own colour, inside the automatically detected bounding boxes.

## Layout

```
src\video_to_ascii.py   the converter (this is the whole project)
input\                  source videos        (git-ignored)
currents-cover\         artwork renders: preview GIF + MP4 (tracked)
```

See `AGENTS.md` for the full technique notes and working rules.

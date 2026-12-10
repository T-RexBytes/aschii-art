# ASCII Video

Convert any video into a square (1:1) colour ASCII-art video.

One glyph per cell, chosen by brightness, with slope-matched stroke characters
on edges, vivid per-cell colour, inner shading inside the glyphs, a soft
double glow. Output is silent — renders contain no audio track.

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

## Requirements

- Python 3.10+
- `numpy` and `Pillow` — `pip install -r requirements.txt`
- `ffmpeg` + `ffprobe` on `PATH`

## Quick start

```
python src\video_to_ascii.py input\video.mp4 output\video_ascii.mp4 --cols 180
```

Output: 1080x1080, 30 fps, silent H.264 video (no audio track).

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

## Layout

```
src\video_to_ascii.py   the converter (this is the whole project)
input\                  source videos        (git-ignored)
currents-cover\         artwork renders: preview GIF + MP4 (tracked)
```

See `AGENTS.md` for the full technique notes and working rules.

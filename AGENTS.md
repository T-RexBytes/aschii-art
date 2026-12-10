# AGENTS.md — working rules & technique notes

Instructions for any agent or developer continuing this project. Read before
changing code. The converter is a single file: `src/video_to_ascii.py`.

## Hard rules

1. **Output stays 1:1.** Canvas is square (1080x1080 by default). Cell pixel
   aspect is fixed at 9x14, so `rows = round(cols * 9/14)` for a square source;
   padding/cropping to the canvas happens once, at the end.
2. **Code plus artwork folders in git.** Source videos and scratch files must
   never be committed; they live in git-ignored folders (`input/`, `work/`).
   Each finished artwork gets its own tracked folder (e.g. `currents-cover/`)
   holding its preview GIF and rendered MP4, shown in the README gallery.
3. **Original code only.** Techniques may be borrowed and reimplemented; another
   project's source must never be copied or pasted in. Licence terms of any
   reference project must be checked before using its output.
4. **Never overwrite or delete a user's source file.** Work on copies with
   clean ASCII names in `input/` (filenames from downloaders often contain
   Unicode that breaks command lines). Verify copies by SHA256.
5. **No temp frame files.** Frames flow through pipes: ffmpeg stdout -> numpy ->
   ffmpeg stdin. Do not introduce frame dumps.
6. **Dependencies stay minimal:** numpy + Pillow + system ffmpeg. No new deps
   without a strong reason.
7. **Verify before claiming done:** probe the output (codec/size/fps/duration),
   extract frames at several timestamps, view them, and measure mean luma and
   chroma against the source frame. Numbers first, adjectives second.
8. **Silent output, always.** Renders must contain **no audio stream** — ever.
   Never map, copy or re-encode source audio. Verify with ffprobe that the
   only stream is video. (Project rule: no sound in any future work.)
9. **Git:** branch `main`, identity must be the GitHub noreply address
   (`<id>+T-RexBytes@users.noreply.github.com`) — a private email makes the
   remote reject the push (GH007). Confirm with `git status` that exactly the
   intended files are staged (code, docs, artwork-folder media only).
   **Commit messages use only three prefixes:** `feat:` (new capability or
   behaviour change), `docs:` (README/AGENTS/documentation changes),
   `ref:` (internal refactor, no behaviour change). No free-form subjects.
   Split commits by type so each message matches its contents.

## Pipeline (per frame)

```
ffmpeg decode ─► grids ─► glyph pick ─► tint/shade ─► atlas ─► glow ─► ffmpeg encode
     ▲              │            │           │
     │              │            │           └─ fine-detail inner shading
     │              │            └─ fill level vs Sobel slope stroke
     │              └─ mean colour, peak colour, luminance (rows x cols)
     └─ pass 1 first: clip-wide brightness percentiles (lo/hi), fixed for all frames
```

### 1. Sampling

- `mean` (default): Pillow BOX resize to the cell grid. Stable, but thin bright
  lines average toward grey.
- `point`: bilinear sample at cell centres (`bilinear()`). Crisp for line art,
  but can shimmer in motion — always pair with EMA smoothing.
- Colour uses a second grid: `colour_grid()` takes the **brightest pixel per
  cell**. Colour mode `mix` (default) blends 60% mean + 40% peak. Pure peak
  goes pale (brightest lines are often near-white); pure mean loses ~30% of
  chroma. Blend wins.
- Temporal smoothing: EMA over the colour grid, `state = ema*new + (1-ema)*state`,
  default 0.65. This is the anti-flicker mechanism; do not remove it.

### 2. Glyph atlas

- Every printable ASCII glyph (32–126) is pre-rendered once with a bold
  monospace font (Consolas first, then fallbacks) into a `(95, ch, cw)` array.
  A frame is then one NumPy gather: `atlas[grid]`, reshaped — no per-glyph
  drawing at runtime.
- **Ramp is measured, not guessed.** Glyphs are sorted by their actual ink
  coverage (`atlas.mean`). 12 brightness levels each own ~5 glyphs of similar
  coverage, so levels are visually distinct and glyphs within a level are
  interchangeable.
- **Hash variation:** the exact glyph inside a level is picked by a per-cell
  hash (`hash % count`, seeded RNG 14, same idea as the reference technique).
  This gives organic texture and prevents repeated-letter striping. Never go
  back to one deterministic glyph per level.

### 3. Stroke glyphs (the "ASCII art" look)

- Sobel gradient on the luminance grid -> magnitude + angle.
- The edge tangent is `(-gy, gx)`. Binned by |tx| vs |ty| into `-`, `|`, `/`, `\`.
- Applied where `mag > max(percentile(edge_pct=82), 0.05)` and the cell is
  neither near-black nor blown white. Below that, fill glyphs win.
- Near-black cells (`ln <= 0.015`) become spaces.

### 4. Tone and colour

- Normalise luminance with the fixed pass-1 percentiles, then apply `--gamma`
  (`ln ** gamma`). Gamma > 1 deepens shadows (use ~1.2 for dark line art on
  black); < 1 lifts midtones.
- Tint = saturation-push around grey: `grey + (colour - grey) * sat`, then
  damped by `(0.80 + 0.36*ln)` so dark cells stay dark but saturated.
- Reference values that work: `--sat 2.2 --bright 1.6 --gamma 1.2` for vivid
  results on dark, saturated artwork. Judge by chroma vs source, not by eye.

### 5. Inner shading

The frame's fine luminance (resized to glyph resolution) multiplies each
glyph's ink: `shade = (1-inner) + inner*(0.5 + fine_norm)`, default inner 0.45.
Detail (faces, line texture) reads *through* the letters. This is the single
biggest quality lever after colour.

### 6. Glow (two layers, additive)

Downscale 1/4 → Gaussian blur 2 → upscale, add at 0.75; repeat from that at
1/8 → blur 3, add at 0.45. Both scaled by `--glow`. Implemented with Pillow
resize+blur; keep the ratios, they are tuned.

### 7. Corner text overlay (`--corner-text "LEFT|RIGHT"`)

A word only ~3 cells tall can never be read from a character grid, so small
bright corner words are drawn as real typography:

- Detect warm (yellow-ish: `R-B > 0.10`, `G-B > 0.06`, normalised luma > 0.10)
  cells in the top 16% band, per half-frame; bounding box = extent of hits.
- Fit the largest sans-serif size that fits the box; colour = the source's own
  mean colour of detected cells, normalised.
- Composite as sharp text (x1.05) + blurred bloom (x1.3 * text_boost).
- Detection must stay stable across frames (thresholds on smoothed values).
  Verify by rendering stills at t=0 and t=end and diffing the top strip.

### 8. Encoding

- Pipe raw RGB24 into ffmpeg: `libx264 -preset medium -crf 17 -pix_fmt yuv420p
  -movflags +faststart`, mapping video only (`-map 0:v`). Output is silent by
  rule (rule 8): never add an audio stream, whatever the source contains.
- Probe first (`ffprobe`) for width/height/fps; fps comes from
  `avg_frame_rate`, not an assumption.

## Workflow for a new clip

1. Copy the source into `input/` under a clean ASCII name; SHA256-verify.
2. Probe it; note aspect (canvas logic assumes square input — for non-square,
   rows must be derived from the source aspect instead).
3. Extract stills at 0 / 25% / 50% / 75% / 100% and look at them.
4. Render stills at 2–3 densities (e.g. 120 / 160 / 180 cols) and both modes;
   pick by viewing, not by guessing. Fine line art usually wants 160–200.
5. 2-second test encode; verify streams/duration.
6. Full render; verify with ffprobe (video stream only), frame extraction,
   luma/chroma comparison against the source, and `blackdetect`.
7. Generate a small preview GIF (fps=12, half size) next to the render.
8. Keep each render in its own tracked artwork folder (e.g. `currents-cover/`)
   with its preview GIF, and link it from the README gallery table.

## Known pitfalls

- **Too dark / washed out:** usually colour averaging, not exposure. Fix colour
  mode/saturation before touching `--bright`.
- **Flicker:** EMA too low, or `point` sampling without smoothing.
- **Moiré carpet on fine patterns:** lines thinner than ~2 cells alias. Raise
  cols, or accept texture — inner shading helps most here.
- **Unreadable small text in the source:** use `--corner-text`; do not try to
  fix it with more columns (200+ makes glyphs illegible and adds black margins
  from cell rounding).
- **Cell rounding margins:** `cols*cw` may not equal the canvas width; the
  canvas is padded black. At 200 cols this shows — stay ≤180 unless cw divides
  the canvas width.
- **Windows shells:** old PowerShell has no `&&`. Use separate calls.

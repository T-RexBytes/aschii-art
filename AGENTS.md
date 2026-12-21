# AGENTS.md — working rules & technique notes

Instructions for any agent or developer continuing this project. Read before
changing code. Two converters, both thin wrappers over one renderer:

- `src/video_to_ascii.py` — video in, silent MP4 out (holds `Renderer`).
- `src/image_to_ascii.py` — picture in, animated looping GIF out.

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
10. **No up-and-down motion, ever.** Never add a hover/bob/vertical-oscillation
    effect to any render: the artwork stays locked in place and motion comes
    from glyphs and light, never from vertical displacement. (The legacy
    `--hover` in the picture converter, section 9, predates this rule — do not
    extend it to new scripts or artwork.)
11. **Git:** branch `main`, identity must be the GitHub noreply address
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

### 9. Picture converter (`src/image_to_ascii.py` → animated GIF)

- Centre-crop to a square first (cells are 9x14; a non-square picture would
  stretch). Contrast lo/hi come from that picture's own luminance percentiles.
- Render once per frame with `Renderer.render(..., phase=0..1)`. Phase drives
  two things, both periodic in `phase` so the loop closes seamlessly:
  - **laminar flow, left → right:** `f = x/gw - phase - 0.15*(y/gh)`, then
    `art *= 0.84 + 0.30*(0.5+0.5*sin(2πf))**2`. One smooth band crosses the
    picture per loop; the small row term shears it slightly so the layers slide
    past each other instead of wiping flat. No random twinkles — randomness
    reads as turbulence, which is the opposite of laminar.
  - **hover:** the whole art plate is pasted at
    `dy = round(hover * sin(2π*phase))` px on black (`--hover 14`), so the
    picture floats over its own glow. Kept vertical only; a horizontal drift
    fights the flow.
  - glow breathing is a gentle `0.88 + 0.24*(0.5+0.5*sin(2π*phase))` multiplier —
    subtle, so it does not compete with the flow.
- Trim ~0.4% off each edge (`square(trim=0.004)`): screenshot sources often
  carry a 1–2 px white border, which the glow turns into a bright side line.
- GIF writing: **one palette for the whole loop** (quantise a 3-frame montage,
  then `quantize(palette=pal)` each frame). Per-frame palettes make the glow
  flicker. `loop=0`, `disposal=1`, duration rounded to 10 ms.
- Defaults that work for a bright, detailed photo: `--cols 180 --sat 2.5
  --bright 1.12 --gamma 1.36 --edge-pct 91 --frames 36 --fps 15 --size 800
  --hover 14`.

### 10. Tree converter (`christmas-tree/tree_to_ascii.py` — staged decoration reveal)

- One representative frame (`--time`, default 3 s) supplies all detail. The
  foliage silhouette is derived per row (candidate foliage/hot pixels inside
  an expanding cone prior, robust percentile extents, median+mean smoothing,
  clipped to a cone envelope), then everything outside it becomes dark.
- Decorations are classified from the real pixels: lights (bright, low
  saturation), red (incl. shadowed bow folds: `R>G+20, R>B+14, 10<lum<130`),
  gold, other highlights, and the star above the foliage. A plain tree is
  built by normalized-blur inpainting the dilated decoration masks; the
  original pixels are kept everywhere else.
- Reveal order, all with a short brightness pulse on the newest pixels:
  1. **Lights spiral bottom → top:** each light pixel gets a helical score
     `(h*TURNS + (asin(q)+pi)/2pi)/(TURNS+1)` where `h` is height (0 bottom)
     and `q` is horizontal offset normalized by the silhouette half-width.
     The leading edge is a helix wrapping 3 times; newest lights flare
     (`exp(-age*3.5)`) and then twinkle gently.
  2. **Baubles one after another:** connected components (5 px grid BFS) of
     small red/gold/other ornaments, ordered bottom → top, each popping
     centre-out over ~0.22 s.
  3. **Bows:** large red components, bottom → top, centre-out over 0.35 s.
  4. **Star last**, centre-out with an extra warm lift so the thin outline
     survives ASCII sampling.
- Timeline (9 s @ 30 fps): fade-in 0–0.8 s, lights 0.8–4.0 s, baubles
  4.0–6.2 s, bows 6.2–7.8 s, star 7.8–8.4 s, hold/twinkle to 9 s.
- Night-photo exposure that works: `--sat 1.9 --bright 1.9 --gamma 1.0
  --glow 1.25 --edge-pct 90 --cols 180`. The crop is fitted to the square
  canvas with a 30 px margin so the star never touches the edge, on a
  near-black gradient (keep it dark enough that margins stay glyph-free).
- Verify: ffprobe (video only), stage stills at 0.5/2/3.5/5/6.5/8.8 s
  (plain → lights climbing → baubles → bows → star), final luma/chroma vs
  the source frame.

### 11. Scene generator (`christmas-tree/tree_scene.py` — procedural animated tree)

- The Deluxe scene is the current generator. Its fir uses 34 drooping branch
  whorls arranged into seven overlapping skirts, plus a dark inner cone.
- The tree stands on a black background from frame 1 — no growth, no mask,
  no photo. Everything is glyphs: points are stamped into a 90x57
  character/tint grid (depth-sorted; the front branch wins) and composited
  through the shared glyph atlas + double glow.
- The tree's near face turns left to right. An opening emerald sweep
  lights the branches while 440 depth-layered snowflakes fall.
- The four-turn garland climbs bottom to top, with a moving gold highlight
  and a red-orange border. Larger baubles appear behind its leading edge.
- Trunk: a flared brown stump shaded across its width, with vertical grain
  and knots. Front branches can cross it.
- The star flashes white, scatters falling sparks, and settles to gold. The
  flash also lights the upper foliage.
- Four shaded gift boxes bounce in left to right after the star, clear of the
  trunk.
- Timeline (13 s @ 30 fps): tree + snow + spin from 0, lights 1.0–7.2 s,
  giant star 7.7 s, gifts 9.2–11.0 s, hold to 13 s.
- Tone: `--bright 1.68 --glow 0.76 --cols 90`. No HUD or soundtrack.
- Use `--still 0,5,8.15,12.6` to preview stages without encoding.
- All MP4 entry points share the silent encoder. The destination is replaced
  only after the staged encode succeeds.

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

## Workflow for a new picture

1. Keep the original where it is; never overwrite it. Copy under a clean ASCII
   name into `input/` if the filename has Unicode.
2. Render stills at 2–3 densities with `--still`, view them, pick the density.
   180 cols is the sweet spot (cells divide 1080 exactly); 200+ leaves black
   margins and 140 loses the eyes.
3. Judge in a side-by-side against the source at ~540 px. The subject must be
   recognisable — hat, ears, eyes, nose, whiskers — not just "texture".
4. Check tone: a lit photo usually wants `--gamma 1.3–1.5` so the dark
   background stays black, and `--bright ~1.1` so highlights do not clip white.
5. Render the GIF, then verify: frame count, 10 ms-rounded delay, `loop=0`,
   file size, and per-frame delta (mean > 2/255 and ~40% of pixels moving
   means it is visibly animated, not a still).
6. Check the seam: delta frame 0 vs last should be no larger than the typical
   frame delta.
7. Check motion direction in stills at 0 / 25 / 50 / 75% of the loop: the
   bright band must move left to right, and the top content row must shift by
   the hover amplitude.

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
- **GIF glow flicker:** caused by quantising each frame with its own adaptive
  palette. Use one palette for the whole loop.
- **Picture looks stretched:** the grid assumes a square source — centre-crop
  before rendering, never resize to a square.
- **Picture too white / too flat:** the photo's highlights clip once glow is
  added. Lower `--bright` before raising `--gamma`, and push `--sat` instead.
- **Windows shells:** old PowerShell has no `&&`. Use separate calls.

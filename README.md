# ASCII Art

Convert any video or picture into square (1:1) colour ASCII art.

One glyph per cell, chosen by brightness, with slope-matched stroke characters
on edges, vivid per-cell colour, inner shading inside the glyphs, a soft
double glow. Video renders are silent — no audio track.

## GIF Showcase

<p align="center">
  <a href="currents-cover/" title="Currents Cover"><img src="currents-cover/currents-cover_preview.gif" width="31%" alt="Currents Cover"></a>
  <a href="christmas-cat/" title="Christmas Cat"><img src="christmas-cat/christmas-cat_ascii.gif" width="31%" alt="Christmas Cat"></a>
  <a href="christmas-tree/" title="Christmas Tree"><img src="christmas-tree/christmas-tree_ascii-deluxe.gif" width="31%" alt="Christmas Tree"></a>
</p>
<p align="center">
  <a href="snowman/" title="Snowman: Winter Postcard"><img src="snowman/snowman-winter-postcard.gif" width="31%" alt="Snowman: Winter Postcard"></a>
</p>

Each artwork folder holds its animated GIF. Video artworks also include the
silent MP4.

## Requirements

- Python 3.10+
- `numpy` and `Pillow` — `pip install -r requirements.txt`
- `ffmpeg` + `ffprobe` on `PATH`

## Quick start

Video:

```
python src\video_to_ascii.py input\video.mp4 output\video_ascii.mp4 --cols 180
```

Output: 1080×1080 silent H.264 video at the source frame rate.

Picture:

```
python src\image_to_ascii.py input\photo.jpg output\photo_ascii.gif --cols 180
```

Output: 800×800 looping GIF (36 frames by default) — a smooth band of light
flows left to right while the art hovers over its own glow, so it is never a
frozen frame.

To rerender the Christmas Cat snowfall, download the
[original cat GIF](https://github.com/T-RexBytes/aschii-art/blob/b34fa99/christmas-cat/christmas-cat_ascii.gif)
to `input/cat-original.gif`, then run:

```
python christmas-cat/refine_cat.py --input input/cat-original.gif --output output/christmas-cat_ascii.gif
```

Procedural winter tree (no input footage):

```
python christmas-tree/tree_scene.py output/christmas-tree_ascii-deluxe.mp4
```

Output: a 13-second, 1080×1080 silent scene at 30 fps. Use
`--still 0,5,8.15,12.6` to preview its stages.

For a staged reveal based on the original Christmas tree footage, use
`python christmas-tree/tree_to_ascii.py input/tree.mp4 output/source-tree.mp4`.
That converter's crop and masking are tuned to that clip.

Snowman winter postcard (uses a local copy of the reference photo):

```
python snowman/snowman_scene.py --input input/snowman.jpg --output output/snowman.gif
```

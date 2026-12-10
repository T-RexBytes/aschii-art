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
  <a href="chistmas-bear/" title="Christmas Bear"><img src="chistmas-bear/christmas-bear_ascii.gif" width="31%" alt="Christmas Bear"></a>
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

## License

Code (the Python converters and generators) is licensed under the
[MIT License](LICENSE-MIT).

Artwork (the GIFs and MP4s in the artwork folders) is licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE-CC-BY-4.0).
You may share and adapt it, including commercially, as long as you give
appropriate credit to T-RexBytes.

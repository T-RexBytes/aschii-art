# ASCII Art

Convert any video or picture into square (1:1) colour ASCII art.

One glyph per cell, chosen by brightness, with slope-matched stroke characters
on edges, vivid per-cell colour, inner shading inside the glyphs, a soft
double glow. Video renders are silent no audio track.

## GIF Showcase

<table align="center" border="1" cellspacing="0" cellpadding="6">
  <tr>
    <td align="center">
      <a href="currents-cover/currents-cover_preview.gif"><img src="currents-cover/currents-cover_preview.gif" width="240" alt="Currents Cover — animated ASCII GIF"></a><br>
      <a href="currents-cover/currents-cover_preview.gif"><b>Currents Cover</b></a>
    </td>
    <td align="center">
      <a href="christmas-cat/christmas-cat_ascii.gif"><img src="christmas-cat/christmas-cat_ascii.gif" width="240" alt="Christmas Cat — animated ASCII GIF"></a><br>
      <a href="christmas-cat/christmas-cat_ascii.gif"><b>Christmas Cat</b></a>
    </td>
    <td align="center">
      <a href="christmas-tree/christmas-tree_ascii-deluxe.gif"><img src="christmas-tree/christmas-tree_ascii-deluxe.gif" width="240" alt="Christmas Tree — animated ASCII GIF"></a><br>
      <a href="christmas-tree/christmas-tree_ascii-deluxe.gif"><b>Christmas Tree</b></a>
    </td>
  </tr>
  <tr>
    <td align="center">
      <a href="snowman/snowman-winter-postcard.gif"><img src="snowman/snowman-winter-postcard.gif" width="240" alt="Snowman: Winter Postcard — animated ASCII GIF"></a><br>
      <a href="snowman/snowman-winter-postcard.gif"><b>Snowman: Winter Postcard</b></a>
    </td>
    <td align="center">
      <a href="chistmas-bear/christmas-bear_ascii.gif"><img src="chistmas-bear/christmas-bear_ascii.gif" width="240" alt="Christmas Bear — animated ASCII GIF"></a><br>
      <a href="chistmas-bear/christmas-bear_ascii.gif"><b>Christmas Bear</b></a>
    </td>
    <td align="center">
      <a href="lain/lain-ascii.gif"><img src="lain/lain-ascii.gif" width="240" alt="Club Cyberia Lain — animated ASCII GIF"></a><br>
      <a href="lain/lain-ascii.gif"><b>Club Cyberia Lain</b></a>
    </td>
  </tr>
</table>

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

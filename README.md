# ASCII Video

Convert any video into a square (1:1) colour ASCII-art video.

One glyph per cell, chosen by brightness, with slope-matched stroke characters
on edges, vivid per-cell colour, inner shading inside the glyphs, a soft
double glow. Output is silent — renders contain no audio track.

## GIF Showcase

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

# Wheelie mascot film (3D)

A 12-second, 30 fps 3D film in two compositions: 1920×1080 and a vertical 1080×1920 for Shorts and Reels.
Wheelie, built as voxels from the app's own sprite, peels off the taskbar, stomps **Alt** and **Space** to open the ring,
then hops slice to slice. Each landing claims a tool: the slice lights, the tool's panel pops up and plays its action,
and the matching app window powers down and falls away. It ends on the ring, the title and a download button.

Every frame is drawn by code. Blender renders it headless and ffmpeg makes the MP4. The music and every sound effect are synthesized in Python, so there is nothing to license.
The set uses the app's Graphite (black) theme, and Wheelie's lavender is the only colour.

## Build

Needs Blender 5.2+, Node 22+, Python 3 with `numpy`, `scipy` and `Pillow`, ffmpeg, and Edge or Chrome (for the textures).

```sh
python timeline.py                      # writes timeline.json for the Node side
node build_textures.mjs                 # windows, panels, slice icons, keycaps, download button -> build/tex
blender -b --factory-startup -P scene.py -- --format wide --out build/wide.blend
blender -b --factory-startup -P scene.py -- --format tall --out build/tall.blend

# check stills first (half size, few samples), as a contact sheet
blender -b build/wide.blend -P render.py -- --frames 30,90,140,240,330 --out stills/wide --scale 50 --samples 12
python contact.py stills/wide stills/wide_sheet.jpg

# then the full film
blender -b build/wide.blend -P render.py -- --frames 1-360 --out renders/wide --samples 24
python sound.py && python encode.py master   # -14 LUFS, -1 dB true peak; prints loudness per half second
python encode.py film wide                   # -> out/wheelie-mascot-wide.mp4
```

Repeat the last steps with `tall` for the vertical cut. Every frame renders on its own, and finished frames are skipped,
so a fix only needs its range re-rendered (`--frames 100-160 --skip-existing 0`).

## Where to change things

| What | Where |
| --- | --- |
| Every event time, the hop order, the ring and window layout | `timeline.py` (the scene, textures and sound all read it) |
| Window and panel contents, and their little animations | `content` in `build_textures.mjs` |
| Wheelie's shape (same rows as `src/overlay/sprite.ts`) | `BODY`, `FEET`, `EYES`, `SMILE_PX` in `scene.py` |
| Camera moves | `cam_state` and `cam_follow` in `scene.py` |
| Music and sound effects | `sound.py` |

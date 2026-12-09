"""Render any frames of a built scene. Every frame stands on its own, so ranges can be re-rendered.

  blender -b build/wide.blend -P render.py -- --frames 1-360 --out renders/wide
  blender -b build/wide.blend -P render.py -- --frames 30,90,150 --out stills/wide --scale 50 --samples 12
"""
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = dict(zip(argv[::2], argv[1::2]))
HERE = os.path.dirname(os.path.abspath(__file__))

def parse(spec):
    out = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return out

frames = parse(opt.get("--frames", "1-360"))
out = os.path.join(HERE, opt.get("--out", "renders/full"))
skip = opt.get("--skip-existing", "1") == "1"
s = bpy.context.scene
s.render.resolution_percentage = int(opt.get("--scale", "100"))
s.eevee.taa_render_samples = int(opt.get("--samples", "32"))
s.render.image_settings.file_format = "PNG"
s.render.image_settings.color_mode = "RGB"
os.makedirs(out, exist_ok=True)
for f in frames:
    path = os.path.join(out, f"f_{f:04d}.png")
    if skip and os.path.exists(path) and os.path.getsize(path) > 0:
        continue
    s.frame_set(f)
    s.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("frame", f, flush=True)

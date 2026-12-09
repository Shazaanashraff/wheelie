"""Builds the whole 3D film in Blender and keys every object for all frames.

  blender -b --factory-startup -P scene.py -- --format wide --out build/wide.blend
  blender -b --factory-startup -P scene.py -- --format tall --out build/tall.blend

Everything is placed and timed from timeline.py. Wheelie is built from the same pixel sprite
as the app (src/overlay/sprite.ts), one glossy voxel per pixel, rounded front to back.
"""
import math
import os
import sys

import bpy
from mathutils import Euler, Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = dict(zip(argv[::2], argv[1::2]))
FORMAT = opt.get("--format", "wide")
OUT = os.path.join(HERE, opt.get("--out", f"build/{FORMAT}.blend"))
TALL = FORMAT == "tall"

# ---- helpers ---------------------------------------------------------------------
def hex_rgb(h, a=1.0):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, a)

def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

def ease_out_back(t, s=1.70158):
    t = max(0.0, min(1.0, t)) - 1
    return t * t * ((s + 1) * t + s) + 1

def lerp(a, b, t):
    return a + (b - a) * t

def vlerp(a, b, t):
    return Vector(a).lerp(Vector(b), t)

def span(f, a, b):
    return 0.0 if f <= a else 1.0 if f >= b else (f - a) / (b - a)

FRAMES = range(1, T.FRAMES + 1)

def key_every_frame(obj, fn):
    """fn(f) -> dict with any of location, rotation_euler, scale. Keys all frames, linear."""
    for f in FRAMES:
        v = fn(f)
        for path, val in v.items():
            setattr(obj, path, val)
            obj.keyframe_insert(path, frame=f)
    set_linear(obj)

def set_linear(idblock):
    ad = idblock.animation_data
    if not ad or not ad.action:
        return
    for fc in _fcurves(ad.action):
        for k in fc.keyframe_points:
            k.interpolation = "LINEAR"

def _fcurves(action):
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])):
        return list(action.fcurves)
    out = []  # Blender 5 layered actions
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                out.extend(bag.fcurves)
    return out

def key_socket(sock, values):
    """values: list of (frame, value)."""
    for f, v in values:
        sock.default_value = v
        sock.keyframe_insert("default_value", frame=f)

def principled(name, color, rough=0.35, metal=0.0, coat=0.0, emit=None, emit_strength=0.0, spec=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = hex_rgb(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Specular IOR Level"].default_value = spec
    if emit:
        b.inputs["Emission Color"].default_value = hex_rgb(emit)
    b.inputs["Emission Strength"].default_value = emit_strength
    return m

def image_emission_mat(name, path, strength=1.0, tint="#ffffff", alpha_from_image=True, seq=None):
    """Emission from an image with its alpha, plus a 'Vis' value node to fade it in and out.
    seq=(frame_count, start_frame, cyclic) plays `path` (its first frame) as an image sequence."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(path, check_existing=True)
    tex.interpolation = "Cubic"
    if seq:
        count, start, cyclic = seq
        tex.image.source = "SEQUENCE"
        iu = tex.image_user
        iu.frame_duration = count
        iu.frame_start = start
        iu.frame_offset = 0
        iu.use_cyclic = cyclic
        iu.use_auto_refresh = True
    mul = nt.nodes.new("ShaderNodeMixRGB")
    mul.blend_type = "MULTIPLY"
    mul.inputs[0].default_value = 1.0
    mul.inputs[2].default_value = hex_rgb(tint)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    em.name = "Emit"
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    vis = nt.nodes.new("ShaderNodeValue")
    vis.name = "Vis"
    vis.outputs[0].default_value = 1.0
    am = nt.nodes.new("ShaderNodeMath")
    am.operation = "MULTIPLY"
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs["Color"], mul.inputs[1])
    nt.links.new(mul.outputs[0], em.inputs["Color"])
    if alpha_from_image:
        nt.links.new(tex.outputs["Alpha"], am.inputs[0])
    else:
        am.inputs[0].default_value = 1.0
    nt.links.new(vis.outputs[0], am.inputs[1])
    nt.links.new(am.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    return m

def mesh_obj(name, verts, faces, mat=None, parent=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    if mat:
        me.materials.append(mat)
    if parent:
        ob.parent = parent
    return ob

def rounded_box(name, sx, sy, sz, bevel, mat, segments=4):
    bpy.ops.mesh.primitive_cube_add(size=1)
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = (sx, sy, sz)
    bpy.ops.object.transform_apply(scale=True)
    mod = ob.modifiers.new("Bevel", "BEVEL")
    mod.width = bevel
    mod.segments = segments
    mod.limit_method = "NONE"
    ob.data.materials.append(mat)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob

def plane(name, w, h, mat, parent=None):
    verts = [(-w / 2, -h / 2, 0), (w / 2, -h / 2, 0), (w / 2, h / 2, 0), (-w / 2, h / 2, 0)]
    ob = mesh_obj(name, verts, [(0, 1, 2, 3)], mat, parent)
    uv = ob.data.uv_layers.new()
    for i, l in enumerate(ob.data.loops):
        uv.data[i].uv = [(0, 0), (1, 0), (1, 1), (0, 1)][l.vertex_index]
    return ob

def empty(name, parent=None, loc=(0, 0, 0)):
    ob = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(ob)
    ob.location = loc
    if parent:
        ob.parent = parent
    return ob

# ---- reset -----------------------------------------------------------------------
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, T.FRAMES
scene.render.fps = T.FPS
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x, scene.render.resolution_y = (1080, 1920) if TALL else (1920, 1080)
scene.render.resolution_percentage = 100
ee = scene.eevee
ee.taa_render_samples = 32
ee.use_raytracing = True
ee.ray_tracing_method = "SCREEN"
ee.use_shadows = True
ee.use_fast_gi = True
scene.view_settings.view_transform = "Standard"
scene.view_settings.exposure = 0.0

world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = hex_rgb("#000000")
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.0

# ---- materials -------------------------------------------------------------------
M_BODY = principled("WheelieBody", T.ACCENT, rough=0.28, coat=0.6, spec=0.6)
M_HI = principled("WheelieHighlight", T.HIGHLIGHT, rough=0.25, coat=0.6, spec=0.6)
M_SHADE = principled("WheelieShade", T.SHADE, rough=0.3, coat=0.6, spec=0.6)
M_INK = principled("WheelieInk", T.INK, rough=0.15, coat=1.0, spec=0.8)
M_FLOOR = principled("Floor", "#050505", rough=0.12, coat=0.0, spec=0.6)
M_GLASS = principled("BlackGlass", "#0c0c0c", rough=0.08, coat=1.0, spec=0.7)
M_HUB = principled("Hub", "#111111", rough=0.18, coat=1.0, spec=0.6)
M_TITLE = principled("Title", "#f2f2f2", rough=0.25, coat=0.5, emit="#ffffff", emit_strength=0.25)
M_SUB = principled("Sub", "#9a9a9a", rough=0.4, emit="#9a9a9a", emit_strength=0.2)
M_ACCENT_GLOW = principled("AccentGlow", T.ACCENT, rough=0.3, emit=T.ACCENT, emit_strength=0.0)

# ---- floor -------------------------------------------------------------------------
floor = plane("Floor", 80, 80, M_FLOOR)

# ---- the ring ---------------------------------------------------------------------
ring = empty("Ring")
slice_objs, slice_mats, decal_mats, rim_mats = [], [], [], []
n = len(T.TOOLS)
seg = 2 * math.pi / n
gap = math.radians(T.RING_GAP_DEG)
STEPS = 16
for i, (tid, label) in enumerate(T.TOOLS):
    a0 = T.slice_angle(i) + seg / 2 - gap / 2
    a1 = T.slice_angle(i) - seg / 2 + gap / 2
    verts, faces = [], []
    for z in (0.0, T.SLICE_DEPTH):
        for s in range(STEPS + 1):
            a = lerp(a0, a1, s / STEPS)
            verts.append((T.RING_R_IN * math.cos(a), T.RING_R_IN * math.sin(a), z))
            verts.append((T.RING_R_OUT * math.cos(a), T.RING_R_OUT * math.sin(a), z))
    k = 2 * (STEPS + 1)
    for s in range(STEPS):
        i0, o0, i1, o1 = 2 * s, 2 * s + 1, 2 * s + 2, 2 * s + 3
        faces.append((i0 + k, o0 + k, o1 + k, i1 + k))     # top
        faces.append((i0, i1, o1, o0))                     # bottom
        faces.append((o0, o1, o1 + k, o0 + k))             # outer wall
        faces.append((i0, i0 + k, i1 + k, i1))             # inner wall
    faces.append((0, 1, 1 + k, 0 + k))
    last = 2 * STEPS
    faces.append((last, last + k, last + 1 + k, last + 1))
    mat = principled(f"Slice_{tid}", "#101010", rough=0.14, coat=1.0, emit=T.ACCENT, emit_strength=0.0, spec=0.6)
    ob = mesh_obj(f"Slice_{tid}", verts, faces, mat, ring)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.035
    bev.segments = 3
    bev.limit_method = "ANGLE"
    slice_objs.append(ob)
    slice_mats.append(mat)
    rim_m = principled(f"Rim_{tid}", "#000000", rough=0.4, emit=T.ACCENT, emit_strength=0.0)
    rv, rf = [], []
    for s2 in range(STEPS + 1):
        a = lerp(a0 - 0.01, a1 + 0.01, s2 / STEPS)
        for r2 in (T.RING_R_OUT - 0.05, T.RING_R_OUT + 0.005):
            rv.append((r2 * math.cos(a), r2 * math.sin(a), T.SLICE_DEPTH + 0.006))
    for s2 in range(STEPS):
        rf.append((2 * s2, 2 * s2 + 1, 2 * s2 + 3, 2 * s2 + 2))
    rim = mesh_obj(f"Rim_{tid}", rv, rf, rim_m, ob)
    rim_mats.append(rim_m)
    # icon + label decal on top of the slice, upright as seen from the front (like the app)
    dm = image_emission_mat(f"Decal_{tid}", os.path.join(HERE, f"build/tex/slice_{tid}.png"), strength=0.0, tint="#ffffff")
    cx, cy = T.slice_centre(i)
    d = plane(f"Decal_{tid}", 0.95, 0.95, dm, ring)
    d.location = (cx, cy, T.SLICE_DEPTH + 0.004)
    decal_mats.append(dm)

hub_top = T.SLICE_DEPTH + 0.06
bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=T.HUB_R, depth=hub_top, location=(0, 0, hub_top / 2))
hub = bpy.context.active_object
hub.name = "Hub"
hub.data.materials.append(M_HUB)
hub.parent = ring
hb = hub.modifiers.new("Bevel", "BEVEL")
hb.width = 0.03
hb.segments = 3
# dashed orbit around the hub, like the app's .hub-orbit
orbit = empty("HubOrbit", ring)
for j in range(40):
    a = j / 40 * 2 * math.pi
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0.98 * math.cos(a), 0.98 * math.sin(a), hub_top + 0.005))
    c = bpy.context.active_object
    c.scale = (0.012, 0.045, 0.01)
    c.rotation_euler = (0, 0, a)
    c.data.materials.append(M_ACCENT_GLOW)
    c.parent = orbit

# ---- floating app windows ----------------------------------------------------------
win_objs, win_screens, win_screen_mats = [], [], []
WW, WH = 1.36, 1.0
for i, (tid, label) in enumerate(T.TOOLS):
    x, y, z, rz, sc = T.WINDOWS[i]
    root = empty(f"Win_{tid}", loc=(x, y, z))
    root.rotation_euler = (math.radians(90), 0, math.radians(rz))
    root.scale = (sc, sc, sc)
    slab = rounded_box(f"WinSlab_{tid}", WW + 0.06, WH + 0.06, 0.05, 0.03, M_GLASS)
    slab.parent = root
    slab.location = (0, 0, -0.03)
    sm = image_emission_mat(f"Screen_{tid}", os.path.join(HERE, f"build/tex/idle_{tid}/f_0001.png"), strength=1.1,
                            seq=(30, 1 - i * 4, True))
    scr = plane(f"Screen_{tid}", WW, WH, sm, root)
    scr.location = (0, 0, 0.0)
    # Rotating +90 about X turns the screen's +Z normal to -Y, toward the camera side.
    root.rotation_euler = (math.radians(90), 0, math.radians(rz))
    win_objs.append(root)
    win_screens.append(scr)
    win_screen_mats.append(sm)

# ---- the taskbar with one icon per separate app, and the tray ------------------------
bar = empty("Taskbar", loc=(0, T.TASKBAR_Y, 0.0))
bar_slab = rounded_box("TaskbarSlab", 6.8, 0.95, 0.08, 0.04, M_GLASS)
bar_slab.parent = bar
bar_slab.location = (0, 0, 0.04)
tile_mats = []
for i, (tid, label) in enumerate(T.TOOLS):
    tx = -3.0 + i * 0.62
    tile = rounded_box(f"Tile_{tid}", 0.5, 0.5, 0.03, 0.08, M_HUB)
    tile.parent = bar
    tile.location = (tx, 0, 0.095)
    tm = image_emission_mat(f"TileIcon_{tid}", os.path.join(HERE, f"build/tex/slice_{tid}.png"), strength=1.2, tint="#d8d8d8")
    ic = plane(f"TileIcon_{tid}", 0.5, 0.5, tm, bar)
    ic.location = (tx, 0, 0.112)
    tile_mats.append(tm)

# ---- the Alt and Space keycaps (Graphite keys, white legends, lavender glow when pressed) ----
M_KEY = principled("Keycap", "#1f1f1f", rough=0.32, coat=0.8, spec=0.5)
keycaps = []
for name, (kx, ky, kw, krz) in (("alt", T.ALT_KEY), ("space", T.SPACE_KEY)):
    root = empty(f"Key_{name}", loc=(kx, ky, 0.0))
    root.rotation_euler = (0, 0, math.radians(krz))
    cap = rounded_box(f"Keycap_{name}", kw, 0.78, T.KEY_H, 0.07, M_KEY)
    cap.parent = root
    cap.location = (0, 0, T.KEY_H / 2)
    lm = image_emission_mat(f"Legend_{name}", os.path.join(HERE, f"build/tex/key_{name}.png"), strength=1.4)
    leg = plane(f"Legend_{name}", kw, 0.78, lm, root)
    leg.location = (0, 0, T.KEY_H + 0.003)
    gm = principled(f"KeyGlow_{name}", "#000000", rough=0.5, emit=T.ACCENT, emit_strength=0.0)
    glow_pl = plane(f"KeyGlow_{name}", kw + 0.16, 0.94, gm, root)
    glow_pl.location = (0, 0, 0.004)
    keycaps.append((name, root, lm, gm))

# ---- tool panels that pop up beside Wheelie when it claims a slice ----------------------
PANEL_W = WW * 0.62
panels = []
for i, (tid, label) in enumerate(T.TOOLS):
    a = T.slice_angle(i) + math.radians(24)
    proot = empty(f"Panel_{tid}", loc=(2.25 * math.cos(a), 2.25 * math.sin(a), 1.05))
    slab = rounded_box(f"PanelSlab_{tid}", PANEL_W + 0.05, PANEL_W * WH / WW + 0.05, 0.04, 0.025, M_GLASS)
    slab.parent = proot
    slab.location = (0, 0, -0.025)
    k_land = T.land(T.HOP_ORDER.index(i))
    pm = image_emission_mat(f"PanelScreen_{tid}", os.path.join(HERE, f"build/tex/panel_{tid}/f_0001.png"), strength=1.15,
                            seq=(24, k_land - 1, False))
    ps = plane(f"PanelScreen_{tid}", PANEL_W, PANEL_W * WH / WW, pm, proot)
    proot.scale = (0, 0, 0)
    panels.append(proot)

# ---- Wheelie: voxels from the app's sprite ----------------------------------------
BODY = [
    "....1111....",
    "..11111111..",
    ".1311111111.",
    ".1311111111.",
    "111111111111",
    "111111111111",
    "111111111111",
    "111111111114",
    "111111111144",
    ".1111111144.",
]
FEET = ".11......11."
EYES = {"left": 3, "right": 8, "top": 5}
SMILE_PX = [(4, 7), (7, 7), (5, 8), (6, 8)]
V = 0.06                       # voxel size
ROWS = len(BODY) + 1

# Root at the feet: rig = position/yaw, body = squash/stretch and the peel hinge.
rig = empty("WheelieRig")
body = empty("WheelieBody", rig)

bpy.ops.mesh.primitive_cube_add(size=V * 0.96)
vox_mesh = bpy.context.active_object.data
vox_mesh.name = "Voxel"
bpy.data.objects.remove(bpy.context.active_object)

def vox(name, col, row, depth, mat, parent):
    ob = bpy.data.objects.new(name, vox_mesh)
    bpy.context.collection.objects.link(ob)
    ob.parent = parent
    x = (col - (len(BODY[0]) - 1) / 2) * V
    z = (ROWS - 1 - row) * V + V / 2
    ob.location = (x, depth * V, z)
    ob.material_slots[0].link = "OBJECT"
    ob.material_slots[0].material = mat
    return ob

# All voxels share one mesh with one material slot; each object sets its own material.
vox_mesh.materials.append(M_BODY)

voxels = []   # (obj, depth_index_from_front, is_front)
for row, line in enumerate(BODY):
    cols = [c for c, ch in enumerate(line) if ch != "."]
    a, b = min(cols), max(cols)
    cx = (a + b) / 2
    half_w = (b - a + 1) / 2
    depth_half = max(1.0, half_w * 0.62)
    for col in cols:
        u = (col - cx) / half_w
        reach = depth_half * math.sqrt(max(0.0, 1 - u * u * 0.85))
        dmax = max(0, int(round(reach)))
        for k in range(-dmax, dmax + 1):
            exposed = k in (-dmax, dmax) or col in (a, b) or row == 0 or BODY[row - 1][col] == "." or row == len(BODY) - 1
            if not exposed:
                continue
            ch = line[col]
            front = k == -dmax
            mat = M_HI if (ch == "3" and front) else M_SHADE if ch == "4" else M_BODY
            ob = vox(f"Vox_{row}_{col}_{k}", col, row, k, mat, body)
            voxels.append((ob, k + dmax, front, row, col))

# feet
foot_objs = []
for col, ch in enumerate(FEET):
    if ch == ".":
        continue
    for k in (-1, 0, 1):
        ob = vox(f"Foot_{col}_{k}", col, len(BODY), k, M_BODY, body)
        foot_objs.append(ob)

# front depth per (row, col), for placing the face on the surface
front_y = {}
for ob, di, front, row, col in voxels:
    if front:
        front_y[(row, col)] = ob.location.y

def face_px(name, col, row, mat):
    ob = bpy.data.objects.new(name, vox_mesh)
    bpy.context.collection.objects.link(ob)
    ob.parent = body
    x = (col - (len(BODY[0]) - 1) / 2) * V
    z = (ROWS - 1 - row) * V + V / 2
    ob.location = (x, front_y.get((row, col), -3 * V) - V * 0.32, z)
    ob.scale = (1.0, 0.45, 1.0)
    ob.material_slots[0].link = "OBJECT"
    ob.material_slots[0].material = mat
    return ob

eyes = []
for side in ("left", "right"):
    c = EYES[side]
    eye = empty(f"Eye_{side}", body)
    x = (c - (len(BODY[0]) - 1) / 2) * V
    zc = (ROWS - 1 - EYES["top"]) * V        # between the two eye pixels
    eye.location = (x, 0, zc)
    for r in (EYES["top"], EYES["top"] + 1):
        p = face_px(f"EyePx_{side}_{r}", c, r, M_INK)
        p.parent = eye
        p.location = (0, front_y.get((r, c), -3 * V) - V * 0.32, (ROWS - 1 - r) * V + V / 2 - zc)
    eyes.append(eye)
smile = [face_px(f"Smile_{c}_{r}", c, r, M_INK) for c, r in SMILE_PX]

# ---- title -----------------------------------------------------------------------
FONT = "C:/Windows/Fonts/segoeuib.ttf"
FONT_SUB = "C:/Windows/Fonts/seguisb.ttf"
def text(name, body_text, size, mat, font, extrude):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body_text
    if os.path.exists(font):
        cu.font = bpy.data.fonts.load(font, check_existing=True)
    cu.size = size
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.extrude = extrude
    cu.bevel_depth = extrude * 0.25
    cu.bevel_resolution = 3
    ob = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(ob)
    ob.data.materials.append(mat)
    return ob

title_root = empty("TitleRoot")
title = text("Title", "Wheelie", 0.95 if not TALL else 1.05, M_TITLE, FONT, 0.06)
title.parent = title_root
sub = text("Subtitle", "Hold Alt + Space", 0.26 if not TALL else 0.3, M_SUB, FONT_SUB, 0.012)
sub.parent = title_root
sub.location = (0, -0.78, 0)
M_PILL = principled("Pill", T.ACCENT, rough=0.3, coat=0.8, emit=T.ACCENT, emit_strength=0.6)
pill = empty("Download", title_root)
pill.location = (0, -1.5, 0)
pill_body = rounded_box("PillBody", 2.75, 0.52, 0.1, 0.25, M_PILL, segments=8)
pill_body.parent = pill
dl_m = image_emission_mat("DownloadLabel", os.path.join(HERE, "build/tex/download.png"), strength=1.6)
dl = plane("DownloadLabel", 2.6, 0.52, dl_m, pill)
dl.location = (0, 0, 0.056)

# ---- lights (kept out of the glossy screens) -------------------------------------
def area(name, loc, rot, size, energy, color="#ffffff", spec=0.15):
    li = bpy.data.lights.new(name, "AREA")
    li.size = size
    li.energy = energy
    li.color = hex_rgb(color)[:3]
    li.specular_factor = spec
    ob = bpy.data.objects.new(name, li)
    bpy.context.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot
    return ob

# Big soft lights shape everything but leave no reflections: on glossy black they print
# white squares. A small round light gives Wheelie its highlights instead.
area("Key", (-3.5, -4.5, 6.5), (math.radians(40), 0, math.radians(-35)), 6, 900, "#ffffff", 0.0)
area("Rim", (3.0, 5.0, 3.5), (math.radians(-60), 0, math.radians(150)), 4, 500, "#ffffff", 0.0)
area("Fill", (5.5, -3.0, 2.0), (math.radians(70), 0, math.radians(60)), 5, 150, "#ffffff", 0.0)
glint = bpy.data.lights.new("Glint", "POINT")
glint.energy = 60
glint.shadow_soft_size = 0.08
glint.diffuse_factor = 0.0
glint_ob = bpy.data.objects.new("Glint", glint)
bpy.context.collection.objects.link(glint_ob)

# ---- animation -------------------------------------------------------------------
tray = Vector((T.TRAY_X, T.TASKBAR_Y, 0.11))
slice_top = T.SLICE_DEPTH
def slice_pos(s):
    x, y = T.slice_centre(s)
    return Vector((x, y, slice_top))
hub_pos = Vector((0, 0, hub_top))

def key_top(key):
    x, y = key[0], key[1]
    return Vector((x, y, T.KEY_H - T.KEY_PRESS))
alt_p, space_p = key_top(T.ALT_KEY), key_top(T.SPACE_KEY)

# every hop: (take-off, landing, from, to, arc height, spins)
HOPS = [(T.ALT_TAKEOFF, T.ALT_LAND, tray, alt_p, 0.55, False),
        (T.SPACE_TAKEOFF, T.SPACE_LAND, alt_p, space_p, 0.6, False)]
prev = space_p
for k, s_ in enumerate(T.HOP_ORDER):
    HOPS.append((T.takeoff(k), T.land(k), prev, slice_pos(s_), 0.95 if k == 0 else 0.6, False))
    prev = slice_pos(s_)
HOPS.append((T.HUB_JUMP, T.HUB_LAND, prev, hub_pos, 0.85, True))

def arc(a, b, t, h):
    p = a.lerp(b, t)
    p.z += 4 * h * t * (1 - t)
    return p

def squash(s):
    return Vector((1 / s ** 0.5, 1 / s ** 0.5, s))

def hero_state(f):
    """Returns (location, yaw_override or None, scale, hinge_rx)."""
    sq = Vector((1, 1, 1))
    if f < T.PEEL:
        return tray.copy(), None, sq, math.radians(-90)
    if f < T.POP:
        t = span(f, T.PEEL, T.POP)
        hinge = math.radians(-90) * (1 - ease_out_back(t, 2.2))
        lift = 0.35 * math.sin(math.pi * smooth(t))
        return tray + Vector((0, 0, lift)), None, sq, hinge
    if f < HOPS[0][0]:
        t = span(f, T.POP, T.POP + 6)        # pop: squash, then crouch for the first hop
        s = 1 + 0.25 * math.sin(t * math.pi) * (1 - t)
        return tray.copy(), None, squash(s if f < HOPS[0][0] - 2 else 0.82), 0.0
    for i, (t0, t1, a, b, h, spins) in enumerate(HOPS):
        nxt = HOPS[i + 1][0] if i + 1 < len(HOPS) else None
        if t0 <= f < t1:
            t = span(f, t0, t1)
            stretch = 1 + (0.22 if spins else 0.18) * math.sin(math.pi * t)
            return arc(a, b, t, h), (2 * math.pi * smooth(t) if spins else None), squash(stretch), 0.0
        if f >= t1 and (nxt is None or f < nxt):
            t = span(f, t1, t1 + (8 if nxt is None else 6))
            s = 1 - (0.3 if nxt is None else 0.28) * math.sin(math.pi * t)
            if nxt is not None and f >= nxt - 2:
                s = 0.82                   # anticipate the next jump
            if nxt is None:
                s *= 1 + 0.015 * math.sin((f - t1) / 9)
            return b.copy(), None, squash(s), 0.0
    return hub_pos.copy(), None, sq, 0.0

# ---- camera ------------------------------------------------------------------------
cam_data = bpy.data.cameras.new("Cam")
cam_data.sensor_width = 36
cam_data.dof.use_dof = True
cam = bpy.data.objects.new("Cam", cam_data)
bpy.context.collection.objects.link(cam)
scene.camera = cam
focus = empty("Focus")
cam_data.dof.focus_object = focus

LENS_K = 0.74 if TALL else 1.0   # tall frames are narrow: widen so the action still fits

def hero_angle(f):
    loc = hero_state(f)[0]
    return math.atan2(loc.y, loc.x)

def cam_follow(f):
    # orbit just outside the ring, trailing Wheelie, at its height
    angs = [hero_angle(g) for g in range(max(T.FIRST_HOP, f - 8), min(T.HUB_JUMP, f + 8) + 1)]
    sx = sum(math.cos(a) for a in angs)
    sy = sum(math.sin(a) for a in angs)
    a = math.atan2(sy, sx)
    r = 5.6 if not TALL else 6.1
    camang = a - math.radians(28)
    pos = Vector((r * math.cos(camang), r * math.sin(camang), 1.55 if not TALL else 1.9))
    tgt = hero_state(f)[0] * 0.75 + Vector((0, 0, 0.35))
    return pos, tgt, 38

if TALL:
    FINAL = (Vector((0.0, -6.9, 8.3)), Vector((0.0, -1.55, 0.0)), 50)
    TITLE_AT = Vector((0.0, -3.45, 1.05))
else:
    FINAL = (Vector((1.5, -8.0, 7.4)), Vector((1.75, -0.3, 0.1)), 40)
    TITLE_AT = Vector((4.35, -0.7, 1.35))

def cam_state(f):
    """(position, target, lens, fstop)"""
    shotA0 = (Vector((T.TRAY_X + 1.2, T.TASKBAR_Y - 3.2, 1.3)), tray + Vector((-0.4, 0, 0.2)), 45)
    shotA1 = (Vector((T.TRAY_X + 0.8, T.TASKBAR_Y - 2.6, 0.95)), tray + Vector((0, 0, 0.4)), 45)
    # the keys: tray, Alt and Space in one shot, the ring opening behind them
    keys = ((Vector((5.9, -6.6, 2.1)), Vector((2.6, -2.2, 0.35)), 32) if not TALL
            else (Vector((5.6, -7.4, 3.0)), Vector((3.35, -2.4, 0.3)), 34))
    if f <= T.POP:
        t = smooth(span(f, 1, T.POP))
        p, g, l = vlerp(shotA0[0], shotA1[0], t), vlerp(shotA0[1], shotA1[1], t), shotA0[2]
        return p, g, l, 2.0
    if f <= T.SPACE_LAND:
        t = smooth(span(f, T.POP + 2, T.ALT_LAND))
        return vlerp(shotA1[0], keys[0], t), vlerp(shotA1[1], keys[1], t), lerp(shotA1[2], keys[2], t), lerp(2.0, 3.5, t)
    if f <= T.HUB_JUMP:
        fp, fg, fl = cam_follow(f)
        t = smooth(span(f, T.SPACE_LAND + 2, T.FIRST_HOP + 22))
        return vlerp(keys[0], fp, t), vlerp(keys[1], fg, t), lerp(keys[2], fl, t), lerp(3.5, 2.8, t)
    # hub jump, then pull back to the final framing
    fp, fg, fl = cam_follow(T.HUB_JUMP)
    hub_shot = (Vector((0.6, -5.0, 2.6)) if not TALL else Vector((0.4, -6.0, 3.4)), hub_pos + Vector((0, 0, 0.4)), 40)
    if f <= T.PULL_BACK:
        t = smooth(span(f, T.HUB_JUMP, T.HUB_LAND + 6))
        g = vlerp(fg, hub_shot[1], t)
        g.z += 0.55 * max(0.0, hero_state(f)[0].z - hub_top)   # keep the big jump in frame
        return vlerp(fp, hub_shot[0], t), g, lerp(fl, hub_shot[2], t), 2.8
    t = smooth(span(f, T.PULL_BACK, T.TITLE + 10))
    p = vlerp(hub_shot[0], FINAL[0], t)
    g = vlerp(hub_shot[1], FINAL[1], t)
    # slow push-in to the end
    drift = span(f, T.TITLE + 10, T.FRAMES) * 0.06
    p = p.lerp(g, drift)
    return p, g, lerp(hub_shot[2], FINAL[2], t), lerp(2.8, 6.0, t)

def look_at(pos, tgt):
    d = (tgt - pos).normalized()
    return d.to_track_quat("-Z", "Y").to_euler()

cam_fill = area("CamFill", (0.6, 0.5, 0.0), (0, 0, 0), 2.5, 140, "#ffffff", 0.05)
cam_fill.parent = cam
cam_fill.data.specular_factor = 0.0
glint_ob.parent = cam
glint_ob.location = (-1.2, 1.4, 0.0)

for f in FRAMES:
    p, g, l, fs = cam_state(f)
    cam.location = p
    cam.rotation_euler = look_at(p, g)
    cam_data.lens = l * LENS_K
    cam_data.dof.aperture_fstop = fs
    cam.keyframe_insert("location", frame=f)
    cam.keyframe_insert("rotation_euler", frame=f)
    cam_data.keyframe_insert("lens", frame=f)
    cam_data.dof.keyframe_insert("aperture_fstop", frame=f)
    hl = hero_state(f)[0]
    focus.location = hl + Vector((0, 0, 0.4)) if f < T.PULL_BACK + 20 else hl.lerp(TITLE_AT, 0.45)
    focus.keyframe_insert("location", frame=f)
set_linear(cam)
set_linear(cam_data)
set_linear(focus)

# Wheelie: position, yaw toward the camera, squash and the peel hinge
for f in FRAMES:
    loc, spin, sq, hinge = hero_state(f)
    cp = cam_state(f)[0]
    yaw = math.atan2(cp.y - loc.y, cp.x - loc.x) + math.pi / 2   # local -Y faces the camera
    if f < T.POP:
        yaw = 0.0
    if spin is not None:
        yaw += spin
    rig.location = loc
    rig.rotation_euler = (0, 0, yaw)
    body.scale = sq
    body.rotation_euler = (hinge, 0, 0)
    for prop, ob in (("location", rig), ("rotation_euler", rig), ("scale", body), ("rotation_euler", body)):
        ob.keyframe_insert(prop, frame=f)
set_linear(rig)
set_linear(body)
# keep the yaw continuous so it never spins the long way round
for fc in _fcurves(rig.animation_data.action):
    if fc.data_path == "rotation_euler" and fc.array_index == 2:
        prev = None
        for kp in fc.keyframe_points:
            v = kp.co.y
            if prev is not None:
                while v - prev > math.pi:
                    v -= 2 * math.pi
                while v - prev < -math.pi:
                    v += 2 * math.pi
            kp.co.y = v
            kp.handle_left.y = kp.handle_right.y = v
            prev = v

# voxels: a flat sticker until the pop, then they pop in from front to back
FLAT_Y = -0.5 * V
for ob, di, front, row, col in voxels:
    start = T.POP + di * 1.6 + (row % 3) * 0.6
    if front:
        y_real = ob.location.y
        for fr, y in ((1, FLAT_Y), (T.POP, FLAT_Y), (T.POP + 4, y_real)):
            ob.location.y = y
            ob.keyframe_insert("location", index=1, frame=fr)
        ob.scale = (1, 1, 1)
        ob.keyframe_insert("scale", frame=1)
    else:
        for fr, s in ((1, 0.0), (start, 0.0), (start + 3, 1.18), (start + 6, 1.0)):
            ob.scale = (s, s, s)
            ob.keyframe_insert("scale", frame=fr)
for ob in foot_objs:
    for fr, s in ((1, 0.0), (T.POP, 0.0), (T.POP + 4, 1.15), (T.POP + 7, 1.0)):
        ob.scale = (s, s, s)
        ob.keyframe_insert("scale", frame=fr)

# eyes: look around after the pop, blink on the beats in timeline.BLINK
for eye in eyes:
    base = eye.location.copy()
    eye_front = min(c.location.y for c in eye.children) + V * 0.32
    for fr, y in ((1, FLAT_Y - eye_front), (T.POP, FLAT_Y - eye_front), (T.POP + 4, 0.0)):
        eye.location.y = y
        eye.keyframe_insert("location", index=1, frame=fr)
    keys = [(1, 0), (T.POP + 8, 0), (T.POP + 12, -1), (T.POP + 20, -1), (T.POP + 24, 1), (T.POP + 32, 1), (T.POP + 36, 0)]
    for fr, dx in keys:
        eye.location.x = base.x + dx * V
        eye.keyframe_insert("location", index=0, frame=fr)
    blinks = [T.POP + 2] + T.BLINK
    eye.scale = (1, 1, 1)
    eye.keyframe_insert("scale", frame=1)
    for b in blinks:
        for fr, s in ((b - 1, 1), (b + 1, 0.12), (b + 3, 0.12), (b + 5, 1)):
            eye.scale = (1, 1, s)
            eye.keyframe_insert("scale", frame=fr)
for p in smile:
    for fr, s in ((1, 0), (T.SMILE, 0), (T.SMILE + 3, 1.2), (T.SMILE + 6, 1)):
        p.scale = (s, 0.45 * (s > 0), s)
        p.keyframe_insert("scale", frame=fr)

# ring: slices bloom out of the centre, then light up as Wheelie lands on each
for i, ob in enumerate(slice_objs):
    order = (i - T.HOP_ORDER[0]) % n
    st = T.RING_IN + order * 2
    for fr, s in ((1, 0.0), (st, 0.0), (st + 5, 1.06), (st + 9, 1.0)):
        ob.scale = (s, s, 1.0 if s > 0 else 0.0)
        ob.keyframe_insert("scale", frame=fr)
hub.scale = (0, 0, 0)
hub.keyframe_insert("scale", frame=1)
for fr, s in ((T.RING_IN - 4, 0.0), (T.RING_IN + 2, 1.08), (T.RING_IN + 6, 1.0)):
    hub.scale = (s, s, s if s else 0)
    hub.keyframe_insert("scale", frame=fr)
for fr, s in ((1, 0.0), (T.RING_IN, 0.0), (T.RING_IN + 8, 1.0)):
    orbit.scale = (s, s, s)
    orbit.keyframe_insert("scale", frame=fr)
orbit.rotation_euler = (0, 0, 0)
orbit.keyframe_insert("rotation_euler", frame=1)
orbit.rotation_euler = (0, 0, -math.radians(60))
orbit.keyframe_insert("rotation_euler", frame=T.FRAMES)
set_linear(orbit)

# decals fade with the slice bloom (dim), and flare on the landing
glow = M_ACCENT_GLOW.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
key_socket(glow, [(1, 0.0), (T.RING_IN, 0.0), (T.RING_IN + 8, 0.6), (T.HUB_LAND, 0.6), (T.HUB_LAND + 3, 4.0), (T.HUB_LAND + 14, 1.2)])

for k, s in enumerate(T.HOP_ORDER):
    L = T.land(k)
    es = slice_mats[s].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    key_socket(es, [(1, 0.0), (L - 1, 0.0), (L, 1.6), (L + 8, 0.0), (T.HUB_LAND, 0.0), (T.HUB_LAND + 3, 0.6), (T.HUB_LAND + 12, 0.0)])
    rs = rim_mats[s].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    key_socket(rs, [(1, 0.0), (L - 1, 0.0), (L, 12.0), (L + 10, 3.0), (T.HUB_LAND, 3.0), (T.HUB_LAND + 3, 9.0), (T.HUB_LAND + 14, 3.0)])
    vis = decal_mats[s].node_tree.nodes["Vis"].outputs[0]
    emit = decal_mats[s].node_tree.nodes["Emit"].inputs["Strength"]
    key_socket(vis, [(1, 0.0), (T.RING_IN + 6, 0.0), (T.RING_IN + 12, 1.0)])
    key_socket(emit, [(1, 0.18), (L - 1, 0.18), (L, 5.0), (L + 10, 1.6)])

# windows: drift, then power down like an old screen and fall away when their tool is claimed
fall_g = 0.012
for k, s in enumerate(T.HOP_ORDER):
    root, scr, sm = win_objs[s], win_screens[s], win_screen_mats[s]
    L = T.land(k)
    pd, fl = L + T.POWER_DOWN, L + T.FALL
    base = root.location.copy()
    rot0 = root.rotation_euler.copy()
    sc0 = root.scale.copy()
    ph = s * 1.7
    tumble = Vector(((-1) ** s * 0.06, 0.04, (-1) ** (s + 1) * 0.05))
    for f in FRAMES:
        if f < fl:
            loc = base + Vector((0, 0, 0.05 * math.sin(f / 22 + ph)))
            rot = rot0
            sc = sc0
        else:
            t = f - fl
            loc = base + Vector((0, 0.01 * t, -fall_g * t * t))
            rot = Euler((rot0.x + tumble.x * t, rot0.y + tumble.y * t, rot0.z + tumble.z * t))
            shrink = max(0.0, 1 - t / 26)
            sc = sc0 * shrink
        root.location, root.rotation_euler, root.scale = loc, rot, sc
        root.keyframe_insert("location", frame=f)
        root.keyframe_insert("rotation_euler", frame=f)
        root.keyframe_insert("scale", frame=f)
    set_linear(root)
    # screen: CRT collapse to a line, then to a dot
    for fr, sx, sy in ((1, 1, 1), (pd, 1, 1), (pd + 3, 1.0, 0.02), (pd + 6, 0.0, 0.02)):
        scr.scale = (sx, sy, 1)
        scr.keyframe_insert("scale", frame=fr)
    st = sm.node_tree.nodes["Emit"].inputs["Strength"]
    key_socket(st, [(1, 1.1), (pd, 1.1), (pd + 2, 5.0), (pd + 6, 0.0)])
    # its taskbar icon goes dark too
    tv = tile_mats[s].node_tree.nodes["Emit"].inputs["Strength"]
    key_socket(tv, [(1, 1.2), (pd, 1.2), (pd + 4, 0.0)])

# the empty taskbar sinks away once the ring is complete
for f in FRAMES:
    t = span(f, T.HUB_LAND, T.HUB_LAND + 24)
    bar.location = (0, T.TASKBAR_Y - 0.4 * smooth(t), -0.6 * smooth(t) ** 2)
    s = 1 - smooth(span(f, T.HUB_LAND + 8, T.HUB_LAND + 26))
    bar.scale = (s, s, s)
    bar.keyframe_insert("location", frame=f)
    bar.keyframe_insert("scale", frame=f)
set_linear(bar)

# title: pops up where the taskbar was (tall) or beside the ring (wide), facing the camera
title_root.location = TITLE_AT
tc = title_root.constraints.new("TRACK_TO")
tc.target = cam
tc.track_axis = "TRACK_Z"
tc.up_axis = "UP_Y"
for ob, start in ((title, T.TITLE), (sub, T.SUBTITLE)):
    for fr, s in ((1, 0.0), (start, 0.0), (start + 6, 1.12), (start + 11, 1.0)):
        ob.scale = (s, s, s)
        ob.keyframe_insert("scale", frame=fr)

# keycaps: drop in, Alt goes down under Wheelie and stays held, Space opens the ring,
# both release, then sink away
for name, root, lm, gm in keycaps:
    land_f = T.ALT_LAND if name == "alt" else T.SPACE_LAND
    base = root.location.copy()
    for f in FRAMES:
        z = 0.0
        if f < T.KEYS_DOWN:
            t = span(f, T.KEYS_IN, T.KEYS_DOWN)
            z = 2.6 * (1 - t * t)
        elif f < T.KEYS_DOWN + 4:
            z = 0.05 * math.sin(math.pi * span(f, T.KEYS_DOWN, T.KEYS_DOWN + 4))
        if land_f <= f < T.KEYS_UP:
            z -= T.KEY_PRESS * min(1.0, span(f, land_f, land_f + 2) * 1.0)
        elif T.KEYS_UP <= f < T.KEYS_UP + 3:
            z -= T.KEY_PRESS * (1 - span(f, T.KEYS_UP, T.KEYS_UP + 3))
        sc = 1 - smooth(span(f, T.KEYS_UP + 6, T.KEYS_GONE))
        z -= 0.3 * smooth(span(f, T.KEYS_UP + 6, T.KEYS_GONE))
        root.location = base + Vector((0, 0, z))
        root.scale = (sc, sc, sc)
        root.keyframe_insert("location", frame=f)
        root.keyframe_insert("scale", frame=f)
    set_linear(root)
    key_socket(gm.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"],
               [(1, 0.0), (land_f - 1, 0.0), (land_f, 9.0), (land_f + 6, 3.0), (T.KEYS_UP, 3.0), (T.KEYS_UP + 6, 0.0)])
    key_socket(lm.node_tree.nodes["Emit"].inputs["Strength"],
               [(1, 1.4), (land_f - 1, 1.4), (land_f, 4.0), (land_f + 8, 2.0), (T.KEYS_UP + 6, 1.0)])

# tool panels: pop up beside Wheelie on landing, face the camera, gone by the next take-off
for k, s_ in enumerate(T.HOP_ORDER):
    pr = panels[s_]
    tc = pr.constraints.new("TRACK_TO")
    tc.target = cam
    tc.track_axis = "TRACK_Z"
    tc.up_axis = "UP_Y"
    L = T.land(k)
    # up until the next panel takes over (the next landing), the last one until the hub jump
    end = T.land(k + 1) if k + 1 < len(T.HOP_ORDER) else T.HUB_JUMP + 2
    for fr, sc in ((1, 0.0), (L - 1, 0.0), (L + 4, 1.1), (L + 7, 1.0), (end - 3, 1.0), (end, 0.0)):
        pr.scale = (sc, sc, sc)
        pr.keyframe_insert("scale", frame=fr)
    base = pr.location.copy()
    for fr, dz in ((L - 1, -0.35), (L + 5, 0.0)):
        pr.location = base + Vector((0, 0, dz))
        pr.keyframe_insert("location", frame=fr)

# download button: pops in under the title, then gets a click
for fr, sc in ((1, 0.0), (T.DOWNLOAD, 0.0), (T.DOWNLOAD + 6, 1.12), (T.DOWNLOAD + 11, 1.0),
               (T.DOWNLOAD_CLICK - 1, 1.0), (T.DOWNLOAD_CLICK + 2, 0.92), (T.DOWNLOAD_CLICK + 6, 1.04), (T.DOWNLOAD_CLICK + 10, 1.0)):
    pill.scale = (sc, sc, sc)
    pill.keyframe_insert("scale", frame=fr)
key_socket(M_PILL.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"],
           [(1, 0.6), (T.DOWNLOAD_CLICK - 1, 0.6), (T.DOWNLOAD_CLICK + 2, 1.5), (T.DOWNLOAD_CLICK + 14, 0.75)])

# dust: a few soft specks drifting through the dark, blurred into bokeh by the lens
M_DUST = principled("Dust", "#000000", rough=1.0, emit="#d9dcff", emit_strength=0.35)
bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=6, radius=0.008)
dust_mesh = bpy.context.active_object.data
dust_mesh.materials.append(M_DUST)
bpy.data.objects.remove(bpy.context.active_object)
import random
rnd = random.Random(5)
for j in range(40):
    a = rnd.uniform(0, 2 * math.pi)
    r = rnd.uniform(1.0, 8.5)
    base = Vector((r * math.cos(a), r * math.sin(a), rnd.uniform(0.25, 3.2)))
    sp = bpy.data.objects.new(f"Dust_{j}", dust_mesh)
    bpy.context.collection.objects.link(sp)
    sc = rnd.uniform(0.6, 1.6)
    sp.scale = (sc, sc, sc)
    rise, sway, ph = rnd.uniform(0.15, 0.4), rnd.uniform(0.05, 0.15), rnd.uniform(0, 6.28)
    for f in range(1, T.FRAMES + 1, 6):
        u = f / T.FRAMES
        sp.location = base + Vector((sway * math.sin(ph + f / 40), sway * math.cos(ph + f / 50), rise * u))
        sp.keyframe_insert("location", frame=f)

# feet: once it's home in the hub, Wheelie taps its feet like it does in the app
TAP_FROM = T.HUB_LAND + 14
for ob in foot_objs:
    col = int(ob.name.split("_")[1])
    step = 1 if col < len(FEET) / 2 else -1        # both feet step toward the middle
    x0 = ob.location.x
    ob.keyframe_insert("location", index=0, frame=1)
    f = TAP_FROM
    on = False
    while f < T.FRAMES:
        ob.location.x = x0 + (step * V if on else 0.0)
        ob.keyframe_insert("location", index=0, frame=f)
        on = not on
        f += 9
    ad = ob.animation_data
    for fc in _fcurves(ad.action):
        if fc.data_path == "location":
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"

# ---- compositor: bloom -----------------------------------------------------------
ng = bpy.data.node_groups.new("Comp", "CompositorNodeTree")
scene.compositing_node_group = ng
ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
rl = ng.nodes.new("CompositorNodeRLayers")
gl = ng.nodes.new("CompositorNodeGlare")
gl.inputs["Type"].default_value = "Bloom"
gl.inputs["Quality"].default_value = "High"
gl.inputs["Threshold"].default_value = 0.9
gl.inputs["Strength"].default_value = 0.55
gl.inputs["Size"].default_value = 0.6
go = ng.nodes.new("NodeGroupOutput")
ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
ng.links.new(gl.outputs["Image"], go.inputs[0])

scene.frame_set(1)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT)
print("saved", OUT, "voxels", len(voxels))

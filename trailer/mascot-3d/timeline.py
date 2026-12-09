"""One source of truth for the mascot film: every event time, the ring layout and the hops.

scene.py (Blender), sound.py and build_textures.mjs (through timeline.json) all read this,
so a click always lands on the frame Wheelie's feet touch a slice.

Run `python timeline.py` to write timeline.json for the Node side.
"""
import json
import math
import os

FPS = 30
SECONDS = 12
FRAMES = FPS * SECONDS          # 360, numbered 1..360
BPM = 120
BEAT = FPS * 60 // BPM          # 15 frames

ACCENT = "#7c8cff"              # Wheelie's colour, from src/overlay/sprite.ts ICON_COLORS
HIGHLIGHT = "#b9c1ff"
SHADE = "#5b69d6"
INK = "#16181d"

# The default ring, in order, clockwise from the top (src/core/model.ts DEFAULT_TOOL_ORDER).
TOOLS = [
    ("calc", "Calculator"),
    ("clock", "Clock"),
    ("notes", "Notes"),
    ("todo", "To-do"),
    ("clipboard", "Clipboard"),
    ("units", "Units"),
    ("links", "Links"),
    ("apps", "Apps"),
]

# ---- beats (frames) ----------------------------------------------------------
# The music drops on POP; from there a kick lands every BEAT frames (60, 75, 90 ...),
# and every landing below sits on one of those kicks.
TRAY_GLOW = 8          # the tray icon starts to glow
PEEL = 30              # the flat sprite starts peeling off the taskbar
POP = 60               # it pops into 3D voxels: the music drops here
KEYS_IN = 60           # the Alt and Space keycaps drop in
KEYS_DOWN = 67         # ... and land
ALT_TAKEOFF = 66       # Wheelie stomps Alt (and keeps it held) ...
ALT_LAND = 75
SPACE_TAKEOFF = 81     # ... then Space, which opens the ring
SPACE_LAND = 90
RING_IN = SPACE_LAND   # the empty ring blooms out of the centre
KEYS_UP = 96           # both keys release, then sink away
KEYS_GONE = 118
HOP_EVERY = BEAT       # one slice per beat
HOP_AIR = 12           # frames in the air per hop (the rest is the landing squash)
FIRST_LAND = 105
HUB_JUMP = 220         # the big jump into the hub
HUB_LAND = 240
SMILE = HUB_LAND + 6
PULL_BACK = 255        # camera pulls back to the whole ring
TITLE = 285            # "Wheelie" lands
SUBTITLE = 297         # "Hold Alt + Space"
DOWNLOAD = 309         # the download button pops in
DOWNLOAD_CLICK = 330   # ... and gets clicked
BLINK = [160, 270, 345]
END = FRAMES

def land(i):
    """Frame Wheelie lands on its i-th slice (slice HOP_ORDER[i])."""
    return FIRST_LAND + i * HOP_EVERY

def takeoff(i):
    return land(i) - HOP_AIR

# When Wheelie lands on a slice, that tool's panel pops up beside it for a moment,
# working (the calculator's result, the timer running), until the next take-off.
PANEL_HOLD = HOP_EVERY  # a panel stays up until the next one pops

FIRST_HOP = takeoff(0)

# Each landing lights its slice and powers down the matching app window,
# which then falls away a few frames later.
POWER_DOWN = 2         # frames after landing
FALL = 8               # frames after landing the window starts falling

# ---- layout (Blender units) ---------------------------------------------------
RING_R_IN = 1.05       # hub edge
RING_R_OUT = 2.6
RING_GAP_DEG = 3.0
SLICE_DEPTH = 0.16
HUB_R = 0.92

def slice_angle(i):
    """Centre angle of slice i in radians, 0 = top, clockwise."""
    return math.pi / 2 - i * (2 * math.pi / len(TOOLS))

def slice_centre(i, r=(RING_R_IN + RING_R_OUT) / 2):
    a = slice_angle(i)
    return (r * math.cos(a), r * math.sin(a))

# The cluttered app windows float around the ring, one per tool. Each sits straight behind
# the slice Wheelie claims it from, as seen by the follow camera, so the viewer sees it
# power down the moment Wheelie lands. (x, y, z, rot_z_deg, scale), z up.
CAM_ORBIT_R = 5.6
CAM_TRAIL_DEG = 28
OPENING_CAM = (4.85, -6.3)     # keep windows out of the first shot's way

def _window(i, order):
    a = slice_angle(i)
    mid = (RING_R_IN + RING_R_OUT) / 2
    hx, hy = mid * math.cos(a), mid * math.sin(a)
    ca = a - math.radians(CAM_TRAIL_DEG)
    cx, cy = CAM_ORBIT_R * math.cos(ca), CAM_ORBIT_R * math.sin(ca)
    dx, dy = hx - cx, hy - cy
    d = math.hypot(dx, dy)
    dx, dy = dx / d, dy / d
    reach = 8.5
    while True:
        x, y = hx + dx * reach, hy + dy * reach
        if math.hypot(x - OPENING_CAM[0], y - OPENING_CAM[1]) > 4.5 or reach > 14:
            break
        reach += 0.5
    z = 1.35 + 0.35 * math.sin(order * 2.1)
    rz = math.degrees(math.atan2(-dx, dy)) + 9 * math.sin(order * 1.7)
    return (x, y, z, rz, 1.6)

# Wheelie comes off the Space key at the front right, so it lands on the nearest slice first
# and goes clockwise from there: To-do, Clipboard, Units, Links, Apps, Calculator, Clock, Notes.
HOP_ORDER = [3, 4, 5, 6, 7, 0, 1, 2]

# The floating taskbar in front of the ring: one icon per separate app, and the tray.
TASKBAR_Y = -3.7
TRAY_X = 2.45

# The Alt and Space keycaps, on the floor between the tray and the ring: (x, y, width, rot_z_deg)
KEY_H = 0.24
KEY_PRESS = 0.07
ALT_KEY = (3.25, -2.75, 0.78, 12)
SPACE_KEY = (3.75, -1.35, 1.75, 30)

WINDOWS = [None] * len(TOOLS)
for _k, _s in enumerate(HOP_ORDER):
    WINDOWS[_s] = _window(_s, _k)

TEX_W, TEX_H = 760, 560   # window screen texture size (px)

def data():
    return {
        "fps": FPS, "frames": FRAMES, "bpm": BPM, "beat": BEAT,
        "accent": ACCENT, "highlight": HIGHLIGHT, "shade": SHADE, "ink": INK,
        "tools": [{"id": t, "label": l} for t, l in TOOLS],
        "hopOrder": HOP_ORDER,
        "tex": {"w": TEX_W, "h": TEX_H},
        "events": {
            "trayGlow": TRAY_GLOW, "peel": PEEL, "pop": POP, "ringIn": RING_IN,
            "keysIn": KEYS_IN, "altLand": ALT_LAND, "spaceLand": SPACE_LAND, "keysUp": KEYS_UP,
            "download": DOWNLOAD, "downloadClick": DOWNLOAD_CLICK,
            "lands": [land(i) for i in range(len(TOOLS))],
            "hubJump": HUB_JUMP, "hubLand": HUB_LAND, "smile": SMILE,
            "pullBack": PULL_BACK, "title": TITLE, "subtitle": SUBTITLE, "blinks": BLINK,
        },
    }

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "timeline.json"), "w") as f:
        json.dump(data(), f, indent=2)
    print("wrote timeline.json; lands at", [land(i) for i in range(len(TOOLS))])

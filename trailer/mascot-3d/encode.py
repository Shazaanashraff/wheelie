"""Masters the soundtrack and makes the MP4s.

  python encode.py master            -> build/sound.wav (-14 LUFS, -1 dBTP), prints loudness per half second
  python encode.py film wide|tall    -> out/wheelie-mascot-<format>.mp4
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

RAW = os.path.join(HERE, "build", "sound_raw.wav")
WAV = os.path.join(HERE, "build", "sound.wav")


def run(args):
    return subprocess.run(args, capture_output=True, text=True, check=True)


def master():
    # two-pass loudnorm: measure, then apply with a -1 dB true-peak ceiling
    m = run(["ffmpeg", "-hide_banner", "-i", RAW, "-af", "loudnorm=I=-14:TP=-1:LRA=11:print_format=json", "-f", "null", "-"]).stderr
    j = json.loads(m[m.rindex("{"):m.rindex("}") + 1])
    af = ("loudnorm=I=-14:TP=-1:LRA=11:linear=true:"
          f"measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:"
          f"measured_thresh={j['input_thresh']}:offset={j['target_offset']}")
    run(["ffmpeg", "-y", "-hide_banner", "-i", RAW, "-af", af + ",alimiter=limit=0.89:level=false", "-ar", "48000", WAV])
    # check: momentary loudness every half second, and the final true peak
    r = run(["ffmpeg", "-hide_banner", "-i", WAV, "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
    rows = re.findall(r"t:\s*([\d.]+).*?M:\s*(-?[\d.]+)", r)
    last = -1.0
    for t, mval in rows:
        t = float(t)
        if t - last >= 0.5:
            print(f"{t:5.1f}s  M {float(mval):6.1f} LUFS")
            last = t
    print(r[r.rindex("Summary:"):].strip())


def film(fmt):
    frames = os.path.join(HERE, "renders", fmt, "f_%04d.png")
    out = os.path.join(HERE, "out", f"wheelie-mascot-{fmt}.mp4")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    run(["ffmpeg", "-y", "-hide_banner", "-framerate", str(T.FPS), "-start_number", "1", "-i", frames, "-i", WAV,
         "-vf", "vignette=angle=PI/6", "-c:v", "libx264", "-profile:v", "high", "-crf", "17", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", "-shortest", out])
    print("wrote", out, f"{os.path.getsize(out) / 1e6:.1f} MB")


if __name__ == "__main__":
    if sys.argv[1] == "master":
        master()
    else:
        film(sys.argv[2])

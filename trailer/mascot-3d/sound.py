"""Synthesizes the mascot film's music and every sound effect, timed from timeline.py.

  python sound.py            -> build/sound_raw.wav (48 kHz stereo)
  then encode.py masters it (loudness and true-peak) and muxes it with the frames.

Nothing is sampled, so there are no licensing questions. The instruments are the same
synths as the launch trailer (trailer/video/audio/make_soundtrack.py).
"""
import math
import os
import sys

import numpy as np
from scipy import signal
from scipy.io import wavfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

SR = 48000
DUR = T.SECONDS + 0.0
N = int(SR * DUR)
FPS = T.FPS
rng = np.random.default_rng(11)


def fr(f):
    """Frame number (1-based, like Blender) to seconds."""
    return (f - 1) / FPS


def stereo():
    return np.zeros((N, 2), dtype=np.float64)


def t_axis(d):
    return np.arange(int(d * SR)) / SR


def place(buf, x, at, gain=1.0, pan=0.0):
    """mix mono or stereo array x into buf at time `at` (sec)."""
    i = int(at * SR)
    if i >= N or i + len(x) <= 0:
        return
    x = np.array(x, dtype=np.float64, copy=True)
    fo = min(len(x) // 4, int(0.004 * SR))
    fi = min(len(x) // 4, int(0.0007 * SR))
    if fo > 0:
        ramp = np.linspace(1, 0, fo)
        x[-fo:] = x[-fo:] * (ramp if x.ndim == 1 else ramp[:, None])
    if fi > 0:
        ramp = np.linspace(0, 1, fi)
        x[:fi] = x[:fi] * (ramp if x.ndim == 1 else ramp[:, None])
    if x.ndim == 1:
        l = math.cos((pan + 1) * math.pi / 4)
        r = math.sin((pan + 1) * math.pi / 4)
        x = np.stack([x * l * 1.414, x * r * 1.414], axis=1)
    s = max(0, -i)
    e = min(len(x), N - i)
    buf[i + s:i + e] += x[s:e] * gain


def env_exp(n, tau):
    return np.exp(-np.arange(n) / (tau * SR))


def adsr(n, a=0.005, d=0.1, s=0.7, r=0.1):
    e = np.ones(n) * s
    na, nd, nr = int(a * SR), int(d * SR), int(r * SR)
    na = min(na, n)
    e[:na] = np.linspace(0, 1, na, endpoint=False)
    d_end = min(n, na + nd)
    e[na:d_end] = np.linspace(1, s, d_end - na, endpoint=False)
    if nr > 0 and n > nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def lp(x, fc, order=2):
    b, a = signal.butter(order, min(fc, SR / 2 - 100) / (SR / 2), 'low')
    return signal.lfilter(b, a, x, axis=0)


def hp(x, fc, order=2):
    b, a = signal.butter(order, fc / (SR / 2), 'high')
    return signal.lfilter(b, a, x, axis=0)


def bp(x, lo, hi, order=2):
    b, a = signal.butter(order, [lo / (SR / 2), hi / (SR / 2)], 'band')
    return signal.lfilter(b, a, x, axis=0)


def noise(d):
    return rng.standard_normal(int(d * SR))


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def make_ir(d=2.2, damp=3.2):
    n = int(d * SR)
    t = np.arange(n) / SR
    ir = np.stack([rng.standard_normal(n), rng.standard_normal(n)], axis=1) * np.exp(-t * damp)[:, None]
    ir = lp(ir, 6000)
    ir[: int(0.012 * SR)] *= np.linspace(0, 1, int(0.012 * SR))[:, None]
    return ir / np.sqrt((ir ** 2).sum(axis=0))


IR = make_ir()


def reverb(x, wet=0.25):
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    y = np.stack([signal.fftconvolve(x[:, 0], IR[:, 0])[: len(x)], signal.fftconvolve(x[:, 1], IR[:, 1])[: len(x)]], axis=1)
    return x * (1 - wet) + y * wet * 1.6


# ---------------------------------------------------------------- instruments
def kick(level=1.0, tail=0.38):
    t = t_axis(tail)
    f = 48 + 110 * np.exp(-t / 0.035)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) * np.exp(-t / 0.16)
    x[:200] += np.linspace(1, 0, 200) * 0.6 * rng.standard_normal(200)
    return np.tanh(x * 1.6) * level


def clap(level=1.0):
    d = 0.32
    n = noise(d)
    e = np.zeros(len(n))
    for k, off in enumerate([0, 0.011, 0.022]):
        i = int(off * SR)
        e[i:] += env_exp(len(n) - i, 0.008 if k < 2 else 0.09)
    x = bp(n * e, 900, 3200)
    return x * level * 2.2


def snare(level=1.0):
    t = t_axis(0.22)
    body = np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.05)
    nz = bp(noise(0.22), 1500, 7000) * np.exp(-t / 0.07)
    return (body * 0.6 + nz * 1.2) * level


def hat(level=1.0, open_=False):
    d = 0.25 if open_ else 0.06
    x = hp(noise(d), 7500) * env_exp(int(d * SR), 0.09 if open_ else 0.018)
    return x * level


def pluck(m, d=0.45, bright=1.0, level=1.0):
    """FM mallet/pluck."""
    t = t_axis(d)
    f = midi(m)
    idx = 2.2 * bright * np.exp(-t / 0.05)
    x = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * 4 * t)) * np.exp(-t / (d * 0.35))
    x += 0.3 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t / 0.08)
    a = int(0.002 * SR)
    x[:a] *= np.linspace(0, 1, a)
    return x * level


def bass(m, d, level=1.0, cutoff=900):
    t = t_axis(d)
    f = midi(m)
    saw = signal.sawtooth(2 * np.pi * f * t)
    x = lp(saw, cutoff) * 0.6 + np.sin(2 * np.pi * f * t) * 0.8
    return x * adsr(len(t), 0.004, 0.12, 0.6, 0.05) * level


def pad(ms, d, level=1.0, cutoff=2200, attack=0.4):
    t = t_axis(d)
    L = np.zeros(len(t))
    R = np.zeros(len(t))
    for m in ms:
        f = midi(m)
        for det, side in [(-0.11, 0), (0.0, 2), (0.12, 1)]:
            ff = f * 2 ** (det / 12)
            ph = rng.random() * 2 * np.pi
            w = signal.sawtooth(2 * np.pi * ff * t + ph)
            if side in (0, 2):
                L += w
            if side in (1, 2):
                R += w
    x = np.stack([L, R], axis=1) / (len(ms) * 2)
    x = lp(x, cutoff)
    e = adsr(len(t), attack, 0.3, 0.85, min(0.6, d * 0.3))
    return x * e[:, None] * level


def whoosh(d=0.6, up=True, level=1.0, lo=300, hi=4000):
    n = noise(d)
    t = np.linspace(0, 1, len(n))
    out = np.zeros(len(n))
    seg = 256
    for i in range(0, len(n), seg):
        k = t[i]
        fc = lo + (hi - lo) * (k if up else 1 - k)
        b, a = signal.butter(2, [max(50, fc * 0.6) / (SR / 2), min(SR / 2 - 100, fc * 1.4) / (SR / 2)], 'band')
        out[i:i + seg] = signal.lfilter(b, a, n[max(0, i - 2048):i + seg])[-len(n[i:i + seg]):]
    e = np.sin(np.pi * t) ** (1.5 if up else 0.8)
    return out * e * level * 2


def blip(f0=880, f1=1320, d=0.09, level=1.0, wave='sine'):
    t = t_axis(d)
    f = np.geomspace(f0, f1, len(t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) if wave == 'sine' else signal.square(ph) * 0.4
    return x * env_exp(len(t), d * 0.35) * level


def pop(level=1.0, pitch=1.0):
    t = t_axis(0.12)
    f = (900 * pitch) * np.exp(-t / 0.02) + 250 * pitch
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.03)
    return x * level


def click(level=1.0, bright=4000):
    x = bp(noise(0.03), bright * 0.6, min(bright * 2, 20000)) * env_exp(int(0.03 * SR), 0.004)
    return x * level * 3


def bell(m, d=1.2, level=1.0):
    t = t_axis(d)
    f = midi(m)
    x = np.sin(2 * np.pi * f * t + 1.5 * np.exp(-t / 0.3) * np.sin(2 * np.pi * f * 3.5 * t)) * np.exp(-t / 0.4)
    return x * level


def impact(level=1.0, d=1.6):
    t = t_axis(d)
    f = 30 + 70 * np.exp(-t / 0.08)
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.5)
    nz = lp(noise(d), 1800) * np.exp(-t / 0.18)
    return np.tanh((sub * 1.2 + nz * 0.5) * 1.5) * level


def riser(d, level=1.0):
    t = t_axis(d)
    f = np.geomspace(120, 1400, len(t))
    saw = signal.sawtooth(2 * np.pi * np.cumsum(f) / SR)
    nz = whoosh(d, True, 0.7, 400, 9000)[: len(t)]
    e = (t / d) ** 2
    return (lp(saw, 3000) * 0.35 + nz) * e * level


def power_down(level=1.0):
    """An old screen switching off: a falling whine and a soft thump."""
    d = 0.32
    t = t_axis(d)
    f = np.geomspace(1800, 70, len(t))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12) * 0.5
    x += lp(noise(d), 900) * np.exp(-t / 0.05) * 0.6
    return x * level


def boing(level=1.0, up=1.0):
    """The little spring of a hop."""
    t = t_axis(0.16)
    f = 260 * up * np.geomspace(1, 2.2, len(t))
    vib = 1 + 0.04 * np.sin(2 * np.pi * 38 * t)
    x = np.sin(2 * np.pi * np.cumsum(f * vib) / SR) * np.exp(-t / 0.06)
    return x * level


def knock(level=1.0):
    """Wheelie's feet on black glass."""
    t = t_axis(0.09)
    x = np.sin(2 * np.pi * 1650 * t) * np.exp(-t / 0.012) + np.sin(2 * np.pi * 2900 * t) * np.exp(-t / 0.008) * 0.5
    c = click(0.4, 6000)
    x[: len(c)] += c
    return x * level


def peel(d=0.9, level=1.0):
    """A sticker lifting off: crackle that rises."""
    n = noise(d)
    t = np.linspace(0, 1, len(n))
    crack = np.zeros(len(n))
    for _ in range(int(70 * d)):
        i = rng.integers(0, len(n) - 80)
        crack[i:i + 40] += rng.standard_normal(40) * (0.4 + t[i])
    x = bp(n * 0.3 + crack, 1500, 9000) * (t ** 0.7)
    return x * level


# ---------------------------------------------------------------- stems
music = stereo()
drums = stereo()
sfx = stereo()

BEAT = 60 / T.BPM
BAR = BEAT * 4
DROP = fr(T.POP)
END_DRUMS = fr(T.TITLE)

# C - G - Am - F, bright and simple
CH = [(48, [60, 64, 67]), (43, [59, 62, 67]), (45, [60, 64, 69]), (41, [60, 65, 69])]
# the hops climb a pentatonic scale, one note per slice
HOP_NOTES = [72, 74, 76, 79, 81, 84, 86, 88]

# intro: a quiet pad and a soft tick, so the drop hits
place(music, pad([60, 64, 67, 71], DROP + 0.3, 0.16, cutoff=900, attack=1.2), 0.0)
for k in range(int(DROP / BEAT) + 1):
    place(drums, hat(0.12), k * BEAT, pan=0.3)
place(sfx, bell(96, 1.6, 0.10), fr(T.TRAY_GLOW), pan=0.4)
place(sfx, peel(fr(T.POP) - fr(T.PEEL), 0.35), fr(T.PEEL), pan=0.35)
place(sfx, riser(DROP - 0.9, 0.22), 0.9)

# the pop and the drop
place(sfx, pop(0.9, 1.2), DROP)
place(sfx, impact(0.55, 1.2), DROP)
place(sfx, reverb(blip(1400, 2600, 0.12, 0.25), 0.4), DROP + 0.02)

# Alt + Space: the keycaps thud down, Wheelie presses Alt, then Space opens the ring
def thock(level=1.0, pitch=1.0):
    """A chunky keycap press: a short low body plus the click of the switch."""
    t = t_axis(0.14)
    x = np.sin(2 * np.pi * 150 * pitch * t) * np.exp(-t / 0.03) * 0.8
    c = click(0.6, 3200 * pitch)
    x[: len(c)] += c
    return x * level

place(sfx, impact(0.25, 0.5), fr(T.KEYS_DOWN), pan=0.5)
place(sfx, thock(0.35, 0.7), fr(T.KEYS_DOWN), pan=0.5)
place(sfx, thock(0.6, 1.0), fr(T.ALT_LAND), pan=0.45)
place(sfx, reverb(pluck(67, 0.5, 1.0, 0.25), 0.3), fr(T.ALT_LAND), pan=0.45)
place(sfx, thock(0.7, 0.85), fr(T.SPACE_LAND), pan=0.55)
place(sfx, reverb(pluck(72, 0.6, 1.2, 0.3), 0.35), fr(T.SPACE_LAND), pan=0.55)
place(sfx, thock(0.25, 1.2), fr(T.KEYS_UP), pan=0.5)
place(sfx, thock(0.2, 1.3), fr(T.KEYS_UP) + 0.05, pan=0.6)
place(sfx, whoosh(0.5, True, 0.25, 400, 6000), fr(T.RING_IN) - 0.1)
place(sfx, reverb(bell(84, 1.0, 0.18), 0.5), fr(T.RING_IN + 6))

# groove from the drop to the title
t = DROP
bar = 0
while t < END_DRUMS - 0.01:
    root, chord = CH[bar % len(CH)]
    place(music, pad(chord, BAR, 0.20, cutoff=2600, attack=0.05), t)
    for b in range(4):
        tb = t + b * BEAT
        if tb >= END_DRUMS:
            break
        place(drums, kick(0.85), tb)
        place(music, bass(root, BEAT * 0.9, 0.32, 700), tb)
        if b in (1, 3):
            place(drums, clap(0.32), tb, pan=0.05)
        place(drums, hat(0.16), tb + BEAT / 2, pan=0.25)
        place(drums, hat(0.08), tb + BEAT / 4, pan=-0.25)
    t += BAR
    bar += 1

# hops: spring on take-off, a glass knock and a rising note on landing,
# then that tool's window powers down and falls away
for k, s in enumerate(T.HOP_ORDER):
    pan = math.cos(T.slice_angle(s)) * 0.6
    place(sfx, boing(0.28, 1 + k * 0.05), fr(T.takeoff(k)), pan=pan * 0.5)
    L = fr(T.land(k))
    place(sfx, knock(0.55), L, pan=pan)
    place(sfx, reverb(pluck(HOP_NOTES[k], 0.6, 1.2, 0.42), 0.35), L, pan=pan)
    place(sfx, pop(0.16, 1.5), L + 0.04, pan=pan)      # the tool's panel pops up
    wx = T.WINDOWS[s][0]
    wpan = max(-0.9, min(0.9, wx / 8))
    place(sfx, power_down(0.30), fr(T.land(k) + T.POWER_DOWN), pan=wpan)
    place(sfx, whoosh(0.45, False, 0.14, 200, 2500), fr(T.land(k) + T.FALL), pan=wpan)

# the big jump into the hub, the landing, the smile
place(sfx, boing(0.35, 0.8), fr(T.HUB_JUMP))
place(sfx, whoosh(0.6, True, 0.22, 300, 5000), fr(T.HUB_JUMP))
place(sfx, impact(0.6, 1.4), fr(T.HUB_LAND))
for i, m in enumerate([72, 76, 79, 84]):
    place(sfx, reverb(bell(m, 1.6, 0.16), 0.45), fr(T.HUB_LAND) + i * 0.06, pan=(-0.4, -0.1, 0.1, 0.4)[i])
place(sfx, pop(0.35, 1.8), fr(T.SMILE))
place(sfx, whoosh(0.8, False, 0.14, 120, 1500), fr(T.HUB_LAND + 8))
# Wheelie's feet tapping in the hub, barely there
f = T.HUB_LAND + 14
while f < T.FRAMES:
    place(sfx, knock(0.06), fr(f), pan=0.0)
    f += 9
for b in T.BLINK:
    place(sfx, blip(2400, 1800, 0.03, 0.05), fr(b))

# the title, then two keycaps for "Alt + Space", and a soft tail
place(sfx, impact(0.45, 2.0), fr(T.TITLE))
place(music, pad([60, 64, 67, 72, 76], DUR - fr(T.TITLE), 0.24, cutoff=3200, attack=0.02), fr(T.TITLE))
place(sfx, reverb(bell(91, 2.0, 0.14), 0.5), fr(T.TITLE) + 0.05)
place(sfx, click(0.35, 3500), fr(T.SUBTITLE))
place(sfx, click(0.35, 3000), fr(T.SUBTITLE) + 0.16)
place(sfx, reverb(pluck(79, 0.8, 0.8, 0.2), 0.5), fr(T.SUBTITLE) + 0.16)
place(sfx, pop(0.3, 1.1), fr(T.DOWNLOAD))
place(sfx, reverb(blip(900, 1500, 0.1, 0.12), 0.4), fr(T.DOWNLOAD) + 0.03)
place(sfx, click(0.5, 2800), fr(T.DOWNLOAD_CLICK))
place(sfx, reverb(bell(84, 1.6, 0.16), 0.5), fr(T.DOWNLOAD_CLICK) + 0.02)
place(sfx, reverb(bell(91, 1.6, 0.10), 0.5), fr(T.DOWNLOAD_CLICK) + 0.09)

# ---------------------------------------------------------------- mix
mix = music * 0.9 + drums * 0.8 + sfx * 1.0
mix = reverb(mix, 0.12)
mix = hp(mix, 30)
mix = lp(mix, 15000)                 # soften synthetic edges that overshoot between samples
fade = int(0.6 * SR)
mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
mix /= np.max(np.abs(mix)) + 1e-9
mix *= 0.7
out = os.path.join(HERE, "build", "sound_raw.wav")
os.makedirs(os.path.dirname(out), exist_ok=True)
wavfile.write(out, SR, (mix * 32767).astype(np.int16))
print("wrote", out, f"{len(mix) / SR:.2f}s")

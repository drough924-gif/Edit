"""Build the soundtrack from timeline.py, so every sound lands on its frame: a footstep on every
footfall, the skid on the brake, a rush of air as the spike and the trunks pass the lens, the
panting and the cold breaths, and a score that runs with his feet, stops dead when he brakes
and opens up when the night sky appears.

    python3 scripts/make_audio.py              -> out/soundtrack.wav (48 kHz, 24-bit stereo)

Needs assets/sfx/ (run scripts/make_sfx.sh once) and ffmpeg (loudness measurement).
"""
import json
import math
import os
import subprocess
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, ".."))
SFX = os.path.join(ROOT, "assets", "sfx")
OUT = os.path.join(ROOT, "out", "soundtrack.wav")
SR = 48000
N = int(round(T.DURATION * SR))
TAIL = 4 * SR                          # room for sounds that start near the end
rng = np.random.default_rng(7)
TRACK = T.Track()
TT = np.arange(N + TAIL) / SR          # time of every sample


# =============================================================================
# io
# =============================================================================
def read(name):
    w = wave.open(os.path.join(SFX, name + ".wav"))
    assert w.getsampwidth() == 3 and w.getframerate() == SR, name
    ch = w.getnchannels()
    b = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, 3).astype(np.int32)
    x = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
    x = np.where(x >= 1 << 23, x - (1 << 24), x).astype(np.float32) / (1 << 23)
    x = x.reshape(-1, ch)
    return np.repeat(x, 2, 1) if ch == 1 else x


def write(path, x):
    x = np.clip(x, -1, 1 - 2 ** -23)
    q = np.round(x * (1 << 23)).astype(np.int32).reshape(-1)
    q = np.where(q < 0, q + (1 << 24), q).astype(np.uint32)
    b = np.stack([q & 255, (q >> 8) & 255, (q >> 16) & 255], -1).astype(np.uint8)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    w = wave.open(path, "wb")
    w.setnchannels(2)
    w.setsampwidth(3)
    w.setframerate(SR)
    w.writeframes(b.tobytes())
    w.close()


# =============================================================================
# helpers
# =============================================================================
def db(g):
    return 10 ** (g / 20)


def ss(a, b, x):
    return T.smoothstep(a, b, x)


def ssv(a, b, x):
    u = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def env_db(points):
    """Piecewise-linear envelope in dB over the whole timeline, as a linear gain per sample."""
    ts, gs = zip(*points)
    return db(np.interp(TT, ts, gs))[:, None]


def bus():
    return np.zeros((N + TAIL, 2), np.float32)


def resample(x, rate):
    """rate > 1 plays faster and higher."""
    if abs(rate - 1) < 1e-4:
        return x
    n = int(len(x) / rate)
    src = np.arange(n) * rate
    return np.stack([np.interp(src, np.arange(len(x)), x[:, c]) for c in range(x.shape[1])], -1).astype(np.float32)


def smooth_env(x, ms=10):
    k = max(1, int(SR * ms / 1000))
    e = np.abs(x).max(1)
    return np.convolve(e, np.ones(k) / k, mode="same")


def onset_of(x, frac=0.12):
    e = smooth_env(x, 3)
    return int(np.argmax(e > frac * e.max()))


def peak_of(x):
    return int(np.argmax(smooth_env(x, 8)))


def pan_gains(p):
    a = (np.clip(p, -1, 1) + 1) * math.pi / 4
    return np.cos(a), np.sin(a)


def place(b, x, t, gain=0.0, pan=0.0, rate=1.0, align="onset", fade_out=None):
    """Add sound x to bus b so its onset (or peak, or start) lands at time t."""
    x = resample(x, rate)
    if fade_out:
        k = min(len(x), int(fade_out * SR))
        x = x.copy()
        x[-k:] *= np.linspace(1, 0, k)[:, None]
    off = {"onset": onset_of(x), "peak": peak_of(x), "start": 0}[align]
    i0 = int(round(t * SR)) - off
    if i0 < 0:
        x, i0 = x[-i0:], 0
    x = x[: len(b) - i0]
    m = x.mean(1)
    if isinstance(pan, (int, float)):
        gl, gr = pan_gains(pan)
        g = db(gain)
        b[i0:i0 + len(x), 0] += m * gl * g * 1.41
        b[i0:i0 + len(x), 1] += m * gr * g * 1.41
    else:                                      # pan is a function of time
        tt = (i0 + np.arange(len(x))) / SR
        gl, gr = pan_gains(pan(tt))
        g = db(gain)
        b[i0:i0 + len(x), 0] += m * gl * g * 1.41
        b[i0:i0 + len(x), 1] += m * gr * g * 1.41


def place_stereo(b, x, t, gain=0.0, fade_in=0.0, fade_out=0.0, length=None):
    """Add a stereo bed (pads, ambiences) from its first sample, with fades."""
    x = x.copy()
    if length:
        x = x[: int(length * SR)]
    if fade_in:
        k = min(len(x), int(fade_in * SR))
        x[:k] *= (np.linspace(0, 1, k) ** 2)[:, None]
    if fade_out:
        k = min(len(x), int(fade_out * SR))
        x[-k:] *= (np.linspace(1, 0, k) ** 2)[:, None]
    i0 = int(round(t * SR))
    x = x[: len(b) - i0]
    b[i0:i0 + len(x)] += x * db(gain)


def loop(x, n):
    reps = int(math.ceil(n / len(x)))
    return np.concatenate([x] * reps)[:n]


def fft_band(x, lo=None, hi=None, tilt=0.0):
    """Zero-phase band filter with soft edges; tilt in dB/octave around 1 kHz."""
    X = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = np.ones_like(f)
    if lo:
        g *= 1 / np.sqrt(1 + (lo / np.maximum(f, 1)) ** 4)
    if hi:
        g *= 1 / np.sqrt(1 + (f / hi) ** 4)
    if tilt:
        g *= db(tilt * np.log2(np.maximum(f, 20) / 1000))
    return np.fft.irfft(X * g[:, None], n=len(x), axis=0).astype(np.float32)


def fft_eq(x, bells=(), shelf=None):
    """Zero-phase EQ: bells = [(freq, gain_db, width_octaves)], shelf = (freq, gain_db) above freq."""
    X = np.fft.rfft(x, axis=0)
    f = np.maximum(np.fft.rfftfreq(len(x), 1 / SR), 1.0)
    g_db = np.zeros_like(f)
    for f0, gain, bw in bells:
        g_db += gain * np.exp(-0.5 * (np.log2(f / f0) / (bw / 2)) ** 2)
    if shelf:
        g_db += shelf[1] / (1 + np.exp(-4 * np.log2(f / shelf[0])))
    return np.fft.irfft(X * db(g_db)[:, None], n=len(x), axis=0).astype(np.float32)


def compress(x, thresh=-20.0, ratio=3.0, attack_ms=4.0, release_ms=90.0):
    """Feed-forward compressor, stereo linked, on a peak envelope (thresh in dB of the bus peak)."""
    lvl = np.abs(x).max(1)
    top = max(1e-9, lvl.max())
    aa, ar = math.exp(-1 / (attack_ms * SR / 1000)), math.exp(-1 / (release_ms * SR / 1000))
    env = np.empty_like(lvl)
    e = 0.0
    for i, v in enumerate((lvl / top).tolist()):
        e = aa * e + (1 - aa) * v if v > e else ar * e + (1 - ar) * v
        env[i] = e
    over = np.maximum(0.0, 20 * np.log10(np.maximum(env, 1e-9)) - thresh)
    return x * db(-over * (1 - 1 / ratio))[:, None]


def limit(x, ceiling=-1.5, look_ms=4.0, release_ms=140.0):
    """Look-ahead peak limiter, stereo linked: the gain is already down when a transient arrives
    and comes back up slowly, so peaks are caught without clipping or pumping."""
    need = np.minimum(1.0, db(ceiling) / np.maximum(np.abs(x).max(1), 1e-9))
    L = max(1, int(look_ms * SR / 1000))
    padded = np.concatenate([need, np.ones(L)])
    ahead = np.lib.stride_tricks.sliding_window_view(padded, L + 1).min(1)   # min over [n, n+L]
    a = math.exp(-1.0 / (release_ms * SR / 1000))
    g = np.empty_like(ahead)
    prev = 1.0
    for i, v in enumerate(ahead.tolist()):
        prev = min(v, a * prev + (1 - a) * v)
        g[i] = prev
    g = np.convolve(np.concatenate([np.full(L, g[0]), g]), np.ones(L + 1) / (L + 1), mode="valid")
    return x * g[:, None], g


def reverb(x, rt60=2.4, predelay=0.02, wet=0.3, hi=6000):
    n = int(rt60 * SR)
    t = np.arange(n) / SR
    ir = rng.standard_normal((n, 2)).astype(np.float32) * np.exp(-6.91 * t / rt60)[:, None]
    ir = fft_band(ir, lo=180, hi=hi)
    ir[: int(0.004 * SR)] *= np.linspace(0, 1, int(0.004 * SR))[:, None]
    ir /= np.sqrt((ir ** 2).sum(0, keepdims=True))
    d = int(predelay * SR)
    L = len(x) + n + d
    nfft = 1 << int(math.ceil(math.log2(L)))
    out = np.zeros_like(x)
    for c in range(2):
        y = np.fft.irfft(np.fft.rfft(x[:, c], nfft) * np.fft.rfft(ir[:, c], nfft), nfft)[: len(x) + n]
        out[d:, c] += y[: len(x) - d].astype(np.float32)
    return x * (1 - wet) + out * wet * 2.2


def camera_x(t):
    return T.camera(t, TRACK)[0][0]


def crossing_time(x_obj):
    ts = np.arange(0, T.DURATION, 0.004)
    cx = np.array([camera_x(t) for t in ts])
    i = int(np.argmax(cx >= x_obj))
    return float(np.interp(x_obj, cx[i - 1:i + 1], ts[i - 1:i + 1]))


# =============================================================================
# sources
# =============================================================================
STEP_SNOW = [read(f"step_snow_{k}") for k in range(1, 9)]
STEP_POWDER = [read(f"step_powder_{k}") for k in range(1, 7)]
PASS = [read(f"pass_air_{k}") for k in range(1, 4)]
PASS = [limit(p / np.abs(p).max(), ceiling=-6, look_ms=70, release_ms=260)[0] for p in PASS]   # swell, not a click
WIND_OPEN = read("wind_open")
WIND_TREES = read("wind_trees")
PANT = read("breath_pant")
NOTE = {}
for inst, notes in (("piano", "D3 A3 D4 E4 F4 Fs4 A4 C5 D5"), ("celesta", "D5 E5 Fs5 A5 B5 D6"),
                    ("harp", "D3 A3 D4 Fs4 A4")):
    for nm in notes.split():
        NOTE[f"{inst}_{nm}"] = read(f"{inst}_{nm}")
PAD = {k: read(k) for k in ("pad_air_D3", "pad_air_Bb2", "pad_glass_D3")}

feet, air, fx, breath, music = bus(), bus(), bus(), bus(), bus()

# =============================================================================
# footsteps: one on every footfall, crunchier and louder as he speeds up
# =============================================================================
falls = [(t, leg) for t, leg in TRACK.footfalls() if T.speed(t) > 0.25]
for i, (tf, leg) in enumerate(falls):
    v = T.speed(tf)
    run = ss(3.0, 9.0, v)
    brake = ss(11.9, 12.3, tf) * (1 - ss(13.3, 13.7, tf))
    p = -0.12 + (0.05 if leg else -0.05)
    snow = STEP_SNOW[rng.integers(len(STEP_SNOW))]
    place(feet, snow, tf, gain=-19 + 8 * run + 2 * brake + rng.uniform(-1.5, 1.5), pan=p,
          rate=2 ** (rng.uniform(-1.2, 1.2) / 12) * (1 + 0.05 * run))
    powder = STEP_POWDER[rng.integers(len(STEP_POWDER))]
    place(feet, powder, tf, gain=-15 - 7 * run + 5 * brake + rng.uniform(-1.5, 1.5), pan=p,
          rate=2 ** (rng.uniform(-1.0, 1.0) / 12), align="peak")
# the two little steps of the turn
for tf in (T.T_BODY_TURN[0] + 0.22, T.T_BODY_TURN[0] + 0.58):
    place(feet, STEP_POWDER[rng.integers(len(STEP_POWDER))], tf, gain=-25, pan=-0.15, align="peak")
print(f"[audio] {len(falls)} footsteps")

# =============================================================================
# the brake: every braking step digs in and scrapes forward through the snow (a short burst of
# crunch grains over hiss, longer while he is still fast), over a low bed of spray
# =============================================================================
brake_steps = [tf for tf, leg in TRACK.footfalls() if 11.95 <= tf <= T.T_STOP and T.speed(tf) > 0.25]
scrape = np.zeros(len(TT), np.float32)
for tf in brake_steps:
    v = T.speed(tf) / 10.5
    dur = 0.12 + 0.2 * v
    u = TT - tf
    on = (u >= 0) & (u < dur + 0.25)
    e = (1 - np.exp(-np.maximum(u, 0) / 0.012)) * np.exp(-np.maximum(u - 0.35 * dur, 0) / (0.3 * dur))
    scrape = np.maximum(scrape, np.where(on, e, 0).astype(np.float32) * v ** 0.5)
bed = np.array([ss(11.9, 12.15, t) * (1 - ss(12.9, 13.5, t)) * (T.speed(t) / 10.5) for t in TT[::480]])
bed = np.interp(TT, TT[::480], bed).astype(np.float32)
skid_env = np.maximum(scrape, 0.3 * bed)[:, None]
hiss = fft_band(rng.standard_normal((N + TAIL, 2)).astype(np.float32), lo=300, hi=5200, tilt=-2.0)
grit = fft_band(rng.standard_normal((N + TAIL, 1)).astype(np.float32), hi=28)
grit = 0.55 + 0.45 * np.clip(grit / (grit.std() * 2.5), -1, 1)
fx += hiss * skid_env * grit * db(-28)
for tf in brake_steps:
    v = T.speed(tf) / 10.5
    dur = 0.12 + 0.2 * v
    t = tf
    while t < tf + dur:
        g = float(np.interp(t, TT, skid_env[:, 0]))
        s_ = STEP_SNOW[rng.integers(len(STEP_SNOW))]
        a0 = rng.integers(0, len(s_) // 3)
        grain = s_[a0:a0 + int(0.06 * SR)].copy()
        grain *= np.hanning(len(grain))[:, None]
        place(fx, grain, t, gain=-16.5 + 20 * math.log10(max(g, 1e-3)) + rng.uniform(-3, 2),
              pan=-0.1 + rng.uniform(-0.1, 0.1), rate=2 ** (rng.uniform(-3, 1) / 12), align="start")
        t += rng.uniform(0.014, 0.03)
print(f"[audio] {len(brake_steps)} braking steps scrape at " + ", ".join(f"{t:.2f}" for t in brake_steps))

# =============================================================================
# air: wind over open land, wind in the grove, and the rush of speed
# =============================================================================
wind = loop(WIND_OPEN, N + TAIL)
air += wind * env_db([(0, -30), (4, -29), (9, -26), (11, -27), (13.6, -29), (15, -31), (18, -32), (30, -32)])
trees = loop(WIND_TREES, N + TAIL)
air += trees * env_db([(0, -80), (10.0, -60), (10.8, -29), (12.8, -29), (14.2, -45), (15.5, -80), (30, -80)])
rush_env = np.array([(T.speed(t) / 10.5) ** 2 for t in TT[::480]])
rush_env = np.interp(TT, TT[::480], rush_env)[:, None]
rush = fft_band(rng.standard_normal((N + TAIL, 2)).astype(np.float32), lo=700, hi=9000, tilt=-3.0)
air += rush * rush_env * db(-33)

# a rush of air as each close thing passes the lens, panned right to left with it
for k, (name, bx) in enumerate(T.wipe_blocks(TRACK).items()):
    tc = crossing_time(bx + 0.5)
    v = T.speed(tc)
    print(f"[audio] {name} passes the lens at {tc:.2f}s ({v:.1f} m/s)")
    place(fx, PASS[k % len(PASS)], tc, gain=-10 + 4 * (v / 10.5), align="peak", rate=0.92 + 0.2 * (v / 10.5),
          pan=lambda tt, tc=tc: np.clip(-(tt - tc) / 0.3, -1, 1) * 0.75)

# =============================================================================
# breath: panting after the stop, then the two cold breaths we see
# =============================================================================
place_stereo(breath, PANT, 13.72, gain=-20, fade_in=0.12, fade_out=0.9, length=1.75)
e = smooth_env(PANT, 20)
thr = 0.35 * e.max()
segs, on = [], None
for i, a in enumerate(e > thr):
    if a and on is None:
        on = i
    if not a and on is not None:
        if i - on > 0.12 * SR:
            segs.append((float(e[on:i].sum()), on, i))
        on = None
segs.sort(reverse=True)
for tb, (_, a, z) in zip(T.T_BREATH, segs[:2]):
    a0, z0 = max(0, a - int(0.06 * SR)), min(len(PANT), z + int(0.25 * SR))
    exh = PANT[a0:z0].copy()
    k = int(0.03 * SR)
    exh[:k] *= np.linspace(0, 1, k)[:, None]
    exh[-int(0.2 * SR):] *= np.linspace(1, 0, int(0.2 * SR))[:, None]
    place(breath, fft_band(exh, lo=150, hi=6000), tb - 0.03, gain=-17, pan=-0.2)
breath = reverb(breath, rt60=1.6, wet=0.18)

# =============================================================================
# music
# =============================================================================
place_stereo(music, PAD["pad_air_D3"], 0.0, gain=-23, fade_in=2.6, length=8.9, fade_out=1.3)
place_stereo(music, PAD["pad_air_Bb2"], 7.6, gain=-23, fade_in=1.2)
# a walking motif, then a note on every stride, locked to his feet
for tn, nm in ((0.65, "D4"), (1.85, "A4"), (3.05, "F4"), (4.25, "E4")):
    place(music, NOTE[f"piano_{nm}"], tn, gain=-21, pan=-0.15)
run_falls = [tf for tf, leg in falls if 4.6 <= tf < 11.9 and leg == 0]
pat_a = ["D4", "F4", "A4", "D5", "A4", "F4"]
pat_b = ["D4", "F4", "A4", "C5", "A4", "F4"]
for i, tf in enumerate(run_falls):
    nm = (pat_a if tf < 7.6 else pat_b)[i % 6]
    v = T.speed(tf)
    place(music, NOTE[f"piano_{nm}"], tf, gain=-25 + 4 * (v / 10.5) + rng.uniform(-1, 1),
          pan=float(rng.uniform(-0.35, 0.35)))
# he brakes: the music stops dead (its room keeps ringing)
music *= env_db([(0, 0), (11.93, 0), (12.12, -70), (13.5, -70), (13.55, 0), (30, 0)])
# the night: a wide Dmaj9, aurora sparkles, a harp as he faces us
place_stereo(music, PAD["pad_glass_D3"], 13.8, gain=-20, fade_in=2.6)
t, sparkle = 14.25, ["D5", "E5", "Fs5", "A5", "B5", "D6"]
while t < 17.4:
    place(music, NOTE[f"celesta_{sparkle[rng.integers(len(sparkle))]}"], t, gain=-27 + rng.uniform(-3, 1),
          pan=float(rng.uniform(-0.6, 0.6)))
    t += rng.uniform(0.32, 0.62)
for k, nm in enumerate(("D3", "A3", "D4", "Fs4", "A4")):
    place(music, NOTE[f"harp_{nm}"], T.T_BODY_TURN[1] + 0.07 * k, gain=-19 - k * 0.6, pan=-0.35 + 0.17 * k)
for tn, nm in ((16.72, "Fs4"), (16.98, "A4"), (17.24, "D5")):
    place(music, NOTE[f"piano_{nm}"], tn, gain=-24)
music = reverb(music, rt60=2.6, wet=0.34)

# =============================================================================
# mix, fades, loudness
# =============================================================================
# balance: the crunch of the steps carried the whole 1-8 kHz range and read as harsh
feet = fft_eq(compress(feet, thresh=-14, ratio=2.5), bells=[(2600, -5.0, 1.6)], shelf=(6500, -4.0))
music = fft_eq(music, bells=[(110, 2.5, 2.0)])           # a little more warmth under the score
fx = compress(fx, thresh=-9, ratio=3.0, attack_ms=2.0, release_ms=120.0)   # tame the pass-by peaks
mix = feet * db(-3) + fx * db(0) + air * db(1) + breath * db(0) + music * db(2)
mix = mix[:N]
if "--stems" in sys.argv:                    # each bus on its own, at mix level, for checking the balance
    for name, b, g in (("feet", feet, -3), ("fx", fx, 0), ("air", air, 1), ("breath", breath, 0), ("music", music, 2)):
        write(os.path.join(ROOT, "out", "stems", name + ".wav"), b[:N] * db(g) * 0.5 / max(1e-6, np.abs(mix).max()))
fade = np.ones(N)
k = int(0.35 * SR)
fade[:k] = np.linspace(0, 1, k) ** 2
t_end = np.arange(N) / SR
fade *= 1 - ssv(T.DURATION - 0.85, T.DURATION, t_end)
mix *= fade[:, None]

tmp = OUT + ".tmp.wav"
write(tmp, mix / max(1e-6, np.abs(mix).max()) * 0.5)
r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", tmp, "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                   capture_output=True, text=True)
info = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
lufs = float(info["input_i"])
TARGET = -14.5
x = mix / max(1e-6, np.abs(mix).max()) * 0.5 * db(TARGET - lufs)


x, gr = limit(x)
print(f"[audio] limiter: max gain reduction {-20 * np.log10(gr.min()):.1f} dB, "
      f"{(gr < db(-1)).mean() * 100:.1f}% of the time over 1 dB")
hard = np.where(gr < db(-2))[0]
if len(hard):
    for grp in np.split(hard, np.where(np.diff(hard) > SR // 20)[0] + 1):
        print(f"[audio]   limiting > 2 dB at {grp[0] / SR:.2f}-{grp[-1] / SR:.2f}s (max {-20 * np.log10(gr[grp].min()):.1f} dB)")
write(OUT, x)
os.remove(tmp)
print(f"[audio] measured {lufs:.1f} LUFS at -6 dBFS peak, normalised to {TARGET} LUFS, peak {20 * np.log10(np.abs(x).max()):.1f} dBFS")
print(f"[audio] wrote {OUT}")

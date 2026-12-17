"""Build the 60-second soundtrack from timeline.py, so every sound lands on its frame.

* feet: a step on every footfall, on the ground he is running on (sand, grass, the plank bridge,
  mangrove mud, snow), with dry leaves and twigs under them in the woods; the skid on the brake
* places: each biome has its own bed of sound (waves, birds, the river under the bridge, frogs in
  the swamp, the jungle, wind in the bamboo, hot wind in the desert, crickets at dusk, mountain
  wind in the snow), cross-faded as its border crosses the frame
* creatures: a bird flies off, bees, crows in the dark forest, frogs, parrots, owls at dusk and
  a far-off wolf once he has stopped
* a rush of air as each close tree, cactus and ice spike passes the lens
* the panting and the two cold breaths at the end
* a score that runs with his feet: one chord and one instrument per biome (felt piano on the
  plains, harp in the flower forest, koto under the cherry trees, pizzicato in the swamp, marimba
  in the jungle, kalimba in the bamboo, handpan in the desert, guitar in the badlands, a music
  box on the mushroom island ...), that stops dead when he brakes and opens up under the aurora

    python3 scripts/make_audio.py              -> out/soundtrack.wav (48 kHz, 24-bit stereo)
    python3 scripts/make_audio.py --stems      -> also out/stems/*.wav

Needs assets/sfx/ (run scripts/make_sfx.sh once), out/path_surface.json (written when the world
is generated: scripts/build_all.sh) and ffmpeg (loudness measurement).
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
TAIL = 6 * SR                          # room for sounds that start near the end
rng = np.random.default_rng(7)
TRACK = T.Track()
TT = np.arange(N + TAIL) / SR          # time of every sample
CUES = dict(T.BIOMES)                  # biome -> the time its border crosses the frame
NAMES = T.BIOME_NAMES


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


def takes(name):
    out, k = [], 1
    while os.path.exists(os.path.join(SFX, f"{name}_{k}.wav")):
        out.append(read(f"{name}_{k}"))
        k += 1
    assert out, name
    return out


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
    return 10 ** (np.asarray(g, float) / 20)


def ss(a, b, x):
    return T.smoothstep(a, b, x)


def ssv(a, b, x):
    u = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def env_db(points):
    """Piecewise-linear envelope in dB over the whole timeline, as a linear gain per sample."""
    ts, gs = zip(*points)
    return db(np.interp(TT, ts, gs))[:, None].astype(np.float32)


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


def rms_norm(x, target=-18.0, win_ms=50):
    """Scale so the loudest win_ms stretch sits at target dBFS RMS: sounds made by different
    designs come out of earshot at different loudness, and the mix needs them even."""
    k = max(1, int(SR * win_ms / 1000))
    p = np.convolve((x.astype(np.float64) ** 2).mean(1), np.ones(k) / k, mode="same")
    return (x * db(target) / max(1e-9, math.sqrt(p.max()))).astype(np.float32)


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
    g = float(db(gain))
    if callable(pan):                          # pan is a function of time
        gl, gr = pan_gains(pan((i0 + np.arange(len(x))) / SR))
    else:
        gl, gr = pan_gains(pan)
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
    if i0 < 0:
        x, i0 = x[-i0:], 0
    x = x[: len(b) - i0]
    b[i0:i0 + len(x)] += x * float(db(gain))


def loop(x, n, start=0):
    """x repeated to n samples, starting `start` samples into it."""
    reps = int(math.ceil((n + start) / len(x))) + 1
    return np.concatenate([x] * reps)[start:start + n]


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
    return (x * db(-over * (1 - 1 / ratio))[:, None]).astype(np.float32)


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


_CX_T = np.arange(0, T.DURATION, 0.004)
_CX = np.array([camera_x(t) for t in _CX_T])


def crossing_time(x_obj):
    """When the camera passes x_obj (the frame centre is at the camera's x: a side-on shot)."""
    i = int(np.argmax(_CX >= x_obj))
    return float(np.interp(x_obj, _CX[i - 1:i + 1], _CX_T[i - 1:i + 1]))


def biome_weight(name, t, xf=0.8):
    """How much of biome `name` is on screen at time t (cross-fades over 2*xf s at its cues)."""
    i = NAMES.index(name)
    a = CUES[name]
    w = ssv(a - xf, a + xf, t) if i else np.ones_like(np.asarray(t, float))
    if i + 1 < len(NAMES):
        b = CUES[NAMES[i + 1]]
        w = w * (1 - ssv(b - xf, b + xf, t))
    return w


# surface under his feet, from the world generator, and which biome he is in
with open(os.path.join(ROOT, "out", "path_surface.json")) as fh:
    SURF = json.load(fh)
BORDERS = T.biome_borders(TRACK)


def surface_at(x):
    s = SURF[0][1]
    for x0, name in SURF:
        if x >= x0:
            s = name
    return s


def biome_at(x):
    i = int(np.searchsorted(BORDERS, x, side="right")) - 1
    return NAMES[max(0, i)]


# =============================================================================
# sources (every one-shot evened out in loudness first)
# =============================================================================
STEP = {k: [rms_norm(s, -16) for s in takes("step_" + k)]
        for k in ("snow", "powder", "grass", "lawn", "wood", "floorboard", "mud", "puddle", "gravel", "leaves", "twigs")}
PASS = [read(f"pass_air_{k}") for k in range(1, 4)] + [read(f"whoosh_pass_{k}") for k in range(1, 3)]
PASS = [fft_band(limit(p / np.abs(p).max(), ceiling=-6, look_ms=70, release_ms=260)[0], hi=7000) for p in PASS]   # swell, not a click
LOOPS = {k: read(k) for k in ("waves_sand", "waves_rocks", "wind_open", "wind_trees", "wind_mountain", "stream_river",
                              "stream_brook", "stream_trickle", "forest_morning", "jungle_night", "night_crickets")}
LOOPS = {k: (x * float(db(-30)) / float(np.sqrt((x.astype(np.float64) ** 2).mean()))).astype(np.float32)
         for k, x in LOOPS.items()}             # every bed at -30 dBFS RMS: BEDS levels are then relative
CRIT = {k: [rms_norm(s, -16, 200) for s in takes(k)] for k in ("frog", "parrot", "crow", "owl", "bee", "fly", "wings", "ice_crack")}
WOLF = rms_norm(read("wolf"), -16, 400)
PANT = read("breath_pant")


def note(name):
    return rms_norm(read(name), -18, 60)


feet, amb, crit, air, fx, breath, music = bus(), bus(), bus(), bus(), bus(), bus(), bus()

# =============================================================================
# footsteps: one on every footfall, on his ground, crunchier and louder as he speeds up
# =============================================================================
MIX = {   # ground -> layers: (takes, gain walking dB, change at a run dB, rate, low-pass Hz)
    "snow": [("snow", -19, 8, 1.0, None), ("powder", -15, -7, 1.0, None)],
    "sand": [("powder", -15, 6, 0.86, 3800), ("gravel", -25, 4, 0.8, 2600)],
    "grass": [("grass", -17, 7, 1.0, None), ("lawn", -18, 2, 1.0, None)],
    "wood": [("wood", -13, 6, 0.92, None), ("floorboard", -19, 3, 1.0, None)],
    "mud": [("mud", -14, 5, 1.0, None), ("puddle", -21, 4, 1.0, None)],
}
WOODS = {"birch": ("leaves", -25), "dark_forest": ("twigs", -22), "pale_garden": ("twigs", -26), "taiga": ("twigs", -24),
         "cherry": ("leaves", -27), "bamboo": ("leaves", -24), "jungle": ("leaves", -24)}
falls = [(t, leg) for t, leg in TRACK.footfalls() if T.speed(t) > 0.25]
counts = {}
for tf, leg in falls:
    v = T.speed(tf)
    x = TRACK.x_at(tf)
    ground = surface_at(x)
    counts[ground] = counts.get(ground, 0) + 1
    run = ss(3.0, 9.0, v)
    brake = ss(T.T_BRAKE, T.T_BRAKE + 0.4, tf) * (1 - ss(T.T_STOP - 0.4, T.T_STOP, tf))
    p = -0.12 + (0.05 if leg else -0.05)
    for k, (kind, g, g_run, rate, hi) in enumerate(MIX[ground]):
        s = STEP[kind][rng.integers(len(STEP[kind]))]
        if hi:
            s = fft_band(s, hi=hi)
        place(feet, s, tf, gain=g + g_run * run + 2 * brake + rng.uniform(-1.5, 1.5), pan=p,
              rate=rate * 2 ** (rng.uniform(-1.2, 1.2) / 12) * (1 + 0.05 * run), align="onset" if k == 0 else "peak")
    b = biome_at(x)
    if b in WOODS and rng.random() < 0.6 and ground != "wood":
        kind, g = WOODS[b]
        place(feet, STEP[kind][rng.integers(len(STEP[kind]))], tf + 0.01, gain=g + 3 * run + rng.uniform(-2, 1),
              pan=p, rate=2 ** (rng.uniform(-1.5, 1.5) / 12))
# the two little steps of the turn
for tf in (T.T_BODY_TURN[0] + 0.22, T.T_BODY_TURN[0] + 0.58):
    place(feet, STEP["powder"][rng.integers(6)], tf, gain=-25, pan=-0.15, align="peak")
print(f"[audio] {len(falls)} footsteps: " + ", ".join(f"{k} {v}" for k, v in counts.items()))

# the plank bridge booms a little under him
for tf, leg in falls:
    if surface_at(TRACK.x_at(tf)) == "wood":
        place(feet, fft_band(STEP["wood"][rng.integers(len(STEP["wood"]))], hi=420), tf + 0.008, gain=-10,
              rate=0.55, pan=-0.1)

# =============================================================================
# the brake: every braking step digs in and scrapes forward through the snow (a short burst of
# crunch grains over hiss, longer while he is still fast), over a low bed of spray
# =============================================================================
brake_steps = [tf for tf, leg in TRACK.footfalls() if T.T_BRAKE + 0.05 <= tf <= T.T_STOP and T.speed(tf) > 0.25]
VMAX = 10.0
scrape = np.zeros(len(TT), np.float32)
for tf in brake_steps:
    v = T.speed(tf) / VMAX
    dur = 0.12 + 0.2 * v
    u = TT - tf
    on = (u >= 0) & (u < dur + 0.25)
    e = (1 - np.exp(-np.maximum(u, 0) / 0.012)) * np.exp(-np.maximum(u - 0.35 * dur, 0) / (0.3 * dur))
    scrape = np.maximum(scrape, np.where(on, e, 0).astype(np.float32) * v ** 0.5)
bed = np.array([ss(T.T_BRAKE, T.T_BRAKE + 0.25, t) * (1 - ss(T.T_STOP - 0.8, T.T_STOP - 0.2, t)) * (T.speed(t) / VMAX)
                for t in TT[::480]])
bed = np.interp(TT, TT[::480], bed).astype(np.float32)
skid_env = np.maximum(scrape, 0.3 * bed)[:, None]
hiss = fft_band(rng.standard_normal((N + TAIL, 2)).astype(np.float32), lo=300, hi=5200, tilt=-2.0)
grit = fft_band(rng.standard_normal((N + TAIL, 1)).astype(np.float32), hi=28)
grit = 0.55 + 0.45 * np.clip(grit / (grit.std() * 2.5), -1, 1)
fx += hiss * skid_env * grit * float(db(-28))
for tf in brake_steps:
    v = T.speed(tf) / VMAX
    dur = 0.12 + 0.2 * v
    t = tf
    while t < tf + dur:
        g = float(np.interp(t, TT, skid_env[:, 0]))
        s_ = STEP["snow"][rng.integers(len(STEP["snow"]))]
        a0 = rng.integers(0, len(s_) // 3)
        grain = s_[a0:a0 + int(0.06 * SR)].copy()
        grain *= np.hanning(len(grain))[:, None]
        place(fx, grain, t, gain=-16.5 + 20 * math.log10(max(g, 1e-3)) + rng.uniform(-3, 2),
              pan=-0.1 + rng.uniform(-0.1, 0.1), rate=2 ** (rng.uniform(-3, 1) / 12), align="start")
        t += rng.uniform(0.014, 0.03)
print(f"[audio] {len(brake_steps)} braking steps scrape at " + ", ".join(f"{t:.2f}" for t in brake_steps))

# =============================================================================
# places: each biome's bed, cross-faded at its cue
# =============================================================================
# loop -> {biome: level dB}; anything not named is silent there
BEDS = {
    "waves_sand": {"beach": -17, "plains": -27, "flower_forest": -40},
    "waves_rocks": {"mushroom": -21, "badlands": -40, "taiga": -38},
    "wind_open": {"beach": -31, "plains": -27, "flower_forest": -33, "cherry": -34, "pale_garden": -33, "swamp": -36,
                  "savanna": -25, "desert": -23, "badlands": -27, "mushroom": -31, "meadow": -28, "snowy": -29},
    "wind_trees": {"flower_forest": -35, "cherry": -30, "birch": -31, "dark_forest": -26, "pale_garden": -37,
                   "mangrove": -36, "jungle": -34, "bamboo": -25, "taiga": -23},
    "wind_mountain": {"badlands": -31, "taiga": -33, "meadow": -32, "snowy": -25},
    "forest_morning": {"beach": -40, "plains": -30, "flower_forest": -25, "cherry": -27, "birch": -21,
                       "dark_forest": -39, "jungle": -31, "savanna": -40},
    "jungle_night": {"swamp": -33, "mangrove": -31, "jungle": -23, "bamboo": -36},
    "stream_trickle": {"swamp": -29, "mangrove": -27},
    "stream_brook": {"mangrove": -33, "taiga": -42},
    "night_crickets": {"savanna": -36, "meadow": -29, "snowy": -44},
}
RATE = {"night_crickets": {"savanna": 1.45}}       # crickets played up an octave-ish read as cicadas in the heat
for name, levels in BEDS.items():
    src = LOOPS[name]
    gain = np.zeros(N + TAIL, np.float32)
    for biome, lvl in levels.items():
        gain += biome_weight(biome, TT).astype(np.float32) * float(db(lvl))
    if name in RATE:                    # a second, re-pitched copy for the biomes that want it
        for biome, r in RATE[name].items():
            w = biome_weight(biome, TT).astype(np.float32) * float(db(levels[biome]))
            gain -= w
            amb += loop(resample(src, r), N + TAIL, int(rng.integers(len(src) // 2))) * w[:, None]
    amb += loop(src, N + TAIL, int(rng.integers(len(src)))) * gain[:, None]
# the hot desert hisses with blown sand
sand_env = biome_weight("desert", TT) + 0.6 * biome_weight("badlands", TT)
gust = fft_band(rng.standard_normal((N + TAIL, 1)).astype(np.float32), hi=0.6)
gust = np.clip(0.6 + 0.4 * gust / (gust.std() * 2), 0.2, 1.0)
amb += fft_band(rng.standard_normal((N + TAIL, 2)).astype(np.float32), lo=1800, hi=9000, tilt=-1.5) \
    * (sand_env[:, None] * gust) * float(db(-37))
# the river under the plank bridge, swelling as it passes beneath the lens
tr = crossing_time(T.river_x(TRACK))
river = loop(LOOPS["stream_river"], N + TAIL, 20000)
amb += river * env_db([(0, -70), (tr - 3.0, -48), (tr - 0.8, -29), (tr + 0.6, -29), (tr + 2.6, -50), (tr + 4, -80), (61, -80)])
print(f"[audio] the river passes the lens at {tr:.2f}s")
# night falls: the world goes quiet but for the mountain wind
amb *= env_db([(0, 0), (T.T_STOP - 0.5, 0), (T.T_STOP + 1.5, -5), (61, -6)])

# =============================================================================
# air: the rush of his speed, gusting
# =============================================================================
rush_env = np.array([(T.speed(t) / VMAX) ** 2 for t in TT[::480]])
rush_env = np.interp(TT, TT[::480], rush_env)[:, None]
gust = fft_band(rng.standard_normal((N + TAIL, 1)).astype(np.float32), hi=0.4)
gust = np.clip(0.7 + 0.3 * gust / (gust.std() * 2), 0.35, 1.0)
rush = fft_band(rng.standard_normal((N + TAIL, 2)).astype(np.float32), lo=700, hi=7000, tilt=-3.0)
air += rush * rush_env * gust * float(db(-38))

# a rush of air as each close thing passes the lens, panned right to left with it
for k, (bx, by, kind) in enumerate(T.wipe_positions(TRACK)):
    tc = crossing_time(bx)
    v = T.speed(tc)
    print(f"[audio] {kind} passes the lens at {tc:.2f}s ({v:.1f} m/s)")
    place(fx, PASS[k % len(PASS)], tc, gain=-12 + 4 * (v / VMAX), align="peak", rate=0.92 + 0.2 * (v / VMAX),
          pan=lambda tt, tc=tc: np.clip(-(tt - tc) / 0.3, -1, 1) * 0.75)

# =============================================================================
# creatures
# =============================================================================
def critter(kind, t, gain, pan=0.0, k=None, rate=1.0, far=0.0):
    s = CRIT[kind][(k if k is not None else rng.integers(len(CRIT[kind]))) % len(CRIT[kind])]
    if far:                                      # distance: darker and quieter
        s = fft_band(s, hi=9000 - 6000 * far)
    place(crit, s, t, gain=gain - 8 * far - (8 if kind == "wings" else 0), pan=pan, rate=rate, align="start")


c = CUES
critter("wings", c["plains"] + 0.5, -22, pan=0.45)                     # a bird flies off as he starts to run
critter("bee", c["flower_forest"] + 0.4, -27, pan=lambda tt: np.clip(0.8 - 1.2 * (tt - c["flower_forest"] - 0.4), -0.8, 0.8))
critter("bee", c["flower_forest"] + 1.9, -31, pan=-0.3, far=0.3)
critter("wings", c["birch"] + 1.0, -26, pan=-0.4, k=1)
critter("crow", c["dark_forest"] + 0.7, -25, pan=0.5, far=0.4)
critter("crow", c["dark_forest"] + 2.2, -27, pan=-0.55, far=0.6, k=1)
critter("frog", c["swamp"] + 0.35, -24, pan=0.3)
critter("frog", c["swamp"] + 1.2, -27, pan=-0.45, far=0.3, k=1)
critter("frog", c["swamp"] + 2.0, -25, pan=0.15, k=2)
critter("fly", c["swamp"] + 0.9, -33, pan=lambda tt: 0.6 * np.sin(5 * tt))
critter("frog", c["mangrove"] + 0.6, -26, pan=-0.3, k=3)
critter("frog", c["mangrove"] + 1.8, -29, pan=0.5, far=0.4)
critter("parrot", c["jungle"] + 0.5, -24, pan=0.55, far=0.3)
critter("parrot", c["jungle"] + 2.1, -28, pan=-0.5, far=0.5, k=1)
critter("wings", c["savanna"] + 1.4, -27, pan=0.5, k=2)
critter("crow", c["badlands"] + 1.5, -31, pan=-0.6, far=0.8, k=2, rate=0.85)   # a far bird of prey
critter("owl", c["taiga"] + 1.1, -25, pan=0.4, far=0.4)
critter("owl", c["taiga"] + 2.5, -28, pan=-0.35, far=0.6, k=1)
critter("ice_crack", T.T_STOP + 0.9, -28, pan=0.55, far=0.5)
critter("ice_crack", T.T_STOP + 3.4, -31, pan=-0.4, far=0.7, k=1)
# a wolf, far off across the frozen lake, once he has stopped
place(crit, reverb(fft_band(WOLF, lo=250, hi=2600), rt60=3.2, wet=0.6), T.T_STOP + 0.55, gain=-29, pan=0.35, align="start")

# =============================================================================
# breath: panting after the stop, then the two cold breaths we see
# =============================================================================
place_stereo(breath, PANT, T.T_STOP + 0.12, gain=-20, fade_in=0.12, fade_out=0.9, length=1.75)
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
# music: one chord and one voice per biome, a note on every stride of his left foot
# =============================================================================
# pads: warm, strings and glass are major triads on their root, air a sus2; a bass note under a
# major pad a minor third below turns it into a minor seventh chord (D pad over B = Bm7)
SCORE = {
    "plains":        dict(pads=["pad_warm_D3"], bass="D2 A2", voice="felt_piano", pat="D4 Fs4 A4 D5 A4 Fs4"),
    "flower_forest": dict(pads=["pad_warm_G2"], bass="G2 D2", voice="harp", pat="G3 B3 D4 Fs4 D4 B3"),
    "cherry":        dict(pads=["pad_strings_D3"], bass="B1 Fs2", voice="koto", pat="B3 D4 E4 Fs4 A4 Fs4 E4 D4"),
    "birch":         dict(pads=["pad_air_A2"], bass="A2 E2", voice="harp", pat="A3 Cs4 E4 A4 E4 Cs4",
                          extra=("celesta", "A4 Cs5 E5", 3)),
    "dark_forest":   dict(pads=["pad_warm_Bb2"], bass="Bb1 F2", voice="felt_piano", pat="Bb3 D4 F4 D4", gain=-3),
    "pale_garden":   dict(pads=["pad_glass_Bb2"], bass="G2", voice="glass_pluck", pat="G4 Bb4 D5 F5", every=2, gain=-1),
    "swamp":         dict(pads=["pad_warm_F2"], bass="D2 A2", voice="pizzicato", pat="D3 F3 A3 C4 A3 F3"),
    "mangrove":      dict(pads=["pad_warm_C3"], bass="C2 G2", voice="pizzicato", pat="C4 E4 G4 E4"),
    "jungle":        dict(pads=["pad_strings_D3"], bass="D2 A2", voice="marimba", pat="D4 Fs4 A4 C5 A4 Fs4",
                          offbeat="E5 D4"),
    "bamboo":        dict(pads=["pad_warm_G2"], bass="E2 B1", voice="kalimba", pat="E4 G4 B4 D5 B4 G4"),
    "savanna":       dict(pads=["pad_strings_G2"], bass="G2 D2", voice="kalimba", pat="G4 B4 D5 G5 D5 B4",
                          extra=("handpan", "G4 D4", 4)),
    "desert":        dict(pads=["pad_warm_D3"], bass="D2 A2", voice="handpan", pat="D4 Eb4 Fs4 A4 G4 Fs4 Eb4 D4"),
    "badlands":      dict(pads=["pad_warm_F2", "pad_strings_A2"], bass="D2 | A2", voice="nylon_guitar",
                          pat="D4 A3 F4 A3 D4 A3 | E4 A3 Cs4 A3 E4 A3"),
    "mushroom":      dict(pads=["pad_glass_E3"], bass="D2", voice="music_box", pat="E5 Gs5 B5 Fs5 Gs5 E5", gain=-2),
    "taiga":         dict(pads=["pad_strings_D3"], bass="B1 Fs2", voice="felt_piano", pat="B3 D4 Fs4 A4 Fs4 D4"),
    "meadow":        dict(pads=["pad_warm_G2", "pad_strings_A2"], bass="G2 | A2", voice="felt_piano",
                          pat="G4 B4 D5 B4 | A4 Cs5 E5 Cs5", extra=("harp", "G3 D4 | A3 E4", 2)),
    "snowy":         dict(pads=["pad_glass_D3", "pad_strings_D3"], bass="D2", voice="celesta", pat="D5 Fs5 A5 D6 A5 Fs5",
                          extra=("felt_piano", "D4 Fs4 A4 D5 A4 Fs4", 1), gain=1),
}
NOTE_CACHE = {}


def N_(inst, nm):
    k = f"{inst}_{nm}"
    if k not in NOTE_CACHE:
        NOTE_CACHE[k] = note(k)
    return NOTE_CACHE[k]


PAD_CACHE = {}


def P_(name):
    if name not in PAD_CACHE:
        PAD_CACHE[name] = rms_norm(read(name), -18, 400)
    return PAD_CACHE[name]


def halves(spec):
    """'a b | c d' -> [['a','b'], ['c','d']]; 'a b' -> [['a','b']]"""
    return [h.split() for h in spec.split("|")]


left = [tf for tf, leg in TRACK.footfalls() if leg == 0]
right = [tf for tf, leg in TRACK.footfalls() if leg == 1]
seq = NAMES[1:]                                # the beach has its own walking motif
for si, name in enumerate(seq):
    s = SCORE[name]
    t0 = CUES[name]
    t1 = CUES[seq[si + 1]] if si + 1 < len(seq) else T.T_BRAKE
    mid = 0.5 * (t0 + t1)
    # pads, cross-faded over the cut
    pads = s["pads"]
    for k, pname in enumerate(pads):
        a = t0 if k == 0 else mid
        z = t1 if k == len(pads) - 1 else mid
        place_stereo(music, P_(pname), a - 0.6, gain=-25 + s.get("gain", 0) * 0.5, fade_in=0.9,
                     length=(z - a) + 1.6, fade_out=1.0)
    pats, basses = halves(s["pat"]), halves(s["bass"])
    steps = [tf for tf in left if t0 <= tf < t1]
    every = s.get("every", 1)
    for i, tf in enumerate(steps):
        h = 0 if (len(pats) == 1 or tf < mid) else 1
        pat = pats[h]
        v = T.speed(tf)
        if i % every == 0:
            place(music, N_(s["voice"], pat[(i // every) % len(pat)]), tf,
                  gain=-24 + 3 * (v / VMAX) + s.get("gain", 0) + rng.uniform(-1, 1), pan=float(rng.uniform(-0.35, 0.35)))
        if "extra" in s:
            inst, notes, n_every = s["extra"]
            ex = halves(notes)[h if len(halves(notes)) > 1 else 0]
            if i % n_every == 0:
                place(music, N_(inst, ex[(i // n_every) % len(ex)]), tf, gain=-27 + s.get("gain", 0), pan=float(rng.uniform(-0.5, 0.5)))
        if i % 4 == 0:                                       # bass on the bar
            bl = basses[h if len(basses) > 1 else 0]
            place(music, N_("upright_bass", bl[(i // 4) % len(bl)]), tf, gain=-21, pan=0.0)
    if "offbeat" in s:                                       # the jungle gets busy: notes on the right foot too
        ob = s["offbeat"].split()
        for i, tf in enumerate([tf for tf in right if t0 <= tf < t1]):
            place(music, N_(s["voice"], ob[i % len(ob)]), tf, gain=-30 + rng.uniform(-1, 1), pan=float(rng.uniform(-0.5, 0.5)))

# the beach: an airy Dsus2 and a walking motif on his slow steps
place_stereo(music, P_("pad_air_D3"), 0.0, gain=-24, fade_in=2.6, length=CUES["plains"] + 1.0, fade_out=1.4)
walk = [tf for tf, leg in falls if tf < CUES["plains"] - 0.2]
for tf, nm in zip(walk[1::2], ["D4", "A4", "Fs4", "E4", "D4", "A4"]):
    place(music, N_("felt_piano", nm), tf, gain=-21, pan=-0.15)
# over the bridge: a harp glissando
for k, nm in enumerate(["D3", "A3", "Cs4", "D4", "E4", "Fs4", "A4"]):
    place(music, N_("harp", nm), tr - 0.35 + 0.045 * k, gain=-25 - 0.4 * k, pan=-0.4 + 0.12 * k)
# he brakes: the music stops dead (its room keeps ringing)
music *= env_db([(0, 0), (T.T_BRAKE + 0.03, 0), (T.T_BRAKE + 0.22, -70), (T.T_STOP + 0.1, -70), (T.T_STOP + 0.15, 0), (61, 0)])
# the night: a wide D6/9 (a D triad and an E sus2), aurora sparkles, a harp as he faces us
place_stereo(music, P_("pad_glass_D3"), T.T_STOP + 0.2, gain=-21, fade_in=2.6)
place_stereo(music, P_("pad_air_E3"), T.T_STOP + 1.4, gain=-27, fade_in=2.4)
t, sparkle = T.T_STOP + 0.65, ["D5", "E5", "Fs5", "A5", "B5", "D6"]
while t < T.DURATION - 0.6:
    place(music, N_("celesta", sparkle[rng.integers(len(sparkle))]), t, gain=-28 + rng.uniform(-3, 1),
          pan=float(rng.uniform(-0.6, 0.6)))
    t += rng.uniform(0.32, 0.62)
for k, nm in enumerate(("D3", "A3", "D4", "Fs4", "A4")):
    place(music, N_("harp", nm), T.T_BODY_TURN[1] + 0.07 * k, gain=-20 - k * 0.6, pan=-0.35 + 0.17 * k)
place(music, N_("upright_bass", "D2"), T.T_BODY_TURN[1], gain=-24)
for tn, nm in ((T.DURATION - 1.75, "Fs4"), (T.DURATION - 1.49, "A4"), (T.DURATION - 1.23, "D5")):
    place(music, N_("felt_piano", nm), tn, gain=-24)
music = reverb(music, rt60=2.6, wet=0.32)
print(f"[audio] score: {len(NOTE_CACHE)} notes, {len(PAD_CACHE)} pads")

# =============================================================================
# mix, fades, loudness
# =============================================================================
feet = fft_eq(compress(feet, thresh=-14, ratio=2.5), bells=[(2600, -6.0, 1.6)], shelf=(5000, -7.0))
music = fft_eq(music, bells=[(110, 2.5, 2.0)])           # a little more warmth under the score
fx = compress(fx, thresh=-9, ratio=3.0, attack_ms=2.0, release_ms=120.0)   # tame the pass-by peaks
amb = compress(amb, thresh=-10, ratio=2.0, attack_ms=10.0, release_ms=300.0)
crit = compress(crit, thresh=-8, ratio=2.5, attack_ms=3.0, release_ms=150.0)
GAINS = dict(feet=-2, amb=12, crit=4, air=-1, fx=-4, breath=1, music=7)   # music-led, the places clearly heard
mix = feet * db(GAINS["feet"]) + amb * db(GAINS["amb"]) + crit * db(GAINS["crit"]) + air * db(GAINS["air"]) + fx * db(GAINS["fx"]) \
    + breath * db(GAINS["breath"]) + music * db(GAINS["music"])
mix = mix[:N]
if "--stems" in sys.argv:                    # each bus on its own, at mix level, for checking the balance
    top = max(1e-6, np.abs(mix).max())
    for name, b in (("feet", feet), ("amb", amb), ("crit", crit), ("air", air), ("fx", fx), ("breath", breath), ("music", music)):
        write(os.path.join(ROOT, "out", "stems", name + ".wav"), b[:N] * db(GAINS[name]) * 0.5 / top)
if "--report" in sys.argv:                   # level of each bus per biome (RMS dB at mix gain)
    print("[audio] " + "biome".ljust(14) + "".join(n.rjust(8) for n in GAINS))
    cues = [c for _, c in T.BIOMES] + [T.T_STOP, T.DURATION]
    names = NAMES + ["night"]
    for nm, a, z in zip(names, cues[:-1], cues[1:]):
        i0, i1 = int(a * SR), int(z * SR)
        row = []
        for n, b in (("feet", feet), ("amb", amb), ("crit", crit), ("air", air), ("fx", fx), ("breath", breath), ("music", music)):
            r = float(np.sqrt(((b[i0:i1] * db(GAINS[n])) ** 2).mean()) + 1e-9)
            row.append(f"{20 * math.log10(r):8.1f}")
        print("[audio] " + nm.ljust(14) + "".join(row))
fade = np.ones(N)
k = int(0.35 * SR)
fade[:k] = np.linspace(0, 1, k) ** 2
fade *= 1 - ssv(T.DURATION - 0.85, T.DURATION, np.arange(N) / SR)
mix *= fade[:, None]

tmp = OUT + ".tmp.wav"
write(tmp, mix / max(1e-6, np.abs(mix).max()) * 0.5)
r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", tmp, "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                   capture_output=True, text=True)
info = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
lufs = float(info["input_i"])
TARGET = -14.5
x = mix / max(1e-6, np.abs(mix).max()) * 0.5 * db(TARGET - lufs)
x = fft_eq(x, shelf=(6500, -2.0))                     # a touch less air on the whole mix
x, gr = limit(x, ceiling=-2.0)                        # room for the inter-sample peaks of AAC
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

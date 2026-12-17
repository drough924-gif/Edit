"""Build the soundtrack from the animation itself (system Python 3 + numpy + ffmpeg).

Everything is timed from timeline.py, the same source the picture is keyed from:
- footsteps: vanilla snow steps on every footfall of his gait, heavier as he speeds up;
  powder-snow swish while he brakes, a planted last step, two soft steps as he turns to us
- the frozen pond: his first foot lands with the game's ice (stone) step, then his boots hiss
  across the ice (CC0 recordings of boots sliding on ice) until he runs on
- the sprint-jump over the fallen spruce: push-off, silence in the air, a heavy landing
- wind (CC0 field recordings): wind over the open snow, plus a brighter rush that swells
  with his speed because the camera runs alongside him; wind in the spruces once he is in
  the grove; a quiet breeze at night
- campfire: vanilla crackles at random like in the game, fading in and panning as the
  camera comes closer to the fire
- the snow fox asleep by the fire: one soft vanilla fox snore once he has turned to us

Writes out/audio/soundtrack.wav (48 kHz stereo, measured to -16 LUFS integrated with true
peak at or below -1 dBTP), out/audio/SOUND.md (what plays when, and the measurements) and
out/audio/CREDITS.txt.

    python3 scripts/make_audio.py
"""
import json
import math
import os
import re
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, ".."))
MC = os.path.join(ROOT, "assets", "mc", "sounds")
AMB = os.path.join(ROOT, "assets", "ambience")
OUT = os.path.join(ROOT, "out", "audio")
SR = 48000
N = int(T.DURATION * SR)
TARGET_LUFS = -16.0          # calm, cozy piece: quieter than YouTube's -14 reference on purpose
CEILING_DBTP = -1.0
rng = np.random.default_rng(17)
TRACK = T.Track()
FIRE = T.fire_centre(TRACK)  # campfire centre, the same as in build_scene.py
CAM_Y = 0.5 - T.CAM_DIST


def load(path, af=None, start=0.0, dur=None):
    """Decode any audio file to float32 stereo at SR with ffmpeg."""
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}"]
    if dur is not None:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", path, "-ac", "2", "-ar", str(SR)]
    if af:
        cmd += ["-af", af]
    cmd += ["-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def db(x):
    return 10 ** (x / 20.0)


def repitch(x, pitch):
    """Play a clip faster/slower like Minecraft's pitch (changes speed and pitch together)."""
    if abs(pitch - 1.0) < 1e-3:
        return x
    n = int(len(x) / pitch)
    src = np.arange(n) * pitch
    return np.stack([np.interp(src, np.arange(len(x)), x[:, c]) for c in range(2)], -1).astype(np.float32)


def pan_gains(p):
    """Equal-power pan, p in [-1, 1]."""
    a = (np.clip(p, -1, 1) + 1) * math.pi / 4
    return np.cos(a), np.sin(a)


def place(bus, clip, t, gain=1.0, pan=0.0):
    i = int(round(t * SR))
    if i >= len(bus):
        return
    j0 = max(0, -i)
    clip = clip[j0:]
    i = max(i, 0)
    n = min(len(clip), len(bus) - i)
    if n <= 0:
        return
    g = np.atleast_1d(gain)
    p = np.atleast_1d(pan)
    if g.size > 1:
        g = g[j0:j0 + n]
    if p.size > 1:
        p = p[j0:j0 + n]
    gl, gr = pan_gains(p)
    bus[i:i + n, 0] += clip[:n, 0] * g * gl * math.sqrt(2)
    bus[i:i + n, 1] += clip[:n, 1] * g * gr * math.sqrt(2)


def env(keys, t):
    """Piecewise-smooth envelope from (time, dB) keys, returned as linear gain."""
    ts = np.array([k[0] for k in keys]); vs = np.array([k[1] for k in keys])
    out = np.empty_like(t)
    for i, x in enumerate(t):
        if x <= ts[0]:
            out[i] = vs[0]
        elif x >= ts[-1]:
            out[i] = vs[-1]
        else:
            j = np.searchsorted(ts, x) - 1
            u = (x - ts[j]) / (ts[j + 1] - ts[j])
            u = u * u * (3 - 2 * u)
            out[i] = vs[j] + (vs[j + 1] - vs[j]) * u
    return db(out)


def control(fn, rate=200):
    """Evaluate fn(t) at a control rate and stretch it to one value per audio sample."""
    tc = np.arange(0, T.DURATION + 2.0 / rate, 1.0 / rate)
    vc = np.array([fn(t) for t in tc])
    return np.interp(np.arange(N) / SR, tc, vc)


def cam_x(t):
    return TRACK.x_at(min(max(t, 0.0), T.DURATION)) + T.CAM_LEAD


notes = []
bus = {k: np.zeros((N, 2), np.float32) for k in ("steps", "wind", "fire", "fox")}
t_s = np.arange(N) / SR

# ------------------------------------------------------------------ footsteps
snow = [load(os.path.join(MC, f"step_snow{i}.ogg")) for i in range(1, 5)]
powder = [load(os.path.join(MC, f"block_powder_snow_step{i}.ogg")) for i in range(1, 11)]
last = -1
falls = TRACK.footfalls()
for (tf, leg) in falls:
    v = T.speed(tf)
    run = T.smoothstep(1.4, 10.5, v)
    k = rng.choice([i for i in range(4) if i != last]); last = k
    clip = repitch(snow[k], rng.uniform(0.92, 1.08) * (1.0 - 0.06 * run))
    gain = db(-19.0 + 7.0 * run + rng.uniform(-1.5, 1.5))
    pan = (-T.CAM_LEAD + (-0.06 if leg == 0 else 0.06)) / T.CAM_DIST
    place(bus["steps"], clip, tf, gain, pan)
    brake = T.smoothstep(11.9, 12.4, tf) * (1 - T.smoothstep(13.4, 13.7, tf))
    if brake > 0.05:      # boots dig in and plough the powder as he brakes
        pc = repitch(powder[rng.integers(10)], rng.uniform(0.85, 1.0))
        place(bus["steps"], pc, tf + 0.01, db(-15.0) * brake, pan)
notes.append(f"{len(falls)} footfalls from the gait (vanilla snow steps, pitch 0.92-1.08, "
             f"-19 dB walking to -12 dB sprinting); powder-snow swish layered while braking 11.9-13.7 s")
# planted last step at the stop, then two soft steps while he turns to the camera
place(bus["steps"], repitch(snow[2], 0.9), T.T_STOP - 0.04, db(-11.0), -0.05)
place(bus["steps"], repitch(powder[3], 0.8), T.T_STOP - 0.02, db(-17.0), -0.05)
# the turning steps land where build_scene.py's step_l / step_r bumps put the feet down again
turn_steps = (T.T_BODY_TURN[0] + 0.05 + 0.38, T.T_BODY_TURN[0] + 0.40 + 0.34)
for tt, p in zip(turn_steps, (0.96, 1.02)):
    place(bus["steps"], repitch(snow[rng.integers(4)], p), tt, db(-24.0), -0.05)
notes.append(f"planted step at {T.T_STOP:.2f} s; two soft turning steps at "
             f"{turn_steps[0]:.2f} s and {turn_steps[1]:.2f} s")

# ------------------------------------------------------------------ the frozen pond
# Ice is in the game's glass sound group, whose footsteps are the stone steps: his first foot
# lands on the ice with a stone step, the other joins it, then his boots hiss across the pond
# (two CC0 recordings of boots sliding on ice) until he runs on into the snow.
stone = [load(os.path.join(MC, f"step_stone{i}.ogg")) for i in range(1, 7)]
t_on = T.GLIDE[0] - 0.16                     # heel strike on the ice (as build_scene.py's spray)
t_off = T.GLIDE[1] + 0.14                    # his feet are running again
pan_g = -T.CAM_LEAD / T.CAM_DIST
place(bus["steps"], repitch(stone[1], 1.0), t_on, db(-19.0), pan_g - 0.01)
place(bus["steps"], repitch(stone[4], 1.06), t_on + 0.10, db(-25.0), pan_g + 0.01)
boot = load(os.path.join(AMB, "boot_slide.mp3"))
place(bus["steps"], boot, t_on + 0.02, db(-27.0), pan_g)
glide_len = t_off - t_on
long_sl = load(os.path.join(AMB, "long_slides.mp3"), af="highpass=f=120,lowpass=f=6000", start=40.30,
               dur=glide_len + 0.1)
tg = np.arange(len(long_sl)) / SR
shape = np.clip(tg / 0.18, 0, 1) * np.clip((glide_len - tg) / 0.30, 0, 1)
place(bus["steps"], long_sl * shape[:, None].astype(np.float32), t_on + 0.06, db(-24.0), pan_g)
notes.append(f"frozen pond: stone (ice) steps at {t_on:.2f} s, boots sliding on ice {t_on:.2f}-{t_off:.2f} s "
             "(CC0 recordings, the long one low-passed at 6 kHz to soften its grit)")

# ------------------------------------------------------------------ the sprint-jump
# a hard push-off step, silence in the air, then he lands in the snow: a heavy step with a
# powder burst, and his second foot a moment later
pan_j = -T.CAM_LEAD / T.CAM_DIST
place(bus["steps"], repitch(snow[1], 0.95), T.JUMP[0] - 0.01, db(-12.0), pan_j)
place(bus["steps"], repitch(snow[3], 0.86), T.JUMP[1], db(-9.0), pan_j)
place(bus["steps"], repitch(powder[5], 0.9), T.JUMP[1] + 0.01, db(-14.0), pan_j)
place(bus["steps"], repitch(snow[0], 0.97), T.JUMP[1] + 0.09, db(-15.0), pan_j)
notes.append(f"sprint-jump over the fallen spruce: push-off step at {T.JUMP[0]:.2f} s, landing "
             f"(heavy snow step + powder burst + second foot) at {T.JUMP[1]:.2f} s")

# ------------------------------------------------------------------ wind
sources = json.load(open(os.path.join(AMB, "sources.json")))
L = T.DURATION + 0.5
open_w = load(os.path.join(AMB, "open_wind.mp3"), af="highpass=f=60", start=139.5, dur=L)[:N]
rush = load(os.path.join(AMB, "open_wind.mp3"), af="highpass=f=700,lowpass=f=9000", start=176.0, dur=L)[:N]
trees = load(os.path.join(AMB, "tree_wind.mp3"), af="highpass=f=160", start=13.0, dur=L)[:N]
g_open = env([(0, -23), (7.5, -22), (10.5, -22), (11.6, -31), (13.5, -35), (17, -37)], t_s)
g_trees = env([(0, -60), (10.4, -60), (11.6, -27), (13.2, -28), (14.5, -31), (17, -32)], t_s)
spd = control(T.speed)
g_rush = db(-42.0 + 18.0 * np.clip((spd - 3.0) / 7.5, 0, 1) ** 1.3) * env([(0, 0), (11.2, 0), (12.2, -6)], t_s)
bus["wind"] += open_w * g_open[:, None] + rush * g_rush[:, None] + trees * g_trees[:, None]
notes.append("wind over the open snow -23..-22 dB until the grove, then settling to -37 dB at night")
notes.append("speed rush (the same recording, 700 Hz-9 kHz) rises from -42 dB at a walk to -24 dB at full sprint")
notes.append("wind in the spruces fades in from 10.4 s (to -27 dB) and stays as a soft rustle by the fire")

# ------------------------------------------------------------------ campfire
crackle = [load(os.path.join(MC, f"block_campfire_crackle{i}.ogg")) for i in range(1, 7)]
fire_gain = control(lambda t: max(0.0, 1.0 - math.hypot(FIRE[0] - cam_x(t), FIRE[1] - CAM_Y) / 26.0) ** 1.6)
fire_pan = control(lambda t: 0.75 * (FIRE[0] - cam_x(t)) / math.hypot(FIRE[0] - cam_x(t), FIRE[1] - CAM_Y))
t = -4.0
n_crackles = 0
while t < T.DURATION:
    t += rng.exponential(1 / 0.45)
    vol = 0.5 + rng.random()                              # the game's own volume and pitch ranges
    clip = repitch(crackle[rng.integers(6)], 0.6 + 0.7 * rng.random())
    i0 = int(round(t * SR))
    idx = np.clip(np.arange(i0, i0 + len(clip)), 0, N - 1)
    place(bus["fire"], clip, t, db(-9.0) * vol * fire_gain[idx], fire_pan[idx])
    n_crackles += 1
notes.append(f"{n_crackles} vanilla campfire crackles (volume 0.5-1.5, pitch 0.6-1.3 as in the game), "
             "faded in by distance (silent beyond 26 m) and panned by where the fire is in frame")

# ------------------------------------------------------------------ the sleeping fox
FOX = T.fox_spot(TRACK)      # the same spot build_scene.py lays it down on
fox_pan = control(lambda t: 0.75 * (FOX[0] - cam_x(t)) / math.hypot(FOX[0] - cam_x(t), FOX[1] - CAM_Y))
T_SNORE = T.T_BODY_TURN[1] + 0.05
snore = repitch(load(os.path.join(MC, "mob_fox_sleep1.ogg")), 1.02)
i0 = int(round(T_SNORE * SR))
idx = np.clip(np.arange(i0, i0 + len(snore)), 0, N - 1)
# the game plays entity.fox.sleep at volume 0.8 next to the crackles' 0.5-1.5: kept at that balance, a
# soft breath under the fire
place(bus["fox"], snore, T_SNORE, db(-9.0) * 0.8 * fire_gain[idx], fox_pan[idx])
notes.append(f"the sleeping snow fox: one vanilla fox snore (mob/fox/sleep1) at {T_SNORE:.2f} s, right after he "
             "has turned to us, panned to where the fox lies, at its in-game level next to the crackles")

# ------------------------------------------------------------------ mix, loudness
mix = bus["steps"] + bus["wind"] + bus["fire"] + bus["fox"]
fade_in = np.clip(t_s / 0.4, 0, 1) ** 2
fade_out = np.clip((T.DURATION - t_s) / 1.2, 0, 1) ** 1.5
mix *= (fade_in * fade_out)[:, None]
os.makedirs(OUT, exist_ok=True)


def write_wav(path, x):
    pcm = np.clip(x, -1, 1)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_s24le", path], input=pcm.astype(np.float32).tobytes(), check=True)


def measure(path):
    r = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    summ = r[r.rfind("Summary:"):]
    i = float(re.search(r"I:\s+(-?[\d.]+) LUFS", summ).group(1))
    lra = float(re.search(r"LRA:\s+(-?[\d.]+) LU", summ).group(1))
    tp = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", summ).group(1))
    return i, lra, tp


tmp = os.path.join(OUT, "_pre.wav")
final = os.path.join(OUT, "soundtrack.wav")
write_wav(tmp, mix)
i0, _, _ = measure(tmp)
gain_db = TARGET_LUFS - i0
for _ in range(4):      # level to the target, limit the odd peak, and re-level what the limiter took
    write_wav(tmp, mix * db(gain_db))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-af",
                    f"alimiter=limit={db(CEILING_DBTP - 0.6):.4f}:attack=2:release=60:level=false",
                    "-c:a", "pcm_s24le", final], check=True)
    i2, lra2, tp2 = measure(final)
    if abs(i2 - TARGET_LUFS) <= 0.2 and tp2 <= CEILING_DBTP:
        break
    gain_db += TARGET_LUFS - i2
os.remove(tmp)
for k, b in bus.items():   # stems, for checking the balance by ear
    write_wav(os.path.join(OUT, f"stem_{k}.wav"), b * db(gain_db) * (fade_in * fade_out)[:, None])
print(f"[audio] {final}: {i2:.1f} LUFS integrated, LRA {lra2:.1f} LU, true peak {tp2:.1f} dBTP")

with open(os.path.join(OUT, "SOUND.md"), "w") as fh:
    fh.write("# Sound\n\nBuilt by `scripts/make_audio.py` from the animation timeline, so every sound "
             "sits on the motion it belongs to.\n\n")
    fh.write("".join(f"- {n}\n" for n in notes))
    fh.write(f"\nMeasured on the final mix: {i2:.1f} LUFS integrated (target {TARGET_LUFS:.0f}), "
             f"loudness range {lra2:.1f} LU, true peak {tp2:.1f} dBTP (ceiling {CEILING_DBTP:.0f}).\n"
             "Measure again on the exported MP4.\n")
with open(os.path.join(OUT, "CREDITS.txt"), "w") as fh:
    fh.write("Sound credits\n\n")
    fh.write("Footsteps, campfire crackles and the fox snore: Minecraft game sounds (Mojang Studios), used under the "
             "Minecraft Usage Guidelines.\n\n")
    for s in sources:
        fh.write(f'"{s["title"]}" by {s["user"]} via Freesound ({s["license"]}, checked {s["checked"]}; '
                 f"credit given voluntarily): {s['page']}\n")
print("[audio] wrote SOUND.md, CREDITS.txt and stems")

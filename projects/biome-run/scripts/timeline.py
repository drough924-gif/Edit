"""Single source of truth for timing: speed ramp, gait, biome cue points, camera
moves and the sunrise-to-night light path. Imported by world.py and build_scene.py
(inside Blender) and by make_audio.py (system Python), so picture and sound line up.

One continuous run through the Overworld in 60 s: a beach at sunrise, then every
land biome in turn, and a stop under the aurora on the snowy plains.
"""
import math

FPS = 60
DURATION = 60.0
FRAMES = int(round(DURATION * FPS))

PX = 0.9375 / 16.0          # one skin pixel in metres (player is 1.875 m tall)
LEG = 12 * PX               # hip-to-sole length

# --- speed ramp: (time s, speed m/s), eased between keys -------------------
SPEED_KEYS = [(0.0, 1.4), (1.9, 1.4), (4.3, 5.6), (6.6, 9.3), (22.4, 9.3), (24.2, 8.2), (30.6, 8.2),
              (32.4, 10.0), (40.8, 10.0), (42.4, 9.0), (52.6, 9.0), (54.6, 0.0)]
T_STOP = SPEED_KEYS[-1][0]
T_BRAKE = SPEED_KEYS[-2][0]

# --- end beat (after the stop) ----------------------------------------------
T_HEAD_TURN = (T_STOP + 0.25, T_STOP + 0.95)     # head swings toward the camera
T_BODY_TURN = (T_STOP + 0.50, T_STOP + 1.35)     # body follows
T_BREATH = [T_STOP + 1.75, T_STOP + 3.05]        # cold-breath puffs once he faces us

# --- the biomes, in running order, with the time their border crosses frame centre ---
BIOMES = [
    ("beach", 0.0),           # ocean and beach at sunrise
    ("plains", 4.7),          # sunflower plains, with a river and a plank bridge
    ("flower_forest", 8.1),
    ("cherry", 11.3),         # cherry grove
    ("birch", 14.5),          # old-growth birch forest
    ("dark_forest", 17.4),
    ("pale_garden", 20.5),
    ("swamp", 22.6),
    ("mangrove", 25.1),
    ("jungle", 27.6),
    ("bamboo", 30.6),         # bamboo jungle
    ("savanna", 32.6),
    ("desert", 35.6),
    ("badlands", 38.6),
    ("mushroom", 41.8),       # mushroom fields, an island in the sea
    ("taiga", 44.6),
    ("meadow", 47.6),         # meadow under the peaks
    ("snowy", 50.8),          # snowy plains and ice spikes, to the end
]
BIOME_NAMES = [b[0] for b in BIOMES]
T_RIVER = 6.5                 # the plank bridge crosses frame centre

# --- camera: (time, distance from path, height, pitch deg, lead, lens mm, yaw deg) ---
# a crane down from a wide sunrise shot, then a side-on track whose framing breathes
# with the land: low and wide under the giant trees, higher over the mesas
CAM_KEYS = [
    (0.0, 20.0, 7.5, -10.0, 3.2, 22.0, 2.0),
    (1.8, 16.5, 5.4, -7.0, 2.6, 24.0, 1.5),
    (4.2, 9.0, 1.8, -1.0, 0.8, 29.0, 0.5),
    (6.0, 7.6, 1.2, 1.0, 0.42, 32.0, 0.0),
    (10.6, 7.6, 1.2, 1.0, 0.42, 32.0, 0.0),
    (12.4, 8.4, 1.9, -1.5, 0.42, 30.0, 0.0),     # cherry grove: a little higher, petals on the ground
    (15.2, 7.6, 1.3, 1.5, 0.42, 32.0, 0.0),
    (18.6, 6.9, 0.9, 4.0, 0.42, 29.0, 0.0),      # dark forest: closer, looking up into the canopy
    (22.0, 7.6, 1.2, 1.5, 0.42, 32.0, 0.0),
    (25.6, 7.6, 1.1, 2.0, 0.42, 31.0, 0.0),
    (28.6, 7.0, 0.65, 6.5, 0.42, 26.0, 0.0),     # jungle: low and wide under the giants
    (31.4, 7.4, 0.9, 3.0, 0.42, 29.0, 0.0),
    (33.6, 9.0, 1.4, 1.0, 0.42, 30.0, 0.0),      # savanna: wider
    (36.6, 8.4, 1.1, 1.5, 0.42, 31.0, 0.0),
    (39.6, 10.0, 2.3, 1.0, 0.42, 27.0, 0.0),     # badlands: up, to show the mesas
    (42.6, 7.8, 1.2, 1.0, 0.42, 32.0, 0.0),
    (45.6, 7.6, 1.0, 2.5, 0.42, 30.0, 0.0),
    (48.6, 8.2, 0.85, 4.5, 0.42, 29.0, 0.0),     # meadow: look up at the peaks
    (51.6, 7.6, 1.2, 1.0, 0.42, 32.0, 0.0),
    (T_BRAKE, 7.6, 1.2, 1.0, 0.42, 32.0, 0.0),
]
# the end beat: after he stops the camera dollies in and zooms a little, so the turn,
# his face and the cold breath read; he ends on the left third with the moon on the right
T_PUSH = (T_STOP + 0.05, T_STOP + 2.85)
END_DIST, END_HEIGHT, END_PITCH, END_LEAD, END_LENS = 4.3, 1.35, 1.0, 0.72, 36.0
CAM_DIST, CAM_HEIGHT, LENS = 7.6, 1.2, 32.0   # the standard running frame
ACC_GAIN = 0.30      # camera lags when he speeds up and runs on a bit when he brakes (m per m/s^2)

# --- things that pass right in front of the lens, at biome borders (time they cross centre) ---
WIPES = [(10.55, "oak"), (16.9, "birch"), (27.3, "jungle"), (32.3, "bamboo"), (38.35, "cactus"),
         (44.35, "spruce"), (50.55, "spike")]
WIPE_GAP = 3.0       # metres in front of the lens


def smoothstep(a, b, x):
    if b == a:
        return 1.0 if x >= b else 0.0
    u = min(1.0, max(0.0, (x - a) / (b - a)))
    return u * u * (3 - 2 * u)


def speed(t):
    ks = SPEED_KEYS
    if t <= ks[0][0]:
        return ks[0][1]
    for (t0, v0), (t1, v1) in zip(ks, ks[1:]):
        if t0 <= t <= t1:
            return v0 + (v1 - v0) * smoothstep(t0, t1, t)
    return ks[-1][1]


def stride_freq(v):
    """Steps cycles per second for a given speed (walk ~0.9 Hz, sprint ~2.3 Hz)."""
    return 0.74 * math.sqrt(max(v, 0.0))


def swing_amp(v):
    """Leg swing amplitude (rad) that keeps the planted foot from sliding."""
    f = stride_freq(v)
    return 0.0 if f <= 1e-6 else v / (2 * math.pi * f * LEG)


class Track:
    """Integrates distance and gait phase at 10x the frame rate."""

    def __init__(self):
        sub = 10
        dt = 1.0 / (FPS * sub)
        n = int(DURATION / dt) + sub * 2
        self.dt = dt
        self.x = [0.0] * (n + 1)
        self.phase = [0.0] * (n + 1)
        for i in range(n):
            t = i * dt
            v = speed(t + dt / 2)
            self.x[i + 1] = self.x[i] + v * dt
            self.phase[i + 1] = self.phase[i] + stride_freq(v) * dt
        self.n = n

    def _lerp(self, arr, t):
        f = t / self.dt
        i = max(0, min(self.n - 1, int(f)))
        u = f - i
        return arr[i] * (1 - u) + arr[i + 1] * u

    def x_at(self, t):
        return self._lerp(self.x, t)

    def phase_at(self, t):
        return self._lerp(self.phase, t)

    def footfalls(self):
        """Times where a foot passes under the hip (phase crosses k/2)."""
        out = []
        for i in range(self.n):
            a, b = self.phase[i] * 2, self.phase[i + 1] * 2
            if math.floor(b) > math.floor(a) and speed(i * self.dt) > 0.05:
                out.append((i * self.dt, int(math.floor(b)) % 2))  # (time, 0=right 1=left)
        return out


# --- sky path ------------------------------------------------------------
# Directions as (azimuth deg, elevation deg); azimuth 0 = straight ahead of the
# camera (+Y), positive = to the right (+X). The sun rises over the open sea ahead
# of him, backlights the morning forests, climbs behind the camera for midday and
# sets behind-left, so the land is front-lit in the afternoon and the pink twilight
# and the moon rise ahead of him.
SUN_KEYS = [
    (0.0, -14, 0.8), (4.0, -8, 5.0), (8.0, 4, 10), (12.0, 22, 16), (17.0, 48, 27), (24.0, 85, 42),
    (30.0, 118, 50), (36.0, 147, 41), (40.0, 163, 27), (43.0, 175, 16), (45.5, 184, 8.5),
    (48.8, 192, 0.0), (50.8, 196, -4.5), (53.0, 200, -9), (56.0, 206, -14), (60.0, 211, -18),
]
MOON_KEYS = [(0.0, 26, -22), (45.0, 27, -6), (48.5, 26, -0.5), (51.5, 24, 3.6), (54.0, 22, 6.4),
             (56.5, 20, 8.2), (60.0, 17, 9.8)]


def _dir(az, el):
    az, el = math.radians(az), math.radians(el)
    return (math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el))


def _catmull(keys, t):
    """Catmull-Rom through direction vectors, renormalised (smooth great-circle-ish path)."""
    pts = [(k[0], _dir(k[1], k[2])) for k in keys]
    if t <= pts[0][0]:
        return pts[0][1]
    if t >= pts[-1][0]:
        return pts[-1][1]
    for i in range(len(pts) - 1):
        if pts[i][0] <= t <= pts[i + 1][0]:
            break
    p0 = pts[max(0, i - 1)][1]
    p1, p2 = pts[i][1], pts[i + 1][1]
    p3 = pts[min(len(pts) - 1, i + 2)][1]
    u = (t - pts[i][0]) / (pts[i + 1][0] - pts[i][0])
    u2, u3 = u * u, u * u * u
    v = [0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * u + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * u2
                + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * u3) for k in range(3)]
    n = math.sqrt(sum(c * c for c in v))
    return tuple(c / n for c in v)


def sun_dir(t):
    return _catmull(SUN_KEYS, t)


def moon_dir(t):
    return _catmull(MOON_KEYS, t)


def az_el(d):
    return math.degrees(math.atan2(d[0], d[1])), math.degrees(math.asin(max(-1, min(1, d[2]))))


def night_amount(t):
    """0 = full day, 1 = full night (drives stars, night sky, exposure)."""
    return smoothstep(49.0, 55.0, t)


# --- camera path -----------------------------------------------------------
def smoother(a, b, x):
    u = min(1.0, max(0.0, (x - a) / (b - a)))
    return u * u * u * (u * (u * 6 - 15) + 10)


def _tangent(kp, k, kn, c):
    """Slope at key k for channel c: Catmull-Rom, but zero at a local extreme and limited
    (Fritsch-Carlson) so the curve never overshoots its keys."""
    if kp is k or kn is k:
        return 0.0
    d0 = (k[c] - kp[c]) / (k[0] - kp[0])
    d1 = (kn[c] - k[c]) / (kn[0] - k[0])
    if d0 * d1 <= 0:
        return 0.0
    m = (kn[c] - kp[c]) / (kn[0] - kp[0])
    return math.copysign(min(abs(m), 3 * abs(d0), 3 * abs(d1)), m)


def spline(keys, t):
    """Smooth monotone curve through (t, v0, v1, ...) keys with flat ends; returns the values."""
    if t <= keys[0][0]:
        return keys[0][1:]
    if t >= keys[-1][0]:
        return keys[-1][1:]
    for i in range(len(keys) - 1):
        if keys[i][0] <= t <= keys[i + 1][0]:
            break
    k1, k2 = keys[i], keys[i + 1]
    k0 = keys[i - 1] if i > 0 else k1
    k3 = keys[i + 2] if i + 2 < len(keys) else k2
    h = k2[0] - k1[0]
    u = (t - k1[0]) / h
    h00, h10 = 2 * u ** 3 - 3 * u ** 2 + 1, u ** 3 - 2 * u ** 2 + u
    h01, h11 = -2 * u ** 3 + 3 * u ** 2, u ** 3 - u ** 2
    return tuple(h00 * k1[c] + h10 * h * _tangent(k0, k1, k2, c) + h01 * k2[c] + h11 * h * _tangent(k1, k2, k3, c)
                 for c in range(1, len(k1)))


def _accel(t, h=0.02):
    return (speed(t + h) - speed(t - h)) / (2 * h)


def accel_smooth(t, sigma=0.35):
    """Gaussian-smoothed acceleration, so the camera reacts like a person, not a sensor."""
    tot, acc = 0.0, 0.0
    for k in range(-12, 13):
        dt = k * sigma / 4
        w = math.exp(-0.5 * (dt / sigma) ** 2)
        tot += w
        acc += w * _accel(t + dt)
    return acc / tot


def _hand(t, seed):
    """Smooth pseudo-random wobble in [-1, 1] (a sum of incommensurate sines)."""
    return (0.55 * math.sin(2 * math.pi * (0.23 * t) + seed) + 0.3 * math.sin(2 * math.pi * (0.61 * t) + 2.1 * seed)
            + 0.15 * math.sin(2 * math.pi * (1.37 * t) + 3.7 * seed))


def camera(t, track):
    """World position (x, y, z), pitch/yaw/roll in degrees, lens (mm) and focus distance."""
    dist, height, pitch, lead, lens, yaw = spline(CAM_KEYS, t)
    u = smoother(*T_PUSH, t)
    dist += (END_DIST - dist) * u
    lead += (END_LEAD - lead) * u
    height += (END_HEIGHT - height) * u
    pitch += (END_PITCH - pitch) * u
    lens += (END_LENS - lens) * u
    off = max(-1.0, min(0.85, -ACC_GAIN * accel_smooth(t)))
    run = smoothstep(3.0, 9.0, speed(t))
    shake = 0.35 + 0.65 * run * (1 - u)          # a touch more life while he sprints
    x = track.x_at(t) + lead + off + 0.012 * _hand(t, 1.0) * shake
    y = 0.5 - dist
    z = height + 0.010 * _hand(t, 2.0) * shake
    pitch = pitch + 0.16 * _hand(t, 3.0) * shake
    yaw = yaw + 0.20 * _hand(t, 4.0) * shake
    roll = 0.12 * _hand(t, 5.0) * shake
    return (x, y, z), (pitch, yaw, roll), lens, dist


def half_fov(lens):
    """Horizontal half field of view (deg) on the 36 mm wide sensor."""
    return math.degrees(math.atan(18.0 / lens))


# --- fill light: a soft spot beside the camera, aimed at his chest (it lights him only) -----
FILL_OFFSET = (-0.9, -1.2, 0.9)       # from the camera (m)
CHEST_Z = 1.25
# its on-screen strength (irradiance on him times 2^exposure): a lift against the sunrise,
# gentle by day, a clear key on his face at night, where the moon is behind him
FILL_SCREEN = [(0.0, 1.0), (4.5, 0.8), (8.0, 0.7), (14.0, 0.6), (43.5, 0.6), (45.5, 0.42), (47.5, 0.5),
               (49.5, 0.8), (52.0, 1.0), (54.0, 1.15), (55.4, 1.4), (56.6, 2.2), (60.0, 2.25)]


def fill_pos(t, track):
    c = camera(t, track)[0]
    return tuple(c[k] + FILL_OFFSET[k] for k in range(3))


def chest(t, track):
    return (track.x_at(t), 0.5, CHEST_Z)


# --- shared layout facts (world.py places them, make_audio.py hears them) -----
def cam_x(t, track):
    return camera(t, track)[0][0]


def biome_borders(track):
    """x (at the path) where each biome begins: it crosses frame centre at its cue time."""
    return [(-1e9 if t <= 0 else cam_x(t, track)) for _, t in BIOMES]


def wipe_positions(track):
    """(x, y, kind) of the things that pass right in front of the lens."""
    out = []
    for t, kind in WIPES:
        (cx, cy, _), _, _, _ = camera(t, track)
        out.append((cx, cy + WIPE_GAP, kind))
    return out


def river_x(track):
    return cam_x(T_RIVER, track)

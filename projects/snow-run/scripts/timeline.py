"""Single source of truth for timing: speed ramp, gait, biome cue points and the
day-to-night light path. Imported by build_scene.py (inside Blender) and by
make_audio.py (system Python), so picture and sound always line up.
"""
import math

FPS = 60
DURATION = 18.0
FRAMES = int(round(DURATION * FPS))

PX = 0.9375 / 16.0          # one skin pixel in metres (player is 1.875 m tall)
LEG = 12 * PX               # hip-to-sole length

# --- speed ramp: (time s, speed m/s), eased between keys -------------------
SPEED_KEYS = [(0.0, 1.45), (2.4, 1.45), (5.4, 4.3), (8.3, 10.5), (11.9, 10.5), (13.7, 0.0)]
T_STOP = SPEED_KEYS[-1][0]

# --- end beat (after the stop) ----------------------------------------------
T_HEAD_TURN = (13.95, 14.65)      # head swings toward the camera
T_BODY_TURN = (14.20, 15.05)      # body follows
T_BREATH = [15.45, 16.75]         # cold-breath puffs once he faces us

# --- biome cue times: the border crosses the frame centre around then ----
T_ICE, T_SLOPE, T_GROVE = 4.6, 8.0, 11.0

CAM_DIST = 7.6       # camera distance from the path (m) while he runs
CAM_HEIGHT = 1.2     # a little below his eye line, so he reads heroic against the sky
CAM_PITCH = 1.0      # degrees looking up while he runs
CAM_LEAD = 0.42      # camera sits this far ahead of him, so he is a touch left of centre
LENS = 32.0
# the end beat: after he stops the camera dollies in and zooms a little, so the turn,
# his face and the cold breath read; he ends on the left third with the moon on the right
T_PUSH = (13.75, 16.55)
END_DIST, END_HEIGHT, END_PITCH, END_LEAD, END_LENS = 4.3, 1.35, 1.0, 0.72, 36.0
ACC_GAIN = 0.30      # camera lags when he speeds up and runs on a bit when he brakes (m per m/s^2)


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
    """Steps cycles per second for a given speed (walk ~0.9 Hz, sprint ~2.4 Hz)."""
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
# camera (+Y), positive = to the right (+X). The sun arcs from behind the
# camera, over the top, and sets just left of frame centre.
SUN_KEYS = [
    (0.0, 125, 38), (3.0, 95, 32), (5.5, 40, 22), (7.5, -5, 13), (9.0, -14, 7),
    (10.2, -17, 2.5), (11.0, -19, -0.5), (12.2, -21, -5), (14.0, -23, -10), (17.0, -25, -15), (18.0, -26, -16.5),
]
MOON_KEYS = [(0.0, 24, -14), (9.5, 22, -5), (11.0, 21, 0.5), (13.0, 19.5, 5.0), (15.0, 18, 7.8), (18.0, 17, 9.5)]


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
    return smoothstep(10.4, 14.2, t)


# --- camera path -----------------------------------------------------------
def smoother(a, b, x):
    u = min(1.0, max(0.0, (x - a) / (b - a)))
    return u * u * u * (u * (u * 6 - 15) + 10)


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
    u = smoother(*T_PUSH, t)
    dist = CAM_DIST + (END_DIST - CAM_DIST) * u
    lead = CAM_LEAD + (END_LEAD - CAM_LEAD) * u
    off = max(-1.0, min(0.85, -ACC_GAIN * accel_smooth(t)))
    run = smoothstep(3.0, 9.0, speed(t))
    shake = 0.35 + 0.65 * run * (1 - u)          # a touch more life while he sprints
    x = track.x_at(t) + lead + off + 0.012 * _hand(t, 1.0) * shake
    y = 0.5 - dist
    z = CAM_HEIGHT + (END_HEIGHT - CAM_HEIGHT) * u + 0.010 * _hand(t, 2.0) * shake
    pitch = CAM_PITCH + (END_PITCH - CAM_PITCH) * u + 0.16 * _hand(t, 3.0) * shake
    yaw = 0.20 * _hand(t, 4.0) * shake
    roll = 0.12 * _hand(t, 5.0) * shake
    lens = LENS + (END_LENS - LENS) * u
    return (x, y, z), (pitch, yaw, roll), lens, dist


# --- shared layout facts (build_scene.py places them, make_audio.py hears them) -----
# --- fill light: a soft spot beside the camera, aimed at his chest (it lights him only) -----
FILL_OFFSET = (-0.9, -1.2, 0.9)       # from the camera (m)
CHEST_Z = 1.25
# its on-screen strength (irradiance on him times 2^exposure): a gentle lift in daylight and in
# the grove, a clear key on his face at night, where the moon is behind him
FILL_SCREEN = [(0.0, 0.6), (9.5, 0.6), (10.6, 0.8), (12.0, 0.8), (13.0, 1.05), (14.0, 1.15),
               (15.0, 1.5), (16.2, 2.2), (18.0, 2.25)]


def fill_pos(t, track):
    c = camera(t, track)[0]
    return tuple(c[k] + FILL_OFFSET[k] for k in range(3))


def chest(t, track):
    return (track.x_at(t), 0.5, CHEST_Z)


def biome_borders(track):
    """x of the plains/ice, ice/slopes and slopes/grove borders (they cross frame centre at the cue)."""
    return tuple(track.x_at(t) + CAM_LEAD for t in (T_ICE, T_SLOPE, T_GROVE))


def wipe_blocks(track):
    """Block x of the things that pass right in front of the lens: one ice spike, two spruce trunks."""
    b_ice, _, b_grove = biome_borders(track)
    return {"spike": int(b_ice + 11), "trunk1": int(b_grove) + 1, "trunk2": int(b_grove) + 10}

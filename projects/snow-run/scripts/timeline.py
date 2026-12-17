"""Single source of truth for timing: speed ramp, gait, biome cue points and the
day-to-night light path. Imported by build_scene.py (inside Blender) and by
make_audio.py (system Python), so picture and sound always line up.
"""
import math

FPS = 60
DURATION = 17.0
FRAMES = int(round(DURATION * FPS))

PX = 0.9375 / 16.0          # one skin pixel in metres (player is 1.875 m tall)
LEG = 12 * PX               # hip-to-sole length

# --- speed ramp: (time s, speed m/s), eased between keys -------------------
SPEED_KEYS = [(0.0, 1.45), (2.4, 1.45), (5.4, 4.3), (8.3, 10.5), (11.9, 10.5), (13.7, 0.0)]
T_STOP = SPEED_KEYS[-1][0]

# --- end beat (after the stop) ----------------------------------------------
T_HEAD_TURN = (13.95, 14.65)      # head swings toward the camera
T_BODY_TURN = (14.20, 15.05)      # body follows
T_BREATH = [15.55, 16.55]         # cold-breath puffs once he faces us

# --- biome cue times: the border crosses the frame centre around then ----
T_ICE, T_SLOPE, T_GROVE = 4.6, 8.0, 11.0

CAM_DIST = 7.6       # camera distance from the path (m)
CAM_HEIGHT = 1.55
CAM_TILT = 3.5       # degrees looking down
CAM_LEAD = 0.42      # camera sits this far ahead of him, so he is a touch left of centre
LENS = 32.0
FRAME_TOP_EL = math.degrees(math.atan(10.125 / LENS)) - CAM_TILT   # elevation of the frame's top edge


FIRE_AHEAD = 1.4     # the campfire waits this far ahead of where he stops (m), one block toward the camera

# --- what each biome does to him ------------------------------------------------
# snowy plains: a vanilla snow layer (1/8 block) covers the ground; his feet sink into it and
#   leave footprints. ice spikes: a frozen pond crosses the path; he steps onto it and glides
#   across with his legs still and his arms out for balance (the gait phase stops), then runs on.
SNOW_LAYER_H = 0.125
GLIDE = (5.82, 6.80)        # gliding over the ice, fully in the glide pose between these times
GLIDE_IN, GLIDE_OUT = 0.12, 0.22


def glide_amount(t):
    """0 = running, 1 = gliding on the ice (legs still)."""
    a, b = GLIDE
    return smoothstep(a - GLIDE_IN, a, t) * (1 - smoothstep(b, b + GLIDE_OUT, t))


# snowy slopes: a spruce has fallen across the path below the grove; he sprint-jumps it like a
# player does (a quick, high Minecraft jump), landing in the snow on the other side
JUMP = (10.00, 10.58)       # take-off and landing
JUMP_H = 1.15               # apex height of his feet (m); the log is one block high


def jump_height(t):
    a, b = JUMP
    if t <= a or t >= b:
        return 0.0
    u = (t - a) / (b - a)
    return 4 * JUMP_H * u * (1 - u)


def jump_amount(t):
    """0 = running, 1 = in the leap pose."""
    a, b = JUMP
    return smoothstep(a - 0.10, a + 0.08, t) * (1 - smoothstep(b - 0.06, b + 0.14, t))


def freeze_amount(t):
    """How much the running gait is paused (gliding or in the air)."""
    return max(glide_amount(t), jump_amount(t))


def fire_centre(track):
    """Centre of the campfire block he runs to: ahead of his stop, so he arrives at it."""
    x_end = track.x_at(DURATION)
    return (math.floor(x_end + FIRE_AHEAD) + 0.5, -0.5)


FOX_FROM_FIRE = (1.40, 0.15)   # the snow fox asleep by the campfire: its middle, from the fire's centre (m)


def fox_spot(track):
    fx, fy = fire_centre(track)
    return (fx + FOX_FROM_FIRE[0], fy + FOX_FROM_FIRE[1])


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
            self.phase[i + 1] = self.phase[i] + stride_freq(v) * (1 - freeze_amount(t + dt / 2)) * dt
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
            if math.floor(b) > math.floor(a) and speed(i * self.dt) > 0.05 and freeze_amount(i * self.dt) < 0.5:
                out.append((i * self.dt, int(math.floor(b)) % 2))  # (time, 0=right 1=left)
        return out

    def stances(self):
        """Footprints: for every footfall the OTHER foot is planted, centred under the hip.
        Returns (t_mid, x, foot) with foot 0 = right (camera side), 1 = left."""
        return [(t, self.x_at(t), 1 - legi) for t, legi in self.footfalls()]


# --- sky path ------------------------------------------------------------
# Directions as (azimuth deg, elevation deg); azimuth 0 = straight ahead of the
# camera (+Y), positive = to the right (+X). The sun arcs from behind the
# camera, over the top, and sets just left of frame centre - low enough behind the far
# mountains that it is still in the sky through golden hour and touches them around 10.5 s.
SUN_KEYS = [
    (0.0, 125, 38), (3.0, 95, 32), (5.5, 40, 22), (7.5, -5, 15), (9.0, -14, 10.5),
    (10.2, -17, 6.5), (11.0, -19, 3.5), (11.8, -20.5, 0.5), (12.6, -21.5, -3), (14.0, -23, -8), (17.0, -25, -14),
]
MOON_KEYS = [(0.0, 24, -14), (10.2, 22, -6), (12.0, 20, 1.5), (14.0, 18, 5.5), (17.0, 16, 8.5)]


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


def moon_light_dir(t):
    """Where the moonlight comes from: the moon's azimuth, but higher than the sprite so it clears
    the grove and reaches the clearing (the usual film cheat - nobody checks the shadow angle)."""
    az, el = az_el(moon_dir(t))
    return _dir(az + 4.0, 30.0 + 0.4 * el)


def az_el(d):
    return math.degrees(math.atan2(d[0], d[1])), math.degrees(math.asin(max(-1, min(1, d[2]))))


def night_amount(t):
    """0 = full day, 1 = full night (drives stars, night sky, exposure)."""
    return smoothstep(11.0, 14.4, t)

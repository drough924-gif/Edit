"""The world along the run: biome map, terrain, water, trees, plants and the
things that pass in front of the lens. Pure numpy (no bpy), so it can be checked
without Blender:

    python3 scripts/world.py out/map.png      # top-down map of the whole run

build_scene.py calls generate() and turns the quads into meshes and materials.

The player runs along +X on the row y in [0, 1] (top of the ground at z = 0);
the camera sits at -Y looking toward +Y. Biome borders cross frame centre at the
cue times in timeline.BIOMES; the borders lean back (TILT), so the next biome
shows in the distance before he reaches it.
"""
import json
import math
import os
import random
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

T0 = time.time()


def log(*a):
    print(f"[world {time.time() - T0:6.1f}s]", *a, flush=True)


# =============================================================================
# noise
# =============================================================================
class Perlin:
    def __init__(self, seed):
        r = np.random.default_rng(seed)
        p = r.permutation(256)
        self.p = np.concatenate([p, p])
        a = r.random(256) * 2 * np.pi
        self.gx, self.gy = np.cos(a), np.sin(a)

    def __call__(self, x, y):
        x = np.asarray(x, float)
        y = np.asarray(y, float)
        xi = np.floor(x).astype(int)
        yi = np.floor(y).astype(int)
        xf, yf = x - xi, y - yi
        xi &= 255
        yi &= 255
        p = self.p

        def g(ix, iy, dx, dy):
            h = p[p[ix] + iy] & 255
            return self.gx[h] * dx + self.gy[h] * dy

        u = xf * xf * xf * (xf * (xf * 6 - 15) + 10)
        v = yf * yf * yf * (yf * (yf * 6 - 15) + 10)
        n00 = g(xi, yi, xf, yf)
        n10 = g(xi + 1, yi, xf - 1, yf)
        n01 = g(xi, yi + 1, xf, yf - 1)
        n11 = g(xi + 1, yi + 1, xf - 1, yf - 1)
        a = n00 + u * (n10 - n00)
        b = n01 + u * (n11 - n01)
        return (a + v * (b - a)) * 1.41


def fbm(x, y, seed, oct=4):
    out, amp, f, tot = 0.0, 1.0, 1.0, 0.0
    for o in range(oct):
        out = out + amp * Perlin(seed + o * 101)(x * f, y * f)
        tot += amp
        amp *= 0.5
        f *= 2.0
    return out / tot


def ridged(x, y, seed, oct=5):
    out, amp, f, tot = 0.0, 1.0, 1.0, 0.0
    for o in range(oct):
        n = 1.0 - np.abs(Perlin(seed + o * 77)(x * f, y * f))
        out = out + amp * n * n
        tot += amp
        amp *= 0.5
        f *= 2.05
    return out / tot


def sstep(a, b, x):
    u = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


# =============================================================================
# materials and blocks
# =============================================================================
# A material is a texture plus an optional tint and a kind (how build_scene shades it):
#   solid, leaves (cut-out), fastleaves (opaque, far away), plant (cut-out, two-sided),
#   water (see-through), deepwater (opaque), ice, emissive
MATS = {}


def mat(tex, tint=None, kind="solid", overlay=None):
    name = tex
    if kind in ("water", "deepwater"):
        name = f"{kind}_{tint:06x}"
    elif tint is not None:
        name += f"_{tint:06x}"
    if overlay:
        name += "_ov"
    if kind == "fastleaves":
        name += "_fast"
    if name not in MATS:
        MATS[name] = dict(tex=tex, tint=tint, kind=kind, overlay=overlay)
    return name


BLOCKS, BID = [], {}


def block(name, top, side=None, bottom=None, transparent=False):
    if name not in BID:
        BID[name] = len(BLOCKS)
        BLOCKS.append(dict(name=name, top=top, side=side or top, bottom=bottom or top, transparent=transparent))
    return BID[name]


def simple(tex, kind="solid"):
    return block(tex, mat(tex, kind=kind))


def log_block(wood):
    if wood == "mushroom_stem":
        return block("mushroom_stem", mat("mushroom_block_inside"), mat("mushroom_stem"))
    return block(f"{wood}_log", mat(f"{wood}_log_top"), mat(f"{wood}_log"))


def grass(c):
    return block(f"grass_{c:06x}", mat("grass_block_top", c), mat("grass_block_side", c, overlay="grass_block_side_overlay"),
                 mat("dirt"))


def leaves(tex, tint=None, fast=False):
    return block(f"{tex}_{tint}_{fast}", mat(tex, tint, kind="fastleaves" if fast else "leaves"), transparent=not fast)


STRATA = -2          # badlands terracotta: the colour band is picked by height
SAND, RED_SAND, GRAVEL, CLAY, DIRT, COARSE, STONE, CALCITE, MUD, SNOW_B = (
    simple(n) for n in ("sand", "red_sand", "gravel", "clay", "dirt", "coarse_dirt", "stone", "calcite", "mud", "snow"))
SANDSTONE = block("sandstone", mat("sandstone_top"), mat("sandstone"), mat("sandstone_bottom"))
CUT_SANDSTONE = block("cut_sandstone", mat("sandstone_top"), mat("cut_sandstone"), mat("sandstone_bottom"))
CHISELED_SANDSTONE = block("chiseled_sandstone", mat("sandstone_top"), mat("chiseled_sandstone"), mat("sandstone_bottom"))
PODZOL = block("podzol", mat("podzol_top"), mat("podzol_side"), mat("dirt"))
MYCELIUM = block("mycelium", mat("mycelium_top"), mat("mycelium_side"), mat("dirt"))
GRASS_SNOW = block("grass_snow", mat("snow"), mat("grass_block_snow"), mat("dirt"))
MOSSY_COBBLE = simple("mossy_cobblestone")
PALE_MOSS = simple("pale_moss_block")
PACKED_ICE = simple("packed_ice", "ice")
BLUE_ICE = simple("blue_ice", "ice")
ICE = simple("ice", "ice")
PLANKS = simple("oak_planks")
MELON = block("melon", mat("melon_top"), mat("melon_side"))
TERRA = [simple(n) for n in ("terracotta", "orange_terracotta", "yellow_terracotta", "brown_terracotta",
                             "red_terracotta", "white_terracotta", "light_gray_terracotta")]
# a fixed band pattern, like vanilla's (repeats every 18 blocks)
BANDS = np.array([TERRA[i] for i in (0, 1, 1, 0, 2, 1, 3, 0, 5, 6, 1, 4, 0, 1, 2, 0, 3, 1)])
ORANGE_TERRA = TERRA[1]
LOGS = {w: log_block(w) for w in ("oak", "birch", "spruce", "dark_oak", "jungle", "acacia", "cherry", "mangrove",
                                  "pale_oak", "mushroom_stem")}
MANGROVE_ROOTS = block("mangrove_roots", mat("mangrove_roots_top", kind="leaves"), mat("mangrove_roots_side", kind="leaves"),
                       transparent=True)
RED_CAP = simple("red_mushroom_block")
BROWN_CAP = simple("brown_mushroom_block")
SNOW_LAYER = block("snow_layer", mat("snow"), transparent=True)

# --- biome colours, from Mojang's grass/foliage colour maps (and the fixed ones) ---
BIO = {
    "beach": dict(grass=0x91BD59, foliage=0x77AB2F, water=0x3F76E4),
    "plains": dict(grass=0x91BD59, foliage=0x77AB2F, water=0x3F76E4),
    "flower_forest": dict(grass=0x79C05A, foliage=0x59AE30, water=0x3F76E4),
    "cherry": dict(grass=0xB6DB61, foliage=0xB6DB61, water=0x5DB7EF),
    "birch": dict(grass=0x88BB67, foliage=0x6BA941, water=0x3F76E4),
    "dark_forest": dict(grass=0x507A32, foliage=0x59AE30, water=0x3F76E4),
    "pale_garden": dict(grass=0x778272, foliage=0x878D76, water=0x76889D),
    "swamp": dict(grass=0x6A7039, foliage=0x6A7039, water=0x617B64),
    "mangrove": dict(grass=0x6A7039, foliage=0x8DB127, water=0x3A7A6A),
    "jungle": dict(grass=0x59C93C, foliage=0x30BB0B, water=0x3F76E4),
    "bamboo": dict(grass=0x59C93C, foliage=0x30BB0B, water=0x3F76E4),
    "savanna": dict(grass=0xBFB755, foliage=0xAEA42A, water=0x3F76E4),
    "desert": dict(grass=0xBFB755, foliage=0xAEA42A, water=0x3F76E4),
    "badlands": dict(grass=0x90814D, foliage=0x9E814D, water=0x3F76E4),
    "mushroom": dict(grass=0x55C93F, foliage=0x2BBB0F, water=0x3F76E4),
    "taiga": dict(grass=0x86B783, foliage=0x68A464, water=0x287082),
    "meadow": dict(grass=0x83BB6D, foliage=0x64A948, water=0x0E4ECF),
    "snowy": dict(grass=0x80B497, foliage=0x60A17B, water=0x3D57D6),
}
OCEAN_WATER = 0x3F76E4
SPRUCE_TINT, BIRCH_TINT, LILY_TINT = 0x619961, 0x80A755, 0x208030
FLOWERS = ["poppy", "dandelion", "oxeye_daisy", "cornflower", "azure_bluet", "allium", "red_tulip", "orange_tulip",
           "white_tulip", "pink_tulip", "lily_of_the_valley", "blue_orchid"]

# =============================================================================
# geometry sinks
# =============================================================================
# unit-cube quads, vertices ordered BL, BR, TR, TL as seen from outside
DIRS = {
    (1, 0, 0): [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)],
    (-1, 0, 0): [(0, 1, 0), (0, 0, 0), (0, 0, 1), (0, 1, 1)],
    (0, 1, 0): [(1, 1, 0), (0, 1, 0), (0, 1, 1), (1, 1, 1)],
    (0, -1, 0): [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)],
    (0, 0, 1): [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)],
    (0, 0, -1): [(0, 1, 0), (1, 1, 0), (1, 0, 0), (0, 0, 0)],
}
DIRS = {k: np.array(v, float) for k, v in DIRS.items()}
QUAD_UV = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float)


class Sink:
    """Quads per material, with an optional per-face colour attribute ('uwd': how much
    the water above darkens and tints the face; 0 = dry)."""

    def __init__(self):
        self.v, self.uv, self.a = {}, {}, {}

    def quads(self, m, v, uv=None, attr=None):
        v = np.asarray(v, np.float32).reshape(-1, 4, 3)
        n = len(v)
        if n == 0:
            return
        if uv is None:
            uv = np.broadcast_to(QUAD_UV, (n, 4, 2))
        uv = np.broadcast_to(np.asarray(uv, np.float32).reshape(-1, 4, 2), (n, 4, 2))
        a = np.zeros((n, 3), np.float32) if attr is None else np.broadcast_to(np.asarray(attr, np.float32), (n, 3))
        self.v.setdefault(m, []).append(v)
        self.uv.setdefault(m, []).append(np.array(uv))
        self.a.setdefault(m, []).append(np.array(a))

    def faces(self, m, pos, d, zscale=1.0, attr=None, inset=0.0):
        """Faces of unit cells at integer origins pos (N,3) in direction d."""
        pos = np.asarray(pos, float).reshape(-1, 3)
        if len(pos) == 0:
            return
        q = DIRS[d].copy()
        uv = QUAD_UV.copy()
        if zscale != 1.0:
            q[:, 2] *= zscale
            if d[2] == 0:
                uv[:, 1] *= zscale
        if inset:
            for k in range(2):
                if d[k] != 0:
                    q[:, k] = np.where(q[:, k] > 0.5, 1 - inset, inset)
        self.quads(m, pos[:, None, :] + q[None], uv, attr)

    def result(self):
        out = {}
        for m in self.v:
            out[m] = (np.concatenate(self.v[m]).reshape(-1, 3), np.concatenate(self.uv[m]).reshape(-1, 2),
                      np.concatenate(self.a[m]))
        return out


# =============================================================================
# layout
# =============================================================================
TRACK = T.Track()
XMIN, XMAX, YMIN, YMAX = -300, 780, -40, 340
TILT = 0.15                 # biome borders lean back: +15 cm of x per metre of depth
BORDERS = np.array(T.biome_borders(TRACK))
NB = len(T.BIOMES)
BI_OF = {n: i for i, n in enumerate(T.BIOME_NAMES)}
X_STOP = TRACK.x_at(T.DURATION)
RIVER_X = T.river_x(TRACK)

I = np.arange(XMIN, XMAX)
J = np.arange(YMIN, YMAX)
GX, GY = np.meshgrid(I + 0.5, J + 0.5, indexing="ij")
J0 = -YMIN                  # column index of the path row (y in [0, 1])


def visible_spans():
    """Per row of the grid, the x range any frame of the film can see (plus a margin)."""
    lo = np.full(len(J), np.inf)
    hi = np.full(len(J), -np.inf)
    for f in range(0, T.FRAMES + 1, 5):
        t = f / T.FPS
        (cx, cy, cz), (pitch, yaw, roll), lens, _ = T.camera(t, TRACK)
        hf = T.half_fov(lens) + 3.0
        d = J + 0.5 - cy
        ok = d > 0.3
        a = cx + d * np.tan(np.radians(-yaw - hf))
        b = cx + d * np.tan(np.radians(-yaw + hf))
        lo = np.where(ok, np.minimum(lo, a), lo)
        hi = np.where(ok, np.maximum(hi, b), hi)
    d = np.clip(J + 0.5, 0, None)
    lo -= 8 + 0.05 * d
    hi += 8 + 0.05 * d
    return lo, hi


SPAN_LO, SPAN_HI = visible_spans()
VIS = (GX >= SPAN_LO[None, :]) & (GX <= SPAN_HI[None, :])

# biome coordinate: x, leaning back with depth, with organic borders (calm at the path)
warp = 7.0 * fbm(GX / 26, GY / 26, 3) * (0.3 + 0.7 * sstep(0, 14, GY))
U = GX + TILT * np.clip(GY - 0.5, 0, None) + warp
BW = 5.0                    # half-width of the height blend across a border


def weights():
    out = []
    for b in range(NB):
        a = 1.0 if b == 0 else sstep(BORDERS[b] - BW, BORDERS[b] + BW, U)
        c = 0.0 if b == NB - 1 else sstep(BORDERS[b + 1] - BW, BORDERS[b + 1] + BW, U)
        out.append(a - c)
    return out


W = weights()
# between the lens and the path the border frays more: a straight seam running at the camera looks drawn
_p7 = Perlin(7)(GX / 3.1, GY / 3.1)
_off_path = np.maximum(sstep(-0.5, -2.0, GY), sstep(1.5, 4.0, GY))     # the path row itself stays calm
fray = 1.6 * _p7 + _off_path * (6.0 * (_p7 + 0.7 * Perlin(8)(GX / 1.5, GY / 1.5))
                                + 2.2 * np.random.default_rng(11).uniform(-1, 1, GX.shape))  # ragged, block by block
BI = np.clip(np.searchsorted(BORDERS, U + fray, side="right") - 1, 0, NB - 1)


# =============================================================================
# heights (top of the ground; the path is at 0)
# =============================================================================
def peaks(x, y, seed, lo, amp):
    return sstep(lo, lo + 70, y) * (8 + amp * ridged(x / 72, y / 72, seed))


def h_beach(x, y):
    return 0.3 * np.clip(fbm(x / 20, y / 20, 101), 0, None)


def h_plains(x, y):
    return 0.3 + 1.3 * fbm(x / 38, y / 38, 111) + np.clip(y - 55, 0, None) * 0.05 * (0.6 + 0.8 * fbm(x / 90, y / 90, 112))


def h_flower(x, y):
    return 0.5 + 2.2 * fbm(x / 30, y / 30, 121) + np.clip(y - 40, 0, None) * 0.06


def h_cherry(x, y):
    return (0.8 + 3.0 * fbm(x / 22, y / 22, 131) + np.minimum(np.clip(y - 8, 0, None) * 0.2, 26)
            + 14 * ridged(x / 60, y / 60, 132) * sstep(40, 120, y))


def h_birch(x, y):
    return 0.5 + 2.0 * fbm(x / 26, y / 26, 141) + np.clip(y - 45, 0, None) * 0.05


def h_dark(x, y):
    return 0.6 + 2.6 * fbm(x / 20, y / 20, 151) + np.clip(y - 35, 0, None) * 0.06


def h_pale(x, y):
    return 0.5 + 2.2 * fbm(x / 22, y / 22, 161) + np.clip(y - 40, 0, None) * 0.05


def h_swamp(x, y):
    return -0.55 + 1.7 * fbm(x / 13, y / 13, 171) + np.clip(y - 80, 0, None) * 0.03


def h_mangrove(x, y):
    return -0.9 + 1.5 * fbm(x / 11, y / 11, 181) + np.clip(y - 90, 0, None) * 0.03


def h_jungle(x, y):
    return (1.0 + 4.0 * fbm(x / 24, y / 24, 191) + np.minimum(np.clip(y - 8, 0, None) * 0.22, 30)
            + 12 * ridged(x / 50, y / 50, 192) * sstep(50, 140, y))


def h_bamboo(x, y):
    return 0.6 + 2.4 * fbm(x / 22, y / 22, 201) + np.minimum(np.clip(y - 25, 0, None) * 0.12, 18)


def h_savanna(x, y):
    base = 0.5 + 1.0 * fbm(x / 34, y / 34, 211)
    p = sstep(-0.03, 0.03, fbm(x / 55, y / 55, 212) + 0.4 * sstep(30, 80, y) - 0.33)
    return base + p * (14 + 3 * fbm(x / 40, y / 40, 213))


def h_desert(x, y):
    dunes = np.clip(fbm(x / 15, y / 32, 221), 0, None)
    return 0.3 + 4.0 * dunes ** 1.3 + 1.2 * fbm(x / 60, y / 60, 222) + np.clip(y - 120, 0, None) * 0.02


def h_badlands(x, y):
    floor = 0.4 + 0.8 * fbm(x / 30, y / 30, 231)
    m = sstep(-0.03, 0.04, fbm(x / 46, y / 46, 232) + 0.5 * sstep(12, 40, y) - 0.4)
    top = 16 + 8 * fbm(x / 70, y / 70, 233) + 16 * sstep(120, 230, y) * ridged(x / 28, y / 28, 234)
    h = floor + m * top
    k = h / 3.0                                   # terraced cliffs
    return np.where(m > 0.5, 3 * np.floor(k) + 3 * sstep(0.6, 1.0, k - np.floor(k)), h)


def h_mushroom(x, y):
    land = fbm(x / 22, y / 22, 241) + 0.42 - 0.03 * np.clip(y - 5, 0, None)
    land = np.maximum(land, 0.5 * fbm(x / 16, y / 16, 242) - 0.08)          # small islets further out
    return np.where(land > 0, 0.3 + 3.0 * np.clip(land, 0, 0.4), -1.2 + 14.0 * np.clip(land, -0.6, 0))


def h_taiga(x, y):
    return (0.6 + 3.2 * fbm(x / 24, y / 24, 251) + np.minimum(np.clip(y - 20, 0, None) * 0.14, 18)
            + peaks(x, y, 252, 120, 40))


def h_meadow(x, y):
    return (0.4 + 1.5 * fbm(x / 30, y / 30, 261) + np.minimum(np.clip(y - 6, 0, None) * 0.3, 24)
            + peaks(x, y, 262, 90, 62))


def h_snowy(x, y):
    return 0.2 + 0.7 * fbm(x / 22, y / 22, 271) + peaks(x, y, 272, 120, 30)


HFUN = dict(beach=h_beach, plains=h_plains, flower_forest=h_flower, cherry=h_cherry, birch=h_birch,
            dark_forest=h_dark, pale_garden=h_pale, swamp=h_swamp, mangrove=h_mangrove, jungle=h_jungle,
            bamboo=h_bamboo, savanna=h_savanna, desert=h_desert, badlands=h_badlands, mushroom=h_mushroom,
            taiga=h_taiga, meadow=h_meadow, snowy=h_snowy)

Hf = np.zeros(GX.shape)
for b, name in enumerate(T.BIOME_NAMES):
    m = W[b] > 1e-4
    Hf[m] += W[b][m] * HFUN[name](GX[m], GY[m])

# --- the sea behind the beach: the coast runs along the path, then swings away inland ---
XS = BORDERS[1] - 26
shore = 9.0 + 2.2 * np.clip(GX - XS, 0, None) + 3.0 * fbm(GX / 18, GY / 18, 301)
OCEAN = GY > shore
sea_depth = np.clip((GY - shore) * 0.35, 0, None) + 2.5 * np.clip(fbm(GX / 30, GY / 30, 302), 0, None)
Hf = np.where(OCEAN, -1.0 - np.minimum(sea_depth, 16.0), Hf)
BEACH_BAND = (~OCEAN) & (GY > shore - 7)
Hf = np.where(BEACH_BAND, np.minimum(Hf, 0.6), Hf)

# --- the river: from behind the camera, under the bridge, out to the sea ---
river_c = RIVER_X + 2.5 * np.sin(GY / 17.0) * sstep(4, 20, GY)
river_w = 3.3 + 0.7 * np.sin(GY / 9.0 + 1.0)
rd = np.abs(GX - river_c)
RIVER = (rd < river_w) & ~OCEAN
Hf = np.where(RIVER, -1.0 - 2.2 * (1 - (rd / river_w) ** 2), Hf)
banks = (rd < river_w + 4) & ~RIVER & ~OCEAN
Hf = np.where(banks, np.minimum(Hf, 0.4 + 0.25 * (rd - river_w)), Hf)

# --- the end: the snowy plains open onto a frozen lake, with a clear window to the moon ---
CAM_END, _, LENS_END, _ = T.camera(T.DURATION, TRACK)
moon_az, moon_el = T.az_el(T.moon_dir(T.DURATION))
dxm, dym = GX - CAM_END[0], GY - CAM_END[1]
az_m = np.degrees(np.arctan2(dxm, dym))
dist_m = np.hypot(dxm, dym)
VIEW_END = (GY > 6) & (np.abs(az_m - 3.0) < T.half_fov(LENS_END) + 8) & (BI == NB - 1)
LAKE = VIEW_END & (dist_m > 30) & (dist_m < 120) & (fbm(GX / 25, GY / 25, 311) > -0.25)
Hf = np.where(LAKE, 0.0, Hf)
# keep the moon (and the aurora under it) clear: nothing rises into its window
cap = CAM_END[2] + dist_m * np.tan(np.radians(moon_el - 4.0)) - 1.0
moon_win = (np.abs(az_m - moon_az) < 9) & (GY > 6)
Hf = np.where(moon_win, np.minimum(Hf, cap), Hf)

# --- near the path: flat foreground and path, terrain rises behind him ---
near_up = sstep(2.0, 9.0, GY)
near_dn = sstep(1.5, 4.0, GY)
# the river keeps its bed right up to the lens: it runs under the bridge and past the camera
Hf = np.where(Hf > 0, Hf * near_up, np.where(RIVER, Hf, Hf * near_dn))
fg = (GY < 0) & ~RIVER
dunes = (BI == 0) & (GY < -7) & (fbm(GX / 9, GY / 9, 321) > 0.25)
Hf = np.where(fg, np.where(dunes, 1.0, 0.0), Hf)
H = np.round(Hf).astype(int)
H[:, J0] = np.where(RIVER[:, J0], H[:, J0], 0)     # the path itself (the bridge carries it over the river)
for _j in (J0 - 1, J0 + 1):
    H[:, _j] = np.where(RIVER[:, _j], H[:, _j], np.maximum(H[:, _j], 0))
WATER = (H <= -1) & ~LAKE
log(f"grid {H.shape}, visible cells {VIS.sum()}, height {H.min()}..{H.max()}")

pad = np.pad(H, 1, mode="edge")
STEEP = np.max(np.abs(np.stack([pad[2:, 1:-1], pad[:-2, 1:-1], pad[1:-1, 2:], pad[1:-1, :-2]]) - H[None]), axis=0)
N_SMALL = Perlin(8)(GX / 4.3, GY / 4.3)
N_PATCH = fbm(GX / 9, GY / 9, 9, 3)

# =============================================================================
# surface blocks
# =============================================================================
TOP = np.full(H.shape, DIRT)
SUB = np.full(H.shape, DIRT)
DEEP = np.full(H.shape, STONE)
WCOL = np.full(H.shape, OCEAN_WATER)


def setb(mask, top=None, sub=None, deep=None):
    if top is not None:
        TOP[mask] = top
    if sub is not None:
        SUB[mask] = sub
    if deep is not None:
        DEEP[mask] = deep


for b, name in enumerate(T.BIOME_NAMES):
    m = BI == b
    c = BIO[name]
    WCOL[m] = c["water"]
    g = grass(c["grass"])
    wet = m & (H < 0)
    steep = m & (STEEP >= 3)
    if name == "beach":
        setb(m, SAND, SAND, SANDSTONE)
        setb(m & (GY < -13) & (N_PATCH > -0.1), g, DIRT, STONE)
    elif name in ("plains", "flower_forest", "birch", "cherry", "dark_forest", "meadow"):
        setb(m, g, DIRT, STONE)
        setb(steep & (N_SMALL > -0.2), STONE)
        if name == "meadow":
            setb(m & (H > 30), STONE, STONE)
            setb(m & (H > 30) & (N_PATCH > 0.15), CALCITE)
            setb(m & (H > 30) & (N_SMALL > 0.45), GRAVEL)
            setb(m & (H > 44) & (STEEP < 4), SNOW_B, SNOW_B)
        if name == "cherry":
            setb(m & (H > 26) & (STEEP >= 2), STONE)
    elif name == "pale_garden":
        setb(m, g, DIRT, STONE)
        setb(m & (N_PATCH > 0.45), PALE_MOSS)
    elif name == "swamp":
        setb(m, g, DIRT, STONE)
        setb(m & (N_SMALL > 0.35), grass(0x4C763C))
        setb(wet, DIRT)
        setb(wet & (N_PATCH > 0.1), CLAY, CLAY)
    elif name == "mangrove":
        setb(m, MUD, MUD, STONE)
        setb(m & (H >= 1) & (N_PATCH > 0.0), g, DIRT)
    elif name == "jungle":
        setb(m, g, DIRT, STONE)
        setb(m & (N_PATCH > 0.45), PODZOL)
        setb(steep & (N_SMALL > 0.0), STONE)
    elif name == "bamboo":
        setb(m, g, DIRT, STONE)
        setb(m & (N_PATCH > -0.05), PODZOL)
    elif name == "savanna":
        setb(m, g, DIRT, STONE)
        setb(m & (N_PATCH > 0.35), COARSE)
        setb(steep, STONE)
    elif name == "desert":
        setb(m, SAND, SAND, SANDSTONE)
        setb(steep & (N_SMALL > 0.2), SANDSTONE)
    elif name == "badlands":
        mesa = m & (H >= 7)
        setb(m, RED_SAND, RED_SAND, STRATA)
        setb(mesa, STRATA, STRATA, STRATA)
        setb(mesa & (H >= 22) & (STEEP <= 1), grass(c["grass"]), DIRT)
        setb(mesa & (H >= 22) & (STEEP <= 1) & (N_SMALL > 0.1), COARSE, DIRT)
    elif name == "mushroom":
        setb(m, MYCELIUM, DIRT, STONE)
        setb(wet, DIRT)
        setb(wet & (N_PATCH > 0.0), SAND, SAND)
    elif name == "taiga":
        setb(m, g, DIRT, STONE)
        setb(m & (N_PATCH > 0.25), PODZOL)
        setb(m & (N_SMALL > 0.5), COARSE)
        setb(m & (H > 20), STONE, STONE)
        setb(m & (H > 20) & (N_SMALL > 0.3), GRAVEL)
        setb(m & (H > 34) & (STEEP < 4), SNOW_B, SNOW_B)
    elif name == "snowy":
        setb(m, GRASS_SNOW, DIRT, STONE)
        setb(m & (H > 14), SNOW_B, SNOW_B)
        setb(m & (H > 14) & (STEEP >= 4), STONE, STONE)
        setb(m & LAKE, SNOW_B, PACKED_ICE, PACKED_ICE)
        setb(m & LAKE & (N_PATCH > 0.12), PACKED_ICE)

setb(OCEAN | (RIVER & (BI <= 2)), SAND, SAND, SANDSTONE)
setb((OCEAN | RIVER) & (N_PATCH > 0.35), GRAVEL, GRAVEL)
setb(RIVER & (N_SMALL > 0.4), CLAY, CLAY)
setb(BEACH_BAND, SAND, SAND, SANDSTONE)
setb(banks & (BI <= 2) & (H <= 0), SAND, SAND)
WCOL[OCEAN] = OCEAN_WATER
WCOL[RIVER] = OCEAN_WATER
# the snowy plains freeze: water there is ice at ground level
frozen = WATER & (BI == NB - 1)
H[frozen] = 0
setb(frozen, ICE, ICE, PACKED_ICE)
WATER &= ~frozen


def block_at_depth(top, sub, deep, d, z):
    """Block d blocks below the surface (vectorised); badlands strata are picked by height."""
    out = np.where(d == 0, top, np.where(d <= 2, sub, deep))
    return np.where(out == STRATA, BANDS[(z + 900) % len(BANDS)], out)


def colhex(c):
    return np.array([(c >> 16) & 255, (c >> 8) & 255, c & 255], np.float32) / 255.0


def underwater(depth, wcol):
    """'uwd' attribute: 1 - (multiplier the water above puts on a face), per channel."""
    depth = np.asarray(depth, np.float32)
    k = 1 - np.exp(-np.clip(depth, 0, None) / 2.2)
    mult = 1 - k[:, None] * (1 - 0.55 * wcol)
    return np.clip(1 - mult, 0, 1)


WCOL_RGB = {c: colhex(c) for c in np.unique(WCOL)}


def wcol_rgb(cols):
    out = np.zeros((len(cols), 3), np.float32)
    for c, rgb in WCOL_RGB.items():
        out[cols == c] = rgb
    return out


# =============================================================================
# terrain faces
# =============================================================================
def terrain_faces(sink):
    ii, jj = np.meshgrid(I, J, indexing="ij")
    deep_far = (H < -4) & (GY > 70)                     # far, deep water: opaque, no floor drawn
    # tops
    sel = VIS & ~deep_far
    tops = TOP[sel]
    h = H[sel]
    wd = np.where(WATER[sel], -0.125 - h, 0.0)
    att = underwater(wd, wcol_rgb(WCOL[sel]))
    pos = np.stack([ii[sel], jj[sel], h - 1], -1)
    zz = h - 1
    real = np.where(tops == STRATA, BANDS[(zz + 900) % len(BANDS)], tops)
    for bt in np.unique(real):
        k = real == bt
        sink.faces(BLOCKS[bt]["top"], pos[k], (0, 0, 1), attr=att[k])
    # sides where a neighbour column is lower
    for (dx, dy) in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
        hn = np.roll(H, (-dx, -dy), axis=(0, 1))
        if dx == 1: hn[-1, :] = H[-1, :]
        if dx == -1: hn[0, :] = H[0, :]
        if dy == 1: hn[:, -1] = H[:, -1]
        if dy == -1: hn[:, 0] = H[:, 0]
        diff = np.where(VIS & ~deep_far, H - hn, 0)
        sel = np.nonzero(diff > 0)
        cnt = diff[sel]
        rep = np.repeat(np.arange(len(cnt)), cnt)
        start = np.repeat(np.cumsum(cnt) - cnt, cnt)
        k = hn[sel][rep] + (np.arange(rep.size) - start)
        d = H[sel][rep] - 1 - k
        blk = block_at_depth(TOP[sel][rep], SUB[sel][rep], DEEP[sel][rep], d, k)
        pos = np.stack([ii[sel][rep], jj[sel][rep], k], -1)
        wet = (WATER[sel][rep] | (hn[sel][rep] < 0)) & (k < 0)
        att = underwater(np.where(wet, -0.125 - (k + 0.5), 0.0), wcol_rgb(WCOL[sel][rep]))
        for bt in np.unique(blk):
            s = blk == bt
            sink.faces(BLOCKS[bt]["side"], pos[s], (dx, dy, 0), attr=att[s])
    # water surfaces (sea level is 0.125 below the ground he runs on)
    for c in np.unique(WCOL[WATER & VIS]):
        for deep in (False, True):
            sel = WATER & VIS & (WCOL == c) & (deep_far == deep)
            if not sel.any():
                continue
            pos = np.stack([ii[sel], jj[sel], np.full(sel.sum(), -1)], -1)
            sink.faces(mat("water_still", c, kind="deepwater" if deep else "water"), pos, (0, 0, 1), zscale=0.875)


# =============================================================================
# features: voxels (trees, mushrooms, spikes, structures) and plants
# =============================================================================
VOX = {}
PLANTS = []        # (x, y, z, kind, extra) - cross plants, flat covers, sunflowers
rnd = random.Random(1234)


def height_at(x, y):
    return int(H[x - XMIN, y - YMIN]) if XMIN <= x < XMAX and YMIN <= y < YMAX else 0


def in_grid(x, y):
    return XMIN <= x < XMAX and YMIN <= y < YMAX


def put(x, y, z, b, force=False):
    if z < height_at(x, y):
        return
    cur = VOX.get((x, y, z))
    if force or cur is None or BLOCKS[cur]["transparent"]:
        VOX[(x, y, z)] = b


def leaf(x, y, z, b):
    if z >= height_at(x, y) and (x, y, z) not in VOX:
        VOX[(x, y, z)] = b


def blob(cx, cy, cz, rx, rz, b, ry=None, cut=0.0):
    """Ellipsoid of leaves around cell (cx, cy, cz); a fractional centre (x + 0.5) sits
    between cells, over a 2x2 trunk."""
    ry = rx if ry is None else ry
    X0, Y0, Z0 = int(math.floor(cx)), int(math.floor(cy)), int(math.floor(cz))
    R, Rz = int(math.ceil(max(rx, ry))) + 1, int(math.ceil(rz)) + 1
    for dz in range(-Rz, Rz + 1):
        for dx in range(-R, R + 1):
            for dy in range(-R, R + 1):
                px, py, pz = X0 + dx, Y0 + dy, Z0 + dz
                q = (((px - cx) / (rx + 0.5)) ** 2 + ((py - cy) / (ry + 0.5)) ** 2
                     + ((pz - cz) / (rz + 0.5)) ** 2)
                if q <= 1.0 and not (q > 0.75 and rnd.random() < cut):
                    leaf(px, py, pz, b)


def trunk(x, y, z0, z1, b, w=1):
    for z in range(z0, z1):
        for dx in range(w):
            for dy in range(w):
                put(x + dx, y + dy, z, b, force=True)


def leaves_for(tex, tint, y):
    return leaves(tex, tint, fast=y > 60)


def oak(x, y, z0, tint, h=None, vines=False):
    h = h or rnd.randint(4, 6)
    lv = leaves_for("oak_leaves", tint, y)
    for dz, r in ((h - 3, 2), (h - 2, 2), (h - 1, 1), (h, 1)):
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                corner = abs(dx) == r and abs(dy) == r
                if corner and (dz >= h - 1 or rnd.random() < 0.5):
                    continue
                leaf(x + dx, y + dy, z0 + dz, lv)
    trunk(x, y, z0, z0 + h, LOGS["oak"])
    if vines:
        hang_vines(x, y, z0 + h - 3, 2, tint)


def birch(x, y, z0, tall=False):
    h = rnd.randint(10, 14) if tall else rnd.randint(5, 7)
    lv = leaves_for("birch_leaves", BIRCH_TINT, y)
    for dz, r in ((h - 3, 2), (h - 2, 2), (h - 1, 1), (h, 1)):
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if abs(dx) == r and abs(dy) == r and (dz >= h - 1 or rnd.random() < 0.5):
                    continue
                leaf(x + dx, y + dy, z0 + dz, lv)
    trunk(x, y, z0, z0 + h, LOGS["birch"])


def spruce(x, y, z0, h, maxr, tint=SPRUCE_TINT, snowy=False):
    top = z0 + h
    lv = leaves_for("spruce_leaves", tint, y)
    trunk(x, y, z0, top, LOGS["spruce"])
    bare = rnd.randint(1, 3)
    layers = top - (z0 + bare) + 1
    for k in range(layers + 1):
        z = top - k + 1
        if k == 0:
            r = 0
        else:
            base = min(maxr, 1 + (k - 1) // 3)
            r = base if k % 2 == 1 else max(1, base - 1)
            if k == layers:
                r = max(1, r - 1)
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if r > 0 and abs(dx) == r and abs(dy) == r:
                    continue
                if (dx, dy) == (0, 0) and z < top:
                    continue
                leaf(x + dx, y + dy, z, lv)
                if snowy and rnd.random() < 0.85:
                    leaf(x + dx, y + dy, z + 1, SNOW_LAYER)


def dark_oak(x, y, z0, wood="dark_oak", tint=None, moss=False):
    h = rnd.randint(6, 8)
    lv = leaves_for(f"{wood}_leaves", tint, y)
    for dz, r in ((h - 2, 3), (h - 1, 4), (h, 3), (h + 1, 2)):
        for dx in range(-r + 1, r + 1):
            for dy in range(-r + 1, r + 1):
                if (abs(dx - 0.5) >= r - 0.5 and abs(dy - 0.5) >= r - 0.5) or rnd.random() < 0.06:
                    continue
                leaf(x + dx, y + dy, z0 + dz, lv)
    trunk(x, y, z0, z0 + h, LOGS[wood], w=2)
    for bx, by in ((-1, 0), (2, 1), (0, 2), (1, -1)):       # roots and stubs
        if rnd.random() < 0.5:
            put(x + bx, y + by, z0, LOGS[wood], force=True)
    if moss:
        for dx in range(-3, 5):
            for dy in range(-3, 5):
                z = z0 + h - 3
                if (x + dx, y + dy, z + 1) in VOX and (x + dx, y + dy, z) not in VOX and rnd.random() < 0.35:
                    for k in range(rnd.randint(1, 3)):
                        PLANTS.append((x + dx, y + dy, z - k, "pale_hanging_moss", None))


def hang_vines(cx, cy, z, r, tint):
    for dx in range(-r - 1, r + 2):
        for dy in range(-r - 1, r + 2):
            if max(abs(dx), abs(dy)) != r + 1 or rnd.random() > 0.35:
                continue
            for k in range(rnd.randint(1, 5)):
                PLANTS.append((cx + dx, cy + dy, z - k, "vine", tint))


def jungle_big(x, y, z0, tint):
    h = rnd.randint(18, 26)
    lv = leaves_for("jungle_leaves", tint, y)
    trunk(x, y, z0, z0 + h, LOGS["jungle"], w=2)
    blob(x + 0.5, y + 0.5, z0 + h, 4.5, 1.6, lv, cut=0.3)
    blob(x + 0.5, y + 0.5, z0 + h + 2, 2.8, 1.2, lv, cut=0.3)
    for _ in range(rnd.randint(2, 4)):                       # side branches with their own leaf blobs
        a = rnd.uniform(0, 2 * math.pi)
        bz = z0 + rnd.randint(h // 2, h - 4)
        L = rnd.randint(2, 4)
        for k in range(1, L + 1):
            put(int(x + 0.5 + math.cos(a) * k), int(y + 0.5 + math.sin(a) * k), bz + k // 2, LOGS["jungle"], force=True)
        blob(int(x + 0.5 + math.cos(a) * L), int(y + 0.5 + math.sin(a) * L), bz + L // 2 + 1, 2.4, 1.0, lv, cut=0.3)
    for dx in range(-1, 3):                                  # vines down the trunk
        for dy in range(-1, 3):
            if (dx in (-1, 2)) != (dy in (-1, 2)) and rnd.random() < 0.45:
                for k in range(rnd.randint(3, h - 2)):
                    PLANTS.append((x + dx, y + dy, z0 + h - 1 - k, "vine", tint))
    hang_vines(int(x + 0.5), int(y + 0.5), z0 + h - 1, 4, tint)


def jungle_small(x, y, z0, tint):
    h = rnd.randint(5, 9)
    lv = leaves_for("jungle_leaves", tint, y)
    blob(x, y, z0 + h - 1, 2.2, 1.4, lv, cut=0.25)
    trunk(x, y, z0, z0 + h, LOGS["jungle"])
    if rnd.random() < 0.5:
        hang_vines(x, y, z0 + h - 2, 2, tint)


def bush(x, y, z0, tex, tint, wood="jungle"):
    lv = leaves_for(tex, tint, y)
    put(x, y, z0, LOGS[wood], force=True)
    blob(x, y, z0 + 1, rnd.choice((1.2, 1.6)), 0.8, lv, cut=0.3)


def acacia(x, y, z0, tint):
    lv = leaves_for("acacia_leaves", tint, y)
    h = rnd.randint(4, 6)
    a = rnd.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
    bend = rnd.randint(1, 2)
    cx, cy = x, y
    for z in range(z0, z0 + h):
        if z >= z0 + h - bend - 1 and z < z0 + h - 1:
            cx += a[0]; cy += a[1]
        put(cx, cy, z, LOGS["acacia"], force=True)
    top = z0 + h
    for dx in range(-3, 4):
        for dy in range(-3, 4):
            if abs(dx) + abs(dy) <= 4 and not (abs(dx) == 3 and abs(dy) == 3):
                leaf(cx + dx, cy + dy, top - 1, lv)
    for dx in range(-1, 2):
        for dy in range(-1, 2):
            leaf(cx + dx, cy + dy, top, lv)
    if rnd.random() < 0.6:                                   # a second, smaller crown
        bx, by = x - a[0] * 2, y - a[1] * 2
        put(x - a[0], y - a[1], z0 + h - 3, LOGS["acacia"], force=True)
        put(bx, by, z0 + h - 2, LOGS["acacia"], force=True)
        for dx in range(-2, 3):
            for dy in range(-2, 3):
                if abs(dx) + abs(dy) <= 3:
                    leaf(bx + dx, by + dy, z0 + h - 1, lv)


def cherry(x, y, z0):
    lv = leaves_for("cherry_leaves", None, y)
    h = rnd.randint(5, 7)
    trunk(x, y, z0, z0 + h - 2, LOGS["cherry"])
    tops = []
    for a in rnd.sample([(1, 0), (-1, 0), (0, 1), (0, -1)], rnd.randint(2, 3)):
        bx, by, bz = x, y, z0 + h - 2
        for k in range(rnd.randint(2, 4)):
            bx += a[0]; by += a[1]
            if k % 2 == 1:
                bz += 1
            put(bx, by, bz, LOGS["cherry"], force=True)
        tops.append((bx, by, bz + 1))
    for (bx, by, bz) in tops:
        blob(bx, by, bz, 3.0, 1.5, lv, cut=0.2)
        for dx in range(-3, 4):                               # drooping fringes
            for dy in range(-3, 4):
                if 2.6 < math.hypot(dx, dy) < 3.6 and rnd.random() < 0.4:
                    leaf(bx + dx, by + dy, bz - 2, lv)


def mangrove(x, y, z0, tint):
    lv = leaves_for("mangrove_leaves", tint, y)
    base = max(z0, 0)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-2, 1), (1, -2), (2, 2)):   # arching prop roots
        if rnd.random() < 0.75:
            for z in range(min(z0, -1), base + 2):
                put(x + dx, y + dy, z, MANGROVE_ROOTS, force=True)
    h = rnd.randint(6, 9)
    trunk(x, y, base + 2, base + h, LOGS["mangrove"])
    blob(x, y, base + h, 3.0, 1.6, lv, cut=0.25)
    hang_vines(x, y, base + h - 1, 2, tint)


def huge_mushroom(x, y, z0, red):
    h = rnd.randint(5, 8)
    trunk(x, y, z0, z0 + h, LOGS["mushroom_stem"])
    if red:
        for dz in range(-3, 1):
            r = 2 if dz < 0 else 1
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    if dz < 0 and max(abs(dx), abs(dy)) < r:
                        continue
                    if dz < 0 and abs(dx) == r and abs(dy) == r:
                        continue
                    put(x + dx, y + dy, z0 + h + dz, RED_CAP, force=True)
    else:
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                if abs(dx) == 3 and abs(dy) == 3:
                    continue
                put(x + dx, y + dy, z0 + h, BROWN_CAP, force=True)


def boulder(x, y, z0):
    for dx in range(-1, 2):
        for dy in range(-1, 2):
            for dz in range(0, 2):
                if abs(dx) + abs(dy) + dz <= 2 and rnd.random() < 0.85:
                    put(x + dx, y + dy, z0 + dz, MOSSY_COBBLE, force=True)


def ice_spike(x, y, height, radius):
    z0 = height_at(x, y)
    for z in range(-3, height):
        f = max(0.0, z) / height
        r = radius * (1 - f) ** 1.6 + 0.25
        ri = int(math.ceil(r))
        for dx in range(-ri, ri + 1):
            for dy in range(-ri, ri + 1):
                dd = math.hypot(dx, dy)
                if dd <= r - 0.15 or (dd <= r + 0.35 and rnd.random() < 0.45):
                    b = BLUE_ICE if (dd < r * 0.35 and rnd.random() < 0.18) else PACKED_ICE
                    VOX[(x + dx, y + dy, z0 + z)] = b
    for z in range(height, height + rnd.randint(1, 3)):
        VOX[(x, y, z0 + z)] = PACKED_ICE


def igloo(cx, cy):
    z0 = height_at(cx, cy)
    for dx in range(-4, 5):
        for dy in range(-4, 5):
            for dz in range(0, 5):
                d = (dx * dx + dy * dy) / 3.7 ** 2 + (dz + 0.4) ** 2 / 4.3 ** 2
                if 0.5 <= d <= 1.0:
                    VOX[(cx + dx, cy + dy, z0 + dz)] = SNOW_B
                elif d < 0.5:
                    VOX.pop((cx + dx, cy + dy, z0 + dz), None)
    for dy in (-4, -5):
        for dx in (-1, 1):
            for dz in (0, 1):
                VOX[(cx + dx, cy + dy, z0 + dz)] = SNOW_B
        VOX[(cx, cy + dy, z0 + 2)] = SNOW_B
        for dz in (0, 1):
            VOX.pop((cx, cy + dy, z0 + dz), None)
    for dz in (0, 1):
        VOX.pop((cx, cy - 3, z0 + dz), None)
    for wx in (-4, 4):
        VOX[(cx + wx, cy, z0 + 1)] = PACKED_ICE


def pyramid(cx, cy):
    z0 = min(height_at(cx + dx, cy + dy) for dx in (-10, 0, 10) for dy in (-10, 0, 10))
    for k in range(11):
        r = 10 - k
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                edge = max(abs(dx), abs(dy)) == r
                if not edge and k > 0:
                    continue
                VOX[(cx + dx, cy + dy, z0 + k)] = SANDSTONE if (k % 3 or not edge) else CUT_SANDSTONE
    for dx in range(-10, 11):                                # foundation into the dunes
        for dy in range(-10, 11):
            for dz in range(-3, 0):
                VOX[(cx + dx, cy + dy, z0 + dz)] = SANDSTONE
    for (tx, ty) in ((cx - 10, cy - 10), (cx + 8, cy - 10)):  # the two towers at the front corners
        for dz in range(0, 13):
            for dx in range(3):
                for dy in range(3):
                    if dz < 12 or (dx == 1 and dy == 1):
                        VOX[(tx + dx, ty + dy, z0 + dz)] = CUT_SANDSTONE if dz in (6, 11) else SANDSTONE
        VOX[(tx + 1, ty, z0 + 9)] = ORANGE_TERRA
    for dx in (-1, 0, 1):                                    # doorway, with terracotta trim
        VOX.pop((cx + dx, cy - 10, z0 + 1), None)
        VOX.pop((cx + dx, cy - 10, z0 + 2), None)
        VOX[(cx + dx, cy - 10, z0 + 3)] = ORANGE_TERRA
    VOX[(cx, cy - 10, z0 + 4)] = CHISELED_SANDSTONE
    for dx in (-6, 6):
        VOX[(cx + dx, cy - 10 + 4, z0 + 4)] = ORANGE_TERRA


def cactus_quads(sink, x, y, z0, h, flower=False):
    for z in range(z0, z0 + h):
        for d in [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)]:
            sink.faces(mat("cactus_side", kind="leaves"), [(x, y, z)], d, inset=1 / 16)
    sink.faces(mat("cactus_top"), [(x, y, z0 + h - 1)], (0, 0, 1))
    if flower:
        PLANTS.append((x, y, z0 + h, "cactus_flower", None))


def bamboo_quads(sink, x, y, z0, h):
    ox, oy = rnd.uniform(-0.25, 0.25), rnd.uniform(-0.25, 0.25)
    w = 3 / 32
    c = np.array([x + 0.5 + ox, y + 0.5 + oy])
    for z in range(z0, z0 + h):
        for (ax, ay), (bx, by) in (((-w, -w), (w, -w)), ((w, -w), (w, w)), ((w, w), (-w, w)), ((-w, w), (-w, -w))):
            v = [(c[0] + ax, c[1] + ay, z), (c[0] + bx, c[1] + by, z), (c[0] + bx, c[1] + by, z + 1), (c[0] + ax, c[1] + ay, z + 1)]
            sink.quads(mat("bamboo_stalk"), [v], [(0, 0), (3 / 16, 0), (3 / 16, 1), (0, 1)])
    for k in range(rnd.randint(2, 4)):
        PLANTS.append((c[0] - 0.5, c[1] - 0.5, z0 + h - 1 - k, "bamboo_large_leaves" if k < 2 else "bamboo_small_leaves", "abs"))


# --- placement helpers -----------------------------------------------------
def cells_of(b, ylo, yhi, step, jitter, keep=None):
    """Jittered grid of candidate cells in biome b, inside the visible spans."""
    out = []
    lo = max(XMIN, BORDERS[b] - 10 - TILT * yhi)
    hi = min(XMAX, (BORDERS[b + 1] if b + 1 < NB else XMAX) + 10)
    for gy in np.arange(ylo, yhi, step):
        for gx in np.arange(lo, hi, step):
            x = int(gx + rnd.uniform(-jitter, jitter))
            y = int(gy + rnd.uniform(-jitter, jitter))
            if not in_grid(x, y) or y < ylo:
                continue
            xi, yi = x - XMIN, y - YMIN
            if BI[xi, yi] != b or not VIS[xi, yi] or WATER[xi, yi]:
                continue
            if keep is not None and not keep(x, y):
                continue
            out.append((x, y))
    return out


def dry(x, y, need=0):
    """Solid ground that is not water, steep or under another feature."""
    xi, yi = x - XMIN, y - YMIN
    return (not WATER[xi, yi]) and H[xi, yi] >= need and STEEP[xi, yi] <= 2 and (x, y, H[xi, yi]) not in VOX


def place_trees():
    n0 = len(VOX)
    for b, name in enumerate(T.BIOME_NAMES):
        c = BIO[name]
        fol = c["foliage"]
        if name == "beach":
            continue
        if name == "plains":
            for x, y in cells_of(b, 12, 220, 15, 6):
                if dry(x, y) and rnd.random() < 0.55:
                    oak(x, y, height_at(x, y), fol)
        elif name == "flower_forest":
            for x, y in cells_of(b, 8, 230, 6.5, 2.5):
                if dry(x, y):
                    (birch if rnd.random() < 0.3 else lambda a, b_, z: oak(a, b_, z, fol))(x, y, height_at(x, y))
        elif name == "cherry":
            for x, y in cells_of(b, 9, 230, 8.5, 3):
                if dry(x, y) and (y > 16 or rnd.random() < 0.5):
                    cherry(x, y, height_at(x, y))
        elif name == "birch":
            for x, y in cells_of(b, 7, 230, 5.0, 2):
                if dry(x, y):
                    birch(x, y, height_at(x, y), tall=rnd.random() < 0.7)
        elif name == "dark_forest":
            for x, y in cells_of(b, 7, 230, 6.0, 1.5):
                if dry(x, y) and (y > 14 or rnd.random() < 0.55):
                    r = rnd.random()
                    if r < 0.12:
                        huge_mushroom(x, y, height_at(x, y), rnd.random() < 0.5)
                    elif r < 0.2:
                        oak(x, y, height_at(x, y), fol)
                    else:
                        dark_oak(x, y, height_at(x, y), tint=fol)      # dark oak leaves take the foliage colour
        elif name == "pale_garden":
            for x, y in cells_of(b, 7, 230, 6.5, 1.5):
                if dry(x, y):
                    dark_oak(x, y, height_at(x, y), wood="pale_oak", moss=y < 60)
        elif name == "swamp":
            for x, y in cells_of(b, 8, 200, 9, 3):
                if dry(x, y):
                    oak(x, y, height_at(x, y), fol, h=rnd.randint(5, 7), vines=True)
        elif name == "mangrove":
            for x, y in cells_of(b, 7, 200, 6.5, 2, keep=lambda x, y: True):
                mangrove(x, y, height_at(x, y), fol)
        elif name == "jungle":
            for x, y in cells_of(b, 10, 230, 11, 3):
                if dry(x, y) and dry(x + 1, y + 1):
                    jungle_big(x, y, height_at(x, y), fol)
            for x, y in cells_of(b, 5, 200, 4.2, 1.8):
                if dry(x, y):
                    if rnd.random() < 0.55:
                        bush(x, y, height_at(x, y), "jungle_leaves", fol)
                    elif y > 7:
                        jungle_small(x, y, height_at(x, y), fol)
        elif name == "bamboo":
            for x, y in cells_of(b, 12, 200, 12, 3):
                if dry(x, y):
                    jungle_big(x, y, height_at(x, y), fol) if rnd.random() < 0.3 else jungle_small(x, y, height_at(x, y), fol)
        elif name == "savanna":
            for x, y in cells_of(b, 9, 230, 13, 5):
                if dry(x, y):
                    acacia(x, y, height_at(x, y), fol)
        elif name == "mushroom":
            for x, y in cells_of(b, 7, 200, 10, 3.5):
                if dry(x, y):
                    huge_mushroom(x, y, height_at(x, y), rnd.random() < 0.5)
        elif name == "taiga":
            for x, y in cells_of(b, 7, 230, 4.6, 1.8):
                xi, yi = x - XMIN, y - YMIN
                if dry(x, y) and H[xi, yi] < 30:
                    if rnd.random() < 0.06 and y > 16:
                        boulder(x, y, height_at(x, y))
                    else:
                        spruce(x, y, height_at(x, y), rnd.randint(7, 13), 3 if rnd.random() < 0.5 else 2,
                               snowy=H[xi, yi] > 18)
        elif name == "meadow":
            for x, y in cells_of(b, 12, 120, 22, 8):
                if dry(x, y) and rnd.random() < 0.6:
                    (oak(x, y, height_at(x, y), fol) if rnd.random() < 0.5 else birch(x, y, height_at(x, y)))
            for x, y in cells_of(b, 60, 300, 9, 3):
                xi, yi = x - XMIN, y - YMIN
                if dry(x, y) and 20 < H[xi, yi] < 40:
                    spruce(x, y, height_at(x, y), rnd.randint(6, 10), 2, snowy=True)
        elif name == "snowy":
            for x, y in cells_of(b, 14, 300, 16, 6):
                xi, yi = x - XMIN, y - YMIN
                if dry(x, y) and not LAKE[xi, yi] and not VIEW_END[xi, yi] and rnd.random() < 0.5:
                    spruce(x, y, height_at(x, y), rnd.randint(6, 10), 2, snowy=True)
    log(f"tree voxels: {len(VOX) - n0}")


# --- the ice spikes of the snowy plains, and the igloo ------------------------
SPIKE_TOP_EL = 12.5


def visible_height(y):
    d = y + 0.5 - (0.5 - T.CAM_DIST)
    return T.CAM_HEIGHT + d * math.tan(math.radians(SPIKE_TOP_EL))


def place_spikes():
    b = NB - 1
    spikes = []

    def place(x, y, h):
        if any(math.hypot(x - a, y - c) < 2.5 + 0.08 * h for a, c in spikes):
            return
        xi, yi = x - XMIN, y - YMIN
        if not in_grid(x, y) or LAKE[xi, yi] or WATER[xi, yi]:
            return
        dx, dy = x + 0.5 - CAM_END[0], y + 0.5 - CAM_END[1]
        az = math.degrees(math.atan2(dx, dy))
        el = math.degrees(math.atan2(height_at(x, y) + h - CAM_END[2], math.hypot(dx, dy)))
        if abs(az - moon_az) < 11 and el > moon_el - 7.5:
            return
        if abs(x - X_STOP) < 6 and y < 14:
            return
        spikes.append((x, y))
        ice_spike(x, y, max(2, int(round(h))), 0.55 + 0.075 * h)

    lo = int(BORDERS[b]) + 3
    hi = int(X_STOP) + 30
    for _ in range(5):
        y = rnd.randint(6, 11)
        place(rnd.randint(lo, hi), y, visible_height(y) * rnd.uniform(0.4, 0.7))
    for _ in range(22):
        y = rnd.randint(12, 50)
        place(rnd.randint(lo, hi + 10), y, visible_height(y) * rnd.uniform(0.4, 1.0))
    for _ in range(16):
        y = rnd.randint(50, 110)
        place(rnd.randint(lo + 6, hi + 40), y, visible_height(y) * rnd.uniform(0.45, 0.95))
    igloo(int(BORDERS[b]) + 9, 17)
    log(f"ice spikes: {len(spikes)}")


# --- the plank bridge over the river ---------------------------------------
def bridge():
    xs = [x for x in range(int(RIVER_X) - 8, int(RIVER_X) + 9)
          if any(WATER[x - XMIN, y - YMIN] or H[x - XMIN, y - YMIN] < 0 for y in (-1, 0, 1, 2))]
    if not xs:
        return []
    x0, x1 = min(xs) - 1, max(xs) + 1
    for x in range(x0, x1 + 1):
        for y in (-1, 0, 1, 2):
            if height_at(x, y) <= -1:        # over the water only: on a bank the plank's top would share the ground's
                VOX[(x, y, -1)] = PLANKS
    for x in (min(xs), max(xs)):                           # posts down into the river bed
        for y in (-1, 2):
            for z in range(height_at(x, y), -1):
                VOX[(x, y, z)] = LOGS["oak"]
    deck = [x for x in range(x0, x1 + 1) if VOX.get((x, 0, -1)) == PLANKS]
    if not deck:
        return []
    log(f"bridge x {deck[0]}..{deck[-1]}")
    return [deck[0], deck[-1] + 1]


# --- foreground wipes ----------------------------------------------------------
def wipes(sink):
    for (wx, wy, kind) in T.wipe_positions(TRACK):
        x, y = int(math.floor(wx)), int(math.floor(wy))
        if kind == "oak":
            trunk(x, y, 0, 16, LOGS["oak"])
            for z in range(7, 17):
                blob(x, y, z, 2.0, 0.5, leaves("oak_leaves", BIO["flower_forest"]["foliage"]))
        elif kind == "birch":
            trunk(x, y, 0, 16, LOGS["birch"])
            blob(x, y, 14, 2.4, 2.0, leaves("birch_leaves", BIRCH_TINT))
        elif kind == "jungle":
            trunk(x, y, 0, 20, LOGS["jungle"], w=2)
            for k in range(14):
                PLANTS.append((x - 1, y, 13 - k, "vine", BIO["jungle"]["foliage"]))
        elif kind == "bamboo":
            for dx, dy in ((0, 0), (1, 0), (0, 1), (-1, 1)):
                bamboo_quads(sink, x + dx, y + dy, 0, rnd.randint(12, 16))
        elif kind == "cactus":
            cactus_quads(sink, x, y, 0, 6, flower=True)
            cactus_quads(sink, x + 1, y + 1, 0, 3)
        elif kind == "spruce":
            trunk(x, y, 0, 16, LOGS["spruce"])
            for z in range(6, 16):
                r = 2 if z < 13 else 1
                for dx in range(-r, r + 1):
                    for dy in range(-r, r + 1):
                        if not (abs(dx) == r and abs(dy) == r):
                            leaf(x + dx, y + dy, z, leaves("spruce_leaves", SPRUCE_TINT))
        elif kind == "spike":
            for z in range(0, 8):
                f = z / 8
                r = 0.9 * (1 - f) ** 1.4 + 0.3
                ri = int(math.ceil(r))
                for dx in range(-ri, ri + 1):
                    for dy in range(-1, 2):
                        if math.hypot(dx, dy * 1.6) <= r:
                            VOX[(x + dx, y + dy, z)] = PACKED_ICE


# --- plants ------------------------------------------------------------------
PLANT_TINTED = {"short_grass", "tall_grass", "fern", "large_fern", "vine", "sugar_cane"}


def place_plants():
    n0 = len(PLANTS)
    for b, name in enumerate(T.BIOME_NAMES):
        c = BIO[name]
        g = c["grass"]
        for x, y in cells_of(b, -3, 70, 1, 0):
            xi, yi = x - XMIN, y - YMIN
            if y == 0 or not dry(x, y) or (x, y, H[xi, yi]) in VOX:
                continue
            if y in (-1, -2) or (y < 0 and rnd.random() < 0.6):  # keep the line to his feet clear
                continue
            z = H[xi, yi]
            top = TOP[xi, yi]
            r = rnd.random()
            n = N_PATCH[xi, yi]
            if name == "beach":
                if top != SAND and r < 0.25:
                    PLANTS.append((x, y, z, "short_grass", g))
            elif name == "plains":
                if r < 0.30:
                    PLANTS.append((x, y, z, "short_grass", g))
                elif r < 0.36:
                    PLANTS.append((x, y, z, "tall_grass", g))
                elif r < 0.47 and n > -0.15:
                    PLANTS.append((x, y, z, "sunflower", None))
                elif r < 0.50:
                    PLANTS.append((x, y, z, rnd.choice(FLOWERS[:5]), None))
            elif name == "flower_forest":
                if r < 0.45:
                    k = int((fbm(x / 7.0, y / 7.0, 401, 2) + 1) * 5.5) % 11
                    PLANTS.append((x, y, z, FLOWERS[k], None))
                elif r < 0.6:
                    PLANTS.append((x, y, z, "short_grass", g))
            elif name == "cherry":
                if r < 0.35:
                    PLANTS.append((x, y, z, "pink_petals", None))
                elif r < 0.45:
                    PLANTS.append((x, y, z, "short_grass", g))
            elif name in ("birch", "dark_forest"):
                if r < 0.18:
                    PLANTS.append((x, y, z, "short_grass", g))
                elif r < 0.22:
                    PLANTS.append((x, y, z, "fern", g))
                elif r < 0.25 and name == "dark_forest":
                    PLANTS.append((x, y, z, rnd.choice(["red_mushroom", "brown_mushroom"]), None))
                elif r < 0.35:
                    PLANTS.append((x, y, z, "leaf_litter", None))
            elif name == "pale_garden":
                if r < 0.30:
                    PLANTS.append((x, y, z, "pale_moss_carpet", None))
                elif r < 0.34:
                    PLANTS.append((x, y, z, "closed_eyeblossom", None))
            elif name == "swamp":
                if r < 0.16:
                    PLANTS.append((x, y, z, "short_grass", g))
                elif r < 0.19:
                    PLANTS.append((x, y, z, "blue_orchid", None))
            elif name == "mangrove":
                if r < 0.08:
                    PLANTS.append((x, y, z, "short_grass", g))
            elif name in ("jungle", "bamboo"):
                if name == "bamboo" and r < 0.22 and y > 2:
                    PLANTS.append((x, y, z, "bamboo", None))
                elif r < 0.36:
                    PLANTS.append((x, y, z, "fern", g))
                elif r < 0.5:
                    PLANTS.append((x, y, z, "short_grass", g))
                elif r < 0.56:
                    PLANTS.append((x, y, z, "large_fern", g))
                elif r < 0.565 and y > 2:
                    VOX[(x, y, z)] = MELON
            elif name == "savanna":
                if r < 0.32:
                    PLANTS.append((x, y, z, "short_grass", g))
                elif r < 0.44:
                    PLANTS.append((x, y, z, "tall_grass", g))
            elif name == "desert":
                if r < 0.02:
                    PLANTS.append((x, y, z, "dead_bush", None))
                elif r < 0.05:
                    PLANTS.append((x, y, z, "short_dry_grass", None))
                elif r < 0.058 and y > 2:
                    PLANTS.append((x, y, z, "cactus", rnd.randint(1, 3)))
            elif name == "badlands":
                if r < 0.03 and top in (RED_SAND,):
                    PLANTS.append((x, y, z, "dead_bush", None))
                elif r < 0.04 and top == RED_SAND and y > 2:
                    PLANTS.append((x, y, z, "cactus", rnd.randint(1, 3)))
            elif name == "mushroom":
                if r < 0.03:
                    PLANTS.append((x, y, z, rnd.choice(["red_mushroom", "brown_mushroom"]), None))
            elif name == "taiga":
                if r < 0.22:
                    PLANTS.append((x, y, z, "fern", g))
                elif r < 0.28:
                    PLANTS.append((x, y, z, "large_fern", g))
                elif r < 0.32:
                    PLANTS.append((x, y, z, "sweet_berry_bush_stage3", None))
                elif r < 0.40:
                    PLANTS.append((x, y, z, "short_grass", g))
            elif name == "meadow":
                if r < 0.32:
                    PLANTS.append((x, y, z, "short_grass", g))
                elif r < 0.46:
                    PLANTS.append((x, y, z, "tall_grass", g))
                elif r < 0.58:
                    k = int((fbm(x / 6.0, y / 6.0, 402, 2) + 1) * 3.5) % 6
                    PLANTS.append((x, y, z, ["allium", "azure_bluet", "cornflower", "dandelion", "oxeye_daisy", "poppy"][k], None))
    # lily pads on the swamp water
    for b in (BI_OF["swamp"], BI_OF["mangrove"]):
        for x, y in [(x, y) for x in range(int(BORDERS[b]) - 5, int(BORDERS[b + 1]) + 8) for y in [*range(-9, -2), *range(2, 50)]]:
            xi, yi = x - XMIN, y - YMIN
            if in_grid(x, y) and WATER[xi, yi] and VIS[xi, yi] and BI[xi, yi] == b and rnd.random() < 0.12:
                PLANTS.append((x, y, 0, "lily_pad", None))
    # between the lens and his feet only flat covers: anything standing there is a big defocused
    # blob in the near field (or hides his legs)
    flat = {"lily_pad", "pink_petals", "leaf_litter", "pale_moss_carpet"}
    PLANTS[n0:] = [p for p in PLANTS[n0:] if not (p[1] < 0 and p[3] not in flat)]
    log(f"plants: {len(PLANTS) - n0}")


def plant_quads(sink):
    """Cross plants (two diagonal quads), tall ones stacked, flat covers, sunflower heads."""
    h = 0.5 / math.sqrt(2) * 1.0
    by = {}
    for (x, y, z, kind, extra) in PLANTS:
        by.setdefault(kind, []).append((x, y, z, extra))
    for kind, items in by.items():
        arr = np.array([(a, b, c) for a, b, c, _ in items], float)
        extra = [e for *_, e in items]
        n = len(arr)
        if kind == "cactus":
            for (x, y, z), hh in zip(arr.astype(int), extra):
                cactus_quads(sink, x, y, z, hh)
            continue
        if kind == "bamboo":
            for (x, y, z) in arr.astype(int):
                bamboo_quads(sink, x, y, z, rnd.randint(6, 14))
            continue
        if kind in ("lily_pad", "pink_petals", "leaf_litter", "pale_moss_carpet"):
            zoff = {"lily_pad": -0.11, "pink_petals": 0.02, "leaf_litter": 0.015, "pale_moss_carpet": 0.0625}[kind]
            tint = LILY_TINT if kind == "lily_pad" else (0x8B7D4A if kind == "leaf_litter" else None)
            rot = np.array([rnd.randint(0, 3) for _ in range(n)])
            q = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float)
            v = np.zeros((n, 4, 3))
            v[:, :, :2] = arr[:, None, :2] + q[None]
            v[:, :, 2] = arr[:, None, 2] + zoff
            uv = np.stack([np.roll(QUAD_UV, r, 0) for r in rot])
            sink.quads(mat(kind, tint, kind="plant"), v, uv)
            continue
        if kind == "vine":
            # flat on the nearest open side of the cell, facing out
            for (x, y, z), tint in zip(arr, extra):
                d = rnd.choice([(0.02, None), (0.98, None), (None, 0.02), (None, 0.98)])
                if d[0] is not None:
                    v = [(x + d[0], y, z), (x + d[0], y + 1, z), (x + d[0], y + 1, z + 1), (x + d[0], y, z + 1)]
                else:
                    v = [(x, y + d[1], z), (x + 1, y + d[1], z), (x + 1, y + d[1], z + 1), (x, y + d[1], z + 1)]
                sink.quads(mat("vine", tint, kind="plant"), [v])
            continue
        off = np.array([(rnd.uniform(-0.22, 0.22), rnd.uniform(-0.22, 0.22)) for _ in range(n)])
        c = arr[:, :2] + 0.5 + off
        z = arr[:, 2]
        tint = extra[0] if kind in PLANT_TINTED else None
        if kind == "bamboo_large_leaves" or kind == "bamboo_small_leaves":
            c = arr[:, :2] + 0.5
            tint = None

        def cross(tex, z0, height=1.0, scale=1.0, tint_=tint):
            s = h * scale
            for (ax, ay, bx, by_) in ((-s, -s, s, s), (-s, s, s, -s)):
                v = np.zeros((n, 4, 3))
                v[:, 0, :2] = c + (ax, ay); v[:, 1, :2] = c + (bx, by_)
                v[:, 2, :2] = c + (bx, by_); v[:, 3, :2] = c + (ax, ay)
                v[:, 0, 2] = v[:, 1, 2] = z0
                v[:, 2, 2] = v[:, 3, 2] = z0 + height
                sink.quads(mat(tex, tint_, kind="plant"), v)

        if kind in ("tall_grass", "large_fern", "sunflower"):
            cross(f"{kind}_bottom", z)
            cross(f"{kind}_top", z + 1)
            if kind == "sunflower":                      # the head faces the morning sun (and us)
                a = math.radians(-30)
                fdir = np.array([math.sin(a), -math.cos(a)])
                side = np.array([fdir[1], -fdir[0]])
                hc = np.column_stack([c + fdir * 0.12, z + 1.55])
                for tex, sgn in (("sunflower_front", 1), ("sunflower_back", -1)):
                    v = np.zeros((n, 4, 3))
                    tilt = np.array([*(fdir * 0.17), 0.0])
                    for k, (sx, sz) in enumerate(((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5))):
                        sxx = sx * sgn
                        v[:, k, :2] = hc[:, :2] + side * sxx * 0.84 + (fdir * (0.012 * sgn))
                        v[:, k, 2] = hc[:, 2] + sz * 0.84
                        v[:, k] += tilt * (-sz)
                    sink.quads(mat(tex, kind="plant"), v)
        elif kind in ("bamboo_large_leaves", "bamboo_small_leaves"):
            cross(kind, z, 1.0, 1.3)
        elif kind == "pale_hanging_moss":
            cross("pale_hanging_moss", z)
        else:
            cross(kind, z)


# =============================================================================
# features -> faces
# =============================================================================
def solid(x, y, z):
    b = VOX.get((x, y, z))
    if b is not None:
        return not BLOCKS[b]["transparent"]
    return z < height_at(x, y)


def voxel_faces(sink):
    buckets = {}
    for (x, y, z), b in VOX.items():
        blk = BLOCKS[b]
        for d in DIRS:
            nx, ny, nz = x + d[0], y + d[1], z + d[2]
            nb = VOX.get((nx, ny, nz))
            if b == SNOW_LAYER:
                if d[2] == -1 or (nb == SNOW_LAYER and d[2] == 0) or solid(nx, ny, nz):
                    continue
            elif nb == b and blk["transparent"]:
                continue                                    # leaves next to the same leaves: one face is enough
            elif solid(nx, ny, nz):
                continue
            face = "top" if d[2] == 1 else ("bottom" if d[2] == -1 else "side")
            # a block at z = -1 tops out at 0, above the water line (-0.125): its top face is dry
            under = (z < -1 or (z == -1 and d[2] != 1)) and WATER[x - XMIN, y - YMIN] if in_grid(x, y) else False
            buckets.setdefault((blk[face], d, b == SNOW_LAYER, under, WCOL[x - XMIN, y - YMIN] if under else 0),
                               []).append((x, y, z))
    for (m, d, thin, under, wc), pos in buckets.items():
        att = None
        if under:
            p = np.array(pos)
            att = underwater(-0.125 - (p[:, 2] + 0.5), np.repeat(colhex(wc)[None], len(p), 0))
        sink.faces(m, pos, d, zscale=0.125 if thin else 1.0, attr=att)


def snow_layers(sink):
    """1/8-block snow steps near the path on the snowy plains: texture and parallax up close."""
    b = NB - 1
    lx = np.arange(int(BORDERS[b]) - 4, XMAX)
    layers = {}
    for j in [j for j in range(-4, 4) if j != 0]:
        y = j + 0.5
        n = 1.6 + 3.2 * fbm(lx / 6.5, np.full(lx.shape, y / 6.5), 61, 3) + 1.2 * Perlin(62)(lx / 2.1, y / 2.1 + 9.0)
        n = np.clip(np.round(n), 0, 3).astype(int)
        n = np.where(BI[lx - XMIN, j - YMIN] == b, n, 0)
        if j in (-1, 1):
            n = np.minimum(n, 2)
        layers[j] = n
    for j, n in layers.items():
        for k in range(1, 4):
            xs = lx[n == k]
            if len(xs) == 0:
                continue
            pos = np.stack([xs, np.full(len(xs), j), np.zeros(len(xs))], -1)
            sink.faces(mat("snow"), pos, (0, 0, 1), zscale=k / 8)
            for (dx, dy) in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
                nb = np.roll(n, -dx) if dx else layers.get(j + dy, np.zeros_like(n))
                sel = nb[n == k] < k
                if sel.any():
                    sink.faces(mat("snow"), pos[sel], (dx, dy, 0), zscale=k / 8)


# =============================================================================
# the path under his feet, for the footsteps and the kicked-up particles
# =============================================================================
def surface_kind(bid):
    name = BLOCKS[bid]["name"] if bid >= 0 else "terracotta"
    if name in ("sand", "red_sand"):
        return "sand"
    if name == "oak_planks":
        return "wood"
    if name == "mud":
        return "mud"
    if name in ("snow", "grass_snow"):
        return "snow"
    if name in ("stone", "gravel", "calcite") or "terracotta" in name or name == "packed_ice":
        return "stone"
    return "grass"


def path_surfaces(bridge_span):
    xs = np.arange(-20, int(X_STOP) + 30)
    kinds = [surface_kind(int(TOP[x - XMIN, J0])) for x in xs]
    if bridge_span:
        for i, x in enumerate(xs):
            if bridge_span[0] <= x < bridge_span[1]:
                kinds[i] = "wood"
    segs = []
    for x, k in zip(xs, kinds):
        if not segs or segs[-1][1] != k:
            segs.append([int(x), k])
    return segs


# =============================================================================
def generate():
    terrain, feats, plants = Sink(), Sink(), Sink()
    terrain_faces(terrain)
    log("terrain faces done")
    span = bridge()
    place_trees()
    place_spikes()
    pyramid(int(BORDERS[BI_OF["desert"]]) + 14, 52)
    wipes(feats)
    place_plants()
    voxel_faces(feats)
    snow_layers(terrain)
    plant_quads(plants)
    log(f"feature voxels: {len(VOX)}")
    out = {}
    for sink, group in ((terrain, "Terrain"), (feats, "Features"), (plants, "Plants")):
        for m, (v, uv, a) in sink.result().items():
            out[(group, m)] = (v, uv, a)
    nq = sum(len(v) // 4 for v, _, _ in out.values())
    log(f"materials {len(MATS)}, meshes {len(out)}, quads {nq}")
    return dict(meshes=out, mats=MATS, path=path_surfaces(span), borders=BORDERS.tolist(), x_stop=X_STOP)


def map_image(path, data):
    """Top-down map: each column coloured by its block's texture, shaded by height."""
    from PIL import Image
    mc = os.path.join(HERE, "..", "assets", "mc")
    cache = {}

    def avg(mname):
        if mname not in cache:
            spec = MATS[mname]
            im = np.asarray(Image.open(os.path.join(mc, spec["tex"] + ".png")).convert("RGBA"), float) / 255
            a = im[..., 3:]
            col = (im[..., :3] * a).sum((0, 1)) / max(a.sum(), 1)
            if spec["tint"] is not None:
                col = col * colhex(spec["tint"])
            cache[mname] = col
        return cache[mname]

    img = np.zeros(H.shape + (3,))
    for bt in np.unique(TOP):
        m = TOP == bt
        img[m] = avg(BLOCKS[bt]["top"]) if bt >= 0 else np.array([0.62, 0.38, 0.27])
    img[WATER] = img[WATER] * 0.3 + 0.7 * np.array([0.25, 0.42, 0.8])
    shade = 0.75 + 0.25 * np.clip(H / 30, -1, 1)
    img *= shade[..., None]
    for (x, y, z), b in VOX.items():
        if in_grid(x, y):
            img[x - XMIN, y - YMIN] = avg(BLOCKS[b]["top"]) * 0.9
    img[~VIS] *= 0.35
    img[:, J0] = [1, 0.1, 0.1]
    for bx in BORDERS[1:]:
        if XMIN <= bx < XMAX:
            img[int(bx) - XMIN, :J0 - 2] = [1, 1, 1]
    im = (np.clip(img, 0, 1) * 255).astype(np.uint8).transpose(1, 0, 2)[::-1]
    Image.fromarray(im).resize((im.shape[1] * 2, im.shape[0] * 2), Image.NEAREST).save(path)
    log("map saved", path)


if __name__ == "__main__":
    data = generate()
    with open(os.path.join(HERE, "..", "out", "path_surface.json"), "w") as f:
        json.dump(data["path"], f)
    if len(sys.argv) > 1:
        map_image(sys.argv[1], data)
    print(data["path"])

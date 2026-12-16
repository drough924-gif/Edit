"""SMP-style YouTube thumbnail: the hero in front of two armies, a castle at sunset.

    blender -b --factory-startup --python scripts/build_scene.py -- [out/thumb.blend] [key=value ...]

Every number worth tuning lives in CFG and can be overridden on the command line,
e.g.  hero_yaw=40 cam_x=2.5 lite=1   (lite=1: no mountains/trees, sparse armies, for layout tests)
"""
import math
import os
import random
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mclib as mc  # noqa: E402
from mclib import PX, BPX, image, lin, pixel_mat, dye_lin  # noqa: E402

T0 = time.time()


def log(*a):
    print(f"[build {time.time() - T0:6.1f}s]", *a, flush=True)


CFG = dict(
    # output / framing
    res_x=3840, res_y=2160, samples=256,
    lens=28.0, fstop=8.0,
    cam_x=1.65, cam_y=-3.66, cam_h=1.4, cam_heading=-1.7, cam_pitch=-6.0,
    # hero
    ledge=14, hero_x=0.3, hero_y=0.0, hero_yaw=40.0, head_yaw=-20.0, head_pitch=6.0,
    hand_y=-4.0, hand_z=12.0, hand_x=2.2,
    # sky and light
    sky="16k", sky_strength=1.0, glow_az=1.5, sky_squash=2.2, sky_sat=1.35, sky_gamma=1.15,
    sun_az=1.5, sun_el=4.5, sun_power=4.0,
    key_power=250.0, rim_power=250.0, fill_power=0.0, exposure=-1.0,
    # world
    mtn=150.0, snow=92.0, pass_w=70.0, treeline=80.0,
    banner_scale=1.8,
    castle_y=290, army_y0=10.0, army_y1=262.0, spacing=1.2, road_w=3.0, army_gap=4.6,
    haze_k=0.0007, haze_start=25.0, haze_max=0.96, haze_gain=0.7, haze_knee=4.0,
    beams=0.0, beam_x=0.535, beam_y=0.64, beam_len=0.35, beam_thr=2.0,
    lite=0, seed=7,
)
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.join(mc.ROOT, "out", "thumb.blend")
for a in argv:
    if a.endswith(".blend"):
        OUT = os.path.abspath(a)
    elif "=" in a:
        k, v = a.split("=", 1)
        if k not in CFG:
            sys.exit(f"unknown setting {k}")
        CFG[k] = v if isinstance(CFG[k], str) else type(CFG[k])(float(v))
C = CFG
log("settings:", " ".join(f"{k}={v}" for k, v in C.items()))

SC = bpy.context.scene
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob, do_unlink=True)
rnd = random.Random(C["seed"])
rng = np.random.default_rng(C["seed"])
LITE = bool(C["lite"])


def collection(name, parent=None, link=True):
    c = bpy.data.collections.new(name)
    if link:
        (parent or SC.collection).children.link(c)
    return c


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


def dir_from(az, el):
    az, el = math.radians(az), math.radians(el)
    return Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))


# =============================================================================
# sky: Poly Haven "The Sky Is On Fire" (CC0), rotated so its sunset glow sits at glow_az
# =============================================================================
SKY_PATH = os.path.join(mc.ROOT, "assets", "sky", f"the_sky_is_on_fire_{C['sky']}.exr")
SKY_IMG = bpy.data.images.load(SKY_PATH, check_existing=True)


def blurred_sky(w=128, h=64):
    """A heavily averaged copy of the HDRI: the haze takes its colour from here, so far terrain fades
    into the sky's broad colour field instead of picking up streaks of individual clouds."""
    src = os.path.join(mc.ROOT, "assets", "sky", "the_sky_is_on_fire_4k.exr")
    im = bpy.data.images.load(src if os.path.exists(src) else SKY_PATH, check_existing=True)
    W, Hh = im.size
    a = np.empty(W * Hh * 4, np.float32)
    im.pixels.foreach_get(a)
    a = a.reshape(Hh, W, 4)[:, :, :3]
    a = a.reshape(h, Hh // h, w, W // w, 3).mean(axis=(1, 3))
    for _ in range(3):                                   # soften further; u wraps around, v clamps
        a = (np.roll(a, 1, 1) + 2 * a + np.roll(a, -1, 1)) / 4
        a = (np.vstack([a[:1], a[:-1]]) + 2 * a + np.vstack([a[1:], a[-1:]])) / 4
    out = bpy.data.images.new("SkyBlur", w, h, alpha=False, float_buffer=True)
    out.pixels.foreach_set(np.concatenate([a, np.ones((h, w, 1), np.float32)], 2).ravel())
    os.makedirs(mc.GEN, exist_ok=True)
    out.filepath_raw = os.path.join(mc.GEN, "sky_blur.exr")
    out.file_format = "OPEN_EXR"
    out.save()
    if im is not SKY_IMG:
        bpy.data.images.remove(im)
    return out


SKY_BLUR = blurred_sky()
# Cycles' equirect lookup: u = 0.5 - atan2(y, x) / 2pi. The HDRI's sunset glow is at u = 0.6656,
# i.e. azimuth 149.6 deg (0 = +Y, positive to the right) when unrotated; the mapping turns it to glow_az.
PHI = math.radians(C["glow_az"] - 149.6)

world = bpy.data.worlds.new("Sky")
SC.world = world
try:
    world.use_nodes = True
except Exception:
    pass
wn, wl = world.node_tree.nodes, world.node_tree.links
for n in list(wn):
    wn.remove(n)


def sky_look_group(img, name):
    """Direction -> graded sky colour. The upper hemisphere is squashed toward the horizon
    (tan(el) * sky_squash), so the fiery cloud streaks 20-40 deg up come down into the thin band of
    sky a level camera sees, while the glow stays on the horizon; then saturation and a gamma lift."""
    ng = bpy.data.node_groups.new(name, "ShaderNodeTree")
    ng.interface.new_socket("Vector", in_out="INPUT", socket_type="NodeSocketVector")
    ng.interface.new_socket("Color", in_out="OUTPUT", socket_type="NodeSocketColor")
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(gi.outputs[0], sep.inputs[0])
    up = N.new("ShaderNodeMath"); up.operation = "MAXIMUM"; up.inputs[1].default_value = 0.0
    L.new(sep.outputs[2], up.inputs[0])
    zq = N.new("ShaderNodeMath"); zq.operation = "MULTIPLY_ADD"; zq.inputs[1].default_value = C["sky_squash"] - 1
    L.new(up.outputs[0], zq.inputs[0]); L.new(sep.outputs[2], zq.inputs[2])
    cmb = N.new("ShaderNodeCombineXYZ")
    L.new(sep.outputs[0], cmb.inputs[0]); L.new(sep.outputs[1], cmb.inputs[1]); L.new(zq.outputs[0], cmb.inputs[2])
    nrm = N.new("ShaderNodeVectorMath"); nrm.operation = "NORMALIZE"; L.new(cmb.outputs[0], nrm.inputs[0])
    mp = N.new("ShaderNodeMapping"); mp.vector_type = "POINT"; mp.inputs["Rotation"].default_value = (0, 0, PHI)
    L.new(nrm.outputs[0], mp.inputs["Vector"])
    env = N.new("ShaderNodeTexEnvironment"); env.image = img; env.interpolation = "Cubic"
    L.new(mp.outputs[0], env.inputs["Vector"])
    hsv = N.new("ShaderNodeHueSaturation"); hsv.inputs["Saturation"].default_value = C["sky_sat"]
    L.new(env.outputs["Color"], hsv.inputs["Color"])
    gam = N.new("ShaderNodeGamma"); gam.inputs["Gamma"].default_value = C["sky_gamma"]
    L.new(hsv.outputs["Color"], gam.inputs["Color"])
    L.new(gam.outputs[0], go.inputs[0])
    return ng


SKY_LOOK = sky_look_group(SKY_IMG, "SkyLook")
SKY_LOOK_BLUR = sky_look_group(SKY_BLUR, "SkyLookBlur")
tc = wn.new("ShaderNodeTexCoord")
wsky = wn.new("ShaderNodeGroup"); wsky.node_tree = SKY_LOOK
wbg = wn.new("ShaderNodeBackground"); wbg.name = "SkyBG"
wbg.inputs["Strength"].default_value = C["sky_strength"]
wout = wn.new("ShaderNodeOutputWorld")
wl.new(tc.outputs["Generated"], wsky.inputs[0])
wl.new(wsky.outputs[0], wbg.inputs["Color"])
wl.new(wbg.outputs[0], wout.inputs["Surface"])


def atmos_group():
    """Aerial perspective for camera rays: distant surfaces fade into the sky colour just above
    the horizon in their own direction (orange toward the sunset, violet away from it)."""
    ng = bpy.data.node_groups.new("Atmos", "ShaderNodeTree")
    ng.interface.new_socket("Shader", in_out="INPUT", socket_type="NodeSocketShader")
    ng.interface.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    geo = N.new("ShaderNodeNewGeometry")
    neg = N.new("ShaderNodeVectorMath"); neg.operation = "SCALE"
    neg.inputs["Scale"].default_value = -1.0
    L.new(geo.outputs["Incoming"], neg.inputs[0])
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(neg.outputs[0], sep.inputs[0])
    mz = N.new("ShaderNodeMath"); mz.operation = "MAXIMUM"; mz.inputs[1].default_value = 0.045
    L.new(sep.outputs[2], mz.inputs[0])
    cmb = N.new("ShaderNodeCombineXYZ")
    L.new(sep.outputs[0], cmb.inputs[0]); L.new(sep.outputs[1], cmb.inputs[1]); L.new(mz.outputs[0], cmb.inputs[2])
    nrm = N.new("ShaderNodeVectorMath"); nrm.operation = "NORMALIZE"; L.new(cmb.outputs[0], nrm.inputs[0])
    sky = N.new("ShaderNodeGroup"); sky.node_tree = SKY_LOOK_BLUR
    L.new(nrm.outputs[0], sky.inputs[0])
    # c / (1 + |c| / knee): keeps the hue, tames the sun's peak
    ln = N.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"; L.new(sky.outputs[0], ln.inputs[0])
    kn = N.new("ShaderNodeMath"); kn.operation = "MULTIPLY_ADD"
    kn.inputs[1].default_value = 1.0 / C["haze_knee"]; kn.inputs[2].default_value = 1.0
    L.new(ln.outputs["Value"], kn.inputs[0])
    iv = N.new("ShaderNodeMath"); iv.operation = "DIVIDE"; iv.inputs[0].default_value = 1.0
    L.new(kn.outputs[0], iv.inputs[1])
    sc = N.new("ShaderNodeVectorMath"); sc.operation = "SCALE"
    L.new(sky.outputs[0], sc.inputs[0]); L.new(iv.outputs[0], sc.inputs["Scale"])
    em = N.new("ShaderNodeEmission"); em.name = "HazeEmission"
    em.inputs["Strength"].default_value = C["sky_strength"] * C["haze_gain"]
    L.new(sc.outputs[0], em.inputs["Color"])
    cam = N.new("ShaderNodeCameraData")
    d0 = N.new("ShaderNodeMath"); d0.operation = "SUBTRACT"; d0.inputs[1].default_value = C["haze_start"]
    L.new(cam.outputs["View Distance"], d0.inputs[0])
    d1 = N.new("ShaderNodeMath"); d1.operation = "MAXIMUM"; d1.inputs[1].default_value = 0.0
    L.new(d0.outputs[0], d1.inputs[0])
    d2 = N.new("ShaderNodeMath"); d2.operation = "MULTIPLY"; d2.inputs[1].default_value = -C["haze_k"]
    d2.name = "HazeK"
    L.new(d1.outputs[0], d2.inputs[0])
    d3 = N.new("ShaderNodeMath"); d3.operation = "EXPONENT"; L.new(d2.outputs[0], d3.inputs[0])
    d4 = N.new("ShaderNodeMath"); d4.operation = "SUBTRACT"; d4.inputs[0].default_value = 1.0
    L.new(d3.outputs[0], d4.inputs[1])
    d5 = N.new("ShaderNodeMath"); d5.operation = "MULTIPLY"; d5.inputs[1].default_value = C["haze_max"]
    L.new(d4.outputs[0], d5.inputs[0])
    lp = N.new("ShaderNodeLightPath")
    d6 = N.new("ShaderNodeMath"); d6.operation = "MULTIPLY"
    L.new(d5.outputs[0], d6.inputs[0]); L.new(lp.outputs["Is Camera Ray"], d6.inputs[1])
    mix = N.new("ShaderNodeMixShader")
    L.new(d6.outputs[0], mix.inputs[0]); L.new(gi.outputs[0], mix.inputs[1]); L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], go.inputs[0])
    return ng


mc.Look.atmos = atmos_group()
log("sky + haze ready")

# =============================================================================
# block materials
# =============================================================================
GRASS = lin(mc.srgb(0x91BD59))     # plains grass colour
OAK = lin(mc.srgb(0x77AB2F))       # plains foliage colour
SPRUCE = lin(mc.srgb(0x619961))
MATDEF = {
    "grass_top": dict(tex="block/grass_block_top.png", tint=GRASS, rough=0.9),
    "grass_side": dict(tex="block/grass_block_side.png", overlay="block/grass_block_side_overlay.png",
                       overlay_tint=GRASS, rough=0.9),
    "oak_leaves": dict(tex="block/oak_leaves.png", tint=OAK, rough=0.8, alpha=True, force_opaque=True),
    "spruce_leaves": dict(tex="block/spruce_leaves.png", tint=SPRUCE, rough=0.8, alpha=True, force_opaque=True),
    "window": dict(tex="block/glowstone.png", emission=5.0, emission_tint=(1.0, 0.62, 0.3), rough=0.6),
    "sand": dict(tex="block/sand.png", tint=(1.0, 0.80, 0.52), rough=0.95, spec=0.25),
    "snow": dict(tex="block/snow.png", rough=0.6, spec=0.4),
    "dark_oak_fence": dict(tex="block/dark_oak_planks.png"),
}
_BM = {}


def bmat(key):
    if key not in _BM:
        d = dict(MATDEF.get(key, {}))
        tex = d.pop("tex", f"block/{key}.png")
        if "overlay" in d:
            d["overlay"] = image(d["overlay"])
        _BM[key] = pixel_mat(key, image(tex), **d)
    return _BM[key]


# block -> (top, side, bottom) material keys
FACES = {
    "grass": ("grass_top", "grass_side", "dirt"),
    "oak_log": ("oak_log_top", "oak_log", "oak_log_top"),
    "spruce_log": ("spruce_log_top", "spruce_log", "spruce_log_top"),
    "dark_oak_log": ("dark_oak_log_top", "dark_oak_log", "dark_oak_log_top"),
    "sandstone": ("sandstone_top", "sandstone", "sandstone_bottom"),
}


def faces_of(b):
    return FACES.get(b, (b, b, b))


class MatDict(dict):
    def __missing__(self, k):
        return bmat(k)


MATS = MatDict()

# =============================================================================
# voxel structures (ledge, castle, trees) + the terrain heightmap
# =============================================================================
VOX = {}


def put(x, y, z, b):
    VOX[(int(x), int(y), int(z))] = b


def stone():
    r = rnd.random()
    return "mossy_stone_bricks" if r < 0.09 else "cracked_stone_bricks" if r < 0.19 else "stone_bricks"


def rock():
    r = rnd.random()
    return ("andesite" if r < 0.14 else "cobblestone" if r < 0.21 else "mossy_cobblestone" if r < 0.26
            else "tuff" if r < 0.30 else "stone")


LH = int(C["ledge"])
HX, HY = C["hero_x"], C["hero_y"]
# the hero's lookout: a rock spire at the head of the road. Its top ends just right of and behind the
# hero's feet; lower down it widens in ragged steps to the battlefield, so the frame shows the drop.
spn = Perlin(C["seed"] + 5)
FOOT = set()
for z in range(LH):
    g = LH - 1 - z                                      # blocks below the top
    amp = min(1.4, 0.3 * g)
    for x in range(-9 - g // 2, 3 + g):
        for y in range(-8, 3 + g):
            er = 1 + 0.5 * g + amp * spn(y * 0.33, z * 0.33)
            eb = 1 + 0.38 * g + amp * spn(x * 0.33 + 40.0, z * 0.33)
            if x >= er or y >= eb:
                continue
            put(x, y, z, rock())
            if z == 0:
                FOOT.add((x, y))
for (x, y, z), b in list(VOX.items()):
    if (x, y, z + 1) in VOX:
        continue
    r = rnd.random()
    if z < LH - 1:                                     # step tops: turf, a little moss and rubble
        VOX[(x, y, z)] = "grass" if r < 0.72 else "mossy_cobblestone" if r < 0.84 else b
    else:                                              # the lookout itself
        VOX[(x, y, z)] = ("cobblestone" if r < 0.2 else "andesite" if r < 0.34 else "mossy_cobblestone"
                          if r < 0.42 else "stone")
log("spire blocks:", len(VOX))

# --- terrain: battlefield valley, wooded side hills, mountains behind the castle
hf = math.atan(18.0 / C["lens"])
TL = math.tan(hf - math.radians(C["cam_heading"])) * 0.90
TR = math.tan(hf + math.radians(C["cam_heading"])) * 0.86
CX, CY = C["cam_x"], C["cam_y"]


def flat_left(y):
    return CX - TL * (y - CY) - 6


def flat_right(y):
    return CX + TR * (y - CY) + 6


X0, X1, Y0, Y1 = -900, 760, -40, (420 if LITE else 1150)
xs = np.arange(X0, X1)
ys = np.arange(Y0, Y1)
GX, GY = np.meshgrid(xs + 0.5, ys + 0.5, indexing="ij")
fl, fr = flat_left(GY), flat_right(GY)
out_l, out_r = fl - GX, GX - fr
side = sstep(0, 55, np.maximum(out_l, out_r)) * (7 + 30 * np.clip(fbm(GX / 70, GY / 70, 11) + 0.3, 0, None))
back = sstep(440, 660, GY) * (16 + C["mtn"] * ridged(GX / 240, GY / 220, 21) ** 1.5 + 14 * fbm(GX / 70, GY / 70, 23))
back *= 0.25 + 0.75 * sstep(C["pass_w"], C["pass_w"] + 230, np.abs(GX))   # a low pass behind the castle keeps the glow open
Hf = np.maximum(side, back)
Hf[(np.abs(GX) < 80) & (GY > C["castle_y"] - 20) & (GY < C["castle_y"] + 95)] = 0
H = np.round(Hf).astype(int)
H[GY < 2] = 0
TLv = math.tan(hf - math.radians(C["cam_heading"])) + 0.12
TRv = math.tan(hf + math.radians(C["cam_heading"])) + 0.12
VIS = (GX > CX - TLv * (GY - CY) - 40) & (GX < CX + TRv * (GY - CY) + 40)

TOP = np.full(H.shape, 0, np.int8)            # 0 grass, 1 sand, 2 gravel, 3 coarse dirt, 4 stone, 5 snow
RW = C["road_w"]
road = (np.abs(GX) < RW) & (GY > 1) & (GY < C["castle_y"] + 1)
edge = (np.abs(GX) >= RW) & (np.abs(GX) < RW + 1) & (GY > 1) & (GY < C["castle_y"] + 1)
TOP[road] = 1
TOP[edge & (rng.random(H.shape) < 0.55)] = 2
TOP[(TOP == 0) & (H == 0) & (rng.random(H.shape) < 0.07)] = 3
gx_, gy_ = np.gradient(H.astype(float))
steep = np.maximum(np.abs(gx_), np.abs(gy_)) >= 1.6
TOP[(H > 0) & steep] = 4
snowline = C["snow"] + 12 * fbm(GX / 40, GY / 40, 51)
TOP[(H > snowline)] = 5
TOP_KEYS = {0: "grass", 1: "sand", 2: "gravel", 3: "coarse_dirt", 4: "stone", 5: "snow"}
SUB_OF = {0: "dirt", 1: "sand", 2: "gravel", 3: "dirt", 4: "stone", 5: "stone"}

terrain = mc.FaceSink()
ii, jj = np.meshgrid(xs, ys, indexing="ij")
for t, key in TOP_KEYS.items():
    m = (TOP == t) & VIS
    if not m.any():
        continue
    pos = np.stack([ii[m], jj[m], H[m] - 1], -1)
    rot = rng.integers(0, 4, len(pos)) if key in ("grass", "sand", "coarse_dirt", "gravel", "snow") else None
    terrain.add(faces_of(key)[0], pos, (0, 0, 1), rot=rot)
for (dx, dy) in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
    hn = np.roll(H, (-dx, -dy), axis=(0, 1))
    if dx == 1: hn[-1, :] = H[-1, :]
    if dx == -1: hn[0, :] = H[0, :]
    if dy == 1: hn[:, -1] = H[:, -1]
    if dy == -1: hn[:, 0] = H[:, 0]
    diff = np.where(VIS, H - hn, 0)
    sel = np.nonzero(diff > 0)
    cnt = diff[sel]
    rep = np.repeat(np.arange(len(cnt)), cnt)
    start = np.repeat(np.cumsum(cnt) - cnt, cnt)
    k = hn[sel][rep] + (np.arange(rep.size) - start)
    depth = H[sel][rep] - 1 - k
    top = TOP[sel][rep]
    blk = np.where(depth == 0, top, np.where((depth <= 3) & (top <= 3), 10, 4))   # 10 = dirt
    pos = np.stack([ii[sel][rep], jj[sel][rep], k], -1)
    for b in np.unique(blk):
        key = "dirt" if b == 10 else TOP_KEYS[int(b)]
        terrain.add(faces_of(key)[1], pos[blk == b], (dx, dy, 0))
log("terrain faces:", terrain.count())


def height_at(x, y):
    i, j = int(math.floor(x)) - X0, int(math.floor(y)) - Y0
    if 0 <= i < H.shape[0] and 0 <= j < H.shape[1]:
        return int(H[i, j])
    return 0


# --- trees on the side hills and the lower mountain slopes
def oak(x, y, z):
    h = rnd.randint(4, 6)
    for k in range(h):
        put(x, y, z + k, "oak_log")
    for dz in range(h - 3, h + 1):
        r = 2 if dz < h - 1 else 1
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if abs(dx) == r and abs(dy) == r and (dz >= h or rnd.random() < 0.5):
                    continue
                if (dx, dy) != (0, 0) or dz >= h:
                    put(x + dx, y + dy, z + dz, "oak_leaves")


def spruce(x, y, z):
    h = rnd.randint(7, 11)
    for k in range(h):
        put(x, y, z + k, "spruce_log")
    r = 1
    for dz in range(h, 1, -1):
        rr = [0, 1, 1, 2, 1, 2, 3, 2, 3][min(h - dz, 8)]
        for dx in range(-rr, rr + 1):
            for dy in range(-rr, rr + 1):
                if abs(dx) + abs(dy) > rr + (1 if rr > 1 else 0):
                    continue
                if (dx, dy) != (0, 0) or dz >= h:
                    put(x + dx, y + dy, z + dz, "spruce_leaves")
    put(x, y, z + h, "spruce_leaves")


ntrees = 0
if not LITE:
    for x in range(X0 + 8, X1 - 8, 6):
        for y in range(40, 980, 6):
            tx, ty = x + rnd.randint(-2, 2), y + rnd.randint(-2, 2)
            i, j = tx - X0, ty - Y0
            if not VIS[i, j]:
                continue
            hh = H[i, j]
            if hh < 2 or hh > C["treeline"] + 8 * rnd.random() or TOP[i, j] != 0:
                continue
            dens = 0.55 + 0.45 * math.sin(tx * 0.021 + 1.3) * math.cos(ty * 0.017)
            if rnd.random() > dens * (0.9 if hh < 40 else 0.5):
                continue
            (oak if hh < 22 and rnd.random() < 0.6 else spruce)(tx, ty, hh)
            ntrees += 1
log("trees:", ntrees)


# --- the castle
def disc(cx, cy, r):
    R = int(math.ceil(r)) + 1
    for dx in range(-R, R + 1):
        for dy in range(-R, R + 1):
            if dx * dx + dy * dy <= r * r + 0.5:
                yield cx + dx, cy + dy


def round_tower(cx, cy, r, h, roof=None, windows=True):
    for (x, y) in disc(cx, cy, r):
        rim = (x - cx) ** 2 + (y - cy) ** 2 > (r - 1.2) ** 2
        for z in range(h):
            if rim or z == h - 1:
                put(x, y, z, stone())
    for (x, y) in disc(cx, cy, r + 1):            # corbelled parapet with merlons
        d2 = (x - cx) ** 2 + (y - cy) ** 2
        if d2 > (r - 0.2) ** 2:
            put(x, y, h - 1, "stone_bricks")
            if (x + y) % 2 == 0:
                put(x, y, h, stone())
    if roof:
        for k in range(roof):
            rk = (r + 0.6) * (1 - k / roof)
            for (x, y) in disc(cx, cy, max(rk, 0.3)):
                put(x, y, h + 1 + k, "deepslate_tiles")
    if windows:
        ri = int(math.floor(math.sqrt(r * r + 0.5)))   # outermost cell of the rim on each axis
        for z in range(5, h - 3, 6):
            for (ox, oy) in ((0, -ri), (ri, 0), (-ri, 0), (0, ri)):
                for dz in (0, 1):
                    put(cx + ox, cy + oy, z + dz, "window")


def wall(x0, x1, y0, y1, h):
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            for z in range(h):
                put(x, y, z, stone())
            put(x, y, h - 1, "polished_andesite" if (x in (x0, x1) or y in (y0, y1)) else stone())


def merlons_rect(x0, x1, y0, y1, z):
    for x in range(x0, x1 + 1):
        for y in (y0, y1):
            if x % 2 == 0:
                put(x, y, z, stone())
    for y in range(y0, y1 + 1):
        for x in (x0, x1):
            if y % 2 == 0:
                put(x, y, z, stone())


CY0 = int(C["castle_y"])
WX, WD, WH = 44, 56, 11
wall(-WX, WX, CY0, CY0 + 2, WH)                 # front
wall(-WX, WX, CY0 + WD - 2, CY0 + WD, WH)       # back
wall(-WX, -WX + 2, CY0, CY0 + WD, WH)           # left
wall(WX - 2, WX, CY0, CY0 + WD, WH)             # right
merlons_rect(-WX, WX, CY0, CY0 + WD, WH)
for sx in (-1, 1):
    round_tower(sx * WX, CY0, 5.5, 19, roof=11)
    round_tower(sx * WX, CY0 + WD, 5.5, 19, roof=11)
    round_tower(sx * 22, CY0, 4.0, 15, roof=8)
# gatehouse with flanking turrets and a dark-oak gate
wall(-7, 7, CY0 - 4, CY0 + 4, 15)
merlons_rect(-7, 7, CY0 - 4, CY0 + 4, 15)
for sx in (-1, 1):
    round_tower(sx * 8, CY0 - 3, 3.0, 21, roof=8)
for x in range(-2, 3):
    for y in range(CY0 - 4, CY0 + 5):
        for z in range(0, 7):
            VOX.pop((x, y, z), None)
    for z in range(0, 7):
        put(x, CY0 - 3, z, "dark_oak_planks")
for x in (-3, 3):
    for z in range(0, 8):
        put(x, CY0 - 4, z, "chiseled_stone_bricks")
for x in range(-3, 4):
    put(x, CY0 - 4, 7, "chiseled_stone_bricks")
# keep: a big hall with corner turrets and a central spire
KX, KY0, KY1, KH = 13, CY0 + 18, CY0 + 42, 26
wall(-KX, KX, KY0, KY1, KH)
merlons_rect(-KX, KX, KY0, KY1, KH)
for z in range(6, KH - 4, 7):
    for x in range(-KX + 3, KX - 2, 4):
        for dz in (0, 1, 2):
            put(x, KY0, z + dz, "window")
for sx in (-1, 1):
    for sy in (KY0, KY1):
        round_tower(sx * KX, sy, 3.5, 33, roof=10)
round_tower(0, (KY0 + KY1) // 2, 3.2, 36, roof=12)
log("castle + trees + ledge blocks:", len(VOX))


# --- faces for every voxel block next to air
SOLID_TERRAIN = H


def solid(x, y, z):
    if (x, y, z) in VOX:
        return True
    return z < height_at(x, y)


feat = mc.FaceSink()
buckets = {}
for (x, y, z), b in VOX.items():
    for d in mc.DIRS:
        if solid(x + d[0], y + d[1], z + d[2]):
            continue
        key = faces_of(b)[0 if d[2] == 1 else 2 if d[2] == -1 else 1]
        buckets.setdefault((key, d), []).append((x, y, z))
for (key, d), pos in buckets.items():
    feat.add(key, pos, d)
WORLD = collection("World")
terrain.build("Terrain", WORLD, MATS)
feat.build("Blocks", WORLD, MATS)
log("block faces:", feat.count())

# =============================================================================
# the hero
# =============================================================================
HERO_C = collection("Hero")
SKIN = os.path.join(mc.ROOT, "assets", "skin.png")
hero_mats = {
    "skin": pixel_mat("HeroSkin", image(SKIN), rough=0.72, spec=0.3, fog=False),
    "skin_over": pixel_mat("HeroSkinOverlay", image(SKIN), rough=0.72, spec=0.3, alpha=True, fog=False),
    "item": pixel_mat("HeroSword", image("item/netherite_sword.png"), rough=0.35, spec=0.6, metallic=0.4,
                      glint=0.9, glint_scale=1.0, fog=False),
}
# arms reach for the sword's grip in front of the belly
sh_r, sh_l = (-6, 0, 22), (6, 0, 22)
tgt_r = (-C["hand_x"], C["hand_y"], C["hand_z"])
tgt_l = (C["hand_x"], C["hand_y"], C["hand_z"])
ar = mc.arm_angles(sh_r, tgt_r)
al = mc.arm_angles(sh_l, tgt_l)
cam_from_hero = math.degrees(math.atan2(CX - HX, -(CY - HY)))     # yaw that faces the camera
face_dir = mc.rot_xyz(0, 0, math.radians(cam_from_hero - C["hero_yaw"])) @ np.array([0, -1, 0.0])
hero_pose = {
    "yaw": C["hero_yaw"],
    "head": (C["head_pitch"], 0, C["head_yaw"]),
    "arm_r": (ar[0], ar[1], 0), "arm_l": (al[0], al[1], 0),
    "leg_r": (0, 4, 0), "leg_l": (0, -4, 0),
}
Mh = mc.bone_matrices(dict(hero_pose, yaw=0))
hand = lambda b: mc.apply(Mh[b], np.array([[0.0, -1.0, -9.0]]))[0]   # noqa: E731
grip = 0.5 * (hand("arm_r") + hand("arm_l"))
HERO = mc.humanoid("Hero", HERO_C, hero_pose, hero_mats, item=dict(
    path="item/netherite_sword.png", bone="root", at=grip, blade=(0, 0, -1), face=face_dir, grip="grip"))
HERO.location = (HX, HY, LH)
HERO.pass_index = 1
log(f"hero: arms r{ar[0]:.0f}/{ar[1]:.0f} l{al[0]:.0f}/{al[1]:.0f}, grip {grip.round(1)}, faces camera at {cam_from_hero:.0f}")

# =============================================================================
# the two armies (instanced): diamond on the left, enchanted purple leather on the right
# =============================================================================
VAR_C = collection("Variants")
SKINS = ["steve", "alex", "noor", "kai", "efe", "sunny"]
skin_mats = {s: pixel_mat(f"Skin_{s}", image(f"entity/player/wide/{s}.png"), rough=0.75) for s in SKINS}
PURPLE = dye_lin("purple")
ARMIES = {
    "Cyan": dict(
        outer=pixel_mat("DiamondOuter", image("entity/equipment/humanoid/diamond.png"), alpha=True,
                        rough=0.28, spec=0.75, coat=0.35),
        inner=pixel_mat("DiamondInner", image("entity/equipment/humanoid_leggings/diamond.png"), alpha=True,
                        rough=0.28, spec=0.75, coat=0.35),
        sword=pixel_mat("DiamondSword", image("item/diamond_sword.png"), rough=0.3, spec=0.7),
        sword_path="item/diamond_sword.png"),
    "Purple": dict(
        outer=pixel_mat("PurpleLeatherOuter", image("entity/equipment/humanoid/leather.png"), tint=PURPLE,
                        overlay=image("entity/equipment/humanoid/leather_overlay.png"), alpha=True, rough=0.65,
                        glint=0.9, glint_tex="misc/enchanted_glint_armor.png", glint_scale=0.6),
        inner=pixel_mat("PurpleLeatherInner", image("entity/equipment/humanoid_leggings/leather.png"),
                        tint=PURPLE, overlay=image("entity/equipment/humanoid_leggings/leather_overlay.png"),
                        alpha=True, rough=0.65, glint=0.9, glint_tex="misc/enchanted_glint_armor.png",
                        glint_scale=0.6),
        sword=pixel_mat("NetheriteSword", image("item/netherite_sword.png"), rough=0.35, spec=0.6, metallic=0.4),
        sword_path="item/netherite_sword.png"),
}
POSES = [
    dict(arm_r=(-24, 6, 0), arm_l=(-8, -5, 0)),                                  # ready
    dict(arm_r=(-158, 10, 0), arm_l=(-10, -6, 0), head=(-10, 0, 0)),             # sword raised
    dict(arm_r=(-84, -4, 0), arm_l=(-14, -6, 0)),                                # pointing the blade
    dict(arm_r=(-148, 18, 0), arm_l=(-146, -18, 0), head=(-12, 0, 0)),           # cheering
    dict(arm_r=(-30, 4, 0), arm_l=(22, -4, 0), leg_r=(20, 0, 0), leg_l=(-18, 0, 0)),   # marching
    dict(arm_r=(-50, -10, 0), arm_l=(-36, 12, 0)),                               # on guard
]
NVAR = {}
SUBC = {army: collection(f"Var{army}", parent=VAR_C) for army in ARMIES}
for army, A in ARMIES.items():
    n = 0
    for pi, P in enumerate(POSES):
        for si, s in enumerate(SKINS[:3] if army == "Cyan" else SKINS[3:]):
            pose = dict(P)
            hy = rnd.uniform(-18, 18)
            hp = pose.get("head", (0, 0, 0))
            pose["head"] = (hp[0] + rnd.uniform(-6, 6), 0, hy)
            ob = mc.humanoid(f"{army}_{n:02d}", SUBC[army], pose,
                             {"skin": skin_mats[s], "armor_outer": A["outer"], "armor_inner": A["inner"],
                              "item": A["sword"]},
                             skin_overlay=False,
                             item=dict(path=A["sword_path"], bone="arm_r", at=(0, -1, -9),
                                       blade=(0, -0.85, 0.53), face=(-1, 0, 0)))
            n += 1
    NVAR[army] = n
SC.view_layers[0].layer_collection.children["Variants"].exclude = True


def instancer(name, coll):
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    ci = N.new("GeometryNodeCollectionInfo")
    ci.transform_space = "ORIGINAL"
    ci.inputs["Collection"].default_value = coll
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    iop = N.new("GeometryNodeInstanceOnPoints")
    iop.inputs["Pick Instance"].default_value = True
    av = N.new("GeometryNodeInputNamedAttribute"); av.data_type = "INT"; av.inputs["Name"].default_value = "variant"
    ay = N.new("GeometryNodeInputNamedAttribute"); ay.data_type = "FLOAT"; ay.inputs["Name"].default_value = "yaw"
    cx = N.new("ShaderNodeCombineXYZ")
    L.new(gi.outputs[0], iop.inputs["Points"])
    L.new(ci.outputs["Instances"], iop.inputs["Instance"])
    L.new(av.outputs["Attribute"], iop.inputs["Instance Index"])
    L.new(ay.outputs["Attribute"], cx.inputs["Z"])
    L.new(cx.outputs[0], iop.inputs["Rotation"])
    L.new(iop.outputs["Instances"], go.inputs[0])
    return ng


ARMY_C = collection("Armies")
sp = C["spacing"] * (2.0 if LITE else 1.0)
total = 0
for army, side in (("Cyan", -1), ("Purple", 1)):
    P, V, Yw = [], [], []
    for y in np.arange(C["army_y0"], C["army_y1"], sp):
        lo, hi = (flat_left(y) + 4, -C["army_gap"]) if side < 0 else (C["army_gap"], flat_right(y) - 4)
        for x in np.arange(lo, hi, sp):
            if rnd.random() < 0.03:
                continue
            px = x + rnd.uniform(-0.22, 0.22) * sp
            py = y + rnd.uniform(-0.22, 0.22) * sp
            if any((math.floor(px) + i, math.floor(py) + j) in FOOT for i in (-1, 0, 1) for j in (-1, 0, 1)):
                continue
            P.append((px, py, 0.0))
            V.append(rnd.randrange(NVAR[army]))
            base = -side * 58.0
            Yw.append(math.radians(base + rnd.gauss(0, 14)))
    me = bpy.data.meshes.new(f"Army{army}Pts")
    me.vertices.add(len(P))
    me.vertices.foreach_set("co", np.array(P, np.float32).ravel())
    a = me.attributes.new("variant", "INT", "POINT"); a.data.foreach_set("value", np.array(V, np.int32))
    a = me.attributes.new("yaw", "FLOAT", "POINT"); a.data.foreach_set("value", np.array(Yw, np.float32))
    ob = bpy.data.objects.new(f"Army{army}", me)
    ARMY_C.objects.link(ob)
    mod = ob.modifiers.new("Instances", "NODES")
    mod.node_group = instancer(f"Instance{army}", SUBC[army])
    total += len(P)
    log(f"army {army}: {len(P)} soldiers")

# =============================================================================
# banners: real banner patterns, composed from the game's masks
# =============================================================================


def banner_texture(name, layers):
    """layers: [(pattern, dye)], the first one normally ('base', colour)."""
    out = mc.read_rgba("entity/banner/banner_base.png").astype(float) / 255.0
    for pat, dye in layers:
        m = mc.read_rgba(f"entity/banner/{pat}.png").astype(float) / 255.0
        col = np.array(mc.srgb(mc.DYE[dye]))
        a = m[..., 3:4]
        rgb = m[..., :3] * col
        out[..., :3] = out[..., :3] * (1 - a) + rgb * a
    return image(mc.write_png((out * 255).round(), f"banner_{name}.png"))


def banner_mesh(name, mat_flag, mat_post, posts=2):
    V, T, I = [], [], []
    z0 = 16 * posts                                   # standing on dark-oak fence posts
    for (box, uvr, tw, th, mi) in [
        ((-1, 1, -1, 1, z0, z0 + 44), (44, 0, 2, 42, 2), 64, 64, 0),
        ((-10, 10, -1, 1, z0 + 42, z0 + 44), (0, 42, 20, 2, 2), 64, 64, 0),
        ((-10, 10, -2.6, -1.6, z0 + 2, z0 + 42), (0, 0, 20, 40, 1), 64, 64, 0),
    ]:
        v, t = mc.box_quads(box, uvr, tw, th)
        V.append(v); T.append(t); I.append(np.full(6, mi))
    if posts:  # a dark-oak fence post: 4 x 4 px, planks texture repeating every block
        x0, x1, y0, y1 = -2, 2, -2, 2
        for q in ([(x0, y0, 0), (x1, y0, 0), (x1, y0, z0), (x0, y0, z0)],
                  [(x1, y0, 0), (x1, y1, 0), (x1, y1, z0), (x1, y0, z0)],
                  [(x1, y1, 0), (x0, y1, 0), (x0, y1, z0), (x1, y1, z0)],
                  [(x0, y1, 0), (x0, y0, 0), (x0, y0, z0), (x0, y1, z0)]):
            V.append(np.array(q, float))
            T.append(np.array([(6 / 16, 0), (10 / 16, 0), (10 / 16, z0 / 16), (6 / 16, z0 / 16)]))
            I.append(np.full(1, 1))
    return mc.mesh_from_quads(name, np.concatenate(V) * BPX, np.concatenate(T), None,
                              np.concatenate(I), [mat_flag, mat_post])


post_mat = pixel_mat("FencePost", image("block/dark_oak_planks.png"), ext="REPEAT")
BANNERS = {
    "Cyan": banner_texture("cyan", [("base", "cyan"), ("rhombus", "light_blue"), ("flower", "white"),
                                    ("border", "light_blue")]),
    "Purple": banner_texture("purple", [("base", "purple"), ("skull", "white"), ("border", "black")]),
}
BAN_C = collection("Banners")
for army, side in (("Cyan", -1), ("Purple", 1)):
    fm = pixel_mat(f"Banner{army}", BANNERS[army], rough=0.85, sheen=0.3)
    me = banner_mesh(f"Banner{army}", fm, post_mat).data
    spots = []
    for y in np.arange(30, 230, 21):
        lo, hi = (flat_left(y) + 10, -9) if side < 0 else (9, flat_right(y) - 10)
        for x in np.arange(lo, hi, 17):
            if rnd.random() < 0.8:
                spots.append((x + rnd.uniform(-4, 4), y + rnd.uniform(-5, 5)))
    for k, (x, y) in enumerate(spots):
        ob = bpy.data.objects.new(f"Banner{army}_{k:03d}", me)
        ob.location = (x, y, 0)
        ob.rotation_euler = (0, 0, math.radians(-side * 20 + rnd.uniform(-15, 15)))
        ob.scale = (C["banner_scale"],) * 3                  # oversized war standards above the crowd
        BAN_C.objects.link(ob)
log("banners placed")

# =============================================================================
# camera and lights
# =============================================================================
cam_data = bpy.data.cameras.new("Cam")
cam_data.lens = C["lens"]
cam_data.sensor_width = 36
cam_data.clip_start = 0.05
cam_data.clip_end = 6000
CAM = bpy.data.objects.new("Cam", cam_data)
SC.collection.objects.link(CAM)
CAM.location = (CX, CY, LH + C["cam_h"])
CAM.rotation_euler = (math.radians(90 + C["cam_pitch"]), 0, math.radians(-C["cam_heading"]))
SC.camera = CAM
chest = Vector((HX, HY, LH + 1.3))
cam_data.dof.use_dof = C["fstop"] > 0
cam_data.dof.focus_distance = (chest - CAM.location).length
cam_data.dof.aperture_fstop = max(C["fstop"], 0.5)
cam_data.dof.aperture_blades = 7

LIGHTS = collection("Lights")


def lamp(name, kind, power, color, loc=None, aim=None, direction=None, size=1.0):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = power
    ld.color = color
    if kind == "SUN":
        ld.angle = math.radians(1.2)
    elif kind == "AREA":
        ld.size = size
    ob = bpy.data.objects.new(name, ld)
    LIGHTS.objects.link(ob)
    ob.rotation_mode = "QUATERNION"
    if direction is not None:
        ob.rotation_quaternion = Vector(direction).to_track_quat("Z", "Y")
    if loc is not None:
        ob.location = loc
        if aim is not None:
            ob.rotation_quaternion = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y")
    return ob


SUN = lamp("Sun", "SUN", C["sun_power"], (1.0, 0.56, 0.30), direction=dir_from(C["sun_az"], C["sun_el"]))
head = Vector((HX, HY, LH + 1.65))
KEY = lamp("HeroKey", "AREA", C["key_power"], (1.0, 0.88, 0.76),
           loc=(HX - 2.2, HY - 3.0, LH + 2.6), aim=head, size=1.6)
RIM = lamp("HeroRim", "AREA", C["rim_power"], (1.0, 0.55, 0.26),
           loc=(HX + 1.6, HY + 3.4, LH + 2.6), aim=head + Vector((0, 0, -0.4)), size=1.2)
RIM2 = lamp("HeroRimL", "AREA", C["rim_power"] * 0.7, (1.0, 0.50, 0.24),
            loc=(HX - 2.6, HY + 2.6, LH + 2.3), aim=head + Vector((0, 0, -0.5)), size=1.0)
for l in (KEY, RIM, RIM2):
    l.light_linking.receiver_collection = HERO_C
if C["fill_power"] > 0:
    lamp("Fill", "SUN", C["fill_power"], (0.75, 0.8, 1.0), direction=dir_from(185, 25))
log("camera + lights")

# =============================================================================
# render settings
# =============================================================================
r = SC.render
r.engine = "CYCLES"
r.resolution_x, r.resolution_y = int(C["res_x"]), int(C["res_y"])
r.resolution_percentage = 100
r.film_transparent = False
c = SC.cycles
c.device = "CPU"
c.samples = int(C["samples"])
c.use_adaptive_sampling = True
c.adaptive_threshold = 0.015
c.use_denoising = True
c.denoiser = "OPENIMAGEDENOISE"
c.max_bounces = 8
c.diffuse_bounces = 3
c.glossy_bounces = 3
c.transmission_bounces = 2
c.transparent_max_bounces = 32
c.volume_bounces = 0
c.caustics_reflective = False
c.caustics_refractive = False
c.blur_glossy = 1.0
c.sample_clamp_indirect = 10.0
c.filter_width = 1.2
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGB"
r.image_settings.color_depth = "16"
r.image_settings.compression = 15
SC.view_settings.view_transform = "AgX"
SC.view_settings.exposure = C["exposure"]
for look in ("AgX - Medium High Contrast", "AgX - Punchy"):
    try:
        SC.view_settings.look = look
        break
    except TypeError:
        pass
try:
    comp = bpy.data.node_groups.new("Bloom", "CompositorNodeTree")
    comp.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = comp.nodes.new("CompositorNodeRLayers")
    gl = comp.nodes.new("CompositorNodeGlare")
    out = comp.nodes.new("NodeGroupOutput")
    for name, val in (("Type", "Bloom"), ("Quality", "High")):
        if name in gl.inputs:
            gl.inputs[name].default_value = val
    for name, val in (("Threshold", 1.2), ("Strength", 0.3), ("Size", 0.7)):
        if name in gl.inputs:
            gl.inputs[name].default_value = val
    comp.links.new(rl.outputs["Image"], gl.inputs["Image"])
    last = gl.outputs["Image"]
    if C["beams"] > 0:      # light shafts from the sun behind the castle (only the sky's hot core casts them)
        sb = comp.nodes.new("CompositorNodeGlare")
        sb.inputs["Type"].default_value = "Sun Beams"
        sb.inputs["Quality"].default_value = "High"
        sb.inputs["Threshold"].default_value = C["beam_thr"]
        sb.inputs["Strength"].default_value = C["beams"]
        sb.inputs["Size"].default_value = C["beam_len"]
        sb.inputs["Sun Position"].default_value = (C["beam_x"], C["beam_y"])
        comp.links.new(last, sb.inputs["Image"])
        last = sb.outputs["Image"]
    comp.links.new(last, out.inputs[0])
    SC.compositing_node_group = comp
    r.use_compositing = True
except Exception as e:
    log("compositor skipped:", e)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT, compress=True)
log(f"saved {OUT}  ({total} soldiers)")

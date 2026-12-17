"""Build the whole shot as a .blend: voxel world (snowy plains -> ice spikes ->
snowy slopes -> grove), the player character from assets/skin.png, sky, sun and
moon, snowfall, kicked-up snow, and every keyframe.

    blender -b --factory-startup --python scripts/build_scene.py -- out/snow_run.blend

Needs assets/mc/ (run scripts/fetch_mc_assets.py once).
"""
import json
import math
import os
import random
import sys
import time

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, ".."))
MC = os.path.join(ROOT, "assets", "mc")
SKIN = os.path.join(ROOT, "assets", "skin.png")
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(ARGS[0]) if ARGS else os.path.join(ROOT, "out", "snow_run.blend")

T0 = time.time()
NF = T.FRAMES + 1                    # keys on frames 1..FRAMES+1 (the extra one feeds motion blur)
TIMES = np.arange(NF) / T.FPS        # time of frame f is (f-1)/FPS
TRACK = T.Track()


def log(*a):
    print(f"[build {time.time() - T0:6.1f}s]", *a, flush=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
SC = bpy.context.scene


# =============================================================================
# animation helpers (dense per-frame keys, linear in between)
# =============================================================================
def channel(idb, path, index, vals):
    ad = idb.animation_data or idb.animation_data_create()
    if ad.action is None:
        ad.action = bpy.data.actions.new(f"{idb.name}_act")
    if ad.action_slot is None:
        ad.action_slot = ad.action.slots.new(id_type=idb.id_type, name=idb.name)
    cb = anim_utils.action_ensure_channelbag_for_slot(ad.action, ad.action_slot)
    fc = cb.fcurves.find(path, index=index) or cb.fcurves.new(path, index=index)
    vals = np.asarray(vals, dtype=np.float64)
    n = len(vals)
    co = np.empty(2 * n)
    co[0::2] = np.arange(1, n + 1)
    co[1::2] = vals
    fc.keyframe_points.add(n)
    fc.keyframe_points.foreach_set("co", co)
    fc.keyframe_points.foreach_set("interpolation", np.ones(n, dtype=np.int32))  # LINEAR
    fc.update()


def channels(idb, path, arr):
    arr = np.asarray(arr)
    for k in range(arr.shape[1]):
        channel(idb, path, k, arr[:, k])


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
# materials
# =============================================================================
IMG = {}


def image(name):
    if name not in IMG:
        path = os.path.join(MC, name + ".png") if not os.path.isabs(name) else name
        im = bpy.data.images.load(path, check_existing=True)
        im.alpha_mode = "STRAIGHT"
        IMG[name] = im
    return IMG[name]


def fog_group():
    """Aerial perspective: distant geometry fades toward a keyed fog colour."""
    ng = bpy.data.node_groups.new("AerialFog", "ShaderNodeTree")
    ng.interface.new_socket("Shader", in_out="INPUT", socket_type="NodeSocketShader")
    ng.interface.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    cam = N.new("ShaderNodeCameraData")
    lp = N.new("ShaderNodeLightPath")
    dens = N.new("ShaderNodeValue"); dens.name = "Density"; dens.outputs[0].default_value = 1 / 700
    col = N.new("ShaderNodeRGB"); col.name = "FogColor"; col.outputs[0].default_value = (0.7, 0.8, 0.95, 1)
    sub = N.new("ShaderNodeMath"); sub.operation = "SUBTRACT"; sub.inputs[1].default_value = 12.0
    mx = N.new("ShaderNodeMath"); mx.operation = "MAXIMUM"; mx.inputs[1].default_value = 0.0
    mul = N.new("ShaderNodeMath"); mul.operation = "MULTIPLY"
    neg = N.new("ShaderNodeMath"); neg.operation = "MULTIPLY"; neg.inputs[1].default_value = -1.0
    ex = N.new("ShaderNodeMath"); ex.operation = "EXPONENT"
    one = N.new("ShaderNodeMath"); one.operation = "SUBTRACT"; one.inputs[0].default_value = 0.92
    one.use_clamp = True
    cr = N.new("ShaderNodeMath"); cr.operation = "MULTIPLY"
    em = N.new("ShaderNodeEmission")
    mix = N.new("ShaderNodeMixShader")
    L.new(cam.outputs["View Distance"], sub.inputs[0])
    L.new(sub.outputs[0], mx.inputs[0])
    L.new(mx.outputs[0], mul.inputs[0]); L.new(dens.outputs[0], mul.inputs[1])
    L.new(mul.outputs[0], neg.inputs[0]); L.new(neg.outputs[0], ex.inputs[0])
    L.new(ex.outputs[0], one.inputs[1])                      # 0.92 - exp(-d*k)  (max 92% fog)
    L.new(one.outputs[0], cr.inputs[0]); L.new(lp.outputs["Is Camera Ray"], cr.inputs[1])
    L.new(col.outputs[0], em.inputs["Color"])
    L.new(cr.outputs[0], mix.inputs[0])
    L.new(gi.outputs[0], mix.inputs[1]); L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], go.inputs[0])
    return ng


FOG = fog_group()


def new_mat(name, emissive=False):
    m = bpy.data.materials.new(name)
    # the fog term is an emission closure; keep it out of light sampling (only camera rays see it)
    m.cycles.emission_sampling = "AUTO" if emissive else "NONE"
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return m, nt.nodes, nt.links


def block_mat(name, tex, rough=0.85, spec=0.35, tint=None, alpha=False, translucent=0.0,
              bump=0.0, ior=1.45, fog=True, coat=0.0):
    m, N, L = new_mat(name)
    tx = N.new("ShaderNodeTexImage"); tx.image = image(tex)
    tx.interpolation = "Closest"; tx.extension = "EXTEND"
    b = N.new("ShaderNodeBsdfPrincipled")
    col = tx.outputs["Color"]
    if tint:
        mt = N.new("ShaderNodeMix"); mt.data_type = "RGBA"; mt.blend_type = "MULTIPLY"
        mt.inputs["Factor"].default_value = 1.0
        mt.inputs["B"].default_value = (*tint, 1)
        L.new(col, mt.inputs["A"]); col = mt.outputs["Result"]
    L.new(col, b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    b.inputs["Specular IOR Level"].default_value = spec
    b.inputs["IOR"].default_value = ior
    if coat:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = 0.05
    if alpha:
        L.new(tx.outputs["Alpha"], b.inputs["Alpha"])
    if bump:
        bw = N.new("ShaderNodeRGBToBW"); bp = N.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump; bp.inputs["Distance"].default_value = 0.02
        L.new(tx.outputs["Color"], bw.inputs[0]); L.new(bw.outputs[0], bp.inputs["Height"])
        L.new(bp.outputs["Normal"], b.inputs["Normal"])
    sh = b.outputs[0]
    if translucent:
        tr = N.new("ShaderNodeBsdfTranslucent"); L.new(col, tr.inputs["Color"])
        mx = N.new("ShaderNodeMixShader"); mx.inputs[0].default_value = translucent
        L.new(sh, mx.inputs[1]); L.new(tr.outputs[0], mx.inputs[2])
        if alpha:  # keep the cut-out holes transparent for the translucent part too
            tp = N.new("ShaderNodeBsdfTransparent"); m2 = N.new("ShaderNodeMixShader")
            L.new(tx.outputs["Alpha"], m2.inputs[0]); L.new(tp.outputs[0], m2.inputs[1]); L.new(mx.outputs[0], m2.inputs[2])
            sh = m2.outputs[0]
        else:
            sh = mx.outputs[0]
    if fog:
        g = N.new("ShaderNodeGroup"); g.node_tree = FOG
        L.new(sh, g.inputs[0]); sh = g.outputs[0]
    o = N.new("ShaderNodeOutputMaterial"); L.new(sh, o.inputs["Surface"])
    return m


def ice_mat(name="ice", see_through=0.8):
    """Pond ice: the vanilla ice texture over dark water (its alpha, scaled, says how much of the
    ice colour covers the water), with a clear glossy coat so it mirrors the sky, the spikes and him."""
    m, N, L = new_mat(name)
    tx = N.new("ShaderNodeTexImage"); tx.image = image("ice")
    tx.interpolation = "Closest"; tx.extension = "EXTEND"
    water = N.new("ShaderNodeRGB"); water.name = "Water"; water.outputs[0].default_value = (0.025, 0.07, 0.13, 1)
    fac = N.new("ShaderNodeMath"); fac.operation = "MULTIPLY"; fac.inputs[1].default_value = see_through
    L.new(tx.outputs["Alpha"], fac.inputs[0])
    mx = N.new("ShaderNodeMix"); mx.data_type = "RGBA"
    L.new(fac.outputs[0], mx.inputs["Factor"])
    L.new(water.outputs[0], mx.inputs["A"]); L.new(tx.outputs["Color"], mx.inputs["B"])
    b = N.new("ShaderNodeBsdfPrincipled")
    L.new(mx.outputs["Result"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.35
    b.inputs["Specular IOR Level"].default_value = 0.5
    b.inputs["IOR"].default_value = 1.31
    b.inputs["Coat Weight"].default_value = 1.0
    b.inputs["Coat Roughness"].default_value = 0.035
    b.inputs["Coat IOR"].default_value = 1.31
    g = N.new("ShaderNodeGroup"); g.node_tree = FOG
    L.new(b.outputs[0], g.inputs[0])
    o = N.new("ShaderNodeOutputMaterial"); L.new(g.outputs[0], o.inputs["Surface"])
    return m


LEAF_TINT = (0x61 / 255, 0x99 / 255, 0x61 / 255)   # vanilla spruce foliage colour
MATS = {
    "ice": ice_mat(),
    # snow pressed down in a footprint: a touch greyer and bluer than fresh snow
    "snow_pressed": block_mat("snow_pressed", "snow", rough=0.6, spec=0.4, tint=(0.66, 0.75, 0.90)),
    "snow": block_mat("snow", "snow", rough=0.55, spec=0.45),
    "grass_block_snow": block_mat("grass_block_snow", "grass_block_snow", rough=0.9),
    "dirt": block_mat("dirt", "dirt", rough=0.95, spec=0.2),
    "stone": block_mat("stone", "stone", rough=0.8),
    "powder_snow": block_mat("powder_snow", "powder_snow", rough=0.7, spec=0.35),
    "packed_ice": block_mat("packed_ice", "packed_ice", rough=0.12, spec=0.6, ior=1.31, coat=0.3),
    "blue_ice": block_mat("blue_ice", "blue_ice", rough=0.06, spec=0.7, ior=1.31, coat=0.5),
    "spruce_log": block_mat("spruce_log", "spruce_log", rough=0.9),
    "spruce_log_top": block_mat("spruce_log_top", "spruce_log_top", rough=0.9),
    "spruce_leaves": block_mat("spruce_leaves", "spruce_leaves", rough=0.75, tint=LEAF_TINT, alpha=True,
                               translucent=0.22),
    "coarse_dirt": block_mat("coarse_dirt", "coarse_dirt", rough=0.95, spec=0.2),
    "gravel": block_mat("gravel", "gravel", rough=0.9, spec=0.25),
}

# block id -> (top, side, bottom) textures
SNOW, GRASS_SNOW, DIRT, STONE, POWDER, PACKED_ICE, BLUE_ICE, LOG, LEAVES, SNOW_LAYER, COARSE, GRAVEL, ICE, LOG_Y = range(14)
FACES = {
    LOG_Y: ("spruce_log", "spruce_log", "spruce_log"),   # a log lying along y (faces chosen in the face loop)
    ICE: ("ice", "ice", "ice"),
    SNOW: ("snow", "snow", "snow"),
    GRASS_SNOW: ("snow", "grass_block_snow", "dirt"),
    DIRT: ("dirt", "dirt", "dirt"),
    STONE: ("stone", "stone", "stone"),
    POWDER: ("powder_snow", "powder_snow", "powder_snow"),
    PACKED_ICE: ("packed_ice", "packed_ice", "packed_ice"),
    BLUE_ICE: ("blue_ice", "blue_ice", "blue_ice"),
    LOG: ("spruce_log_top", "spruce_log", "spruce_log_top"),
    LEAVES: ("spruce_leaves", "spruce_leaves", "spruce_leaves"),
    SNOW_LAYER: ("snow", "snow", "snow"),
    COARSE: ("coarse_dirt", "coarse_dirt", "coarse_dirt"),
    GRAVEL: ("gravel", "gravel", "gravel"),
}
TRANSPARENT = {LEAVES, SNOW_LAYER}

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
QUAD_UV_ROT = np.array([(0, 1), (0, 0), (1, 0), (1, 1)], float)


class FaceSink:
    """Collects quads per texture and turns them into one mesh object each."""

    def __init__(self):
        self.verts = {}
        self.uvs = {}

    def add(self, tex, pos, d, zscale=1.0, rot=False):
        """pos: (N,3) cell origins; d: direction tuple; zscale<1 makes thin slabs (snow layers);
        rot turns the texture a quarter turn (bark of a log lying on its side)."""
        pos = np.asarray(pos, float).reshape(-1, 3)
        if len(pos) == 0:
            return
        q = DIRS[d].copy()
        uv = np.repeat((QUAD_UV_ROT if rot else QUAD_UV)[None], len(pos), 0)
        if zscale != 1.0:
            q[:, 2] *= zscale
            if d[2] == 0:
                uv = uv.copy(); uv[:, :, 1] *= zscale
        v = pos[:, None, :] + q[None]
        self.verts.setdefault(tex, []).append(v.reshape(-1, 3))
        self.uvs.setdefault(tex, []).append(uv.reshape(-1, 2))

    def build(self, prefix, coll, mats):
        objs = []
        for tex, vl in self.verts.items():
            v = np.concatenate(vl).astype(np.float32)
            uv = np.concatenate(self.uvs[tex]).astype(np.float32)
            ob = mesh_from_quads(f"{prefix}_{tex}", v, uv, coll)
            ob.data.materials.append(mats[tex])
            objs.append(ob)
        return objs


def mesh_from_quads(name, v, uv, coll):
    me = bpy.data.meshes.new(name)
    n = len(v)
    me.vertices.add(n)
    me.vertices.foreach_set("co", v.ravel())
    me.loops.add(n)
    me.loops.foreach_set("vertex_index", np.arange(n, dtype=np.int32))
    me.polygons.add(n // 4)
    me.polygons.foreach_set("loop_start", np.arange(0, n, 4, dtype=np.int32))
    me.update(calc_edges=True)
    layer = me.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", uv.ravel())
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def collection(name):
    c = bpy.data.collections.new(name)
    SC.collection.children.link(c)
    return c


# =============================================================================
# world layout
# =============================================================================
XMIN, XMAX, YMIN, YMAX = -160, 260, -16, 320
X_END = TRACK.x_at(T.DURATION)
B_ICE = TRACK.x_at(T.T_ICE) + T.CAM_LEAD
B_SLOPE = TRACK.x_at(T.T_SLOPE) + T.CAM_LEAD
B_GROVE = TRACK.x_at(T.T_GROVE) + T.CAM_LEAD
log(f"biome borders x: ice {B_ICE:.1f}  slope {B_SLOPE:.1f}  grove {B_GROVE:.1f}  stop {X_END:.1f}")

I = np.arange(XMIN, XMAX)
J = np.arange(YMIN, YMAX)
GX, GY = np.meshgrid(I + 0.5, J + 0.5, indexing="ij")

jit = 4.0 * Perlin(5)(GY / 13.0, 3.7)
bx = GX + jit
s1, s2, s3 = (sstep(b - 3, b + 3, bx) for b in (B_ICE, B_SLOPE, B_GROVE))
W = np.stack([1 - s1, s1 * (1 - s2), s2 * (1 - s3), s3])          # plains, ice, slopes, grove

behind = sstep(4.5, 13.0, GY)
fade = 1 - sstep(95, 120, GY)
# snowy plains: flat with soft swells and a few low hills further back
h_pl = behind * np.clip(0.3 + 1.2 * fbm(GX / 30, GY / 30, 10) + np.clip(GY - 34, 0, None) * 0.06, 0, None)
# ice spikes: flat snow field
h_ic = behind * np.clip(0.2 + 0.7 * fbm(GX / 22, GY / 22, 20), 0, None)
# snowy slopes: the path runs along a ridge; the land falls away into a valley and climbs
# again into wide snowy slopes, so the sunset sky stays open above them
edge = 3.6 + 1.4 * Perlin(31)(GX / 9, 0.3)
down = np.clip((GY - edge) * 1.25, 0, None)
valley = np.minimum(down, 22 + 2.0 * fbm(GX / 14, GY / 14, 32))
mounds = 2.4 * np.clip(fbm(GX / 6, GY / 6, 35), 0, None) * (1 - sstep(3.5, 9, GY)) * sstep(1.5, 3.5, GY)
h_sl = -valley + mounds
# beyond the valley the slopes climb to a ridge: a skyline of peaks and saddles that falls away
# again behind its crest, rises gently out of the ice-spike field and sinks into the grove.
# Low benches like vanilla snowy slopes, so from below it reads as a white staircase.
crest = 5.0 + 23.0 * ridged(GX / 19, 0.37, 37) ** 1.6                 # peak height above the path
ramp = -22.0 + np.clip(GY - 58, 0, None) * 0.62 * (0.55 + 0.9 * ridged(GX / 38, GY / 55, 33))
w_ridge = sstep(B_SLOPE - 24, B_SLOPE + 6, bx) * (1 - sstep(B_GROVE - 6, B_GROVE + 24, bx))
smooth = np.minimum(ramp, crest) - 0.8 * np.clip(ramp - crest, 0, None)
ridge_slope = np.hypot(*np.gradient(np.where(smooth > 0, smooth * w_ridge, smooth)))
bench = 2.4 + 1.0 * fbm(GX / 40, GY / 40, 36)
u = np.clip(smooth + 22.0, 0, None) / bench
ridge = -22.0 + bench * (np.floor(u) + sstep(0.55, 1.0, u - np.floor(u)))
ridge = np.where(ridge > 0, ridge * w_ridge, ridge)
# grove: rolling forest floor rising gently
h_gr = behind * np.minimum(0.8 + 2.4 * fbm(GX / 16, GY / 16, 40) + np.clip(GY - 16, 0, None) * 0.2, 14)
h_near = W[0] * h_pl * fade + W[1] * h_ic * fade + W[2] * h_sl + W[3] * h_gr * fade
on_ridge = ridge > h_near + 0.5
h_near = np.maximum(h_near, ridge)
# far mountains; lower on the left, where the sun goes down behind them
mount = (sstep(100, 165, GY) * (4 + 24 * ridged(GX / 85, GY / 85, 50)) + sstep(170, 300, GY) * 8) \
    * (0.5 + 0.5 * sstep(0, 70, GX))
far = (mount >= h_near) & (GY > 100)
H = np.round(np.where(far, mount, h_near)).astype(int)
H[:, J + 0.5 < 2.5] = 0                                            # path + foreground stay flat

biome = np.argmax(W + 0.18 * Perlin(7)(GX / 3.1, GY / 3.1)[None], axis=0)
pad = np.pad(H, 1, mode="edge")
steep = np.max(np.abs(np.stack([pad[2:, 1:-1], pad[:-2, 1:-1], pad[1:-1, 2:], pad[1:-1, :-2]]) - H[None]), axis=0)
n_small = Perlin(8)(GX / 4.3, GY / 4.3)
n_patch = fbm(GX / 9, GY / 9, 9, 3)

TOP = np.full(H.shape, GRASS_SNOW)
TOP[biome == 1] = SNOW
TOP[biome == 2] = SNOW
TOP[(biome == 2) & (n_patch > 0.2)] = POWDER
# rock shows through in a few coherent outcrops where the ridge is steepest, not as scattered blocks
rock = fbm(GX / 13, GY / 13, 38)
TOP[on_ridge & (H > 3) & (ridge_slope > 0.62) & (rock > 0.05)] = STONE
TOP[(biome == 2) & ~on_ridge & (steep >= 3) & (rock > 0.15)] = STONE
TOP[(biome == 3) & (n_patch > 0.15)] = SNOW
TOP[(biome == 3) & (n_patch > 0.45)] = POWDER
TOP[far] = np.where(steep[far] >= 3, STONE, SNOW)
SUB = np.full(H.shape, DIRT)
SUB[(biome == 2) | far] = SNOW

# the campfire he runs to: one block in front of his path, just ahead of where he stops;
# the snow has melted only under it (the warm light on the snow around it does the rest)
FIRE_C = T.fire_centre(TRACK)
FIRE_CELL = (int(math.floor(FIRE_C[0])), int(math.floor(FIRE_C[1])))
TOP[FIRE_CELL[0] - XMIN, FIRE_CELL[1] - YMIN] = COARSE

# he never steps into powder snow (in the game he would sink and freeze): his own row is plain snow
TOP[:, 0 - YMIN][TOP[:, 0 - YMIN] == POWDER] = SNOW

# the frozen pond he glides over (ice spikes): flush ice blocks across the path. On his row it
# starts where his last running step lands on it and ends where he runs on again.
POND_X0 = int(round(TRACK.x_at(T.GLIDE[0] - 0.20)))
POND_X1 = int(round(TRACK.x_at(T.GLIDE[1] + 0.07)))
POND_C = (0.5 * (POND_X0 + POND_X1), 1.0)
POND_RX = 0.5 * (POND_X1 - POND_X0) + 0.22
d_pond = ((GX - POND_C[0]) / POND_RX) ** 2 + ((GY - POND_C[1]) / 4.0) ** 2 \
    + 0.35 * Perlin(61)(GX / 2.7, GY / 2.7) * sstep(1.5, 2.5, np.abs(GY - 0.5))   # ragged shore, not on his row
POND = (d_pond < 1.0) & (H == 0) & (TOP != COARSE)
TOP[POND] = ICE
_row = np.nonzero(POND[:, 0 - YMIN])[0] + XMIN
log(f"frozen pond: {POND.sum()} blocks; on the path x {_row.min()}..{_row.max() + 1} (glide {T.GLIDE})")


def block_at_depth(top, sub, d):
    """Block type d blocks below the surface block (vectorised)."""
    out = np.where(d == 0, top, np.where(d <= 2, sub, STONE))
    out = np.where((d >= 1) & (sub == SNOW) & (d <= 2) & (top == STONE), STONE, out)
    return out


def tex_for(block, face):  # face 0 top, 1 side, 2 bottom
    return FACES[int(block)][face]


log(f"heightmap {H.shape} max {H.max()}")
terrain = FaceSink()

# top faces
ii, jj = np.meshgrid(I, J, indexing="ij")
for bt in np.unique(TOP):
    m = TOP == bt
    pos = np.stack([ii[m], jj[m], H[m] - 1], -1)
    terrain.add(FACES[int(bt)][0], pos, (0, 0, 1))

# side faces where a neighbour column is lower
for (dx, dy) in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
    hn = np.roll(H, (-dx, -dy), axis=(0, 1))
    if dx == 1: hn[-1, :] = H[-1, :]
    if dx == -1: hn[0, :] = H[0, :]
    if dy == 1: hn[:, -1] = H[:, -1]
    if dy == -1: hn[:, 0] = H[:, 0]
    diff = H - hn
    sel = np.nonzero(diff > 0)
    cnt = diff[sel]
    rep = np.repeat(np.arange(len(cnt)), cnt)
    start = np.repeat(np.cumsum(cnt) - cnt, cnt)
    k = hn[sel][rep] + (np.arange(rep.size) - start)
    d = H[sel][rep] - 1 - k
    blk = block_at_depth(TOP[sel][rep], SUB[sel][rep], d)
    pos = np.stack([ii[sel][rep], jj[sel][rep], k], -1)
    for bt in np.unique(blk):
        terrain.add(FACES[int(bt)][1], pos[blk == bt], (dx, dy, 0))

# =============================================================================
# features: spruce trees, ice spikes, snow layers
# =============================================================================
VOX = {}
rnd = random.Random(1234)


def height_at(x, y):
    return int(H[x - XMIN, y - YMIN]) if XMIN <= x < XMAX and YMIN <= y < YMAX else 0


def put(x, y, z, b, force=False):
    if z < height_at(x, y):
        return
    if force or (x, y, z) not in VOX or VOX[(x, y, z)] == LEAVES:
        VOX[(x, y, z)] = b


def spruce(x, y, trunk, maxr, snowy=True):
    z0 = height_at(x, y)
    top = z0 + trunk
    for z in range(z0, top):
        put(x, y, z, LOG, force=True)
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
                put(x + dx, y + dy, z, LEAVES)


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
    for z in range(height, height + rnd.randint(1, 3)):   # needle tip
        VOX[(x, y, z0 + z)] = PACKED_ICE


# final-frame camera, used to keep a clear window toward the moon
CAM_END = (X_END + T.CAM_LEAD, 0.5 - T.CAM_DIST)
moon_az_end, moon_el_end = T.az_el(T.moon_dir(T.DURATION))


def blocks_moon(x, y, top):
    dx, dy = x + 0.5 - CAM_END[0], y + 0.5 - CAM_END[1]
    az = math.degrees(math.atan2(dx, dy))
    el = math.degrees(math.atan2(top - T.CAM_HEIGHT, math.hypot(dx, dy)))
    return abs(az - moon_az_end) < 9 and el > moon_el_end - 6.5


# snowy plains: a few lone spruces and an igloo
for _ in range(30):
    x = rnd.randint(-60, int(B_ICE) + 2)
    y = rnd.randint(11, 75)
    if abs(x - 4) < 7 and y < 24:
        continue
    if rnd.random() < 0.8:
        spruce(x, y, rnd.randint(5, 9), 2)


def igloo(cx, cy):
    z0 = height_at(cx, cy)
    for dx in range(-4, 5):
        for dy in range(-4, 5):
            for dz in range(0, 5):
                d = (dx * dx + dy * dy) / 3.7 ** 2 + (dz + 0.4) ** 2 / 4.3 ** 2
                if 0.5 <= d <= 1.0:
                    VOX[(cx + dx, cy + dy, z0 + dz)] = SNOW
                elif d < 0.5:
                    VOX.pop((cx + dx, cy + dy, z0 + dz), None)
    for dy in (-4, -5):                                   # entrance tunnel facing the camera
        for dx in (-1, 1):
            for dz in (0, 1):
                VOX[(cx + dx, cy + dy, z0 + dz)] = SNOW
        VOX[(cx, cy + dy, z0 + 2)] = SNOW
        for dz in (0, 1):
            VOX.pop((cx, cy + dy, z0 + dz), None)
    for dz in (0, 1):
        VOX.pop((cx, cy - 3, z0 + dz), None)
    for wx in (-4, 4):                                    # two ice windows
        VOX[(cx + wx, cy, z0 + 1)] = PACKED_ICE


igloo(4, 16)


def visible_height(y):
    """Tallest thing at depth y whose tip still sits inside the top of the frame."""
    d = y + 0.5 - (0.5 - T.CAM_DIST)
    return T.CAM_HEIGHT + d * math.tan(math.radians(T.FRAME_TOP_EL - 1.5))


spikes = []


def place_spike(x, y, h):
    if any(math.hypot(x - a, y - b) < 2.5 + 0.08 * h for a, b in spikes):
        return
    spikes.append((x, y))
    ice_spike(x, y, max(2, int(round(h))), 0.55 + 0.075 * h)


lo, hi = int(B_ICE) + 1, int(B_SLOPE) - 2
for _ in range(4):                                        # small ones near the path
    y = rnd.randint(6, 11)
    place_spike(rnd.randint(lo, hi), y, visible_height(y) * rnd.uniform(0.45, 0.75))
for _ in range(26):                                       # the main field, tips mostly in frame
    y = rnd.randint(12, 45)
    place_spike(rnd.randint(lo - 2, hi + 2), y, visible_height(y) * rnd.uniform(0.55, 1.12))
for _ in range(22):                                       # lower ones far back, under the setting sun
    y = rnd.randint(45, 100)
    place_spike(rnd.randint(lo - 12, hi + 12), y, min(visible_height(y) * rnd.uniform(0.6, 1.1),
                                                         1.55 + 0.075 * (y + T.CAM_DIST)))
log(f"ice spikes: {len(spikes)}")

ML_AZ, ML_EL = T.az_el(T.moon_light_dir(T.DURATION))


def shades_clearing(x, y, top, rad):
    """Would this tree's moon shadow fall on him or on the campfire at the end?"""
    d = (-math.sin(math.radians(ML_AZ)), -math.cos(math.radians(ML_AZ)))
    reach = top / math.tan(math.radians(ML_EL)) + 1.0
    for px, py in ((X_END, 0.5), FIRE_C):
        rx, ry = px - (x + 0.5), py - (y + 0.5)
        s_along = rx * d[0] + ry * d[1]
        s_across = abs(rx * d[1] - ry * d[0])
        if -1.5 < s_along < reach and s_across < rad + 2.2:
            return True
    return False


# grove: dense, tall spruces (kept off the path, out of the moon window and out of the
# moonlight that has to reach the clearing)
gx = int(B_GROVE) - 6
while gx < 175:
    gy = 4
    while gy < 70:
        x = gx + rnd.randint(-1, 1)
        y = gy + rnd.randint(-1, 1)
        if x >= B_GROVE - 6 + rnd.randint(-2, 2) and rnd.random() < 0.82:
            trunk = rnd.randint(8, 13)
            clearing = abs(x - X_END) < 4.5 and y < 13
            top = height_at(x, y) + trunk + 1
            rad = 3 if trunk > 10 else 2
            if not clearing and not blocks_moon(x, y, top) and not shades_clearing(x, y, top, rad):
                spruce(x, y, trunk, rad)
        gy += rnd.randint(4, 6)
    gx += rnd.randint(4, 5)

# the spruce that fell across his path below the grove: a trunk lying along y (rings toward the
# camera) from its broken stump at the tree line, snow on top. He sprint-jumps it.
LOG_X = int(math.floor(TRACK.x_at(0.5 * (T.JUMP[0] + T.JUMP[1]))))
log_len = 0
for y in range(-1, 8):
    if height_at(LOG_X, y) != 0 or any((LOG_X + dx, y, z) in VOX for dx in (-1, 0, 1) for z in (0, 1, 2)):
        break
    VOX[(LOG_X, y, 0)] = LOG_Y
    VOX[(LOG_X, y, 1)] = SNOW_LAYER
    log_len += 1
stump = (LOG_X, -1 + log_len, height_at(LOG_X, -1 + log_len))
if log_len >= 5 and stump[:2] not in {(x, y) for (x, y, z) in VOX}:
    top = max(stump[2], 0)                             # the broken stump it fell from, standing at
    for z in range(stump[2], top + 1):                 # least a block above the path level even
        VOX[(stump[0], stump[1], z)] = LOG             # where the ground dips (vanilla fallen tree)
    VOX[(stump[0], stump[1], top + 1)] = SNOW_LAYER
    for (x, y, z) in [(LOG_X, -1 + log_len - 1, 0)]:  # the trunk ends a block short of its stump
        VOX.pop((x, y, z), None); VOX.pop((x, y, z + 1), None)
log(f"fallen log at x {LOG_X}: {log_len} blocks from y=-1 (jump {T.JUMP}); stump {stump}")

# snow layers on every leaf with open sky above it
for (x, y, z), b in list(VOX.items()):
    if b == LEAVES and (x, y, z + 1) not in VOX and rnd.random() < 0.9:
        VOX[(x, y, z + 1)] = SNOW_LAYER

# a snow layer (1/8 block) lies on the snowy ground, as on every snowy grass block in the game. His
# feet sink into it. His own row is built further down at pixel resolution, with footprints.
# fresh snow lies over the plains and the ice-spike field alike (around the spikes, not on the pond),
# so its edge is only met where he already sprints, at the snowy slopes
_lay = np.nonzero(np.isin(TOP, (GRASS_SNOW, SNOW)) & (bx < B_SLOPE - 0.5) & ~far & ~POND & (GY < 60))
n_layer = 0
for i, j in zip(*_lay):
    key = (int(I[i]), int(J[j]), int(H[i, j]))
    if key not in VOX:
        VOX[key] = SNOW_LAYER
        n_layer += 1
PATH_LAYER = sorted(x for (x, y, z), b in VOX.items() if b == SNOW_LAYER and y == 0 and z == 0)
PATH_LAYER_SET = set(PATH_LAYER)
log(f"snow layer: {n_layer} blocks; on his row x {PATH_LAYER[0]}..{PATH_LAYER[-1] + 1}")
log(f"feature voxels: {len(VOX)}")


def solid(x, y, z):
    b = VOX.get((x, y, z))
    if b is not None:
        return b not in TRANSPARENT
    return z < height_at(x, y)


feat = FaceSink()
buckets = {}
for (x, y, z), b in VOX.items():
    if y == 0 and z == 0 and x in PATH_LAYER_SET:
        continue                       # his row: built with the footprints
    for d in DIRS:
        nx, ny, nz = x + d[0], y + d[1], z + d[2]
        nb = VOX.get((nx, ny, nz))
        if b == SNOW_LAYER:
            if d[2] == -1 or (nb == SNOW_LAYER and d[2] == 0) or solid(nx, ny, nz):
                continue
        elif b == LEAVES:
            if solid(nx, ny, nz):
                continue
        else:
            if solid(nx, ny, nz):
                continue
        face = 0 if d[2] == 1 else (2 if d[2] == -1 else 1)
        tex, rot = FACES[b][face], False
        if b == LOG_Y:                     # rings on its ends, bark grain running along it
            tex, rot = ("spruce_log_top" if d[1] != 0 else "spruce_log"), d[0] != 0
        key = (tex, d, b == SNOW_LAYER, rot)
        buckets.setdefault(key, []).append((x, y, z))
for (tex, d, thin, rot), pos in buckets.items():
    feat.add(tex, pos, d, zscale=0.125 if thin else 1.0, rot=rot)

WORLD = collection("World")
terrain_objs = terrain.build("Terrain", WORLD, MATS)
feat_objs = feat.build("Features", WORLD, MATS)
log("terrain faces:", sum(len(o.data.polygons) for o in terrain_objs),
    " feature faces:", sum(len(o.data.polygons) for o in feat_objs))

# =============================================================================
# his row through the plains: the snow layer at pixel resolution, with his footprints.
# Every print is a hole with pressed-snow walls, covered by a lid of fresh snow that is
# pushed down when that foot lands, so the prints appear one by one and stay behind.
# =============================================================================
PRINT_LEN = 6                        # footprint length along x, in block pixels (the foot is ~4)
PRINT_DEPTH = 0.115                  # a foot presses the 1/8-block layer almost to the ground (m)
LAYER = T.SNOW_LAYER_H
PRINT_ROWS = {0: (4, 8), 1: (8, 12)}  # right foot (camera side) / left foot, block-pixel rows


def stance_prints():
    """(t_press, x_px0, foot) for every planted foot on his snow-layer row. The steps before the
    clip starts (he walks in from the left) are extrapolated at the opening pace."""
    v0, f0 = T.speed(0.0), T.stride_freq(T.speed(0.0))
    st = [(-k / (2 * f0), v0 * (-k / (2 * f0)), 1 - k % 2) for k in range(0, 10)]
    st += TRACK.stances()
    out = []
    for t_mid, x_mid, foot in st:
        f = T.stride_freq(max(T.speed(max(t_mid, 0.0)), 0.3))
        t_press = t_mid - 0.25 / f                     # heel strike, a quarter cycle before mid-stance
        px0 = int(round(x_mid * 16 - PRINT_LEN / 2))
        cells = {px0 // 16, (px0 + PRINT_LEN - 1) // 16}
        if all(c in PATH_LAYER_SET for c in cells):
            out.append((t_press, px0, foot))
    return out


PRINTS = stance_prints()


def snow_path():
    quads = {"snow": ([], []), "snow_pressed": ([], [])}

    def quad(mat, v, uv):
        quads[mat][0].append(v); quads[mat][1].append(uv)

    hole = {}                                              # (x_px, y_px) -> print index
    for k, (_, px0, foot) in enumerate(PRINTS):
        r0, r1 = PRINT_ROWS[foot]
        for px in range(px0, px0 + PRINT_LEN):
            for py in range(r0, r1):
                hole[(px, py)] = k
    zt = LAYER
    for cx in PATH_LAYER:
        if not any((cx * 16 + i, j) in hole for i in range(16) for j in range(16)):
            quad("snow", [(cx, 0, zt), (cx + 1, 0, zt), (cx + 1, 1, zt), (cx, 1, zt)],
                 [(0, 0), (1, 0), (1, 1), (0, 1)])
        else:
            for i in range(16):
                for j in range(16):
                    if (cx * 16 + i, j) in hole:
                        continue
                    x0, y0 = cx + i / 16, j / 16
                    quad("snow", [(x0, y0, zt), (x0 + 1 / 16, y0, zt), (x0 + 1 / 16, y0 + 1 / 16, zt), (x0, y0 + 1 / 16, zt)],
                         [(i / 16, j / 16), ((i + 1) / 16, j / 16), ((i + 1) / 16, (j + 1) / 16), (i / 16, (j + 1) / 16)])
        # thin side faces where the row meets ground without a snow layer
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = VOX.get((cx + dx, dy, 0))
            if nb == SNOW_LAYER or (cx + dx in PATH_LAYER_SET and dy == 0) or solid(cx + dx, dy, 0):
                continue
            q = DIRS[(dx, dy, 0)].copy(); q[:, 2] *= zt
            quad("snow", [tuple(p) for p in q + np.array([cx, 0, 0])],
                 [(0, 0), (1, 0), (1, zt), (0, zt)])
    # pressed-snow walls of every print (hidden under its lid until the foot lands)
    zb = zt - PRINT_DEPTH
    for (_, px0, foot) in PRINTS:
        r0, r1 = PRINT_ROWS[foot]
        X0, X1, Y0, Y1 = px0 / 16, (px0 + PRINT_LEN) / 16, r0 / 16, r1 / 16
        u0, u1, w0, w1 = (px0 % 16) / 16, (px0 % 16 + PRINT_LEN) / 16, r0 / 16, r1 / 16
        quad("snow_pressed", [(X0, Y0, zb), (X0, Y1, zb), (X0, Y1, zt), (X0, Y0, zt)], [(w0, zb), (w1, zb), (w1, zt), (w0, zt)])
        quad("snow_pressed", [(X1, Y1, zb), (X1, Y0, zb), (X1, Y0, zt), (X1, Y1, zt)], [(w1, zb), (w0, zb), (w0, zt), (w1, zt)])
        quad("snow_pressed", [(X1, Y0, zb), (X0, Y0, zb), (X0, Y0, zt), (X1, Y0, zt)], [(u1, zb), (u0, zb), (u0, zt), (u1, zt)])
        quad("snow_pressed", [(X0, Y1, zb), (X1, Y1, zb), (X1, Y1, zt), (X0, Y1, zt)], [(u0, zb), (u1, zb), (u1, zt), (u0, zt)])
    objs = []
    for mat, (vl, ul) in quads.items():
        if vl:
            ob = mesh_from_quads("SnowPath_" + mat, np.array(vl, np.float32).reshape(-1, 3),
                                 np.array(ul, np.float32).reshape(-1, 2), WORLD)
            ob.data.materials.append(MATS[mat])
            objs.append(ob)
    # the lids: fresh snow flush with the surface, pushed down to the print floor at heel strike
    for k, (t_press, px0, foot) in enumerate(PRINTS):
        r0, r1 = PRINT_ROWS[foot]
        vl, ul = [], []
        for px in range(px0, px0 + PRINT_LEN):
            for py in range(r0, r1):
                x0, y0, i = px / 16, py / 16, px % 16
                vl.append([(x0, y0, zt), (x0 + 1 / 16, y0, zt), (x0 + 1 / 16, y0 + 1 / 16, zt), (x0, y0 + 1 / 16, zt)])
                ul.append([(i / 16, py / 16), ((i + 1) / 16, py / 16), ((i + 1) / 16, (py + 1) / 16), (i / 16, (py + 1) / 16)])
        lid = mesh_from_quads(f"PrintLid{k:02d}", np.array(vl, np.float32).reshape(-1, 3),
                              np.array(ul, np.float32).reshape(-1, 2), WORLD)
        lid.data.materials.append(MATS["snow"])
        channel(lid, "location", 2, -PRINT_DEPTH * sstep(t_press - 0.04, t_press + 0.07, TIMES))
        objs.append(lid)
    return objs


SNOW_PATH = snow_path()
log(f"his snow row: {len(PATH_LAYER)} blocks, {len(PRINTS)} footprints "
    f"({sum(1 for p in PRINTS if p[0] < 0)} from before the clip starts)")

# =============================================================================
# clouds (vanilla cloud map, 12-block cells, 4 thick)
# =============================================================================
def cloud_layer():
    im = image("clouds")
    w, h = im.size
    px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
    mask = (px[..., :3].mean(-1) > 0.5) & (px[..., 3] > 0.5)
    cell, z0, thick = 12.0, 104.0, 4.0
    xs = np.arange(-720, 960, cell)
    ys = np.arange(360, 1560, cell)
    a, b = np.meshgrid(np.arange(len(xs)), np.arange(len(ys)), indexing="ij")
    on = mask[(b + 40) % h, (a + 90) % w]
    verts, uvs = [], []
    scale = np.array([cell, cell, thick])
    for d, q in DIRS.items():
        if d[2] != 0:
            sel = on
        else:
            nb = np.roll(on, (-d[0], -d[1]), axis=(0, 1))
            sel = on & ~nb
        ia, ib = np.nonzero(sel)
        org = np.stack([xs[ia], ys[ib], np.full(len(ia), z0)], -1)
        v = org[:, None, :] + (q * scale)[None]
        verts.append(v.reshape(-1, 3)); uvs.append(np.repeat(QUAD_UV[None], len(ia), 0).reshape(-1, 2))
    ob = mesh_from_quads("Clouds", np.concatenate(verts).astype(np.float32),
                         np.concatenate(uvs).astype(np.float32), WORLD)
    m, N, L = new_mat("Cloud")
    bsdf = N.new("ShaderNodeBsdfPrincipled"); bsdf.name = "CloudBSDF"
    bsdf.inputs["Base Color"].default_value = (0.96, 0.97, 1.0, 1)
    bsdf.inputs["Roughness"].default_value = 1.0
    bsdf.inputs["Alpha"].default_value = 0.82
    tr = N.new("ShaderNodeBsdfTranslucent"); tr.name = "CloudTrans"; tr.inputs["Color"].default_value = (0.95, 0.95, 1.0, 1)
    mx = N.new("ShaderNodeMixShader"); mx.inputs[0].default_value = 0.35
    L.new(bsdf.outputs[0], mx.inputs[1]); L.new(tr.outputs[0], mx.inputs[2])
    g = N.new("ShaderNodeGroup"); g.node_tree = FOG; L.new(mx.outputs[0], g.inputs[0])
    o = N.new("ShaderNodeOutputMaterial"); L.new(g.outputs[0], o.inputs["Surface"])
    ob.data.materials.append(m)
    ob.visible_shadow = False
    ob.visible_diffuse = False
    channel(ob, "location", 0, TIMES * 1.6)       # clouds drift slowly east
    return ob


CLOUDS = cloud_layer()
log("clouds faces:", len(CLOUDS.data.polygons))

# =============================================================================
# the player
# =============================================================================
PX = T.PX
skin_img = image(SKIN)


def skin_material(name, alpha):
    m, N, L = new_mat(name)
    tx = N.new("ShaderNodeTexImage"); tx.image = skin_img
    tx.interpolation = "Closest"; tx.extension = "EXTEND"
    b = N.new("ShaderNodeBsdfPrincipled")
    L.new(tx.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.78
    b.inputs["Specular IOR Level"].default_value = 0.3
    if alpha:
        L.new(tx.outputs["Alpha"], b.inputs["Alpha"])
    o = N.new("ShaderNodeOutputMaterial"); L.new(b.outputs[0], o.inputs["Surface"])
    return m


SKIN_BASE = skin_material("SkinBase", False)
SKIN_OVER = skin_material("SkinOverlay", True)


def box_faces(x0, x1, y0, y1, z0, z1, u, v, Wd, Ht, Dp, inf):
    x0, x1, y0, y1, z0, z1 = x0 - inf, x1 + inf, y0 - inf, y1 + inf, z0 - inf, z1 + inf
    rects = {
        "top": (u + Dp, v, Wd, Dp), "bottom": (u + Dp + Wd, v, Wd, Dp),
        "right": (u, v + Dp, Dp, Ht), "front": (u + Dp, v + Dp, Wd, Ht),
        "left": (u + Dp + Wd, v + Dp, Dp, Ht), "back": (u + 2 * Dp + Wd, v + Dp, Wd, Ht),
    }
    quads = {
        "front": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
        "back": [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
        "right": [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
        "left": [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
        "top": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
        "bottom": [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],
    }
    verts, uvs = [], []
    e = 0.02
    for f, q in quads.items():
        ru, rv, rw, rh = rects[f]
        corners = [(ru + e, rv + rh - e), (ru + rw - e, rv + rh - e), (ru + rw - e, rv + e), (ru + e, rv + e)]
        verts += [tuple(c * PX for c in p) for p in q]
        uvs += [(cu / 64.0, 1.0 - cv / 64.0) for cu, cv in corners]
    return verts, uvs


CHAR = collection("Player")


def part(name, box, uv, uv_over, inflate, parent, loc):
    v0, t0 = box_faces(*box, *uv, inf=0.0)
    v1, t1 = box_faces(*box, *uv_over, inf=inflate)
    ob = mesh_from_quads(name, np.array(v0 + v1, np.float32), np.array(t0 + t1, np.float32), CHAR)
    ob.data.materials.append(SKIN_BASE)
    ob.data.materials.append(SKIN_OVER)
    ob.data.polygons.foreach_set("material_index", np.array([0] * 6 + [1] * 6, np.int32))
    ob.parent = parent
    ob.location = tuple(c * PX for c in loc)
    return ob


def empty(name, parent=None, loc=(0, 0, 0), coll=None):
    ob = bpy.data.objects.new(name, None)
    (coll or CHAR).objects.link(ob)
    ob.parent = parent
    ob.location = loc
    ob.empty_display_size = 0.3
    return ob


ROOT_E = empty("PlayerRoot")
HIPS = empty("Hips", ROOT_E, (0, 0, 12 * PX))
#                  box (px, relative to pivot)          uv: (u, v, W, H, D)     overlay uv
TORSO = part("Body", (-4, 4, -2, 2, 0, 12), (16, 16, 8, 12, 4), (16, 32, 8, 12, 4), 0.25, HIPS, (0, 0, 0))
HEAD = part("Head", (-4, 4, -4, 4, 0, 8), (0, 0, 8, 8, 8), (32, 0, 8, 8, 8), 0.5, TORSO, (0, 0, 12))
ARM_R = part("ArmR", (-2, 2, -2, 2, -10, 2), (40, 16, 4, 12, 4), (40, 32, 4, 12, 4), 0.25, TORSO, (-6, 0, 10))
ARM_L = part("ArmL", (-2, 2, -2, 2, -10, 2), (32, 48, 4, 12, 4), (48, 48, 4, 12, 4), 0.25, TORSO, (6, 0, 10))
LEG_R = part("LegR", (-2, 2, -2, 2, -12, 0), (0, 16, 4, 12, 4), (0, 32, 4, 12, 4), 0.25, HIPS, (-2, 0, 0))
LEG_L = part("LegL", (-2, 2, -2, 2, -12, 0), (16, 48, 4, 12, 4), (0, 48, 4, 12, 4), 0.25, HIPS, (2, 0, 0))


def ss(a, b, x):
    return T.smoothstep(a, b, x)


def smoother(a, b, x):
    u = min(1.0, max(0.0, (x - a) / (b - a)))
    return u * u * u * (u * (u * 6 - 15) + 10)


LIFT_SNOW = 0.15          # swing-foot clearance while he wades through the snow layer (m)


def layer_under(x):
    """How much of the ground around x on his row carries the snow layer (0..1, smoothed)."""
    return sum(1.0 for d in (-0.4, 0.0, 0.4) if math.floor(x + d) in PATH_LAYER_SET) / 3.0


def blend(a, b, g):
    return tuple(p * (1 - g) + q * g for p, q in zip(a, b))


def pose(t):
    v = T.speed(t)
    run = ss(3.5, 9.0, v)
    A = min(T.swing_amp(v), 0.92)
    ph = TRACK.phase_at(t)
    s = math.sin(2 * math.pi * ph)
    c = math.cos(2 * math.pi * ph)
    leg = A * s
    arm = min(A * (1.0 + 0.35 * run), 1.15)
    brake = ss(11.9, 12.7, t) * (1 - ss(13.1, 13.9, t))
    lean = 0.03 + 0.22 * run - 0.17 * brake
    bob = T.LEG * (math.cos(leg) - 1) * (1 - 0.6 * run)
    idle = ss(T.T_STOP - 0.1, T.T_STOP + 0.4, t)
    breathe = idle * math.sin(2 * math.pi * 0.32 * (t - T.T_STOP))
    # the turn: head leads, body follows with a little overshoot
    uh = smoother(*T.T_HEAD_TURN, t)
    ub = smoother(*T.T_BODY_TURN, t)
    over = -5.0 * math.sin(math.pi * min(1, max(0, (t - (T.T_BODY_TURN[1] - 0.25)) / 0.6)))
    head_w = 90 * (1 - uh)
    body_w = 90 * (1 - ub) + over
    head_yaw = max(-80.0, min(80.0, head_w - body_w))
    u_l = min(1, max(0, (t - (T.T_BODY_TURN[0] + 0.05)) / 0.42))
    u_r = min(1, max(0, (t - (T.T_BODY_TURN[0] + 0.40)) / 0.38))
    step_l = 0.30 * math.sin(math.pi * u_l)
    step_r = 0.22 * math.sin(math.pi * u_r)
    tilt = 0.07 * ss(15.5, 15.95, t) * (1 - ss(16.35, 16.85, t))
    splay = 0.05 + 0.05 * run + 0.012 * breathe
    # the swinging foot clears the ground: high steps through the snow layer, low ones elsewhere
    g = T.glide_amount(t)
    ja = T.jump_amount(t)
    snow = layer_under(TRACK.x_at(t))
    lift = (LIFT_SNOW * snow + (0.04 + 0.05 * run) * (1 - snow)) * (1 - max(g, ja)) * min(1.0, v / 0.6)
    lift_r = lift * max(0.0, c) ** 1.5 + 0.06 * math.sin(math.pi * u_r)
    lift_l = lift * max(0.0, -c) ** 1.5 + 0.07 * math.sin(math.pi * u_l)
    out = {
        "root_loc": (TRACK.x_at(t), 0.5, bob + 0.004 * breathe + 0.015 * (step_l + step_r)),
        "root_rot": (0, 0, math.radians(body_w)),
        "torso": (lean, 0, -0.08 * run * s),
        "head": (-lean * 0.85 + 0.035 * run * math.sin(4 * math.pi * ph) - 0.01 * breathe, tilt, math.radians(head_yaw)),
        "arm_r": (arm * s, splay, 0),
        "arm_l": (-arm * s, -splay, 0),
        "leg_r": (-leg - step_r, 0.0, 0),
        "leg_l": (leg - step_l, 0.0, 0),
        "lift_r": (-2 * PX, 0.0, lift_r),
        "lift_l": (2 * PX, 0.0, lift_l),
    }
    if g > 0:
        # gliding on the ice: right foot ahead, left behind, the far arm reaching forward and the
        # near arm back for balance, with a wobble on the way in that settles as he finds it
        tg = max(0.0, t - (T.GLIDE[0] - T.GLIDE_IN))
        wob = math.sin(2 * math.pi * 1.6 * tg) * math.exp(-1.6 * tg)
        gl = 0.06 - 0.08 * wob                         # a skater's slight forward lean, rocking at first
        glide = {
            "root_loc": (TRACK.x_at(t), 0.5, T.LEG * (math.cos(0.32) - 1)),
            "root_rot": out["root_rot"],
            "torso": (gl, 0.0, 0.12),
            "head": (-gl * 0.85 + 0.08, -0.05 * wob, 0.0),
            "arm_r": (1.15 + 0.30 * wob, 0.45 + 0.12 * wob, 0),
            "arm_l": (-1.35 - 0.30 * wob, -0.45 + 0.10 * wob, 0),
            "leg_r": (-0.32 + 0.06 * wob, 0.0, 0),
            "leg_l": (0.22 - 0.05 * wob, 0.0, 0),
            "lift_r": out["lift_r"],
            "lift_l": out["lift_l"],
        }
        out = {k: blend(out[k], glide[k], ss(0.0, 1.0, g)) for k in out}
    if ja > 0:
        # the sprint-jump: he pushes off his right foot, so the far (left) leg leads over the log and
        # the near leg trails; the near arm reaches forward, the far arm swings back
        a0, a1 = T.JUMP
        tj = min(1.0, max(0.0, (t - a0) / (a1 - a0)))
        reach = math.sin(math.pi * tj)
        leap = {
            "root_loc": (TRACK.x_at(t), 0.5, 0.0),
            "root_rot": out["root_rot"],
            "torso": (0.30 - 0.10 * tj, 0.0, 0.05),
            "head": (-0.22 + 0.06 * tj, 0.0, 0.0),
            "arm_r": (-1.15 - 0.20 * reach, 0.30, 0),
            "arm_l": (0.75 + 0.15 * reach, -0.30, 0),
            "leg_r": (0.62 - 0.10 * tj, 0.0, 0),
            "leg_l": (-0.80 - 0.20 * reach, 0.0, 0),
            "lift_r": (-2 * PX, 0.0, 0.04 * reach),
            "lift_l": (2 * PX, 0.0, 0.06 * reach),
        }
        out = {k: blend(out[k], leap[k], ss(0.0, 1.0, ja)) for k in out}
    # in the air: a Minecraft jump arc, with a little crouch before take-off and on landing
    a0, a1 = T.JUMP
    dip = 0.07 * math.sin(math.pi * min(1, max(0, (t - (a0 - 0.12)) / 0.12))) \
        + 0.11 * math.sin(math.pi * min(1, max(0, (t - a1) / 0.22)))
    rx, ry, rz = out["root_loc"]
    out["root_loc"] = (rx, ry, rz + T.jump_height(t) - dip)
    return out


P = [pose(t) for t in TIMES]
channels(ROOT_E, "location", [p["root_loc"] for p in P])
channels(ROOT_E, "rotation_euler", [p["root_rot"] for p in P])
for ob, k in [(TORSO, "torso"), (HEAD, "head"), (ARM_R, "arm_r"), (ARM_L, "arm_l"), (LEG_R, "leg_r"), (LEG_L, "leg_l")]:
    channels(ob, "rotation_euler", [p[k] for p in P])
channels(LEG_R, "location", [p["lift_r"] for p in P])
channels(LEG_L, "location", [p["lift_l"] for p in P])
log("player keyed")

# =============================================================================
# camera: locked side-on, follows him
# =============================================================================
FX = SC.collection
RIG = empty("CamRig", coll=FX)
channel(RIG, "location", 0, [TRACK.x_at(t) for t in TIMES])
RIG.location.y = 0.5
cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = T.LENS
cam_data.sensor_width = 36
cam_data.clip_start = 0.1
cam_data.clip_end = 6000
cam_data.dof.use_dof = True
cam_data.dof.focus_distance = T.CAM_DIST
cam_data.dof.aperture_fstop = 5.6
cam_data.dof.aperture_blades = 7
CAM = bpy.data.objects.new("Camera", cam_data)
FX.objects.link(CAM)
CAM.parent = RIG
CAM.location = (T.CAM_LEAD, -T.CAM_DIST, T.CAM_HEIGHT)
CAM.rotation_euler = (math.radians(90.0 - T.CAM_TILT), 0, 0)
SC.camera = CAM
CAM_POS = np.stack([np.array([TRACK.x_at(t) for t in TIMES]) + T.CAM_LEAD,
                    np.full(NF, 0.5 - T.CAM_DIST), np.full(NF, T.CAM_HEIGHT)], -1)

# =============================================================================
# sun, moon, sky, fog, exposure
# =============================================================================
SUN_D = np.array([T.sun_dir(t) for t in TIMES])
MOON_D = np.array([T.moon_dir(t) for t in TIMES])
SUN_EL = np.degrees(np.arcsin(SUN_D[:, 2]))
MOON_EL = np.degrees(np.arcsin(MOON_D[:, 2]))
NIGHT = np.array([T.night_amount(t) for t in TIMES])


def quats_facing(dirs):
    out, prev = [], None
    for d in dirs:
        q = Vector(d).to_track_quat("Z", "Y")
        if prev is not None and prev.dot(q) < 0:
            q.negate()
        out.append(tuple(q))
        prev = q
    return np.array(out)


def interp_table(table, x):
    xs = [a for a, _ in table]
    cols = np.array([c for _, c in table], float)
    return np.stack([np.interp(x, xs, cols[:, k]) for k in range(cols.shape[1])], -1)


SUN_COLOR = interp_table([(-3, (1.0, 0.20, 0.05)), (0, (1.0, 0.30, 0.08)), (3, (1.0, 0.40, 0.13)),
                          (6, (1.0, 0.50, 0.20)), (10, (1.0, 0.62, 0.32)), (15, (1.0, 0.74, 0.48)),
                          (22, (1.0, 0.86, 0.68)), (30, (1.0, 0.93, 0.84)), (45, (1.0, 0.97, 0.92))], SUN_EL)
# a low sun is dimmed by the long path through the air, but stays strong next to the twilight sky
SUN_POWER = 5.0 * (0.55 + 0.45 * sstep(2, 30, SUN_EL)) * sstep(-1.2, 2.5, SUN_EL)

sun_data = bpy.data.lights.new("Sun", "SUN")
sun_data.angle = math.radians(1.1)
SUN = bpy.data.objects.new("Sun", sun_data)
FX.objects.link(SUN)
SUN.rotation_mode = "QUATERNION"
channels(SUN, "rotation_quaternion", quats_facing(SUN_D))
channel(sun_data, "energy", 0, SUN_POWER)
channels(sun_data, "color", SUN_COLOR)

moon_data = bpy.data.lights.new("Moon", "SUN")
moon_data.angle = math.radians(2.5)
moon_data.color = (0.50, 0.64, 1.0)
MOON = bpy.data.objects.new("Moon", moon_data)
FX.objects.link(MOON)
MOON.rotation_mode = "QUATERNION"
MOON_LD = np.array([T.moon_light_dir(t) for t in TIMES])
channels(MOON, "rotation_quaternion", quats_facing(MOON_LD))
MOON_POWER = 1.0 * sstep(9.5, 12.8, TIMES)            # a full moon is already up at sunset
channel(moon_data, "energy", 0, MOON_POWER)

# cool fill from behind the camera: moonlight bouncing off the snow at night
fill_data = bpy.data.lights.new("SnowBounce", "AREA")
fill_data.shape = "RECTANGLE"
fill_data.size, fill_data.size_y = 6.0, 3.0
fill_data.color = (0.62, 0.74, 1.0)
FILL = bpy.data.objects.new("SnowBounce", fill_data)
FX.objects.link(FILL)
FILL.parent = RIG
FILL.location = (0.0, -5.0, 0.6)
FILL.rotation_euler = (math.radians(95), 0, 0)
FILL.visible_camera = False
FILL.visible_glossy = False
channel(fill_data, "energy", 0, 18.0 * sstep(10.5, 13.5, TIMES))


def sky_sprite(name, tex, core_deg, dist, dirs, power, tint=None):
    """Square vanilla sun/moon sprite, drawn additively, always facing the camera."""
    im = image(tex)
    w, h = im.size
    px = np.array(im.pixels[:], np.float32).reshape(h, w, 4)
    lum = px[..., :3].max(-1)
    ys, xs = np.nonzero(lum > 0.04)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    size = 2 * dist * math.tan(math.radians(core_deg) / 2)
    hw = size / 2
    v = np.array([(-hw, -hw, 0), (hw, -hw, 0), (hw, hw, 0), (-hw, hw, 0)], np.float32)
    uv = np.array([(x0 / w, y0 / h), (x1 / w, y0 / h), (x1 / w, y1 / h), (x0 / w, y1 / h)], np.float32)
    ob = mesh_from_quads(name, v, uv, FX)
    m, N, L = new_mat(name + "Mat", emissive=True)
    tx = N.new("ShaderNodeTexImage"); tx.image = im; tx.interpolation = "Closest"; tx.extension = "CLIP"
    em = N.new("ShaderNodeEmission")
    st = N.new("ShaderNodeValue"); st.name = "Power"; st.outputs[0].default_value = 1.0
    tn = N.new("ShaderNodeRGB"); tn.name = "Tint"; tn.outputs[0].default_value = (1, 1, 1, 1)
    mul = N.new("ShaderNodeMix"); mul.data_type = "RGBA"; mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    L.new(tx.outputs["Color"], mul.inputs["A"]); L.new(tn.outputs[0], mul.inputs["B"])
    L.new(mul.outputs["Result"], em.inputs["Color"]); L.new(st.outputs[0], em.inputs["Strength"])
    tp = N.new("ShaderNodeBsdfTransparent")
    add = N.new("ShaderNodeAddShader")
    L.new(tp.outputs[0], add.inputs[0]); L.new(em.outputs[0], add.inputs[1])
    o = N.new("ShaderNodeOutputMaterial"); L.new(add.outputs[0], o.inputs["Surface"])
    ob.data.materials.append(m)
    for attr in ("visible_diffuse", "visible_shadow", "visible_transmission", "visible_volume_scatter"):
        setattr(ob, attr, False)
    channels(ob, "location", CAM_POS + dirs * dist)
    ob.rotation_mode = "QUATERNION"
    channels(ob, "rotation_quaternion", quats_facing(-dirs))
    channel(m.node_tree, 'nodes["Power"].outputs[0].default_value', 0, power)
    if tint is not None:
        channels(m.node_tree, 'nodes["Tint"].outputs[0].default_value', np.concatenate([tint, np.ones((NF, 1))], 1))
    return ob


SUN_SPRITE = sky_sprite("SunSprite", "sun", 7.0, 4200.0, SUN_D, 60.0 * sstep(-2, 1, SUN_EL) * (0.55 + 0.45 * sstep(0, 20, SUN_EL)),
                        tint=SUN_COLOR ** 0.6)
MOON_SPRITE = sky_sprite("MoonSprite", "full_moon", 6.0, 4000.0, MOON_D, 6.0 * sstep(9.5, 12.5, TIMES))

# world: physical sky by day, deep blue night with square stars
world = bpy.data.worlds.new("Sky")
SC.world = world
wn, wl = world.node_tree.nodes, world.node_tree.links
for n in list(wn):
    wn.remove(n)
tc = wn.new("ShaderNodeTexCoord")
nrm = wn.new("ShaderNodeVectorMath"); nrm.operation = "NORMALIZE"
wl.new(tc.outputs["Generated"], nrm.inputs[0])
sky = wn.new("ShaderNodeTexSky"); sky.name = "Sky"
sky.sky_type = "MULTIPLE_SCATTERING"
sky.sun_disc = False
sky.altitude = 1800.0
sky.air_density = 1.0
sky.aerosol_density = 1.0
sky_str = wn.new("ShaderNodeValue"); sky_str.name = "SkyStrength"
sky_mul = wn.new("ShaderNodeVectorMath"); sky_mul.operation = "SCALE"
wl.new(sky.outputs["Color"], sky_mul.inputs[0]); wl.new(sky_str.outputs[0], sky_mul.inputs["Scale"])
sep = wn.new("ShaderNodeSeparateXYZ"); wl.new(nrm.outputs[0], sep.inputs[0])
zr = wn.new("ShaderNodeMapRange"); zr.inputs["From Min"].default_value = 0.0; zr.inputs["From Max"].default_value = 0.55
wl.new(sep.outputs["Z"], zr.inputs["Value"])
grad = wn.new("ShaderNodeMix"); grad.data_type = "RGBA"
grad.inputs["A"].default_value = (0.016, 0.028, 0.065, 1)    # horizon
grad.inputs["B"].default_value = (0.0025, 0.0050, 0.016, 1)  # zenith
wl.new(zr.outputs[0], grad.inputs["Factor"])
night_v = wn.new("ShaderNodeValue"); night_v.name = "Night"
night_mul = wn.new("ShaderNodeVectorMath"); night_mul.operation = "SCALE"
wl.new(grad.outputs["Result"], night_mul.inputs[0]); wl.new(night_v.outputs[0], night_mul.inputs["Scale"])
vor = wn.new("ShaderNodeTexVoronoi"); vor.voronoi_dimensions = "3D"; vor.distance = "CHEBYCHEV"
vor.inputs["Scale"].default_value = 210.0
wl.new(nrm.outputs[0], vor.inputs["Vector"])
small = wn.new("ShaderNodeMath"); small.operation = "LESS_THAN"; small.inputs[1].default_value = 0.075
wl.new(vor.outputs["Distance"], small.inputs[0])
pick = wn.new("ShaderNodeSeparateColor"); wl.new(vor.outputs["Color"], pick.inputs[0])
few = wn.new("ShaderNodeMath"); few.operation = "GREATER_THAN"; few.inputs[1].default_value = 0.86
wl.new(pick.outputs[0], few.inputs[0])
star = wn.new("ShaderNodeMath"); star.operation = "MULTIPLY"
wl.new(small.outputs[0], star.inputs[0]); wl.new(few.outputs[0], star.inputs[1])
above = wn.new("ShaderNodeMapRange"); above.inputs["From Min"].default_value = 0.01; above.inputs["From Max"].default_value = 0.12
wl.new(sep.outputs["Z"], above.inputs["Value"])
star2 = wn.new("ShaderNodeMath"); star2.operation = "MULTIPLY"
wl.new(star.outputs[0], star2.inputs[0]); wl.new(above.outputs[0], star2.inputs[1])
twk = wn.new("ShaderNodeMath"); twk.operation = "MULTIPLY_ADD"
twk.inputs[1].default_value = 1.6; twk.inputs[2].default_value = 0.25
wl.new(pick.outputs[1], twk.inputs[0])
star3 = wn.new("ShaderNodeMath"); star3.operation = "MULTIPLY"
wl.new(star2.outputs[0], star3.inputs[0]); wl.new(twk.outputs[0], star3.inputs[1])
stars_v = wn.new("ShaderNodeValue"); stars_v.name = "Stars"
star4 = wn.new("ShaderNodeMath"); star4.operation = "MULTIPLY"
wl.new(star3.outputs[0], star4.inputs[0]); wl.new(stars_v.outputs[0], star4.inputs[1])
add1 = wn.new("ShaderNodeVectorMath"); add1.operation = "ADD"
wl.new(sky_mul.outputs[0], add1.inputs[0]); wl.new(night_mul.outputs[0], add1.inputs[1])
add2 = wn.new("ShaderNodeVectorMath"); add2.operation = "ADD"
wl.new(add1.outputs[0], add2.inputs[0]); wl.new(star4.outputs[0], add2.inputs[1])


def wm(op, a, b=None, clamp=False):
    m = wn.new("ShaderNodeMath"); m.operation = op; m.use_clamp = clamp
    for i, x in enumerate((a, b)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            m.inputs[i].default_value = x
        else:
            wl.new(x, m.inputs[i])
    return m.outputs[0]


# aurora: soft green curtains with violet tops, drifting slowly, only in front of the camera
az = wm("ARCTAN2", sep.outputs["X"], sep.outputs["Y"])
el = wm("ARCSINE", sep.outputs["Z"])
a_time = wn.new("ShaderNodeValue"); a_time.name = "AuroraTime"
wave_in = wn.new("ShaderNodeCombineXYZ")
wl.new(wm("MULTIPLY", az, 1.3), wave_in.inputs[0]); wl.new(a_time.outputs[0], wave_in.inputs[1])
wave = wn.new("ShaderNodeTexNoise"); wave.noise_dimensions = "2D"
wave.inputs["Scale"].default_value = 1.0; wave.inputs["Detail"].default_value = 1.0
wl.new(wave_in.outputs[0], wave.inputs["Vector"])
base_el = wm("MULTIPLY_ADD", wave.outputs["Fac"], 0.22)        # curtain foot between ~6 and ~18 degrees
base_el.node.inputs[2].default_value = 0.0
rel = wm("SUBTRACT", el, base_el)
foot = wm("SMOOTH_MIN", wm("MULTIPLY", rel, 60.0), 1.0)        # sharp lower edge
foot.node.inputs[2].default_value = 0.4
foot_c = wm("MAXIMUM", foot, 0.0)
rise = wm("EXPONENT", wm("MULTIPLY", wm("MAXIMUM", rel, 0.0), -7.0))
curtain = wm("MULTIPLY", foot_c, rise)
ray_in = wn.new("ShaderNodeCombineXYZ")
wl.new(wm("ADD", wm("MULTIPLY", az, 26.0), wm("MULTIPLY", wave.outputs["Fac"], 4.0)), ray_in.inputs[0])
wl.new(wm("MULTIPLY", a_time.outputs[0], 3.0), ray_in.inputs[1])
rays = wn.new("ShaderNodeTexNoise"); rays.noise_dimensions = "2D"
rays.inputs["Scale"].default_value = 1.0; rays.inputs["Detail"].default_value = 2.0
wl.new(ray_in.outputs[0], rays.inputs["Vector"])
streak = wm("POWER", rays.outputs["Fac"], 2.2)
front = wm("SUBTRACT", 1.0, wm("MULTIPLY", wm("ABSOLUTE", az), 1.15), clamp=True)
amount = wn.new("ShaderNodeValue"); amount.name = "Aurora"
glow = wm("MULTIPLY", wm("MULTIPLY", wm("MULTIPLY", curtain, streak), front), amount.outputs[0])
tint_f = wm("MULTIPLY", wm("MAXIMUM", rel, 0.0), 4.0, clamp=True)
tint = wn.new("ShaderNodeMix"); tint.data_type = "RGBA"
tint.inputs["A"].default_value = (0.10, 1.0, 0.45, 1)
tint.inputs["B"].default_value = (0.45, 0.25, 1.0, 1)
wl.new(tint_f, tint.inputs["Factor"])
aur = wn.new("ShaderNodeVectorMath"); aur.operation = "SCALE"
wl.new(tint.outputs["Result"], aur.inputs[0]); wl.new(glow, aur.inputs["Scale"])
add3 = wn.new("ShaderNodeVectorMath"); add3.operation = "ADD"
wl.new(add2.outputs[0], add3.inputs[0]); wl.new(aur.outputs[0], add3.inputs[1])
bg = wn.new("ShaderNodeBackground")
wl.new(add3.outputs[0], bg.inputs["Color"])
wo = wn.new("ShaderNodeOutputWorld"); wl.new(bg.outputs[0], wo.inputs["Surface"])

WT = world.node_tree
channel(WT, 'nodes["Sky"].sun_elevation', 0, np.radians(SUN_EL))
channel(WT, 'nodes["Sky"].sun_rotation', 0, np.unwrap(np.arctan2(SUN_D[:, 0], SUN_D[:, 1])))
SKY_BOOST = np.interp(SUN_EL, [-12, -8, -5, -3, -1, 1, 3], [9.0, 6.0, 3.4, 2.2, 1.5, 1.15, 1.0])
channel(WT, 'nodes["SkyStrength"].outputs[0].default_value', 0, 0.045 * SKY_BOOST)
channel(WT, 'nodes["Night"].outputs[0].default_value', 0, NIGHT)
channel(WT, 'nodes["Stars"].outputs[0].default_value', 0, 0.9 * sstep(11.8, 14.4, TIMES))
channel(WT, 'nodes["Aurora"].outputs[0].default_value', 0, 0.12 * sstep(12.3, 15.0, TIMES))
channel(WT, 'nodes["AuroraTime"].outputs[0].default_value', 0, 0.06 * TIMES)

FOG_COL = interp_table([(0, (0.50, 0.62, 0.82)), (4.0, (0.55, 0.66, 0.85)), (6.5, (0.70, 0.68, 0.70)),
                        (8.5, (0.82, 0.56, 0.40)), (10.0, (0.62, 0.36, 0.30)), (11.3, (0.30, 0.20, 0.27)),
                        (12.6, (0.10, 0.09, 0.17)), (14.0, (0.030, 0.038, 0.075)), (17.0, (0.022, 0.030, 0.062))], TIMES)
channels(FOG, 'nodes["FogColor"].outputs[0].default_value', np.concatenate([FOG_COL, np.ones((NF, 1))], 1))
channel(FOG, 'nodes["Density"].outputs[0].default_value', 0, np.interp(TIMES, [0, 8, 12, 17], [1 / 650, 1 / 560, 1 / 420, 1 / 380]))

EXPOSURE = np.interp(TIMES, [0, 6, 8.5, 10.2, 11.6, 13.0, 14.5, 17], [-0.4, -0.35, 0.0, 0.7, 1.5, 2.3, 2.75, 2.85])
channel(SC, "view_settings.exposure", 0, EXPOSURE)
# vanilla clouds darken with the sky at night (white clouds are the strongest "daytime" cue)
cloud_col = np.ones((NF, 4))
cloud_col[:, :3] = np.array([0.96, 0.97, 1.0]) * (1 - 0.88 * NIGHT[:, None]) + np.array([0.02, 0.025, 0.04]) * NIGHT[:, None]
CT = CLOUDS.data.materials[0].node_tree
channels(CT, 'nodes["CloudBSDF"].inputs["Base Color"].default_value', cloud_col)
channels(CT, 'nodes["CloudTrans"].inputs["Color"].default_value', cloud_col)
log("lighting keyed")

# =============================================================================
# snowfall: geometry-nodes flakes that wrap around the camera (infinite field)
# =============================================================================
flake_mat, N, L = new_mat("Flake")
fb = N.new("ShaderNodeBsdfPrincipled")
fb.inputs["Base Color"].default_value = (0.95, 0.97, 1.0, 1)
fb.inputs["Roughness"].default_value = 0.6
fb.inputs["Emission Color"].default_value = (0.75, 0.85, 1.0, 1)
fb.inputs["Emission Strength"].default_value = 0.06
fo = N.new("ShaderNodeOutputMaterial"); L.new(fb.outputs[0], fo.inputs["Surface"])


def snow_tree():
    ng = bpy.data.node_groups.new("Snowfall", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    size = Vector((90.0, 64.0, 28.0))
    pts = N.new("GeometryNodePoints"); pts.inputs["Count"].default_value = 14000
    rp = N.new("FunctionNodeRandomValue"); rp.data_type = "FLOAT_VECTOR"
    rp.inputs[0].default_value = (0, 0, 0); rp.inputs[1].default_value = size
    rp.inputs["Seed"].default_value = 3
    L.new(rp.outputs[0], pts.inputs["Position"])

    def rnd_f(seed, lo, hi):
        r = N.new("FunctionNodeRandomValue"); r.data_type = "FLOAT"
        r.inputs["Min"].default_value = lo; r.inputs["Max"].default_value = hi; r.inputs["Seed"].default_value = seed
        return r.outputs[0]

    def math(op, a, b=None, val=None):
        m = N.new("ShaderNodeMath"); m.operation = op
        for i, x in enumerate((a, b)):
            if x is None:
                continue
            if isinstance(x, (int, float)):
                m.inputs[i].default_value = x
            else:
                L.new(x, m.inputs[i])
        return m.outputs[0]

    tm = N.new("GeometryNodeInputSceneTime").outputs["Seconds"]
    fall = math("MULTIPLY", tm, rnd_f(7, 0.9, 1.7))
    sway_x = math("MULTIPLY", math("SINE", math("ADD", math("MULTIPLY", tm, rnd_f(9, 0.6, 1.4)), rnd_f(11, 0, 6.28))), 0.35)
    drift_x = math("ADD", math("MULTIPLY", tm, 0.8), sway_x)
    comb = N.new("ShaderNodeCombineXYZ")
    L.new(drift_x, comb.inputs[0]); L.new(math("MULTIPLY", fall, -1.0), comb.inputs[2])
    pos = N.new("GeometryNodeInputPosition")
    oi = N.new("GeometryNodeObjectInfo"); oi.inputs["Object"].default_value = RIG
    boxmin = N.new("ShaderNodeVectorMath"); boxmin.operation = "ADD"
    L.new(oi.outputs["Location"], boxmin.inputs[0]); boxmin.inputs[1].default_value = (-45.0, 3.5 - T.CAM_DIST - 0.5 + 0.5, -3.0)
    world_p = N.new("ShaderNodeVectorMath"); world_p.operation = "ADD"
    L.new(pos.outputs[0], world_p.inputs[0]); L.new(comb.outputs[0], world_p.inputs[1])
    rel = N.new("ShaderNodeVectorMath"); rel.operation = "SUBTRACT"
    L.new(world_p.outputs[0], rel.inputs[0]); L.new(boxmin.outputs[0], rel.inputs[1])
    wrap = N.new("ShaderNodeVectorMath"); wrap.operation = "WRAP"
    L.new(rel.outputs[0], wrap.inputs[0]); wrap.inputs[1].default_value = size; wrap.inputs[2].default_value = (0, 0, 0)
    fin = N.new("ShaderNodeVectorMath"); fin.operation = "ADD"
    L.new(wrap.outputs[0], fin.inputs[0]); L.new(boxmin.outputs[0], fin.inputs[1])
    setp = N.new("GeometryNodeSetPosition")
    L.new(pts.outputs[0], setp.inputs["Geometry"]); L.new(fin.outputs[0], setp.inputs["Position"])
    cube = N.new("GeometryNodeMeshCube"); cube.inputs["Size"].default_value = (1, 1, 1)
    dens = N.new("ShaderNodeValue"); dens.name = "Density"; dens.outputs[0].default_value = 1.0
    gate = math("LESS_THAN", rnd_f(13, 0, 1), dens.outputs[0])
    scl = math("MULTIPLY", gate, rnd_f(17, 0.02, 0.045))
    rr = N.new("FunctionNodeRandomValue"); rr.data_type = "FLOAT_VECTOR"
    rr.inputs[0].default_value = (0, 0, 0); rr.inputs[1].default_value = (6.28, 6.28, 6.28); rr.inputs["Seed"].default_value = 19
    inst = N.new("GeometryNodeInstanceOnPoints")
    L.new(setp.outputs[0], inst.inputs["Points"]); L.new(cube.outputs["Mesh"], inst.inputs["Instance"])
    L.new(scl, inst.inputs["Scale"]); L.new(rr.outputs[0], inst.inputs["Rotation"])
    real = N.new("GeometryNodeRealizeInstances"); L.new(inst.outputs[0], real.inputs["Geometry"])
    sm = N.new("GeometryNodeSetMaterial"); sm.inputs["Material"].default_value = flake_mat
    L.new(real.outputs[0], sm.inputs["Geometry"]); L.new(sm.outputs[0], go.inputs[0])
    return ng


SNOW_NG = snow_tree()
snow_ob = bpy.data.objects.new("Snowfall", bpy.data.meshes.new("SnowfallBase"))
FX.objects.link(snow_ob)
mod = snow_ob.modifiers.new("Snowfall", "NODES")
mod.node_group = SNOW_NG
snow_ob.visible_shadow = False
channel(SNOW_NG, 'nodes["Density"].outputs[0].default_value', 0,
        0.18 + 0.32 * sstep(6.0, 10.5, TIMES) + 0.5 * sstep(11.0, 14.5, TIMES))
log("snowfall ready")

# =============================================================================
# snow kicked up by his feet, and cold breath at the end (pooled, keyed)
# =============================================================================
part_rng = random.Random(77)


def pool(name, count, mat, size=1.0):
    me = bpy.data.meshes.new(name + "Mesh")
    hs = 0.5 * size
    cube_v, cube_uv = [], []
    for d, q in DIRS.items():
        cube_v += list((q - 0.5) * size)
        cube_uv += list(QUAD_UV)
    obj = mesh_from_quads(name + "_src", np.array(cube_v, np.float32), np.array(cube_uv, np.float32), FX)
    obj.data.materials.append(mat)
    obs = [obj] + [obj.copy() for _ in range(count - 1)]
    for o in obs[1:]:
        FX.objects.link(o)
    for i, o in enumerate(obs):
        o.name = f"{name}{i:02d}"
    return obs


def emit(obs, spawns):
    """spawns: list of (t0, life, pos0, vel, size, spin, gravity, grow). Fills a keyed pool."""
    n = len(obs)
    loc = np.zeros((n, NF, 3)); loc[:, :, 2] = -20.0
    scl = np.zeros((n, NF))
    rot = np.zeros((n, NF, 3))
    free = [0.0] * n
    for (t0, life, p0, vel, size, spin, grav, grow) in sorted(spawns, key=lambda s: s[0]):
        slot = min(range(n), key=lambda k: free[k])
        if free[slot] > t0:
            continue
        free[slot] = t0 + life + 2.0 / T.FPS
        i0 = int(math.ceil(t0 * T.FPS))
        if i0 - 1 >= 0:
            loc[slot, i0 - 1] = p0; scl[slot, i0 - 1] = 0.0
        t_land = 1e9
        if grav > 0:
            vz, dz = vel[2], p0[2] - 0.03
            t_land = (vz + math.sqrt(max(0.0, vz * vz + 2 * grav * dz))) / grav
        for i in range(i0, min(NF, i0 + int(life * T.FPS) + 2)):
            tt = i / T.FPS - t0
            if tt > life:
                scl[slot, i] = 0.0
                loc[slot, i] = loc[slot, i - 1]
                continue
            ta = min(tt, t_land)
            p = np.array(p0) + np.array(vel) * ta + np.array([0, 0, -0.5 * grav * ta * ta])
            fade = (1 - ss(life * 0.55, life, tt)) * (1 - ss(t_land, t_land + 0.12, tt))
            g = 1 + grow * tt
            loc[slot, i] = p
            scl[slot, i] = size * fade * g
            rot[slot, i] = np.array(spin) * ta
    for k, o in enumerate(obs):
        channels(o, "location", loc[k])
        channels(o, "scale", np.repeat(scl[k][:, None], 3, 1))
        channels(o, "rotation_euler", rot[k])


kick = []
for (tf, legi) in TRACK.footfalls():
    v = T.speed(tf)
    run = ss(3.0, 9.0, v)
    brake = ss(11.9, 12.4, tf) * (1 - ss(13.4, 13.7, tf))
    if v < 2.8 and brake < 0.1:
        continue
    count = int(round(2 + 4 * run + 5 * brake))
    fx = TRACK.x_at(tf) + (0.12 if brake > 0.1 else -0.05)
    fy = 0.5 + (-2 if legi == 0 else 2) * PX
    for _ in range(count):
        if brake > 0.1:
            vel = (v * part_rng.uniform(0.7, 1.15), part_rng.uniform(-0.8, 0.8), part_rng.uniform(0.6, 1.8))
        else:
            vel = (v * part_rng.uniform(0.0, 0.35), part_rng.uniform(-0.6, 0.6), part_rng.uniform(1.0, 2.6) * (0.6 + 0.4 * run))
        kick.append((tf, part_rng.uniform(0.35, 0.6), (fx + part_rng.uniform(-0.1, 0.1), fy + part_rng.uniform(-0.08, 0.08), 0.05),
                     vel, part_rng.uniform(0.045, 0.09), [part_rng.uniform(-14, 14) for _ in range(3)], 11.0, 0.0))
# the sprint-jump: snow thrown back where he pushes off, and a burst where he lands
for (tj, n, fwd, up, size) in ((T.JUMP[0], 7, (0.0, 0.35), (0.8, 2.0), (0.04, 0.075)),
                               (T.JUMP[1] + 0.01, 18, (0.45, 1.1), (0.9, 2.7), (0.045, 0.095))):
    xj, vj = TRACK.x_at(tj), T.speed(tj)
    for k in range(n):
        kick.append((tj + part_rng.uniform(0.0, 0.05), part_rng.uniform(0.4, 0.75),
                     (xj + part_rng.uniform(-0.15, 0.15), 0.5 + part_rng.uniform(-3, 3) * PX, 0.05),
                     (vj * part_rng.uniform(*fwd), part_rng.uniform(-1.1, 1.1), part_rng.uniform(*up)),
                     part_rng.uniform(*size), [part_rng.uniform(-14, 14) for _ in range(3)], 11.0, 0.0))

# stepping onto the frozen pond: the snow stuck to his shoes sprays forward and skitters away
t_on = T.GLIDE[0] - 0.16
x_on = TRACK.x_at(t_on)
v_on = T.speed(t_on)
for k in range(9):
    fy = 0.5 + (-2 if k % 2 == 0 else 2) * PX
    kick.append((t_on + part_rng.uniform(-0.02, 0.06), part_rng.uniform(0.45, 0.7),
                 (x_on + part_rng.uniform(-0.08, 0.12), fy + part_rng.uniform(-0.06, 0.06), 0.04),
                 (v_on * part_rng.uniform(0.9, 1.25), part_rng.uniform(-0.9, 0.9), part_rng.uniform(0.3, 1.0)),
                 part_rng.uniform(0.03, 0.055), [part_rng.uniform(-14, 14) for _ in range(3)], 11.0, 0.0))
KICK_MAT = block_mat("kick_snow", "snow", rough=0.55, spec=0.45, translucent=0.5)
KICK_OBS = pool("Kick", 90, KICK_MAT)
for o in KICK_OBS:
    o.visible_shadow = False
emit(KICK_OBS, kick)

breath_mat, N, L = new_mat("Breath")
bb = N.new("ShaderNodeBsdfPrincipled")
bb.inputs["Base Color"].default_value = (0.92, 0.95, 1.0, 1)
bb.inputs["Alpha"].default_value = 0.16
bb.inputs["Roughness"].default_value = 1.0
bb.inputs["Emission Color"].default_value = (0.8, 0.88, 1.0, 1)
bb.inputs["Emission Strength"].default_value = 0.0
bo = N.new("ShaderNodeOutputMaterial"); L.new(bb.outputs[0], bo.inputs["Surface"])
mouth = (X_END, 0.5 - 4.6 * PX, (12 + 12 + 2.2) * PX)
puffs = []
for tb in T.T_BREATH:
    for k in range(9):
        puffs.append((tb + k * 0.03, part_rng.uniform(0.8, 1.2), mouth,
                      (part_rng.uniform(-0.18, 0.18), -part_rng.uniform(0.30, 0.65), part_rng.uniform(0.04, 0.22)),
                      part_rng.uniform(0.03, 0.05), [part_rng.uniform(-2, 2) for _ in range(3)], 0.0, 1.1))
emit(pool("Breath", 18, breath_mat), puffs)
log("particles keyed:", len(kick), "kicks,", len(puffs), "breath")

# =============================================================================
# the campfire he runs to: vanilla model and animated textures, firelight, smoke, sparks
# =============================================================================
TICK = 1.0 / 20.0                    # Minecraft game tick
fire_rng = np.random.default_rng(5)


def flicker(freqs, amps):
    """Smooth random wobble around 0 (sum of slow sines with random phases)."""
    return sum(a * np.sin(2 * np.pi * f * TIMES + fire_rng.uniform(0, 2 * np.pi)) for f, a in zip(freqs, amps))


def strip_sampler(N, L, img, frames, frame_socket):
    """Image node reading one frame of a vertical animation strip (frames stacked top to bottom,
    mesh UVs frame-local): V' = (V + frames - 1 - k) / frames."""
    uv = N.new("ShaderNodeUVMap")
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(uv.outputs["UV"], sep.inputs[0])
    off = N.new("ShaderNodeMath"); off.operation = "SUBTRACT"; off.inputs[0].default_value = frames - 1
    L.new(frame_socket, off.inputs[1])
    add = N.new("ShaderNodeMath"); add.operation = "ADD"
    L.new(sep.outputs["Y"], add.inputs[0]); L.new(off.outputs[0], add.inputs[1])
    div = N.new("ShaderNodeMath"); div.operation = "DIVIDE"; div.inputs[1].default_value = frames
    L.new(add.outputs[0], div.inputs[0])
    comb = N.new("ShaderNodeCombineXYZ")
    L.new(sep.outputs["X"], comb.inputs["X"]); L.new(div.outputs[0], comb.inputs["Y"])
    tx = N.new("ShaderNodeTexImage"); tx.image = img; tx.interpolation = "Closest"; tx.extension = "EXTEND"
    L.new(comb.outputs[0], tx.inputs["Vector"])
    return tx


def mc_model(name, path, origin, mats, coll):
    """A vanilla JSON block model (elements, per-face uv + rotation, element rotation with rescale)
    as one mesh per texture key. Minecraft (x east, y up, z south) -> Blender (x, -z, y)."""
    with open(path) as fh:
        model = json.load(fh)
    S, E = 1.0 / 16.0, 0.02          # E: texel inset so Closest sampling stays inside each rect
    per = {}
    for el in model["elements"]:
        (x0, y0, z0), (x1, y1, z1) = el["from"], el["to"]
        C = {"north": [(x1, y1, z0), (x0, y1, z0), (x0, y0, z0), (x1, y0, z0)],
             "south": [(x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (x0, y0, z1)],
             "east": [(x1, y1, z1), (x1, y1, z0), (x1, y0, z0), (x1, y0, z1)],
             "west": [(x0, y1, z0), (x0, y1, z1), (x0, y0, z1), (x0, y0, z0)],
             "up": [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],
             "down": [(x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0)]}   # TL, TR, BR, BL
        planes = set()
        for fname, f in el["faces"].items():
            if x0 == x1 or y0 == y1 or z0 == z1:      # a flat cross plane is listed once per side
                axis = "x" if x0 == x1 else ("y" if y0 == y1 else "z")
                if axis in planes:
                    continue
                planes.add(axis)
            p = np.array(C[fname], float)
            rot = el.get("rotation")
            if rot:
                o = np.array(rot["origin"], float)
                a = math.radians(rot["angle"])
                ai = "xyz".index(rot["axis"])
                i, j = [k for k in range(3) if k != ai]
                if rot.get("rescale"):
                    for k in (i, j):
                        p[:, k] = o[k] + (p[:, k] - o[k]) / math.cos(a)
                q = p - o
                qi = q[:, i] * math.cos(a) - q[:, j] * math.sin(a)
                qj = q[:, i] * math.sin(a) + q[:, j] * math.cos(a)
                q[:, i], q[:, j] = qi, qj
                p = q + o
            u0, v0, u1, v1 = f["uv"]
            du, dv = math.copysign(E, u1 - u0), math.copysign(E, v1 - v0)
            uvc = [(u0 + du, v0 + dv), (u1 - du, v0 + dv), (u1 - du, v1 - dv), (u0 + du, v1 - dv)]
            r = f.get("rotation", 0) // 90
            uvs = [uvc[(k - r) % 4] for k in range(4)]
            v = [(origin[0] + px * S, origin[1] + (16 - pz) * S, origin[2] + py * S) for px, py, pz in p]
            dst = per.setdefault(f["texture"], ([], []))
            for k in (3, 2, 1, 0):                    # BL, BR, TR, TL: counter-clockwise from outside
                dst[0].append(v[k])
                dst[1].append((uvs[k][0] / 16.0, 1.0 - uvs[k][1] / 16.0))
    obs = {}
    for key, (v, uv) in per.items():
        ob = mesh_from_quads(name + key.replace("#", "_"), np.array(v, np.float32), np.array(uv, np.float32), coll)
        ob.data.materials.append(mats[key])
        obs[key] = ob
    return obs


# fire: 8-frame strip at 2 ticks a frame, drawn full-bright like in game
fire_img = image("campfire_fire")
FIRE_FRAMES = fire_img.size[1] // fire_img.size[0]
fire_mat, N, L = new_mat("CampfireFire")
fr = N.new("ShaderNodeValue"); fr.name = "Frame"
tx = strip_sampler(N, L, fire_img, FIRE_FRAMES, fr.outputs[0])
em = N.new("ShaderNodeEmission"); L.new(tx.outputs["Color"], em.inputs["Color"])
st = N.new("ShaderNodeValue"); st.name = "Strength"; L.new(st.outputs[0], em.inputs["Strength"])
cut = N.new("ShaderNodeMath"); cut.operation = "GREATER_THAN"; cut.inputs[1].default_value = 0.5
L.new(tx.outputs["Alpha"], cut.inputs[0])
tp = N.new("ShaderNodeBsdfTransparent")
mx = N.new("ShaderNodeMixShader"); L.new(cut.outputs[0], mx.inputs[0])
L.new(tp.outputs[0], mx.inputs[1]); L.new(em.outputs[0], mx.inputs[2])
o = N.new("ShaderNodeOutputMaterial"); L.new(mx.outputs[0], o.inputs["Surface"])

# lit logs: 4 frames, 1 s each, blended (the mcmeta says interpolate); the orange embers glow
lit_img = image("campfire_log_lit")
LIT_FRAMES = lit_img.size[1] // lit_img.size[0]
lit_mat, N, L = new_mat("CampfireLogLit")
k0 = N.new("ShaderNodeValue"); k0.name = "Frame"
k1 = N.new("ShaderNodeValue"); k1.name = "Next"
kb = N.new("ShaderNodeValue"); kb.name = "Blend"
ta = strip_sampler(N, L, lit_img, LIT_FRAMES, k0.outputs[0])
tb = strip_sampler(N, L, lit_img, LIT_FRAMES, k1.outputs[0])
mixc = N.new("ShaderNodeMix"); mixc.data_type = "RGBA"
L.new(kb.outputs[0], mixc.inputs["Factor"]); L.new(ta.outputs["Color"], mixc.inputs["A"]); L.new(tb.outputs["Color"], mixc.inputs["B"])
col = mixc.outputs["Result"]
pb = N.new("ShaderNodeBsdfPrincipled"); L.new(col, pb.inputs["Base Color"])
pb.inputs["Roughness"].default_value = 0.9
sepc = N.new("ShaderNodeSeparateColor"); L.new(col, sepc.inputs[0])
rb = N.new("ShaderNodeMath"); rb.operation = "SUBTRACT"
L.new(sepc.outputs[0], rb.inputs[0]); L.new(sepc.outputs[2], rb.inputs[1])
mask = N.new("ShaderNodeMapRange"); mask.interpolation_type = "SMOOTHSTEP"
mask.inputs["From Min"].default_value = 0.30; mask.inputs["From Max"].default_value = 0.48
L.new(rb.outputs[0], mask.inputs["Value"])
ember = N.new("ShaderNodeValue"); ember.name = "Ember"
es = N.new("ShaderNodeMath"); es.operation = "MULTIPLY"
L.new(mask.outputs[0], es.inputs[0]); L.new(ember.outputs[0], es.inputs[1])
L.new(col, pb.inputs["Emission Color"]); L.new(es.outputs[0], pb.inputs["Emission Strength"])
o = N.new("ShaderNodeOutputMaterial"); L.new(pb.outputs[0], o.inputs["Surface"])

CAMPFIRE = mc_model("Campfire", os.path.join(MC, "template_campfire.json"), (FIRE_CELL[0], FIRE_CELL[1], 0.0),
                    {"#log": block_mat("campfire_log", "campfire_log", rough=0.9),
                     "#lit_log": lit_mat, "#fire": fire_mat}, WORLD)
for attr in ("visible_diffuse", "visible_glossy", "visible_transmission", "visible_shadow"):
    setattr(CAMPFIRE["#fire"], attr, False)        # the flames are seen; the point light does the lighting

FIRE_FL = 1.0 + flicker([0.9, 2.3, 4.1, 7.7], [0.06, 0.07, 0.05, 0.035])
FIRE_W = 140.0
fire_light = bpy.data.lights.new("Firelight", "POINT")
fire_light.color = (1.0, 0.58, 0.22)
fire_light.shadow_soft_size = 0.2
FIRE_LIGHT = bpy.data.objects.new("Firelight", fire_light)
FX.objects.link(FIRE_LIGHT)
channel(fire_light, "energy", 0, FIRE_W * FIRE_FL)
channels(FIRE_LIGHT, "location", np.stack([FIRE_C[0] + 0.03 * flicker([1.3, 3.1], [1.0, 0.6]),
                                           FIRE_C[1] + 0.03 * flicker([1.1, 2.7], [1.0, 0.6]),
                                           0.55 + 0.04 * flicker([1.7, 4.3], [1.0, 0.5])], -1))
channel(fire_mat.node_tree, 'nodes["Frame"].outputs[0].default_value', 0,
        np.floor(TIMES / (2 * TICK)) % FIRE_FRAMES)
channel(fire_mat.node_tree, 'nodes["Strength"].outputs[0].default_value', 0, 1.4 * FIRE_FL)
channel(lit_mat.node_tree, 'nodes["Frame"].outputs[0].default_value', 0, np.floor(TIMES) % LIT_FRAMES)
channel(lit_mat.node_tree, 'nodes["Next"].outputs[0].default_value', 0, (np.floor(TIMES) + 1) % LIT_FRAMES)
channel(lit_mat.node_tree, 'nodes["Blend"].outputs[0].default_value', 0, TIMES - np.floor(TIMES))
channel(lit_mat.node_tree, 'nodes["Ember"].outputs[0].default_value', 0, 1.6 * FIRE_FL)

# -----------------------------------------------------------------------------
# a snow fox asleep by the fire: the vanilla adult fox (AdultFoxModel / FoxModel in
# 26.4) in its sleeping pose with the fox_snow_sleep texture, built the way the game
# builds a ModelPart (pixel units, y down, cube UVs) and placed the way the entity
# renderer places it.  Grove is fox country; the only motion is the game's own slow
# sleeping head roll, cos(ageInTicks * 0.027) / 22.
# -----------------------------------------------------------------------------
def mc_cube(origin, size, uv, tex):
    """A ModelPart cube as 6 quads, vertex and UV order as in the game (pixels, y down)."""
    (x0, y0, z0), (dx, dy, dz), (u, v), (tw, th) = origin, size, uv, tex
    x1, y1, z1 = x0 + dx, y0 + dy, z0 + dz
    v7, v0, v1, v2 = (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)
    v3, v4, v5, v6 = (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)
    f4, f5, f6, f7 = u, u + dz, u + dz + dx, u + dz + 2 * dx
    f8, f9 = u + 2 * dz + dx, u + 2 * dz + 2 * dx
    f10, f11, f12 = v, v + dz, v + dz + dy
    faces = [((v4, v3, v7, v0), (f5, f10, f6, f11)), ((v1, v2, v6, v5), (f6, f11, f7, f10)),
             ((v7, v3, v6, v2), (f4, f11, f5, f12)), ((v0, v7, v2, v1), (f5, f11, f6, f12)),
             ((v4, v0, v1, v5), (f6, f11, f8, f12)), ((v3, v4, v5, v6), (f8, f11, f9, f12))]
    P, UV = [], []
    for q, (a, b, c, d) in faces:
        e = 0.02                                         # stay inside the texels (Closest sampling)
        a1, c1 = (a + e, c - e) if c > a else (a - e, c + e)
        b1, d1 = (b + e, d - e) if d > b else (b - e, d + e)
        P += q
        UV += [(c1 / tw, 1 - b1 / th), (a1 / tw, 1 - b1 / th), (a1 / tw, 1 - d1 / th), (c1 / tw, 1 - d1 / th)]
    return np.array(P, np.float64) / 16.0, np.array(UV, np.float64)


def rot_zyx(xr, yr, zr):
    """ModelPart rotation: Quaternionf.rotationZYX(z, y, x), i.e. Rz @ Ry @ Rx."""
    cx, sx, cy, sy, cz, sz = math.cos(xr), math.sin(xr), math.cos(yr), math.sin(yr), math.cos(zr), math.sin(zr)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def mc_pose(pivot, xr=0.0, yr=0.0, zr=0.0):
    M = np.eye(4)
    M[:3, :3] = rot_zyx(xr, yr, zr)
    M[:3, 3] = np.asarray(pivot, np.float64) / 16.0
    return M


def apply(M, P):
    return P @ M[:3, :3].T + M[:3, 3]


FOX_TEX = (48, 32)
fox_img = image("fox_snow_sleep")
fox_mat, N, L = new_mat("FoxFur")
tx = N.new("ShaderNodeTexImage"); tx.image = fox_img; tx.interpolation = "Closest"; tx.extension = "EXTEND"
b = N.new("ShaderNodeBsdfPrincipled")
L.new(tx.outputs["Color"], b.inputs["Base Color"]); L.new(tx.outputs["Alpha"], b.inputs["Alpha"])
b.inputs["Roughness"].default_value = 0.9
b.inputs["Specular IOR Level"].default_value = 0.25
b.inputs["Sheen Weight"].default_value = 0.35            # soft fur rim in the firelight
b.inputs["Sheen Roughness"].default_value = 0.6
o = N.new("ShaderNodeOutputMaterial"); L.new(b.outputs[0], o.inputs["Surface"])

# AdultFoxModel.createBodyLayer + setSleepingPose (legs are hidden while it sleeps)
FOX_BODY = mc_pose((0.0, 16.0 + 5.0, -6.0), xr=math.pi / 2, zr=-math.pi / 2)
FOX_TAIL = FOX_BODY @ mc_pose((-4.0, 15.0, -1.0), xr=-2.6179938)
FOX_HEAD_PIVOT = (-1.0 + 2.0, 16.5 + 2.99, -3.0)
FOX_HEAD_YAW = -2.0943952
body_v, body_t = mc_cube((-3.0, 3.999, -3.5), (6, 11, 6), (24, 15), FOX_TEX)
tail_v, tail_t = mc_cube((2.0, 0.0, -1.0), (4, 9, 5), (30, 0), FOX_TEX)
head_parts = [mc_cube((-3.0, -2.0, -5.0), (8, 6, 6), (1, 5), FOX_TEX),       # head
              mc_cube((-3.0, -4.0, -4.0), (2, 2, 1), (8, 1), FOX_TEX),       # right ear
              mc_cube((3.0, -4.0, -4.0), (2, 2, 1), (15, 1), FOX_TEX),       # left ear
              mc_cube((-1.0, 2.01, -8.0), (4, 2, 3), (6, 18), FOX_TEX)]      # nose
head_v = np.concatenate([p for p, _ in head_parts]); head_t = np.concatenate([t for _, t in head_parts])


def fox_entity(pos_bl, yaw_deg):
    """Entity matrix: game world from model space, then Blender (z up) from the game world."""
    S = np.diag([-1.0, -1.0, 1.0, 1.0])
    Tm = np.eye(4); Tm[1, 3] = -1.501
    a = math.radians(180.0 - yaw_deg)
    Ry = np.eye(4); Ry[:3, :3] = [[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]]
    B = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], np.float64)
    Tw = np.eye(4); Tw[:3, 3] = (pos_bl[0], pos_bl[2], -pos_bl[1])        # Blender -> game coords
    return B @ Tw @ Ry @ S @ Tm


FOX_YAW = 90.0           # nose toward the fire (game west = Blender -x)
FOX_C = T.fox_spot(TRACK)
E0 = fox_entity((0.0, 0.0, 0.0), FOX_YAW)
rest = np.concatenate([apply(E0 @ FOX_BODY, body_v), apply(E0 @ FOX_TAIL, tail_v),
                       apply(E0 @ mc_pose(FOX_HEAD_PIVOT, yr=FOX_HEAD_YAW), head_v)])
lo, hi = rest.min(0), rest.max(0)
FOX_POS = (FOX_C[0] - 0.5 * (lo[0] + hi[0]), FOX_C[1] - 0.5 * (lo[1] + hi[1]), -lo[2])
E = fox_entity(FOX_POS, FOX_YAW)
fox_body = mesh_from_quads("FoxBody", np.concatenate([apply(E @ FOX_BODY, body_v), apply(E @ FOX_TAIL, tail_v)]).astype(np.float32),
                           np.concatenate([body_t, tail_t]).astype(np.float32), WORLD)
fox_head = mesh_from_quads("FoxHead", head_v.astype(np.float32), head_t.astype(np.float32), WORLD)
for ob in (fox_body, fox_head):
    ob.data.materials.append(fox_mat)
fox_head.matrix_world = Matrix((E @ mc_pose(FOX_HEAD_PIVOT, yr=FOX_HEAD_YAW)).tolist())
age = 20.0 * TIMES + 2400.0                                # ageInTicks: it has been asleep a while
roll = np.cos(age * 0.027) / 22.0
head_m = [E @ mc_pose(FOX_HEAD_PIVOT, yr=FOX_HEAD_YAW, zr=r) for r in roll]
fox_head.rotation_mode = "QUATERNION"
hq = np.array([list(Matrix(m.tolist()).to_quaternion()) for m in head_m])
hq[np.cumprod(np.sign(np.r_[1.0, np.sum(hq[1:] * hq[:-1], 1)])) < 0] *= -1     # one hemisphere: no flips
channels(fox_head, "rotation_quaternion", hq)
channels(fox_head, "location", np.array([m[:3, 3] for m in head_m]))
log(f"snow fox asleep at ({FOX_C[0]:.2f}, {FOX_C[1]:.2f}), {hi[0] - lo[0]:.2f} x {hi[1] - lo[1]:.2f} x "
    f"{hi[2] - lo[2]:.2f} m, head roll {math.degrees(roll.min()):.1f}..{math.degrees(roll.max()):.1f} deg")


def sprite_quad(name, img, mat_fn):
    """Camera-facing 1x1 particle quad (the camera never turns, so -Y always faces it)."""
    v = np.array([(-0.5, 0, -0.5), (0.5, 0, -0.5), (0.5, 0, 0.5), (-0.5, 0, 0.5)], np.float32)
    ob = mesh_from_quads(name, v, QUAD_UV.astype(np.float32), FX)
    ob.data.materials.append(mat_fn(name, img))
    for attr in ("visible_diffuse", "visible_glossy", "visible_transmission", "visible_shadow"):
        setattr(ob, attr, False)
    return ob


def smoke_mat(name, img):
    m, N, L = new_mat(name + "Mat")
    tx = N.new("ShaderNodeTexImage"); tx.image = img; tx.interpolation = "Closest"; tx.extension = "CLIP"
    oi = N.new("ShaderNodeObjectInfo")
    a = N.new("ShaderNodeMath"); a.operation = "MULTIPLY"
    L.new(tx.outputs["Alpha"], a.inputs[0]); L.new(oi.outputs["Alpha"], a.inputs[1])
    b = N.new("ShaderNodeBsdfPrincipled")
    L.new(tx.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 1.0
    b.inputs["Specular IOR Level"].default_value = 0.0
    tr = N.new("ShaderNodeBsdfTranslucent"); L.new(tx.outputs["Color"], tr.inputs["Color"])
    mx = N.new("ShaderNodeMixShader"); mx.inputs[0].default_value = 0.35
    L.new(b.outputs[0], mx.inputs[1]); L.new(tr.outputs[0], mx.inputs[2])
    tp = N.new("ShaderNodeBsdfTransparent")
    m2 = N.new("ShaderNodeMixShader"); L.new(a.outputs[0], m2.inputs[0])
    L.new(tp.outputs[0], m2.inputs[1]); L.new(mx.outputs[0], m2.inputs[2])
    o = N.new("ShaderNodeOutputMaterial"); L.new(m2.outputs[0], o.inputs["Surface"])
    return m


def spark_mat(name, img):
    m, N, L = new_mat(name + "Mat")
    tx = N.new("ShaderNodeTexImage"); tx.image = img; tx.interpolation = "Closest"; tx.extension = "CLIP"
    em = N.new("ShaderNodeEmission"); L.new(tx.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = 5.0
    tp = N.new("ShaderNodeBsdfTransparent")
    mx = N.new("ShaderNodeMixShader"); L.new(tx.outputs["Alpha"], mx.inputs[0])
    L.new(tp.outputs[0], mx.inputs[1]); L.new(em.outputs[0], mx.inputs[2])
    o = N.new("ShaderNodeOutputMaterial"); L.new(mx.outputs[0], o.inputs["Surface"])
    return m


def keyed_pool(obs, spawns):
    """spawns: (t0, life, state) with state(age) -> (pos, size, alpha). Objects are reused once free."""
    n = len(obs)
    loc = np.zeros((n, NF, 3)); loc[:, :, 2] = -20.0
    scl = np.zeros((n, NF))
    alp = np.zeros((n, NF))
    free = [0.0] * n
    used = 0
    for (t0, life, state) in sorted(spawns, key=lambda s: s[0]):
        slot = min(range(n), key=lambda k: free[k])
        if free[slot] > t0:
            continue
        used += 1
        free[slot] = t0 + life + 2.0 / T.FPS
        i0 = int(math.ceil(t0 * T.FPS))
        if i0 - 1 >= 0:
            loc[slot, i0 - 1] = state(0.0)[0]
            scl[slot, i0 - 1] = 0.0
        for i in range(i0, min(NF, i0 + int(life * T.FPS) + 2)):
            age = i / T.FPS - t0
            if age > life:
                scl[slot, i] = 0.0
                loc[slot, i] = loc[slot, i - 1]
                continue
            pos, size, a = state(age)
            loc[slot, i], scl[slot, i], alp[slot, i] = pos, size, a
    for k, ob in enumerate(obs):
        channels(ob, "location", loc[k])
        channels(ob, "scale", np.repeat(scl[k][:, None], 3, 1))
        channel(ob, "color", 3, alp[k])
    return used


srng = random.Random(91)
smoke_src = [sprite_quad(f"SmokeSprite{i:02d}", image(f"big_smoke_{i}"), smoke_mat) for i in range(12)]
SMOKE = []
for i in range(96):
    src = smoke_src[i % 12]
    ob = src if i < 12 else src.copy()
    if i >= 12:
        FX.objects.link(ob)
    ob.name = f"Smoke{i:02d}"
    SMOKE.append(ob)


def smoke_state(p0, vz, size, life, drift, phase):
    def st(age):
        fade_ticks = max(0.0, age / TICK - (life / TICK - 60))      # vanilla: alpha -0.015/tick for the last 60 ticks
        a = max(0.0, 1.0 - 0.015 * fade_ticks) * min(1.0, age / 0.5) * 0.32
        pos = (p0[0] + drift * age + 0.12 * math.sin(0.9 * age + phase), p0[1] + 0.05 * math.sin(0.7 * age + phase),
               p0[2] + vz * age)
        return pos, size * (1.0 + 0.10 * age), a
    return st


smoke = []
tk = 6.0
while tk < T.DURATION:                                 # CampfireBlockEntity: 11% per tick, 2-3 puffs
    if srng.random() < 0.22:                          # twice vanilla, for a continuous column
        for _ in range(srng.randint(2, 3)):
            life = (srng.randint(0, 49) + 80) * TICK
            p0 = (FIRE_C[0] + srng.random() / 3 * srng.choice((-1, 1)),
                  FIRE_C[1] + srng.random() / 3 * srng.choice((-1, 1)),
                  0.55 + 0.8 * srng.random())
            size = 2 * 0.3 * (srng.random() * 0.5 + 0.5) * 2 * 0.75
            smoke.append((tk, life, smoke_state(p0, 1.4 + srng.random() / 25, size, life,
                                                0.25 + 0.1 * srng.random(), srng.uniform(0, 6.28))))
    tk += TICK
n_smoke = keyed_pool(SMOKE, smoke)

spark_src = sprite_quad("SparkSprite", image("lava"), spark_mat)
SPARKS = [spark_src] + [spark_src.copy() for _ in range(23)]
for i, ob in enumerate(SPARKS):
    if i:
        FX.objects.link(ob)
    ob.name = f"Spark{i:02d}"


def spark_state(p0, v, size, life):
    g = 12.0                                           # vanilla lava particle: gravity 0.75 -> ~12 m/s^2
    t_land = (v[2] + math.sqrt(v[2] ** 2 + 2 * g * (p0[2] - 0.03))) / g

    def st(age):
        a = min(age, t_land)
        x, y = p0[0] + v[0] * a, p0[1] + v[1] * a
        z = p0[2] + v[2] * a - 0.5 * g * a * a
        f = age / life
        in_fire = abs(x - FIRE_C[0]) < 0.45 and abs(y - FIRE_C[1]) < 0.45 and v[2] - g * age < 0 and z < 0.44
        return (x, y, z), 0.0 if in_fire else size * (1 - f * f), 1.0
    return st


sparks = []
tk = 5.0
while tk < T.DURATION:                                 # lava pops: roughly one a second
    if srng.random() < 0.06:
        life = 16.0 / (srng.random() * 0.8 + 0.2) * TICK * 0.6
        v = (srng.uniform(-0.7, 0.7), srng.uniform(-0.7, 0.7), srng.uniform(1.6, 4.8))
        p0 = (FIRE_C[0] + srng.uniform(-0.2, 0.2), FIRE_C[1] + srng.uniform(-0.2, 0.2), 0.45)
        sparks.append((tk, life, spark_state(p0, v, srng.uniform(0.05, 0.16), life)))
    tk += TICK
n_sparks = keyed_pool(SPARKS, sparks)
log(f"campfire at {FIRE_C}: {n_smoke}/{len(smoke)} smoke puffs, {n_sparks}/{len(sparks)} sparks")

# =============================================================================
# render settings
# =============================================================================
r = SC.render
r.engine = "CYCLES"
r.fps = T.FPS
r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100
SC.frame_start, SC.frame_end = 1, T.FRAMES
r.use_motion_blur = True
r.motion_blur_shutter = 0.5
r.use_persistent_data = True
r.film_transparent = False
r.filter_size = 1.2
c = SC.cycles
c.device = "CPU"
# measured at 1920x1080 on 4 CPU cores: 12 samples + OIDN looks the same as 32 samples on the
# sunset sprint, the dusk grove and the campfire night, at ~35 s a frame instead of ~110 s
c.samples = 12
c.use_adaptive_sampling = True
c.adaptive_threshold = 0.02
c.use_denoising = True
c.denoiser = "OPENIMAGEDENOISE"
c.denoising_prefilter = "FAST"          # albedo/normal are clean enough; ACCURATE cost +7 s a frame
c.max_bounces = 8
c.diffuse_bounces = 2
c.glossy_bounces = 2
c.transmission_bounces = 4
c.transparent_max_bounces = 16
c.volume_bounces = 0
c.caustics_reflective = False
c.caustics_refractive = False
c.blur_glossy = 1.0
c.sample_clamp_indirect = 8.0
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGB"
r.image_settings.color_depth = "16"
r.image_settings.compression = 15
r.filepath = os.path.join(ROOT, "out", "frames", "f_")
SC.view_settings.view_transform = "AgX"
for look in ("AgX - Medium High Contrast", "AgX - Punchy"):
    try:
        SC.view_settings.look = look
        break
    except TypeError:
        pass

# bloom on sun, moon and snow glints
try:
    comp = bpy.data.node_groups.new("Grade", "CompositorNodeTree")
    comp.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = comp.nodes.new("CompositorNodeRLayers")
    gl = comp.nodes.new("CompositorNodeGlare")
    out = comp.nodes.new("NodeGroupOutput")
    for name, val in (("Type", "Bloom"), ("Quality", "High")):
        if name in gl.inputs:
            gl.inputs[name].default_value = val
    for name, val in (("Threshold", 1.0), ("Strength", 0.35), ("Size", 0.6)):
        if name in gl.inputs:
            gl.inputs[name].default_value = val
    comp.links.new(rl.outputs["Image"], gl.inputs["Image"])
    comp.links.new(gl.outputs["Image"], out.inputs[0])
    SC.compositing_node_group = comp
    r.use_compositing = True
    log("compositor bloom on")
except Exception as e:  # keep building even if the compositor API moved
    log("compositor skipped:", e)

SC.frame_set(1)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT, compress=True)
log("saved", OUT)

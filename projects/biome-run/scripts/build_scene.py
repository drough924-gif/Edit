"""Build the whole 60 s shot as a .blend: the voxel world from world.py (every
Overworld biome along one run), the player from assets/skin.png, sky, sun and
moon, falling petals and snow, kicked-up ground, and every keyframe.

    blender -b --factory-startup --python scripts/build_scene.py -- out/biome_run.blend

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
from mathutils import Vector, Quaternion

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402
import world as WD  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, ".."))
MC = os.path.join(ROOT, "assets", "mc")
SKIN = os.path.join(ROOT, "assets", "skin.png")
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(ARGS[0]) if ARGS else os.path.join(ROOT, "out", "biome_run.blend")

T0 = time.time()
NF = T.FRAMES + 1                    # keys on frames 1..FRAMES+1 (the extra one feeds motion blur)
TIMES = np.arange(NF) / T.FPS        # time of frame f is (f-1)/FPS
TRACK = WD.TRACK


def log(*a):
    print(f"[build {time.time() - T0:6.1f}s]", *a, flush=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
SC = bpy.context.scene


# =============================================================================
# animation helpers (dense per-frame keys, linear in between)
# =============================================================================
def _fcurve(idb, path, index):
    ad = idb.animation_data or idb.animation_data_create()
    if ad.action is None:
        ad.action = bpy.data.actions.new(f"{idb.name}_act")
    if ad.action_slot is None:
        ad.action_slot = ad.action.slots.new(id_type=idb.id_type, name=idb.name)
    cb = anim_utils.action_ensure_channelbag_for_slot(ad.action, ad.action_slot)
    return cb.fcurves.find(path, index=index) or cb.fcurves.new(path, index=index)


def channel_at(idb, path, index, frames, vals):
    """Linear keys at the given frame numbers."""
    fc = _fcurve(idb, path, index)
    vals = np.asarray(vals, dtype=np.float64)
    n = len(vals)
    co = np.empty(2 * n)
    co[0::2] = frames
    co[1::2] = vals
    fc.keyframe_points.add(n)
    fc.keyframe_points.foreach_set("co", co)
    fc.keyframe_points.foreach_set("interpolation", np.ones(n, dtype=np.int32))  # LINEAR
    fc.update()


def channel(idb, path, index, vals):
    vals = np.broadcast_to(np.asarray(vals, dtype=np.float64), (NF,)) if np.ndim(vals) == 0 else vals
    channel_at(idb, path, index, np.arange(1, len(vals) + 1), vals)


def channels(idb, path, arr):
    arr = np.asarray(arr)
    for k in range(arr.shape[1]):
        channel(idb, path, k, arr[:, k])


def sstep(a, b, x):
    u = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def lin(c):
    """0xRRGGBB (sRGB) -> linear RGB, which is what a multiply in the shader needs."""
    r = [((c >> s) & 255) / 255 for s in (16, 8, 0)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in r)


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


def wave_group():
    """Small animated ripples for every water surface (one shared clock)."""
    ng = bpy.data.node_groups.new("WaterWaves", "ShaderNodeTree")
    ng.interface.new_socket("Normal", in_out="OUTPUT", socket_type="NodeSocketVector")
    N, L = ng.nodes, ng.links
    go = N.new("NodeGroupOutput")
    geo = N.new("ShaderNodeNewGeometry")
    mp = N.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (0.55, 0.9, 1.0)
    L.new(geo.outputs["Position"], mp.inputs["Vector"])
    tm = N.new("ShaderNodeValue"); tm.name = "Time"
    nz = N.new("ShaderNodeTexNoise"); nz.noise_dimensions = "4D"
    nz.inputs["Scale"].default_value = 1.0; nz.inputs["Detail"].default_value = 3.0
    nz.inputs["Roughness"].default_value = 0.55
    L.new(mp.outputs[0], nz.inputs["Vector"]); L.new(tm.outputs[0], nz.inputs["W"])
    bp = N.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = 0.22; bp.inputs["Distance"].default_value = 0.05
    L.new(nz.outputs["Fac"], bp.inputs["Height"]); L.new(bp.outputs["Normal"], go.inputs[0])
    return ng


WAVES = wave_group()


def new_mat(name, emissive=False):
    m = bpy.data.materials.new(name)
    # the fog term is an emission closure; keep it out of light sampling (only camera rays see it)
    m.cycles.emission_sampling = "AUTO" if emissive else "NONE"
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return m, nt.nodes, nt.links


ROUGH = {"sand": 0.95, "red_sand": 0.95, "snow": 0.72, "gravel": 0.9, "mud": 0.7, "clay": 0.7,
         "stone": 0.8, "calcite": 0.75, "terracotta": 0.85}


def block_mat(name, spec):
    kind, tex, tint = spec["kind"], spec["tex"], spec["tint"]
    if kind in ("water", "deepwater"):
        return water_mat(name, spec)
    m, N, L = new_mat(name)
    tx = N.new("ShaderNodeTexImage"); tx.image = image(tex)
    tx.interpolation = "Closest"; tx.extension = "EXTEND"
    col, alpha = tx.outputs["Color"], tx.outputs["Alpha"]
    if spec["overlay"]:
        ov = N.new("ShaderNodeTexImage"); ov.image = image(spec["overlay"])
        ov.interpolation = "Closest"; ov.extension = "EXTEND"
        tm = N.new("ShaderNodeMix"); tm.data_type = "RGBA"; tm.blend_type = "MULTIPLY"
        tm.inputs["Factor"].default_value = 1.0; tm.inputs["B"].default_value = (*lin(tint), 1)
        L.new(ov.outputs["Color"], tm.inputs["A"])
        mo = N.new("ShaderNodeMix"); mo.data_type = "RGBA"
        L.new(ov.outputs["Alpha"], mo.inputs["Factor"]); L.new(col, mo.inputs["A"]); L.new(tm.outputs["Result"], mo.inputs["B"])
        col = mo.outputs["Result"]
    elif tint is not None:
        tm = N.new("ShaderNodeMix"); tm.data_type = "RGBA"; tm.blend_type = "MULTIPLY"
        tm.inputs["Factor"].default_value = 1.0; tm.inputs["B"].default_value = (*lin(tint), 1)
        L.new(col, tm.inputs["A"]); col = tm.outputs["Result"]
    if kind == "fastleaves":                 # far trees: opaque leaves, holes filled with the shadowed colour
        fill = N.new("ShaderNodeMix"); fill.data_type = "RGBA"
        fill.inputs["A"].default_value = (*(0.2 * c for c in lin(tint if tint is not None else 0x6A8A4A)), 1)
        L.new(alpha, fill.inputs["Factor"]); L.new(col, fill.inputs["B"]); col = fill.outputs["Result"]
    # under water: the face is darkened and tinted by the water above it (per-face 'uwd')
    at = N.new("ShaderNodeAttribute"); at.attribute_type = "GEOMETRY"; at.attribute_name = "uwd"
    om = N.new("ShaderNodeVectorMath"); om.operation = "SUBTRACT"; om.inputs[0].default_value = (1, 1, 1)
    L.new(at.outputs["Vector"], om.inputs[1])
    cm = N.new("ShaderNodeVectorMath"); cm.operation = "MULTIPLY"
    L.new(col, cm.inputs[0]); L.new(om.outputs[0], cm.inputs[1]); col = cm.outputs[0]
    b = N.new("ShaderNodeBsdfPrincipled")
    L.new(col, b.inputs["Base Color"])
    base = tex.split("_")[-1] if "terracotta" in tex else tex
    b.inputs["Roughness"].default_value = ROUGH.get(base, 0.88)
    b.inputs["Specular IOR Level"].default_value = 0.3
    if kind == "ice":
        b.inputs["Roughness"].default_value = {"blue_ice": 0.3, "packed_ice": 0.38}.get(tex, 0.12)
        b.inputs["Specular IOR Level"].default_value = 0.55
        b.inputs["IOR"].default_value = 1.31
        b.inputs["Coat Weight"].default_value = 0.1
        b.inputs["Coat Roughness"].default_value = 0.25    # a mirror coat turned every edge the low moon grazes into a white bar
        dim = N.new("ShaderNodeVectorMath"); dim.operation = "SCALE"; dim.inputs["Scale"].default_value = 0.75
        L.new(col, dim.inputs[0]); L.new(dim.outputs[0], b.inputs["Base Color"])
    sh = b.outputs[0]
    if kind in ("leaves", "plant"):
        L.new(alpha, b.inputs["Alpha"])
        tr = N.new("ShaderNodeBsdfTranslucent"); L.new(col, tr.inputs["Color"])
        mx = N.new("ShaderNodeMixShader"); mx.inputs[0].default_value = 0.22 if kind == "plant" else 0.1
        L.new(sh, mx.inputs[1]); L.new(tr.outputs[0], mx.inputs[2])
        tp = N.new("ShaderNodeBsdfTransparent"); m2 = N.new("ShaderNodeMixShader")
        L.new(alpha, m2.inputs[0]); L.new(tp.outputs[0], m2.inputs[1]); L.new(mx.outputs[0], m2.inputs[2])
        sh = m2.outputs[0]
    g = N.new("ShaderNodeGroup"); g.node_tree = FOG
    L.new(sh, g.inputs[0])
    o = N.new("ShaderNodeOutputMaterial"); L.new(g.outputs[0], o.inputs["Surface"])
    return m


def water_mat(name, spec):
    """Minecraft water: a see-through tinted sheet with a glossy, rippled surface on top."""
    tint = lin(spec["tint"])
    m, N, L = new_mat(name)
    wv = N.new("ShaderNodeGroup"); wv.node_tree = WAVES
    tx = N.new("ShaderNodeTexImage"); tx.image = image("water_still"); tx.interpolation = "Closest"
    tm = N.new("ShaderNodeMix"); tm.data_type = "RGBA"; tm.blend_type = "MULTIPLY"
    tm.inputs["Factor"].default_value = 1.0
    deep = spec["kind"] == "deepwater"
    tm.inputs["B"].default_value = (*(c * (0.22 if deep else 0.5) for c in tint), 1)
    L.new(tx.outputs["Color"], tm.inputs["A"])
    b = N.new("ShaderNodeBsdfPrincipled")
    L.new(tm.outputs["Result"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.035
    b.inputs["Specular IOR Level"].default_value = 0.5
    b.inputs["IOR"].default_value = 1.333
    L.new(wv.outputs[0], b.inputs["Normal"])
    sh = b.outputs[0]
    if not deep:
        tp = N.new("ShaderNodeBsdfTransparent")
        tp.inputs["Color"].default_value = (*(0.45 + 0.55 * c for c in tint), 1)
        lw = N.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = 0.3
        L.new(wv.outputs[0], lw.inputs["Normal"])
        fac = N.new("ShaderNodeMath"); fac.operation = "MULTIPLY_ADD"; fac.use_clamp = True
        fac.inputs[1].default_value = 0.5; fac.inputs[2].default_value = 0.45
        L.new(lw.outputs["Fresnel"], fac.inputs[0])
        mx = N.new("ShaderNodeMixShader")
        L.new(fac.outputs[0], mx.inputs[0]); L.new(tp.outputs[0], mx.inputs[1]); L.new(sh, mx.inputs[2])
        sh = mx.outputs[0]
    g = N.new("ShaderNodeGroup"); g.node_tree = FOG
    L.new(sh, g.inputs[0])
    o = N.new("ShaderNodeOutputMaterial"); L.new(g.outputs[0], o.inputs["Surface"])
    return m


def mesh_from_quads(name, v, uv, coll, attr=None):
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
    if attr is not None and np.any(attr > 1e-4):
        a = me.attributes.new("uwd", "FLOAT_VECTOR", "FACE")
        a.data.foreach_set("vector", np.ascontiguousarray(attr, np.float32).ravel())
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def collection(name):
    c = bpy.data.collections.new(name)
    SC.collection.children.link(c)
    return c


# =============================================================================
# the world (world.py): one mesh per group and material
# =============================================================================
DATA = WD.generate()
MATS = {name: block_mat(name, spec) for name, spec in WD.MATS.items()}
WORLD = collection("World")
nq = 0
for (group, mname), (v, uv, a) in DATA["meshes"].items():
    ob = mesh_from_quads(f"{group}_{mname}", v, uv, WORLD, a)
    ob.data.materials.append(MATS[mname])
    if WD.MATS[mname]["kind"] in ("water", "deepwater"):
        ob.visible_shadow = False                      # light reaches the river bed and the sea floor
    nq += len(v) // 4
log(f"world meshes: {len(DATA['meshes'])}, quads {nq}")
channel(WAVES, 'nodes["Time"].outputs[0].default_value', 0, 0.45 * TIMES)
X_END = TRACK.x_at(T.DURATION)
PATH = DATA["path"]
with open(os.path.join(os.path.dirname(OUT), "path_surface.json"), "w") as fh:   # the footsteps follow the same ground
    json.dump(PATH, fh)


def surface_at(x):
    k = "grass"
    for x0, kind in PATH:
        if x >= x0:
            k = kind
    return k


# =============================================================================
# clouds (vanilla cloud map, 12-block cells, 4 thick)
# =============================================================================
def cloud_layer():
    im = image("clouds")
    w, h = im.size
    px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
    mask = (px[..., :3].mean(-1) > 0.5) & (px[..., 3] > 0.5)
    cell, z0, thick = 12.0, 104.0, 4.0
    xs = np.arange(-960, 1800, cell)
    ys = np.arange(360, 1560, cell)
    a, b = np.meshgrid(np.arange(len(xs)), np.arange(len(ys)), indexing="ij")
    on = mask[(b + 40) % h, (a + 90) % w]
    verts, uvs = [], []
    scale = np.array([cell, cell, thick])
    for d, q in WD.DIRS.items():
        if d[2] != 0:
            sel = on
        else:
            nb = np.roll(on, (-d[0], -d[1]), axis=(0, 1))
            sel = on & ~nb
        ia, ib = np.nonzero(sel)
        org = np.stack([xs[ia], ys[ib], np.full(len(ia), z0)], -1)
        v = org[:, None, :] + (q * scale)[None]
        verts.append(v.reshape(-1, 3)); uvs.append(np.repeat(WD.QUAD_UV[None], len(ia), 0).reshape(-1, 2))
    ob = mesh_from_quads("Clouds", np.concatenate(verts).astype(np.float32),
                         np.concatenate(uvs).astype(np.float32), WORLD)
    m, N, L = new_mat("Cloud")
    bsdf = N.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.96, 0.97, 1.0, 1)
    bsdf.inputs["Roughness"].default_value = 1.0
    tr = N.new("ShaderNodeBsdfTranslucent"); tr.inputs["Color"].default_value = (0.95, 0.95, 1.0, 1)
    mx = N.new("ShaderNodeMixShader"); mx.inputs[0].default_value = 0.35
    L.new(bsdf.outputs[0], mx.inputs[1]); L.new(tr.outputs[0], mx.inputs[2])
    g = N.new("ShaderNodeGroup"); g.node_tree = FOG; L.new(mx.outputs[0], g.inputs[0])
    # the sky clears as night falls, so stars and the aurora are not hidden behind clouds
    op = N.new("ShaderNodeValue"); op.name = "Opacity"; op.outputs[0].default_value = 0.82
    tp = N.new("ShaderNodeBsdfTransparent"); cm = N.new("ShaderNodeMixShader")
    L.new(op.outputs[0], cm.inputs[0]); L.new(tp.outputs[0], cm.inputs[1]); L.new(g.outputs[0], cm.inputs[2])
    o = N.new("ShaderNodeOutputMaterial"); L.new(cm.outputs[0], o.inputs["Surface"])
    channel(m.node_tree, 'nodes["Opacity"].outputs[0].default_value', 0, 0.82 * (1 - sstep(48.5, 53.5, TIMES)))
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


def pose(t):
    v = T.speed(t)
    run = ss(3.5, 9.0, v)
    A = min(T.swing_amp(v), 0.92)
    ph = TRACK.phase_at(t)
    s = math.sin(2 * math.pi * ph)
    leg = A * s
    arm = min(A * (1.0 + 0.35 * run), 1.15)
    brake = ss(T.T_BRAKE, T.T_BRAKE + 0.8, t) * (1 - ss(T.T_STOP - 0.6, T.T_STOP + 0.2, t))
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
    step_l = 0.30 * math.sin(math.pi * min(1, max(0, (t - (T.T_BODY_TURN[0] + 0.05)) / 0.42)))
    step_r = 0.22 * math.sin(math.pi * min(1, max(0, (t - (T.T_BODY_TURN[0] + 0.40)) / 0.38)))
    tb = T.T_BREATH[0]
    tilt = 0.07 * ss(tb + 0.05, tb + 0.5, t) * (1 - ss(tb + 0.9, tb + 1.4, t))
    splay = 0.05 + 0.05 * run + 0.012 * breathe
    return {
        "root_loc": (TRACK.x_at(t), 0.5, bob + 0.004 * breathe + 0.015 * (step_l + step_r)),
        "root_rot": (0, 0, math.radians(body_w)),
        "torso": (lean, 0, -0.08 * run * s),
        "head": (-lean * 0.85 + 0.035 * run * math.sin(4 * math.pi * ph) - 0.01 * breathe, tilt, math.radians(head_yaw)),
        "arm_r": (arm * s, splay, 0),
        "arm_l": (-arm * s, -splay, 0),
        "leg_r": (-leg - step_r, 0.0, 0),
        "leg_l": (leg - step_l, 0.0, 0),
    }


P = [pose(t) for t in TIMES]
channels(ROOT_E, "location", [p["root_loc"] for p in P])
channels(ROOT_E, "rotation_euler", [p["root_rot"] for p in P])
for ob, k in [(TORSO, "torso"), (HEAD, "head"), (ARM_R, "arm_r"), (ARM_L, "arm_l"), (LEG_R, "leg_r"), (LEG_L, "leg_l")]:
    channels(ob, "rotation_euler", [p[k] for p in P])
log("player keyed")

# =============================================================================
# camera: locked side-on, follows him
# =============================================================================
FX = SC.collection
CAM_PATH = [T.camera(t, TRACK) for t in TIMES]
CAM_POS = np.array([c[0] for c in CAM_PATH])
CAM_ROT = np.radians(np.array([c[1] for c in CAM_PATH]))
RIG = empty("CamRig", coll=FX)                          # carries the camera position (snowfall follows it)
channels(RIG, "location", CAM_POS)
cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = T.LENS
cam_data.sensor_width = 36
cam_data.clip_start = 0.1
cam_data.clip_end = 6000
cam_data.dof.use_dof = True
cam_data.dof.focus_distance = T.CAM_DIST
cam_data.dof.aperture_fstop = 5.6
cam_data.dof.aperture_blades = 7
channel(cam_data, "lens", 0, [c[2] for c in CAM_PATH])
# focus on his head, wherever the camera is
head = np.stack([np.array([TRACK.x_at(t) for t in TIMES]), np.full(NF, 0.5), np.full(NF, 1.62)], -1)
channel(cam_data, "dof.focus_distance", 0, np.linalg.norm(head - CAM_POS, axis=1))
CAM = bpy.data.objects.new("Camera", cam_data)
FX.objects.link(CAM)
CAM.parent = RIG
# XYZ euler = Rz(yaw) Ry(roll about the view axis, which points along +Y) Rx(90 deg + pitch)
channels(CAM, "rotation_euler", np.stack([np.radians(90.0) + CAM_ROT[:, 0], -CAM_ROT[:, 2], CAM_ROT[:, 1]], -1))
SC.camera = CAM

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


SUN_COLOR = interp_table([(-3, (1.0, 0.26, 0.10)), (0, (1.0, 0.36, 0.15)), (3, (1.0, 0.52, 0.26)),
                          (7, (1.0, 0.70, 0.45)), (14, (1.0, 0.84, 0.66)), (25, (1.0, 0.93, 0.83)),
                          (45, (1.0, 0.97, 0.93))], SUN_EL)
SUN_POWER = 5.0 * (0.30 + 0.70 * sstep(2, 30, SUN_EL)) * sstep(-1.2, 2.5, SUN_EL)

sun_data = bpy.data.lights.new("Sun", "SUN")
sun_data.angle = math.radians(1.1)
SUN = bpy.data.objects.new("Sun", sun_data)
FX.objects.link(SUN)
SUN.rotation_mode = "QUATERNION"
channels(SUN, "rotation_quaternion", quats_facing(SUN_D))
channel(sun_data, "energy", 0, SUN_POWER)
channels(sun_data, "color", SUN_COLOR)

moon_data = bpy.data.lights.new("Moon", "SUN")
moon_data.angle = math.radians(1.5)
moon_data.color = (0.58, 0.70, 1.0)
MOON = bpy.data.objects.new("Moon", moon_data)
FX.objects.link(MOON)
MOON.rotation_mode = "QUATERNION"
channels(MOON, "rotation_quaternion", quats_facing(MOON_D))
# the moon only takes over once the blue hour is gone: at dusk the exposure is ~6 stops up and a
# low moon would turn every face it grazes into a white bar
MOON_POWER = 3.5 * sstep(-1.0, 5.0, MOON_EL) * sstep(52.0, 55.0, TIMES)
channel(moon_data, "energy", 0, MOON_POWER)

# cool fill from beside the camera: moonlight bouncing off the snow onto him at night.
# A soft spot aimed at his chest, so his face reads but the snow at our feet stays dark.
fill_data = bpy.data.lights.new("SnowBounce", "SPOT")
fill_data.shadow_soft_size = 0.8
fill_data.spot_size = math.radians(34)
fill_data.spot_blend = 0.9
fill_data.color = (0.62, 0.74, 1.0)
FILL = bpy.data.objects.new("SnowBounce", fill_data)
FX.objects.link(FILL)
chest = np.array([T.chest(t, TRACK) for t in TIMES])
fill_pos = np.array([T.fill_pos(t, TRACK) for t in TIMES])
channels(FILL, "location", fill_pos)
FILL.rotation_mode = "QUATERNION"
channels(FILL, "rotation_quaternion", quats_facing(fill_pos - chest))
FILL.visible_camera = False
FILL.visible_glossy = False
FILL.light_linking.receiver_collection = CHAR      # it lights him only: no bright pool on the snow
# colour of the light the snow throws back: white by day, amber at sunset, blue under the moon
fill_col = np.stack([np.interp(TIMES, [0, 5, 44, 47.3, 50.3, 53.3, 60], c) for c in (
    [1.0, 1.0, 1.0, 1.0, 0.85, 0.62, 0.62], [0.86, 0.95, 0.95, 0.80, 0.78, 0.74, 0.74],
    [0.72, 0.88, 0.88, 0.64, 0.82, 1.0, 1.0])], -1)
channels(fill_data, "color", fill_col)
# energy: a placeholder here; calibrate.py keys it against the exposure (see T.FILL_SCREEN)
channel(fill_data, "energy", 0, 120.0 + 180.0 * sstep(49.0, 55.0, TIMES))


def sky_sprite(name, tex, core_deg, dist, dirs, power):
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
    L.new(tx.outputs["Color"], em.inputs["Color"]); L.new(st.outputs[0], em.inputs["Strength"])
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
    return ob


SUN_SPRITE = sky_sprite("SunSprite", "sun", 7.0, 4200.0, SUN_D, 60.0 * sstep(-2, 1, SUN_EL) * (0.55 + 0.45 * sstep(0, 20, SUN_EL)))
MOON_SPRITE = sky_sprite("MoonSprite", "full_moon", 6.0, 4000.0, MOON_D, 6.0 * sstep(47.5, 51.5, TIMES))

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
# the sky as a light: the camera and reflections see the physical sky, but the light it sheds on
# things is 60% desaturated and a fifth dimmer, so grass in morning shade stays green instead of
# turning teal under the blue dome (the sun does the warm work)
sky_bw = wn.new("ShaderNodeRGBToBW"); wl.new(sky_mul.outputs[0], sky_bw.inputs[0])
sky_soft = wn.new("ShaderNodeMix"); sky_soft.data_type = "RGBA"; sky_soft.inputs["Factor"].default_value = 0.6
wl.new(sky_mul.outputs[0], sky_soft.inputs["A"]); wl.new(sky_bw.outputs[0], sky_soft.inputs["B"])
sky_dim = wn.new("ShaderNodeVectorMath"); sky_dim.operation = "SCALE"; sky_dim.inputs["Scale"].default_value = 0.8
wl.new(sky_soft.outputs["Result"], sky_dim.inputs[0])
sky_lp = wn.new("ShaderNodeLightPath")
sky_seen = wn.new("ShaderNodeMath"); sky_seen.operation = "MAXIMUM"
wl.new(sky_lp.outputs["Is Camera Ray"], sky_seen.inputs[0]); wl.new(sky_lp.outputs["Is Glossy Ray"], sky_seen.inputs[1])
sky_out = wn.new("ShaderNodeMix"); sky_out.data_type = "RGBA"
wl.new(sky_seen.outputs[0], sky_out.inputs["Factor"])
wl.new(sky_dim.outputs[0], sky_out.inputs["A"]); wl.new(sky_mul.outputs[0], sky_out.inputs["B"])
sep = wn.new("ShaderNodeSeparateXYZ"); wl.new(nrm.outputs[0], sep.inputs[0])
zr = wn.new("ShaderNodeMapRange"); zr.inputs["From Min"].default_value = 0.0; zr.inputs["From Max"].default_value = 0.55
wl.new(sep.outputs["Z"], zr.inputs["Value"])
grad = wn.new("ShaderNodeMix"); grad.data_type = "RGBA"
grad.inputs["A"].default_value = (0.0060, 0.0095, 0.022, 1)  # horizon
grad.inputs["B"].default_value = (0.0010, 0.0020, 0.0065, 1) # zenith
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
wl.new(sky_out.outputs["Result"], add1.inputs[0]); wl.new(night_mul.outputs[0], add1.inputs[1])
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
channel(WT, 'nodes["SkyStrength"].outputs[0].default_value', 0, 0.045 * np.ones(NF))
channel(WT, 'nodes["Night"].outputs[0].default_value', 0, NIGHT)
channel(WT, 'nodes["Stars"].outputs[0].default_value', 0, 0.9 * sstep(50.5, 55.0, TIMES))
channel(WT, 'nodes["Aurora"].outputs[0].default_value', 0, 0.12 * sstep(52.5, 57.0, TIMES))
channel(WT, 'nodes["AuroraTime"].outputs[0].default_value', 0, 0.06 * TIMES)

FOG_COL = interp_table([(0, (0.80, 0.62, 0.52)), (3, (0.75, 0.70, 0.68)), (8, (0.62, 0.72, 0.88)),
                        (30, (0.62, 0.74, 0.92)), (40, (0.80, 0.70, 0.55)), (45, (0.85, 0.55, 0.40)),
                        (47.5, (0.55, 0.38, 0.42)), (50, (0.20, 0.17, 0.28)), (53, (0.05, 0.06, 0.11)),
                        (60, (0.022, 0.030, 0.062))], TIMES)
channels(FOG, 'nodes["FogColor"].outputs[0].default_value', np.concatenate([FOG_COL, np.ones((NF, 1))], 1))
channel(FOG, 'nodes["Density"].outputs[0].default_value', 0, np.interp(TIMES, [0, 6, 30, 44, 50, 56, 60], [1 / 450, 1 / 650, 1 / 700, 1 / 600, 1 / 480, 1 / 400, 1 / 380]))

EXPOSURE = np.interp(TIMES, [0, 44, 48, 51, 54, 60], [-0.4, -0.4, 0.3, 1.5, 2.6, 2.85])  # calibrate.py rekeys
channel(SC, "view_settings.exposure", 0, EXPOSURE)
log("lighting keyed")

# =============================================================================
# canopy shade: in the dark forest and the pale garden the crowns close over the path. A plane
# above the trees, seen only by shadow and diffuse rays, throws blocky dappled shade on him and
# the ground in front of him (the trees behind the path shade themselves).
# =============================================================================
def canopy_mat(name, cov, x0, x1, fade=10.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    for n in list(N):
        N.remove(n)

    def math(op, a, b, clamp=False):
        n = N.new("ShaderNodeMath"); n.operation = op; n.use_clamp = clamp
        for i, x in enumerate((a, b)):
            if isinstance(x, (int, float)):
                n.inputs[i].default_value = x
            else:
                L.new(x, n.inputs[i])
        return n.outputs[0]

    geo = N.new("ShaderNodeNewGeometry")
    cell = N.new("ShaderNodeVectorMath"); cell.operation = "SNAP"; cell.inputs[1].default_value = (1.0, 1.0, 1.0)
    L.new(geo.outputs["Position"], cell.inputs[0])
    white = N.new("ShaderNodeTexWhiteNoise"); white.noise_dimensions = "3D"
    L.new(cell.outputs[0], white.inputs["Vector"])
    clump = N.new("ShaderNodeTexNoise"); clump.noise_dimensions = "3D"
    clump.inputs["Scale"].default_value = 0.16; clump.inputs["Detail"].default_value = 1.0
    L.new(cell.outputs[0], clump.inputs["Vector"])
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(geo.outputs["Position"], sep.inputs[0])
    f_in = math("DIVIDE", math("SUBTRACT", sep.outputs["X"], x0), fade, clamp=True)
    f_out = math("DIVIDE", math("SUBTRACT", x1, sep.outputs["X"]), fade, clamp=True)
    local = math("ADD", cov, math("MULTIPLY", math("SUBTRACT", clump.outputs["Fac"], 0.5), 2.6))
    thr = math("MULTIPLY", math("MULTIPLY", local, f_in), f_out)
    solid = math("LESS_THAN", white.outputs["Value"], thr)
    dif = N.new("ShaderNodeBsdfDiffuse"); dif.inputs["Color"].default_value = (0.025, 0.04, 0.018, 1)
    tr = N.new("ShaderNodeBsdfTransparent")
    mx = N.new("ShaderNodeMixShader")
    L.new(solid, mx.inputs[0]); L.new(tr.outputs[0], mx.inputs[1]); L.new(dif.outputs[0], mx.inputs[2])
    o = N.new("ShaderNodeOutputMaterial"); L.new(mx.outputs[0], o.inputs["Surface"])
    return m


CANOPY_Z = 11.0
for cname, cov in (("dark_forest", 0.82), ("pale_garden", 0.72)):
    b = WD.BI_OF[cname]
    t_mid = 0.5 * (T.BIOMES[b][1] + T.BIOMES[b + 1][1])
    sd = np.array(T.sun_dir(t_mid))
    ox, oy = CANOPY_Z * sd[0] / sd[2], CANOPY_Z * sd[1] / sd[2]    # where the shade lands = plane - (ox, oy)
    gx0, gx1 = float(WD.BORDERS[b]) - 4.0, float(WD.BORDERS[b + 1]) + 4.0   # ground to shade, with the fades
    if cname == "dark_forest":
        gx0 -= 4.0                                                  # step into the shade a little before the trees
    px0, px1 = gx0 + ox, gx1 + ox
    py0, py1 = -12.0 + oy, 7.0 + oy                               # the sun swings while he is in there
    me = bpy.data.meshes.new(f"Canopy_{cname}")
    me.from_pydata([(px0, py0, CANOPY_Z), (px1, py0, CANOPY_Z), (px1, py1, CANOPY_Z), (px0, py1, CANOPY_Z)],
                   [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new(f"Canopy_{cname}", me)
    me.materials.append(canopy_mat(f"Canopy_{cname}", cov, px0, px1))
    FX.objects.link(ob)
    ob.visible_camera = False
    ob.visible_glossy = False
    ob.visible_transmission = False
    ob.visible_volume_scatter = False
    log(f"canopy over {cname}: x {px0:.0f}..{px1:.0f}, y {py0:.0f}..{py1:.0f}")

# =============================================================================
# falling things: cherry petals in the grove, snow at the end (geometry nodes,
# a box of flakes that wraps around the camera)
# =============================================================================
def simple_mat(name, color, emit=0.0, alpha=1.0):
    m, N, L = new_mat(name)
    b = N.new("ShaderNodeBsdfPrincipled")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = 0.6
    b.inputs["Alpha"].default_value = alpha
    if emit:
        b.inputs["Emission Color"].default_value = (*color, 1)
        b.inputs["Emission Strength"].default_value = emit
    o = N.new("ShaderNodeOutputMaterial"); L.new(b.outputs[0], o.inputs["Surface"])
    return m


def falling_field(name, count, mat, size, fall, drift, sway, flat, seed):
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    box = Vector((90.0, 64.0, 28.0))
    pts = N.new("GeometryNodePoints"); pts.inputs["Count"].default_value = count
    rp = N.new("FunctionNodeRandomValue"); rp.data_type = "FLOAT_VECTOR"
    rp.inputs[0].default_value = (0, 0, 0); rp.inputs[1].default_value = box
    rp.inputs["Seed"].default_value = seed
    L.new(rp.outputs[0], pts.inputs["Position"])

    def rnd_f(s, lo, hi):
        r = N.new("FunctionNodeRandomValue"); r.data_type = "FLOAT"
        r.inputs["Min"].default_value = lo; r.inputs["Max"].default_value = hi; r.inputs["Seed"].default_value = seed + s
        return r.outputs[0]

    def mth(op, a, b=None):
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
    fallv = mth("MULTIPLY", tm, rnd_f(7, *fall))
    sway_x = mth("MULTIPLY", mth("SINE", mth("ADD", mth("MULTIPLY", tm, rnd_f(9, 0.6, 1.4)), rnd_f(11, 0, 6.28))), sway)
    drift_x = mth("ADD", mth("MULTIPLY", tm, drift), sway_x)
    comb = N.new("ShaderNodeCombineXYZ")
    L.new(drift_x, comb.inputs[0]); L.new(mth("MULTIPLY", fallv, -1.0), comb.inputs[2])
    pos = N.new("GeometryNodeInputPosition")
    oi = N.new("GeometryNodeObjectInfo"); oi.inputs["Object"].default_value = RIG
    boxmin = N.new("ShaderNodeVectorMath"); boxmin.operation = "ADD"
    L.new(oi.outputs["Location"], boxmin.inputs[0]); boxmin.inputs[1].default_value = (-45.0, 2.5, -4.0)
    world_p = N.new("ShaderNodeVectorMath"); world_p.operation = "ADD"
    L.new(pos.outputs[0], world_p.inputs[0]); L.new(comb.outputs[0], world_p.inputs[1])
    rel = N.new("ShaderNodeVectorMath"); rel.operation = "SUBTRACT"
    L.new(world_p.outputs[0], rel.inputs[0]); L.new(boxmin.outputs[0], rel.inputs[1])
    wrap = N.new("ShaderNodeVectorMath"); wrap.operation = "WRAP"
    L.new(rel.outputs[0], wrap.inputs[0]); wrap.inputs[1].default_value = box; wrap.inputs[2].default_value = (0, 0, 0)
    fin = N.new("ShaderNodeVectorMath"); fin.operation = "ADD"
    L.new(wrap.outputs[0], fin.inputs[0]); L.new(boxmin.outputs[0], fin.inputs[1])
    setp = N.new("GeometryNodeSetPosition")
    L.new(pts.outputs[0], setp.inputs["Geometry"]); L.new(fin.outputs[0], setp.inputs["Position"])
    if flat:
        shape = N.new("GeometryNodeMeshGrid")
        shape.inputs["Size X"].default_value = 1.0; shape.inputs["Size Y"].default_value = 1.0
        shape.inputs["Vertices X"].default_value = 2; shape.inputs["Vertices Y"].default_value = 2
    else:
        shape = N.new("GeometryNodeMeshCube"); shape.inputs["Size"].default_value = (1, 1, 1)
    dens = N.new("ShaderNodeValue"); dens.name = "Density"; dens.outputs[0].default_value = 1.0
    gate = mth("LESS_THAN", rnd_f(13, 0, 1), dens.outputs[0])
    scl = mth("MULTIPLY", gate, rnd_f(17, *size))
    rr = N.new("FunctionNodeRandomValue"); rr.data_type = "FLOAT_VECTOR"
    rr.inputs[0].default_value = (0, 0, 0); rr.inputs[1].default_value = (6.28, 6.28, 6.28); rr.inputs["Seed"].default_value = seed + 19
    spin = N.new("ShaderNodeVectorMath"); spin.operation = "ADD"           # petals tumble as they fall
    L.new(rr.outputs[0], spin.inputs[0])
    sp = N.new("ShaderNodeCombineXYZ")
    L.new(mth("MULTIPLY", tm, 2.1 if flat else 0.0), sp.inputs[0]); L.new(mth("MULTIPLY", tm, 1.3 if flat else 0.0), sp.inputs[1])
    L.new(sp.outputs[0], spin.inputs[1])
    inst = N.new("GeometryNodeInstanceOnPoints")
    L.new(setp.outputs[0], inst.inputs["Points"]); L.new(shape.outputs["Mesh"], inst.inputs["Instance"])
    L.new(scl, inst.inputs["Scale"]); L.new(spin.outputs[0], inst.inputs["Rotation"])
    real = N.new("GeometryNodeRealizeInstances"); L.new(inst.outputs[0], real.inputs["Geometry"])
    sm = N.new("GeometryNodeSetMaterial"); sm.inputs["Material"].default_value = mat
    L.new(real.outputs[0], sm.inputs["Geometry"]); L.new(sm.outputs[0], go.inputs[0])
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name + "Base"))
    FX.objects.link(ob)
    mod = ob.modifiers.new(name, "NODES")
    mod.node_group = ng
    ob.visible_shadow = False
    return ng


flake_mat = simple_mat("Flake", (0.95, 0.97, 1.0), emit=0.06)
SNOW_NG = falling_field("Snowfall", 10000, flake_mat, (0.02, 0.045), (0.9, 1.7), 0.8, 0.35, False, 3)
channel(SNOW_NG, 'nodes["Density"].outputs[0].default_value', 0,
        0.25 * sstep(49.5, 51.5, TIMES) + 0.35 * sstep(52.0, 55.0, TIMES) + 0.4 * sstep(55.0, 57.5, TIMES))
petal_mat = simple_mat("Petal", (0.95, 0.55, 0.72), emit=0.02)
PETAL_NG = falling_field("Petals", 2600, petal_mat, (0.05, 0.085), (0.35, 0.7), 1.1, 0.6, True, 23)
cb = WD.BORDERS
t_in, t_out = T.BIOMES[WD.BI_OF["cherry"]][1], T.BIOMES[WD.BI_OF["cherry"] + 1][1]
channel(PETAL_NG, 'nodes["Density"].outputs[0].default_value', 0,
        sstep(t_in - 1.2, t_in + 0.4, TIMES) * (1 - sstep(t_out - 0.3, t_out + 0.9, TIMES)))
log("falling petals and snow ready")

# =============================================================================
# what his feet kick up (by the ground under them), and cold breath at the end
# =============================================================================
part_rng = random.Random(77)


def pool(name, count, mat, size=1.0):
    cube_v, cube_uv = [], []
    for d, q in WD.DIRS.items():
        cube_v += list((q - 0.5) * size)
        cube_uv += list(WD.QUAD_UV)
    obj = mesh_from_quads(name + "_src", np.array(cube_v, np.float32), np.array(cube_uv, np.float32), FX)
    obj.data.materials.append(mat)
    obs = [obj] + [obj.copy() for _ in range(count - 1)]
    for o in obs[1:]:
        FX.objects.link(o)
    for i, o in enumerate(obs):
        o.name = f"{name}{i:02d}"
    return obs


def emit(obs, spawns):
    """spawns: (t0, life, pos0, vel, size, spin, gravity, grow). Keys only the frames where a
    slot is alive (scale 0 on both sides), so a 60 s film stays light."""
    n = len(obs)
    keys = [dict() for _ in range(n)]
    free = [0.0] * n
    for (t0, life, p0, vel, size, spin, grav, grow) in sorted(spawns, key=lambda s: s[0]):
        slot = min(range(n), key=lambda k: free[k])
        if free[slot] > t0:
            continue
        free[slot] = t0 + life + 3.0 / T.FPS
        i0 = int(math.ceil(t0 * T.FPS))
        last = np.array(p0, float)
        if i0 - 1 >= 0:
            keys[slot][i0 - 1] = (last.copy(), 0.0, np.zeros(3))
        for i in range(i0, min(NF, i0 + int(life * T.FPS) + 2)):
            tt = i / T.FPS - t0
            if tt > life:
                keys[slot][i] = (last.copy(), 0.0, np.zeros(3))
                continue
            p = np.array(p0) + np.array(vel) * tt + np.array([0, 0, -0.5 * grav * tt * tt])
            if p[2] < 0.03 and grav > 0:
                p[2] = 0.03
            fade = 1 - ss(life * 0.55, life, tt)
            keys[slot][i] = (p, size * fade * (1 + grow * tt), np.array(spin) * tt)
            last = p
    for k, o in enumerate(obs):
        fr = sorted(keys[k])
        if not fr:
            o.hide_render = True
            continue
        frames = np.array(fr) + 1
        loc = np.array([keys[k][f][0] for f in fr])
        scl = np.array([keys[k][f][1] for f in fr])
        rot = np.array([keys[k][f][2] for f in fr])
        for c in range(3):
            channel_at(o, "location", c, frames, loc[:, c])
            channel_at(o, "scale", c, frames, scl)
            channel_at(o, "rotation_euler", c, frames, rot[:, c])


KICK_MAT = {"snow": MATS["snow"], "sand": MATS["sand"], "grass": MATS["dirt"], "mud": MATS["mud"]}
kicks = {k: [] for k in KICK_MAT}
for (tf, legi) in TRACK.footfalls():
    v = T.speed(tf)
    run = ss(3.0, 9.0, v)
    brake = ss(T.T_BRAKE, T.T_BRAKE + 0.5, tf) * (1 - ss(T.T_STOP - 0.3, T.T_STOP, tf))
    kind = surface_at(TRACK.x_at(tf))
    if kind not in KICK_MAT or (v < 2.8 and brake < 0.1):
        continue
    amount = {"snow": 1.0, "sand": 0.9, "grass": 0.35, "mud": 0.6}[kind]
    count = int(round((2 + 4 * run + 5 * brake) * amount))
    fx = TRACK.x_at(tf) + (0.12 if brake > 0.1 else -0.05)
    fy = 0.5 + (-2 if legi == 0 else 2) * PX
    for _ in range(count):
        if brake > 0.1:
            vel = (v * part_rng.uniform(0.7, 1.15), part_rng.uniform(-0.8, 0.8), part_rng.uniform(0.6, 1.8))
        else:
            vel = (v * part_rng.uniform(0.0, 0.35), part_rng.uniform(-0.6, 0.6), part_rng.uniform(1.0, 2.6) * (0.6 + 0.4 * run))
        sz = part_rng.uniform(0.045, 0.09) * (0.7 if kind == "grass" else 1.0)
        kicks[kind].append((tf, part_rng.uniform(0.35, 0.6), (fx + part_rng.uniform(-0.1, 0.1), fy + part_rng.uniform(-0.08, 0.08), 0.05),
                            vel, sz, [part_rng.uniform(-14, 14) for _ in range(3)], 11.0, 0.0))
for kind, spawns in kicks.items():
    if spawns:
        emit(pool("Kick_" + kind, 40, KICK_MAT[kind]), spawns)

breath_mat = simple_mat("Breath", (0.92, 0.95, 1.0), emit=0.05, alpha=0.3)
mouth = (X_END, 0.5 - 4.6 * PX, (12 + 12 + 2.2) * PX)
puffs = []
for tb in T.T_BREATH:
    for k in range(16):
        puffs.append((tb + k * 0.025, part_rng.uniform(0.7, 1.05), mouth,
                      (part_rng.uniform(-0.16, 0.16), -part_rng.uniform(0.45, 0.8), part_rng.uniform(0.12, 0.3)),
                      part_rng.uniform(0.022, 0.038), [part_rng.uniform(-2, 2) for _ in range(3)], 0.0, 1.3))
emit(pool("Breath", 32, breath_mat), puffs)
log("particles keyed:", {k: len(v) for k, v in kicks.items()}, len(puffs), "breath")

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
c.samples = 32                     # set per job by render.py --samples; the denoiser carries the rest
c.use_adaptive_sampling = True
c.adaptive_threshold = 0.02
c.use_denoising = True
c.denoiser = "OPENIMAGEDENOISE"
c.denoising_prefilter = "ACCURATE"
c.max_bounces = 8
c.diffuse_bounces = 3
c.glossy_bounces = 3
c.transmission_bounces = 4
c.transparent_max_bounces = 32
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
    # greens that drift teal under sky light are nudged back toward Minecraft's yellow-green
    hc = comp.nodes.new("CompositorNodeHueCorrect")
    hcurve = hc.mapping.curves[0]
    shift = {0.375: -8, 0.4167: -17, 0.4444: -20, 0.4722: -13, 0.5: -2}      # hue (0..1) -> degrees
    for p in hcurve.points:
        if round(p.location[0], 4) in shift:
            p.location = (p.location[0], 0.5 + shift.pop(round(p.location[0], 4)) / 360.0)
    for x, d in shift.items():
        hcurve.points.new(x, 0.5 + d / 360.0)
    hcurve.points.new(0.3333, 0.5)
    hc.mapping.update()
    comp.links.new(rl.outputs["Image"], hc.inputs["Image"])
    comp.links.new(hc.outputs["Image"], gl.inputs["Image"])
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

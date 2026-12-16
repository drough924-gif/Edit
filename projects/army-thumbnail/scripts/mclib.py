"""A small Minecraft-in-Blender toolkit used by build_scene.py.

Box-UV models (players, armour, banners), extruded item sprites (swords),
voxel structures with hidden-face culling, and the materials that go with them.
All model geometry is built in Minecraft pixel units and scaled at the end.
"""
import math
import os

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
TEX = os.path.join(ROOT, "assets", "mc", "textures")
GEN = os.path.join(ROOT, "out", "tex")          # textures composed at build time (banners, ...)

PX = 0.9375 / 16      # one player-model pixel in metres (players are drawn at 15/16 scale)
BPX = 1.0 / 16        # one block/banner pixel in metres

# Minecraft dye colours (DyeColor.textureDiffuseColor), sRGB
DYE = {
    "white": 0xF9FFFE, "orange": 0xF9801D, "magenta": 0xC74EBD, "light_blue": 0x3AB3DA,
    "yellow": 0xFED83D, "lime": 0x80C71F, "pink": 0xF38BAA, "gray": 0x474F52,
    "light_gray": 0x9D9D97, "cyan": 0x169C9C, "purple": 0x8932B8, "blue": 0x3C44AA,
    "brown": 0x835432, "green": 0x5E7C16, "red": 0xB02E26, "black": 0x1D1D21,
}


def srgb(hexcol):
    return ((hexcol >> 16) & 255) / 255.0, ((hexcol >> 8) & 255) / 255.0, (hexcol & 255) / 255.0


def lin(c):
    c = np.asarray(c, float)
    return tuple(np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4))


def dye_lin(name):
    return lin(srgb(DYE[name]))


# =============================================================================
# images
# =============================================================================
_IMG = {}


def image(path, linear=False):
    """Load a texture (relative to assets/mc/textures, or absolute) once."""
    if path not in _IMG:
        p = path if os.path.isabs(path) else os.path.join(TEX, path)
        im = bpy.data.images.load(p, check_existing=True)
        im.alpha_mode = "STRAIGHT"
        if linear:
            im.colorspace_settings.name = "Non-Color"
        _IMG[path] = im
    return _IMG[path]


def read_rgba(path):
    """PNG -> uint8 (h, w, 4), top row first. Uses Blender's loader (no Pillow in Blender's Python)."""
    p = path if os.path.isabs(path) else os.path.join(TEX, path)
    im = bpy.data.images.load(p, check_existing=False)
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)          # byte images: raw (sRGB-encoded, straight alpha) values / 255
    bpy.data.images.remove(im)
    return (px.reshape(h, w, 4)[::-1] * 255 + 0.5).astype(np.uint8)


def write_png(arr, name):
    os.makedirs(GEN, exist_ok=True)
    p = os.path.join(GEN, name)
    h, w = arr.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=True)
    im.pixels.foreach_set((np.asarray(arr, np.float32)[::-1] / 255.0).ravel())
    im.filepath_raw = p
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)
    return p


# =============================================================================
# materials
# =============================================================================
class Look:
    """Shared shader bits: the aerial-perspective group, set up once the sky exists."""
    atmos = None


def new_mat(name):
    m = bpy.data.materials.new(name)
    # nothing in this scene is a real light source except the lamps: keep emission out of light sampling
    m.cycles.emission_sampling = "NONE"
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return m, nt.nodes, nt.links


def tex_node(N, img, interp="Closest", ext="EXTEND"):
    t = N.new("ShaderNodeTexImage")
    t.image = img
    t.interpolation = interp
    t.extension = ext
    return t


def mix_rgb(N, L, a, b, fac, blend="MIX"):
    m = N.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = blend
    if isinstance(fac, (int, float)):
        m.inputs["Factor"].default_value = fac
    else:
        L.new(fac, m.inputs["Factor"])
    for sock, val in (("A", a), ("B", b)):
        if isinstance(val, tuple):
            m.inputs[sock].default_value = (*val[:3], 1.0)
        else:
            L.new(val, m.inputs[sock])
    return m.outputs["Result"]


def glint_emission(N, L, strength, scale=0.5, rot_deg=10.0, offset=(0.13, 0.41), tint=(1, 1, 1),
                   texture="misc/enchanted_glint_item.png", mask=None):
    """Minecraft's enchantment glint: an additive, scrolling purple texture in UV space.
    mask: optional alpha socket; the glint only shows where the surface exists."""
    uv = N.new("ShaderNodeUVMap")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (*offset, 0)
    mp.inputs["Rotation"].default_value = (0, 0, math.radians(rot_deg))
    mp.inputs["Scale"].default_value = (scale, scale, 1)
    L.new(uv.outputs["UV"], mp.inputs["Vector"])
    gt = tex_node(N, image(texture), interp="Linear", ext="REPEAT")
    L.new(mp.outputs["Vector"], gt.inputs["Vector"])
    em = N.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    col = mix_rgb(N, L, gt.outputs["Color"], tint, 1.0, "MULTIPLY")
    if mask is not None:
        col = mix_rgb(N, L, (0, 0, 0), col, mask)
    L.new(col, em.inputs["Color"])
    return em.outputs[0]


def finish(N, L, shader, fog=True):
    if fog and Look.atmos is not None:
        g = N.new("ShaderNodeGroup")
        g.node_tree = Look.atmos
        L.new(shader, g.inputs[0])
        shader = g.outputs[0]
    o = N.new("ShaderNodeOutputMaterial")
    L.new(shader, o.inputs["Surface"])


def pixel_mat(name, img, tint=None, rough=0.8, spec=0.3, alpha=False, overlay=None, overlay_tint=None,
              emission=0.0, emission_tint=(1, 1, 1), glint=0.0, glint_tex="misc/enchanted_glint_item.png",
              glint_scale=0.5, metallic=0.0, coat=0.0, fog=True, force_opaque=False, sheen=0.0, ext="EXTEND"):
    """Nearest-filtered texture material: blocks, skins, armour, items."""
    m, N, L = new_mat(name)
    t = tex_node(N, img, ext=ext)
    col = t.outputs["Color"]
    a = t.outputs["Alpha"]
    if tint:
        col = mix_rgb(N, L, col, tuple(tint), 1.0, "MULTIPLY")
    if overlay is not None:  # e.g. the grass-side fringe or leather details: tinted, alpha-blended on top
        t2 = tex_node(N, overlay)
        oc = t2.outputs["Color"]
        if overlay_tint:
            oc = mix_rgb(N, L, oc, tuple(overlay_tint), 1.0, "MULTIPLY")
        col = mix_rgb(N, L, col, oc, t2.outputs["Alpha"])
        if alpha:
            mx = N.new("ShaderNodeMath"); mx.operation = "MAXIMUM"
            L.new(a, mx.inputs[0]); L.new(t2.outputs["Alpha"], mx.inputs[1])
            a = mx.outputs[0]
    b = N.new("ShaderNodeBsdfPrincipled")
    L.new(col, b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    b.inputs["Specular IOR Level"].default_value = spec
    b.inputs["Metallic"].default_value = metallic
    if coat:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = 0.12
    if sheen:
        b.inputs["Sheen Weight"].default_value = sheen
    if alpha and not force_opaque:
        L.new(a, b.inputs["Alpha"])
    sh = b.outputs[0]
    if emission:
        em = N.new("ShaderNodeEmission")
        L.new(mix_rgb(N, L, col, tuple(emission_tint), 1.0, "MULTIPLY"), em.inputs["Color"])
        em.inputs["Strength"].default_value = emission
        ad = N.new("ShaderNodeAddShader")
        L.new(sh, ad.inputs[0]); L.new(em.outputs[0], ad.inputs[1])
        sh = ad.outputs[0]
    if glint:
        g = glint_emission(N, L, glint, scale=glint_scale, texture=glint_tex,
                           mask=a if (alpha and not force_opaque) else None)
        ad = N.new("ShaderNodeAddShader")
        L.new(sh, ad.inputs[0]); L.new(g, ad.inputs[1])
        sh = ad.outputs[0]
    finish(N, L, sh, fog)
    return m


# =============================================================================
# meshes
# =============================================================================
def mesh_from_quads(name, v, uv, coll, mat_index=None, mats=()):
    """v: (4n,3) vertices, uv: (4n,2); every 4 consecutive vertices form one quad."""
    v = np.ascontiguousarray(v, np.float32)
    uv = np.ascontiguousarray(uv, np.float32)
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
    for m in mats:
        me.materials.append(m)
    if mat_index is not None:
        me.polygons.foreach_set("material_index", np.asarray(mat_index, np.int32))
    ob = bpy.data.objects.new(name, me)
    if coll is not None:
        coll.objects.link(ob)
    return ob


# =============================================================================
# box-UV models (entity models: players, armour, banners)
# =============================================================================
def box_quads(box, uvr, tw=64, th=64, inf=0.0, mirror=False, eps=0.02):
    """One Minecraft model cube. box = (x0,x1,y0,y1,z0,z1) around the bone pivot, model facing -Y.
    uvr = (u, v, W, H, D): texture origin and the cube size along x, z and y.
    Returns 24 vertices (6 quads) and their uvs."""
    x0, x1, y0, y1, z0, z1 = box
    u, v, W, H, D = uvr
    x0, x1, y0, y1, z0, z1 = x0 - inf, x1 + inf, y0 - inf, y1 + inf, z0 - inf, z1 + inf
    rects = {
        "top": (u + D, v, W, D), "bottom": (u + D + W, v, W, D),
        "right": (u, v + D, D, H), "front": (u + D, v + D, W, H),
        "left": (u + D + W, v + D, D, H), "back": (u + 2 * D + W, v + D, W, H),
    }
    quads = {
        "front": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
        "back": [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
        "right": [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
        "left": [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
        "top": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
        "bottom": [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],
    }
    V, T = [], []
    for f, q in quads.items():
        ru, rv, rw, rh = rects[f]
        corners = [(ru + eps, rv + rh - eps), (ru + rw - eps, rv + rh - eps),
                   (ru + rw - eps, rv + eps), (ru + eps, rv + eps)]
        uvq = [(cu / tw, 1.0 - cv / th) for cu, cv in corners]
        if mirror:  # mirror image of the cube (Minecraft's "mirror" flag): flip x, keep winding outward
            q = [(-p[0], p[1], p[2]) for p in q][::-1]
            uvq = uvq[::-1]
        V += q
        T += uvq
    return np.array(V, float), np.array(T, float)


def rot_xyz(rx, ry, rz):
    """Euler XYZ (radians) -> 3x3, applied X first (Blender's convention)."""
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def affine(R=None, t=(0, 0, 0)):
    M = np.eye(4)
    if R is not None:
        M[:3, :3] = R
    M[:3, 3] = t
    return M


def apply(M, V):
    return V @ M[:3, :3].T + M[:3, 3]


SKIN_BOXES = {  # bone: (box, base uv, overlay uv, overlay inflate)
    "head": ((-4, 4, -4, 4, 0, 8), (0, 0, 8, 8, 8), (32, 0, 8, 8, 8), 0.5),
    "body": ((-4, 4, -2, 2, 0, 12), (16, 16, 8, 12, 4), (16, 32, 8, 12, 4), 0.25),
    "arm_r": ((-2, 2, -2, 2, -10, 2), (40, 16, 4, 12, 4), (40, 32, 4, 12, 4), 0.25),
    "arm_l": ((-2, 2, -2, 2, -10, 2), (32, 48, 4, 12, 4), (48, 48, 4, 12, 4), 0.25),
    "leg_r": ((-2, 2, -2, 2, -12, 0), (0, 16, 4, 12, 4), (0, 32, 4, 12, 4), 0.25),
    "leg_l": ((-2, 2, -2, 2, -12, 0), (16, 48, 4, 12, 4), (0, 48, 4, 12, 4), 0.25),
}
# armour textures are 64x32 in the old layout; left limbs reuse the right ones, mirrored
ARMOR_OUTER = {"head": ((0, 0, 8, 8, 8), False), "body": ((16, 16, 8, 12, 4), False),
               "arm_r": ((40, 16, 4, 12, 4), False), "arm_l": ((40, 16, 4, 12, 4), True),
               "leg_r": ((0, 16, 4, 12, 4), False), "leg_l": ((0, 16, 4, 12, 4), True)}
ARMOR_INNER = {"body": ((16, 16, 8, 12, 4), False),
               "leg_r": ((0, 16, 4, 12, 4), False), "leg_l": ((0, 16, 4, 12, 4), True)}
BONES = {  # bone: (parent, pivot in parent space, px)
    "body": ("root", (0, 0, 12)), "head": ("body", (0, 0, 12)),
    "arm_r": ("body", (-6, 0, 10)), "arm_l": ("body", (6, 0, 10)),
    "leg_r": ("root", (-2, 0, 12)), "leg_l": ("root", (2, 0, 12)),
}


def bone_matrices(pose):
    """pose: {'yaw': deg, bone: (rx, ry, rz) deg}. Returns model-space 4x4 per bone (px units)."""
    M = {"root": affine(rot_xyz(0, 0, math.radians(pose.get("yaw", 0.0))))}
    for b in ("body", "head", "arm_r", "arm_l", "leg_r", "leg_l"):
        par, piv = BONES[b]
        r = [math.radians(a) for a in pose.get(b, (0, 0, 0))]
        M[b] = M[par] @ affine(rot_xyz(*r), piv)
    return M


def arm_angles(shoulder, target, rest=(0.0, -1.0, -9.0)):
    """Pitch/roll (deg) that point an arm from its shoulder pivot at a target (body space, px)."""
    d = np.array(target, float) - np.array(shoulder, float)
    d /= np.linalg.norm(d)
    r = np.array(rest, float); r /= np.linalg.norm(r)
    # solve R_y(b) R_x(a) r = d for the dominant rest axis (0,0,-1); small y offset ignored
    a = math.asin(max(-1.0, min(1.0, d[1])))
    b = math.atan2(-d[0], -d[2])
    return math.degrees(a), math.degrees(b)


# =============================================================================
# items: a 16x16 sprite extruded one pixel thick, as the game draws held items
# =============================================================================
def item_quads(path):
    """Returns vertices in sprite pixels (x right, z up, thickness along y, front face toward -y)."""
    a = read_rgba(path)
    h, w = a.shape[:2]
    on = a[..., 3] > 16
    V, T = [], []

    def uvc(i, j):  # centre of pixel (column i, row j)
        return ((i + 0.5) / w, 1.0 - (j + 0.5) / h)

    for j in range(h):
        for i in range(w):
            if not on[j, i]:
                continue
            x0, x1, z0, z1 = i, i + 1, h - 1 - j, h - j
            e = 0.02
            u0, u1, v0, v1 = (i + e) / w, (i + 1 - e) / w, 1 - (j + 1 - e) / h, 1 - (j + e) / h
            # front (-y) and back (+y)
            V += [(x0, -0.5, z0), (x1, -0.5, z0), (x1, -0.5, z1), (x0, -0.5, z1)]
            T += [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            V += [(x1, 0.5, z0), (x0, 0.5, z0), (x0, 0.5, z1), (x1, 0.5, z1)]
            T += [(u1, v0), (u0, v0), (u0, v1), (u1, v1)]
            c = uvc(i, j)
            if i == 0 or not on[j, i - 1]:      # -x side
                V += [(x0, 0.5, z0), (x0, -0.5, z0), (x0, -0.5, z1), (x0, 0.5, z1)]; T += [c] * 4
            if i == w - 1 or not on[j, i + 1]:  # +x side
                V += [(x1, -0.5, z0), (x1, 0.5, z0), (x1, 0.5, z1), (x1, -0.5, z1)]; T += [c] * 4
            if j == 0 or not on[j - 1, i]:      # top (+z)
                V += [(x0, -0.5, z1), (x1, -0.5, z1), (x1, 0.5, z1), (x0, 0.5, z1)]; T += [c] * 4
            if j == h - 1 or not on[j + 1, i]:  # bottom (-z)
                V += [(x0, 0.5, z0), (x1, 0.5, z0), (x1, -0.5, z0), (x0, -0.5, z0)]; T += [c] * 4
    return np.array(V, float), np.array(T, float)


SWORD_GRIP = np.array([3.0, 0.0, 3.0])       # where a hand holds a vanilla sword sprite (sprite px)
SWORD_POMMEL = np.array([1.5, 0.0, 1.5])
SWORD_AXIS = np.array([1.0, 0.0, 1.0]) / math.sqrt(2)   # handle -> tip, along the sprite diagonal


def orient(blade_dir, face_dir):
    """Rotation taking the sprite's blade axis to blade_dir and its front normal (-y) to face_dir."""
    b = np.array(blade_dir, float); b /= np.linalg.norm(b)
    n = np.array(face_dir, float); n -= b * n.dot(b); n /= np.linalg.norm(n)
    bs, ns = SWORD_AXIS, np.array([0.0, -1.0, 0.0])
    S = np.stack([bs, ns, np.cross(bs, ns)], 1)
    W = np.stack([b, n, np.cross(b, n)], 1)
    return W @ S.T


# =============================================================================
# humanoid assembly: one mesh, several materials
# =============================================================================
def humanoid(name, coll, pose, mats, skin_overlay=True, armor=True, item=None, scale=PX):
    """mats: dict with keys skin, skin_over, armor_outer, armor_inner, item (any may be None).
    item: dict(path=..., bone='arm_r'|'root', at=(px), blade=(dir), face=(dir), grip='grip'|'pommel', scale=0.85)."""
    M = bone_matrices(pose)
    order = [k for k in ("skin", "skin_over", "armor_outer", "armor_inner", "item") if mats.get(k)]
    slot = {k: i for i, k in enumerate(order)}
    Vs, Ts, Is = [], [], []

    def add(V, T, key):
        Vs.append(V); Ts.append(T); Is.append(np.full(len(V) // 4, slot[key]))

    for b, (box, uvb, uvo, inf) in SKIN_BOXES.items():
        V, T = box_quads(box, uvb)
        add(apply(M[b], V), T, "skin")
        if skin_overlay and "skin_over" in slot:
            V, T = box_quads(box, uvo, inf=inf)
            add(apply(M[b], V), T, "skin_over")
        if armor and "armor_outer" in slot and b in ARMOR_OUTER:
            uvr, mir = ARMOR_OUTER[b]
            V, T = box_quads(box, uvr, 64, 32, inf=1.0, mirror=mir)
            add(apply(M[b], V), T, "armor_outer")
        if armor and "armor_inner" in slot and b in ARMOR_INNER:
            uvr, mir = ARMOR_INNER[b]
            V, T = box_quads(box, uvr, 64, 32, inf=0.5, mirror=mir)
            add(apply(M[b], V), T, "armor_inner")
    if item and "item" in slot:
        V, T = item_quads(item["path"])
        R = orient(item["blade"], item["face"])
        anchor = SWORD_POMMEL if item.get("grip") == "pommel" else SWORD_GRIP
        V = (V - anchor) @ R.T * item.get("scale", 0.85) + np.array(item["at"], float)
        add(apply(M[item.get("bone", "arm_r")], V), T, "item")
    V = np.concatenate(Vs) * scale
    T = np.concatenate(Ts)
    I = np.concatenate(Is)
    return mesh_from_quads(name, V, T, coll, I, [mats[k] for k in order])


# =============================================================================
# voxels
# =============================================================================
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


class FaceSink:
    """Collects block faces per material key; one mesh object per key."""

    def __init__(self):
        self.v, self.t = {}, {}

    def add(self, key, pos, d, cell=1.0, rot=None, height=1.0):
        """pos: (n,3) block origins; d: face direction; cell: block size (LOD);
        rot: optional (n,) quarter turns of the texture (top faces); height: slab height."""
        pos = np.asarray(pos, float).reshape(-1, 3)
        if not len(pos):
            return
        q = DIRS[d].copy()
        q[:, :2] *= cell
        q[:, 2] *= height if cell == 1.0 else cell * height
        uv = np.repeat(QUAD_UV[None] * cell, len(pos), 0)
        if d[2] == 0 and height != 1.0:
            uv[:, :, 1] *= height
        if rot is not None:
            rot = np.asarray(rot) % 4
            idx = (np.arange(4)[None, :] + rot[:, None]) % 4
            uv = np.take_along_axis(uv, idx[..., None].repeat(2, -1), 1)
        self.v.setdefault(key, []).append((pos[:, None, :] + q[None]).reshape(-1, 3))
        self.t.setdefault(key, []).append(uv.reshape(-1, 2))

    def build(self, prefix, coll, mats):
        obs = []
        for key, vl in self.v.items():
            ob = mesh_from_quads(f"{prefix}_{key}", np.concatenate(vl), np.concatenate(self.t[key]), coll)
            ob.data.materials.append(mats[key])
            obs.append(ob)
        return obs

    def count(self):
        return sum(sum(len(a) for a in vl) for vl in self.v.values()) // 4

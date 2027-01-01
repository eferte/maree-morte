# build_assets.py - fabrique les modeles de Marée Mortelle avec Blender et ses extensions.
# Lancer : blender -b --python tools/build_assets.py -- <dossier assets>
import bpy, bmesh, sys, os, math, struct, random, traceback
import numpy as np
from mathutils import Euler, Matrix, Vector, noise

OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "assets"
os.makedirs(OUT, exist_ok=True)
ONLY = sys.argv[sys.argv.index("--") + 2:] if "--" in sys.argv else []
WHEELS = os.path.join(bpy.utils.user_resource("EXTENSIONS"), ".local", "lib", "python%d.%d" % sys.version_info[:2], "site-packages")
EXT = ["mpfb", "modular_tree", "archimesh", "antlandscape", "erosion_terrain_extension"]


def log(*a):
    print("ASSET", *a, flush=True)


def reset():
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials, bpy.data.curves):
        for b in list(coll):
            coll.remove(b)


def srgb8(c):
    out = []
    for v in c[:3]:
        v = max(0.0, min(1.0, v))
        s = 12.92 * v if v <= 0.0031308 else 1.055 * (v ** (1 / 2.4)) - 0.055
        out.append(int(round(s * 255)))
    return tuple(out)


def hexc(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


MATS = {}


def mat(h):
    if h in MATS and MATS[h].name in bpy.data.materials:
        return MATS[h]
    m = bpy.data.materials.new("c_" + h)
    r, g, b = hexc(h)
    lin = [((v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in (r, g, b)]
    m.diffuse_color = (*lin, 1.0)
    m["hex"] = h
    MATS[h] = m
    return m


def paint(obj, h):
    obj.data.materials.clear()
    obj.data.materials.append(mat(h))
    return obj


def active(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def apply_tf(obj):
    active(obj)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def decimate(obj, target):
    me = obj.data
    n = sum(len(p.vertices) - 2 for p in me.polygons)
    if n <= target:
        return
    active(obj)
    m = obj.modifiers.new("dec", "DECIMATE")
    m.ratio = target / n
    m.use_collapse_triangulate = True
    while obj.modifiers[0] != m:
        bpy.ops.object.modifier_move_up(modifier=m.name)
    bpy.ops.object.modifier_apply(modifier=m.name)


def flatten(objs):
    out = []
    for o in objs:
        if o.type not in ("MESH", "CURVE"):
            continue
        active(o)
        bpy.ops.object.convert(target="MESH")
        o = bpy.context.active_object
        out.append(o)
    return out


def fix_normals(obj):
    active(obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")


def box(name, size, loc, h, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    apply_tf(o)
    return paint(o, h)


def cyl(name, r1, r2, depth, loc, h, verts=8, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r1, radius2=r2, depth=depth, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    apply_tf(o)
    return paint(o, h)


def ico(name, r, loc, h, sub=1, scale=(1, 1, 1), jitter=0.0, seed=0):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=r, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    apply_tf(o)
    if jitter > 0:
        rnd = random.Random(seed)
        for v in o.data.vertices:
            v.co += Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))) * jitter
    return paint(o, h)


def collect(objs, double=False, recolor=None):
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    verts, tris = [], []
    for o in objs:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        base = len(verts)
        mw = o.matrix_world
        for v in me.vertices:
            verts.append(tuple(mw @ v.co))
        slots = [s.material for s in ev.material_slots]
        for lt in me.loop_triangles:
            m = slots[lt.material_index] if lt.material_index < len(slots) else None
            if m is None:
                col = (128, 128, 128)
            elif "hex" in m:
                col = hexc(m["hex"])
            else:
                col = srgb8(m.diffuse_color)
            tris.append([base + lt.vertices[0], base + lt.vertices[1], base + lt.vertices[2], col, (1 if (double or o.get("double")) else 0) | (int(o.get("layer", 0)) << 1)])
        ev.to_mesh_clear()
    if recolor:
        for t in tris:
            c = [sum(verts[i][k] for i in t[:3]) / 3 for k in range(3)]
            nc = recolor(c, t[3])
            if nc:
                t[3] = nc
    return verts, tris


def to_game(p):
    # Blender regarde vers -Y ; le jeu vers +X.
    return (-p[1], p[0], p[2])


def write_bsm(name, frames, tris, via):
    nv = len(frames[0])
    path = os.path.join(OUT, name + ".bsm")
    with open(path, "wb") as f:
        f.write(b"BSM1")
        f.write(struct.pack("<HHH", len(frames), nv, len(tris)))
        for fr in frames:
            assert len(fr) == nv
            for p in fr:
                g = to_game(p)
                f.write(struct.pack("<hhh", *[max(-32767, min(32767, int(round(c * 256)))) for c in g]))
        for t in tris:
            f.write(struct.pack("<HHHBBBB", t[0], t[1], t[2], t[3][0], t[3][1], t[3][2], t[4]))
    log(name, "verts", nv, "tris", len(tris), "frames", len(frames), "via", via)


def export_static(name, objs, via, double=False, recolor=None):
    v, t = collect(objs, double, recolor)
    write_bsm(name, [v], t, via)


def guarded(name, fn):
    if ONLY and name not in ONLY:
        return
    try:
        reset()
        MATS.clear()
        fn()
    except Exception:
        log(name, "ECHEC")
        traceback.print_exc()


# ---------------------------------------------------------------- zombies

SKIN = {"noye": ["8fb89a", "7aa488"], "coureur": ["a9bd7c", "93a86a"], "bouffi": ["b9c9cf", "a3b6c2"], "scaphandrier": ["c2b280", "a89866"]}
CLOTH = {
    "noye": {"pants": "3b4252", "shirt": "6b5a45", "shoe": "2a2622", "hair": "22261f"},
    "coureur": {"pants": "4a3b30", "shirt": "8a9a6a", "shoe": "76865a", "hair": "3a2a1a"},
    "bouffi": {"pants": "55606b", "shirt": "8fa3ad", "shoe": "3a4046", "hair": "b9c9cf"},
    "scaphandrier": {"pants": "9c8c5c", "shirt": "b3a373", "shoe": "5a4a2a", "hair": "b08d3c"},
}


def bone_rot(arm, name, axis, ang):
    pb = arm.pose.bones.get(name)
    if pb is None:
        return
    M = pb.matrix.copy()
    head = M.to_translation()
    pb.matrix = Matrix.Translation(head) @ Matrix.Rotation(ang, 4, axis) @ Matrix.Translation(-head) @ M
    bpy.context.view_layer.update()


def pose_walk(arm, ph, kind):
    for pb in arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()
    s, c = math.sin(ph), math.cos(ph)
    lean = {"noye": 0.22, "coureur": 0.45, "bouffi": 0.08, "scaphandrier": 0.12}[kind]
    stride = {"noye": 0.45, "coureur": 0.75, "bouffi": 0.3, "scaphandrier": 0.35}[kind]
    bone_rot(arm, "root", "Y", 0.09 * s)
    bone_rot(arm, "spine05", "X", -lean * 0.5)
    bone_rot(arm, "spine03", "X", -lean * 0.5)
    bone_rot(arm, "spine03", "Z", 0.12 * s)
    bone_rot(arm, "neck01", "Y", 0.35)
    bone_rot(arm, "head", "X", 0.2 + 0.1 * c)
    bone_rot(arm, "upperleg01.L", "X", stride * s)
    bone_rot(arm, "upperleg01.R", "X", -stride * s)
    bone_rot(arm, "lowerleg01.L", "X", 0.7 * max(0.0, c) * stride / 0.45)
    bone_rot(arm, "lowerleg01.R", "X", 0.7 * max(0.0, -c) * stride / 0.45)
    if kind == "coureur":
        bone_rot(arm, "upperarm01.L", "X", 0.6 - 0.9 * s)
        bone_rot(arm, "upperarm01.R", "X", 0.6 + 0.9 * s)
        bone_rot(arm, "lowerarm01.L", "X", -1.2)
        bone_rot(arm, "lowerarm01.R", "X", -1.2)
    else:
        bone_rot(arm, "upperarm01.L", "X", -1.25 + 0.15 * s)
        bone_rot(arm, "upperarm01.R", "X", -0.95 - 0.15 * s)
        bone_rot(arm, "upperarm01.L", "Y", 0.35)
        bone_rot(arm, "upperarm01.R", "Y", -0.35)
        bone_rot(arm, "lowerarm01.L", "X", -0.25 + 0.1 * c)
        bone_rot(arm, "lowerarm01.R", "X", -0.45 - 0.1 * c)


def make_zombie(kind, target):
    bpy.ops.mpfb.create_human()
    body = bpy.context.active_object
    bpy.ops.mpfb.add_standard_rig()
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    active(body)
    if body.data.shape_keys:
        try:
            bpy.ops.mpfb.bake_shapekeys()
        except Exception:
            pass
        if body.data.shape_keys:
            bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
    for m in list(body.modifiers):
        if m.type == "MASK":
            bpy.ops.object.modifier_apply(modifier=m.name)
    decimate(body, target)
    H = max(v.co.z for v in body.data.vertices)
    zmin = min(v.co.z for v in body.data.vertices)

    extra = []
    if kind == "bouffi":
        for v in body.data.vertices:
            t = (v.co.z - zmin) / (H - zmin)
            if abs(v.co.x) < 0.24:
                k = 1.0 + 0.75 * math.exp(-((t - 0.58) / 0.16) ** 2)
                v.co.x *= k
                v.co.y = (v.co.y - 0.02) * (k * 1.15) + 0.02
    if kind == "coureur":
        for v in body.data.vertices:
            v.co.x *= 0.9
            v.co.y *= 0.85
    if kind == "scaphandrier":
        head = arm.pose.bones["head"]
        hp = arm.matrix_world @ head.head
        helmet = ico("helmet", 0.19, (hp.x, hp.y - 0.02, hp.z + 0.1), "b08d3c", sub=1)
        port = cyl("port", 0.09, 0.09, 0.06, (hp.x, hp.y - 0.19, hp.z + 0.1), "2e4a55", verts=6, rot=(math.pi / 2, 0, 0))
        tank = box("tank", (0.2, 0.14, 0.4), (hp.x, hp.y + 0.2, hp.z - 0.35), "6a5a3a")
        for o, bn in ((helmet, "head"), (port, "head"), (tank, "spine02")):
            mw = o.matrix_world.copy()
            o.parent = arm
            o.parent_type = "BONE"
            o.parent_bone = bn if bn in arm.pose.bones else "head"
            bpy.context.view_layer.update()
            o.matrix_world = mw
            extra.append(o)

    def bone_seg(names):
        for nm in names:
            if nm in arm.pose.bones:
                pb = arm.pose.bones[nm]
                return arm.matrix_world @ pb.head, arm.matrix_world @ pb.tail, nm
        return None

    def seg_dist(p, a, b):
        ab = b - a
        t = max(0.0, min(1.0, (p - a).dot(ab) / max(1e-9, ab.dot(ab))))
        return (p - (a + ab * t)).length, a + ab * t

    def attach(o, bn):
        mw = o.matrix_world.copy()
        o.parent = arm
        o.parent_type = "BONE"
        o.parent_bone = bn if bn in arm.pose.bones else "head"
        bpy.context.view_layer.update()
        o.matrix_world = mw
        extra.append(o)

    grnd = random.Random({"noye": 11, "coureur": 23, "bouffi": 37, "scaphandrier": 51}[kind])
    bone_verts = set()
    stump = None
    if kind in ("noye", "coureur"):
        seg = bone_seg(["lowerarm01.L", "lowerarm.L", "forearm.L"])
        seg2 = bone_seg(["lowerarm02.L"])
        if seg:
            a, b, _ = seg
            if seg2:
                b = seg2[1]
            for v in body.data.vertices:
                d, q = seg_dist(v.co, a, b)
                if d < 0.085 and (v.co - a).length > 0.03:
                    v.co = q + (v.co - q) * 0.32
                    bone_verts.add(v.index)
    if kind == "coureur":
        seg = bone_seg(["lowerleg01.R", "lowerleg.R", "shin.R"])
        if seg:
            a, b, _ = seg
            for v in body.data.vertices:
                d, q = seg_dist(v.co, a, b)
                if d < 0.11 and 0.25 < (v.co - a).length / max(1e-6, (b - a).length) < 0.8:
                    v.co = q + (v.co - q) * 0.4
                    bone_verts.add(v.index)
    hb = bone_seg(["head"])
    sp = bone_seg(["spine02", "spine01", "chest"])
    if kind in ("noye", "bouffi") and hb:
        hp = hb[0]
        for i in range(5 if kind == "noye" else 3):
            ang = grnd.uniform(0, 6.28)
            ln = grnd.uniform(0.25, 0.55)
            o = box("algue%d" % i, (0.035, 0.012, ln), (hp.x + 0.16 * math.cos(ang), hp.y + 0.1 * math.sin(ang) + 0.02, hp.z + 0.05 - ln / 2),
                    grnd.choice(["2f5a3a", "3f6e3f", "24482e"]), rot=(grnd.uniform(-0.15, 0.15), grnd.uniform(-0.15, 0.15), ang))
            attach(o, grnd.choice(["head", "clavicle.L", "clavicle.R"]))
    if kind == "bouffi" and sp:
        c = sp[0]
        for i in range(6):
            o = ico("visc%d" % i, grnd.uniform(0.045, 0.075), (c.x + grnd.uniform(-0.1, 0.1), c.y - 0.2 - grnd.uniform(0, 0.06), c.z - 0.12 - i * 0.055),
                    grnd.choice(["a8484a", "c46a6a", "8a2f38", "b85a52"]), sub=1, scale=(1, 1, 1.3))
            attach(o, sp[2])
    if kind == "coureur" and sp:
        c = sp[1]
        for i in range(4):
            zz = c.z - 0.03 - i * 0.06
            for sx in (-1, 1):
                o = box("cote%d%d" % (i, sx), (0.13, 0.02, 0.022), (c.x + sx * 0.075, c.y - 0.115, zz), "ded6bc", rot=(0, sx * 0.25, sx * 0.35))
                attach(o, sp[2])
        o = box("thorax", (0.24, 0.02, 0.26), (c.x, c.y - 0.095, c.z - 0.12), "4a0c10")
        attach(o, sp[2])
    if kind == "noye" and sp:
        c = sp[0]
        o = box("harpon", (0.025, 0.75, 0.025), (c.x + 0.05, c.y - 0.05, c.z + 0.05), "5a4632", rot=(0.5, 0, 0.3))
        attach(o, sp[2])
        o = cyl("pointe", 0.04, 0.0, 0.12, (c.x - 0.045, c.y - 0.37, c.z + 0.235), "8a8d92", verts=4, rot=(math.pi / 2 + 0.5, 0, 0.3))
        attach(o, sp[2])
    if kind == "scaphandrier" and sp:
        c = sp[0]
        for i in range(3):
            o = box("fuite%d" % i, (0.03, 0.012, 0.3 + 0.1 * i), (c.x - 0.1 + 0.1 * i, c.y - 0.15, c.z - 0.05 - 0.1 * i), "1c2a24")
            attach(o, sp[2])

    rest = [v.co.copy() for v in body.data.vertices]
    nbody = len(rest)
    ymid = sum(p.y for p in rest) / nbody
    skin, cl = SKIN[kind], CLOTH[kind]
    rnd = random.Random(hash(kind) & 0xFFFF)
    noise_tag = {}

    frames = []
    tris = None
    n = 8
    scale = {"noye": 1.0, "coureur": 0.95, "bouffi": 1.18, "scaphandrier": 1.12}[kind]
    for f in range(n):
        ph = 2 * math.pi * f / n
        pose_walk(arm, ph, kind)
        v, t = collect([body] + extra)
        bob = 0.035 * abs(math.sin(ph))
        frames.append([(p[0] * scale, p[1] * scale, (p[2] + bob) * scale) for p in v])
        if tris is None:
            tris = t
            cents = []
            for tr in tris:
                if max(tr[:3]) < nbody:
                    cents.append(sum((rest[k] for k in tr[:3]), Vector()) / 3)
            torso = [c for c in cents if 0.3 < (c.z - zmin) / (H - zmin) < 0.86]
            nw = {"noye": 5, "coureur": 8, "bouffi": 6, "scaphandrier": 3}[kind]
            wounds = [(grnd.choice(torso), grnd.uniform(0.07, 0.13)) for _ in range(nw)] if torso else []
            for i, tr in enumerate(tris):
                if max(tr[:3]) >= nbody:
                    continue
                cz = sum(rest[k].z for k in tr[:3]) / 3
                cx = sum(abs(rest[k].x) for k in tr[:3]) / 3
                t01 = (cz - zmin) / (H - zmin)
                r = rnd.random()
                if t01 < 0.06:
                    col = cl["shoe"]
                elif t01 < 0.5 and cx < 0.3:
                    col = cl["pants"] if r > 0.12 else skin[1]
                elif t01 < 0.84:
                    if cx > 0.3:
                        col = skin[0] if r > 0.3 else skin[1]
                    else:
                        col = cl["shirt"] if r > 0.22 else skin[1]
                elif t01 > 0.955:
                    col = cl["hair"]
                else:
                    col = skin[0] if r > 0.35 else skin[1]
                cc = sum((rest[k] for k in tr[:3]), Vector()) / 3
                front = cc.y < ymid - 0.01
                if kind != "scaphandrier":
                    if 0.865 < t01 < 0.9 and front and abs(cc.x) < 0.07:
                        col = "5a0a0c" if r > 0.3 else "d8d0b8"
                    if 0.915 < t01 < 0.94 and front and 0.015 < abs(cc.x) < 0.06:
                        col = "120606"
                    if kind == "coureur" and t01 > 0.9 and cc.x > 0.01 and r > 0.25:
                        col = "8a1c1c" if r > 0.55 else "d8d0b8"
                    if t01 < 0.84 and cx > 0.3 and 0.38 < t01 < 0.52:
                        col = "6a1414" if r > 0.4 else "3a0a0a"
                for (wc, wr) in wounds:
                    d = (cc - wc).length
                    if d < wr * 0.5:
                        col = "3a0608" if kind != "scaphandrier" else "1c2a24"
                    elif d < wr:
                        col = ("9a1c1e" if r > 0.3 else "c23a34") if kind != "scaphandrier" else "4a4028"
                    elif d < wr * 1.5 and r < 0.4 and kind != "scaphandrier":
                        col = "7a2a2a"
                if kind == "bouffi" and 0.5 < t01 < 0.68 and front and abs(cc.x) < 0.09:
                    col = "4a0a10" if r > 0.3 else "8a2f38"
                if kind == "bouffi" and r < 0.1 and t01 > 0.3:
                    col = "6f7f9a"
                if all(k in bone_verts for k in tr[:3]):
                    col = "ded6bc" if r > 0.2 else "b8ae90"
                elif any(k in bone_verts for k in tr[:3]):
                    col = "5a0a0c"
                tr[3] = hexc(col)
    write_bsm("z_" + kind, frames, tris, "MPFB + rig standard MPFB")


# ---------------------------------------------------------------- arbres

def tips(obj, frac, k):
    pts = [obj.matrix_world @ v.co for v in obj.data.vertices]
    zmax = max(p.z for p in pts)
    hi = [p for p in pts if p.z > zmax * frac]
    if not hi:
        return [Vector((0, 0, zmax))]
    chosen = [max(hi, key=lambda p: p.z)]
    while len(chosen) < k and len(chosen) < len(hi):
        chosen.append(max(hi, key=lambda p: min((p - c).length for c in chosen)))
    return chosen


def mesh_obj(name, verts, faces, hexes, idx, double=False):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    for h in hexes:
        me.materials.append(mat(h))
    for p, i in zip(me.polygons, idx):
        p.material_index = i
    if double:
        o["double"] = 1
    return o


def tuft(name, r, loc, cols, seed, squash=0.78):
    rnd = random.Random(seed)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=r, location=(0, 0, 0))
    o = bpy.context.active_object
    o.name = name
    ax, ay = rnd.uniform(0.85, 1.3), rnd.uniform(0.85, 1.3)
    for v in o.data.vertices:
        k = rnd.uniform(0.62, 1.38)
        v.co = Vector((v.co.x * k * ax, v.co.y * k * ay, v.co.z * k * squash))
    o.rotation_euler = (rnd.uniform(-0.5, 0.5), rnd.uniform(-0.5, 0.5), rnd.uniform(0, 6.28))
    o.location = loc
    apply_tf(o)
    o.data.materials.clear()
    for h in cols:
        o.data.materials.append(mat(h))
    for p in o.data.polygons:
        nz = p.normal.z
        m = 0 if nz > 0.45 else (1 if nz > -0.2 else 2)
        if rnd.random() < 0.3:
            m = min(2, max(0, m + rnd.choice((-1, 1))))
        p.material_index = m
    return o


def leaf_cloud(name, centers, pal, rnd, per, size, strands=0, strand_len=0.0):
    verts, faces, idx = [], [], []

    def leaf(c, out, up, ln, wd, tone):
        side = out.cross(up)
        if side.length < 1e-4:
            side = Vector((1, 0, 0))
        side.normalize()
        d = (out + up * rnd.uniform(-0.25, 0.55)).normalized()
        b = len(verts)
        verts.extend([tuple(c - side * wd), tuple(c + side * wd), tuple(c + d * ln)])
        faces.append((b, b + 1, b + 2))
        idx.append(tone)

    for (c, r) in centers:
        for _ in range(per):
            v = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 0.8)))
            if v.length < 1e-3:
                continue
            v.normalize()
            pos = c + v * r * rnd.uniform(0.35, 1.0)
            tone = 0 if v.z > 0.35 else (1 if v.z > -0.25 else 2)
            if rnd.random() < 0.22:
                tone = min(3, tone + 1) if rnd.random() < 0.5 else max(0, tone - 1)
            leaf(pos, v, Vector((0, 0, 1)), size * rnd.uniform(0.75, 1.3), size * rnd.uniform(0.38, 0.58), tone)
        for _ in range(strands):
            a = rnd.uniform(0, 6.28)
            pos = c + Vector((math.cos(a), math.sin(a), 0)) * r * rnd.uniform(0.3, 0.95)
            n = rnd.randint(5, 8)
            for j in range(n):
                pos = pos + Vector((rnd.uniform(-0.03, 0.03), rnd.uniform(-0.03, 0.03), -strand_len / n))
                if pos.z < 0.25:
                    break
                leaf(pos, Vector((math.cos(a), math.sin(a), -1.6)).normalized(), Vector((0, 0, -1)), size * 1.25, size * 0.3, 1 if j % 3 else (0 if j < 3 else 2))
    return mesh_obj(name, verts, faces, pal, idx, double=True)


def clump(name, r, loc, cols, seed, squash=0.82):
    rnd = random.Random(seed)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=r, location=(0, 0, 0))
    o = bpy.context.active_object
    o.name = name
    off = Vector((rnd.uniform(0, 50), rnd.uniform(0, 50), rnd.uniform(0, 50)))
    ax, ay = rnd.uniform(0.9, 1.2), rnd.uniform(0.9, 1.2)
    for v in o.data.vertices:
        k = 1.0 + 0.32 * noise.noise(v.co * (2.2 / r) + off)
        v.co = Vector((v.co.x * k * ax, v.co.y * k * ay, v.co.z * k * squash))
    o.rotation_euler = (rnd.uniform(-0.3, 0.3), rnd.uniform(-0.3, 0.3), rnd.uniform(0, 6.28))
    o.location = loc
    apply_tf(o)
    o.data.materials.clear()
    for h in cols:
        o.data.materials.append(mat(h))
    for p in o.data.polygons:
        t = p.normal.z + 0.5 * noise.noise(p.center * (3.0 / r) + off)
        p.material_index = 0 if t > 0.4 else (1 if t > -0.25 else 2)
    return o


def make_tree(name, preset, seed, height, canopy):
    via = "Modular Tree"
    try:
        r = bpy.ops.mtree.quick_generate(seed=seed, preset=preset, add_leaves=False)
        trunk = bpy.context.active_object
        if "FINISHED" not in r or trunk is None or trunk.type != "MESH" or len(trunk.data.vertices) < 8:
            raise RuntimeError("pas de tronc")
    except Exception as e:
        via = "script (Modular Tree en echec : %s)" % e
        trunk = cyl("trunk", 0.25, 0.1, height * 0.7, (0, 0, height * 0.35), "5a4632", verts=6)
    for m in list(trunk.modifiers):
        trunk.modifiers.remove(m)
    apply_tf(trunk)
    zs = [v.co.z for v in trunk.data.vertices]
    k = height / (max(zs) - min(zs))
    for v in trunk.data.vertices:
        v.co = Vector((v.co.x * k, v.co.y * k, (v.co.z - min(zs)) * k))
    spread = max(max(abs(v.co.x), abs(v.co.y)) for v in trunk.data.vertices)
    lim = height * (0.2 if canopy == "pin" else 0.5)
    if spread > lim:
        q = lim / spread
        for v in trunk.data.vertices:
            v.co.x *= q
            v.co.y *= q
    target = 150 if canopy == "pin" else 420
    dist = height * 0.012
    for _ in range(14):
        bm = bmesh.new()
        bm.from_mesh(trunk.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=dist)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        nt = len(bm.faces)
        bm.to_mesh(trunk.data)
        bm.free()
        log(name, "soudure", round(dist, 3), "tris", nt)
        if nt <= target:
            break
        dist *= 1.22
    trunk.data.update()
    fix_normals(trunk)
    trunk.data.materials.clear()
    for h in ("6b5239", "4a3826", "7a6146", "58432e"):
        trunk.data.materials.append(mat(h))
    brnd = random.Random(seed * 3 + 5)
    for i, p in enumerate(trunk.data.polygons):
        p.material_index = (0 if p.normal.x + p.normal.y > 0 else 1) + (2 if brnd.random() < 0.3 else 0)
    if canopy != "pin":
        trunk["double"] = 1
    objs = [trunk]
    rnd = random.Random(seed * 7 + 1)
    if canopy == "pin":
        verts, faces, idx = [], [], []
        greens = ["2c5a39", "356a43", "244c31", "3f7a4c"]
        tiers = 12
        for t in range(tiers):
            f = t / (tiers - 1)
            z = height * (0.24 + 0.68 * f)
            rad = height * (0.36 - 0.29 * f) * rnd.uniform(0.9, 1.1)
            n = 11 if t < 7 else 8
            off = rnd.uniform(0, 6.28)
            for j in range(n):
                a = off + j * 6.2832 / n + rnd.uniform(-0.12, 0.12)
                rr = rad * rnd.uniform(0.82, 1.12)
                ca, sa = math.cos(a), math.sin(a)
                w = rr * 0.42
                base = len(verts)
                verts += [(0, 0, z + height * 0.05), (ca * rr * 0.55 - sa * w, sa * rr * 0.55 + ca * w, z - height * 0.03),
                          (ca * rr, sa * rr, z - height * 0.1 * (1.1 - 0.5 * f)), (ca * rr * 0.55 + sa * w, sa * rr * 0.55 - ca * w, z - height * 0.03)]
                faces += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
                g = (t + j) % 4
                idx += [g, (g + 1) % 4]
        objs.append(mesh_obj("aiguilles", verts, faces, greens, idx, double=True))
        objs.append(cyl("cime", height * 0.07, 0.01, height * 0.16, (0, 0, height * 0.97), "3f7a4c", verts=5))
    else:
        if canopy == "saule":
            pal = [["8fae5a", "6f9247", "55763a"], ["9ab862", "789a4c", "5b7c3e"], ["84a352", "668844", "4d6c35"]]
        else:
            pal = [["6fa348", "55883a", "3d6a2e"], ["7cb052", "5f9440", "457432"], ["629640", "4b7c35", "365f2a"], ["88b85a", "689c46", "4d7c36"]]
        saule = canopy == "saule"
        greens = ["8fae5a", "789a4c", "6f9247", "5b7c3e"] if saule else ["6fa348", "5f9440", "4b7c35", "3d6a2e"]
        verts, faces, idx = [], [], []
        for t, p in enumerate(tips(trunk, 0.55, 4)):
            rad = height * rnd.uniform(0.085, 0.115)
            drop = rad * (1.6 if saule else 0.5)
            off = rnd.uniform(0, 6.28)
            for j in range(6):
                a = off + j * 6.2832 / 6 + rnd.uniform(-0.2, 0.2)
                rr = rad * rnd.uniform(0.8, 1.15)
                ca, sa = math.cos(a), math.sin(a)
                w = rr * 0.5
                base = len(verts)
                verts += [(p.x, p.y, p.z + rad * 0.55),
                          (p.x + ca * rr * 0.6 - sa * w, p.y + sa * rr * 0.6 + ca * w, p.z + rad * 0.1),
                          (p.x + ca * rr, p.y + sa * rr, p.z - drop),
                          (p.x + ca * rr * 0.6 + sa * w, p.y + sa * rr * 0.6 - ca * w, p.z + rad * 0.1)]
                faces += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
                idx += [(t + j) % 4, (t + j + 1) % 4]
        objs.append(mesh_obj("feuillage", verts, faces, greens, idx, double=True))
    export_static(name, objs, via)


def make_bush():
    rnd = random.Random(4)
    greens = ["7cb052", "5c8f42", "4f7f3a", "44702f"]
    verts, faces, idx = [], [], []
    for t in range(3):
        z = 0.2 + 0.22 * t
        rad = 0.62 - 0.17 * t
        n = 8 - t
        off = rnd.uniform(0, 6.28)
        for j in range(n):
            a = off + j * 6.2832 / n
            ca, sa = math.cos(a), math.sin(a)
            w = rad * 0.45
            base = len(verts)
            verts += [(0, 0, z + 0.22), (ca * rad * 0.6 - sa * w, sa * rad * 0.6 + ca * w, z), (ca * rad, sa * rad, z - 0.16), (ca * rad * 0.6 + sa * w, sa * rad * 0.6 - ca * w, z)]
            faces += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
            idx += [(t + j) % 4, (t + j + 1) % 4]
    export_static("buisson", [mesh_obj("feuillage", verts, faces, greens, idx, double=True)], "script Blender")


def make_rock(name, seed, size):
    o = ico("rock", size, (0, 0, size * 0.3), "7d7f78", sub=3, scale=(1.25, 0.95, 0.62), jitter=0.0)
    off = Vector((seed, seed * 2, 0))
    for v in o.data.vertices:
        d = v.co.normalized()
        n = 0.3 * noise.noise(d * 1.1 + off) + 0.12 * noise.noise(d * 2.6 + off * 1.7) + 0.04 * noise.noise(d * 6.0 + off * 0.3)
        v.co *= 1.0 + n
        if v.co.z < -size * 0.3:
            v.co.z = -size * 0.3
    decimate(o, 280)
    export_static(name, [o], "script Blender (bruit mathutils)")


# ---------------------------------------------------------------- batiments

def archi_roof(width, height, h):
    r = bpy.ops.mesh.archimesh_roof(roof_width=width, roof_height=height, model="1", crt_mat=False)
    o = bpy.context.active_object
    if "FINISHED" not in r or o is None:
        raise RuntimeError("archimesh_roof")
    objs = flatten([o] + list(o.children_recursive))
    if len(objs) > 1:
        active(objs[0])
        for x in objs:
            x.select_set(True)
        bpy.ops.object.join()
    return paint(bpy.context.active_object, h)


def archi_column(h, height, rad, base=True, **kw):
    r = bpy.ops.mesh.archimesh_column(model="1", col_height=height, rad_top=rad, rad_mid=rad, rad_bottom=rad, box_base=base, box_top=base,
                                      box_base_x=rad * 2.8, box_base_y=rad * 2.8, box_top_x=rad * 2.8, box_top_y=rad * 2.8,
                                      box_base_z=0.12, box_top_z=0.12, crt_mat=False, crt_array=False, **kw)
    o = bpy.context.active_object
    if "FINISHED" not in r or o is None:
        raise RuntimeError("archimesh_column")
    objs = flatten([o] + list(o.children_recursive))
    for x in objs:
        paint(x, h)
    return objs


def gable_roof(w, d, h, z, col, over=0.25):
    me = bpy.data.meshes.new("roof")
    hw, hd = w / 2 + over, d / 2 + over
    vs = [(-hw, -hd, z), (hw, -hd, z), (hw, hd, z), (-hw, hd, z), (-hw, 0, z + h), (hw, 0, z + h)]
    fs = [(0, 1, 5, 4), (2, 3, 4, 5), (0, 4, 3), (1, 2, 5), (3, 2, 1, 0)]
    me.from_pydata(vs, [], fs)
    o = bpy.data.objects.new("roof", me)
    bpy.context.collection.objects.link(o)
    fix_normals(o)
    return paint(o, col)


def place(objs, loc=(0, 0, 0), rotz=0.0, scale=1.0):
    for o in objs:
        if o.parent is None or o.parent not in objs:
            o.matrix_world = Matrix.Translation(loc) @ Matrix.Rotation(rotz, 4, "Z") @ Matrix.Scale(scale, 4) @ o.matrix_world


def fit(objs, sx, sy=None, sz=None, base=True):
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    size = mx - mn
    kx = sx / max(size.x, 1e-6)
    ky = (sy / max(size.y, 1e-6)) if sy else kx
    kz = (sz / max(size.z, 1e-6)) if sz else kx
    c = (mn + mx) / 2
    T = Matrix.Diagonal((kx, ky, kz, 1.0)) @ Matrix.Translation((-c.x, -c.y, -mn.z if base else -c.z))
    for o in objs:
        if o.parent is None or o.parent not in objs:
            o.matrix_world = T @ o.matrix_world
    bpy.context.view_layer.update()


def tiled_roof(w, d, h, z, cols, over=0.3, nx=1, ny=9, seed=0):
    rnd = random.Random(seed)
    me = bpy.data.meshes.new("toit")
    hw, hd = w / 2 + over, d / 2 + over
    vs, fs, mi = [], [], []
    for side in (-1, 1):
        for i in range(nx):
            for j in range(ny):
                x0, x1 = -hw + 2 * hw * i / nx, -hw + 2 * hw * (i + 1) / nx
                t0, t1 = j / ny, (j + 1) / ny
                sag = 0.04
                q = [(x0, side * hd * (1 - t0), z + h * t0 - sag * math.sin(t0 * math.pi)),
                     (x1, side * hd * (1 - t0), z + h * t0 - sag * math.sin(t0 * math.pi)),
                     (x1, side * hd * (1 - t1), z + h * t1 - sag * math.sin(t1 * math.pi)),
                     (x0, side * hd * (1 - t1), z + h * t1 - sag * math.sin(t1 * math.pi))]
                b = len(vs)
                vs += q
                fs.append((b, b + 1, b + 2, b + 3) if side < 0 else (b + 3, b + 2, b + 1, b))
                mi.append((j + rnd.choice((0, 0, 0, 1))) % len(cols))
    me.from_pydata(vs, [], fs)
    o = bpy.data.objects.new("toit", me)
    bpy.context.collection.objects.link(o)
    for c in cols:
        o.data.materials.append(mat(c))
    for p, m in zip(o.data.polygons, mi):
        p.material_index = m
    return o


def gable_wall(w, d, h, z, col):
    me = bpy.data.meshes.new("pignon")
    vs = [(-w / 2, -d / 2, z), (-w / 2, d / 2, z), (-w / 2, 0, z + h), (w / 2, -d / 2, z), (w / 2, d / 2, z), (w / 2, 0, z + h)]
    me.from_pydata(vs, [], [(0, 2, 1), (3, 4, 5)])
    o = bpy.data.objects.new("pignon", me)
    bpy.context.collection.objects.link(o)
    return paint(o, col)


def make_house(name, w, d, wall_h, wall_col, roof_cols, seed, timber=True, win="e3c66a", door="3a2a1a", extra=None):
    rh = wall_h * 0.95
    objs = [box("socle", (w + 0.1, d + 0.1, 0.45), (0, 0, 0.22), "8d8a80"),
            box("murs", (w, d, wall_h - 0.4), (0, 0, 0.4 + (wall_h - 0.4) / 2), wall_col),
            gable_wall(w, d, rh, wall_h, wall_col),
            tiled_roof(w, d, rh, wall_h, roof_cols, seed=seed)]
    objs[-1]["layer"] = 1
    if timber:
        wood = "4a3526"
        for sx in (-1, 1):
            for sy in (-1, 1):
                objs.append(box("poteau", (0.16, 0.16, wall_h - 0.4), (sx * (w / 2), sy * (d / 2), 0.4 + (wall_h - 0.4) / 2), wood))
        for sy in (-1, 1):
            objs.append(box("sabliere", (w + 0.1, 0.12, 0.14), (0, sy * (d / 2 + 0.01), wall_h - 0.05), wood))
            objs.append(box("lisse", (w + 0.1, 0.1, 0.12), (0, sy * (d / 2 + 0.01), 1.3), wood))
            objs.append(box("echarpe", (0.1, 0.08, 1.5), (w * 0.3, sy * (d / 2 + 0.02), 1.9), wood, rot=(0, 0.7, 0)))
            objs.append(box("echarpe2", (0.1, 0.08, 1.5), (-w * 0.3, sy * (d / 2 + 0.02), 1.9), wood, rot=(0, -0.7, 0)))
        for sx in (-1, 1):
            objs.append(box("lisse2", (0.1, d + 0.1, 0.12), (sx * (w / 2 + 0.01), 0, 1.3), wood))
    objs.append(box("porte", (0.75, 0.1, 1.45), (w * 0.12, -d / 2 - 0.03, 1.1), door))
    objs.append(box("fenetre", (0.55, 0.1, 0.55), (-w * 0.27, -d / 2 - 0.03, wall_h * 0.68), win))
    objs.append(box("fenetre2", (0.1, 0.55, 0.55), (w / 2 + 0.03, 0, wall_h * 0.68), win))
    objs.append(box("fenetre3", (0.55, 0.1, 0.55), (w * 0.2, d / 2 + 0.03, wall_h * 0.68), win))
    if extra:
        objs += extra(w, d, wall_h)
    for o in objs[4:]:
        o["layer"] = 3
    objs.append(box("cheminee", (0.5, 0.5, rh * 0.5), (-w * 0.28, 0, wall_h + rh * 1.0), "77756d"))
    objs.append(box("mitre", (0.6, 0.6, 0.12), (-w * 0.28, 0, wall_h + rh * 1.28), "5e5c56"))
    objs[-1]["layer"] = 2
    objs[-2]["layer"] = 2
    for o in objs:
        if o.get("layer", 0) == 1:
            o["double"] = 1
    export_static(name, objs, "script Blender (bmesh)")


def prism(name, x0, x1, y0, y1, z, h, col, along_x=True):
    if along_x:
        ym = (y0 + y1) / 2
        vs = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z), (x0, ym, z + h), (x1, ym, z + h)]
        fs = [(0, 1, 5, 4), (2, 3, 4, 5), (1, 2, 5), (3, 0, 4)]
    else:
        xm = (x0 + x1) / 2
        vs = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z), (xm, y0, z + h), (xm, y1, z + h)]
        fs = [(1, 2, 5, 4), (3, 0, 4, 5), (0, 1, 4), (2, 3, 5)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(vs, [], fs)
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    me.materials.append(mat(col))
    fix_normals(o)
    return o


def make_abbey():
    stone, stone2, roofc, roofd = "b9b29f", "a39c8a", "4a5560", "3c4650"
    objs = []
    objs.append(box("socle", (11.6, 4.4, 0.3), (1.0, 0, 0.15), "8d8a80"))
    objs.append(box("tour", (2.6, 2.6, 8.6), (-3.4, 0, 4.3), stone))
    objs.append(box("corniche", (2.9, 2.9, 0.3), (-3.4, 0, 8.75), stone2))
    objs.append(cyl("fleche", 1.9, 0.03, 5.2, (-3.4, 0, 11.5), roofd, verts=4, rot=(0, 0, math.pi / 4)))
    objs.append(box("nef", (6.0, 3.6, 4.6), (0.9, 0, 2.3), stone))
    objs.append(prism("toit_nef", -2.1, 3.9, -1.8, 1.8, 4.6, 2.3, roofc))
    for s in (-1, 1):
        objs.append(box("bras", (2.4, 1.7, 3.5), (1.6, s * 2.65, 1.75), stone2))
        y0, y1 = (1.8, 3.5) if s > 0 else (-3.5, -1.8)
        objs.append(prism("toit_bras", 0.4, 2.8, y0, y1, 3.5, 1.1, roofd, along_x=False))
        for x in (-1.5, -0.2, 3.3):
            objs.append(box("contrefort", (0.36, 0.4, 3.4), (x, s * 2.0, 1.7), stone2))
            objs.append(prism("chaperon", x - 0.18, x + 0.18, s * 2.0 - 0.2, s * 2.0 + 0.2, 3.4, 0.35, stone, along_x=True))
    objs.append(cyl("abside", 1.5, 1.5, 3.6, (5.29, 0, 1.8), stone2, verts=8, rot=(0, 0, math.pi / 8)))
    objs.append(cyl("toit_abside", 1.5, 0.04, 1.5, (5.29, 0, 4.35), roofd, verts=8, rot=(0, 0, math.pi / 8)))
    deco = []
    deco.append(box("porte", (0.1, 1.2, 2.3), (-4.72, 0, 1.15), "3a2a1a"))
    deco.append(box("linteau", (0.12, 1.5, 0.22), (-4.72, 0, 2.42), stone2))
    deco.append(cyl("rose", 0.7, 0.7, 0.1, (-4.72, 0, 4.4), "c9a44a", verts=8, rot=(0, math.pi / 2, 0)))
    for s in (-1, 1):
        deco.append(box("abat_son", (0.1, 0.5, 1.2), (-4.72, s * 0.55, 7.2), "2c3238"))
        deco.append(box("abat_son2", (0.5, 0.1, 1.2), (-3.4 + s * 0.55, -1.32, 7.2), "2c3238"))
        deco.append(box("abat_son3", (0.5, 0.1, 1.2), (-3.4 + s * 0.55, 1.32, 7.2), "2c3238"))
        for i, x in enumerate((-0.85, 3.0)):
            deco.append(box("vitrail", (0.6, 0.1, 1.9), (x, s * 1.82, 2.9), "3f6f8f" if i else "8f3f3f"))
        deco.append(box("vitrail_bras", (0.9, 0.1, 1.5), (1.6, s * 3.52, 2.2), "8a6f2f"))
    for o in deco:
        o["layer"] = 3
    for o in objs:
        if o.name.startswith("toit"):
            o["double"] = 1
    export_static("abbaye", objs + deco, "script Blender")


def make_wreck():
    rnd = random.Random(4)
    L, NS, NK = 3.3, 11, 6
    woods = ["5a4630", "4c3a28", "665038", "3f4a3a", "715a40", "8a7658"]
    xs = [-L + 2 * L * i / (NS - 1) for i in range(NS)]

    def beam(x):
        u = x / L
        return 1.15 * (1 - 0.3 * u * u) if u < 0 else 1.15 * max(0.0, 1 - u ** 2.4)

    def depth(x):
        u = x / L
        return 1.05 + 0.42 * u * u + (0.12 * u if u > 0 else 0)

    def section(x, side, inset=0.0):
        b, d = beam(x) - inset, depth(x) - inset * 0.5
        return [(x, side * b * (j / (NK - 1)) ** 0.62, 0.02 + inset * 0.5 + d * (j / (NK - 1)) ** 1.7) for j in range(NK)]

    verts, faces, idx = [], [], []
    for side in (-1, 1):
        rows = [section(x, side) for x in xs]
        base = len(verts)
        for r in rows:
            verts += r
        for i in range(NS - 1):
            for j in range(NK - 1):
                if side == 1 and 3 <= i <= 5 and j >= 3 and rnd.random() < 0.75:
                    continue
                if rnd.random() < 0.04:
                    continue
                a, b2, c, d2 = base + i * NK + j, base + (i + 1) * NK + j, base + (i + 1) * NK + j + 1, base + i * NK + j + 1
                faces.append((a, b2, c, d2) if side == 1 else (a, d2, c, b2))
                idx.append(3 if j == 0 else (j + (i * 7 + j * 3) % 2 * 2) % 3)
    hull = mesh_obj("coque", verts, faces, woods, idx, double=True)
    verts, faces, idx = [], [], []
    for i in range(1, NS - 1):
        for side in (-1, 1):
            p0 = section(xs[i] - 0.05, side, 0.07)
            p1 = section(xs[i] + 0.05, side, 0.07)
            base = len(verts)
            verts += p0 + p1
            for j in range(NK - 1):
                faces.append((base + j, base + NK + j, base + NK + j + 1, base + j + 1))
                idx.append(4)
    ribs = mesh_obj("membrures", verts, faces, woods, idx, double=True)
    verts, faces, idx = [], [], []
    for i in list(range(0, 3)) + list(range(7, NS - 1)):
        x0, x1 = xs[i], xs[i + 1]
        z0, z1 = depth(x0) * 0.8, depth(x1) * 0.8
        for k in range(4):
            y0a, y1a = beam(x0) * 0.86 * (-1 + k * 0.5), beam(x1) * 0.86 * (-1 + k * 0.5)
            y0b, y1b = beam(x0) * 0.86 * (-1 + (k + 1) * 0.5), beam(x1) * 0.86 * (-1 + (k + 1) * 0.5)
            if rnd.random() < 0.12:
                continue
            base = len(verts)
            verts += [(x0, y0a, z0), (x1, y1a, z1), (x1, y1b, z1), (x0, y0b, z0)]
            faces.append((base, base + 1, base + 2, base + 3))
            idx.append(5 if (i + k) % 2 else 4)
    deck = mesh_obj("pont", verts, faces, woods, idx, double=True)
    st = section(-L, 1) + section(-L, -1)
    tr = mesh_obj("tableau", st, [(j, j + 1, NK + j + 1, NK + j) for j in range(NK - 1)], woods, [(j % 2) for j in range(NK - 1)], double=True)
    dark = "33271c"
    parts = [hull, ribs, deck, tr,
             box("quille", (2 * L + 0.2, 0.14, 0.2), (0, 0, 0.0), dark),
             box("etrave", (0.16, 0.14, 1.9), (L + 0.12, 0, 0.95), dark, rot=(0, 0.42, 0)),
             cyl("beaupre", 0.07, 0.04, 2.0, (L + 1.0, 0, 1.75), dark, verts=5, rot=(0, 1.25, 0)),
             box("safran", (0.5, 0.08, 1.2), (-L - 0.22, 0, 0.6), dark),
             cyl("mat", 0.13, 0.09, 4.6, (0.3, 0, 2.9), "4a3a2a", verts=6, rot=(0.0, -0.2, 0)),
             cyl("hune", 0.3, 0.3, 0.08, (-0.25, 0, 4.4), dark, verts=6),
             cyl("vergue", 0.06, 0.05, 3.0, (-0.1, 0, 3.75), "4a3a2a", verts=5, rot=(1.5708, 0, 0.25)),
             cyl("mat2", 0.1, 0.07, 2.6, (-1.9, 0.5, 1.6), "4a3a2a", verts=5, rot=(0.9, -0.3, 0))]
    for i in (1, 2, 3, 7, 8):
        for side in (-1, 1):
            if rnd.random() < 0.7:
                x = xs[i]
                parts.append(box("jambette", (0.07, 0.07, 0.42), (x, side * beam(x) * 0.97, depth(x) + 0.2), dark))
    verts, faces, idx = [], [], []
    cols_s = ["cfc5a8", "b3a98d", "9c9279"]
    NX, NY = 6, 5
    for iy in range(NY + 1):
        for ix in range(NX + 1):
            u, v = ix / NX, iy / NY
            y = -1.4 + 2.8 * u
            sag = 0.22 * math.sin(u * 3.1416) * v + rnd.uniform(-0.05, 0.05)
            verts.append((-0.12 - sag - 0.25 * y * 0.25, y, 3.72 - 1.9 * v + 0.12 * math.sin(u * 9) * v))
    for iy in range(NY):
        for ix in range(NX):
            if iy >= 2 and rnd.random() < 0.3 + 0.2 * (iy - 2):
                continue
            a = iy * (NX + 1) + ix
            faces.append((a, a + 1, a + NX + 2, a + NX + 1))
            idx.append((ix + iy * 2 + rnd.randrange(2)) % 3)
    parts.append(mesh_obj("voile", verts, faces, cols_s, idx, double=True))
    rope = "2a2118"
    for (ax, az, bx, bz) in ((-0.55, 5.1, L + 1.9, 2.4), (-0.55, 5.1, -L, 1.4)):
        ln = math.hypot(bx - ax, bz - az)
        parts.append(box("hauban", (ln, 0.03, 0.03), ((ax + bx) / 2, 0, (az + bz) / 2), rope, rot=(0, -math.atan2(bz - az, bx - ax), 0)))
    M = Matrix.Translation((0, 0, 0.18)) @ Matrix.Rotation(0.34, 4, "X") @ Matrix.Rotation(-0.07, 4, "Y")
    for o in parts:
        o.matrix_world = M @ o.matrix_world
    export_static("epave", parts, "script Blender (bmesh)", double=True)


# ---------------------------------------------------------------- tours

def tower_base(h, height, rad):
    try:
        col = archi_column(h, height, rad)
        for c in col:
            decimate(c, 40)
        return col, "Archimesh (colonne) + script"
    except Exception as e:
        return [cyl("base", rad * 1.2, rad, height, (0, 0, height / 2), h, verts=8)], "script (Archimesh en echec : %s)" % e


def make_towers():
    base, via = tower_base("9a958a", 2.6, 0.55)
    objs = base + [cyl("plat", 0.95, 0.95, 0.22, (0, 0, 2.7), "6b5137", verts=8)]
    for i in range(8):
        a = i * math.pi / 4
        if i % 2 == 0:
            objs.append(box("m%d" % i, (0.3, 0.3, 0.4), (math.cos(a) * 0.8, math.sin(a) * 0.8, 3.0), "8a857a", rot=(0, 0, a)))
    export_static("t_arbalete", objs, via)
    head = [box("stock", (0.15, 1.3, 0.14), (0, 0, 3.15), "5a4632"),
            box("bow", (1.5, 0.1, 0.08), (0, -0.5, 3.2), "3a2e22"),
            box("bolt", (0.05, 0.9, 0.05), (0, -0.3, 3.26), "c9c2a8"),
            box("post", (0.14, 0.14, 0.4), (0, 0.1, 2.95), "3a2e22")]
    export_static("t_arbalete_tete", head, "script Blender")

    base, via = tower_base("7f7a70", 1.7, 0.85)
    objs = base + [cyl("ring", 1.25, 1.1, 0.35, (0, 0, 1.85), "5e5a52", verts=10)]
    export_static("t_bombarde", objs, via)
    head = [cyl("barrel", 0.3, 0.22, 1.7, (0, -0.45, 2.45), "2b2d30", verts=8, rot=(math.pi / 2 - 0.3, 0, 0)),
            box("carriage", (0.7, 1.0, 0.3), (0, 0.05, 2.1), "5a4632"),
            cyl("wheelL", 0.3, 0.3, 0.1, (-0.42, 0.1, 2.15), "3a2e22", verts=8, rot=(0, math.pi / 2, 0)),
            cyl("wheelR", 0.3, 0.3, 0.1, (0.42, 0.1, 2.15), "3a2e22", verts=8, rot=(0, math.pi / 2, 0))]
    export_static("t_bombarde_tete", head, "script Blender")

    objs = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            objs.append(box("leg", (0.16, 0.16, 2.3), (sx * 0.6, sy * 0.6, 1.15), "6b5137", rot=(sy * 0.12, -sx * 0.12, 0)))
    objs.append(box("deck", (1.5, 1.5, 0.14), (0, 0, 2.3), "7a5d40"))
    objs.append(cyl("basin", 0.75, 0.55, 0.5, (0, 0, 2.6), "8a857a", verts=8))
    objs.append(cyl("salt", 0.6, 0.1, 0.55, (0, 0, 3.0), "f1efe6", verts=8))
    objs.append(cyl("spout", 0.12, 0.08, 0.9, (0, -0.9, 2.5), "8a857a", verts=5, rot=(math.pi / 2 + 0.4, 0, 0)))
    export_static("t_saliere", objs, "script Blender")

    objs = []
    try:
        for s in (-1, 1):
            col = archi_column("6b5137", 3.2, 0.14, base=True)
            place(col, (s * 0.85, 0, 0))
            for c in col:
                decimate(c, 24)
            objs += col
        via = "Archimesh (colonnes) + script"
    except Exception as e:
        via = "script (Archimesh en echec : %s)" % e
        for s in (-1, 1):
            objs.append(box("post", (0.22, 0.22, 3.2), (s * 0.85, 0, 1.6), "6b5137"))
    objs.append(box("beam", (2.2, 0.26, 0.26), (0, 0, 3.3), "5a4632"))
    objs.append(gable_roof(0.9, 2.3, 0.5, 3.4, "4a5560", 0.1))
    objs[-1].matrix_world = Matrix.Rotation(math.pi / 2, 4, "Z") @ objs[-1].matrix_world
    objs.append(cyl("bell", 0.62, 0.3, 0.95, (0, 0, 2.6), "c9a44a", verts=10))
    objs.append(cyl("bellrim", 0.7, 0.62, 0.14, (0, 0, 2.1), "b08d3c", verts=10))
    objs.append(ico("clap", 0.13, (0, 0, 1.98), "3a2e22", sub=1))
    export_static("t_cloche", objs, via, double=True)

    objs = [cyl("pied", 1.0, 0.85, 0.5, (0, 0, 0.25), "6f6b62", verts=10),
            cyl("fut", 0.78, 0.52, 3.4, (0, 0, 2.2), "e6e0d0", verts=10),
            cyl("bande1", 0.72, 0.65, 0.55, (0, 0, 1.5), "b5482f", verts=10),
            cyl("bande2", 0.6, 0.55, 0.5, (0, 0, 3.1), "b5482f", verts=10),
            cyl("galerie", 0.9, 0.9, 0.14, (0, 0, 3.95), "3c4046", verts=10),
            cyl("lanterne", 0.42, 0.42, 0.75, (0, 0, 4.4), "ffd866", verts=8),
            cyl("toit", 0.62, 0.04, 0.6, (0, 0, 5.05), "3c4650", verts=8),
            box("porte", (0.4, 0.1, 0.8), (0, -0.86, 0.9), "3a2a1a")]
    for i in range(8):
        a = i * math.pi / 4
        objs.append(box("garde%d" % i, (0.06, 0.06, 0.36), (math.cos(a) * 0.84, math.sin(a) * 0.84, 4.2), "3c4046"))
    export_static("t_phare", objs, "script Blender")

    wood, dwood, iron, stone = "6b5137", "4a3826", "3a3d42", "8f8a7e"
    objs = [box("cadre1", (1.7, 0.14, 0.14), (0, -0.6, 0.1), dwood), box("cadre2", (1.7, 0.14, 0.14), (0, 0.6, 0.1), dwood),
            box("cadre3", (0.14, 1.3, 0.14), (-0.75, 0, 0.1), dwood), box("cadre4", (0.14, 1.3, 0.14), (0.75, 0, 0.1), dwood)]
    rnd = random.Random(8)
    for ix in range(4):
        for iy in range(3):
            objs.append(cyl("pieu", 0.09, 0.01, rnd.uniform(0.75, 1.05), (-0.6 + ix * 0.4, -0.45 + iy * 0.45, 0.5),
                            "c9c2a8" if (ix + iy) % 3 else "8a857a", verts=4, rot=(rnd.uniform(-0.25, 0.25), rnd.uniform(-0.25, 0.25), 0)))
    export_static("t_herse", objs, "script Blender")

    base, via = tower_base("7a6f62", 1.5, 0.7)
    objs = base + [cyl("cuve", 0.8, 0.6, 0.7, (0, 0, 1.85), "9a5a2a", verts=10),
                   cyl("braise", 0.62, 0.62, 0.08, (0, 0, 2.22), "ff7a1a", verts=10),
                   cyl("tuyau", 0.16, 0.24, 1.5, (0, -0.9, 2.05), iron, verts=6, rot=(math.pi / 2 - 0.15, 0, 0)),
                   cyl("gueule", 0.3, 0.2, 0.25, (0, -1.65, 2.17), "c9742a", verts=6, rot=(math.pi / 2 - 0.15, 0, 0)),
                   box("soufflet", (0.5, 0.7, 0.35), (0, 0.75, 1.9), dwood)]
    export_static("t_feu", objs, via)

    objs = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            objs.append(cyl("piquet", 0.07, 0.05, 0.7, (sx * 0.85, sy * 0.85, 0.35), dwood, verts=4))
    verts, faces, idx = [], [], []
    for i in range(7):
        t = -0.85 + i * 1.7 / 6
        for (a, b2) in (((t - 0.035, -0.85), (t + 0.035, 0.85)), ((-0.85, t - 0.035), (0.85, t + 0.035))):
            base_i = len(verts)
            sag = 0.5 - 0.22 * (1 - abs(t) / 0.85)
            verts += [(a[0], a[1], 0.62), (b2[0], a[1], 0.62), (b2[0], b2[1], 0.62), (a[0], b2[1], 0.62)]
            verts[-4:] = [(v[0], v[1], sag if abs(v[0]) < 0.8 and abs(v[1]) < 0.8 else 0.62) for v in verts[-4:]]
            faces.append((base_i, base_i + 1, base_i + 2, base_i + 3))
            idx.append(i % 2)
    objs.append(mesh_obj("mailles", verts, faces, ["b9a67a", "8f7f5c"], idx, double=True))
    export_static("t_filet", objs, "script Blender")

    objs = [box("chassis1", (0.2, 2.6, 0.2), (-0.7, 0, 0.3), dwood), box("chassis2", (0.2, 2.6, 0.2), (0.7, 0, 0.3), dwood),
            box("traverse", (1.6, 0.2, 0.2), (0, 0, 0.3), dwood),
            box("montantL", (0.18, 0.18, 2.6), (-0.7, 0.2, 1.5), wood, rot=(0.12, 0, 0)), box("montantR", (0.18, 0.18, 2.6), (0.7, 0.2, 1.5), wood, rot=(0.12, 0, 0)),
            box("jambeL", (0.14, 0.14, 2.4), (-0.7, -0.45, 1.3), wood, rot=(-0.55, 0, 0)), box("jambeR", (0.14, 0.14, 2.4), (0.7, -0.45, 1.3), wood, rot=(-0.55, 0, 0)),
            cyl("axe", 0.08, 0.08, 1.7, (0, 0.05, 2.7), iron, verts=6, rot=(0, math.pi / 2, 0)),
            box("fleche", (0.16, 4.4, 0.16), (0, -0.6, 3.25), wood, rot=(0.42, 0, 0)),
            box("contrepoids", (0.8, 0.7, 0.8), (0, 1.15, 1.9), stone),
            ico("rocher", 0.3, (0, -2.75, 4.35), "8a857a", sub=1, jitter=0.05, seed=3)]
    for sx in (-0.82, 0.82):
        for sy in (-1.0, 1.0):
            objs.append(cyl("roue", 0.34, 0.34, 0.12, (sx, sy, 0.34), dwood, verts=8, rot=(0, math.pi / 2, 0)))
    export_static("t_trebuchet", objs, "script Blender", double=True)

    objs = [box("pileL", (0.5, 0.7, 2.2), (-1.0, 0, 1.1), stone), box("pileR", (0.5, 0.7, 2.2), (1.0, 0, 1.1), stone),
            box("linteau", (2.6, 0.5, 0.3), (0, 0, 2.35), "77736a"),
            box("vanne", (1.5, 0.16, 1.5), (0, 0, 0.85), "5a4632"),
            box("ferrure1", (1.5, 0.2, 0.1), (0, 0, 0.5), iron), box("ferrure2", (1.5, 0.2, 0.1), (0, 0, 1.25), iron),
            cyl("treuil", 0.16, 0.16, 1.2, (0, 0, 2.7), dwood, verts=6, rot=(0, math.pi / 2, 0)),
            cyl("volant", 0.4, 0.4, 0.08, (0.75, 0, 2.7), iron, verts=8, rot=(0, math.pi / 2, 0)),
            box("eau", (1.4, 0.5, 0.5), (0, 0.42, 0.45), "4f9ac4")]
    export_static("t_ecluse", objs, "script Blender")

    objs = [box("degre1", (1.6, 1.6, 0.25), (0, 0, 0.125), stone), box("degre2", (1.2, 1.2, 0.25), (0, 0, 0.375), "a39c8a")]
    try:
        for sx in (-1, 1):
            for sy in (-1, 1):
                col = archi_column("d8d0bc", 1.7, 0.09, base=True)
                place(col, (sx * 0.45, sy * 0.45, 0.5))
                for c in col:
                    decimate(c, 20)
                objs += col
        via = "Archimesh (colonnes) + script"
    except Exception as e:
        via = "script (Archimesh en echec : %s)" % e
        for sx in (-1, 1):
            for sy in (-1, 1):
                objs.append(box("col", (0.14, 0.14, 1.7), (sx * 0.45, sy * 0.45, 1.35), "d8d0bc"))
    objs += [box("dais", (1.25, 1.25, 0.16), (0, 0, 2.28), "a39c8a"),
             cyl("dome", 0.75, 0.05, 0.7, (0, 0, 2.7), "c9a44a", verts=8),
             box("chasse", (0.42, 0.3, 0.42), (0, 0, 0.95), "e7c45a"),
             cyl("chassetoit", 0.3, 0.02, 0.25, (0, 0, 1.28), "c9a44a", verts=4, rot=(0, 0, math.pi / 4)),
             box("croixV", (0.07, 0.07, 0.55), (0, 0, 3.3), "e7c45a"), box("croixH", (0.32, 0.07, 0.07), (0, 0, 3.38), "e7c45a")]
    export_static("t_reliquaire", objs, via)

    base, via = tower_base("8a857a", 2.0, 0.7)
    objs = base + [cyl("plat", 1.1, 1.1, 0.2, (0, 0, 2.1), dwood, verts=8),
                   box("affut", (0.3, 2.3, 0.24), (0, -0.1, 2.45), wood),
                   box("arcL", (1.5, 0.12, 0.12), (-0.7, -0.75, 2.6), dwood, rot=(0, 0, 0.32)),
                   box("arcR", (1.5, 0.12, 0.12), (0.7, -0.75, 2.6), dwood, rot=(0, 0, -0.32)),
                   box("carreau", (0.08, 2.0, 0.08), (0, -0.5, 2.66), "d8d0bc"),
                   cyl("pointe", 0.12, 0.01, 0.4, (0, -1.7, 2.66), iron, verts=4, rot=(math.pi / 2, 0, 0)),
                   cyl("treuil", 0.14, 0.14, 0.7, (0, 0.95, 2.6), iron, verts=6, rot=(0, math.pi / 2, 0))]
    export_static("t_baliste", objs, via)

    base, via = tower_base("7f7a70", 1.6, 0.8)
    objs = base + [cyl("plat", 1.15, 1.15, 0.2, (0, 0, 1.7), dwood, verts=8),
                   box("affut", (1.7, 1.0, 0.3), (0, 0.15, 2.0), wood)]
    for i in range(7):
        xx = -0.72 + i * 0.24
        objs.append(cyl("tube%d" % i, 0.1, 0.085, 1.5 - 0.12 * abs(i - 3), (xx, -0.5, 2.28), "2b2d30" if i % 2 else "3d4046", verts=6, rot=(math.pi / 2 - 0.18, 0, 0)))
    for sx in (-0.95, 0.95):
        objs.append(cyl("roue", 0.42, 0.42, 0.1, (sx, 0.2, 2.05), dwood, verts=8, rot=(0, math.pi / 2, 0)))
    export_static("t_orgue", objs, via)

    brass, dbrass = "c9a44a", "8a6a2a"
    base, via = tower_base("8a857a", 1.5, 0.75)
    objs = base + [cyl("plat", 1.15, 1.15, 0.2, (0, 0, 1.6), dwood, verts=8),
                   box("jougL", (0.16, 0.9, 1.3), (-0.62, 0.1, 2.3), wood), box("jougR", (0.16, 0.9, 1.3), (0.62, 0.1, 2.3), wood),
                   cyl("axe", 0.07, 0.07, 1.5, (0, 0.1, 2.75), iron, verts=6, rot=(0, math.pi / 2, 0)),
                   cyl("pavillon", 0.95, 0.3, 1.5, (0, -1.0, 3.05), brass, verts=10, rot=(math.pi / 2 - 0.3, 0, 0)),
                   cyl("bord", 1.02, 0.95, 0.12, (0, -1.72, 3.27), dbrass, verts=10, rot=(math.pi / 2 - 0.3, 0, 0)),
                   cyl("gorge", 0.8, 0.5, 0.2, (0, -1.6, 3.23), "3a2e22", verts=10, rot=(math.pi / 2 - 0.3, 0, 0)),
                   cyl("tube", 0.3, 0.14, 1.5, (0, 0.35, 2.63), brass, verts=8, rot=(math.pi / 2 - 0.3, 0, 0)),
                   cyl("bague", 0.34, 0.34, 0.12, (0, -0.3, 2.83), dbrass, verts=8, rot=(math.pi / 2 - 0.3, 0, 0)),
                   box("soufflet", (0.8, 0.7, 0.5), (0, 1.0, 2.1), "6a3a2a"),
                   box("ais", (0.9, 0.8, 0.08), (0, 1.0, 2.4), dwood, rot=(0.15, 0, 0)),
                   box("levier", (0.08, 0.08, 1.0), (0.5, 1.0, 2.7), iron, rot=(0.3, 0, 0))]
    export_static("t_corne", objs, via, double=True)

    base, via = tower_base("807b70", 1.9, 0.72)
    objs = base + [cyl("plat", 1.1, 1.1, 0.2, (0, 0, 2.0), dwood, verts=8),
                   box("pivot", (0.34, 0.34, 0.5), (0, 0.1, 2.3), iron),
                   box("berceau", (0.5, 2.1, 0.22), (0, -0.2, 2.62), wood, rot=(0.1, 0, 0)),
                   cyl("fut", 0.07, 0.07, 2.5, (0, -0.75, 2.86), "c9c2a8", verts=5, rot=(math.pi / 2 + 0.1, 0, 0)),
                   cyl("fer", 0.2, 0.01, 0.55, (0, -2.2, 3.01), "d6dadf", verts=4, rot=(math.pi / 2 + 0.1, 0, 0)),
                   box("barbeL", (0.34, 0.06, 0.06), (-0.17, -1.86, 2.97), "d6dadf", rot=(0, 0, 0.7)),
                   box("barbeR", (0.34, 0.06, 0.06), (0.17, -1.86, 2.97), "d6dadf", rot=(0, 0, -0.7)),
                   box("arcL", (1.25, 0.1, 0.1), (-0.58, -0.95, 2.74), dwood, rot=(0, 0, 0.4)),
                   box("arcR", (1.25, 0.1, 0.1), (0.58, -0.95, 2.74), dwood, rot=(0, 0, -0.4)),
                   cyl("tambour", 0.36, 0.36, 0.7, (0, 0.9, 2.55), dwood, verts=8, rot=(0, math.pi / 2, 0)),
                   cyl("chaine", 0.42, 0.42, 0.42, (0, 0.9, 2.55), "55595f", verts=8, rot=(0, math.pi / 2, 0)),
                   box("manivelle", (0.08, 0.08, 0.5), (0.48, 0.9, 2.75), iron),
                   box("brin", (0.05, 1.5, 0.05), (0, 0.15, 2.8), "55595f", rot=(-0.12, 0, 0))]
    export_static("t_harpon", objs, via)

    objs = [cyl("assise", 1.15, 1.0, 0.5, (0, 0, 0.25), stone, verts=10),
            cyl("foyer", 0.8, 0.8, 0.12, (0, 0.25, 0.56), "2b2622", verts=10),
            cyl("braise", 0.55, 0.55, 0.1, (0, 0.25, 0.64), "ff7a1a", verts=8)]
    for k in range(3):
        a = k * 2 * math.pi / 3 + 0.5
        objs.append(box("pied", (0.1, 0.1, 2.1), (math.cos(a) * 0.5, 0.25 + math.sin(a) * 0.5, 1.45), iron, rot=(math.sin(a) * 0.36, -math.cos(a) * 0.36, 0)))
    objs += [cyl("chaudron", 0.5, 0.72, 0.75, (0, 0.25, 1.35), "25272a", verts=10),
             cyl("bord", 0.78, 0.78, 0.1, (0, 0.25, 1.75), "3a3d42", verts=10),
             cyl("poix", 0.66, 0.66, 0.06, (0, 0.25, 1.78), "120f0c", verts=10),
             box("montantL", (0.14, 0.14, 1.7), (-0.5, -0.55, 1.3), wood), box("montantR", (0.14, 0.14, 1.7), (0.5, -0.55, 1.3), wood),
             cyl("axe", 0.07, 0.07, 1.2, (0, -0.55, 2.05), iron, verts=6, rot=(0, math.pi / 2, 0)),
             box("bras", (0.14, 2.3, 0.14), (0, -0.75, 2.25), wood, rot=(0.35, 0, 0)),
             cyl("louche", 0.3, 0.2, 0.26, (0, -1.8, 2.72), "25272a", verts=8),
             ico("boulet", 0.2, (0, -1.8, 2.88), "1a1613", sub=1),
             box("lest", (0.5, 0.4, 0.5), (0, 0.3, 2.05), stone)]
    export_static("t_poix", objs, "script Blender", double=True)

    copper, green = "c98a4a", "5fa79a"
    objs = [box("socle", (1.5, 1.5, 0.3), (0, 0, 0.15), stone), box("socle2", (1.05, 1.05, 0.3), (0, 0, 0.45), "a39c8a"),
            cyl("mat", 0.16, 0.1, 5.0, (0, 0, 3.1), dwood, verts=7),
            box("vergue", (2.3, 0.1, 0.1), (0, 0, 3.4), wood), box("vergue2", (0.1, 1.5, 0.1), (0, 0, 4.4), wood),
            cyl("hune", 0.5, 0.36, 0.4, (0, 0, 2.5), wood, verts=8),
            cyl("tige", 0.03, 0.03, 0.9, (0, 0, 6.0), copper, verts=4),
            ico("globe", 0.3, (0, 0, 5.75), copper, sub=1),
            cyl("couronne", 0.44, 0.44, 0.06, (0, 0, 5.75), green, verts=8)]
    for sx in (-1, 1):
        objs.append(cyl("pointe", 0.07, 0.0, 0.42, (sx * 1.12, 0, 3.66), copper, verts=4))
        objs.append(ico("boule", 0.11, (sx * 1.12, 0, 3.45), green, sub=1))
        h1 = box("hauban", (0.035, 0.035, 5.3), (sx * 0.36, 0, 2.95), "3a2e22", rot=(0, -sx * 0.135, 0))
        h2 = box("hauban2", (0.035, 0.035, 4.5), (0, sx * 0.34, 2.5), "3a2e22", rot=(sx * 0.15, 0, 0))
        objs += [h1, h2]
    for k in range(4):
        a = k * math.pi / 2 + math.pi / 4
        objs.append(box("fil", (0.04, 0.04, 0.5), (math.cos(a) * 0.5, math.sin(a) * 0.5, 0.75), copper, rot=(0, 0, a)))
    export_static("t_elme", objs, "script Blender", double=True)


# ---------------------------------------------------------------- terrain

N = 56
BARS = [(20, 3.5), (140, 2.9), (255, 2.2), (320, 1.5), (80, 1.0)]
T_ABBAYE, T_MAISON, T_CHENE, T_PIN, T_SAULE, T_BUISSON, T_ROCHER, T_EPAVE, T_PONT = range(9)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


SCENES = [
    dict(file="carte.bin", p=2.0, ax=1.0, ay=1.0, warp=1.0, bars=BARS, nb=10, seed=11),
    dict(file="carte1.bin", bays=[(262, 11.5, 11.0, 6.5)], top=9.5, p=3.0, ax=1.04, ay=0.88, warp=0.4, bars=[(8, 3.5), (172, 2.9), (215, 2.2), (322, 1.5), (90, 1.0)], nb=6, grand=16, petit=70, grid=1.5, seed=21, noise=13),
    dict(file="carte2.bin", top=7.5, amp=0.12, terr=2, p=6.0, ax=0.95, ay=0.8, warp=0.18, bars=[(0, 3.5), (180, 2.9), (270, 2.2), (55, 1.5), (125, 1.0)], nb=9, grand=7, petit=22, seed=31, noise=17),
    dict(file="carte3.bin", top=7.6, amp=0.35, p=3.5, ax=0.95, ay=0.9, warp=0.55, bars=[(40, 3.5), (130, 2.9), (220, 2.2), (310, 1.5), (355, 1.0)], nb=6, grand=10, petit=34, seed=41, noise=19),
    dict(file="carte4.bin", bays=[(84, 13.5, 11.0, 5.5), (277, 14.0, 10.0, 5.0)], p=3.2, ax=0.98, ay=0.98, warp=0.3, bars=[(45, 3.5), (135, 2.9), (225, 2.2), (315, 1.5), (180, 1.0)], nb=8, grand=12, petit=20, seed=51, noise=23),
    dict(file="carte5.bin", bays=[(100, 11.5, 11.0, 6.5), (232, 13.5, 6.0, 3.0)], top=8.6, amp=0.5, p=3.0, ax=1.05, ay=0.88, warp=0.7, bars=[(15, 3.5), (165, 2.9), (195, 2.2), (345, 1.5), (270, 1.0)], nb=8, grand=8, petit=14, seed=61, noise=29),
    dict(file="carte6.bin", top=10.2, amp=0.9, p=2.6, ax=0.9, ay=0.84, warp=0.9, bars=[(30, 3.5), (100, 2.9), (200, 2.2), (250, 1.5), (320, 1.0)], nb=4, grand=8, petit=34, seed=71, noise=31),
    dict(file="carte7.bin", bays=[(298, 12.5, 11.0, 5.5), (42, 15.0, 9.0, 4.5)], top=7.2, amp=0.15, p=3.6, ax=1.05, ay=0.92, warp=0.25, bars=[(350, 3.5), (190, 2.9), (90, 2.2), (150, 1.5), (240, 1.0)], nb=7, grand=9, petit=18, seed=81, noise=37),
    dict(file="carte8.bin", top=9.0, amp=0.6, p=2.2, ax=0.92, ay=0.92, warp=0.8, bars=[(70, 3.5), (290, 2.9), (10, 2.2), (180, 1.5), (125, 1.0)], nb=6, grand=18, petit=44, seed=91, noise=41),
    # Le cirque ambulant : un ilot a l'est, relie par un banc de sable que la pleine mer recouvre.
    dict(file="carte9.bin", shape="twin", bays=[(38, 15.5, 7.5, 6.5), (200, 14.5, 6.0, 4.0)], top=8.4, amp=0.4, p=2.5, ax=0.95, ay=0.9, warp=0.6,
         bars=[(38, 3.5), (150, 2.9), (238, 1.5), (300, 1.0), (95, 0.6)],
         wrecks=[(56, 25.8), (150, 24.7), (238, 24.7), (300, 24.7), (20, 25.8)],
         extra=[(T_MAISON, 38, 21.6, 0, 1.0), (T_MAISON, 47, 19.8, 90, 0.95), (T_BUISSON, 30, 19.6, 40, 1.0), (T_BUISSON, 43, 23.6, 200, 1.0), (T_PIN, 29, 22.8, 0, 1.0), (T_BUISSON, 34, 21.0, 0, 1.0)],
         nb=6, grand=9, petit=26, seed=101, noise=43),
    # Le marche : un faubourg a l'ouest, isole par un chenal profond que seul le pont franchit.
    dict(file="carte10.bin", shape="bridge", top=8.0, amp=0.3, p=3.2, ax=0.95, ay=0.92, warp=0.35, dry=True,
         bars=[(180, 0.6), (65, 2.9), (300, 2.2), (0, 1.5), (115, 1.0)],
         wrecks=[(163, 25.6), (65, 24.7), (300, 24.7), (0, 24.7), (198, 25.6)],
         extra=[(T_MAISON, 174, 23.0, 0, 0.95), (T_MAISON, 188, 23.4, 90, 0.95), (T_BUISSON, 181, 21.6, 0, 1.0), (T_BUISSON, 168, 22.2, 120, 1.0), (T_PIN, 193, 21.9, 0, 1.0)],
         nb=8, grand=8, petit=30, grid=1.5, seed=111, noise=47),
    # Le moulin a maree : un croissant referme sur une lagune que seules les grandes marees vident.
    dict(file="carte11.bin", shape="lagoon", top=7.0, amp=0.35, p=2.8, ax=1.0, ay=0.96, warp=0.45, dry=True,
         bars=[(90, 3.5), (200, 2.9), (330, 2.2), (265, 1.5), (150, 1.0)],
         nb=6, grand=10, petit=30, seed=121, noise=53),
]


def polar(ang, r):
    a = math.radians(ang)
    return N / 2 + r * math.cos(a), N / 2 + r * math.sin(a)


def blob(xs, ys, ang, r, ra, rb, wob):
    # distance normalisee a une ellipse posee a (ang, r) : ra le long du rayon, rb en travers
    cx, cy = polar(ang, r)
    a = math.radians(ang)
    dx, dy = xs - cx, ys - cy
    return np.hypot((dx * math.cos(a) + dy * math.sin(a)) / ra, (-dx * math.sin(a) + dy * math.cos(a)) / rb) + wob


def ridge(h, xs, ys, p0, p1, crest, width=1.5):
    (x0, y0), (x1, y1) = p0, p1
    vx, vy = x1 - x0, y1 - y0
    t = np.clip(((xs - x0) * vx + (ys - y0) * vy) / max(vx * vx + vy * vy, 1e-6), 0, 1)
    m = np.exp(-(np.hypot(xs - x0 - t * vx, ys - y0 - t * vy) / width) ** 2)
    return np.where(m > 0.02, np.maximum(h, h + (crest - h) * np.minimum(1, m * 1.6)), h)


def shape_twin(h, xs, ys, rc, th, nz, w2):
    A = 38
    d = blob(xs, ys, A, 21.3, 4.3, 7.2, 0.12 * w2)
    isl = 6.6 - 1.65 * smooth(0.45, 1.0, d) - 4.5 * smooth(1.0, 1.45, d) + 0.35 * (nz - 0.5)
    h = np.where(d < 1.47, np.maximum(h, isl), h)
    h = ridge(h, xs, ys, polar(A, 10.5), polar(A, 19.0), 3.7, 1.9)
    h = ridge(h, xs, ys, polar(56, 25.8), polar(50, 24.0), 3.5)
    h = ridge(h, xs, ys, polar(20, 25.8), polar(26, 24.0), 2.2)
    return h, []


def shape_bridge(h, xs, ys, rc, th, nz, w2):
    da = np.abs((th - 180 + 180) % 360 - 180)
    inner = smooth(17.5, 18.4, rc)
    arc = inner * (1 - smooth(20.4, 21.3, rc)) * (1 - smooth(36, 40, da))
    side = np.exp(-(np.radians(da - 38) * rc / 1.5) ** 2) * inner
    cut = np.clip(np.maximum(arc, side * 1.4), 0, 1)
    h = h + (-1.9 + 0.3 * (nz - 0.5) - h) * cut
    d = blob(xs, ys, 180, 23.5, 2.9, 7.6, 0.08 * w2)
    isl = 5.75 - 0.85 * smooth(0.6, 0.97, d) - 4.4 * smooth(0.97, 1.35, d) - 2.4 * smooth(1.35, 1.6, d) + 0.2 * (nz - 0.5)
    h = np.where(d < 1.7, np.maximum(h, isl), h)
    h = ridge(h, xs, ys, polar(163, 25.6), polar(172, 25.2), 3.5)
    h = ridge(h, xs, ys, polar(198, 25.6), polar(189, 25.2), 2.9)
    x = xs - N / 2
    lat = np.abs(ys - N / 2)
    on = (x <= -16.0) & (x >= -21.0)
    deck = 5.3 - 7.3 * smooth(1.0, 2.0, lat)
    h = np.where(on & (lat < 2.0), np.maximum(h, deck), h)
    marks = [(T_PONT, N / 2 - r, N / 2, 0, 1.45) for r in (17.0, 18.0, 19.0, 20.0, 21.0)]
    return h, marks


def shape_lagoon(h, xs, ys, rc, th, nz, w2):
    d = blob(xs, ys, 90, 14.5, 9.4, 12.0, 0.14 * w2)
    lag = 1 - smooth(0.5, 1.04, d)
    h = h + (1.5 + 0.5 * (nz - 0.5) - h) * lag * lag * (3 - 2 * lag)
    h = ridge(h, xs, ys, polar(50, 18.6), polar(130, 18.6), 3.45, 1.0)
    h = ridge(h, xs, ys, polar(90, 12.0), polar(90, 20.5), 3.5, 1.3)
    return h, []


def make_terrain(si=0):
    sc = SCENES[si]
    bars = sc["bars"]
    via = "A.N.T.Landscape"
    V = N + 1
    try:
        r = bpy.ops.mesh.landscape_add(subdivision_x=V, subdivision_y=V, mesh_size_x=float(N), mesh_size_y=float(N), mesh_size=float(N),
                                       noise_type="hetero_terrain", basis_type="BLENDER", noise_size=0.55, noise_depth=6, height=1.0,
                                       random_seed=sc.get("noise", 7), edge_falloff="0", maximum=10.0, minimum=-10.0, strata_type="0",
                                       at_cursor=False, smooth_mesh=False, tri_face=False, refresh=True)
        land = bpy.context.active_object
        co = np.array([tuple(v.co) for v in land.data.vertices])
        if len(co) != V * V:
            raise RuntimeError("grille %d au lieu de %d" % (len(co), V * V))
        order = np.lexsort((co[:, 0], co[:, 1]))
        z = co[order, 2].reshape(V, V)
        nz = (z - z.min()) / max(z.max() - z.min(), 1e-6)
    except Exception as e:
        via = "script (ANT en echec : %s)" % e
        nz = np.array([[0.5 + 0.5 * noise.noise(Vector((x * 0.09, y * 0.09, 3.1 + si))) for x in range(V)] for y in range(V)])
        if si >= 9:
            nz = np.clip(nz + np.array([[0.22 * noise.noise(Vector((x * 0.21, y * 0.21, 5.7 + si))) + 0.1 * noise.noise(Vector((x * 0.47, y * 0.47, 9.3 + si))) for x in range(V)] for y in range(V)]), 0, 1)

    P, AX, AY = sc["p"], sc["ax"], sc["ay"]
    ys, xs = np.mgrid[0:V, 0:V].astype(float)
    dx, dy = xs - N / 2, ys - N / 2
    rc = np.hypot(dx, dy)
    rs = (np.abs(dx / AX) ** P + np.abs(dy / AY) ** P) ** (1.0 / P)
    rr = rc + (rs - rc) * smooth(5.0, 11.5, rc)
    th = np.degrees(np.arctan2(dy, dx)) % 360
    tr = np.radians(th)
    o2 = si * 3.7
    w2 = np.array([[noise.noise(Vector((x * 0.1, y * 0.1, 8.4 + o2))) for x in range(V)] for y in range(V)])
    w3 = np.array([[noise.noise(Vector((x * 0.23, y * 0.23, 2.2 + o2))) for x in range(V)] for y in range(V)])
    warp = (1.1 * np.sin(2 * tr + 0.9) + 0.9 * np.sin(3 * tr + 2.6) + 0.5 * np.sin(5 * tr + 4.1) + 4.0 * w2 + 1.6 * w3) * sc["warp"]
    rr0 = rr
    rr = rr0 + warp * smooth(11.5, 17.0, rr0) + 0.9 * smooth(19.0, 23.0, rr0)
    for ang, rad, deep, wide in sc.get("bays", []):
        for da, dr, kd, kw in ((0, 0.0, 1.0, 1.0), (14, 1.5, 0.6, 0.6), (-11, 2.5, 0.45, 0.5)):
            a = math.radians(ang + da)
            bx, by = N / 2 + (rad + dr) * math.cos(a), N / 2 + (rad + dr) * math.sin(a)
            d = np.maximum(0.0, np.hypot(xs - bx, ys - by) + 2.4 * w2 + 1.3 * w3)
            rr = rr + deep * kd * np.exp(-(d / (wide * kw)) ** 2) * smooth(5.5, 8.5, rc)
    TOP = sc.get("top", 11.0)
    h = np.full((V, V), TOP)
    h = np.where(rr > 4, TOP - (TOP - 5.9) * smooth(4, 12.5, rr), h)
    if sc.get("terr"):
        st = (TOP - 5.9) / sc["terr"]
        u = np.clip((h - 5.9) / st, 0, sc["terr"])
        h = np.where(rr <= 12.5, 5.9 + st * (np.floor(u) + smooth(0.72, 1.0, u - np.floor(u))), h)
    h = np.where(rr > 12.5, 5.9 - 0.8 * smooth(12.5, 14.5, rr), h)
    h = np.where(rr > 14.5, 5.1 - 0.4 * smooth(14.5, 17.2, rr), h)
    h = np.where(rr > 17.2, 4.7 - 4.3 * smooth(17.2, 19.6, rr), h)
    h = np.where(rr > 21.6, 0.4 + 2.6 * smooth(21.6, 23.2, rr), h)
    h = np.where(rr > 26.2, 3.0 - 5.0 * smooth(26.2, 29.5, rr), h)
    amp = np.where(rr < 4, 0.1, np.where(rr < 12.5, sc.get("amp", 0.8), np.where(rr < 17.6, 0.12, 0.5)))
    h = h + (nz - 0.5) * 2 * amp
    for ang, crest in bars:
        d = np.abs((th - ang + 180) % 360 - 180)
        arc = np.radians(d) * rc
        m = np.exp(-(arc / 1.7) ** 2) * smooth(13.5, 15.5, rr0) * (1 - smooth(25.5, 27.0, rr0))
        bar = crest + 0.25 * (nz - 0.5)
        h = np.where(m > 0.02, np.maximum(h, h + (bar - h) * np.minimum(1, m * 1.6)), h)
    marks = []
    if sc.get("shape"):
        h, marks = globals()["shape_" + sc["shape"]](h, xs, ys, rc, th, nz, w2)
    h = np.where(rc < 4.5, TOP, h)

    def pos(a, r):
        c, s_ = math.cos(a), math.sin(a)
        m = (abs(c / AX) ** P + abs(s_ / AY) ** P) ** (1.0 / P)
        k = r / m if r > 11.5 else r * (1 + (1 / m - 1) * float(smooth(5.0, 11.5, r)))
        return N / 2 + c * k, N / 2 + s_ * k

    objs = [(T_ABBAYE, N / 2, N / 2, 0, 1.0)]
    rnd = random.Random(sc["seed"])
    taken = []

    def free(x, y, d):
        return all(math.hypot(x - a, y - b) > d + e for a, b, e in taken)

    def hat(x, y):
        return float(h[int(round(y)), int(round(x))])

    objs += marks
    for t, x, y, ang, s2 in marks:
        taken.append((x, y, 2.2))
    for t, ang, r, rot, s2 in sc.get("extra", []):
        x, y = polar(ang, r)
        if t == T_MAISON:
            xi, yi = int(round(x)), int(round(y))
            h[yi - 1:yi + 3, xi - 1:xi + 3] = float(h[yi - 1:yi + 3, xi - 1:xi + 3].mean())
        objs.append((t, x, y, rot, s2))
        taken.append((x, y, 2.0 if t == T_MAISON else 0.9))
    for ang, wr in sc.get("wrecks") or [(b[0], 24.7) for b in bars]:
        x, y = polar(ang, wr) if sc.get("wrecks") else pos(math.radians(ang), wr)
        xi, yi = int(round(x)), int(round(y))
        h[yi - 1:yi + 2, xi - 1:xi + 2] = np.maximum(h[yi - 1:yi + 2, xi - 1:xi + 2], 3.3)
        objs.append((T_EPAVE, x, y, (ang + 90) % 360, 1.0))
        taken.append((x, y, 2.5))
    bar_angles = [b[0] for b in bars] + [w[0] for w in sc.get("wrecks", [])]

    def near_bar(x, y):
        t = math.degrees(math.atan2(y - N / 2, x - N / 2)) % 360
        return min(abs((t - b + 180) % 360 - 180) for b in bar_angles) < 13

    k = tries = 0
    while k < sc["nb"] and tries < 4000:
        tries += 1
        a, r = rnd.uniform(0, 2 * math.pi), rnd.uniform(6.8, 12.6)
        x, y = pos(a, r)
        if free(x, y, 1.3) and not near_bar(x, y) and (not (sc.get("bays") or sc.get("dry")) or hat(x, y) > 5.5):
            xi, yi = int(round(x)), int(round(y))
            h[yi - 1:yi + 3, xi - 1:xi + 3] = float(h[yi - 1:yi + 3, xi - 1:xi + 3].mean())
            ang = (math.degrees(a) + rnd.choice((0, 90))) % 360 if si == 0 else rnd.choice((0, 90, 180, 270))
            objs.append((T_MAISON, x, y, ang, rnd.uniform(0.9, 1.1)))
            taken.append((x, y, 2.0))
            k += 1
    if si == 0:
        k = tries = 0
        while k < 44 and tries < 6000:
            tries += 1
            a, r = rnd.uniform(0, 2 * math.pi), rnd.uniform(7.3, 14.2)
            x, y = pos(a, r)
            if free(x, y, 0.6) and not near_bar(x, y) and hat(x, y) > 5.15:
                objs.append((rnd.choice((T_CHENE, T_CHENE, T_PIN, T_SAULE, T_BUISSON)), x, y, rnd.uniform(0, 360), rnd.uniform(0.8, 1.2)))
                taken.append((x, y, 0.9))
                k += 1
        objs = [o for o in objs if o[0] not in (T_CHENE, T_SAULE)]
    else:
        grid = sc.get("grid", 0)
        for kind, count in ((T_PIN, sc["grand"]), (T_BUISSON, sc["petit"])):
            k = tries = 0
            while k < count and tries < 8000:
                tries += 1
                a, r = rnd.uniform(0, 2 * math.pi), rnd.uniform(7.3, 14.4)
                x, y = pos(a, r)
                ang = rnd.uniform(0, 360)
                if grid and kind == T_BUISSON:
                    x, y = round(x / grid) * grid + 0.3, round(y / (grid * 1.5)) * grid * 1.5 + 0.2
                    ang = rnd.uniform(-8, 8) % 360
                if free(x, y, 0.45 if kind == T_BUISSON else 0.6) and (kind == T_BUISSON or not near_bar(x, y)) and hat(x, y) > 5.15:
                    objs.append((kind, x, y, ang, rnd.uniform(0.85, 1.15)))
                    taken.append((x, y, 0.7 if kind == T_BUISSON else 0.9))
                    k += 1
    k = tries = 0
    while k < 26 and tries < 6000:
        tries += 1
        a, r = rnd.uniform(0, 2 * math.pi), rnd.uniform(18.6, 27.0)
        x, y = pos(a, r)
        if 1 < x < N - 1 and 1 < y < N - 1 and free(x, y, 0.8) and not near_bar(x, y):
            objs.append((T_ROCHER, x, y, rnd.uniform(0, 360), rnd.uniform(0.7, 1.5)))
            taken.append((x, y, 1.0))
            k += 1

    with open(os.path.join(OUT, sc["file"]), "wb") as f:
        f.write(b"BMP1")
        f.write(struct.pack("<H", N))
        f.write(np.clip(np.round(h * 256), -32767, 32767).astype("<i2").tobytes())
        f.write(np.clip(np.round(nz * 255), 0, 255).astype(np.uint8).tobytes())
        f.write(struct.pack("<H", len(objs)))
        for t, x, y, ang, s2 in objs:
            f.write(struct.pack("<BhhBB", t, int(round(x * 256)), int(round(y * 256)), int(ang / 360 * 256) % 256, int(s2 * 64)))
    log(sc["file"], "objets", len(objs), "hmin", round(float(h.min()), 2), "hmax", round(float(h.max()), 2), "via", via)


def layer3(objs):
    for o in objs:
        o["layer"] = 3
    return objs


def make_chapel():
    st, st2, rf, rfd = "aaa69a", "8f8b80", "3d4650", "323a44"
    o = [box("socle", (11.6, 4.4, 0.3), (1.0, 0, 0.15), "77756d")]
    o.append(box("nef", (5.6, 3.2, 3.6), (1.2, 0, 1.8), st))
    roof = prism("toit_nef", -1.6, 4.0, -1.75, 1.75, 3.6, 2.6, rf)
    o.append(box("mur_cloche", (0.5, 3.4, 6.2), (-1.85, 0, 3.1), st2))
    o.append(prism("pignon", -2.1, -1.6, -1.7, 1.7, 6.2, 1.5, st2))
    for s in (-1, 1):
        for x in (-0.6, 1.2, 3.0):
            o.append(box("contrefort", (0.34, 0.36, 2.9), (x, s * 1.78, 1.45), st2))
            o.append(prism("chaperon", x - 0.17, x + 0.17, s * 1.78 - 0.18, s * 1.78 + 0.18, 2.9, 0.3, st))
        o.append(box("muret", (6.6, 0.22, 0.75), (2.6, s * 2.08, 0.67), st2))
    o.append(cyl("abside", 1.35, 1.35, 3.0, (4.55, 0, 1.5), st2, verts=8, rot=(0, 0, math.pi / 8)))
    o.append(cyl("toit_abside", 1.35, 0.04, 1.4, (4.55, 0, 3.7), rfd, verts=8, rot=(0, 0, math.pi / 8)))
    for i, sz in enumerate((1.5, 1.1, 0.7)):
        o.append(box("marche", (sz, sz, 0.24), (-3.75, 0, 0.42 + i * 0.24), st2 if i % 2 else st))
    o.append(box("fut", (0.22, 0.22, 2.7), (-3.75, 0, 2.25), st))
    o.append(box("bras_croix", (0.22, 1.15, 0.22), (-3.75, 0, 3.0), st))
    o.append(cyl("lanterne", 0.42, 0.36, 4.0, (6.1, 0, 2.3), st, verts=6))
    o.append(cyl("lanterne_tete", 0.5, 0.5, 0.8, (6.1, 0, 4.7), st2, verts=6))
    o.append(cyl("lanterne_toit", 0.62, 0.02, 1.1, (6.1, 0, 5.65), rfd, verts=6))
    d = [box("porte", (0.1, 1.1, 2.1), (-2.12, 0, 1.35), "33261a"), box("linteau", (0.12, 1.4, 0.2), (-2.12, 0, 2.5), st)]
    d.append(cyl("oculus", 0.5, 0.5, 0.1, (-2.12, 0, 3.9), "c9a44a", verts=8, rot=(0, math.pi / 2, 0)))
    d.append(box("baie_cloche", (0.1, 0.75, 1.2), (-2.12, 0, 5.4), "20242a"))
    d.append(box("cloche", (0.12, 0.42, 0.5), (-2.14, 0, 5.25), "b08a3a"))
    for s in (-1, 1):
        for i, x in enumerate((0.3, 2.1)):
            d.append(box("vitrail", (0.55, 0.1, 1.7), (x, s * 1.62, 2.2), "3f6f8f" if i else "8f3f3f"))
        for a in range(3):
            d.append(box("feu", (0.3, 0.06, 0.5), (6.1 + 0.3 * math.cos(a * 2.1), s * 0.44, 4.7), "f0c65a"))
        d.append(box("mousse", (1.6, 0.06, 0.5), (1.9, s * 1.63, 0.6), "6f7f5a"))
    roof["double"] = 1
    export_static("d1_centre", o + [roof] + layer3(d), "script Blender")


def make_vault():
    st, st2, rf = "b3afa2", "928e83", "4a5058"
    o = [box("base", (3.6, 2.8, 0.25), (0, 0, 0.125), "7d7a72")]
    o.append(box("corps", (2.9, 2.2, 2.1), (0.15, 0, 1.3), st))
    o.append(box("corniche", (3.3, 2.5, 0.18), (0, 0, 2.44), st2))
    roof = prism("toit", -1.65, 1.65, -1.25, 1.25, 2.53, 0.95, rf)
    for s in (-1, 1):
        o.append(cyl("colonne", 0.15, 0.13, 2.1, (-1.5, s * 0.85, 1.3), st2, verts=6))
    o.append(box("croix_v", (0.14, 0.14, 0.9), (-1.5, 0, 3.75), st2))
    o.append(box("croix_h", (0.14, 0.55, 0.14), (-1.5, 0, 3.9), st2))
    o.append(cyl("urne", 0.22, 0.12, 0.5, (1.4, 0, 3.6), st2, verts=6))
    d = [box("porte", (0.08, 0.85, 1.55), (-1.32, 0, 1.05), "2b302c"), box("ferrure", (0.1, 0.5, 0.08), (-1.33, 0, 1.3), "8a7a4a")]
    d.append(box("ferrure2", (0.1, 0.08, 0.7), (-1.33, 0, 1.25), "8a7a4a"))
    for s in (-1, 1):
        d.append(box("mousse", (1.7, 0.06, 0.45), (0.3, s * 1.12, 0.5), "6d7d58"))
        d.append(box("plaque", (0.9, 0.06, 0.5), (0.2, s * 1.12, 1.6), "8d897e"))
    roof["double"] = 1
    allo = o + [roof] + layer3(d)
    place(allo, scale=0.8)
    export_static("d1_bati", allo, "script Blender")


def make_cypress():
    rnd = random.Random(4)
    o = [cyl("tronc", 0.2, 0.14, 1.1, (0, 0, 0.55), "4a3a2a", verts=6)]
    prof = [0.62, 0.86, 0.92, 0.84, 0.7, 0.54, 0.38, 0.22]
    cols = ["2c5240", "254838", "335c46", "2a4f3c"]
    z = 0.7
    for i, r in enumerate(prof):
        dpt = 1.25 - i * 0.04
        c = cyl("etage%d" % i, r, r * 0.3, dpt, (rnd.uniform(-0.05, 0.05), rnd.uniform(-0.05, 0.05), z + dpt / 2), cols[i % 4], verts=7, rot=(0, 0, rnd.uniform(0, 1)))
        for v in c.data.vertices:
            v.co.x += rnd.uniform(-0.05, 0.05)
            v.co.y += rnd.uniform(-0.05, 0.05)
        o.append(c)
        z += dpt * 0.62
    export_static("d1_grand", o, "script Blender")


def make_tomb():
    st, st2 = "a6a297", "8d897e"
    o = [box("dalle", (1.3, 0.6, 0.14), (0.15, 0, 0.07), "96938a"), box("stele", (0.14, 0.6, 0.7), (-0.55, 0, 0.35), st)]
    o.append(prism("stele_haut", -0.62, -0.48, -0.3, 0.3, 0.7, 0.22, st))
    o.append(box("socle_croix", (0.42, 0.42, 0.16), (-0.4, 0.95, 0.08), st2))
    o.append(box("croix_v", (0.12, 0.12, 1.0), (-0.4, 0.95, 0.6), st))
    o.append(box("croix_h", (0.12, 0.52, 0.12), (-0.4, 0.95, 0.82), st))
    o.append(box("tertre", (1.1, 0.5, 0.1), (0.2, 0.95, 0.05), "5f6b45"))
    o.append(box("penchee", (0.12, 0.46, 0.58), (-0.45, -0.9, 0.27), st2, rot=(0, -0.16, 0.2)))
    d = [box("mousse", (0.5, 0.3, 0.04), (0.4, 0.1, 0.15), "6d7d58"), box("fleurs", (0.16, 0.16, 0.1), (-0.3, 0.0, 0.2), "b0483f")]
    export_static("d1_petit", o + layer3(d), "script Blender")


def shift(o, x=0.0, y=0.0, z=0.0):
    o.location = (x, y, z)
    return o


def make_harbour():
    st, wall, red = "8a877e", "cbbd9f", "b5443a"
    slate = ["4f5a66", "58636f", "465058"]
    o = [box("socle", (11.6, 4.4, 0.3), (1.0, 0, 0.15), st)]
    for i in range(5):
        r0, r1 = 1.45 - i * 0.066, 1.45 - (i + 1) * 0.066
        o.append(cyl("phare%d" % i, r0, r1, 1.6, (-3.4, 0, 1.1 + i * 1.6), red if i % 2 else "e8e3d4", verts=10))
    o.append(cyl("galerie", 1.6, 1.6, 0.22, (-3.4, 0, 8.4), "55514b", verts=10))
    o.append(cyl("lanterne", 0.85, 0.85, 1.2, (-3.4, 0, 9.1), "f2d476", verts=8))
    o.append(cyl("coiffe", 1.05, 0.05, 1.2, (-3.4, 0, 10.3), red, verts=8))
    o.append(box("corps", (6.2, 3.4, 3.2), (1.4, 0, 1.9), wall))
    o.append(shift(gable_wall(6.2, 3.4, 1.9, 3.5, wall), 1.4))
    roof = shift(tiled_roof(6.2, 3.4, 1.9, 3.5, slate, seed=2), 1.4)
    roof["double"] = 1
    o.append(cyl("mat", 0.07, 0.05, 5.6, (5.9, 0, 3.1), "5a4630", verts=5))
    flag = box("pavillon", (0.9, 0.03, 0.55), (5.42, 0, 5.5), red)
    flag["double"] = 1
    for s in (-1, 1):
        o.append(box("affut", (0.7, 0.4, 0.25), (5.2, s * 1.5, 0.45), "5a4630"))
        o.append(cyl("canon", 0.17, 0.13, 1.2, (5.35, s * 1.5, 0.72), "2e2e30", verts=7, rot=(0, math.pi / 2, 0)))
    d = []
    for s in (-1, 1):
        for x in (-0.6, 1.4, 3.4):
            d.append(box("arche", (1.0, 0.1, 1.7), (x, s * 1.72, 1.15), "3a332c"))
            d.append(box("fenetre", (0.5, 0.1, 0.6), (x, s * 1.72, 2.85), "e3c66a"))
    d.append(box("porte_phare", (0.1, 0.8, 1.6), (-4.84, 0, 1.1), "3a2a1a"))
    for z in (3.6, 6.6):
        d.append(box("meurtriere", (0.1, 0.3, 0.7), (-4.6 + z * 0.035, 0, z), "2a2e33"))
    export_static("d2_centre", o + [roof, flag] + layer3(d), "script Blender")


def make_warehouse():
    def extra(w, d, wh):
        e = [box("portail", (0.1, 1.5, 1.7), (-w / 2 - 0.03, 0, 1.25), "5a4028"), box("portail_fer", (0.12, 0.08, 1.7), (-w / 2 - 0.04, 0, 1.25), "2e2a26")]
        e.append(box("lucarne", (0.1, 0.7, 0.8), (-w / 2 - 0.03, 0, wh + 0.7), "3a2a1a"))
        e.append(box("potence", (1.0, 0.14, 0.14), (-w / 2 - 0.45, 0, wh + 1.25), "4a3526"))
        e.append(box("corde", (0.04, 0.04, 1.0), (-w / 2 - 0.85, 0, wh + 0.7), "d8cfae"))
        e.append(box("ballot", (0.45, 0.45, 0.4), (-w / 2 - 0.85, 0, wh + 0.05), "a8895a"))
        return e
    make_house("d2_bati", 3.8, 3.0, 2.7, "b9ab92", ["4f5a66", "58636f", "465058"], 5, timber=False, extra=extra)


def make_crane():
    wd, wd2 = "5a4630", "8a6a44"
    o = [box("semelle", (1.6, 1.3, 0.25), (0, 0, 0.125), wd), cyl("fut", 0.17, 0.14, 4.4, (0, 0, 2.4), wd, verts=6)]
    o.append(box("fleche", (0.16, 0.16, 3.6), (1.05, 0, 4.75), wd, rot=(0, 1.05, 0)))
    o.append(box("jambe", (0.12, 0.12, 2.6), (0.75, 0, 3.3), wd2, rot=(0, 0.62, 0)))
    o.append(box("contrefiche", (0.12, 0.12, 2.2), (-0.55, 0, 1.0), wd2, rot=(0, -0.55, 0)))
    wheel = cyl("roue", 0.95, 0.95, 0.5, (-0.15, 0, 1.25), wd2, verts=10, rot=(math.pi / 2, 0, 0))
    wheel["double"] = 1
    o.append(cyl("moyeu", 0.14, 0.14, 0.9, (-0.15, 0, 1.25), wd, verts=6, rot=(math.pi / 2, 0, 0)))
    o.append(box("corde", (0.04, 0.04, 2.9), (2.6, 0, 4.2), "d8cfae"))
    o.append(box("caisse", (0.6, 0.6, 0.5), (2.6, 0, 2.5), "9a7a4e"))
    o.append(box("sangle", (0.64, 0.1, 0.54), (2.6, 0, 2.5), "3a3226"))
    export_static("d2_grand", o + [wheel], "script Blender")


def barrel(x, y, z=0.36, lying=False):
    rot = (math.pi / 2, 0, 0.5) if lying else (0, 0, 0)
    o = [cyl("tonneau", 0.3, 0.3, 0.72, (x, y, z), "8a623c", verts=8, rot=rot)]
    for k in (-0.2, 0.2):
        loc = (x + k * math.sin(0.5), y - k * math.cos(0.5), z) if lying else (x, y, z + k)
        o.append(cyl("cercle", 0.32, 0.32, 0.07, loc, "34312e", verts=8, rot=rot))
    return o


def make_barrels():
    o = barrel(-0.35, 0.1) + barrel(0.3, -0.35) + barrel(0.35, 0.5, z=0.3, lying=True)
    o.append(box("caisse", (0.55, 0.55, 0.5), (-0.45, -0.6, 0.25), "a8895a", rot=(0, 0, 0.3)))
    o.append(box("couvercle", (0.6, 0.6, 0.06), (-0.45, -0.6, 0.52), "8a6f44", rot=(0, 0, 0.3)))
    o.append(cyl("cordage", 0.28, 0.24, 0.14, (-0.6, 0.75, 0.07), "d0c49a", verts=8))
    export_static("d2_petit", o, "script Blender")


def make_saltbarn():
    wood, thatch = "8a6e4c", ["b89a5a", "a88a4e", "c4a868"]
    o = [box("socle", (11.6, 4.4, 0.3), (1.0, 0, 0.15), "9a958a")]
    o.append(cyl("moulin", 1.5, 1.05, 6.0, (-3.4, 0, 3.3), "ded8c8", verts=10))
    o.append(cyl("calotte", 1.25, 0.08, 1.6, (-3.4, 0, 7.1), "6a5a48", verts=10))
    o.append(cyl("axe", 0.1, 0.1, 0.9, (-4.7, 0, 6.2), "4a3526", verts=5, rot=(0, math.pi / 2, 0)))
    sails = []
    for k in range(4):
        a = k * math.pi / 2 + 0.45
        cy, cz = -math.sin(a) * 1.75, 6.2 + math.cos(a) * 1.75
        o.append(box("verge", (0.1, 0.1, 3.3), (-5.05, cy, cz), "4a3526", rot=(a, 0, 0)))
        v = box("voile", (0.04, 0.62, 2.5), (-5.1, cy - math.cos(a) * 0.36 - math.sin(a) * 0.25, cz - math.sin(a) * 0.36 + math.cos(a) * 0.25), "e4dcc4", rot=(a, 0, 0))
        v["double"] = 1
        sails.append(v)
    o.append(box("grange", (6.4, 3.6, 2.2), (1.5, 0, 1.4), wood))
    o.append(shift(gable_wall(6.4, 3.6, 2.6, 2.5, wood), 1.5))
    roof = shift(tiled_roof(6.4, 3.6, 2.6, 2.5, thatch, over=0.55, seed=4), 1.5)
    roof["double"] = 1
    o.append(cyl("mulon", 1.0, 0.06, 1.3, (5.75, 0, 0.95), "f4f2ea", verts=9))
    d = [box("porte_moulin", (0.1, 0.8, 1.6), (-4.88, 0, 1.1), "3a2a1a"), box("lucarne", (0.1, 0.5, 0.6), (-4.6, 0, 4.4), "2a2e33")]
    for s in (-1, 1):
        d.append(box("portes", (1.8, 0.1, 1.7), (1.5, s * 1.82, 1.15), "4a3526"))
        d.append(box("barre", (1.8, 0.12, 0.1), (1.5, s * 1.83, 1.3), "2e2a26"))
        for x in (-0.9, 3.9):
            d.append(box("planche", (0.08, 0.1, 2.0), (x, s * 1.82, 1.4), "6f5638"))
    export_static("d3_centre", o + [roof] + sails + layer3(d), "script Blender")


def make_hut():
    def extra(w, d, wh):
        e = [box("panier", (0.5, 0.4, 0.4), (-w * 0.3, -d / 2 - 0.3, 0.2), "c8b88a"), box("sel", (0.4, 0.3, 0.1), (-w * 0.3, -d / 2 - 0.3, 0.44), "f4f2ea")]
        e.append(box("rateau", (0.06, 0.06, 1.8), (w * 0.38, -d / 2 - 0.1, 0.95), "6f5638", rot=(0.12, 0, 0)))
        return e
    make_house("d3_bati", 3.4, 2.8, 1.9, "e9e4d6", ["b89a5a", "a88a4e", "c4a868"], 7, timber=False, extra=extra)


def make_mulon():
    o = [cyl("mulon", 1.45, 0.08, 2.0, (0, 0, 1.0), "f2f0e8", verts=10), cyl("mulon2", 0.85, 0.06, 1.1, (1.55, 0.6, 0.55), "e8e6dc", verts=8)]
    o.append(cyl("pied", 1.6, 1.45, 0.16, (0, 0, 0.08), "cfcabb", verts=10))
    o.append(cyl("perche", 0.05, 0.04, 3.6, (-1.2, -0.9, 1.8), "5a4630", verts=5))
    fl = box("fanion", (0.5, 0.03, 0.3), (-0.95, -0.9, 3.4), "b5443a")
    fl["double"] = 1
    o.append(box("brouette", (0.7, 0.45, 0.28), (1.2, -1.1, 0.4), "7a5c3a"))
    o.append(cyl("roue", 0.2, 0.2, 0.08, (1.65, -1.1, 0.2), "3a3226", verts=8, rot=(math.pi / 2, 0, 0)))
    o.append(box("bras", (0.8, 0.05, 0.05), (0.75, -1.1, 0.45), "5a4630", rot=(0, -0.2, 0)))
    o.append(box("pelle", (0.06, 0.06, 1.3), (-0.4, 1.3, 0.7), "6f5638", rot=(0.5, 0, 0)))
    export_static("d3_grand", o + [fl], "script Blender")


def make_reeds():
    rnd = random.Random(8)
    o = []
    for i in range(16):
        x, y, hh = rnd.uniform(-0.5, 0.5), rnd.uniform(-0.5, 0.5), rnd.uniform(0.9, 1.7)
        rx, ry = rnd.uniform(-0.18, 0.18), rnd.uniform(-0.18, 0.18)
        b = box("tige", (0.06, 0.02, hh), (x, y, hh / 2), rnd.choice(("7f8f4a", "93a058", "6d7d40")), rot=(rx, ry, rnd.uniform(0, 3)))
        b["double"] = 1
        o.append(b)
        if i % 3 == 0:
            o.append(box("epi", (0.1, 0.1, 0.34), (x + ry * hh * 0.5, y - rx * hh * 0.5, hh + 0.05), "6a4a2e", rot=(rx, ry, 0)))
    export_static("d3_petit", o, "script Blender")


def make_keep():
    rnd = random.Random(3)
    st, st2, dk = "a59d8b", "8f8878", "22252a"
    o = [box("socle", (11.6, 4.4, 0.3), (1.0, 0, 0.15), "7f7a6e")]
    o.append(box("donjon", (3.0, 3.0, 8.4), (-3.3, 0, 4.5), st))
    o.append(box("chemin", (3.3, 3.3, 0.3), (-3.3, 0, 8.6), st2))
    for i in range(4):
        for j in range(4):
            if (i in (0, 3) or j in (0, 3)) and not (i == 3 and j >= 2) and rnd.random() > 0.12:
                o.append(box("merlon", (0.55, 0.55, rnd.choice((0.7, 0.7, 0.45))), (-4.5 + i * 0.8, -1.2 + j * 0.8, 9.1), st))
    o.append(box("mur_n", (6.0, 0.45, 3.4), (1.6, 1.65, 2.0), st))
    for i in range(6):
        if i % 2 == 0:
            o.append(box("merlon_n", (0.6, 0.45, 0.5), (-1.1 + i * 1.08, 1.65, 3.95), st))
    for i, hh in enumerate((3.3, 2.5, 1.3, 0.7)):
        o.append(box("mur_s", (1.5, 0.45, hh), (-0.65 + i * 1.5, -1.65, 0.3 + hh / 2), st if i % 2 else st2))
    o.append(box("pignon", (0.45, 3.75, 4.3), (4.6, 0, 2.45), st))
    o.append(prism("pignon_haut", 4.375, 4.825, -1.875, 1.875, 4.6, 1.5, st))
    for i in range(11):
        o.append(ico("herbe", rnd.uniform(0.35, 0.7), (rnd.uniform(-0.6, 3.9), rnd.uniform(-1.1, 1.2), 0.3), rnd.choice(("5f7f40", "557538", "6a8a48")), sub=1, scale=(1.3, 1.0, 0.22), jitter=0.12, seed=rnd.randrange(9999)))
    for i in range(9):
        sz = rnd.uniform(0.25, 0.6)
        o.append(box("gravat", (sz, sz * 0.8, sz * 0.6), (rnd.uniform(1.5, 5.0), rnd.uniform(-2.0, -0.9), 0.3 + sz * 0.3), st2, rot=(rnd.uniform(-0.3, 0.3), rnd.uniform(-0.3, 0.3), rnd.uniform(0, 3))))
    o.append(cyl("hampe", 0.06, 0.05, 2.4, (-3.3, 0, 9.95), "4a3526", verts=5))
    flag = box("banniere", (0.03, 1.0, 0.7), (-3.3, 0.55, 10.7), "8f2f2f")
    flag["double"] = 1
    d = [box("porte", (0.1, 1.0, 1.9), (-4.82, 0, 1.25), "3a2a1a"), box("herse", (0.12, 0.8, 0.1), (-4.83, 0, 1.6), "2e2a26")]
    d.append(box("baie", (0.1, 0.9, 2.0), (4.84, 0, 2.6), dk))
    d.append(box("baie_int", (0.1, 0.9, 2.0), (4.36, 0, 2.6), dk))
    for z in (3.6, 5.6, 7.4):
        d.append(box("archere", (0.1, 0.22, 0.8), (-4.82, 0, z), dk))
        for s in (-1, 1):
            d.append(box("archere2", (0.22, 0.1, 0.8), (-3.3, s * 1.52, z - 0.5), dk))
    iv = []
    for s in (-1, 1):
        iv += ivy(-3.6, -1.9, s * 1.55, 0.3, 5.6, rnd, 46)
    iv += ivy(1.2, 3.6, 1.92, 0.35, 2.3, rnd, 20)
    export_static("d4_centre", o + [flag] + layer3(d) + iv, "script Blender")


def ivy(x0, x1, y, z0, z1, rnd, n):
    out = []
    for i in range(n):
        t = rnd.random() ** 1.7
        z = z0 + t * (z1 - z0)
        half = (x1 - x0) / 2 * (1 - 0.7 * t)
        x = (x0 + x1) / 2 + rnd.uniform(-half, half) + 0.3 * math.sin(z * 1.9 + x0)
        r = rnd.uniform(0.24, 0.42) * (1 - 0.4 * t)
        out.append(ico("lierre", r, (x, y, z), rnd.choice(("3f5f30", "4f6f38", "5d7d42", "486836")), sub=1, scale=(1.3, 0.3, 1.0), jitter=0.12, seed=rnd.randrange(9999)))
    return out


def make_ruintower():
    rnd = random.Random(6)
    st, st2 = "a59d8b", "8f8878"
    o = [cyl("tour", 1.3, 1.2, 3.2, (-0.55, 0, 1.6), st, verts=10)]
    for k in range(10):
        a = k * math.pi / 5
        hh = rnd.choice((0.0, 0.25, 0.45, 0.45, 0.7))
        if hh > 0:
            o.append(box("dent", (0.5, 0.45, hh), (-0.55 + math.cos(a) * 1.0, math.sin(a) * 1.0, 3.2 + hh / 2), st if k % 2 else st2, rot=(0, 0, a)))
    o.append(box("courtine", (1.5, 0.5, 2.3), (1.0, 0, 1.15), st))
    o.append(box("courtine2", (0.7, 0.5, 1.2), (1.6, 0, 0.6), st2))
    o.append(box("creneau", (0.5, 0.5, 0.45), (0.6, 0, 2.52), st))
    for i in range(6):
        sz = rnd.uniform(0.25, 0.5)
        o.append(box("gravat", (sz, sz * 0.8, sz * 0.6), (rnd.uniform(0.6, 1.8), rnd.choice((-1, 1)) * rnd.uniform(0.6, 1.2), sz * 0.3), st2, rot=(rnd.uniform(-0.3, 0.3), rnd.uniform(-0.3, 0.3), rnd.uniform(0, 3))))
    d = [box("archere", (0.1, 0.22, 0.8), (-1.84, 0, 1.8), "22252a")]
    iv = ivy(0.35, 1.65, -0.29, 0.1, 2.0, rnd, 14) + ivy(0.5, 1.7, 0.29, 0.1, 1.5, rnd, 10)
    export_static("d4_bati", o + layer3(d) + iv, "script Blender")


def make_rubble():
    rnd = random.Random(9)
    o = []
    for i in range(7):
        sz = rnd.uniform(0.3, 0.6)
        o.append(box("bloc", (sz, sz * 0.75, sz * 0.55), (rnd.uniform(-0.6, 0.6), rnd.uniform(-0.6, 0.6), sz * 0.25 + (0.3 if i == 6 else 0)), rnd.choice(("9c9584", "8a8374", "a8a190")), rot=(rnd.uniform(-0.25, 0.25), rnd.uniform(-0.25, 0.25), rnd.uniform(0, 3))))
    o.append(cyl("fut", 0.24, 0.24, 0.9, (0.2, -0.75, 0.24), "a8a190", verts=8, rot=(math.pi / 2, 0, 0.8)))
    o.append(box("mousse", (0.7, 0.5, 0.05), (-0.3, 0.2, 0.03), "5d7d42"))
    export_static("d4_petit", o, "script Blender")


def make_hall():
    wd, tiles = "5a4630", ["a8553e", "9c4a36", "b45f45"]
    o = [box("socle", (11.6, 4.4, 0.2), (1.0, 0, 0.1), "9a9488")]
    for i in range(6):
        for s in (-1, 1):
            x = -3.5 + i * 1.76
            o.append(box("poteau", (0.26, 0.26, 2.7), (x, s * 1.7, 1.55), wd))
            o.append(box("de", (0.42, 0.42, 0.3), (x, s * 1.7, 0.35), "8d8a80"))
            o.append(box("aisselier", (0.1, 0.1, 0.9), (x + 0.3, s * 1.7, 2.55), wd, rot=(0, 0.8, 0)))
    for s in (-1, 1):
        o.append(box("sabliere", (9.3, 0.22, 0.22), (0.9, s * 1.7, 2.95), wd))
    for x in (-3.5, 5.3):
        o.append(box("entrait", (0.22, 3.6, 0.22), (x, 0, 2.95), wd))
    o.append(shift(gable_wall(9.0, 3.5, 2.3, 3.05, "cdbf9c"), 0.9))
    roof = shift(tiled_roof(9.2, 3.6, 2.4, 3.0, tiles, over=0.5, nx=2, seed=6), 0.9)
    roof["double"] = 1
    o.append(box("campanile", (1.0, 1.0, 1.5), (0.9, 0, 5.7), wd))
    o.append(cyl("toit_campanile", 0.98, 0.03, 1.4, (0.9, 0, 7.15), "4f5a66", verts=4, rot=(0, 0, math.pi / 4)))
    o.append(box("girouette", (0.04, 0.04, 0.6), (0.9, 0, 8.1), "2e2a26"))
    for x in (-1.6, 1.0, 3.6):
        o.append(box("etal", (1.5, 0.9, 0.12), (x, 0.2, 0.95), "8a6a44"))
        for sx in (-0.6, 0.6):
            o.append(box("pied", (0.1, 0.7, 0.7), (x + sx, 0.2, 0.55), wd))
        o.append(box("poisson", (1.1, 0.6, 0.1), (x, 0.2, 1.05), "9db4c0"))
        o.append(box("cageot", (0.5, 0.4, 0.3), (x + 0.3, -0.9, 0.35), "a8895a"))
    o.append(cyl("puits", 0.65, 0.65, 0.75, (-4.2, 0, 0.57), "8d8a80", verts=8))
    o.append(cyl("eau", 0.5, 0.5, 0.05, (-4.2, 0, 0.93), "2c4a5a", verts=8))
    for s in (-1, 1):
        o.append(box("montant", (0.1, 0.1, 1.5), (-4.2, s * 0.6, 1.5), wd))
    o.append(prism("toit_puits", -4.7, -3.7, -0.8, 0.8, 2.2, 0.5, "9c4a36", along_x=False))
    o[-1]["double"] = 1
    d = [box("abat_son", (1.04, 0.6, 0.8), (0.9, 0, 5.8), "2a2420"), box("abat_son2", (0.6, 1.04, 0.8), (0.9, 0, 5.8), "2a2420"), box("cloche", (1.06, 0.3, 0.35), (0.9, 0, 5.75), "b08a3a")]
    export_static("d5_centre", o + [roof] + layer3(d), "script Blender")


def make_fisher_house():
    def extra(w, d, wh):
        bl = "3f6f9f"
        e = []
        for dx in (-0.4, 0.4):
            e.append(box("volet", (0.2, 0.1, 0.6), (-w * 0.27 + dx, -d / 2 - 0.035, wh * 0.68), bl))
            e.append(box("volet3", (0.2, 0.1, 0.6), (w * 0.2 + dx, d / 2 + 0.035, wh * 0.68), bl))
            e.append(box("volet2", (0.1, 0.2, 0.6), (w / 2 + 0.035, dx, wh * 0.68), bl))
        e.append(box("soubassement", (w + 0.04, 0.08, 0.5), (0, -d / 2 - 0.02, 0.65), "8f9aa5"))
        e.append(box("soubassement2", (w + 0.04, 0.08, 0.5), (0, d / 2 + 0.02, 0.65), "8f9aa5"))
        return e
    make_house("d5_bati", 3.8, 3.0, 2.3, "ece7da", ["55606c", "4c5662", "5f6a76"], 9, timber=False, door="3f6f9f", extra=extra)


def make_nets():
    rnd = random.Random(2)
    wd, net = "5a4630", "c9bfa0"
    o = []
    for y in (-1.5, 0, 1.5):
        o.append(cyl("perche", 0.08, 0.06, 3.3, (0, y, 1.65), wd, verts=5))
        o.append(box("jambe", (0.07, 0.07, 1.6), (0.45, y, 0.7), wd, rot=(0, -0.6, 0)))
    o.append(box("lisse", (0.09, 3.3, 0.09), (0, 0, 3.2), wd))
    o.append(box("lisse_basse", (0.07, 3.3, 0.07), (0, 0, 1.7), wd))
    web = []
    for i in range(11):
        y = -1.45 + i * 0.29
        web.append(box("maille_v", (0.03, 0.035, 1.35), (0.06, y, 2.45), net))
    for j in range(5):
        web.append(box("maille_h", (0.03, 3.0, 0.035), (0.06, 0, 1.85 + j * 0.3), net))
    for w in web:
        w["double"] = 1
    for i in range(6):
        o.append(box("flotteur", (0.12, 0.12, 0.12), (0.08, -1.3 + i * 0.52, 3.08), "d2693a"))
    for i in range(7):
        o.append(box("poisson", (0.05, 0.12, 0.34), (-0.05, -1.25 + i * 0.42 + rnd.uniform(-0.05, 0.05), 1.48), "aab8bf"))
    o.append(box("casier", (0.55, 0.45, 0.32), (0.75, -0.9, 0.16), "8a7a54"))
    o.append(box("casier2", (0.55, 0.45, 0.32), (0.8, -0.85, 0.48), "9a8a60", rot=(0, 0, 0.3)))
    export_static("d5_grand", o + web, "script Blender")


def hull(name, L, W, H, cols):
    ns, na = 9, 6
    vs, fs, mi = [], [], []
    for i in range(ns):
        t = -1 + 2 * i / (ns - 1)
        wf = max(0.02, (1 - t * t)) ** 0.55
        for j in range(na):
            a = math.pi * j / (na - 1)
            vs.append((t * L / 2, math.cos(a) * W / 2 * wf, math.sin(a) * H * (0.55 + 0.45 * wf)))
    for i in range(ns - 1):
        for j in range(na - 1):
            b = i * na + j
            fs.append((b, b + na, b + na + 1, b + 1))
            mi.append(j % len(cols))
    me = bpy.data.meshes.new(name)
    me.from_pydata(vs, [], fs)
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    for c in cols:
        me.materials.append(mat(c))
    for p, m in zip(me.polygons, mi):
        p.material_index = m
    fix_normals(o)
    o["double"] = 1
    return o


def make_boat():
    o = [hull("coque", 2.3, 0.95, 0.5, ["5f87a6", "e6e2d6", "547a98", "4d7090", "46698a"])]
    o.append(box("quille", (2.1, 0.07, 0.08), (0, 0, 0.5), "3a3226"))
    o.append(box("aviron", (1.9, 0.07, 0.05), (0.1, -0.75, 0.2), "8a6a44", rot=(0.0, -0.12, 0.12)))
    o.append(box("pale", (0.4, 0.16, 0.04), (0.98, -0.64, 0.33), "8a6a44", rot=(0.0, -0.12, 0.12)))
    o.append(box("casier", (0.5, 0.42, 0.3), (-0.5, 0.85, 0.15), "8a7a54"))
    o.append(cyl("bouee", 0.16, 0.16, 0.18, (0.35, 0.8, 0.09), "d2693a", verts=7))
    export_static("d5_petit", o, "script Blender")


def rock(name, r, loc, col, scale, seed, jitter=0.07, rot=(0, 0, 0)):
    o = ico(name, r, (0, 0, 0), col, sub=2, scale=scale, jitter=r * jitter, seed=seed)
    o.matrix_world = Matrix.Translation(loc) @ Euler(rot).to_matrix().to_4x4()
    return o


def make_greatlight():
    gr, gr2, dk = "9c9a92", "85837b", "22252a"
    o = [box("socle", (11.6, 4.4, 0.3), (1.0, 0, 0.15), "77756d")]
    for i, (x, y, r, sd) in enumerate(((-5.0, 1.6, 0.9, 3), (-1.2, -1.9, 0.7, 5), (6.3, 1.5, 0.8, 8), (6.0, -1.6, 0.6, 9), (3.4, 1.9, 0.55, 11))):
        o.append(rock("roc%d" % i, r, (x, y, 0.3), "5f605b" if i % 2 else "6d6e68", (1.2, 0.9, 0.7), sd))
    o.append(cyl("embase", 2.0, 1.7, 1.2, (-3.3, 0, 0.9), gr2, verts=12))
    o.append(cyl("fut", 1.55, 1.05, 7.6, (-3.3, 0, 5.3), "e9e5d8", verts=12))
    o.append(cyl("bande1", 1.52, 1.43, 1.3, (-3.3, 0, 3.0), "2f3a48", verts=12))
    o.append(cyl("bande2", 1.3, 1.21, 1.3, (-3.3, 0, 6.4), "2f3a48", verts=12))
    o.append(cyl("encorbellement", 1.1, 1.5, 0.4, (-3.3, 0, 9.3), gr, verts=12))
    o.append(cyl("galerie", 1.55, 1.55, 0.12, (-3.3, 0, 9.56), "3c4046", verts=12))
    for k in range(12):
        a = k * math.pi / 6
        o.append(box("garde", (0.06, 0.06, 0.5), (-3.3 + math.cos(a) * 1.48, math.sin(a) * 1.48, 9.85), "3c4046"))
    o.append(cyl("lisse", 1.52, 1.52, 0.05, (-3.3, 0, 10.1), "3c4046", verts=12))
    o.append(cyl("lanterne", 0.8, 0.8, 1.2, (-3.3, 0, 10.2), "ffe08a", verts=8))
    for k in range(8):
        a = k * math.pi / 4 + math.pi / 8
        o.append(box("montant", (0.07, 0.07, 1.2), (-3.3 + math.cos(a) * 0.8, math.sin(a) * 0.8, 10.2), "2e3136"))
    o.append(cyl("coupole", 0.98, 0.1, 0.8, (-3.3, 0, 11.2), "4f8f80", verts=8))
    o.append(ico("boule", 0.16, (-3.3, 0, 11.7), "4f8f80", sub=1))
    o.append(box("logis", (4.6, 3.0, 2.2), (1.4, 0, 1.4), "e4dfd0"))
    o.append(shift(gable_wall(4.6, 3.0, 1.9, 2.5, "e4dfd0"), 1.4))
    roof = shift(tiled_roof(4.6, 3.0, 1.9, 2.5, ["55606c", "4c5662", "5f6a76"], over=0.3, seed=12), 1.4)
    roof["double"] = 1
    o.append(box("cheminee", (0.5, 0.5, 1.2), (2.8, 0, 4.3), gr2))
    o.append(box("couloir", (1.4, 1.6, 1.7), (-1.6, 0, 1.15), "d8d3c4"))
    o.append(box("citerne", (1.3, 1.3, 0.9), (4.9, -1.0, 0.75), gr))
    o.append(box("muret_n", (6.6, 0.3, 0.7), (2.6, 2.0, 0.65), gr2))
    o.append(box("muret_e", (0.3, 2.2, 0.7), (5.9, 0.9, 0.65), gr2))
    o.append(cyl("mat", 0.06, 0.04, 3.4, (5.2, 1.1, 2.0), "4a3526", verts=5))
    o.append(box("vergue", (0.05, 1.3, 0.05), (5.2, 1.1, 3.1), "4a3526"))
    for y, c in ((0.65, "b5443a"), (1.55, "e8cc54")):
        o.append(ico("ballon", 0.16, (5.2, y, 2.85), c, sub=1))
    d = [box("porte", (0.1, 0.8, 1.6), (-5.08, 0, 2.2), "3a2a1a"), box("porte_logis", (0.8, 0.1, 1.5), (1.0, -1.52, 1.05), "3f6f9f")]
    for z in (4.3, 7.6):
        d.append(box("baie", (0.1, 0.4, 0.8), (-4.62 + (z - 4.3) * 0.06, 0, z), dk))
    for x in (0.0, 2.6):
        for s in (-1, 1):
            d.append(box("fenetre", (0.6, 0.1, 0.6), (x, s * 1.52, 1.7), "e3c66a"))
            d.append(box("volet", (0.2, 0.1, 0.6), (x + 0.42, s * 1.53, 1.7), "3f6f9f"))
    export_static("d6_centre", o + [roof] + layer3(d), "script Blender")


def make_keeper_house():
    def extra(w, d, wh):
        e = [box("soubassement", (w + 0.04, 0.08, 0.5), (0, -d / 2 - 0.02, 0.65), "77756d"), box("soubassement2", (w + 0.04, 0.08, 0.5), (0, d / 2 + 0.02, 0.65), "77756d")]
        e.append(box("bouee", (0.5, 0.1, 0.5), (w * 0.36, -d / 2 - 0.05, 1.5), "d2693a"))
        e.append(box("bouee_trou", (0.24, 0.12, 0.24), (w * 0.36, -d / 2 - 0.06, 1.5), "e9e5d8"))
        e.append(box("banc", (1.0, 0.3, 0.1), (-w * 0.25, -d / 2 - 0.3, 0.55), "6f5638"))
        return e
    make_house("d6_bati", 3.6, 2.8, 2.1, "e4dfd0", ["55606c", "4c5662", "5f6a76"], 13, timber=False, door="2f5a4a", extra=extra)


def make_seastack():
    o = [rock("pile1", 0.9, (0, 0, 0.7), "55564f", (1.15, 0.95, 1.3), 4, 0.1),
         rock("pile2", 0.7, (0.15, 0.1, 1.9), "62635c", (1.0, 0.9, 1.25), 7, 0.1, (0.1, 0.12, 0.6)),
         rock("pile3", 0.48, (0.25, 0.0, 2.85), "55564f", (0.9, 0.8, 1.3), 9, 0.1, (0.0, -0.15, 1.2)),
         rock("eboulis", 0.5, (-0.9, 0.5, 0.25), "62635c", (1.2, 0.9, 0.6), 12, 0.1),
         rock("eboulis2", 0.38, (0.8, -0.7, 0.2), "4d4e48", (1.1, 1.0, 0.6), 14, 0.1)]
    o.append(box("guano", (0.5, 0.4, 0.05), (0.25, 0.0, 3.42), "e6e4da", rot=(0.0, -0.15, 0.3)))
    o.append(box("coulure", (0.07, 0.25, 0.7), (0.52, 0.05, 3.0), "dcdad0", rot=(0, 0.12, 0.3)))
    o.append(box("corps", (0.2, 0.16, 0.42), (0.25, 0.0, 3.68), "1c1e20", rot=(0, 0.25, 0)))
    o.append(box("cou", (0.09, 0.09, 0.3), (0.34, 0.0, 3.98), "1c1e20", rot=(0, 0.5, 0)))
    o.append(box("bec", (0.2, 0.05, 0.05), (0.5, 0.0, 4.1), "c9a44a"))
    for s in (-1, 1):
        w = box("aile", (0.1, 0.42, 0.3), (0.2, s * 0.26, 3.72), "26292c", rot=(s * 0.5, 0.2, 0))
        w["double"] = 1
        o.append(w)
    o.append(box("mousse", (0.7, 0.5, 0.05), (-0.5, -0.5, 0.42), "6f8a4a", rot=(0.1, 0.1, 0.4)))
    export_static("d6_grand", o, "script Blender")


def make_gorse():
    rnd = random.Random(15)
    o = [ico("touffe", 0.55, (0, 0, 0.3), "4f6f38", sub=1, scale=(1.2, 1.0, 0.6), jitter=0.08, seed=2),
         ico("touffe2", 0.4, (0.45, 0.25, 0.25), "5d7d42", sub=1, scale=(1.1, 1.0, 0.65), jitter=0.07, seed=3),
         ico("touffe3", 0.34, (-0.4, -0.3, 0.2), "456434", sub=1, scale=(1.1, 1.0, 0.6), jitter=0.06, seed=4)]
    for i in range(16):
        a, r = rnd.uniform(0, 6.283), rnd.uniform(0.0, 0.6)
        o.append(box("fleur", (0.11, 0.11, 0.09), (math.cos(a) * r + 0.05, math.sin(a) * r, 0.42 + 0.22 * (1 - r) + rnd.uniform(0, 0.08)), rnd.choice(("f0cf3a", "e8bd2a", "f6dc5a")), rot=(0, 0, rnd.uniform(0, 1.5))))
    export_static("d6_petit", o, "script Blender")


def make_shipyard():
    wd, dw, oak, pl = "6b5137", "4a3826", "a98755", "c2a474"
    rnd = random.Random(17)
    o = [box("socle", (11.6, 4.4, 0.25), (1.0, 0, 0.125), "8a7a5c")]
    for i in range(12):
        o.append(box("traverse", (0.22, 3.4, 0.16), (-3.4 + i * 0.8, 0, 0.33), dw))
    for s in (-1, 1):
        o.append(box("longrine", (9.4, 0.22, 0.2), (1.0, s * 0.9, 0.45), wd))
    L, W, H = 8.2, 2.7, 2.0
    h = hull("bordage", L, W, H, [oak, pl, oak, "9a7848", "8f6f42"])
    h.matrix_world = Matrix.Translation((1.2, 0, H + 0.6)) @ Matrix.Diagonal((1, 1, -1, 1))
    fix_normals(h)
    o.append(h)
    o.append(box("quille", (L * 0.96, 0.2, 0.26), (1.2, 0, 0.66), dw))
    o.append(box("etrave", (0.24, 0.2, 2.6), (1.2 + L / 2 - 0.25, 0, 1.9), dw, rot=(0, 0.35, 0)))
    o.append(box("etambot", (0.24, 0.2, 2.2), (1.2 - L / 2 + 0.2, 0, 1.7), dw, rot=(0, -0.18, 0)))
    for i in range(9):
        t = -0.8 + i * 0.2
        wf = max(0.02, (1 - t * t)) ** 0.55
        x = 1.2 + t * L / 2
        for s in (-1, 1):
            hh = rnd.choice((0.5, 0.8, 0.8, 1.1)) if i in (1, 2, 3, 6) else 0.0
            if hh:
                o.append(box("membrure", (0.14, 0.12, hh), (x, s * W / 2 * wf, H + 0.6 + hh / 2), dw, rot=(s * -0.12, 0, 0)))
        if i % 2 == 0:
            o.append(box("barrot", (0.14, W * wf, 0.12), (x, 0, H + 0.5), wd))
    for x in (-1.2, 1.2, 3.6):
        for s in (-1, 1):
            o.append(box("accore", (0.12, 0.12, 2.3), (x, s * 1.75, 1.25), wd, rot=(s * 0.42, 0, 0)))
    for s in (-1, 1):
        for x in (-2.4, 0.0, 2.4, 4.8):
            o.append(box("perche", (0.1, 0.1, 3.4), (x, s * 2.05, 1.95), wd))
        o.append(box("plancher", (7.6, 0.5, 0.08), (1.2, s * 1.9, 2.3), pl))
        o.append(box("lisse", (7.6, 0.07, 0.07), (1.2, s * 2.05, 3.2), wd))
    o.append(box("echelle", (0.5, 0.06, 2.6), (4.0, -2.25, 1.3), dw, rot=(-0.2, 0, 0)))
    for s in (-1, 1):
        o.append(box("bigue", (0.2, 0.2, 8.6), (-3.9, s * 0.95, 4.4), wd, rot=(s * 0.22, 0.12, 0)))
    o.append(box("bigue3", (0.16, 0.16, 8.9), (-2.4, 0, 4.4), wd, rot=(0, -0.3, 0)))
    o.append(box("tete", (0.5, 0.5, 0.3), (-3.55, 0, 8.55), dw))
    o.append(box("palan", (0.24, 0.16, 0.4), (-3.5, 0, 7.9), "34312e"))
    o.append(box("cable", (0.04, 0.04, 3.6), (-3.5, 0, 5.9), "d0c49a"))
    o.append(box("madrier", (1.8, 0.3, 0.3), (-3.5, 0, 4.0), oak, rot=(0, 0.1, 0.3)))
    o.append(cyl("cabestan", 0.4, 0.5, 0.8, (-5.0, 0, 0.65), dw, verts=8))
    o.append(box("barre", (1.7, 0.08, 0.08), (-5.0, 0, 0.9), wd, rot=(0, 0, 0.5)))
    o.append(box("barre2", (1.7, 0.08, 0.08), (-5.0, 0, 0.9), wd, rot=(0, 0, 2.07)))
    for i in range(5):
        o.append(box("planche", (2.4, 0.3, 0.07), (5.5 + rnd.uniform(-0.1, 0.1), 1.3 + (i % 3) * 0.32, 0.3 + (i // 3) * 0.08), pl if i % 2 else oak, rot=(0, 0, rnd.uniform(-0.05, 0.05))))
    o += barrel(6.2, -1.5, z=0.61) + barrel(5.5, -1.6, z=0.61)
    o.append(cyl("goudron", 0.24, 0.24, 0.04, (6.2, -1.5, 0.98), "120f0c", verts=8))
    export_static("d7_centre", o, "script Blender", double=True)


def make_sawshed():
    def extra(w, d, wh):
        e = []
        for i in range(4):
            e.append(box("planche", (0.3, 0.07, wh * 0.95), (-w * 0.4 + i * 0.2, -d / 2 - 0.14 - i * 0.03, wh * 0.48), "c2a474" if i % 2 else "a98755", rot=(-0.12, 0, 0)))
        e.append(box("etabli", (1.3, 0.5, 0.1), (w * 0.2, d / 2 + 0.4, 0.8), "8a6a44"))
        for sx in (-0.5, 0.5):
            e.append(box("treteau", (0.1, 0.5, 0.75), (w * 0.2 + sx, d / 2 + 0.4, 0.4), "5a4630"))
        e.append(box("scie", (0.9, 0.04, 0.2), (w * 0.2, d / 2 + 0.4, 0.96), "b8bcc0"))
        return e
    make_house("d7_bati", 4.2, 3.0, 2.3, "4f4034", ["8a6e4c", "7a6042", "96784f"], 19, timber=True, win="2a2420", door="2a2118", extra=extra)


def make_logs():
    rnd = random.Random(21)
    o = []
    for row, n in enumerate((3, 2, 1)):
        for i in range(n):
            y = (i - (n - 1) / 2) * 0.62
            x = rnd.uniform(-0.1, 0.1)
            o.append(cyl("grume", 0.3, 0.27, 3.0, (x, y, 0.3 + row * 0.53), rnd.choice(("7a5a3a", "6b4e32", "84633f")), verts=8, rot=(0, math.pi / 2, 0)))
            o.append(cyl("coupe", 0.24, 0.24, 0.04, (1.5 + x, y, 0.3 + row * 0.53), "d2b07a", verts=8, rot=(0, math.pi / 2, 0)))
    for s in (-1, 1):
        o.append(box("cale", (0.14, 0.14, 0.9), (s * 0.9, -1.0, 0.45), "4a3826"))
        o.append(box("cale2", (0.14, 0.14, 0.9), (s * 0.9, 1.0, 0.45), "4a3826"))
    o.append(cyl("espar", 0.13, 0.07, 5.2, (-1.2, 1.25, 2.6), "b89868", verts=6, rot=(0.03, 0.05, 0)))
    o.append(cyl("espar2", 0.11, 0.06, 4.4, (-0.85, 1.4, 2.2), "a98755", verts=6, rot=(-0.04, 0.02, 0)))
    o.append(box("ligature", (0.5, 0.3, 0.12), (-1.0, 1.32, 1.6), "d0c49a"))
    o.append(box("hache", (0.06, 0.06, 0.9), (1.2, -1.2, 0.5), "6f5638", rot=(0.4, 0, 0)))
    o.append(box("fer", (0.26, 0.05, 0.2), (1.2, -1.36, 0.9), "b8bcc0", rot=(0.4, 0, 0)))
    export_static("d7_grand", o, "script Blender")


def make_yardstuff():
    o = barrel(-0.4, 0.3)
    o.append(cyl("goudron", 0.24, 0.24, 0.04, (-0.4, 0.3, 0.73), "120f0c", verts=8))
    o.append(cyl("cordage", 0.34, 0.3, 0.16, (0.45, 0.5, 0.08), "d0c49a", verts=9))
    o.append(cyl("cordage2", 0.26, 0.22, 0.14, (0.45, 0.5, 0.22), "c4b88c", verts=9))
    o.append(box("verge", (0.09, 0.09, 1.3), (0.2, -0.55, 0.45), "34312e", rot=(0, 1.2, 0.4)))
    o.append(box("jas", (0.07, 0.8, 0.07), (0.72, -0.33, 0.68), "34312e", rot=(0, 0, 0.4)))
    for s in (-1, 1):
        o.append(box("patte", (0.09, 0.5, 0.09), (-0.32 + s * 0.08, -0.72 - s * 0.2, 0.2), "34312e", rot=(s * 0.7, 0, 0.4)))
    for i in range(3):
        o.append(box("planche", (1.2, 0.24, 0.06), (-0.5, -0.5 + i * 0.05, 0.04 + i * 0.07), "c2a474" if i % 2 else "a98755", rot=(0, 0, -0.5 + i * 0.12)))
    export_static("d7_petit", o, "script Blender")


def make_dolmen():
    g1, g2, g3, moss = "8f8c80", "7c796e", "a19d8f", "6f8a4a"
    rnd = random.Random(23)
    o = [cyl("tertre", 5.4, 4.6, 0.5, (1.0, 0, 0.25), "6f7f4a", verts=14)]
    o[0].scale = (1.0, 0.42, 1.0)
    apply_tf(o[0])
    o.append(rock("menhir", 1.0, (-3.3, 0, 3.6), g1, (0.95, 0.7, 3.9), 5, 0.06, (0.03, -0.05, 0.3)))
    o.append(rock("cale1", 0.5, (-3.9, 0.7, 0.5), g2, (1.2, 1.0, 0.6), 6))
    o.append(rock("cale2", 0.45, (-2.7, -0.8, 0.5), g3, (1.2, 1.0, 0.6), 7))
    for i, (x, y, hh, rz) in enumerate(((0.2, -1.0, 1.3, 0.2), (0.3, 1.0, 1.25, -0.15), (2.6, -1.0, 1.2, -0.1), (2.7, 1.0, 1.3, 0.25), (3.6, 0.0, 1.15, 1.5))):
        o.append(rock("orthostate%d" % i, 0.6, (x, y, 0.5 + hh * 0.75), g2 if i % 2 else g1, (0.9, 0.55, hh * 1.3), 30 + i, 0.06, (0, 0, rz)))
    o.append(rock("table", 1.0, (1.6, 0, 2.75), g3, (2.5, 1.7, 0.42), 41, 0.05, (0.04, 0.03, 0.1)))
    o.append(rock("table2", 0.6, (-0.2, 0.1, 2.5), g1, (1.4, 1.5, 0.4), 43, 0.05, (0, -0.12, 0)))
    o.append(box("lichen", (0.8, 0.5, 0.04), (2.2, 0.3, 3.17), "a3a06a", rot=(0.04, 0.03, 0.6)))
    o.append(box("mousse", (1.2, 0.8, 0.05), (1.0, -0.4, 3.17), moss, rot=(0.04, 0.03, 0.2)))
    for k in range(7):
        a = -0.9 + k * 0.3
        hh = rnd.uniform(0.7, 1.3)
        o.append(rock("cercle%d" % k, 0.36, (5.6 + rnd.uniform(-0.1, 0.1) - abs(a) * 0.9, math.sin(a) * 2.1, 0.5 + hh * 0.5), g1 if k % 2 else g2, (0.9, 0.7, hh * 1.5), 50 + k, 0.07, (0, 0, a)))
    for k in range(8):
        a = k * math.pi / 4
        o.append(rock("foyer%d" % k, 0.17, (-0.9 + math.cos(a) * 0.5, -1.35 + math.sin(a) * 0.5, 0.56), g2, (1.0, 1.0, 0.8), 70 + k))
    for k in range(3):
        o.append(box("buche", (0.75, 0.12, 0.12), (-0.9, -1.35, 0.62 + k * 0.04), "3a2a1a", rot=(0, 0.2, k * 1.05)))
    o.append(cyl("flamme", 0.2, 0.0, 0.5, (-0.9, -1.35, 0.95), "ff8a1a", verts=5))
    o.append(cyl("flamme2", 0.12, 0.0, 0.34, (-0.8, -1.3, 0.86), "ffd24a", verts=4))
    d = [box("spirale", (0.06, 0.5, 0.5), (-3.92, 0.42, 2.6), "5f5c52", rot=(0, 0, 0.3)), box("spirale2", (0.07, 0.24, 0.24), (-3.93, 0.42, 2.6), g3, rot=(0, 0, 0.3)),
         box("ombre", (1.9, 1.3, 1.0), (1.5, 0, 1.3), "2c2d2a")]
    export_static("d8_centre", o + layer3(d), "script Blender")


def make_stonehut():
    g1, thatch = "8f8c80", ["9c7f48", "8a6e3c", "a88a52"]
    rnd = random.Random(25)
    o = [cyl("mur", 1.55, 1.45, 1.4, (0, 0, 0.7), g1, verts=12)]
    for k in range(18):
        a = k * math.pi / 9 + rnd.uniform(-0.1, 0.1)
        z = rnd.choice((0.35, 0.75, 1.15))
        o.append(box("moellon", (0.1, rnd.uniform(0.35, 0.55), 0.26), (math.cos(a) * 1.5, math.sin(a) * 1.5, z), rnd.choice(("7c796e", "a19d8f", "86837a")), rot=(0, 0, a)))
    roofs = []
    for i, (r1, r2, z, hh) in enumerate(((1.95, 1.3, 1.65, 0.7), (1.35, 0.7, 2.3, 0.7), (0.75, 0.05, 2.95, 0.7))):
        c = cyl("chaume%d" % i, r1, r2, hh, (0, 0, z), thatch[i], verts=12)
        c["layer"] = 1
        c["double"] = 1
        roofs.append(c)
    d = [box("porte", (0.7, 0.12, 1.1), (0, -1.5, 0.6), "22201c"), box("linteau", (0.95, 0.2, 0.18), (0, -1.5, 1.22), "a19d8f"),
         box("peau", (0.6, 0.06, 0.9), (0.2, -1.58, 0.62), "8a6a44", rot=(0, 0.1, 0))]
    top = cyl("faitage", 0.16, 0.1, 0.3, (0, 0, 3.4), "6a5a48", verts=6)
    top["layer"] = 2
    export_static("d8_bati", o + roofs + layer3(d) + [top], "script Blender")


def make_menhir():
    o = [rock("menhir", 0.62, (0, 0, 1.75), "8f8c80", (0.95, 0.65, 3.0), 27, 0.06, (0.05, 0.04, 0.4)),
         rock("petit", 0.42, (1.0, 0.45, 0.85), "7c796e", (0.9, 0.7, 2.2), 29, 0.07, (-0.16, 0.1, 1.1)),
         rock("couche", 0.4, (-0.9, -0.6, 0.25), "a19d8f", (1.9, 0.8, 0.6), 31, 0.07, (0, 0, 0.7))]
    o.append(box("lichen", (0.3, 0.06, 0.5), (0.02, -0.4, 2.0), "a3a06a", rot=(0.05, 0.04, 0.4)))
    o.append(box("mousse", (0.6, 0.1, 0.5), (0.0, -0.42, 0.5), "6f8a4a", rot=(0.05, 0.04, 0.4)))
    o.append(box("herbe", (1.4, 1.0, 0.05), (0.1, 0, 0.03), "5f7f40", rot=(0, 0, 0.5)))
    export_static("d8_grand", o, "script Blender")


def make_heather():
    rnd = random.Random(33)
    o = [ico("touffe", 0.5, (0, 0, 0.2), "5a6a44", sub=1, scale=(1.25, 1.0, 0.5), jitter=0.07, seed=5),
         ico("touffe2", 0.36, (0.4, -0.3, 0.18), "4f5f3e", sub=1, scale=(1.2, 1.0, 0.55), jitter=0.06, seed=6)]
    for i in range(22):
        a, r = rnd.uniform(0, 6.283), rnd.uniform(0.0, 0.62)
        x, y = math.cos(a) * r + 0.1, math.sin(a) * r * 0.85 - 0.08
        o.append(box("brin", (0.09, 0.09, rnd.uniform(0.16, 0.3)), (x, y, 0.36 + 0.14 * (1 - r)), rnd.choice(("a8589a", "9a4a8c", "b96aa8", "8c4584")), rot=(rnd.uniform(-0.3, 0.3), rnd.uniform(-0.3, 0.3), rnd.uniform(0, 1.5))))
    export_static("d8_petit", o, "script Blender")


# ---------------------------------------------------------------- decors 9 a 11 : cirque, marche, moulin

def striped(name, r0, r1, z0, z1, n, cols, phase=0.0, sq=1.0, double=True):
    # couronne de n pans aux couleurs alternees, du rayon r0 (en z0) au rayon r1 (en z1)
    vs, fs, idx = [], [], []
    for i in range(n):
        a = phase + 2 * math.pi * i / n
        vs.append((r0 * math.cos(a), r0 * math.sin(a) * sq, z0))
        vs.append((r1 * math.cos(a), r1 * math.sin(a) * sq, z1))
    for i in range(n):
        j = (i + 1) % n
        fs.append((2 * i, 2 * j, 2 * j + 1, 2 * i + 1))
        idx.append(i % len(cols))
    return mesh_obj(name, vs, fs, cols, idx, double=double)


def pennant(x, y, z, col, ln=0.9, rot=0.0):
    c, s_ = math.cos(rot), math.sin(rot)
    vs = [(x, y, z), (x, y, z - 0.42), (x + ln * c, y + ln * s_, z - 0.21)]
    return mesh_obj("fanion", vs, [(0, 1, 2)], [col], [0], double=True)


def make_bigtop():
    red, cream, gold, wood = "b8342c", "efe6cf", "d9a73a", "5a4630"
    o = [cyl("piste", 5.2, 5.2, 0.24, (0, 0, 0.12), "c9b98a", verts=20)]
    o.append(cyl("banquette", 4.75, 4.75, 0.3, (0, 0, 0.36), red, verts=20))
    t = [striped("mur", 4.6, 4.6, 0.3, 2.3, 20, [red, cream])]
    t.append(striped("lambrequin", 4.95, 4.6, 1.95, 2.35, 20, [cream, red]))
    t.append(striped("toit", 4.95, 1.5, 2.3, 5.0, 20, [red, cream]))
    t.append(striped("toit_haut", 1.5, 0.12, 5.0, 6.5, 20, [cream, red]))
    t.append(striped("frise", 1.62, 1.5, 4.82, 5.02, 20, [gold]))
    for sx in (-1, 1):
        o.append(cyl("mat", 0.09, 0.07, 8.2, (sx * 1.05, 0, 4.1), wood, verts=6))
        o.append(cyl("pomme", 0.14, 0.14, 0.14, (sx * 1.05, 0, 8.25), gold, verts=6))
        t.append(pennant(sx * 1.05, 0, 8.15, "2f6fb4" if sx < 0 else gold, 1.0, 0.3))
    o.append(box("porche", (1.7, 1.5, 2.1), (0, -4.95, 1.2), "7a2420"))
    o.append(box("entree", (1.2, 0.12, 1.7), (0, -5.72, 1.0), "241a16"))
    t.append(striped("auvent", 1.55, 0.1, 2.25, 3.0, 8, [cream, red], sq=0.85))
    t[-1].location = (0, -5.0, 0)
    o.append(box("fronton", (2.1, 0.14, 0.5), (0, -5.74, 2.35), gold))
    o.append(box("guichet", (0.9, 0.9, 1.5), (2.3, -5.3, 0.95), "2f6fb4"))
    o.append(cyl("guichet_toit", 0.8, 0.05, 0.6, (2.3, -5.3, 2.0), gold, verts=4, rot=(0, 0, math.pi / 4)))
    for k in range(10):
        a = math.pi * 2 * (k + 0.5) / 10
        if abs(math.sin(a) + 1) < 0.25:
            continue
        x, y = 5.05 * math.cos(a), 5.05 * math.sin(a)
        o.append(cyl("piquet", 0.05, 0.05, 1.0, (x * 1.12, y * 1.12, 0.5), wood, verts=4))
        o.append(box("hauban", (0.03, 0.03, 2.1), (x * 1.04, y * 1.04, 1.45), "d8cfae", rot=(0.55 * math.sin(a), -0.55 * math.cos(a), 0)))
    for o2 in t:
        o2["layer"] = 1
    export_static("d9_centre", o + t, "script Blender")


def make_wagon():
    red, gold, teal, wood = "a83a30", "d9a73a", "2f7f78", "4a3526"
    o = [box("chassis", (3.5, 1.5, 0.16), (0, 0, 0.78), wood), box("caisse", (3.3, 1.7, 1.55), (0, 0, 1.62), red)]
    roof = cyl("toit", 0.98, 0.98, 3.6, (0, 0, 2.38), teal, verts=12, rot=(0, math.pi / 2, 0))
    roof.scale = (1, 1, 0.45)
    apply_tf(roof)
    roof.location = (0, 0, 2.38 * 0.55)
    o.append(roof)
    for sx in (-1.15, 1.15):
        for sy in (-1, 1):
            w = cyl("roue", 0.55, 0.55, 0.14, (sx, sy * 0.9, 0.55), wood, verts=10, rot=(math.pi / 2, 0, 0))
            w["double"] = 1
            o.append(w)
            o.append(cyl("moyeu", 0.14, 0.14, 0.2, (sx, sy * 0.93, 0.55), gold, verts=6, rot=(math.pi / 2, 0, 0)))
    d = []
    for sy in (-1, 1):
        d.append(box("bandeau", (3.34, 0.06, 0.16), (0, sy * 0.86, 2.3), gold))
        d.append(box("plinthe", (3.34, 0.06, 0.14), (0, sy * 0.86, 0.93), gold))
        for x in (-0.9, 0.5):
            d.append(box("fenetre", (0.6, 0.06, 0.6), (x, sy * 0.87, 1.75), "f0d98a"))
            d.append(box("volet", (0.16, 0.07, 0.66), (x - 0.4, sy * 0.87, 1.75), teal))
            d.append(box("volet2", (0.16, 0.07, 0.66), (x + 0.4, sy * 0.87, 1.75), teal))
    d.append(box("porte", (0.06, 0.7, 1.25), (-1.67, 0, 1.55), teal))
    d.append(box("marche1", (0.4, 0.8, 0.12), (-1.95, 0, 0.62), wood))
    d.append(box("marche2", (0.4, 0.8, 0.12), (-2.3, 0, 0.32), wood))
    d.append(box("timon", (1.5, 0.1, 0.1), (2.4, 0, 0.6), wood, rot=(0, 0.25, 0)))
    d.append(cyl("cheminee", 0.1, 0.1, 0.7, (0.9, 0.35, 2.95), "3a3a3c", verts=6))
    export_static("d9_bati", o + layer3(d), "script Blender")


def make_sidetent():
    blue, cream, gold = "2f6fb4", "efe6cf", "d9a73a"
    t = [striped("mur", 1.25, 1.25, 0.0, 1.25, 12, [blue, cream]), striped("frange", 1.42, 1.25, 1.05, 1.3, 12, [cream, blue]),
         striped("toit", 1.42, 0.06, 1.28, 3.1, 12, [blue, cream])]
    o = [cyl("mat", 0.05, 0.04, 4.3, (0, 0, 2.15), "5a4630", verts=5), box("entree", (0.7, 0.1, 1.0), (0, -1.24, 0.5), "1e2a3a")]
    t.append(pennant(0, 0, 4.3, gold, 0.75, 0.4))
    export_static("d9_grand", o + t, "script Blender")


def make_circus_props():
    red, gold = "b8342c", "d9a73a"
    o = [cyl("tabouret", 0.5, 0.36, 0.5, (-0.3, 0.1, 0.25), red, verts=10), cyl("tabouret_haut", 0.38, 0.38, 0.06, (-0.3, 0.1, 0.53), gold, verts=10)]
    o.append(cyl("tambour", 0.32, 0.32, 0.4, (0.55, -0.35, 0.2), "efe6cf", verts=10))
    o.append(cyl("tambour_c1", 0.34, 0.34, 0.07, (0.55, -0.35, 0.04), red, verts=10))
    o.append(cyl("tambour_c2", 0.34, 0.34, 0.07, (0.55, -0.35, 0.37), red, verts=10))
    for x, y, r, c in ((0.5, 0.55, 0.24, "2f6fb4"), (0.05, -0.7, 0.17, gold), (-0.75, -0.55, 0.2, "3f9a5a")):
        o.append(ico("balle", r, (x, y, r), c, sub=1))
    o.append(box("caisse", (0.5, 0.5, 0.42), (-0.55, 0.85, 0.21), "9a7a4e", rot=(0, 0, 0.4)))
    o.append(box("etoile", (0.3, 0.02, 0.3), (-0.55, 0.6, 0.23), gold, rot=(0, 0.78, 0.4)))
    export_static("d9_petit", o, "script Blender")


def make_markethall():
    st, wood, wall = "a39c8c", "5a4028", "d8cdb2"
    tiles = ["a5533c", "b05e44", "96482f", "a95a40"]
    o = [box("dallage", (10.6, 6.6, 0.3), (0.6, 0, 0.15), "b3ab98")]
    for x in (-3.4, -1.4, 0.6, 2.6, 4.6):
        for y in (-2.5, 2.5):
            o.append(box("pilier", (0.34, 0.34, 2.7), (x, y, 1.65), wood))
            o.append(box("base", (0.55, 0.55, 0.3), (x, y, 0.45), st))
            o.append(box("aisselier", (0.12, 0.12, 1.1), (x + 0.42, y, 2.62), wood, rot=(0, 0.8, 0)))
            o.append(box("aisselier2", (0.12, 0.12, 1.1), (x - 0.42, y, 2.62), wood, rot=(0, -0.8, 0)))
    for y in (-2.5, 2.5):
        o.append(box("sabliere", (8.5, 0.26, 0.26), (0.6, y, 3.05), wood))
    roof = shift(tiled_roof(8.6, 5.4, 2.7, 3.15, tiles, over=0.55, nx=2, ny=9, seed=7), 0.6)
    roof["double"] = 1
    roof["layer"] = 1
    for x in (-3.7, 4.9):
        g = shift(gable_wall(0.1, 5.4, 2.7, 3.15, "6a4a2e"), x)
        g["double"] = 1
        o.append(g)
    for x, c in ((-1.4, "c8452f"), (0.6, "e8b23a"), (2.6, "5f9a48")):
        o.append(box("etal", (1.3, 2.6, 0.8), (x + 0.0, 0, 0.7), "8a6a44"))
        o.append(box("denrees", (1.1, 2.3, 0.22), (x, 0, 1.2), c))
    # beffroi
    bx = -5.4
    o.append(box("tour", (2.5, 2.5, 7.2), (bx, 0, 3.6), wall))
    o.append(box("tour_socle", (2.8, 2.8, 0.9), (bx, 0, 0.45), st))
    o.append(box("corniche", (2.9, 2.9, 0.25), (bx, 0, 7.3), st))
    o.append(box("lanterne", (2.0, 2.0, 1.5), (bx, 0, 8.15), wall))
    o.append(cyl("fleche", 1.75, 0.05, 3.0, (bx, 0, 10.4), "4f5a66", verts=4, rot=(0, 0, math.pi / 4)))
    o.append(cyl("epi", 0.05, 0.03, 0.9, (bx, 0, 12.2), "d9a73a", verts=4))
    d = []
    for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        d.append(cyl("cadran", 0.62, 0.62, 0.08, (bx + sx * 1.27, sy * 1.27, 5.9), "f2ead2", verts=12, rot=(math.pi / 2 * abs(sy), math.pi / 2 * abs(sx), 0)))
        d.append(box("aiguille", (0.07 if sx else 0.5, 0.07 if sy else 0.5, 0.07), (bx + sx * 1.33, sy * 1.33, 5.98), "2a2622"))
        d.append(box("abat_son", (0.1 if sx else 0.9, 0.1 if sy else 0.9, 1.0), (bx + sx * 1.01, sy * 1.01, 8.15), "2e2a26"))
        d.append(box("meurtriere", (0.1 if sx else 0.3, 0.1 if sy else 0.3, 0.8), (bx + sx * 1.26, sy * 1.26, 3.2), "2a2e33"))
    d.append(box("porte", (0.8, 0.1, 1.6), (bx, -1.27, 1.55), "3a2a1a"))
    export_static("d10_centre", o + [roof] + layer3(d), "script Blender")


def make_shop():
    def extra(w, d, wh):
        e = [box("etal", (1.9, 0.7, 0.7), (-0.5, -d / 2 - 0.55, 0.55), "8a6a44")]
        e.append(box("fruits", (1.7, 0.55, 0.16), (-0.5, -d / 2 - 0.55, 0.96), "d9822e"))
        for i in range(5):
            e.append(box("store%d" % i, (0.44, 1.05, 0.06), (-1.38 + i * 0.44, -d / 2 - 0.5, 2.05), "b8342c" if i % 2 == 0 else "efe6cf", rot=(0.35, 0, 0)))
        e.append(box("enseigne", (0.08, 0.6, 0.45), (w / 2 + 0.35, -d / 2 + 0.3, 2.3), "d9a73a"))
        e.append(box("potence", (0.08, 0.08, 0.1), (w / 2 + 0.2, -d / 2 + 0.3, 2.58), "2e2a26"))
        return e
    make_house("d10_bati", 3.8, 3.0, 2.7, "e6dcc0", ["a5533c", "b05e44", "96482f"], 9, extra=extra)


def make_stall():
    wood = "5a4028"
    o = [box("comptoir", (2.2, 1.0, 0.85), (0, 0, 0.42), "8a6a44"), box("plateau", (2.4, 1.2, 0.08), (0, 0, 0.88), "a8895a")]
    for sx in (-1.1, 1.1):
        for sy in (-0.55, 0.55):
            o.append(box("montant", (0.1, 0.1, 2.5), (sx, sy, 1.25), wood))
    vs, fs, idx = [], [], []
    n = 6
    for i in range(n + 1):
        x = -1.35 + 2.7 * i / n
        vs += [(x, -0.95, 2.25), (x, 0.0, 2.85), (x, 0.95, 2.25)]
    for i in range(n):
        b = i * 3
        fs += [(b, b + 3, b + 4, b + 1), (b + 1, b + 4, b + 5, b + 2)]
        idx += [i % 2, i % 2]
    o.append(mesh_obj("bache", vs, fs, ["2f7f78", "efe6cf"], idx, double=True))
    for x, y, r, c in ((-0.7, -0.15, 0.2, "c8452f"), (-0.3, 0.2, 0.2, "c8452f"), (0.2, -0.1, 0.22, "e8b23a"), (0.7, 0.15, 0.24, "5f9a48"), (0.55, -0.3, 0.17, "d9822e")):
        o.append(ico("denree", r, (x, y, 0.92 + r * 0.7), c, sub=1))
    o.append(box("ardoise", (0.5, 0.05, 0.36), (0, -0.62, 1.55), "2a2e33"))
    o.append(box("corde", (0.03, 0.03, 0.8), (0, -0.6, 2.1), "d8cfae"))
    export_static("d10_grand", o, "script Blender")


def make_baskets():
    o = []
    for x, y, c in ((-0.4, 0.15, "c8452f"), (0.35, -0.3, "5f9a48"), (0.3, 0.55, "e8b23a")):
        o.append(cyl("panier", 0.3, 0.36, 0.34, (x, y, 0.17), "a8895a", verts=8))
        o.append(cyl("bord", 0.38, 0.38, 0.06, (x, y, 0.34), "8a6f44", verts=8))
        o.append(ico("tas", 0.3, (x, y, 0.36), c, sub=1, scale=(1, 1, 0.5)))
    o.append(ico("sac", 0.32, (-0.45, -0.6, 0.26), "d6c9a0", sub=1, scale=(1, 0.8, 0.85), jitter=0.03, seed=3))
    o.append(box("cageot", (0.6, 0.45, 0.25), (-0.1, 0.95, 0.125), "9a7a4e", rot=(0, 0, 0.3)))
    export_static("d10_petit", o, "script Blender")


def make_tidemill():
    st, st2, wood = "a9a294", "8d877a", "4a3526"
    tiles = ["6b5a4a", "76644f", "5f5042", "7d6a55"]
    o = [box("quai", (9.4, 6.4, 0.7), (0, 0.3, 0.35), st2), box("corps", (7.0, 4.0, 3.6), (0.4, 0.8, 2.5), st)]
    o.append(shift(gable_wall(7.0, 4.0, 2.5, 4.3, st), 0.4, 0.8))
    roof = shift(tiled_roof(7.0, 4.0, 2.5, 4.3, tiles, over=0.4, nx=2, ny=9, seed=11), 0.4, 0.8)
    roof["double"] = 1
    roof["layer"] = 1
    o.append(box("appentis", (2.6, 2.4, 2.2), (-3.0, -1.6, 1.8), "b9b2a2"))
    ap = mesh_obj("appentis_toit", [(-4.4, -2.9, 2.9), (-1.6, -2.9, 2.9), (-1.6, -0.3, 3.7), (-4.4, -0.3, 3.7)], [(0, 1, 2, 3)], [tiles[0]], [0], double=True)
    ap["layer"] = 1
    # bief et roue a aubes sur la facade avant
    o.append(box("bief", (4.6, 1.3, 0.5), (1.6, -2.2, 0.55), "3f6f86"))
    o.append(box("bajoyer", (4.8, 0.3, 1.1), (1.6, -2.95, 0.85), st2))
    wheel = []
    cx, cy, cz, R = 1.6, -2.05, 2.25, 2.0
    for sy in (-0.42, 0.42):
        ring = striped("jante", R, R - 0.28, 0, 0, 14, [wood], double=True)
        ring.rotation_euler = (math.pi / 2, 0, 0)
        ring.location = (cx, cy + sy, cz)
        apply_tf(ring)
        wheel.append(ring)
    for k in range(14):
        a = 2 * math.pi * k / 14
        wheel.append(box("aube", (0.55, 0.9, 0.07), (cx + (R - 0.2) * math.cos(a), cy, cz + (R - 0.2) * math.sin(a)), "6a4f36", rot=(0, -a, 0)))
    for k in range(7):
        a = math.pi * k / 7
        wheel.append(box("rayon", (2 * R - 0.4, 0.09, 0.09), (cx, cy - 0.42, cz), wood, rot=(0, -a, 0)))
        wheel.append(box("rayon2", (2 * R - 0.4, 0.09, 0.09), (cx, cy + 0.42, cz), wood, rot=(0, -a, 0)))
    wheel.append(cyl("arbre", 0.18, 0.18, 1.6, (cx, cy + 0.3, cz), "3a2a1a", verts=8, rot=(math.pi / 2, 0, 0)))
    for w in wheel:
        w["double"] = 1
    d = []
    for x in (-1.6, 3.0):
        d.append(box("arche", (1.0, 0.1, 0.9), (x, -1.22, 1.15), "23282c"))
    for x in (-1.7, 0.4, 2.5):
        d.append(box("fenetre", (0.55, 0.1, 0.7), (x, 2.83, 2.9), "e3c66a"))
    d.append(box("fenetre_h", (0.6, 0.1, 0.6), (3.2, -1.23, 3.5), "e3c66a"))
    d.append(box("porte", (0.1, 0.9, 1.7), (3.93, 0.8, 1.55), "3a2a1a"))
    d.append(box("lucarne", (0.1, 0.7, 0.8), (3.93, 0.8, 4.9), "3a2a1a"))
    d.append(box("potence", (1.0, 0.14, 0.14), (4.4, 0.8, 5.5), wood))
    d.append(box("corde", (0.04, 0.04, 1.6), (4.8, 0.8, 4.7), "d8cfae"))
    d.append(ico("sac_pendu", 0.26, (4.8, 0.8, 3.8), "d6c9a0", sub=1, scale=(1, 1, 1.2)))
    o.append(box("cheminee", (0.6, 0.6, 1.6), (-1.8, 0.8, 6.4), "77756d"))
    for x, y in ((3.6, -1.6), (4.1, -1.1), (3.5, -0.9)):
        o.append(ico("sac", 0.32, (x, y, 0.95), "d6c9a0", sub=1, scale=(1, 0.8, 0.8), jitter=0.03, seed=int(x * 10)))
    export_static("d11_centre", o + [roof, ap] + wheel + layer3(d), "script Blender")


def make_miller_house():
    def extra(w, d, wh):
        e = [ico("sac", 0.3, (w / 2 + 0.4, -0.5, 0.25), "d6c9a0", sub=1, scale=(1, 0.8, 0.8)), ico("sac2", 0.3, (w / 2 + 0.45, 0.2, 0.25), "cdbf96", sub=1, scale=(0.8, 1, 0.8))]
        e.append(cyl("meule", 0.5, 0.5, 0.16, (-w / 2 - 0.25, 0.4, 0.5), "9a968c", verts=10, rot=(0, math.pi / 2 - 0.25, 0)))
        return e
    make_house("d11_bati", 3.6, 2.9, 2.4, "cfc8b6", ["b79b57", "a88c4c", "c2a763"], 13, timber=False, extra=extra)


def make_poplar():
    rnd = random.Random(8)
    o = [cyl("tronc", 0.2, 0.13, 1.4, (0, 0, 0.7), "5a4a36", verts=6)]
    prof = [0.5, 0.74, 0.82, 0.8, 0.74, 0.64, 0.52, 0.4, 0.28, 0.16]
    cols = ["5f8f3e", "6c9a46", "557f36", "79a44e"]
    z = 0.9
    for i, r in enumerate(prof):
        dpt = 1.2 - i * 0.03
        c = cyl("etage%d" % i, r, r * 0.35, dpt, (rnd.uniform(-0.06, 0.06), rnd.uniform(-0.06, 0.06), z + dpt / 2), cols[i % 4], verts=7, rot=(0, 0, rnd.uniform(0, 1)))
        for v in c.data.vertices:
            v.co.x += rnd.uniform(-0.06, 0.06)
            v.co.y += rnd.uniform(-0.06, 0.06)
        o.append(c)
        z += dpt * 0.6
    export_static("d11_grand", o, "script Blender")


def make_sacks():
    o = []
    for x, y, z, c, sc in ((-0.3, 0.0, 0.24, "d6c9a0", (1, 0.8, 0.8)), (0.3, 0.25, 0.24, "cdbf96", (0.8, 1, 0.8)), (0.0, 0.1, 0.62, "ddd2ac", (0.9, 0.8, 0.7))):
        o.append(ico("sac", 0.34, (x, y, z), c, sub=1, scale=sc, jitter=0.03, seed=int(x * 10 + 5)))
    o.append(cyl("meule", 0.5, 0.5, 0.16, (0.55, -0.6, 0.42), "9a968c", verts=10, rot=(0.0, 1.2, 0.5)))
    o.append(cyl("oeil", 0.1, 0.1, 0.18, (0.55, -0.6, 0.42), "3a3a3c", verts=6, rot=(0.0, 1.2, 0.5)))
    o.append(box("brouette", (0.8, 0.5, 0.3), (-0.6, -0.75, 0.38), "8a6a44", rot=(0, -0.15, 0.3)))
    o.append(cyl("roue", 0.2, 0.2, 0.08, (-1.0, -0.88, 0.2), "4a3526", verts=8, rot=(math.pi / 2, 0, 0.3)))
    export_static("d11_petit", o, "script Blender")


guarded("carte", make_terrain)
for _i in range(1, len(SCENES)):
    guarded("carte%d" % _i, lambda _i=_i: make_terrain(_i))
guarded("d1_centre", make_chapel)
guarded("d1_bati", make_vault)
guarded("d1_grand", make_cypress)
guarded("d1_petit", make_tomb)
for _n, _f in (("d2_centre", make_harbour), ("d2_bati", make_warehouse), ("d2_grand", make_crane), ("d2_petit", make_barrels), ("d3_centre", make_saltbarn), ("d3_bati", make_hut), ("d3_grand", make_mulon), ("d3_petit", make_reeds), ("d4_centre", make_keep), ("d4_bati", make_ruintower), ("d4_petit", make_rubble), ("d5_centre", make_hall), ("d5_bati", make_fisher_house), ("d5_grand", make_nets), ("d5_petit", make_boat),
               ("d6_centre", make_greatlight), ("d6_bati", make_keeper_house), ("d6_grand", make_seastack), ("d6_petit", make_gorse),
               ("d7_centre", make_shipyard), ("d7_bati", make_sawshed), ("d7_grand", make_logs), ("d7_petit", make_yardstuff),
               ("d8_centre", make_dolmen), ("d8_bati", make_stonehut), ("d8_grand", make_menhir), ("d8_petit", make_heather)):
    guarded(_n, _f)
for _n, _f in (("d9_centre", make_bigtop), ("d9_bati", make_wagon), ("d9_grand", make_sidetent), ("d9_petit", make_circus_props),
               ("d10_centre", make_markethall), ("d10_bati", make_shop), ("d10_grand", make_stall), ("d10_petit", make_baskets),
               ("d11_centre", make_tidemill), ("d11_bati", make_miller_house), ("d11_grand", make_poplar), ("d11_petit", make_sacks)):
    guarded(_n, _f)
for kind, tgt in (("noye", 430), ("coureur", 390), ("bouffi", 480), ("scaphandrier", 420)):
    guarded("z_" + kind, lambda kind=kind, tgt=tgt: make_zombie(kind, tgt))
guarded("chene", lambda: make_tree("chene", "OAK", 3, 5.2, "feuillu"))
guarded("pin", lambda: make_tree("pin", "PINE", 5, 6.2, "pin"))
guarded("saule", lambda: make_tree("saule", "OAK", 12, 4.6, "saule"))
guarded("buisson", make_bush)
guarded("rocher", lambda: make_rock("rocher", 4, 0.9))
guarded("maison", lambda: make_house("maison", 3.8, 3.0, 2.5, "ded3b8", ["a04f3a", "a9563f", "994936"], 1))
guarded("abbaye", make_abbey)
guarded("epave", make_wreck)
guarded("tours", make_towers)
log("FIN")

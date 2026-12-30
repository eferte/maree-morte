# arbres_rendu.py - rend les arbres Modular Tree en images detourees, 16 angles par espece par espece.
import bpy, math, sys, time, json, os
from mathutils import Vector, Matrix
args = sys.argv[sys.argv.index("--") + 1:]
OUT = args[0]
ONLY = args[1:] 
TILE = 640
E = math.asin(0.4082 / 0.7071)
NA = 16
CUT = {"pin": 1.7, "chene": 1.3, "saule": 0.7}
LEAF = {"pin": ((0.012, 0.065, 0.035), (0.04, 0.15, 0.06)), "chene": ((0.035, 0.11, 0.015), (0.11, 0.22, 0.03)), "saule": ((0.07, 0.15, 0.03), (0.17, 0.27, 0.06))}
SPEC = [("chene", "OAK", 3, 5.2), ("pin", "PINE", 21, 6.2), ("saule", "WILLOW", 12, 4.6)]

def mat(name, base, vary, rough, cut, keep, trans=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = vary[0]
    nt.links.new(geo.outputs["Position"], nz.inputs["Vector"])
    mix = nt.nodes.new("ShaderNodeMixRGB")
    mix.inputs[1].default_value = base + (1,)
    mix.inputs[2].default_value = vary[1] + (1,)
    nt.links.new(nz.outputs["Fac"], mix.inputs[0])
    nt.links.new(mix.outputs[0], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    zj = nt.nodes.new("ShaderNodeMath"); zj.operation = "MULTIPLY_ADD"
    nt.links.new(nz.outputs["Fac"], zj.inputs[0]); zj.inputs[1].default_value = 0.5
    nt.links.new(sep.outputs["Z"], zj.inputs[2])
    up = nt.nodes.new("ShaderNodeMath"); up.operation = "GREATER_THAN"
    nt.links.new(zj.outputs[0], up.inputs[0]); up.inputs[1].default_value = cut + 0.25
    flat = nt.nodes.new("ShaderNodeVectorMath"); flat.operation = "MULTIPLY"
    nt.links.new(geo.outputs["Position"], flat.inputs[0]); flat.inputs[1].default_value = (1, 1, 0)
    ln = nt.nodes.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"
    nt.links.new(flat.outputs[0], ln.inputs[0])
    near = nt.nodes.new("ShaderNodeMath"); near.operation = "LESS_THAN"
    nt.links.new(ln.outputs["Value"], near.inputs[0]); near.inputs[1].default_value = keep
    al = nt.nodes.new("ShaderNodeMath"); al.operation = "MAXIMUM"
    nt.links.new(up.outputs[0], al.inputs[0]); nt.links.new(near.outputs[0], al.inputs[1])
    nt.links.new(al.outputs[0], b.inputs["Alpha"])
    if trans > 0:
        for k in ("Subsurface Weight",):
            if k in b.inputs:
                b.inputs[k].default_value = trans
        if "Subsurface Radius" in b.inputs:
            b.inputs["Subsurface Radius"].default_value = (0.3, 0.6, 0.1)
    return m

def setup():
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.film_transparent = True
    sc.render.resolution_x = TILE
    sc.render.resolution_y = TILE
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Standard"
    for k, v in (("use_raytracing", True), ("use_gtao", True), ("taa_render_samples", 48), ("use_shadows", True)):
        try:
            setattr(sc.eevee, k, v)
        except Exception as e:
            print("EEVEE", k, e)
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.62, 0.72, 0.85, 1)
    bg.inputs[1].default_value = 0.38
    sc.world = w
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type = "ORTHO"
    sc.collection.objects.link(cam)
    sc.camera = cam
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.6
    sun.data.angle = 0.05
    sc.collection.objects.link(sun)
    return cam, sun

def aim(o, pos, target):
    o.location = pos
    d = (Vector(target) - Vector(pos)).normalized()
    o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

meta = {}
for name, preset, seed, height in SPEC:
    if ONLY and name not in ONLY:
        continue
    seed = int(os.environ.get("GRAINE", seed))
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.modular_tree")
    bpy.ops.mtree.quick_generate(seed=seed, preset=preset, add_leaves=True)
    cam, sun = setup()
    tree = [o for o in bpy.data.objects if o.name.startswith("Tree")][0]
    pine = preset == "PINE"
    bark = mat("ecorce", (0.07, 0.045, 0.028), (9.0, (0.14, 0.10, 0.065)), 0.9, CUT[name], 0.4)
    leaf = mat("feuille", LEAF[name][0], (1.6, LEAF[name][1]), 0.55, CUT[name], 0.0, 0.25)
    tree.data.materials.clear()
    tree.data.materials.append(bark)
    for o in bpy.data.objects:
        if o.name.startswith("Leaf"):
            o.data.materials.clear()
            o.data.materials.append(leaf)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = tree.evaluated_get(dg)
    bb = [ev.matrix_world @ Vector(c) for c in ev.bound_box]
    zmin = min(p.z for p in bb); zmax = max(p.z for p in bb)
    rad = max(max(abs(p.x), abs(p.y)) for p in bb)
    k = height / (zmax - zmin)
    tree.scale = (k, k, k)
    tree.location = (0, 0, -zmin * k)
    rad *= k
    for suf, el in (("", E),):
        span = max(height * math.cos(el) + 2 * rad * math.sin(el), 2 * rad) * 1.06
        cam.data.ortho_scale = span
        base_v = 0.5 * span - rad * math.sin(el) - 0.03 * span
        cz = base_v / math.cos(el)
        meta[name + suf] = {"span": round(span, 3), "base": round(1.0 - (rad * math.sin(el) + 0.03 * span) / span, 4)}
        for d in range(NA):
            a = -d * 2 * math.pi / NA
            R = Matrix.Rotation(a, 3, "Z")
            cpos = R @ Vector((math.cos(el) / math.sqrt(2), -math.cos(el) / math.sqrt(2), math.sin(el))) * 60 + Vector((0, 0, cz))
            aim(cam, cpos, (0, 0, cz))
            cam.data.clip_end = 200
            L = R @ Vector((0.62, -0.25, 0.74))
            aim(sun, L * 50, (0, 0, 0))
            bpy.context.scene.render.filepath = os.path.join(OUT, "%s%s_%d.png" % (name, suf, d))
            bpy.ops.render.render(write_still=True)
            print("RENDU", name + suf, d, round(time.time() - t0, 1), flush=True)
            if len(ONLY) > 1 and ONLY[-1] == "un":
                break
json.dump(meta, open(os.path.join(OUT, "meta_%s.json" % "_".join(sorted(meta))), "w"))
print("META", meta)

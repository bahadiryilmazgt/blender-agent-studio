"""Episode 001 - "Panda and the Red Ball" (15 s, 24 fps, 1920x1080).

Deterministic Blender 5.2 scene builder. From an empty factory scene it creates
the meadow, the rigged panda, the red ball, three shot cameras, lights, the
full 360-frame animation and the render settings, then saves an editable .blend.

    blender --background --factory-startup --python-exit-code 1 \
        --python scripts/build_episode.py -- --output blend/panda_episode_001.blend

Options after "--":
    --output PATH        .blend to write (required)
    --report PATH        JSON build report (ball path, IK reach, timings)
    --character-only     panda + rig only (for multiview model evidence)

Everything is procedural: no downloaded assets, no external services.
"""
import argparse
import json
import math
import random
import sys
import time

import bmesh
import bpy
from mathutils import Euler, Matrix, Quaternion, Vector, noise

# ============================================================== constants
FPS = 24
FRAME_START, FRAME_END = 1, 360
RES_X, RES_Y = 1920, 1080
SEED = 1001

SHOTS = [  # (camera name, first frame, last frame)
    ("CAM_Shot1_Wide", 1, 100),
    ("CAM_Shot2_Push", 101, 216),
    ("CAM_Shot3_Wave", 217, 360),
]

# Panda proportions (metres). The panda stands at the origin facing -Y;
# its left side is +X.
BODY_C, BODY_R = Vector((0.0, 0.0, 0.40)), Vector((0.27, 0.235, 0.29))
HEAD_C, HEAD_R = Vector((0.0, 0.0, 0.86)), Vector((0.30, 0.26, 0.255))
SHOULDER_L = Vector((0.19, -0.015, 0.555))
ARM_REST_DIR_L = Vector((0.73, -0.18, -0.66)).normalized()
UPPER_LEN, FORE_LEN, HAND_LEN = 0.15, 0.13, 0.15
PAW_CENTER_ON_HAND = 0.07     # paw sphere centre, measured along the hand bone
PAW_RADIUS = 0.074            # effective (subdivided) paw radius
HIP_L = Vector((0.115, 0.0, 0.25))
ANKLE_Z = 0.07

BALL_RADIUS = 0.25

# Timing (frames)
BALL_ROLL_IN = (1, 88)
PUSH_CONTACT, PUSH_RELEASE = 148, 153
PUSH_DISTANCE = 0.11          # ball travel while the paws are on it
BALL_DECEL = 0.25             # m/s^2 after release (grass rolling resistance)

# Palette (linear RGB, pastel)
CREAM = (0.93, 0.90, 0.84)
CHARCOAL = (0.055, 0.055, 0.075)
BLUSH = (0.98, 0.50, 0.56)
PAD_PINK = (0.95, 0.55, 0.62)
MINT = (0.36, 0.80, 0.66)
BALL_RED = (0.80, 0.055, 0.07)
HORIZON = (0.72, 0.85, 0.99)
SKY_MID = (0.42, 0.66, 0.96)
SKY_TOP = (0.22, 0.46, 0.90)
HAZE = (0.68, 0.81, 0.97)
# Khronos PBR Neutral keeps authored base colours saturated (AgX desaturated the
# pastel greens to ~0.25 saturation in the preview; see notes/review_log.md R3).
VIEW_TRANSFORM = "Khronos PBR Neutral"
EXPOSURE = -0.5
BUTTERFLY_SCALE = 1.8      # storybook scale so the wings read at 1080p

REPORT = {"warnings": []}


# ============================================================== small helpers
def smoothstep(e0, e1, x):
    t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--report", default="")
    p.add_argument("--character-only", action="store_true")
    return p.parse_args(argv)


def reset_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for datablocks in (bpy.data.meshes, bpy.data.materials, bpy.data.cameras,
                       bpy.data.lights, bpy.data.curves, bpy.data.armatures,
                       bpy.data.node_groups, bpy.data.textures, bpy.data.actions):
        for block in list(datablocks):
            datablocks.remove(block)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)


def new_collection(name, parent=None):
    coll = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(coll)
    return coll


def find_layer_collection(layer_coll, name):
    if layer_coll.collection.name == name:
        return layer_coll
    for child in layer_coll.children:
        found = find_layer_collection(child, name)
        if found:
            return found
    return None


# ============================================================== materials
def node_tree_of(idblock):
    try:
        idblock.use_nodes = True
    except (AttributeError, TypeError):
        pass
    return idblock.node_tree


def set_input(node, name, value):
    sock = node.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def principled(name, color, roughness=0.5, subsurface=0.0,
               sss_radius=(0.10, 0.05, 0.03), sheen=0.0, coat=0.0,
               specular=0.5, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name)
    tree = node_tree_of(mat)
    nodes = tree.nodes
    bsdf = nodes.get("Principled BSDF")
    out = nodes.get("Material Output")
    if bsdf is None:
        nodes.clear()
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
        out = nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    set_input(bsdf, "Base Color", (*color, 1.0))
    set_input(bsdf, "Roughness", roughness)
    set_input(bsdf, "Subsurface Weight", subsurface)
    set_input(bsdf, "Subsurface Radius", sss_radius)
    set_input(bsdf, "Subsurface Scale", 0.05)
    set_input(bsdf, "Sheen Weight", sheen)
    set_input(bsdf, "Sheen Roughness", 0.5)
    set_input(bsdf, "Coat Weight", coat)
    set_input(bsdf, "Coat Roughness", 0.08)
    set_input(bsdf, "Specular IOR Level", specular)
    if emission is not None:
        set_input(bsdf, "Emission Color", (*emission, 1.0))
        set_input(bsdf, "Emission Strength", emission_strength)
    mat.diffuse_color = (*color, 1.0)
    if emission is not None:
        no_light_sampling(mat)
    return mat


def no_light_sampling(mat):
    """Glow-only emission (haze, clouds, eye sparkles) must not join Cycles' light
    tree: as lights they add huge sampling cost and noise for no visible gain."""
    for holder in (getattr(mat, "cycles", None), mat):
        if holder is not None and hasattr(holder, "emission_sampling"):
            holder.emission_sampling = "NONE"
            return True
    REPORT["warnings"].append(f"emission_sampling unavailable for {mat.name}")
    return False


def add_fur_bump(mat, strength=0.04, scale=140.0):
    """Very fine velvet-like bump so fur surfaces are not plastic-smooth."""
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    tex = tree.nodes.new("ShaderNodeTexNoise")
    set_input(tex, "Scale", scale)
    set_input(tex, "Detail", 4.0)
    bump = tree.nodes.new("ShaderNodeBump")
    set_input(bump, "Strength", strength)
    set_input(bump, "Distance", 0.002)
    tree.links.new(tex.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def masked_fur_material(name, attr_name):
    """Cream/charcoal fur driven by a painted color attribute (0 cream, 1 dark)."""
    mat = principled(name, CREAM, roughness=0.62, subsurface=0.06, sheen=0.45)
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    attr = tree.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = attr_name
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*CREAM, 1.0)
    ramp.color_ramp.elements[1].color = (*CHARCOAL, 1.0)
    tree.links.new(attr.outputs["Color"], ramp.inputs["Fac"])
    tree.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    add_fur_bump(mat)
    return mat


def haze_material(name, color, roughness=0.8, color2=None, noise_scale=0.0,
                  haze_start=12.0, haze_end=95.0, haze_max=0.75, sheen=0.0):
    """Principled material that fades toward the sky haze with camera distance
    (cheap aerial perspective, no volumetrics)."""
    mat = principled(name, color, roughness=roughness, sheen=sheen)
    tree = mat.node_tree
    nodes, links = tree.nodes, tree.links
    bsdf = nodes["Principled BSDF"]
    out = nodes["Material Output"]
    if color2 is not None and noise_scale > 0:
        tex = nodes.new("ShaderNodeTexNoise")
        set_input(tex, "Scale", noise_scale)
        set_input(tex, "Detail", 3.0)
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.35
        ramp.color_ramp.elements[0].color = (*color, 1.0)
        ramp.color_ramp.elements[1].position = 0.65
        ramp.color_ramp.elements[1].color = (*color2, 1.0)
        links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    cam = nodes.new("ShaderNodeCameraData")
    rng = nodes.new("ShaderNodeMapRange")
    set_input(rng, "From Min", haze_start)
    set_input(rng, "From Max", haze_end)
    set_input(rng, "To Min", 0.0)
    set_input(rng, "To Max", haze_max)
    links.new(cam.outputs["View Distance"], rng.inputs["Value"])
    emit = nodes.new("ShaderNodeEmission")
    set_input(emit, "Color", (*HAZE, 1.0))
    set_input(emit, "Strength", 1.0)
    mix = nodes.new("ShaderNodeMixShader")
    links.new(rng.outputs["Result"], mix.inputs[0])
    links.new(bsdf.outputs["BSDF"], mix.inputs[1])
    links.new(emit.outputs["Emission"], mix.inputs[2])
    links.new(mix.outputs["Shader"], out.inputs["Surface"])
    no_light_sampling(mat)
    return mat


def ball_material():
    mat = principled("MAT_Ball_Red", BALL_RED, roughness=0.28, coat=0.6, specular=0.5)
    tree = mat.node_tree
    nodes, links = tree.nodes, tree.links
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Object"], sep.inputs["Vector"])

    def band(axis_output, half_width):
        absn = nodes.new("ShaderNodeMath")
        absn.operation = "ABSOLUTE"
        links.new(axis_output, absn.inputs[0])
        rng = nodes.new("ShaderNodeMapRange")
        set_input(rng, "From Min", half_width - 0.004)
        set_input(rng, "From Max", half_width + 0.004)
        set_input(rng, "To Min", 1.0)
        set_input(rng, "To Max", 0.0)
        links.new(absn.outputs["Value"], rng.inputs["Value"])
        return rng.outputs["Result"]

    cream_band = band(sep.outputs["Z"], 0.028)
    yellow_band = band(sep.outputs["X"], 0.022)
    mix1 = nodes.new("ShaderNodeMix")
    mix1.data_type = "RGBA"
    mix2 = nodes.new("ShaderNodeMix")
    mix2.data_type = "RGBA"

    def rgba_inputs(node):
        return [s for s in node.inputs if s.type == "RGBA"]

    a1, b1 = rgba_inputs(mix1)[:2]
    a1.default_value = (*BALL_RED, 1.0)
    b1.default_value = (0.98, 0.84, 0.30, 1.0)
    links.new(yellow_band, mix1.inputs[0])
    a2, b2 = rgba_inputs(mix2)[:2]
    links.new([s for s in mix1.outputs if s.type == "RGBA"][0], a2)
    b2.default_value = (0.97, 0.94, 0.86, 1.0)
    links.new(cream_band, mix2.inputs[0])
    links.new([s for s in mix2.outputs if s.type == "RGBA"][0], bsdf.inputs["Base Color"])
    return mat


# ============================================================== geometry helpers
def set_smooth(mesh):
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))


def add_subsurf(obj, render_levels=2, viewport_levels=1):
    mod = obj.modifiers.new("Subdivision", "SUBSURF")
    mod.levels = viewport_levels
    mod.render_levels = render_levels
    return mod


def make_object(name, mesh, coll, material=None, smooth=True, subsurf=2):
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    if material is not None:
        mesh.materials.append(material)
    if smooth:
        set_smooth(mesh)
    if subsurf:
        add_subsurf(obj, subsurf)
    return obj


def ellipsoid_mesh(name, radii, segments=40, rings=20, shaper=None):
    """UV ellipsoid around the local origin; `shaper(local_unit_co) -> co`."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=1.0)
    for v in bm.verts:
        u = v.co.copy()
        co = Vector((u.x * radii[0], u.y * radii[1], u.z * radii[2]))
        v.co = shaper(u, co) if shaper else co
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def lathe_mesh(name, profile, segments=32):
    """Revolve (radius, height) points around local +Z; poles at radius 0."""
    verts, rings, faces = [], [], []
    for radius, height in profile:
        if radius <= 1e-6:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, height))
        else:
            ring = []
            for i in range(segments):
                a = math.tau * i / segments
                ring.append(len(verts))
                verts.append((radius * math.cos(a), radius * math.sin(a), height))
            rings.append(ring)
    for lower, upper in zip(rings, rings[1:]):
        for i in range(segments):
            j = (i + 1) % segments
            if len(lower) == 1:
                faces.append((lower[0], upper[j], upper[i]))
            elif len(upper) == 1:
                faces.append((lower[i], lower[j], upper[0]))
            else:
                faces.append((lower[i], lower[j], upper[j], upper[i]))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def cap_profile(r, z_center, start_deg, end_deg, steps):
    pts = []
    for i in range(steps + 1):
        a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
        pts.append((max(0.0, r * math.cos(a)), z_center + r * math.sin(a)))
    return pts


def frame_from_normal(normal, up=Vector((0.0, 0.0, 1.0)), roll_deg=0.0):
    """3x3 basis: local Z = normal, local Y = `up` projected on the tangent plane."""
    z = normal.normalized()
    y = up - z * up.dot(z)
    if y.length < 1e-6:
        y = Vector((0.0, 1.0, 0.0))
    y.normalize()
    x = y.cross(z)
    m = Matrix((x, y, z)).transposed()
    if roll_deg:
        m = m @ Matrix.Rotation(math.radians(roll_deg), 3, "Z")
    return m


def place(obj, location, basis=None):
    m = basis.to_4x4() if basis is not None else Matrix.Identity(4)
    m.translation = location
    obj.matrix_world = m


def ell_dir(az_deg, el_deg):
    """Direction on the panda's head: az 0 = forward (-Y), +az toward +X."""
    a, e = math.radians(az_deg), math.radians(el_deg)
    return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))


def ell_surface(center, radii, direction):
    d = direction.normalized()
    t = 1.0 / math.sqrt((d.x / radii.x) ** 2 + (d.y / radii.y) ** 2 + (d.z / radii.z) ** 2)
    p = center + d * t
    n = Vector(((p.x - center.x) / radii.x ** 2, (p.y - center.y) / radii.y ** 2,
                (p.z - center.z) / radii.z ** 2)).normalized()
    return p, n


# ============================================================== panda geometry
def body_mask(p):
    """0 = cream fur, 1 = charcoal fur for the torso (shoulder saddle + hips)."""
    phi = math.degrees(math.atan2(abs(p.x), -p.y))   # 0 front, 90 side, 180 back
    saddle = smoothstep(0.44, 0.48, p.z) * (1.0 - smoothstep(0.62, 0.655, p.z))
    front_open = 1.0 - smoothstep(30.0, 46.0, phi)
    hips = 1.0 - smoothstep(0.165, 0.205, p.z)
    return clamp(max(saddle * (1.0 - front_open), hips), 0.0, 1.0)


def build_body(coll, mat):
    def shaper(u, co):
        zl = co.z
        taper = 1.0 - 0.10 * (zl / BODY_R.z)
        belly = 1.0 + 0.06 * max(0.0, -u.y) * max(0.0, 1.0 - abs(u.z) * 1.4)
        return Vector((co.x * taper, co.y * taper * belly, zl)) + BODY_C

    mesh = ellipsoid_mesh("PANDA_Body", BODY_R, 64, 32, shaper)
    attr = mesh.color_attributes.new("panda_mask", "FLOAT_COLOR", "POINT")
    for i, v in enumerate(mesh.vertices):
        m = body_mask(v.co)
        attr.data[i].color = (m, m, m, 1.0)
    return make_object("PANDA_Body", mesh, coll, mat, subsurf=0)


def build_head(coll, mat):
    def shaper(u, co):
        chubby = 1.0 + 0.06 * max(0.0, -u.z) * (1.0 - abs(u.y))
        return Vector((co.x * chubby, co.y, co.z))

    mesh = ellipsoid_mesh("PANDA_Head", HEAD_R, 64, 32, shaper)
    obj = make_object("PANDA_Head", mesh, coll, mat)
    obj.location = HEAD_C
    return obj


def build_arm(side, coll, mat):
    """Straight capsule along the rest arm direction with a rounded mitten paw."""
    s = 1.0 if side == "L" else -1.0
    profile = cap_profile(0.072, 0.0, -90, 0, 6)
    profile += [(0.071, 0.03), (0.068, 0.08), (0.065, 0.15), (0.062, 0.21),
                (0.059, 0.265), (0.064, 0.295), (0.073, 0.325), (0.076, 0.35)]
    profile += cap_profile(0.074, 0.355, 5, 90, 8)
    mesh = lathe_mesh(f"PANDA_Arm.{side}", profile, segments=32)
    shoulder = Vector((SHOULDER_L.x * s, SHOULDER_L.y, SHOULDER_L.z))
    direction = Vector((ARM_REST_DIR_L.x * s, ARM_REST_DIR_L.y, ARM_REST_DIR_L.z))
    rot = Vector((0, 0, 1)).rotation_difference(direction).to_matrix().to_4x4()
    mesh.transform(Matrix.Translation(shoulder) @ rot)
    obj = make_object(f"PANDA_Arm.{side}", mesh, coll, mat, subsurf=0)
    # Smooth skin weights along the arm axis.
    groups = {n: obj.vertex_groups.new(name=n) for n in
              (f"upper_arm.{side}", f"forearm.{side}", f"hand.{side}")}
    for v in mesh.vertices:
        t = (v.co - shoulder).dot(direction)
        w_fore = smoothstep(0.11, 0.19, t)
        w_hand = smoothstep(0.255, 0.30, t)
        w_upper = 1.0 - w_fore
        w_fore = w_fore - w_hand
        for name, w in ((f"upper_arm.{side}", w_upper), (f"forearm.{side}", w_fore),
                        (f"hand.{side}", w_hand)):
            if w > 1e-4:
                groups[name].add([v.index], w, "REPLACE")
    return obj


def build_leg(side, coll, mat):
    s = 1.0 if side == "L" else -1.0
    hip = Vector((HIP_L.x * s, HIP_L.y, HIP_L.z))
    profile = cap_profile(0.085, ANKLE_Z + 0.025, -90, 0, 5)
    profile += [(0.087, ANKLE_Z + 0.07), (0.088, hip.z - 0.02)]
    profile += cap_profile(0.088, hip.z - 0.02, 0, 90, 5)
    leg = lathe_mesh("tmp_leg", profile, segments=28)
    leg.transform(Matrix.Translation(Vector((hip.x, hip.y, 0.0))))

    def foot_shaper(u, co):
        z = co.z if u.z >= 0 else co.z * 0.6
        return Vector((co.x, co.y, z))

    foot = ellipsoid_mesh("tmp_foot", (0.088, 0.118, 0.06), 32, 16, foot_shaper)
    foot.transform(Matrix.Translation(Vector((hip.x, -0.035, 0.036))))
    bm = bmesh.new()
    bm.from_mesh(leg)
    bm.from_mesh(foot)
    mesh = bpy.data.meshes.new(f"PANDA_Leg.{side}")
    bm.to_mesh(mesh)
    bm.free()
    bpy.data.meshes.remove(leg)
    bpy.data.meshes.remove(foot)
    return make_object(f"PANDA_Leg.{side}", mesh, coll, mat)


def build_scarf(coll, mat):
    """Mint neckerchief: elliptical tube + knot + two tails (original design detail)."""
    bm = bmesh.new()
    seg_u, seg_v = 64, 16
    a, b, z0, tube = 0.192, 0.172, 0.655, 0.040
    grid = []
    for i in range(seg_u):
        t = math.tau * i / seg_u
        center = Vector((a * math.sin(t), -b * math.cos(t), z0 - 0.012 * math.cos(t)))
        outward = Vector((math.sin(t) / a, -math.cos(t) / b, 0)).normalized()
        ring = []
        for j in range(seg_v):
            s = math.tau * j / seg_v
            co = center + outward * (tube * math.cos(s)) + Vector((0, 0, 0.85 * tube * math.sin(s)))
            ring.append(bm.verts.new(co))
        grid.append(ring)
    for i in range(seg_u):
        for j in range(seg_v):
            bm.faces.new((grid[i][j], grid[(i + 1) % seg_u][j],
                          grid[(i + 1) % seg_u][(j + 1) % seg_v], grid[i][(j + 1) % seg_v]))
    mesh = bpy.data.meshes.new("PANDA_Scarf")
    bm.to_mesh(mesh)
    bm.free()
    scarf = make_object("PANDA_Scarf", mesh, coll, mat)
    knot = make_object("PANDA_ScarfKnot", ellipsoid_mesh("PANDA_ScarfKnot", (0.05, 0.04, 0.045), 24, 12),
                       coll, mat)
    place(knot, Vector((0.075, -0.205, 0.628)))
    tails = []
    for k, (offset, roll) in enumerate(((0.035, 14.0), (0.112, -10.0))):
        tail = make_object(f"PANDA_ScarfTail.{k}",
                           ellipsoid_mesh(f"PANDA_ScarfTail.{k}", (0.036, 0.075, 0.013), 24, 12,
                                          lambda u, co: Vector((co.x * (1.0 - 0.35 * u.y), co.y, co.z))),
                           coll, mat)
        basis = frame_from_normal(Vector((0.0, -1.0, 0.18)), roll_deg=roll)
        place(tail, Vector((offset, -0.212, 0.565)), basis)
        tails.append(tail)
    return [scarf, knot] + tails


def build_face(coll, mats):
    """Face features placed on the analytic head ellipsoid; returns {name: obj}."""
    parts = {}

    def feature(name, radii, direction, inset, mat, roll=0.0, up=Vector((0, 0, 1)),
                segments=32, rings=16, shaper=None, subsurf=2, center=HEAD_C, cradii=HEAD_R):
        p, n = ell_surface(center, cradii, direction)
        obj = make_object(name, ellipsoid_mesh(name, radii, segments, rings, shaper),
                          coll, mat, subsurf=subsurf)
        place(obj, p + n * inset, frame_from_normal(n, up, roll_deg=roll))
        parts[name] = obj
        return obj, p, n

    for side, s in (("L", 1.0), ("R", -1.0)):
        # teardrop eye patches, wider at the bottom and drooping outward
        feature(f"PANDA_EyePatch.{side}", (0.066, 0.088, 0.026), ell_dir(26 * s, 3), -0.010,
                mats["dark_face"], roll=-28.0 * s,
                shaper=lambda u, co: Vector((co.x * (1.0 - 0.22 * u.y), co.y, co.z)))
        eye, ep, en = feature(f"PANDA_Eye.{side}", (0.040, 0.043, 0.024), ell_dir(23.5 * s, 7.5),
                              0.001, mats["eye"])
        basis = frame_from_normal(en)
        up_t, out_t = basis.col[1], basis.col[0] * s
        center = eye.matrix_world.translation
        for k, (off_up, off_out, r) in enumerate(((0.015, 0.012, 0.0115), (-0.013, -0.011, 0.0055))):
            hl = make_object(f"PANDA_EyeHighlight.{side}.{k}",
                             ellipsoid_mesh(f"PANDA_EyeHighlight.{side}.{k}", (r, r, r * 0.6), 16, 8),
                             coll, mats["highlight"], subsurf=1)
            place(hl, center + en * 0.019 + up_t * off_up + out_t * off_out, basis)
            parts[hl.name] = hl
        feature(f"PANDA_Cheek.{side}", (0.047, 0.032, 0.012), ell_dir(49 * s, -13), -0.004,
                mats["blush"])
        # ears: thick discs on the top sides of the head
        p, n = ell_surface(HEAD_C, HEAD_R, ell_dir(52 * s, 50))
        facing = Vector((0.40 * s, -0.86, 0.30)).normalized()
        ear = make_object(f"PANDA_Ear.{side}", ellipsoid_mesh(f"PANDA_Ear.{side}", (0.088, 0.083, 0.042)),
                          coll, mats["dark_fur"])
        ear_center = p + n * 0.045
        place(ear, ear_center, frame_from_normal(facing, roll_deg=-14.0 * s))
        inner = make_object(f"PANDA_EarInner.{side}",
                            ellipsoid_mesh(f"PANDA_EarInner.{side}", (0.052, 0.050, 0.016)),
                            coll, mats["ear_inner"])
        place(inner, ear_center + facing * 0.030 - n * 0.006, frame_from_normal(facing, roll_deg=-14.0 * s))
        parts[ear.name] = ear
        parts[inner.name] = inner
        parts[f"_ear_base.{side}"] = (p, n)

    # muzzle: axis-aligned soft bump on the lower face
    mp, _ = ell_surface(HEAD_C, HEAD_R, ell_dir(0, -16))
    muzzle_c, muzzle_r = mp + Vector((0.0, 0.028, 0.0)), Vector((0.106, 0.068, 0.076))
    muzzle = make_object("PANDA_Muzzle", ellipsoid_mesh("PANDA_Muzzle", muzzle_r, 40, 20),
                         coll, mats["muzzle"])
    place(muzzle, muzzle_c)
    parts["PANDA_Muzzle"] = muzzle
    feature("PANDA_Nose", (0.035, 0.024, 0.022), Vector((0.0, -1.0, 0.55)), -0.004,
            mats["nose"], up=Vector((0, 0, 1)), center=muzzle_c, cradii=muzzle_r)

    # smile curve projected on the muzzle
    def on_muzzle(x, z, lift=0.0025):
        y2 = 1.0 - (x / muzzle_r.x) ** 2 - (z / muzzle_r.z) ** 2
        y = -muzzle_r.y * math.sqrt(max(y2, 0.0))
        p = muzzle_c + Vector((x, y, z))
        n = Vector((x / muzzle_r.x ** 2, y / muzzle_r.y ** 2, z / muzzle_r.z ** 2)).normalized()
        return p + n * lift

    curve = bpy.data.curves.new("PANDA_Smile", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.0042
    curve.bevel_resolution = 3
    curve.use_fill_caps = True
    pts = [on_muzzle(-0.040 + 0.08 * i / 16, -0.018 + 0.019 * ((-0.040 + 0.08 * i / 16) / 0.040) ** 2)
           for i in range(17)]
    spline = curve.splines.new("POLY")
    spline.points.add(len(pts) - 1)
    for sp, co in zip(spline.points, pts):
        sp.co = (*co, 1.0)
    philtrum = curve.splines.new("POLY")
    phil_pts = [on_muzzle(0.0, 0.010 - 0.028 * i / 4) for i in range(5)]
    philtrum.points.add(len(phil_pts) - 1)
    for sp, co in zip(philtrum.points, phil_pts):
        sp.co = (*co, 1.0)
    smile = bpy.data.objects.new("PANDA_Smile", curve)
    coll.objects.link(smile)
    curve.materials.append(mats["nose"])
    parts["PANDA_Smile"] = smile

    # open mouth (scaled from ~0 by the 'mouth' bone)
    mouth_p = on_muzzle(0.0, -0.030, lift=-0.002)
    mouth_n = (mouth_p - muzzle_c).normalized()
    mouth = make_object("PANDA_MouthOpen", ellipsoid_mesh("PANDA_MouthOpen", (0.026, 0.020, 0.010), 24, 12,
                        lambda u, co: Vector((co.x, co.y if u.y < 0 else co.y * 0.35, co.z))),
                        coll, mats["mouth"])
    place(mouth, mouth_p, frame_from_normal(mouth_n))
    tongue = make_object("PANDA_Tongue", ellipsoid_mesh("PANDA_Tongue", (0.015, 0.009, 0.006), 16, 8),
                         coll, mats["tongue"])
    place(tongue, mouth_p + mouth_n * 0.006 - Vector((0, 0, 0.009)), frame_from_normal(mouth_n))
    parts["PANDA_MouthOpen"] = mouth
    parts["PANDA_Tongue"] = tongue
    parts["_mouth_center"] = mouth_p
    return parts


# ============================================================== rig
def build_rig(coll, face):
    arm_data = bpy.data.armatures.new("Panda_Rig")
    arm_obj = bpy.data.objects.new("Panda_Rig", arm_data)
    coll.objects.link(arm_obj)
    arm_data.display_type = "STICK"
    arm_obj.show_in_front = True
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def bone(name, head, tail, parent=None, connect=False, roll_to=None, deform=False):
        b = eb.new(name)
        b.head, b.tail = Vector(head), Vector(tail)
        if roll_to is not None:
            b.align_roll(Vector(roll_to))
        if parent:
            b.parent = eb[parent]
            b.use_connect = connect
        b.use_deform = deform
        return b

    bone("root", (0, 0, 0), (0, 0, 0.12), roll_to=(0, -1, 0))
    bone("hips", (0, 0, 0.12), (0, 0, 0.34), "root", roll_to=(0, -1, 0), deform=True)
    bone("chest", (0, 0, 0.34), (0, 0, 0.62), "hips", connect=True, roll_to=(0, -1, 0), deform=True)
    bone("head", (0, 0, 0.62), (0, 0, 0.98), "chest", connect=True, roll_to=(0, -1, 0))
    bone("tail", (0, 0.20, 0.22), (0, 0.28, 0.22), "hips", roll_to=(0, 0, 1))
    for side, s in (("L", 1.0), ("R", -1.0)):
        sh = Vector((SHOULDER_L.x * s, SHOULDER_L.y, SHOULDER_L.z))
        d = Vector((ARM_REST_DIR_L.x * s, ARM_REST_DIR_L.y, ARM_REST_DIR_L.z))
        el, wr = sh + d * UPPER_LEN, sh + d * (UPPER_LEN + FORE_LEN)
        tip = sh + d * (UPPER_LEN + FORE_LEN + HAND_LEN)
        bone(f"upper_arm.{side}", sh, el, "chest", roll_to=(0, -1, 0), deform=True)
        bone(f"forearm.{side}", el, wr, f"upper_arm.{side}", connect=True, roll_to=(0, -1, 0), deform=True)
        bone(f"hand.{side}", wr, tip, f"forearm.{side}", connect=True, roll_to=(0, -1, 0), deform=True)
        hip = Vector((HIP_L.x * s, HIP_L.y, HIP_L.z))
        bone(f"thigh.{side}", hip, (hip.x, hip.y, ANKLE_Z), "root", roll_to=(0, -1, 0))
        base, n = face[f"_ear_base.{side}"]
        bone(f"ear.{side}", base, base + n * 0.10, "head", roll_to=(0, -1, 0))
        eye_c = face[f"PANDA_Eye.{side}"].matrix_world.translation
        bone(f"eye.{side}", eye_c, eye_c + Vector((0, -0.005, 0)), "head", roll_to=(0, 0, 1))
    mc = face["_mouth_center"]
    bone("mouth", mc, mc + Vector((0, -0.005, 0)), "head", roll_to=(0, 0, 1))
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return arm_obj


def parent_to_bone(obj, arm_obj, bone_name):
    basis = obj.matrix_world.copy()
    b = arm_obj.data.bones[bone_name]
    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = (arm_obj.matrix_world @ b.matrix_local
                                 @ Matrix.Translation((0.0, b.length, 0.0))).inverted()
    obj.matrix_basis = basis


def skin_to_rig(obj, arm_obj):
    obj.parent = arm_obj
    obj.parent_type = "OBJECT"
    obj.matrix_parent_inverse = arm_obj.matrix_world.inverted()
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm_obj
    add_subsurf(obj, 2)


def body_weights(body):
    hips = body.vertex_groups.new(name="hips")
    chest = body.vertex_groups.new(name="chest")
    for v in body.data.vertices:
        w = smoothstep(0.26, 0.44, v.co.z)
        hips.add([v.index], 1.0 - w, "REPLACE")
        chest.add([v.index], w, "REPLACE")


# ============================================================== character assembly
def build_panda(root_coll):
    geo = new_collection("CH_Panda_Geo", root_coll)
    face_coll = new_collection("CH_Panda_Face", root_coll)
    rig_coll = new_collection("CH_Panda_Rig", root_coll)
    mats = {
        "body": masked_fur_material("MAT_Panda_Fur_Body", "panda_mask"),
        "cream": principled("MAT_Panda_Fur_Cream", CREAM, roughness=0.62, subsurface=0.06, sheen=0.45),
        "dark_fur": principled("MAT_Panda_Fur_Dark", CHARCOAL, roughness=0.6, sheen=0.22),
        "dark_face": principled("MAT_Panda_EyePatch", (0.045, 0.045, 0.06), roughness=0.55, sheen=0.2),
        "ear_inner": principled("MAT_Panda_EarInner", (0.16, 0.12, 0.16), roughness=0.6, sheen=0.2),
        "muzzle": principled("MAT_Panda_Muzzle", (0.96, 0.93, 0.88), roughness=0.6, subsurface=0.06, sheen=0.4),
        "eye": principled("MAT_Panda_Eye", (0.012, 0.012, 0.02), roughness=0.12, coat=1.0, specular=0.7),
        "highlight": principled("MAT_Panda_EyeHighlight", (1, 1, 1), roughness=0.3,
                                emission=(1.0, 1.0, 1.0), emission_strength=2.5),
        "nose": principled("MAT_Panda_Nose", (0.05, 0.045, 0.06), roughness=0.25, coat=0.6),
        "blush": principled("MAT_Panda_Blush", BLUSH, roughness=0.65, subsurface=0.1),
        "pad": principled("MAT_Panda_PawPad", PAD_PINK, roughness=0.55, subsurface=0.1),
        "mouth": principled("MAT_Panda_MouthInside", (0.32, 0.05, 0.09), roughness=0.5),
        "tongue": principled("MAT_Panda_Tongue", (0.95, 0.42, 0.50), roughness=0.45, subsurface=0.1),
        "scarf": principled("MAT_Panda_Scarf_Mint", MINT, roughness=0.75, sheen=0.6),
    }
    for key in ("cream", "dark_fur"):
        add_fur_bump(mats[key])
    tree = mats["scarf"].node_tree
    wave = tree.nodes.new("ShaderNodeTexWave")
    set_input(wave, "Scale", 60.0)
    set_input(wave, "Distortion", 2.0)
    bump = tree.nodes.new("ShaderNodeBump")
    set_input(bump, "Strength", 0.25)
    set_input(bump, "Distance", 0.003)
    tree.links.new(wave.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], tree.nodes["Principled BSDF"].inputs["Normal"])

    body = build_body(geo, mats["body"])
    head = build_head(geo, mats["cream"])
    arms = {s: build_arm(s, geo, mats["dark_fur"]) for s in ("L", "R")}
    legs = {s: build_leg(s, geo, mats["dark_fur"]) for s in ("L", "R")}
    tail = make_object("PANDA_Tail", ellipsoid_mesh("PANDA_Tail", (0.062, 0.055, 0.06), 24, 12),
                       geo, mats["cream"])
    place(tail, Vector((0.0, 0.205, 0.215)))
    scarf_parts = build_scarf(geo, mats["scarf"])
    face = build_face(face_coll, mats)

    # paw pads on the palm side (palm faces forward in the rest pose)
    pads = {}
    for side, s in (("L", 1.0), ("R", -1.0)):
        d = Vector((ARM_REST_DIR_L.x * s, ARM_REST_DIR_L.y, ARM_REST_DIR_L.z))
        paw_c = Vector((SHOULDER_L.x * s, SHOULDER_L.y, SHOULDER_L.z)) + d * (UPPER_LEN + FORE_LEN + PAW_CENTER_ON_HAND)
        palm = Vector((0, -1, 0)) - d * Vector((0, -1, 0)).dot(d)
        palm.normalize()
        pad = make_object(f"PANDA_PawPad.{side}", ellipsoid_mesh(f"PANDA_PawPad.{side}", (0.036, 0.040, 0.012), 24, 12),
                          geo, mats["pad"])
        place(pad, paw_c + palm * (PAW_RADIUS - 0.004), frame_from_normal(palm, up=d))
        pads[side] = pad

    arm_obj = build_rig(rig_coll, face)
    # skinning and rigid parenting
    body_weights(body)
    skin_to_rig(body, arm_obj)
    for side in ("L", "R"):
        skin_to_rig(arms[side], arm_obj)
        parent_to_bone(legs[side], arm_obj, f"thigh.{side}")
        parent_to_bone(pads[side], arm_obj, f"hand.{side}")
    parent_to_bone(head, arm_obj, "head")
    parent_to_bone(tail, arm_obj, "tail")
    for part in scarf_parts:
        parent_to_bone(part, arm_obj, "chest")
    for name, obj in face.items():
        if name.startswith("_"):
            continue
        if name.startswith("PANDA_Ear"):
            bone_name = "ear." + name[-1]
        elif name.startswith(("PANDA_Eye.", "PANDA_EyeHighlight.")):
            bone_name = "eye." + name.split(".")[1]
        elif name in ("PANDA_MouthOpen", "PANDA_Tongue"):
            bone_name = "mouth"
        else:
            bone_name = "head"
        parent_to_bone(obj, arm_obj, bone_name)
    return arm_obj, mats


# ============================================================== animation helpers
LAST_Q = {}


def fcurves_of(idblock):
    ad = idblock.animation_data
    if ad is None or ad.action is None:
        return []
    action = ad.action
    legacy = getattr(action, "fcurves", None)
    if legacy is not None and len(legacy):
        return list(legacy)
    curves = []
    slot = getattr(ad, "action_slot", None)
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            bag = strip.channelbag(slot) if slot is not None else None
            if bag is not None:
                curves.extend(bag.fcurves)
    return curves


def rest_quat(arm_obj, name):
    return arm_obj.data.bones[name].matrix_local.to_quaternion()


def world_euler(deg_xyz):
    return Euler([math.radians(a) for a in deg_xyz], "XYZ").to_quaternion()


def key_quat(arm_obj, name, frame, q):
    prev = LAST_Q.get(name)
    q = q.normalized()
    if prev is not None and prev.dot(q) < 0.0:
        q.negate()
    LAST_Q[name] = q.copy()
    pb = arm_obj.pose.bones[name]
    pb.rotation_quaternion = q
    pb.keyframe_insert("rotation_quaternion", frame=frame, group=name)


def key_world_rot(arm_obj, name, frame, deg_xyz):
    """Rotation given in world axes, relative to the parent's rest frame."""
    B = rest_quat(arm_obj, name)
    key_quat(arm_obj, name, frame, B.inverted() @ world_euler(deg_xyz) @ B)


def key_world_loc(arm_obj, name, frame, vec):
    B = rest_quat(arm_obj, name)
    pb = arm_obj.pose.bones[name]
    pb.location = B.inverted() @ Vector(vec)
    pb.keyframe_insert("location", frame=frame, group=name)


def key_scale(arm_obj, name, frame, scale):
    pb = arm_obj.pose.bones[name]
    pb.scale = scale
    pb.keyframe_insert("scale", frame=frame, group=name)


def chain_quats(arm_obj, names, dirs_rel):
    """Minimal-rotation FK chain: each bone aims at a direction expressed in the
    chain parent's rest frame; children inherit without added twist."""
    acc = Quaternion()
    out = []
    for name, d in zip(names, dirs_rel):
        bone = arm_obj.data.bones[name]
        B = bone.matrix_local.to_quaternion()
        rest_dir = (bone.tail_local - bone.head_local).normalized()
        carried = acc @ rest_dir
        total = carried.rotation_difference(Vector(d).normalized()) @ acc
        out.append(B.inverted() @ acc.inverted() @ total @ B)
        acc = total
    return out


def mirror(v):
    return Vector((-v[0], v[1], v[2]))


ARM_POSES = {  # left-arm directions (upper, fore, hand) in the chest rest frame
    "idle": ((0.74, -0.20, -0.64), (0.70, -0.30, -0.65), (0.64, -0.34, -0.69)),
    "idle_b": ((0.77, -0.14, -0.62), (0.72, -0.24, -0.65), (0.66, -0.28, -0.70)),
    "curious": ((0.70, -0.38, -0.60), (0.52, -0.62, -0.58), (0.40, -0.72, -0.56)),
    "anticip": ((0.62, -0.42, -0.30), (0.05, -0.75, 0.40), (-0.05, -0.55, 0.83)),
    "reach": ((0.40, -0.70, -0.50), (0.10, -0.88, -0.40), (0.00, -0.70, 0.40)),
    "follow": ((0.28, -0.84, -0.42), (0.12, -0.92, -0.30), (0.05, -0.65, 0.55)),
    "happy_low": ((0.74, -0.36, -0.48), (0.50, -0.78, 0.10), (0.36, -0.80, 0.40)),
    "crouch": ((0.80, 0.05, -0.55), (0.62, -0.05, -0.75), (0.55, -0.10, -0.80)),
    "cheer": ((0.74, -0.16, 0.65), (0.42, -0.26, 0.87), (0.28, -0.30, 0.91)),
    "cheer_wide": ((0.86, -0.14, 0.48), (0.62, -0.22, 0.75), (0.48, -0.26, 0.84)),
    "wave_up": ((0.93, -0.18, 0.30), (0.52, -0.26, 0.81), (0.42, -0.30, 0.86)),
    "wave_out": ((0.93, -0.18, 0.30), (0.86, -0.26, 0.44), (0.90, -0.28, 0.33)),
    "wave_in": ((0.93, -0.18, 0.30), (0.40, -0.26, 0.88), (0.30, -0.28, 0.91)),
    "hip": ((0.82, 0.10, -0.56), (0.40, 0.10, -0.91), (0.15, 0.05, -0.99)),
}


def key_arm(arm_obj, side, frame, pose):
    """`pose` is a named left-arm pose (mirrored for R) or explicit per-side dirs."""
    dirs = [Vector(d) for d in (ARM_POSES[pose] if isinstance(pose, str) else pose)]
    if side == "R" and isinstance(pose, str):
        dirs = [mirror(d) for d in dirs]
    names = [f"upper_arm.{side}", f"forearm.{side}", f"hand.{side}"]
    for name, q in zip(names, chain_quats(arm_obj, names, dirs)):
        key_quat(arm_obj, name, frame, q)


def two_bone_ik(shoulder, target, l1, l2, pole):
    axis = target - shoulder
    dist = axis.length
    reach = clamp(dist, abs(l1 - l2) + 1e-4, l1 + l2 - 1e-4)
    n = axis.normalized()
    a = (l1 * l1 - l2 * l2 + reach * reach) / (2.0 * reach)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    p = pole - n * pole.dot(n)
    p.normalize()
    elbow = shoulder + n * a + p * h
    wrist = shoulder + n * reach
    return (elbow - shoulder).normalized(), (wrist - elbow).normalized(), dist / (l1 + l2)


def set_key_handles(idblock, data_path_contains, frames, handle="VECTOR"):
    for fc in fcurves_of(idblock):
        if data_path_contains not in fc.data_path:
            continue
        for kp in fc.keyframe_points:
            if int(round(kp.co.x)) in frames:
                kp.handle_left_type = handle
                kp.handle_right_type = handle
        fc.update()


# ============================================================== ball motion
def ball_positions(rest):
    """Per-frame ball centres (frames 1..360) except the push interval, which
    is filled after the IK pass."""
    start = rest + Vector((-6.3, -1.25, 0.0))
    pos = {}
    f0, f1 = BALL_ROLL_IN
    for f in range(FRAME_START, FRAME_END + 1):
        if f <= f0:
            pos[f] = start.copy()
        elif f <= f1:
            u = (f - f0) / (f1 - f0)
            s = 1.0 - (1.0 - u) ** 2          # constant deceleration to rest
            pos[f] = start.lerp(rest, s)
        elif f <= PUSH_CONTACT:
            pos[f] = rest.copy()
    return pos


def push_offset(f):
    u = (f - PUSH_CONTACT) / (PUSH_RELEASE - PUSH_CONTACT)
    return PUSH_DISTANCE * u * u


# ============================================================== character animation
def animate_panda(arm_obj, ball_rest, report):
    A = arm_obj

    # ---- root: hops (shot 3) and yaw toward camera 3 during the first hop
    for f, z in ((1, 0.0), (222, 0.0), (228, 0.0), (229, 0.0), (234, 0.20), (240, 0.0),
                 (246, 0.0), (250, 0.0), (256, 0.15), (262, 0.0), (360, 0.0)):
        key_world_loc(A, "root", f, (0.0, 0.0, z))
    for f, yaw in ((1, 0.0), (229, 0.0), (238, -15.0), (360, -15.0)):
        key_world_rot(A, "root", f, (0.0, 0.0, yaw))
    set_key_handles(A, 'pose.bones["root"].location', {229, 240, 250, 262})

    # ---- hips: idle sway, crouch/squash-stretch
    hips_rot = [(1, (0, 0, 1.5)), (48, (0, 0, -1.5)), (96, (0, 0, 1.0)), (126, (0, 0, 0)),
                (140, (-3, 0, 0)), (148, (2, 0, 0)), (153, (4, 0, 0)), (166, (2, 0, 0)),
                (182, (0, 0, 0)), (200, (0, 1.5, 0)), (216, (0, -1.0, 0)), (228, (4, 0, 0)),
                (232, (-3, 0, 0)), (240, (3, 0, 0)), (251, (-3, 0, 0)), (262, (3, 0, 0)),
                (270, (0, 0, 0))]
    for k in range(6):          # gentle side sway while waving
        f = 282 + k * 12
        hips_rot.append((f, (0, 2.5 if k % 2 == 0 else -2.5, 0)))
    hips_rot.append((360, (0, 0, 0)))
    for f, r in hips_rot:
        key_world_rot(A, "hips", f, r)
    squash = [(1, (1, 1, 1)), (126, (1, 1, 1)), (136, (1.03, 0.95, 1.03)), (144, (1, 1, 1)),
              (166, (1, 1, 1)), (222, (1, 1, 1)), (227, (1.07, 0.88, 1.07)), (229, (0.95, 1.10, 0.95)),
              (234, (1.0, 1.02, 1.0)), (240, (1.08, 0.88, 1.08)), (244, (0.98, 1.03, 0.98)),
              (246, (1.0, 1.0, 1.0)), (248, (1.06, 0.90, 1.06)), (251, (0.96, 1.08, 0.96)),
              (256, (1, 1.01, 1)), (262, (1.07, 0.9, 1.07)), (266, (0.99, 1.02, 0.99)),
              (270, (1, 1, 1)), (360, (1, 1, 1))]
    for f, s in squash:
        key_scale(A, "hips", f, s)

    # ---- chest: breathing scale + lean
    for f in range(1, 361, 18):
        b = 1.0 + 0.012 * math.sin(math.tau * (f - 1) / 72.0)
        key_scale(A, "chest", f, (b, 1.0, b))
    chest_rot = [(1, (0, 0, 0)), (60, (2, 0, -2)), (96, (6, 0, 0)), (110, (8, 1, 0)),
                 (126, (6, 0, 0)), (138, (-7, 0, 0)), (144, (5, 0, 0)), (148, (10, 0, 0)),
                 (151, (13, 0, 0)), (153, (16, 0, 0)), (160, (14, 0, 0)), (170, (5, 0, 0)),
                 (182, (0, 0, 0)), (196, (-3, 0, 0)), (216, (-2, 0, 0)), (226, (6, 0, 0)),
                 (231, (-6, 0, 0)), (240, (5, 0, 0)), (246, (-2, 0, 0)), (248, (5, 0, 0)),
                 (252, (-5, 0, 0)), (262, (5, 0, 0)), (270, (-2, 0, 0)), (280, (0, -3, 0)),
                 (360, (0, -3, 0))]
    for f, r in chest_rot:
        key_world_rot(A, "chest", f, r)

    # ---- head: look around, track the ball, look at camera, tilt while waving
    head_rot = [(1, (-2, 0, 10)), (22, (-3, 3, 16)), (40, (0, 0, 6))]
    head_pos = HEAD_C.copy()
    pos = ball_positions(ball_rest)
    for f in range(46, 100, 6):          # follow the ball with ~4 frame lag
        target = pos[max(f - 4, 1)]
        d = target - head_pos
        yaw = math.degrees(math.atan2(d.x, -d.y))
        pitch = math.degrees(math.atan2(-(d.z), math.hypot(d.x, d.y)))
        head_rot.append((f, (clamp(pitch * 0.75, -5, 30), 0, clamp(yaw * 0.85, -55, 55))))
    head_rot += [(108, (24, 6, 0)), (118, (22, -10, 0)), (128, (20, -10, 0)),
                 (138, (12, 0, 0)), (148, (8, 0, 0)), (154, (6, 0, 0)), (166, (2, 0, 0)),
                 (180, (0, 4, 0)), (196, (-4, 8, 0)), (208, (-6, 6, -6)), (216, (-6, 0, -12)),
                 (222, (2, 0, -10)), (229, (-8, 0, -6)), (240, (4, 0, -2)), (250, (-6, 0, 0)),
                 (260, (4, 0, 0)), (270, (-3, 5, 0))]
    for k in range(6):
        f = 286 + k * 12
        head_rot.append((f, (-3, 9 if k % 2 == 0 else 3, 0)))
    head_rot.append((360, (-3, 7, 0)))
    for f, r in head_rot:
        key_world_rot(A, "head", f, r)

    # ---- ears (perk when noticing, flop on hops), tail wag
    for side, s in (("L", 1.0), ("R", -1.0)):
        ear = [(1, (0, 0, 0)), (44, (0, 0, 0)), (48, (-14, -10 * s, 0)), (52, (6, 6 * s, 0)),
               (58, (0, 0, 0)), (114, (0, 8 * s, 0)), (122, (0, -6 * s, 0)), (130, (0, 0, 0)),
               (229, (0, 0, 0)), (234, (12, 14 * s, 0)), (240, (-10, -10 * s, 0)),
               (246, (4, 4 * s, 0)), (256, (10, 12 * s, 0)), (262, (-8, -8 * s, 0)),
               (270, (0, 0, 0)), (360, (0, 0, 0))]
        for f, r in ear:
            key_world_rot(A, f"ear.{side}", f, r)
    for f, r in ((1, (0, 0, 0)), (186, (0, 0, 0)), (192, (0, 0, 18)), (198, (0, 0, -18)),
                 (204, (0, 0, 14)), (210, (0, 0, 0)), (270, (0, 0, 0)), (278, (0, 0, 16)),
                 (286, (0, 0, -16)), (294, (0, 0, 12)), (302, (0, 0, 0)), (360, (0, 0, 0))):
        key_world_rot(A, "tail", f, r)

    # ---- legs: dangle during hops
    for side in ("L", "R"):
        for f, r in ((1, (0, 0, 0)), (229, (0, 0, 0)), (233, (14, 0, 0)), (238, (-4, 0, 0)),
                     (240, (0, 0, 0)), (250, (0, 0, 0)), (255, (12, 0, 0)), (261, (-3, 0, 0)),
                     (262, (0, 0, 0)), (360, (0, 0, 0))):
            key_world_rot(A, f"thigh.{side}", f, r)

    # ---- eyes (blink / squint) and mouth
    blinks = [30, 132, 190, 272, 334]
    eye_keys = {1: 1.0}
    for b in blinks:
        eye_keys.update({b - 2: 1.0, b: 0.08, b + 1: 0.08, b + 4: 1.0})
    eye_keys.update({46: 1.0, 49: 1.12, 56: 1.0, 226: 1.0, 230: 0.62, 262: 0.62, 268: 1.0})
    for side in ("L", "R"):
        for f in sorted(eye_keys):
            v = eye_keys[f]
            key_scale(A, f"eye.{side}", f, (1.0, 1.0, v) if v <= 1.0 else (1.05, 1.0, v))
    for f, m in ((1, 0.02), (46, 0.02), (50, 0.55), (60, 0.02), (184, 0.02), (192, 0.6),
                 (206, 0.35), (217, 0.5), (222, 1.0), (266, 1.0), (276, 0.75), (360, 0.8)):
        key_scale(A, "mouth", f, (m, m, m))

    # ---- arms: authored FK poses (the push contact frames are solved later)
    left = [(1, "idle"), (40, "idle_b"), (80, "idle"), (110, "curious"), (124, "curious"),
            (138, "anticip"), (143, "reach")]
    left_after = [(160, "follow"), (170, "happy_low"), (182, "idle"), (196, "happy_low"),
                  (208, "idle_b"), (221, "idle"), (226, "crouch"), (233, "cheer"), (241, "cheer_wide"),
                  (248, "cheer"), (256, "cheer_wide"), (264, "cheer"),
                  (274, "idle_b"), (284, "hip"), (360, "hip")]
    right = [(1, "idle"), (40, "idle_b"), (80, "idle"), (110, "curious"), (124, "curious"),
             (138, "anticip"), (143, "reach")]
    right_after = [(160, "follow"), (170, "happy_low"), (182, "idle"), (196, "happy_low"),
                   (208, "idle_b"), (221, "idle"), (226, "crouch"), (233, "cheer"), (241, "cheer_wide"),
                   (248, "cheer"), (256, "cheer_wide"), (264, "cheer"),
                   (276, "wave_up"), (284, "wave_up")]
    wave_frames = list(range(290, 355, 8))
    for k, f in enumerate(wave_frames):
        right_after.append((f, "wave_out" if k % 2 == 0 else "wave_in"))
    right_after.append((360, "wave_up"))
    for f, pose in left:
        key_arm(A, "L", f, pose)
    for f, pose in right:
        key_arm(A, "R", f, pose)

    # ---- push: solve both arms against the ball for frames 148..154
    scene = bpy.context.scene
    l1, l2 = UPPER_LEN, FORE_LEN
    hand_rel = Vector((0.0, -0.78, 0.62)).normalized()
    contacts = {"L": Vector((0.56, 0.62, 0.55)).normalized(), "R": Vector((-0.56, 0.62, 0.55)).normalized()}

    def solve_frame(f, ball_center):
        scene.frame_set(f)
        chest_pb = A.pose.bones["chest"]
        C = chest_pb.matrix.to_quaternion() @ rest_quat(A, "chest").inverted()
        result = {}
        for side, s in (("L", 1.0), ("R", -1.0)):
            shoulder = A.pose.bones[f"upper_arm.{side}"].head.copy()
            h_rel = Vector((hand_rel.x * s, hand_rel.y, hand_rel.z))
            h_arm = C @ h_rel
            paw_target = ball_center + contacts[side] * (BALL_RADIUS + PAW_RADIUS - 0.004)
            wrist_target = paw_target - h_arm * PAW_CENTER_ON_HAND
            # elbows out and slightly forward/up: keeps the inner forearm off the
            # round belly at contact (review A7; was (1, 0.10, -0.12) -> 2.2 cm overlap)
            pole = Vector((1.0 * s, -0.15, 0.05))
            u, fo, ext = two_bone_ik(shoulder, wrist_target, l1, l2, pole)
            inv = C.inverted()
            result[side] = ((inv @ u), (inv @ fo), h_rel, ext)
        return result

    # find the resting ball position that gives ~88% arm extension at contact
    lo, hi = -1.2, -0.35
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        sol = solve_frame(PUSH_CONTACT, Vector((0.0, mid, BALL_RADIUS)))
        ext = max(sol["L"][3], sol["R"][3])
        if ext > 0.88:
            lo = mid
        else:
            hi = mid
    solved_rest_y = 0.5 * (lo + hi)
    report["ball_rest_y_from_ik"] = solved_rest_y
    return left_after, right_after, solve_frame, solved_rest_y


def finish_push_and_arms(arm_obj, left_after, right_after, solve_frame, ball_rest, pos, report):
    A = arm_obj
    ik_log = []
    for f in range(PUSH_CONTACT, PUSH_RELEASE + 1):
        center = ball_rest + Vector((0.0, -push_offset(f), 0.0))
        pos[f] = center
        sol = solve_frame(f, center)
        for side in ("L", "R"):
            u, fo, h, ext = sol[side]
            key_arm(A, side, f, (u, fo, h))
            ik_log.append({"frame": f, "side": side, "extension": round(ext, 4)})
    report["push_ik"] = ik_log
    for f, pose in left_after:
        key_arm(A, "L", f, pose)
    for f, pose in right_after:
        key_arm(A, "R", f, pose)


def finish_ball_path(pos, ball_rest):
    v0 = PUSH_DISTANCE * 2.0 / (PUSH_RELEASE - PUSH_CONTACT) * FPS   # m/s at release
    release = pos[PUSH_RELEASE]
    t_stop = v0 / BALL_DECEL
    for f in range(PUSH_RELEASE + 1, FRAME_END + 1):
        t = min((f - PUSH_RELEASE) / FPS, t_stop)
        s = v0 * t - 0.5 * BALL_DECEL * t * t
        pos[f] = release + Vector((0.0, -s, 0.0))
    return v0


def animate_ball(ball, pos):
    ball.rotation_mode = "QUATERNION"
    q = Quaternion()
    prev = None
    up = Vector((0, 0, 1))
    for f in range(FRAME_START, FRAME_END + 1):
        p = pos[f]
        if prev is not None:
            step = p - prev
            dist = step.length
            if dist > 1e-7:
                axis = up.cross(step.normalized())
                q = Quaternion(axis, dist / BALL_RADIUS) @ q
                q.normalize()
        prev = p
        ball.location = p
        ball.rotation_quaternion = q
        ball.keyframe_insert("location", frame=f)
        ball.keyframe_insert("rotation_quaternion", frame=f)
    for fc in fcurves_of(ball):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


# ============================================================== environment
def zone_distance(x, y):
    """Distance to the flat action area (panda, ball path, camera spots)."""
    def seg(px, py, ax, ay, bx, by):
        abx, aby = bx - ax, by - ay
        t = clamp(((px - ax) * abx + (py - ay) * aby) / (abx * abx + aby * aby), 0.0, 1.0)
        return math.hypot(px - ax - abx * t, py - ay - aby * t)

    d = min(
        math.hypot(x, y) - 2.2,
        seg(x, y, -7.5, -1.9, 0.0, -0.45) - 1.0,
        seg(x, y, 0.0, -0.5, 0.0, -4.2) - 1.0,
        math.hypot(x + 3.3, y + 6.3) - 1.5,
        math.hypot(x - 2.3, y + 1.8) - 1.2,
        math.hypot(x + 0.8, y + 2.7) - 1.2,
    )
    return max(d, 0.0)


def ground_height(x, y):
    w = smoothstep(0.5, 9.0, zone_distance(x, y))
    n1 = noise.noise(Vector((x * 0.045, y * 0.045, 0.37)))
    n2 = noise.noise(Vector((x * 0.11 + 5.2, y * 0.11 - 1.3, 1.91)))
    far = smoothstep(18.0, 60.0, math.hypot(x, y))
    return w * (1.3 * n1 + 0.3 * n2) + far * 1.2 * (0.5 + 0.5 * n1)


def build_ground(coll, mat):
    size, n = 170.0, 241
    verts, faces = [], []
    for j in range(n):
        for i in range(n):
            x = -size / 2 + size * i / (n - 1)
            y = -size / 2 + size * j / (n - 1)
            verts.append((x, y, ground_height(x, y)))
    for j in range(n - 1):
        for i in range(n - 1):
            a = j * n + i
            faces.append((a, a + 1, a + n + 1, a + n))
    mesh = bpy.data.meshes.new("ENV_Ground")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    dens = mesh.attributes.new("grass_density", "FLOAT", "POINT")
    height = mesh.attributes.new("grass_height", "FLOAT", "POINT")
    flowers = mesh.attributes.new("flower_density", "FLOAT", "POINT")
    dvals, hvals, fvals = [], [], []
    for v in mesh.vertices:
        x, y = v.co.x, v.co.y
        r = math.hypot(x, y)
        zd = zone_distance(x, y)
        dvals.append((1.0 - 0.7 * smoothstep(10.0, 28.0, r)) * (1.0 - smoothstep(30.0, 34.0, r)))
        hvals.append(0.55 + 0.45 * smoothstep(0.3, 3.0, zd) + 0.25 * smoothstep(20.0, 45.0, r))
        patch = clamp(noise.noise(Vector((x * 0.35, y * 0.35, 4.2))) * 2.2 + 0.35, 0.0, 1.0)
        fvals.append(smoothstep(0.4, 1.6, zd) * patch * (1.0 - smoothstep(18.0, 30.0, r)))
    dens.data.foreach_set("value", dvals)
    height.data.foreach_set("value", hvals)
    flowers.data.foreach_set("value", fvals)
    return make_object("ENV_Ground", mesh, coll, mat, subsurf=0)


def grass_tuft_mesh(name, rng, blades, h_min, h_max, spread=0.045):
    """Blades scattered in a disk of radius `spread` (a tuft or a whole patch)."""
    verts, faces, tips = [], [], []
    for _ in range(blades):
        ang = rng.uniform(0, math.tau)
        rad = spread * math.sqrt(rng.random())
        bx, by = rad * math.cos(ang), rad * math.sin(ang)
        h = rng.uniform(h_min, h_max)
        lean_dir = rng.uniform(0, math.tau)
        lean = rng.uniform(0.15, 0.45)
        face_ang = rng.uniform(0, math.tau)
        wx, wy = math.cos(face_ang), math.sin(face_ang)
        width = rng.uniform(0.008, 0.013)
        base = len(verts)
        segs = 4
        for k in range(segs + 1):
            t = k / segs
            off = lean * h * t * t
            cx = bx + off * math.cos(lean_dir)
            cy = by + off * math.sin(lean_dir)
            cz = h * t * (1.0 - 0.15 * t * lean)
            w = width * (1.0 - t) + 0.0006
            verts += [(cx - wx * w, cy - wy * w, cz), (cx + wx * w, cy + wy * w, cz)]
            tips += [t, t]
        for k in range(segs):
            a = base + 2 * k
            faces.append((a, a + 1, a + 3, a + 2))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    attr = mesh.color_attributes.new("tip", "FLOAT_COLOR", "POINT")
    for i, t in enumerate(tips):
        attr.data[i].color = (t, t, t, 1.0)
    set_smooth(mesh)
    return mesh


def grass_material():
    mat = principled("MAT_Grass", (0.35, 0.68, 0.30), roughness=0.55, specular=0.35)
    tree = mat.node_tree
    nodes, links = tree.nodes, tree.links
    bsdf = nodes["Principled BSDF"]
    info = nodes.new("ShaderNodeObjectInfo")
    ramp = nodes.new("ShaderNodeValToRGB")
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = 0.0, (0.15, 0.42, 0.12, 1)
    els[1].position, els[1].color = 1.0, (0.40, 0.68, 0.20, 1)
    mid = els.new(0.55)
    mid.color = (0.25, 0.56, 0.17, 1)
    links.new(info.outputs["Random"], ramp.inputs["Fac"])
    tip = nodes.new("ShaderNodeVertexColor")
    tip.layer_name = "tip"
    grad = nodes.new("ShaderNodeMix")
    grad.data_type = "RGBA"
    rgba = [s for s in grad.inputs if s.type == "RGBA"]
    links.new(ramp.outputs["Color"], rgba[0])
    rgba[1].default_value = (0.66, 0.84, 0.34, 1.0)
    mul = nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    links.new(tip.outputs["Color"], mul.inputs[0])
    mul.inputs[1].default_value = 0.45
    links.new(mul.outputs["Value"], grad.inputs[0])
    links.new([s for s in grad.outputs if s.type == "RGBA"][0], bsdf.inputs["Base Color"])
    return mat


def build_flower(name, coll, petal_mat, center_mat, stem_mat, petals=5):
    parts = []
    stem = lathe_mesh(f"{name}_stem", [(0.0, 0.0), (0.004, 0.001), (0.0035, 0.10), (0.0, 0.102)], 8)
    stem_obj = make_object(f"{name}_Stem", stem, coll, stem_mat, subsurf=0)
    parts.append(stem_obj)
    head_z = 0.10
    center = make_object(f"{name}_Center", ellipsoid_mesh(f"{name}_Center", (0.011, 0.011, 0.007), 16, 8),
                         coll, center_mat, subsurf=1)
    center.location = (0, 0, head_z + 0.004)
    parts.append(center)
    for k in range(petals):
        a = math.tau * k / petals
        petal = make_object(f"{name}_Petal{k}",
                            ellipsoid_mesh(f"{name}_Petal{k}", (0.012, 0.020, 0.004), 12, 6),
                            coll, petal_mat, subsurf=1)
        petal.location = (0.017 * math.sin(a), 0.017 * math.cos(a), head_z + 0.002)
        petal.rotation_euler = (math.radians(12) * math.cos(a), -math.radians(12) * math.sin(a), -a)
        parts.append(petal)
    # join into one object for instancing
    bpy.context.view_layer.update()
    bm = bmesh.new()
    mats = []
    for obj in parts:
        m = obj.data.copy()
        m.transform(obj.matrix_world)
        for poly in m.polygons:
            poly.material_index = mats.index(obj.active_material) if obj.active_material in mats else len(mats)
        if obj.active_material not in mats:
            mats.append(obj.active_material)
        bm.from_mesh(m)
        bpy.data.meshes.remove(m)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for obj in parts:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(data)
    for m in mats:
        mesh.materials.append(m)
    set_smooth(mesh)
    flower = bpy.data.objects.new(name, mesh)
    coll.objects.link(flower)
    return flower


def socket(node_sockets, name, stype=None):
    for s in node_sockets:
        if s.name == name and (stype is None or s.type == stype) and getattr(s, "enabled", True):
            return s
    for s in node_sockets:
        if s.name == name and (stype is None or s.type == stype):
            return s
    raise KeyError(f"socket {name}/{stype} not in {[ (s.name, s.type) for s in node_sockets]}")


def scatter_group(name, layers):
    """Geometry Nodes: scatter instances of collections, density/scale from
    ground attributes. layers: list of dicts(collection, density, density_attr,
    scale_attr, scale_min, scale_max, seed)."""
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nodes, links = ng.nodes, ng.links
    gin = nodes.new("NodeGroupInput")
    gout = nodes.new("NodeGroupOutput")
    join = nodes.new("GeometryNodeJoinGeometry")
    links.new(gin.outputs[0], join.inputs[0])
    for layer in layers:
        dist = nodes.new("GeometryNodeDistributePointsOnFaces")
        dist.distribute_method = "RANDOM"
        links.new(gin.outputs[0], socket(dist.inputs, "Mesh"))
        attr = nodes.new("GeometryNodeInputNamedAttribute")
        attr.data_type = "FLOAT"
        socket(attr.inputs, "Name").default_value = layer["density_attr"]
        mul = nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        links.new(socket(attr.outputs, "Attribute"), mul.inputs[0])
        mul.inputs[1].default_value = layer["density"]
        links.new(mul.outputs[0], socket(dist.inputs, "Density"))
        socket(dist.inputs, "Seed").default_value = layer["seed"]
        coll_info = nodes.new("GeometryNodeCollectionInfo")
        coll_info.transform_space = "ORIGINAL"
        socket(coll_info.inputs, "Collection").default_value = layer["collection"]
        socket(coll_info.inputs, "Separate Children").default_value = True
        socket(coll_info.inputs, "Reset Children").default_value = True
        inst = nodes.new("GeometryNodeInstanceOnPoints")
        links.new(socket(dist.outputs, "Points"), socket(inst.inputs, "Points"))
        links.new(socket(coll_info.outputs, "Instances"), socket(inst.inputs, "Instance"))
        socket(inst.inputs, "Pick Instance").default_value = True
        idx = nodes.new("FunctionNodeRandomValue")
        idx.data_type = "INT"
        socket(idx.inputs, "Min", "INT").default_value = 0
        socket(idx.inputs, "Max", "INT").default_value = 99
        socket(idx.inputs, "Seed", "INT").default_value = layer["seed"] + 7
        links.new(socket(idx.outputs, "Value", "INT"), socket(inst.inputs, "Instance Index"))
        rot = nodes.new("FunctionNodeRandomValue")
        rot.data_type = "FLOAT_VECTOR"
        socket(rot.inputs, "Min", "VECTOR").default_value = (-0.08, -0.08, 0.0)
        socket(rot.inputs, "Max", "VECTOR").default_value = (0.08, 0.08, math.tau)
        socket(rot.inputs, "Seed", "INT").default_value = layer["seed"] + 3
        links.new(socket(rot.outputs, "Value", "VECTOR"), socket(inst.inputs, "Rotation"))
        sc = nodes.new("FunctionNodeRandomValue")
        sc.data_type = "FLOAT"
        socket(sc.inputs, "Min", "VALUE").default_value = layer["scale_min"]
        socket(sc.inputs, "Max", "VALUE").default_value = layer["scale_max"]
        socket(sc.inputs, "Seed", "INT").default_value = layer["seed"] + 5
        sattr = nodes.new("GeometryNodeInputNamedAttribute")
        sattr.data_type = "FLOAT"
        socket(sattr.inputs, "Name").default_value = layer["scale_attr"]
        smul = nodes.new("ShaderNodeMath")
        smul.operation = "MULTIPLY"
        links.new(socket(sc.outputs, "Value", "VALUE"), smul.inputs[0])
        links.new(socket(sattr.outputs, "Attribute"), smul.inputs[1])
        links.new(smul.outputs[0], socket(inst.inputs, "Scale"))
        links.new(socket(inst.outputs, "Instances"), join.inputs[0])
    links.new(join.outputs[0], gout.inputs[0])
    return ng


def build_tree(name, coll, loc, scale, rng, trunk_mat, leaf_mats):
    objs = []
    h = 1.6 * scale
    trunk = lathe_mesh(f"{name}_Trunk", [(0.0, -0.3), (0.16 * scale, -0.3), (0.13 * scale, 0.2 * h),
                                         (0.09 * scale, h), (0.0, h + 0.05)], 16)
    t = make_object(f"{name}_Trunk", trunk, coll, trunk_mat, subsurf=1)
    t.location = loc
    objs.append(t)
    blobs = [(0, 0, h + 0.75 * scale, 1.0), (0.55, 0.1, h + 0.45 * scale, 0.72),
             (-0.5, -0.15, h + 0.5 * scale, 0.75), (0.1, 0.45, h + 0.4 * scale, 0.7),
             (-0.05, -0.45, h + 0.35 * scale, 0.66), (0.15, 0.0, h + 1.3 * scale, 0.62)]
    mat = leaf_mats[rng.randrange(len(leaf_mats))]
    for k, (bx, by, bz, br) in enumerate(blobs):
        r = br * scale * rng.uniform(0.9, 1.1)
        blob = make_object(f"{name}_Canopy{k}", ellipsoid_mesh(f"{name}_Canopy{k}", (r, r, r * 0.9), 32, 16),
                           coll, mat, subsurf=1)
        blob.location = (loc[0] + bx * scale, loc[1] + by * scale, loc[2] + bz)
        objs.append(blob)
    return objs


def build_bamboo(name, coll, loc, rng, stalk_mat, leaf_mat, count=6):
    objs = []
    for k in range(count):
        ox, oy = rng.uniform(-0.7, 0.7), rng.uniform(-0.5, 0.5)
        h = rng.uniform(2.4, 3.8)
        r = rng.uniform(0.045, 0.06)
        profile = [(0.0, 0.0)]
        nodes_n = int(h / 0.42)
        for i in range(nodes_n + 1):
            z = h * i / nodes_n
            profile += [(r * 1.18, z + 0.004), (r, z + 0.03), (r, z + h / nodes_n - 0.03)]
        profile = [p for p in profile if p[1] <= h] + [(0.0, h + 0.01)]
        clean = []
        for p in profile:
            if not clean or p[1] > clean[-1][1] + 1e-4:
                clean.append(p)
        stalk = make_object(f"{name}_Stalk{k}", lathe_mesh(f"{name}_Stalk{k}", clean, 12), coll, stalk_mat,
                            subsurf=0)
        stalk.location = (loc[0] + ox, loc[1] + oy, loc[2] - 0.05)
        stalk.rotation_euler = (rng.uniform(-0.05, 0.05), rng.uniform(-0.05, 0.05), 0)
        objs.append(stalk)
        for j in range(rng.randint(5, 8)):
            z = h * rng.uniform(0.55, 1.0)
            ang = rng.uniform(0, math.tau)
            leaf = make_object(f"{name}_Leaf{k}_{j}",
                               ellipsoid_mesh(f"{name}_Leaf{k}_{j}", (0.035, 0.20, 0.006), 12, 8,
                                              lambda u, co: Vector((co.x * (1 - abs(u.y) ** 2), co.y, co.z))),
                               coll, leaf_mat, subsurf=1)
            leaf.location = (stalk.location.x + 0.17 * math.cos(ang), stalk.location.y + 0.17 * math.sin(ang),
                             stalk.location.z + z)
            leaf.rotation_euler = (rng.uniform(0.3, 0.6), 0, ang - math.pi / 2)
            objs.append(leaf)
    return objs


def build_environment(root_coll, report):
    rng = random.Random(SEED)
    env = new_collection("ENV_Meadow", root_coll)
    sources = new_collection("ENV_ScatterSources", root_coll)
    grass_coll = new_collection("SRC_Grass", sources)
    flower_coll = new_collection("SRC_Flowers", sources)

    ground_mat = haze_material("MAT_Ground_Meadow", (0.17, 0.42, 0.13), roughness=0.9,
                               color2=(0.27, 0.52, 0.17), noise_scale=0.35, haze_start=16.0, haze_max=0.6)
    ground = build_ground(env, ground_mat)

    gmat = grass_material()
    for k, (blades, hmin, hmax) in enumerate(((130, 0.05, 0.11), (150, 0.06, 0.13), (120, 0.08, 0.16))):
        tuft = bpy.data.objects.new(f"SRC_GrassPatch{k}",
                                    grass_tuft_mesh(f"SRC_GrassPatch{k}", rng, blades, hmin, hmax, spread=0.42))
        tuft.data.materials.append(gmat)
        grass_coll.objects.link(tuft)

    stem_mat = principled("MAT_Flower_Stem", (0.25, 0.55, 0.22), roughness=0.6)
    centre_mat = principled("MAT_Flower_Center", (0.98, 0.78, 0.25), roughness=0.6)
    petal_colors = {"White": (0.97, 0.96, 0.93), "Pink": (0.98, 0.62, 0.72),
                    "Yellow": (0.99, 0.88, 0.42), "Lilac": (0.74, 0.62, 0.95)}
    for cname, col in petal_colors.items():
        pm = principled(f"MAT_Flower_{cname}", col, roughness=0.55, subsurface=0.1)
        build_flower(f"SRC_Flower{cname}", flower_coll, pm, centre_mat, stem_mat)

    ng = scatter_group("GN_MeadowScatter", [
        dict(collection=grass_coll, density=4.0, density_attr="grass_density",
             scale_attr="grass_height", scale_min=0.8, scale_max=1.25, seed=11),
        dict(collection=flower_coll, density=1.6, density_attr="flower_density",
             scale_attr="grass_height", scale_min=0.8, scale_max=1.25, seed=23),
    ])
    mod = ground.modifiers.new("MeadowScatter", "NODES")
    mod.node_group = ng

    # trees, bushes, bamboo, rocks, distant hills, clouds
    trunk_mat = haze_material("MAT_Tree_Trunk", (0.50, 0.34, 0.24), roughness=0.8)
    leaf_mats = [haze_material(f"MAT_Tree_Leaves{k}", c, roughness=0.7, sheen=0.15)
                 for k, c in enumerate(((0.30, 0.64, 0.22), (0.47, 0.73, 0.24), (0.25, 0.58, 0.28)))]
    tree_spots = [(-7.5, 8.5, 1.25), (-3.8, 12.5, 1.5), (3.2, 11.0, 1.35), (8.5, 7.5, 1.15),
                  (13.0, 15.0, 1.6), (-12.0, 5.0, 1.4), (-17.0, 15.5, 1.8), (19.0, 4.5, 1.5),
                  (-11.5, -2.5, 1.2), (-15.5, 0.5, 1.5), (-9.5, 11.5, 1.0), (6.0, 18.0, 1.7),
                  (-22.0, 8.0, 2.0), (24.0, 14.0, 2.0), (0.5, 22.0, 1.9)]
    trees = new_collection("ENV_Trees", env)
    for k, (x, y, s) in enumerate(tree_spots):
        build_tree(f"ENV_Tree{k:02d}", trees, (x, y, ground_height(x, y)), s, rng, trunk_mat, leaf_mats)

    bush_mat = haze_material("MAT_Bush", (0.30, 0.62, 0.30), roughness=0.75, sheen=0.3)
    bushes = new_collection("ENV_Bushes", env)
    for k, (x, y, s) in enumerate(((-3.6, 4.6, 0.55), (3.9, 5.2, 0.65), (-6.2, 1.8, 0.5),
                                   (1.6, 7.5, 0.5), (-5.5, -4.5, 0.45), (6.5, 1.5, 0.6))):
        gz = ground_height(x, y)
        for j in range(3):
            r = s * rng.uniform(0.7, 1.0)
            b = make_object(f"ENV_Bush{k}_{j}", ellipsoid_mesh(f"ENV_Bush{k}_{j}", (r, r, r * 0.8), 32, 16),
                            bushes, bush_mat, subsurf=1)
            b.location = (x + rng.uniform(-0.4, 0.4) * s, y + rng.uniform(-0.3, 0.3) * s, gz + r * 0.45)

    bamboo_coll = new_collection("ENV_Bamboo", env)
    stalk_mat = haze_material("MAT_Bamboo_Stalk", (0.55, 0.76, 0.36), roughness=0.4)
    bleaf_mat = haze_material("MAT_Bamboo_Leaf", (0.36, 0.68, 0.30), roughness=0.6)
    for k, (x, y) in enumerate(((-4.8, 6.6), (5.6, 8.2), (-9.0, -0.5))):
        build_bamboo(f"ENV_Bamboo{k}", bamboo_coll, (x, y, ground_height(x, y)), rng, stalk_mat, bleaf_mat)

    rock_mat = haze_material("MAT_Rock", (0.62, 0.60, 0.68), roughness=0.85)
    for k, (x, y, s) in enumerate(((2.4, 2.9, 0.32), (-2.7, 3.4, 0.24), (-2.3, 1.9, 0.18), (3.3, -4.8, 0.22))):
        rock = make_object(f"ENV_Rock{k}", ellipsoid_mesh(f"ENV_Rock{k}", (s * 1.3, s, s * 0.7), 24, 12,
                           lambda u, co: co * (1.0 + 0.12 * noise.noise(u * 2.3))), env, rock_mat, subsurf=1)
        rock.location = (x, y, ground_height(x, y) + s * 0.15)
        rock.rotation_euler = (0, 0, rng.uniform(0, math.tau))

    hill_mats = [haze_material(f"MAT_Hill{k}", c, roughness=0.9, haze_start=20.0, haze_end=140.0, haze_max=0.8)
                 for k, c in enumerate(((0.36, 0.66, 0.36), (0.42, 0.70, 0.46), (0.33, 0.58, 0.46)))]
    for k in range(14):
        ang = math.tau * k / 14 + rng.uniform(-0.15, 0.15)
        dist = rng.uniform(55, 75)
        x, y = dist * math.sin(ang), dist * math.cos(ang)
        rx, rz = rng.uniform(18, 30), rng.uniform(4.5, 8.0)
        hill = make_object(f"ENV_Hill{k:02d}", ellipsoid_mesh(f"ENV_Hill{k:02d}", (rx, rx * 0.7, rz), 48, 24),
                           env, hill_mats[k % 3], subsurf=1)
        hill.location = (x, y, -1.0)
        hill.rotation_euler = (0, 0, -ang)

    cloud_mat = principled("MAT_Cloud", (1.0, 1.0, 1.0), roughness=0.9, sheen=0.3,
                           emission=(1.0, 0.98, 0.96), emission_strength=0.35)
    clouds = new_collection("ENV_Clouds", env)
    for k, (x, y, z, s) in enumerate(((-30, 95, 11, 5.0), (12, 110, 14, 6.0), (45, 90, 10, 4.5),
                                      (-60, 70, 9, 4.0), (-75, 20, 8, 4.0), (-45, 120, 15, 5.5),
                                      (70, 60, 12, 4.5))):
        for j in range(5):
            r = s * rng.uniform(0.55, 1.0)
            c = make_object(f"ENV_Cloud{k}_{j}", ellipsoid_mesh(f"ENV_Cloud{k}_{j}", (r, r * 0.8, r * 0.7), 24, 12),
                            clouds, cloud_mat, subsurf=1)
            c.location = (x + (j - 2) * s * 0.75 + rng.uniform(-1, 1), y + rng.uniform(-2, 2),
                          z + rng.uniform(-0.3, 0.6) * s * 0.4 - abs(j - 2) * s * 0.18)
    layer = find_layer_collection(bpy.context.view_layer.layer_collection, sources.name)
    layer.exclude = True
    return ground


def build_world():
    world = bpy.data.worlds.new("WORLD_PastelSky")
    bpy.context.scene.world = world
    world.light_settings.distance = 3.0      # Fast GI / AO distance
    tree = node_tree_of(world)
    nodes, links = tree.nodes, tree.links
    nodes.clear()
    coord = nodes.new("ShaderNodeTexCoord")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Generated"], sep.inputs["Vector"])
    rng = nodes.new("ShaderNodeMapRange")
    set_input(rng, "From Min", -0.02)
    set_input(rng, "From Max", 0.55)
    links.new(sep.outputs["Z"], rng.inputs["Value"])
    ramp = nodes.new("ShaderNodeValToRGB")
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = 0.0, (*HORIZON, 1)
    els[1].position, els[1].color = 1.0, (*SKY_TOP, 1)
    mid = els.new(0.28)
    mid.color = (*SKY_MID, 1)
    links.new(rng.outputs["Result"], ramp.inputs["Fac"])
    bg = nodes.new("ShaderNodeBackground")
    set_input(bg, "Strength", 0.9)
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    out = nodes.new("ShaderNodeOutputWorld")
    links.new(bg.outputs["Background"], out.inputs["Surface"])
    return world


def build_lights(coll):
    def light(name, kind, energy, color, loc=None, aim=None, direction=None, size=1.0):
        data = bpy.data.lights.new(name, kind)
        data.energy = energy
        data.color = color
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        if kind == "SUN":
            data.angle = math.radians(7.0)
            travel = Vector(direction).normalized()
            obj.rotation_euler = travel.to_track_quat("-Z", "Y").to_euler()
            obj.location = -travel * 10.0
        else:
            data.shape = "DISK"
            data.size = size
            obj.location = loc
            travel = (Vector(aim) - Vector(loc)).normalized()
            obj.rotation_euler = travel.to_track_quat("-Z", "Y").to_euler()
        return obj

    light("LGT_Sun_Key", "SUN", 3.4, (1.0, 0.93, 0.83), direction=(0.55, 0.62, -0.62))
    light("LGT_Area_Fill", "AREA", 260.0, (0.86, 0.91, 1.0), loc=(3.4, -3.0, 2.4), aim=(0, -0.2, 0.6), size=4.0)
    light("LGT_Area_Rim", "AREA", 220.0, (1.0, 0.90, 0.80), loc=(-1.2, 3.2, 2.6), aim=(0, 0, 0.75), size=2.5)
    light("LGT_Area_FaceFill", "AREA", 70.0, (1.0, 0.95, 0.92), loc=(-1.2, -3.2, 1.5), aim=(0, 0, 0.8), size=2.0)


def build_cameras(coll, arm_obj):
    focus = bpy.data.objects.new("CAM_Focus_Panda", None)
    coll.objects.link(focus)
    focus.empty_display_size = 0.1
    focus.location = (0.0, -0.26, 0.86)
    parent_to_bone(focus, arm_obj, "head")
    specs = {
        "CAM_Shot1_Wide": dict(lens=32, fstop=8.0, keys=[(1, (-3.7, -6.9, 1.78), (-0.55, -0.7, 0.48)),
                                                          (100, (-3.05, -5.85, 1.48), (0.0, -0.45, 0.52))]),
        "CAM_Shot2_Push": dict(lens=32, fstop=4.0, keys=[(101, (2.55, -1.55, 0.82), (-0.10, -0.45, 0.50)),
                                                          (216, (2.20, -2.30, 0.74), (-0.20, -0.60, 0.50))]),
        "CAM_Shot3_Wave": dict(lens=32, fstop=3.5, keys=[(217, (-0.95, -3.05, 0.90), (-0.08, 0.0, 0.66)),
                                                          (360, (-0.74, -2.55, 0.84), (-0.06, 0.0, 0.64))]),
    }
    cams = {}
    for name, spec in specs.items():
        data = bpy.data.cameras.new(name)
        data.lens = spec["lens"]
        data.sensor_width = 36.0
        data.sensor_fit = "HORIZONTAL"
        data.clip_start = 0.05
        data.clip_end = 600.0
        data.dof.use_dof = True
        data.dof.focus_object = focus
        data.dof.aperture_fstop = spec["fstop"]
        cam = bpy.data.objects.new(name, data)
        coll.objects.link(cam)
        target = bpy.data.objects.new(name + "_Target", None)
        coll.objects.link(target)
        target.empty_display_size = 0.15
        con = cam.constraints.new("TRACK_TO")
        con.target = target
        con.track_axis = "TRACK_NEGATIVE_Z"
        con.up_axis = "UP_Y"
        for f, loc, aim in spec["keys"]:
            cam.location = loc
            cam.keyframe_insert("location", frame=f)
            target.location = aim
            target.keyframe_insert("location", frame=f)
        cams[name] = cam
    scene = bpy.context.scene
    for name, first, _last in SHOTS:
        marker = scene.timeline_markers.new(name.replace("CAM_", ""), frame=first)
        marker.camera = cams[name]
    scene.camera = cams[SHOTS[0][0]]
    return cams


# ============================================================== render settings
def configure_render(scene):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.resolution_x, scene.render.resolution_y = RES_X, RES_Y
    scene.render.resolution_percentage = 100
    scene.render.fps, scene.render.fps_base = FPS, 1.0
    scene.frame_start, scene.frame_end = FRAME_START, FRAME_END
    scene.cycles.samples = 12               # measured: ~24 s/frame at 1080p on 4 CPU cores
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.05
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        scene.cycles.denoising_prefilter = "ACCURATE"
    except (AttributeError, TypeError):
        REPORT["warnings"].append("denoiser settings unavailable")
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.use_fast_gi = True         # AO-based approximation for deeper bounces
    scene.cycles.fast_gi_method = "REPLACE"
    scene.cycles.ao_bounces_render = 1
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.volume_bounces = 0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.blur_glossy = 1.0
    scene.cycles.seed = 7
    scene.cycles.use_animated_seed = False
    scene.render.use_persistent_data = True
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.45
    scene.render.film_transparent = False
    try:   # view transforms are dynamic OCIO items: fall back to AgX if missing
        scene.view_settings.view_transform = VIEW_TRANSFORM
    except TypeError:
        scene.view_settings.view_transform = "AgX"
        REPORT["warnings"].append(f"view transform {VIEW_TRANSFORM!r} unavailable, used AgX")
    try:
        scene.view_settings.look = "None"
    except TypeError:
        pass
    scene.view_settings.exposure = EXPOSURE
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_file_extension = True


# ============================================================== butterflies (ambient life)
BUTTERFLIES = {
    # name: (wing colour, path(t) -> (x, y, z), flap Hz, phase)
    "BFLY_Lemon": ((0.99, 0.83, 0.32),
                   lambda t: (1.15 * math.sin(0.45 * t + 0.3) + 0.35 * math.sin(1.3 * t),
                              1.55 + 0.45 * math.sin(0.37 * t + 1.1),
                              0.95 + 0.22 * math.sin(0.9 * t) + 0.07 * math.sin(3.1 * t)), 4.0, 0.0),
    "BFLY_Rose": ((0.98, 0.58, 0.74),
                  lambda t: (-1.6 + 0.9 * math.sin(0.33 * t + 2.0) + 0.25 * math.sin(1.7 * t),
                             2.3 + 0.55 * math.sin(0.5 * t + 0.4),
                             0.85 + 0.28 * math.sin(1.1 * t + 0.5) + 0.06 * math.sin(2.7 * t)), 4.0, 0.35),
}


def build_butterflies(coll):
    body_mat = principled("MAT_Butterfly_Body", (0.20, 0.16, 0.24), roughness=0.6)
    for name, (color, path, hz, phase) in BUTTERFLIES.items():
        wing_mat = principled(f"MAT_{name}_Wing", color, roughness=0.5, subsurface=0.15)
        root = bpy.data.objects.new(name, None)
        root.empty_display_size = 0.05
        root.scale = (BUTTERFLY_SCALE,) * 3
        coll.objects.link(root)
        body = make_object(f"{name}_Body", ellipsoid_mesh(f"{name}_Body", (0.0045, 0.020, 0.0045), 12, 8),
                           coll, body_mat, subsurf=1)
        body.parent = root
        wings = []
        for side, s in (("L", 1.0), ("R", -1.0)):
            bm = bmesh.new()
            for (cx, cy, rx, ry) in ((0.030, 0.006, 0.030, 0.022), (0.020, -0.016, 0.018, 0.014)):
                tmp = ellipsoid_mesh("tmp_wing", (rx, ry, 0.0012), 16, 8)
                tmp.transform(Matrix.Translation((cx * s, cy, 0.0)))
                bm.from_mesh(tmp)
                bpy.data.meshes.remove(tmp)
            mesh = bpy.data.meshes.new(f"{name}_Wing.{side}")
            bm.to_mesh(mesh)
            bm.free()
            wing = make_object(f"{name}_Wing.{side}", mesh, coll, wing_mat, subsurf=1)
            wing.parent = root
            wings.append((wing, s))
        prev, prev_yaw = None, None
        for f in range(FRAME_START, FRAME_END + 2):
            t = (f - 1) / FPS
            p = Vector(path(t))
            if prev is not None and f - 1 >= FRAME_START:
                v = p - prev
                frame = f - 1
                yaw = math.atan2(-v.x, v.y)
                if prev_yaw is not None:      # unwrap so keys never spin through 2*pi
                    yaw += math.tau * round((prev_yaw - yaw) / math.tau)
                prev_yaw = yaw
                root.location = prev
                root.rotation_euler = (0.0, 0.0, yaw)
                root.keyframe_insert("location", frame=frame)
                root.keyframe_insert("rotation_euler", frame=frame)
                flap = math.radians(15.0 + 55.0 * math.sin(math.tau * (hz * (frame - 1) / FPS + phase)))
                for wing, s in wings:
                    wing.rotation_euler = (0.0, -flap * s, 0.0)
                    wing.keyframe_insert("rotation_euler", frame=frame)
            prev = p
        for obj in [root] + [w for w, _ in wings]:
            for fc in fcurves_of(obj):
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"


# ============================================================== main
def main():
    args = parse_args()
    t0 = time.time()
    random.seed(SEED)
    reset_scene()
    scene = bpy.context.scene
    scene.name = "EP001_PandaBall"
    scene.unit_settings.system = "METRIC"
    configure_render(scene)

    ch_root = new_collection("CH_Panda")
    arm_obj, _mats = build_panda(ch_root)
    report = REPORT
    report["blender"] = bpy.app.version_string

    if args.character_only:
        for pb in arm_obj.pose.bones:
            pb.rotation_quaternion = Quaternion()
        key_arm(arm_obj, "L", 1, "idle")
        key_arm(arm_obj, "R", 1, "idle")
        scene.frame_start = scene.frame_end = 1
        scene.frame_set(1)
    else:
        # provisional rest (needed for head tracking keys); refined by the IK pass
        provisional = Vector((0.0, -0.46, BALL_RADIUS))
        left_after, right_after, solve_frame, rest_y = animate_panda(arm_obj, provisional, report)
        ball_rest = Vector((0.0, rest_y, BALL_RADIUS))
        pos = ball_positions(ball_rest)
        finish_push_and_arms(arm_obj, left_after, right_after, solve_frame, ball_rest, pos, report)
        v0 = finish_ball_path(pos, ball_rest)
        report["ball_rest"] = list(ball_rest)
        report["ball_release_speed_mps"] = v0
        report["ball_final"] = list(pos[FRAME_END])

        prop = new_collection("PROP_Ball")
        ball_mesh = ellipsoid_mesh("PROP_Ball", (BALL_RADIUS,) * 3, 48, 24)
        ball = make_object("PROP_Ball", ball_mesh, prop, ball_material(), subsurf=1)
        ball["radius_m"] = BALL_RADIUS
        animate_ball(ball, pos)

        build_environment(scene.collection, report)
        build_world()
        build_lights(new_collection("LGT_Lights"))
        build_cameras(new_collection("CAM_Shots"), arm_obj)
        build_butterflies(new_collection("ENV_Butterflies"))
        scene.frame_set(FRAME_START)

    report["build_seconds"] = round(time.time() - t0, 2)
    bpy.ops.wm.save_as_mainfile(filepath=bpy.path.abspath(args.output), compress=True)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    print("BUILD_OK", json.dumps({k: v for k, v in report.items() if k != "push_ik"}))


if __name__ == "__main__":
    main()

"""Numeric scene, camera and motion checks for Episode 001.

    blender --background --factory-startup --disable-autoexec --python-exit-code 1 \
        --python scripts/check_scene.py -- --input blend/panda_episode_001.blend \
        --output notes/check_report.json [--step 1]

Opens the saved .blend read-only and samples the evaluated scene. Every check
returns measurements plus pass/fail against fixed tolerances. Numbers are gates,
not a substitute for looking at the renders.
"""
import argparse
import json
import math
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from mathutils.bvhtree import BVHTree

PANDA_MESHES = ["PANDA_Body", "PANDA_Head", "PANDA_Arm.L", "PANDA_Arm.R", "PANDA_Leg.L", "PANDA_Leg.R",
                "PANDA_Ear.L", "PANDA_Ear.R", "PANDA_Tail", "PANDA_Muzzle", "PANDA_Scarf"]
TOL_CONTACT = 0.008      # m, paw surface to ball surface during the push
TOL_PENETRATION = 0.010  # m, allowed soft-surface overlap (paw vs ball)
TOL_ARM_BODY = 0.020     # m, plush arm resting against the torso side
SHOT_EXPECT_BALL = {     # shot -> (frame, should ball be visible)
    "CAM_Shot1_Wide": [(1, False), (88, True), (100, True)],
    "CAM_Shot2_Push": [(101, True), (150, True), (216, False)],
    "CAM_Shot3_Wave": [(f, False) for f in range(217, 361, 8)],
}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--step", type=int, default=1)
    return p.parse_args(argv)


def world_verts(obj, depsgraph, mask=None):
    ev = obj.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    mw = ev.matrix_world
    verts = [mw @ v.co for i, v in enumerate(mesh.vertices) if mask is None or mask(i)]
    ev.to_mesh_clear()
    return verts


def bvh_of(obj, depsgraph):
    ev = obj.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    mw = ev.matrix_world
    verts = [mw @ v.co for v in mesh.vertices]
    polys = [tuple(p.vertices) for p in mesh.polygons]
    ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys)


def max_inside_depth(points, bvh):
    worst = 0.0
    for p in points:
        hit = bvh.find_nearest(p)
        if hit[0] is None:
            continue
        loc, normal, _i, dist = hit
        if (p - loc).dot(normal) < 0.0:
            worst = max(worst, dist)
    return worst


def shot_for_frame(scene, frame):
    best = None
    for m in sorted(scene.timeline_markers, key=lambda m: m.frame):
        if m.frame <= frame and m.camera:
            best = m.camera
    return best


def ndc(scene, cam, co):
    v = world_to_camera_view(scene, cam, co)
    return v.x, v.y, v.z


def ball_visible(scene, cam, center, radius):
    pts = [center] + [center + Vector(d) * radius for d in
                      ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    for p in pts:
        x, y, z = ndc(scene, cam, p)
        if z > 0 and 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
            return True
    return False


def main():
    args = parse_args()
    bpy.ops.wm.open_mainfile(filepath=args.input, load_ui=False)
    scene = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    report = {"settings": {}, "checks": {}, "per_frame": {}}

    # ---- settings
    r = scene.render
    markers = sorted(((m.frame, m.camera.name if m.camera else None) for m in scene.timeline_markers))
    settings = {"fps": r.fps / r.fps_base, "frame_start": scene.frame_start, "frame_end": scene.frame_end,
                "duration_s": (scene.frame_end - scene.frame_start + 1) / (r.fps / r.fps_base),
                "resolution": [r.resolution_x, r.resolution_y, r.resolution_percentage],
                "engine": r.engine, "markers": markers,
                "view_transform": scene.view_settings.view_transform, "look": scene.view_settings.look,
                "exposure": round(scene.view_settings.exposure, 3),
                "cameras": sorted(o.name for o in scene.objects if o.type == "CAMERA")}
    report["settings"] = settings
    report["checks"]["settings"] = {
        "pass": settings["fps"] == 24 and settings["duration_s"] == 15.0 and settings["resolution"][:2] == [1920, 1080]
        and len({c for _f, c in markers}) == 3}

    ball = bpy.data.objects["PROP_Ball"]
    radius = float(ball.get("radius_m", 0.19))
    arms = {s: bpy.data.objects[f"PANDA_Arm.{s}"] for s in ("L", "R")}
    hand_masks = {}
    fore_masks = {}
    for s, obj in arms.items():
        hand_idx = obj.vertex_groups[f"hand.{s}"].index
        fore_idx = obj.vertex_groups[f"forearm.{s}"].index
        hand, fore = set(), set()
        for v in obj.data.vertices:
            for g in v.groups:
                if g.group == hand_idx and g.weight > 0.5:
                    hand.add(v.index)
                if g.group in (hand_idx, fore_idx) and g.weight > 0.5:
                    fore.add(v.index)
        hand_masks[s], fore_masks[s] = hand, fore

    ground = bpy.data.objects["ENV_Ground"]
    gmesh = ground.data
    ground_bvh = BVHTree.FromPolygons([ground.matrix_world @ v.co for v in gmesh.vertices],
                                      [tuple(p.vertices) for p in gmesh.polygons])

    frames = list(range(scene.frame_start, scene.frame_end + 1, args.step))
    if scene.frame_end not in frames:
        frames.append(scene.frame_end)
    rows = []
    prev = {}
    for f in frames:
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cam = shot_for_frame(scene, f)
        row = {"frame": f, "camera": cam.name}
        ball_ev = ball.evaluated_get(dg)
        center = ball_ev.matrix_world.translation.copy()
        bverts = world_verts(ball, dg)
        row["ball_bottom_z"] = round(min(v.z for v in bverts), 4)
        # paws vs ball
        gaps = {}
        for s, obj in arms.items():
            pts = world_verts(obj, dg, lambda i, s=s: i in hand_masks[s])
            gaps[s] = min((p - center).length for p in pts) - radius
        row["paw_ball_gap"] = {k: round(v, 4) for k, v in gaps.items()}
        # other panda parts vs ball
        other_gap = 9.0
        for name in ("PANDA_Body", "PANDA_Head", "PANDA_Leg.L", "PANDA_Leg.R", "PANDA_Muzzle", "PANDA_Scarf"):
            pts = world_verts(bpy.data.objects[name], dg)
            other_gap = min(other_gap, min((p - center).length for p in pts) - radius)
        row["body_ball_gap"] = round(other_gap, 4)
        # feet vs ground
        feet_min = min(min(v.z for v in world_verts(bpy.data.objects[f"PANDA_Leg.{s}"], dg)) for s in ("L", "R"))
        row["feet_min_z"] = round(feet_min, 4)
        # forearm/paw penetration into body and head
        if f % 2 == 0 or args.step > 1:
            body_bvh = bvh_of(bpy.data.objects["PANDA_Body"], dg)
            head_bvh = bvh_of(bpy.data.objects["PANDA_Head"], dg)
            depth = 0.0
            for s, obj in arms.items():
                pts = world_verts(obj, dg, lambda i, s=s: i in fore_masks[s])
                depth = max(depth, max_inside_depth(pts, body_bvh), max_inside_depth(pts, head_bvh))
            row["arm_into_body_depth"] = round(depth, 4)
        # framing: panda bounding box in the active camera
        pts = []
        for name in PANDA_MESHES:
            obj = bpy.data.objects[name]
            ev = obj.evaluated_get(dg)
            pts += [ev.matrix_world @ Vector(c) for c in ev.bound_box]
        xs, ys = zip(*[(ndc(scene, cam, p)[0], ndc(scene, cam, p)[1]) for p in pts])
        row["panda_ndc"] = [round(min(xs), 3), round(max(xs), 3), round(min(ys), 3), round(max(ys), 3)]
        row["ball_visible"] = ball_visible(scene, cam, center, radius)
        cam_loc = cam.matrix_world.translation
        hit = ground_bvh.ray_cast(cam_loc + Vector((0, 0, 50)), Vector((0, 0, -1)))
        row["camera_above_ground"] = round(cam_loc.z - (hit[0].z if hit[0] else 0.0), 3)
        # motion pops: paw and head travel per frame
        head = bpy.data.objects["PANDA_Head"].evaluated_get(dg).matrix_world.translation.copy()
        paws = {s: arms[s].evaluated_get(dg) for s in arms}
        rig = bpy.data.objects["Panda_Rig"]
        paw_pos = {s: rig.matrix_world @ rig.pose.bones[f"hand.{s}"].tail for s in ("L", "R")}
        if prev and f - prev["frame"] == 1 and cam.name == prev["camera"]:
            row["head_speed"] = round((head - prev["head"]).length * 24, 3)
            row["paw_speed"] = round(max((paw_pos[s] - prev["paw"][s]).length for s in paw_pos) * 24, 3)
        prev = {"frame": f, "camera": cam.name, "head": head, "paw": paw_pos}
        rows.append(row)

    report["per_frame"] = rows
    push = [r for r in rows if 148 <= r["frame"] <= 153]
    report["checks"]["ball_on_ground"] = {
        "range": [min(r["ball_bottom_z"] for r in rows), max(r["ball_bottom_z"] for r in rows)],
        "pass": all(-0.004 <= r["ball_bottom_z"] <= 0.006 for r in rows)}
    report["checks"]["paw_contact_during_push"] = {
        "gaps": {r["frame"]: r["paw_ball_gap"] for r in push},
        "pass": all(abs(g) <= TOL_CONTACT for r in push for g in r["paw_ball_gap"].values())}
    worst_pen = min(min(r["paw_ball_gap"].values()) for r in rows)
    worst_pen_frame = min(rows, key=lambda r: min(r["paw_ball_gap"].values()))["frame"]
    report["checks"]["no_paw_ball_penetration"] = {
        "worst_gap": round(worst_pen, 4), "frame": worst_pen_frame, "pass": worst_pen >= -TOL_PENETRATION}
    worst_body = min(rows, key=lambda r: r["body_ball_gap"])
    report["checks"]["no_body_ball_penetration"] = {
        "worst_gap": worst_body["body_ball_gap"], "frame": worst_body["frame"],
        "pass": worst_body["body_ball_gap"] >= 0.0}
    worst_feet = min(rows, key=lambda r: r["feet_min_z"])
    grounded = [r for r in rows if r["frame"] < 229 or r["frame"] > 262]
    report["checks"]["feet_on_ground"] = {
        "lowest": worst_feet["feet_min_z"], "frame": worst_feet["frame"],
        "max_when_grounded": max(r["feet_min_z"] for r in grounded),
        "pass": worst_feet["feet_min_z"] >= -0.01 and max(r["feet_min_z"] for r in grounded) <= 0.02}
    depth_rows = [r for r in rows if "arm_into_body_depth" in r]
    worst_arm = max(depth_rows, key=lambda r: r["arm_into_body_depth"])
    report["checks"]["arm_body_intersection"] = {
        "worst_depth": worst_arm["arm_into_body_depth"], "frame": worst_arm["frame"],
        "frames_over_tol": [r["frame"] for r in depth_rows if r["arm_into_body_depth"] > TOL_ARM_BODY],
        "pass": worst_arm["arm_into_body_depth"] <= TOL_ARM_BODY}
    crop = [r["frame"] for r in rows if r["panda_ndc"][0] < 0.02 or r["panda_ndc"][1] > 0.98
            or r["panda_ndc"][2] < 0.02 or r["panda_ndc"][3] > 0.98]
    report["checks"]["panda_in_frame"] = {"cropped_frames": crop, "pass": not crop}
    ball_rows = {r["frame"]: r for r in rows}
    expect_fail = []
    for cam_name, expects in SHOT_EXPECT_BALL.items():
        for f, want in expects:
            if f in ball_rows and ball_rows[f]["ball_visible"] != want:
                expect_fail.append({"frame": f, "camera": cam_name, "expected": want})
    report["checks"]["ball_visibility_story"] = {
        "first_visible_shot1": next((r["frame"] for r in rows if r["camera"] == "CAM_Shot1_Wide" and r["ball_visible"]), None),
        "last_visible_shot2": max((r["frame"] for r in rows if r["camera"] == "CAM_Shot2_Push" and r["ball_visible"]), default=None),
        "visible_in_shot3": [r["frame"] for r in rows if r["camera"] == "CAM_Shot3_Wave" and r["ball_visible"]],
        "mismatches": expect_fail, "pass": not expect_fail}
    report["checks"]["camera_above_ground"] = {
        "min": min(r["camera_above_ground"] for r in rows), "pass": min(r["camera_above_ground"] for r in rows) > 0.3}
    speeds = [r for r in rows if "paw_speed" in r]
    report["checks"]["motion_pops"] = {
        "max_paw_speed_mps": max(r["paw_speed"] for r in speeds),
        "frame_paw": max(speeds, key=lambda r: r["paw_speed"])["frame"],
        "max_head_speed_mps": max(r["head_speed"] for r in speeds),
        "frame_head": max(speeds, key=lambda r: r["head_speed"])["frame"],
        "pass": max(r["paw_speed"] for r in speeds) < 6.0 and max(r["head_speed"] for r in speeds) < 3.0}
    report["summary"] = {k: v["pass"] for k, v in report["checks"].items()}
    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print("CHECK_SUMMARY", json.dumps(report["summary"]))
    for k, v in report["checks"].items():
        print(" ", k, json.dumps({kk: vv for kk, vv in v.items() if kk != "gaps"})[:400])


if __name__ == "__main__":
    main()

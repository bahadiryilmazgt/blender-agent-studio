"""Render Episode 001 as a PNG sequence with a named quality preset.

    blender --background --factory-startup --disable-autoexec --python-exit-code 1 \
        --python scripts/render_sequence.py -- --input blend/panda_episode_001.blend \
        --preset preview --output-dir renders/preview/frames [--start 1 --end 360 --step 1]

The saved .blend is never modified: presets are applied in memory only.
Existing frames are skipped, so an interrupted render can be resumed.
Shot cameras switch automatically through the timeline markers.
"""
import argparse
import json
import os
import sys
import time

import bpy

PRESETS = {
    # low-resolution preview: checks timing, cameras, motion and readability
    "preview": dict(percentage=100, res=(640, 360), samples=8, threshold=0.06, motion_blur=True),
    # final delivery: 1920x1080 (authored resolution)
    "final": dict(percentage=100, res=(1920, 1080), samples=12, threshold=0.05, motion_blur=True),
}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--preset", choices=sorted(PRESETS), required=True)
    p.add_argument("--output-dir", required=True)
    p.add_argument("--start", type=int, default=None)
    p.add_argument("--end", type=int, default=None)
    p.add_argument("--step", type=int, default=1)
    p.add_argument("--samples", type=int, default=None, help="override preset samples")
    p.add_argument("--threads", type=int, default=0, help="0 = all cores")
    return p.parse_args(argv)


def main():
    args = parse_args()
    bpy.ops.wm.open_mainfile(filepath=args.input, load_ui=False)
    scene = bpy.context.scene
    preset = PRESETS[args.preset]
    r = scene.render
    r.resolution_x, r.resolution_y = preset["res"]
    r.resolution_percentage = preset["percentage"]
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.samples or preset["samples"]
    scene.cycles.adaptive_threshold = preset["threshold"]
    r.use_motion_blur = preset["motion_blur"]
    r.use_persistent_data = True
    if args.threads:
        r.threads_mode = "FIXED"
        r.threads = args.threads
    start = args.start or scene.frame_start
    end = args.end or scene.frame_end
    out_dir = os.path.abspath(args.output_dir)
    os.makedirs(out_dir, exist_ok=True)
    log = {"preset": args.preset, "resolution": list(preset["res"]), "samples": scene.cycles.samples,
           "denoiser": getattr(scene.cycles, "denoiser", "?"), "frames": [], "blender": bpy.app.version_string}
    t_all = time.time()
    for f in range(start, end + 1, args.step):
        path = os.path.join(out_dir, f"{f:04d}.png")
        if os.path.exists(path) and os.path.getsize(path) > 0:
            continue
        scene.frame_set(f)
        r.filepath = path
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        dt = time.time() - t0
        log["frames"].append({"frame": f, "camera": scene.camera.name, "seconds": round(dt, 2)})
        print(f"RENDERED {f:04d} {scene.camera.name} {dt:.1f}s", flush=True)
    log["total_seconds"] = round(time.time() - t_all, 1)
    with open(os.path.join(out_dir, f"render_log_{start:04d}_{end:04d}.json"), "w", encoding="utf-8") as fh:
        json.dump(log, fh, indent=1)


if __name__ == "__main__":
    main()

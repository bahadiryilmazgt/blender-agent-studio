# Work state — Episode 001

## Environment

- Blender 5.2.5 LTS, official Linux build, `~/blender-5.2.5-linux-x64/blender`
  (SHA-256 verified against blender.org). Installed for this task because no
  Blender was present; the existing MCP configuration was not changed.
- Software Mesa EGL (`libegl1`, `libgl1-mesa-dri`) installed so the plugin's
  EEVEE studio evidence views can run headless. No GPU: Cycles renders on 4 CPU
  cores.
- `bun run doctor`: PASS (python, save, reopen, Cycles CPU render, EEVEE render).
- The Blender Agent Studio MCP tools are not exposed in this session, so the
  bundled scripts were run directly (render_evidence.py, render_scene.py).
- FFmpeg 6.1.1 with libx264.

## Accepted decisions

- Cycles CPU, view transform Khronos PBR Neutral (look None), exposure −0.5.
  AgX was replaced after the preview review (P2 in `review_log.md`).
- Final quality: 1920×1080, 12 spp adaptive (0.05), OIDN (albedo+normal,
  accurate prefilter), Fast GI (replace, 1 AO bounce), motion blur 0.45.
  Measured ≈ 24–34 s/frame on this machine (34 s for a cold single frame).
- Preview quality: 640×360, 8 spp.
- Ball Ø 50 cm; rest position solved by IK (≈ 88 % arm extension at contact).

## Evidence

| Item | Path |
| --- | --- |
| Setup check | `bun run doctor` output (temporary folder) |
| Model multiview (v1, before M1–M3) | `evidence/model_v1/contact_sheet.png` |
| Model multiview (final character) | `evidence/model_final/contact_sheet.png` |
| Test stills | `evidence/stills_v1/` |
| Numeric checks | `notes/check_report.json` |
| Preview frames / video | `renders/preview/frames/`, `output/panda_episode_001_preview_640x360.mp4` |
| Preview review strips / stills | scratch only; findings in `notes/review_log.md` (P1–P4) |
| Final frames / video | `renders/final/frames/`, `output/panda_episode_001_1080p.mp4` |
| Final contact sheet (frames 20…352, labelled) | `evidence/final_contact_sheet.png` |

## Final delivery (verified)

- `output/panda_episode_001_1080p.mp4`: H.264 High, yuv420p, 1920×1080 (16:9),
  24/1 fps, 360 frames, 15.000 s, ~17.9 Mb/s, 33.5 MB, no audio stream; full
  decode with `ffmpeg -f null` is clean.
- All 360 PNG frames decode at 1920×1080.
- Luma flicker check (signalstats YAVG): within-shot frame-to-frame change
  ≤ 0.86 / 255 (largest during the hops, i.e. real motion).
- Render: 2 processes × 2 threads, ≈ 23.5 s/frame combined (45–62 s per frame
  per process). The first run stopped at the session's 2-hour background limit
  with 302 valid frames; the remaining 58 (154–180, 330–360) were rendered by
  re-running `render_sequence.py`, which skips finished frames.
- The preview MP4 is kept as rendered before the review fixes (old look, no
  butterflies) as evidence of the preview step.

## Known open items

- None blocking. All 11 numeric checks pass.
- Not in scope for this episode: sound, voice and music (per brief).

## Next action

None for episode 001. To change the film: edit `scripts/build_episode.py`,
rebuild, run `check_scene.py`, render preview, then final.

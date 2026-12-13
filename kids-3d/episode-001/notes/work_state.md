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

- Cycles CPU, AgX + "AgX - Punchy", exposure −0.35.
- Final quality: 1920×1080, 12 spp adaptive (0.05), OIDN (albedo+normal,
  accurate prefilter), Fast GI (replace, 1 AO bounce), motion blur 0.45.
  Measured ≈ 24 s/frame steady state on this machine.
- Preview quality: 640×360, 8 spp.
- Ball Ø 50 cm; rest position solved by IK (≈ 88 % arm extension at contact).

## Evidence

| Item | Path |
| --- | --- |
| Setup check | `bun run doctor` output (temporary folder) |
| Model multiview (v1) | `evidence/model_v1/contact_sheet.png` |
| Test stills | `evidence/stills_v1/` |
| Numeric checks | `notes/check_report.json` |
| Preview frames / video | `renders/preview/frames/`, `output/panda_episode_001_preview_640x360.mp4` |

## Known open items

- A7: inner-elbow/chest overlap ≈ 2.2 cm at frames 146–148 (hidden side); verify in preview.

## Next action

Review preview video + contact sheet, fix defects, re-run checks, render final.

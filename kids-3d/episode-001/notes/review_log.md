# Review log — defects found and fixes

Each row names the evidence that exposed the defect, its source-level cause and
the change made in `scripts/build_episode.py`. Numbers come from
`scripts/check_scene.py` (`notes/check_report.json`); visual rows come from
opened renders.

## Model (multiview evidence, `evidence/model_v1/contact_sheet.png`)

| # | Defect | Cause | Fix | Status |
| --- | --- | --- | --- | --- |
| M1 | Eyes bulge out of the head silhouette in side views | Eye inset +8 mm and 26 mm depth → 34 mm proud of the head | Eye depth 24 mm, inset 1 mm; patch thinner (26 mm, inset −10 mm) | fixed |
| M2 | Dark fur reads mid-grey; shoulder saddle invisible from the front | Albedo 0.115 + strong sheen; saddle opened over ±46–66° | Charcoal 0.055, sheen 0.22; saddle opens only over ±30–46° | fixed (visible in stills) |
| M3 | Feet 14 mm below the ground | Leg capsule bottom cap reached below the sole | Leg cap centre raised 25 mm, ends inside the foot | fixed (`feet_min_z` 0.0001) |

## Motion and contacts (numeric checks over all 360 frames)

| # | Defect | Cause | Fix | Status |
| --- | --- | --- | --- | --- |
| A1 | Paws 109 % extended at release → contact lost | Push of 13 cm over 6 frames outran the short arms | Push shortened to 5 frames / 11 cm; release frame 153 | fixed |
| A2 | Right paw 8.6 cm from the ball during the push | IK result for the right arm was mirrored twice | `key_arm` mirrors only named left-arm poses | fixed |
| A3 | Paws/forearms 9 cm inside the belly while pushing | Ø38 cm ball forced a low reach through the round belly | Ball Ø50 cm; contact at chest height on the ball's upper back-sides | fixed |
| A4 | Idle forearm 2.5–3.5 cm inside the torso side | Shoulder joint deep inside the body, A-pose too closed | Shoulder joint moved out (x 0.19), rest arm 4° wider, idle poses opened | fixed (1–2 mm) |
| A5 | Waving paw 9 cm inside the cheek; "belly" paw 5.5 cm in the tummy | Wave arc swung inward over the head | Wave arc kept outside the head (forearm 22°–58° from vertical), head tilts away; hand-on-hip pose | fixed |
| A6 | Arm swings of 9 m/s between hops (visible pops) | Arms dropped to a crouch between the hops in 3 frames | Arms stay up between hops; 6–8 frame transitions | fixed (max 5.9 m/s) |
| A7 | Inner elbow overlapped the chest side by 2.2 cm at frames 146–148 | Forward reach from a shoulder joint 4 cm inside a round torso; IK pole pointed the elbow out and slightly back/down | Reduced from 5.7 cm by pole/contacts/extension tuning, then IK pole changed to (1, −0.15, 0.05) (elbows out, slightly forward/up); 6 pole variants compared with `check_scene.py` | fixed (worst 1.87 cm at frame 144, inside the 2.0 cm tolerance; no artifact in the 138–170 strip) |

## Cameras and framing

| # | Defect | Cause | Fix | Status |
| --- | --- | --- | --- | --- |
| C1 | Shot 2: ears cut by the top edge | 38 mm lens too tight | 32 mm, aim raised | fixed |
| C2 | Shot 3: feet cut at the end of the push-in | Target too high | 32 mm, target lowered to 0.64 m | fixed |

## Look and render cost

| # | Defect | Cause | Fix | Status |
| --- | --- | --- | --- | --- |
| R1 | Washed-out, desaturated image; grey sky | Exposure +0.15, bright haze emission, AgX look never applied (look names are dynamic) | Exposure −0.35, look `AgX - Punchy` assigned by name, bluer sky ramp, richer greens | fixed |
| R2 | 80 s/frame at 1080p | 610k grass instances; haze/cloud emission put the ground and trees in the light tree | 6k grass *patch* instances; `emission_sampling = NONE`; 12 spp + OIDN + Fast GI | 24 s/frame measured |

## Preview review (`output/panda_episode_001_preview_640x360.mp4`)

Frames were inspected as strips: push 138–170, cuts 99–102 / 215–218, hops
224–262, wave 270–360, plus the 10-frame contact sheet.

| # | Finding | Cause | Fix | Status |
| --- | --- | --- | --- | --- |
| P1 | Lilac rock cut by the bottom edge of shot 1 pulls the eye away from the panda | `ENV_Rock2` sat on the camera's near ground | Moved to (−2.3, 1.9), behind the action | fixed (frame 30 re-rendered) |
| P2 | Image still dim and grey after R1; trees teal-grey, sky slate | AgX compresses saturated colours: measured saturation grass 0.25, trees 0.17–0.28, sky 0.15–0.21 | View transform **Khronos PBR Neutral**, exposure −0.5 (chosen from 5 transforms × 3 frames rendered once and saved with each); leaf greens warmed (less blue), leaf sheen 0.3 → 0.15; world strength 0.9 | fixed: grass 0.36, trees 0.39 (hue 152° → 131°), sky 0.35 blue; 0.00 % clipped pixels on the white fur at 1080p |
| P3 | Background is static for 15 s | — | Two butterflies (`ENV_Butterflies`) fly behind the panda; 1.8× storybook scale so the wings read at 1080p | added: never in front of the face in any shot; ≥ 0.44 m from every obstacle; min height 0.52 m |
| P4 | Cuts, hops and wave | — | No defect: continuity holds at 100→101 and 216→217; hop crouch/air/land read clearly; wave arc stays outside the head | accepted |

After these changes `check_scene.py` passes 11/11 checks
(`notes/check_report.json`).

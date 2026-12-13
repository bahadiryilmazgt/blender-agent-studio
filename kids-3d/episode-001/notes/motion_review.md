# Motion review record — Episode 001

Based on the plugin's motion review template. Visual rows cite opened frames.

## Frozen contract

- Brief / intent / observer: kids' cinematic; the viewer must read "ball arrives
  → panda pushes it gently → panda celebrates → waves at us".
- Rig: `Panda_Rig` (root, hips, chest, head, ears, eyes, mouth, arms ×3 bones,
  thighs, tail). Body and arms skinned; head, face, legs, scarf rigid.
- Units metres, +Z up, panda faces −Y. Root owns hops and the −15° turn toward
  camera 3 (done in the air during hop 1 so the feet never slide).
- 24 FPS, frames 1–360. Cameras switch by markers at 1 / 101 / 217.
- Contact anchors: both paw spheres on the ball's upper back-sides during
  148–153 (IK baked to FK each frame); ball centre on the ground plane z = r.
- Tolerances: paw–ball contact |gap| ≤ 8 mm; penetration ≤ 10 mm; ball bottom
  within −4…+6 mm of the ground; feet ≥ −10 mm and ≤ 20 mm when grounded;
  forearm/paw inside torso/head ≤ 20 mm.
- Allowed stylisation: squash & stretch on hips; cartoon hop timing.

## Phases

| Phase | Frames | Support / contact | Owner | Notes |
| --- | --- | --- | --- | --- |
| Idle + ball roll-in | 1–88 | feet planted | FK keys; ball baked (constant deceleration, roll = distance / r) | head tracks the ball with 4-frame lag |
| Notice | 44–58 | feet | head/ears/eyes | ear perk, eye widen, mouth "oh" |
| Curious look | 101–128 | feet | head tilt | |
| Anticipation | 126–140 | feet | chest lean back, hips squash, paws up | |
| Contact / push | 148–153 | paws on ball | IK solved per frame from the ball | ball accelerates with the paws (11 cm) |
| Release / follow-through | 153–182 | feet | FK | ball rolls 1.06 m/s → 0 at 0.25 m/s² |
| Celebrate (2 hops) | 221–270 | airborne 229–240 / 250–262 | root + hips squash/stretch | turn −15° during hop 1 |
| Wave | 276–360 | feet | right arm FK, forearm arc 22°–58° | head tilts away from the waving arm |

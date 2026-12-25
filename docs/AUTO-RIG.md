# Automatic rigging milestone

Target: reusable Adobe Character Animator puppets with minimal manual rigging.

1. Generate a neutral reference pose and detect shoulder, elbow, wrist, hip, knee and ankle landmarks using SDPoseKeypointExtractor. Verify node schema and model availability first.
2. Segment aligned artwork into independent limbs, torso, head, eyes and mouth layers. Preserve overlapping joint artwork and common canvas coordinates.
3. Export Adobe-compatible PSD hierarchy with independent groups and recognized eye, blink and viseme names. Validate the actual PSD in Adobe.
4. Save normalized landmark coordinates in a sidecar rig.json and provide a visual joint review screen with manual corrections.
5. Investigate reusable native Adobe puppet templates and Replace Artwork workflow. Test whether handles, tags, origins, sticks, draggable controls, limb IK and behaviors survive replacement. Do not claim PSD alone carries native rigging or generate undocumented proprietary puppet files.
6. Acceptance test with Sid: import, lip sync, drag wrists, bend elbows without excessive stretching, verify shoulders and layer overlap, then test a second character.

Fallback: export PSD plus joint placement guide when native template reuse is not compatible. Keep existing PSD export intact.

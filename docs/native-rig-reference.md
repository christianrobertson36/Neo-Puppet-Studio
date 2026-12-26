# Native rig reference findings

The supplied Jet puppet was reported working in Adobe by the operator. The
comparison below uses active native objects from its archive, not historical
objects or a preview animation. No reference artwork is included in this repo.

## What actually differs

| Component | Jet | Current Neo master |
|---|---|---|
| Body views | One active walking character body; no two full-body directional groups | One front body |
| Native Walk | Bound to character group, keyboard start 1, movement speed 75, strength 90 | Absent in installed baseline |
| Body handles | Both shoulders, both hips, waist, neck; explicit body origin | No tagged body handles |
| Legs | Independent leg groups, each with knee, ankle, heel and toe; pants and shoe groups; sticks and independent origins | Left leg has partial tags and fixed heel; right leg has no authored controls |
| Arms | Independent groups with elbow and wrist handles; shoulder tags on parent body; interchangeable hand artwork | Independent flat arm layers, existing wrist/elbow/shoulder tags |
| Face | Nested eye groups, pupil and range layers, selectable lids, blink cycles, mouthsets | Simple eye/blink and mouth layers |
| Keyboard artwork triggers | Four swap sets, twelve keys | No authored trigger groups |

Jet trigger groups: character/clothing (1,2), right hand (Q,W,E),
left hand (R,T,Y), eyelids (Z,X,C,B). The trigger collection is on the
root puppet, while its target references live on the descendant artwork
bindings. Wide Open has no direct target; the swap set hides the other
lid alternatives. A generic trigger importer must preserve those group
semantics, not copy keyboard strings alone.

The separate Dr. Applesmith sample has head-view groups and triggers but
does not have Native Walk. It is not a verified body-walking master.

## Correct implementation path

1. Start with one staggered three-quarter character pose with two complete,
   separately layered legs and feet, two independent arms, and a torso
   underlap. Full side artwork often conceals the far limbs; slicing the
   visible image cannot recover the missing pixels.
2. Author the body and limb hierarchy with real joint coordinates in each
   owner's coordinate system. Use distinct hip, knee, ankle, heel and toe
   points and verify deforming thigh, shin and foot stick segments. Avoid
   attaching toes or heels to a fixed handle. Keep native arm IK and face
   behavior intact and check interactions between behaviors.
3. Generate or supply the additional hand and eye-expression artwork for
   each actual desired trigger; a static standing image has no such
   alternatives. Name and bind alternatives in swap sets.
4. Import and validate one entire artwork-specific puppet in Adobe:
   rest pose, arrow press/release, knee bend, foot contact, dragging arms,
   face tracking, lip sync and trigger swaps. Only after that succeeds,
   automate retargeting using semantic layer paths and measured joints.
5. Add directional variants only when needed; each requires independently
   valid artwork and rig bindings, rather than stretching the frontal
   master or assuming five turnaround PNGs form a directional rig.

The experimental front-walk export remains separate from normal export.
Its archive validation is not an Adobe motion test. The reference audit is
read-only and does not modify artwork or the installed master.

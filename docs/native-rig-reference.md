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

## Adobe-corrected three-quarter reference (27 December 2026)

The user-adjusted Licensing Boss walk test has identical embedded PSD bytes
to the original test. Its native Walk settings were changed to armSwing 39,
hipSway 34, movementSpeed 0, pinFeet false, shoulderSway 0, start 1,
strength 74, strideLength 49 and toeBend 0. This is an in-place, shorter
stride reference, not a universal preset or a verified front-view setting.

Native Body binding order changed to Body, Left Leg, Right Leg, Left Arm,
Torso, Right Arm. Both legs now attach to B1/origin instead of the automatic
attachment. Left Arm uses Neo LeftHip as its attachment in this particular
saved file; do not copy this character-specific attachment into unrelated
rigs. The archive has no native trigger groups. Neutral mouth artwork exists,
but both blink layers and every alternate viseme are transparent.
Do not add triggers to those empty layers. A different view needs its own
opaque artwork and independently reviewed geometry.

The existing-puppet eye-trigger action operates on an uploaded copy without
retargeting artwork, mesh, Walk settings or other native bindings. It adds
only a root B/N eye swap set and two existing blink-layer trigger references.
It rejects absent or empty blink artwork, pre-existing triggers and
unsupported hierarchies. Adobe keyboard playback remains a manual test.

The optional Gentle Walk (in place) action applies only these nine parameter
values to a single existing native Walk behavior, verifies the active
native objects, and preserves all other archive bytes. It does not repair
hips, feet, layer order, or generate directional artwork. Use the corrected
puppet for its authored attachments; the preset alone is not a replacement.

## Filling missing facial artwork

Open Rig & face tools from the Studio homepage and choose an Adobe-exported
puppet. Inspect face slots to see existing native blink and viseme bindings,
their exact rectangle sizes and resting-reference crops. Existing nonempty
layers are protected. Transparent slots accept only matching-size PNGs with
alpha and nonempty artwork. The optional per-slot Generate local draft
button queues the installed ComfyUI Qwen workflow only when clicked. Drafts
are fit to the crop and edge-feathered for review, but must be explicitly
selected before export; identity, alignment and seam quality are not assured.

Export repaired puppet patches only the selected pixel channels in the
original embedded PSD, leaving its bounds, other artwork, merged resting
image, native log, refs, triggers, and all other archive data unchanged.
After filling both blink slots, select the new puppet and add B/N eye
triggers if wanted. No new hand layers, trigger groups or view-specific
rigs are invented. Adobe must still verify artwork visibility and motion.

### Reuse native puppet artwork in Neo Director

In Rig & Face Tools, select a supported Neo `.puppet` and choose **Add to Neo Director**, or import the puppet from Director's **Assets** tab. Its layered PSD is converted to a transparent resting image plus a compact atlas of the populated, bound blink and alternate mouth artwork. The content-addressed files live in the existing Director Assets library; the Adobe puppet is not edited. Selecting the character tile adds it to a scene, with existing layer positioning, keyframes, motion effects and recording. Audio-reactive mouth and automatic blink controls use the actual available patches, not Adobe's phoneme recognition. Empty slots remain empty and unsupported rigs are not guaranteed to import faithfully.

This is artist artwork reuse, not an implementation of the Adobe runtime. Native Walk, draggers, triggers and meshes are not played in Director; continue using Adobe for those and render footage there when needed. No external image generation is performed by importing.

### Director motion cues (experimental)

Reimport the corrected Adobe puppet to create a version-2 Director asset. Old static imports and saved projects remain available. A motion-labelled asset uses the original layered artwork and actual authored limb origins. The importer checks that recompositing the sprites reproduces the resting image; unsupported anatomy stays static. Both verified knee and ankle pairs are required to enable Walk. The older front master has arm origins but lacks the full leg coordinates.

Select a character in Layers. Choose an action and **Preview action**, or set it at the current scene playhead using **Set at playhead**. Walk loops until an Idle cue; a wave returns to rest after about two seconds. Q/E preview the left/right arm, W previews walking, and S previews idle while editing that character. Mirror view reverses the image, not a new camera angle. Use position keyframes for travel across the stage. Actions are stored per actor in the saved project. This is independent, experimental 2D motion: two-bone leg lengths are fixed, but mesh flex, occlusion, ground contact and playback quality must be checked visually. Adobe behaviors are not executed or modified.

### Reusable multi-view characters in Director

Import each reviewed, correctly rigged angle separately as a puppet. In Director's Assets tab, open **Build character view set**, assign the matching imported puppet to each available angle, review the thumbnails and save the set under the character name. At least two distinct puppet imports are required; incomplete sets are supported. Existing generated view references can be prepared using Rig & Face Tools, but unrigged reference pictures are not silently treated as animated puppets.

Choose the saved view-set tile to add one actor to a scene. In Layers, select a view to preview it, then **Set view at playhead** to save a scene-local cue. Use the action selector to set supported movements for that angle. All actor positions, scale, facial controls and project data remain associated with the single actor. A change of view uses the actual alternate artwork with the same stage height and floor anchor; this is a cut between angles, not a smooth 3D rotation. If the current angle lacks a requested motion, it stays idle rather than warping a front-facing rig or replaying an old gesture. Sets and projects are versioned separately and existing assets are not overwritten.

### Directional stage travel (experimental)

A walk-ready actor now exposes **Distance**, original artwork facing direction and **Walk left / Walk right** in Layers. Set the desired playhead time and distance in stage pixels, then choose a direction. A separate scene-local walking path is saved to the actor; it mirrors the actual artwork when necessary and determines travel speed from the authored thigh/shin lengths, stance duration and displayed actor height. The path eases in and out, stops at the destination (or scene end), and holds the resulting offset. Another action or view cue stops the path early; the next path starts from the prior accumulated offset. Paths can be removed without deleting the actor's other cues. Standalone in-place walking is still available.

For best results use reviewed three-quarter or side artwork facing right (or explicitly set the original artwork to left), keep the camera/actor scale stable during a path, and avoid combining travel with horizontal position keyframes. This is approximate 2D gait, not guaranteed foot planting or Adobe Walk. No generated artwork or original puppet files are modified.

### Universal gestures and reviewed pose artwork

Existing imported motion assets now expose Point / reach left and right when the actual shoulder, elbow and wrist positions are available. Both bones retain their lengths; the original hand art is used, so a pointing finger is not invented. On these rigs Wave also articulates the elbow; older rigs retain the shoulder-only gesture. Point holds until the next action, while Wave returns to idle after about two seconds.

For a genuine sitting, guitar, custom, pointing or waving pose, select the character and reviewed view in Layers, open **Attach pose artwork**, assign a transparent PNG and choose its height relative to the standing character. The image is trimmed to its transparent bounds and saved as a reusable, versioned pose asset for that specific rig/view. The actor's project captures the pose assignment; other actors can choose **Use library poses** to import the latest library version. A pose uses actual artwork at the same floor anchor, not a squashed standing rig. A replacement pose has no inherited standing-rig mesh, mouth overlays or blink effects. Wave still returns to idle; other pose triggers hold until Idle or another action.

Q/E preview wave, A/D preview reach, Z previews sit, G previews guitar, W previews walk and S previews idle where supported. Use Set at playhead to make it part of the film. No image generation is required; visual gesture and pose alignment still require review.

### Automatic rig preflight

The standalone exporter includes **Check source PSD** (no master required) and **Check fitted rig** (runs the exact current fit profile and optional Walk upgrade in memory). Export also checks the actual output automatically and includes findings in the existing copyable conversion log. Existing puppet checks include the same audit.

Checks include required Neo body layers and visible alpha, facial placeholders, identical neutral/alternate mouth pixels, identical separate eyeball/blink pixels, overlap and four-pixel proximity at the neck/shoulders/hips, approximate native limb origins and named joints against the artwork, native Walk tags, trigger references and actual available Director motion actions. Eyes embedded in Face Background are marked as not independently verifiable, not assumed missing. Missing or ambiguous features and seam risks are warnings, not a claim that the character is broken. A wholly transparent six-layer Neo body is blocked. Unsupported formats remain unverified instead of silently passing. Reports never guarantee successful Adobe playback and cannot prove absence of duplicate shoulders, clean motion or good lip-sync. No artwork or master rig files are changed by checking.

The production Licensing-Boss PSD has nonempty facial artwork but no solid-pixel overlap at its five torso seams. The corrected three-quarter puppet retains a native Walk structure and supports Director walking and reaches, but has empty blink and alternate mouth slots. These are measured conditions, not visual animation verdicts.

### Video timeline and project preflight

Director's Timeline tab contains the film scene strip and a scene-local list of character actions, view changes, walking paths, and camera/position keys. Filter by character, jump to any cue, move its time, or remove it without rebuilding the scene. Cue collisions are rejected. A first nonzero position key preserves the initial frame; saving or seeking through interpolated frames no longer overwrites the existing base frame. Use camera/position keys to retain position edits away from scene start.

**Check project** examines loaded media, unavailable rig/view/action/pose references, out-of-range cues, duplicate layer IDs, invalid transforms, background/Sid availability, interrupted paths, audio duration and browser encoder support before 1080p recording. Export runs the same check; errors block recording and warnings can be reviewed before proceeding. Reports are copyable. Scene duration determines the film length: shorter audio leaves a silent tail and longer audio is cut at scene end. **Fit final scene to audio** adjusts only the final scene after confirmation when shortening, without deleting out-of-range cues. This is a structural and browser capability check; real-time encoder output, frame quality and animation must still be confirmed by recording and reviewing a take.

### Recording and recovery

Director locks editing and project navigation while a take is starting, recording or finalizing. Duplicate recording requests are rejected. If the browser tab is hidden, an encoder fails, the user stops early or the upload size cap is approaching, the available take is marked partial; it is not represented as a finished film. The latest take remains available for review and local download, including when saving to TrueNAS fails. **Retry NAS save** retries the same unique take path; the server's immutable file rule prevents overwrites. A conflict after a retry is checked against the stored file length. The 1.2 GB NAS limit is enforced; an oversized take can still be downloaded locally. Keep the tab open and visible until recording finishes. Browser recording remains real-time and should be visually reviewed; these safeguards do not guarantee a playable file after an encoder failure.

### One-pass video production tools

Director now has **Actions**, **Audio**, **Script** and **Video** format controls. The reusable action sequences are checked against the exact selected actor/view at every cue; unsupported actions are rejected instead of deforming the wrong artwork. Select a character in Layers and choose an action sequence, or use Two-character greeting to schedule alternating waves on the selected actor and another compatible actor. Assign keyboard triggers or use the supplied defaults. Triggers preview actions or record cues at the playhead. Key mappings are saved locally and in project versions.

The Audio tab supports an optional master soundtrack plus scene-local voice and effects clips. Import a recording, choose the speaker (or sound effect), set its volume and attach at the playhead. Saved clips are reusable. Speech-assigned clips use their own live amplitude/spectral analyser to drive populated mouth artwork; timed dialogue captions can also select the speaker for a master soundtrack. The audio mix is sent to preview and to recording through a near-peak compressor. Clips and captions appear in the timeline and are persisted with projects. Audio clips are limited to 25 MB / 120 seconds each, 40 decoded assets or 256 MB decoded audio per session. The browser's heuristic is **not** phoneme-accurate speech recognition; missing mouth slots and unsuitable pose artwork remain rig limitations.

The Script tab assembles existing character assets into editable scenes, with validation before replacement. It uses a simple line format, no AI generation or transcription:

```text
SCENE Interview | 8
CAST A | exact imported library name or asset path | 650 | 64
CAST B | second imported character name or path | 1270 | 64
ACTION 0 | A | idle
ACTION 0 | B | idle
SAY 1 | A | 3 | Hello there!
SAY 4 | B | 3 | Hello!
# Optional: VIEW 0 | A | three-quarter
# Optional: AUDIO 1 | A | Audio/Clip_actual_saved_name.bin | 100
# Use - instead of a cast alias for a sound effect.
```

Use **Insert example using your characters** for actual available IDs and inspect saved audio paths in the script panel. Scene duration, positions, sizes, aliases, supplied angles and action support are validated. Text cues produce captions, not AI-generated speech; upload recorded dialogue separately or reference saved audio clips in the script. The current scene background is reused in generated scenes. Script builds replace the current edit after confirmation, retaining saved project versions and original assets.

Choose **16:9 · 1080p** or **9:16 · Shorts** at export. Shorts capture an actual 1080 × 1920 centre crop of the 1920 × 1080 stage. Dark preview guides mark the cropped-out artwork; captions are rendered within the selected frame, guides are not encoded. Review actor positions in every scene. Neither format automatically uploads to YouTube. The real-time browser recorder, Adobe import, visual rigging and actual speech timing require live testing.

### Walking and vocal motion refinement

Director walking now shares one stride distance between both legs, rather than deriving separate travelling speeds from unequal limb lengths. In the steady portion of a walk, the stance ankle's horizontal movement matches the stage translation and its vertical position stays at its authored ground line. Swing feet lift higher, both inverse-kinematic bone lengths are retained, the body lowers just enough to keep target ankles reachable, and upper-leg pixels taper into the undeformed hip attachment. Acceleration and deceleration still ease into/out of the gait; the solver is not a full contact/physics simulation. Existing arm gestures and native Adobe rig data are untouched. Uneven feet, occluded artwork and unsuitable limb cuts still require visual review.

The Director soundtrack and individual dialogue clips now use frequency bands defined in Hz, rather than sample-rate-dependent fixed FFT bin ranges. A short attack/release smoother, silence gate and minimum mouth-shape hold reduce rapid visual flicker. Seeking and stopping reset voice state. If the preferred viseme is absent, Director uses only a suitable available mouth patch or leaves the neutral face intact. A silent Director scene does not invent speech. This remains an audio-reactive heuristic, not phoneme recognition; missing mouth overlays on the corrected three-quarter artwork cannot be recovered by signal analysis.

At animated mesh boundaries, adjacent antialiased triangle clips overlap by approximately one screen pixel. This removes the pale seam grid seen on the corrected Licensing Boss trousers in offline renders, without changing joint positions or texture mapping. Original transparency is retained outside the sprites; any true gap in the source artwork still needs an artwork/rig fix.

### Lyrics-to-music-video projects

In Director, import a reviewed front-facing rig or a saved view set in Assets and load the song in Audio. Open **Lyrics**, select the singer, paste plain lyrics or import a TXT/LRC file, and use **Use soundtrack duration**. Optional intro/outro lengths, lines per scene, character scale, captions and alternation between voice-ready views control the generated storyboard.

**Preview scene plan** shows every section, clip start/end and total film length. Plain text is divided proportionally by phrase length and section breaks; it is an estimate, not a transcription or automatic alignment. Standard LRC timestamps, repeated timestamps, metadata and offsets are supported; timed blank lines mark silent gaps. LRC time is retained, with the chosen soundtrack length/outro defining the last boundary. Untimed and timed lines may not be mixed.

**Create music video project** replaces the current edit only after confirmation, keeps the soundtrack/library, and reuses the current scene background. Intro/outro scenes have neutral mouths; timed lyric cues select the singer even if captions are hidden. Reuse of a view set prefers a populated mouth view, with optional alternation only between voice-ready variants. The existing Timeline allows editing lyric text, cue start/duration and clip duration, and scene/camera tools still work normally. Project versions store the generated scenes and lyrics-editor draft. New assets are not generated and audio is not transcribed. Review timings and mouth quality with the actual song before exporting. Existing saved projects remain compatible.

## Portable Director projects

In Director, save via **Projects → Save & download package**. The ZIP includes
the current project, its referenced images, rigs, face/motion atlases, pose art,
saved view sets and audio (not the original Adobe puppet or the entire library).
Import via **Import project package**, then **Open version**. Identical assets
are reused (display-name differences alone are allowed for matching rig/view
manifests); conflicting assets are rejected without overwriting existing files.
Packages are limited to 300 MB unpacked, with checksums and safe-path validation.
This transfers editable Director projects, not Adobe-native rig behavior.

### Automated music videos

Director → Lyrics: choose a singer and optionally a second singer; load audio,
paste lyrics or import an LRC, and use the soundtrack duration. Preview the scene
plan before building. Two performers alternate lines (the assignment is editable
in the timeline; there is no automatic speaker recognition). Optional choreography
adds supported native gestures, alternating solo wide/medium shots, and a
stride-matched walk in a sufficiently long silent solo outro. The planner shrinks
resting artwork to fit portrait or landscape, and keeps portrait duets wide and
gesture-free to reduce collisions. It never invents a missing view or walk rig.
Build & export opens the existing project audit before recording, using the same
editable scenes, soundtrack and browser encoder. Review timing and visual
quality; untimed lyrics are estimates, and audio-driven mouth shapes are heuristic.

### Experimental guitar performance

A reviewed Director rig with separate left/right leg layers, both authored
shoulder/elbow/wrist chains, a single static upper-body layer, and reachable
instrument targets exposes **Guitar performance (experimental)** in Layers /
Actions. Use the three-quarter Licensing Boss walk-ready rig. Set the Guitar
action at the playhead, or apply the guitar sequence / G keyboard trigger.
Existing attached guitar pose artwork retains priority. The fallback native
performance uses the Sid technique of keeping the feet planted, pivoting the
upper body, and animating separate arms around a procedural guitar prop. Facial
patches follow the upper-body transform. Strumming is timed, with subtle audio
energy-driven sway; it does not analyse chords or play guitar audio. The
rest-pose hands are not a true grip and elbows and shoulders can show seams;
prepared guitar-holding artwork would improve realism. Adobe export is unchanged.

### Prepared front guitar pose

For higher quality, use a transparent image of the character already holding
the guitar. Attach it as the Guitar pose. In **Prepared guitar movement** enter
reviewed hip, neck, strumming elbow and hand positions (x,y percentages of that
cropped PNG) and enable animation. The project preserves these landmarks.
The engine rotates a rigid hand/cuff region around the authored elbow. The
rest of the instrument, torso and feet are left at their original size and
position; there is no full-body sway mesh for a flattened guitar pose.
Existing projects use this behavior automatically, and the articulated
standing-rig guitar action is unchanged. Prepared pose art uses no facial
overlays by default. With a flattened image a small transition around the
hand can still affect nearby strings or hardware; independently layered arm
and unobstructed guitar artwork are needed to remove that limitation. No music is generated.

For a prepared guitar pose, **Mouth x,y,w,h %** is optional. Enter a reviewed
rectangle in the cropped pose's coordinates, with the lower edge above the
neck. If the character's audio-reactive mouth is enabled, the Director blends
the existing face atlas into that rectangle before applying the performance
mesh, so the face and head move together. No rectangle or no detected voice
means the unmodified pose. This is the existing approximate spectral speech
animation, not phoneme recognition; preview the mouth fit for each pose.
Automatic blink now uses a shared per-character seeded schedule in the Studio
preview and Director. Blinks occur at varied intervals of about 2–6 seconds;
each actor gets an independent sequence and film playback is repeatable.
The existing Auto Blink checkbox disables the behaviour. Characters with
existing blink artwork work automatically. A replacement guitar pose requires
reviewed eye rectangles (left/right x,y,w,h percentages) to map existing
closed-eye art safely; missing rectangles leave the original eyes unchanged.

### Automatic idle movement in Director

Standing rigged characters automatically have gentle breathing and weight shift
with independent timing. Toggle **Auto idle movement** per character in Layers;
the existing **Body motion** slider sets the intensity (0 disables it). The
face and body share the same transformation, with the lower body held still.
This also works on rigs without authored limb motion. Walk, guitar, other
explicit actions, attached pose artwork, and custom layer movement take priority.
It is a subtle raster deformation, not a native Adobe skeleton animation.

### Prepared singing pose

Attach a transparent character already holding a microphone in the **Sing /
microphone pose** slot. Enable **Animate this pose**, enter its reviewed neck
and mouth rectangle (and optional eye rectangles), and assign the Sing action
(default keyboard trigger V). The Director composites the character's existing
mouth artwork before applying the planted-foot idle motion, keeping the
microphone and gripping hand together. Where available, the closed-mouth
slot is used in pauses. As with all audio-reactive mouth animation, a solo
vocal track is preferable to a full music mix; this is not phoneme analysis.

### Existing animated video scenes

Director's Scenes tab accepts MP4 and WebM as well as still backgrounds.
Video clips are stored as immutable Scenes assets and included in project
packages. Source clip audio is muted: upload the continuous song separately
through Soundtrack, avoiding double playback. The scene length defaults to
clip duration; extending it holds the final frame. Shortening the scene
trims playback. A clip begins at its own zero timestamp and follows the
film playhead. Set portrait format for vertical footage to preserve framing.
Existing puppet layers and caption cues can be added over these clips,
but characters already rendered into a clip cannot be independently rigged
without separate artwork. Browser playback and real-time export depend on
the browser's video decoding support and performance.

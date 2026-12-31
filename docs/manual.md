# Neo Puppet Studio — Manual

*For Christian / Neo Productions. This describes the dev build in this repo
(`~/neo-development/Neo-Puppet-Studio` on TrueNAS). Production is a separate
deployment; nothing here changes it. Where a feature is v1 or not yet wired
into `app.py`, it says so plainly.*

---

## 1. Overview

Neo Puppet Studio turns your clay characters into animated puppets and
finished videos, all on your own TrueNAS server — no paid generation
credits for the local pipeline.

| Page | What it's for |
|---|---|
| `/` — Puppet Studio | Import a character PNG, fit/rig it, voice & face, export PSD/.puppet, Prepare Character (n8n), Universal Auto-Rig |
| `/director` — Director | Build scenes/shots on a timeline, script & lyrics tools, record/export video, Animate Draft/Final, server render |
| `/series` — Series manager | Characters, locations and episodes per series (Sid Victorious is seeded) |
| `/recordings` | Saved/exported videos: play, rename, trash/restore, download |
| `/characters` | Prepared cast: download PSD / cutout PNG / original |
| `/builder` | Scene Builder: ComfyUI pose/view generation from a reference |
| `/rig-export` | Master-rig fitting/export tools, native Walk checks |
| `/integrations` | Drive import queue + n8n webhook wiring *(page + backend built; route wiring pending — see §11)* |
| `/manual` | This manual *(route wiring pending — until then read `docs/manual.md` in the repo)* |

Under the bonnet:

- **Studio/Director** run in the browser; projects, assets, scenes, audio
  and exports are saved to the server data dir (`NEO_DATA_DIR`, the
  container's `/tmp` volume in the dev compose file) under `Assets/`,
  `Scenes/`, `Projects/`, `Audio/`, `Exports/`, `Characters/`, `Series/`.
- **ComfyUI** (local, on the RTX 4070 Ti) does pose/view generation,
  SDPose keypoint detection for auto-rigging, and Wan 2.2 scene animation.
- **n8n** runs the existing character-preparation workflow (cutout → PSD),
  called back via `/finish-character` (§11).
- **ffmpeg** on the server stitches animated scene clips + soundtrack for
  server renders (§6).

**Security note up front:** the server has **no user authentication**.
Keep it on your LAN/Tailscale only; never port-forward it to the internet.
Anyone who can reach it can upload, trigger webhooks and download exports.

---

## 2. Quick start

1. Open Puppet Studio (`/`). **Import PNG** — a full-body character on a
   plain/transparent background works best (A-pose reference if you have
   one).
2. Pick a fit profile (start with **Standard fit**), check the preview,
   adjust face/voice if needed, then **Create Rigged Puppet** /
   **Export PSD**.
3. Or skip manual fitting: **Universal Auto-Rig** (§7) imports the PNG and
   builds the whole puppet — layers, joints, triggers — locally.
4. Open **Director** (`/director`), add scenes and characters, set shot
   lengths, add audio, preview, then **Export video** (browser) or
   **Render on server** (ffmpeg, §6).
5. For a music video: Director's **Lyrics** tool builds the scene plan
   from the song; **Animate scene · Draft/Final** (§5) animates stills
   with Wan 2.2 on the server GPU.
6. Finished videos land in **Recordings** (`/recordings`).

Dev deployment (isolated test instance, not production):
`docker compose up --build` serves on `localhost:31048` by default
(`NEO_BIND_IP` / `NEO_HOST_PORT` in `.env`). Configure `COMFYUI_URL`,
`N8N_WEBHOOK_URL`, `PHOTOCRAFT_URL` in `.env` (see `.env.example`).

---

## 3. Puppet Studio (`/`)

- **Import PNG** brings in character artwork. With **Auto-generate 5 views
  on import** ticked, ComfyUI generates front/quarter/profile views
  (Character view previews) for voice-ready angle changes in Director.
- **Delete a character:** the **×** button beside each name in the
  Character library (left panel) asks for confirmation, then removes
  that character's prepared files, generated views and browser import.
  Projects are kept, and any asset still used by a project is kept.
- **Fit profiles:** Standard, Shared body, Proportional, Master anchored,
  plus Raw layer preview / Export preview to inspect before committing.
  Fitting maps your artwork onto the master rig's layer hierarchy so the
  native rig (handles, tags, behaviours) is retained.
- **Voice & face:** add MP3/WAV/MP4 audio; the mouth follows the audio
  (sensitivity slider), blink can be Auto, and mouth width / eye radius
  are adjustable (**Adjust face**, **Restore face**).
- **Rig controls:** joints/parts overlay, **Auto-fit again**,
  **Smart auto-detect**, pose test sliders (arm swing, head tilt, leg
  swing). Check the character stays *grounded* — feet planted, no
  floating — before exporting.
- **Save/Open project**, **Preview**, **Save pose PNG**.
- **Prepare Character / Prepare cast:** sends original + cutout + PSD to
  the n8n workflow (§11); finished characters appear under
  **Prepared files** (`/characters`) and in Director's cast.
- **Export PSD** gives a layered PSD (Adobe Character Animator naming:
  `+Head`, `Body`, mouth visemes `Neutral`…`W-Oo`, `+Right Arm`,
  `+Left Leg`, eyes/blinks) for Character Animator or PhotoCraft.

**v1 honesty:** fitting quality depends on the source artwork and how
close its proportions are to the master. Always eyeball joints, facial
alignment and triggers in the preview/PSD before recording.

---

## 4. Director (`/director`)

Director is where scenes become a film:

- **Scenes & shots:** add scenes (background still or clip), place
  characters, set each shot's length in seconds on the timeline strip,
  reorder shots. Formats: landscape 1920×1080 and portrait (vertical
  Shorts) — build portrait natively, don't just zoom a landscape frame.
- **Actions/poses:** per-character timed actions (idle, wave, point,
  walk, sit, guitar, sing…) with keyboard cues while recording
  (Director keys: `Q`/`E` wave, `W` walk, `S` idle, `A`/`D` point,
  `Z` sit, `G` guitar, `V` sing — these are Director's own keys, different
  from the exported puppet's trigger keys in §7).
- **Record / Export video:** plays the timeline and exports 1080p in the
  browser; saved takes appear in **Recordings**.
- **Project bundle:** export/import a `.neo-project.zip` to move or back
  up a whole project (assets + project JSON).
- **Animate Draft/Final** and **Render on server**: §5–§6.

### Script editor

Write the film as text, then **Check script** → **Create film from
script**. **Insert example using your characters** gives a working
template with your cast names filled in.

```
SCENE Opening | 8
CAST Boss | exact character library name | 960 | 64
ACTION 0 | Boss | idle
SAY 1 | Boss | 3 | Hello!
AUDIO 0 | - | Audio/Clip_example.bin | 80
VIEW 2 | Boss | quarter-left
```

- `SCENE name | seconds` — starts a scene (max 60 scenes).
- `CAST alias | library character | x | size` — aliases must be unique;
  the character name must match the library exactly (Check script lists
  the valid names/paths if you get it wrong).
- `ACTION time | alias | action` — timed action cue.
- `SAY time | alias | duration | text` — dialogue; must fit inside the
  scene.
- `VIEW time | alias | view` — switch character view (front/quarter/…).
- `AUDIO time | alias or - | Audio/Clip_….bin | volume %` — saved audio
  clip; `-` means scene-level (music), an alias ties it to a character
  (voice, drives their mouth).

### Lyrics / music-video tool

Paste plain lyrics or timestamped LRC (`.txt`/`.lrc` file load supported),
mark `[Verse]`/`[Chorus]` headings, load the soundtrack, set
intro/outro lengths, lines-per-scene grouping, caption size, and toggles
for lyric captions, alternate voice-ready views, automatic gestures,
automatic camera shots, and walk-in during a silent solo outro.
**Preview scene plan** first, then **Create music video project** or
**Build & export**. Plain (untimestamped) lyrics use *estimated* phrase
timing — check sync against the song and nudge; LRC timings are exact.
Keep the original song as the soundtrack so mouth/guitar movement stays
in sync with it; do lip-sync finishing last, once all scenes exist.

### Voice

- **Audio-reactive mouth:** a character with voice audio (script `AUDIO`
  tied to their alias, or Studio's Voice & face) moves its mouth from
  the audio's energy/frequency bands, picking viseme shapes
  (ah/oh/w-oo/ee/l/m with fallbacks). This is signal-driven, **not**
  speech recognition — it looks right for singing/talking but won't match
  every phoneme. Sensitivity is adjustable; silence closes the mouth.
- **Sing mode** + lyrics captions cover the music-video case.
- Record voice lines as clean WAV/MP3, one line per clip, and reference
  them from the script so timing is repeatable.

### Combined puppet

A "combined" puppet is one exported puppet containing the full standard
set — head directions, expressions, arm poses, props, sit, blink — wired
to trigger keys (§7), instead of separate files per pose. Universal
Auto-Rig exports this by default. In Character Animator (or any trigger
player) one puppet then performs the whole scene from the keyboard.
**v1 honesty:** some variant layers (expressions, head turns, mic/pint/
phone props) are generated placeholders from the resting artwork — the
trigger wiring is real, but replace those PSD layers with proper artwork
for final quality.

---

## 5. Animate Draft / Final (Wan 2.2, local GPU)

In Director's scene-animation panel: pick a saved still
(`Assets/<name>.png`, or **Use current scene still**), write the motion
prompt, name the job (e.g. `scene_5`), set seed, optionally tick
**RIFE ×2** (frame interpolation, smoother) and **Upscale 1080×1920**,
then:

- **Animate scene · Draft** — Wan 2.2 TI2V-5B, 544×960, 81 frames @24fps,
  20 steps. Fast preview to check composition/motion. Use Draft to
  iterate; don't burn Final renders on unproven shots.
- **Animate scene · Final** — Wan 2.2 I2V-A14B (high/low-noise pair) +
  Lightning LoRAs, 8 steps, same base size. Slower, better motion/detail.

Jobs queue on ComfyUI; status polls in the panel; finished clips save to
`Scenes/<name>.mp4` and can be dropped into the current scene
(**Use in current scene**). Short shots (5–7 s) work far better than long
ones — split a scene rather than stretching a clip. Prompt for grounded
feet and a locked camera unless movement is the point; the built-in
negative prompt already fights floating/morphing/extra hands/Santa hat,
but check every clip for those faults before it goes in the timeline.

**v1 honesty:** 544×960 native (upscale is a lanczos resize, not true
detail), one clip at a time on the GPU, and Wan can still morph hands/
props on busy prompts. Draft first, always.

---

## 6. Server render (ffmpeg)

**Render on server** in Director saves the project and queues an ffmpeg
render: shots that reference animated scene clips (`Scenes/*.mp4|webm`)
are trimmed/padded to their shot lengths, scaled/cropped to the chosen
format (portrait 1080×1920 or landscape 1920×1080), concatenated, and the
project soundtrack laid over the top. Output MP4 lands in `Exports/` and
appears in **Recordings** with a download link. Job status:
`queued → rendering → done/failed` (`/render-jobs`, `/render-status?id=`).

**v1 honesty:** server render only stitches *scene clips* + soundtrack.
Puppet/layer/camera animation that exists only in the browser Director
is **not** rendered server-side — export those takes in the browser
(**Export video**) or animate the stills (§5) so they become scene clips
first. A project with no scene clips is rejected with a clear error.

---

## 7. Universal import + trigger key map

**Universal Auto-Rig** (Studio) imports a full-body character PNG and
does everything locally: alpha cutout cleanup → SDPose keypoint detection
(ComfyUI) → anatomical joints from the detected skeleton (never fixed
fractions) → segmented layers with seam overlap → symmetric handles/tags
→ PSD + `.puppet` + report + joint diagram, on a 2× export canvas so the
puppet isn't pixelated at scene scale. Exports land in `Exports/`.

Views matter:

- **front** — idle/talk puppet: dragger, blink, lip-sync, full trigger
  set below. **No Walk behaviour** (walking from the front looks wrong).
- **side-left / side-right** — profile puppets carrying the native Adobe
  **Walk** behaviour + tags; walk with Left/Right arrows.

Import a clean full-body PNG (whole character visible, arms/legs not
crossed over the torso). Low keypoint confidence is reported, not hidden
— if SDPose can't see a limb, fix the artwork rather than forcing it.

### Trigger keys (exported front puppet)

| Key | Action | Key | Action |
|---|---|---|---|
| `1` | Head: Frontal (default) | `G` | Angry expression |
| `2` | Head: Quarter Left | `H` | Happy (+ smile mouth) |
| `3` | Head: Quarter Right | `O` | Shocked expression |
| `4` | Head: Profile Left | `K` | Sarcastic expression |
| `5` | Head: Profile Right | `M` | Hold Mic |
| `6` | Head: Up | `U` | Hold Pint |
| `7` | Head: Down | `P` | Hold Phone |
| `Q` | Wave | `S` | Sit |
| `A` | Point Left | `B` | Blink (closed eyes) |
| `D` | Point Right | `N` | Open eyes |
| `T` | Thumbs Up | `V` | Reset arms/expression/legs |
| | | `←`/`→` | Walk (side puppets only) |

One trigger per group shows at a time (head direction, left arm, right
arm, expression, legs, eyes); `V` resets to rest. Note `A`/`D` point
*across* (character's arm vs viewer's side) — check on screen, it reads
correctly in performance.

---

## 8. Series manager (`/series`)

Series data is JSON manifests in the data dir
(`Series/<series-id>/series.json`, `characters/<id>.json`,
`locations/<id>.json`), so it persists across redeploys and is easy to
back up/diff. **Sid Victorious** is seeded on first use — cast (Sid,
Sharon, Daz, Chardonnay, Tyler, Barry, Councillor Pritchard, Big Dave,
Buster), 16 Grimlington locations, and the 10-episode list — and seeding
never overwrites your edits. Add/update/delete characters and locations
from the page (name, role, description). Keep descriptions as the design
source of truth (e.g. Sid: clay look, long face, big nose, spiky blond
hair, Union Jack leather jacket; **Santa hat is the Christmas variant
only** — sitcom Sid has no Santa hat unless you say so).

API: `GET /api/series`, `GET /api/series/<id>`,
`POST /api/series/<id>/characters|locations` (+ `/<item>/delete`).

**v1 honesty:** one seeded series in the UI, text manifests only — it
doesn't yet drive Director casting or hold artwork; it's the bible/
roster layer. Full background: `docs/sid-victorious-bible.md`.

---

## 9. Workflow: “Bring Back the 90s” (music video)

1. **Assets first:** younger-Sid stills per scene (lyric order), the
   original song as soundtrack. Keep scenes in lyric order; lip-sync
   finishing comes last, after every scene exists.
2. **Lyrics tool:** load song + lyrics (LRC if you have timings), set
   intro/outro, preview the scene plan, create the portrait project.
   Neo intro built natively for vertical at the start; outro says
   **COMING SOON** and points to **@neoproductionsmusic**.
3. **Animate:** each scene still → **Draft** first (check grounded feet,
   guitar/mouth sync potential, no extra hands, no Santa hat), then
   **Final** for keepers. Split long scenes into 5–7 s shots; name jobs
   `scene_5`, `scene_5b`, … so the timeline order is obvious.
4. **Assemble:** shots in lyric order at their true lengths against the
   song; captions on; gestures/camera only where they help.
5. **Render:** **Render on server** (portrait) once every shot is a scene
   clip; check the export in Recordings start-to-finish for sync drift.
6. **Shorts:** cut vertical Short versions from the finished scenes
   (native vertical framing, intro built for the format).
7. **Save everything** to Drive under
   `Neo Productions / Sid Victorious - Bring Back the 90s` as you go —
   scenes, cover, Shorts — so a limit/crash never strands finished work.
   Use the Drive manifest (§11) to verify what's on the server vs Drive.

Known state to respect: scenes 1–4 + outro + cover + two Shorts exist;
scene 5 needs a redo (previous attempt was floaty) at higher resolution
once the GPU unlock question is settled (§12). Missing verses first,
chorus hand-fix last.

---

## 10. Workflow: sitcom episode

1. **Series page:** confirm cast/locations for the episode; add any new
   character/location with a tight description (design drift starts
   here — pin it down in text).
2. **Characters:** Universal-import each cast member (front puppet for
   dialogue scenes; side puppets only for walk-on/walk-off shots).
   Replace placeholder expression/prop layers with real artwork for
   close-ups.
3. **Script:** write the episode in the script editor — cold-open joke
   inside 12 seconds, `SAY` lines timed to recorded voice clips,
   `ACTION`/`VIEW` cues for gestures and angle changes. Check script,
   fix cast names, create the film.
4. **Voice:** record lines clean, one clip per line; tie each `AUDIO`
   cue to the speaking alias so mouths move for the right character.
5. **Scenes:** location backgrounds from the series list (living room =
   rant HQ, Crown & Crisis = war council, council offices = Pritchard…).
   Keep characters grounded; sitcom blocking reads better static-camera.
6. **Export:** browser **Export video** for puppet-performance takes;
   server render only if shots are pre-animated clips. Landscape
   1920×1080 for episodes (5–8 min), portrait Shorts cut from scenes.
7. **Archive:** project bundle + exports to Drive; update the series
   episode list.

---

## 11. Drive & n8n integrations (`/integrations`)

Backend: `integrations.py` (`Integrations(work)`), page:
`templates/integrations.html`. **Wiring status:** the class, page, tests
and this manual are built; `app.py` route wiring is a small follow-up
(the exact routes are listed in the `integrations.py` header). Until
then, the existing Prepare flow (env `N8N_WEBHOOK_URL`) is unaffected.

### Google Drive import — manifest queue, no credentials

Neo Studio **never holds Google credentials** and cannot download from
Drive itself. Instead:

1. Get a manifest JSON listing the files — produced by the existing
   Muse Google Drive connector, or written by hand:

   ```json
   {"source": "google-drive",
    "folder": {"id": "…", "name": "Neo Productions/Sid Victorious - Bring Back the 90s"},
    "folders": [{"name": "Scenes"}],
    "files": [{"id": "…", "name": "Sid.png", "mimeType": "image/png",
               "size": "123456", "path": "Characters/Sid.png"}]}
   ```

2. Paste/load it on `/integrations` → **Validate & queue import**.
   Validation rejects traversal paths, unsupported types, duplicates,
   oversize manifests — and any credential fields (tokens/passwords/
   keys) outright. Each file gets a suggested target
   (PNG/JPG/WebP/PSD/.puppet → `Assets/`, MP4/WebM → `Scenes/`,
   MP3/WAV/M4A/OGG → `Audio/`, JSON/TXT/LRC → `Projects/`, ZIP →
   `Imports/`) with a Studio-safe filename.
3. Download the actual files via the **Muse Google Drive connector**
   (ask Muse to fetch the folder) or **manually from Drive**, then
   upload in Studio/Director.
4. Re-submit the manifest: items now on the server flip to
   `already_present`; anything still `awaiting_download` is your
   remaining shopping list. Job history/status persists in
   `Integrations/jobs.json` in the data dir.

### n8n webhook

- **Save webhook URL** on `/integrations`: stored in
  `Integrations/config.json` in the data dir, shown only masked (the
  full URL can act as a secret). Empty = clear, falling back to the
  `N8N_WEBHOOK_URL` environment variable. Note: the existing
  `/prepare/…` flow in `app.py` still reads the env var directly until
  the parent wiring points it at this config — keep both set to the
  same URL meanwhile.
- **Test ping** posts `{"event":"neo.ping",…}`. Make the n8n workflow
  branch on `event` first so a ping never starts prepare work.
- **Trigger prepare job** posts
  `{"event":"prepare-character","job":"<id>",…}` — the same shape the
  Prepare flow sends. n8n writes `Puppet.psd`/`Cutout.png` for the job,
  then calls back **`POST /finish-character`** with header
  `X-Character-Job: <job>`; that callback already exists in `app.py`
  and validates the PSD layers/canvas before marking the character
  ready. Nothing new to build on the n8n side for the callback.
- Every test/trigger/import is recorded as a job with status
  (`sent`/`failed`/`awaiting_download`/`already_present`/`done`),
  HTTP status and a short response snippet — never the webhook URL.

API for wiring: `get_config()`, `set_config(dict)`, `test_n8n()`,
`trigger_n8n(job_or_dict)`, `drive_manifest_import(manifest)`,
`list_jobs(kind=None)`, `status(job_id=None)`, `update_job(id, status)`.

---

## 12. Troubleshooting

**Walk doesn't appear / character won't walk.**
Walk must live on the **root** puppet object — a nested Walk behaviour
never shows in Character Animator's behaviour list. Front puppets have
no Walk by design; use a side-left/side-right export and Left/Right
arrows. If export reports “Walk already present on root” or “Expected a
unique native root”, the template puppet is malformed — re-export from a
clean master instead of stacking upgrades. Eye Gaze / Handle Fixer on
the root are stripped on export (they read as rigging faults); don't
re-add them.

**Skin warp errors on import** (“skin layer should warp with parent —
promote to …”).
Skin layers inside a limb must keep `_warpWithParent = true`; turning it
off to stop stretching breaks Character Animator import. Fix stretching
with sticks/handles and seam overlap, not by unwarping skin. If you
hand-edited the PSD/puppet, re-run Universal import from the PNG and
compare.

**Santa hat appearing where it shouldn't.**
The Sid reference's Santa hat is the **Christmas variant only**. Sitcom/
music-video Sid has no Santa hat unless Christian says so. The Wan
negative prompt already includes “Santa hat”; if it still appears, the
source still probably has it — fix the still (or use the Christmas room
scene deliberately), don't fight it in the prompt alone. Same for any
design drift: correct the reference, regenerate.

**Lip-sync out of sync.**
Use the *original song* as the soundtrack and keep shot lengths true to
the lyric timings (LRC over estimated plain-lyric timing). Mouth motion
is signal-driven, not phoneme-perfect: check sensitivity (too high =
flapping on guitar/drums; too low = closed mouth on quiet lines), tie
voice `AUDIO` cues to the correct alias, and finish lip-sync last once
all scenes exist — re-timing scenes afterwards breaks it again. In Wan
clips, sync comes from shot placement against the song, not from the
clip itself.

**Floating / floaty character.**
Ground the feet in the still (contact shadow, feet on the floor line),
prompt a locked camera and planted feet, keep shots short. Reject
floaty Drafts — Final won't fix physics, it'll just render it prettier.

**Extra hands / morphing.**
Shorten the shot, simplify the prompt (one action), keep hands away from
face/guitar neck in the still, change seed. It's a known Wan failure;
budget a retake rather than accepting it.

**GPU / VRAM (ComfyUI slow, OOM, jobs stuck).**
One GPU job at a time — Draft/Final, view generation and SDPose all
share the 4070 Ti's 12 GB. Final (A14B pair) is the heavy one; if it
OOMs, close other GPU work, drop RIFE/upscale, and stay at 544×960.
Check `COMFYUI_URL` is set and ComfyUI is actually up before blaming
Studio (“Local ComfyUI unavailable” = config/connection, not your
artwork). The Zagitta GPU unlock was inactive after the TrueNAS update
(stock FP16/BF16 ≈ 72.8/82.2 TFLOPS vs ≈136/139 unlocked): reboot
selecting the GPU-unlock boot option, then re-benchmark before judging
render times or redoing scene 5 at higher resolution. Don't reboot or
change GPU allocation mid-render/mid-migration.

**Prepare Character fails (“Check n8n and input PNG / PSD”).**
n8n unreachable, wrong `N8N_WEBHOOK_URL`, workflow inactive, or the PSD
didn't pass validation (missing `+Head`/`Body`/viseme/arm/leg layers or
canvas mismatch). Test ping on `/integrations` (once wired), check the
n8n execution log, confirm the workflow calls `/finish-character` with
the exact `X-Character-Job` header value it received.

**Server render rejected / missing shots.**
Only shots referencing `Scenes/*.mp4|webm` clips render server-side;
puppet-only shots are skipped, and zero clip shots = error. Animate the
stills first (§5) or export in the browser.

**Uploads rejected (413/400).**
Size limits and free-disk checks are enforced (keep >1 GB free in the
data volume); PNG uploads must really be PNGs; project JSON must parse.
Filenames for library assets must fit `[A-Za-z0-9_-]{1,80}.ext` — the
Drive manifest tool already maps names into that shape.

---

## 13. Safety & backups

- **No auth:** LAN/Tailscale only, never public. The n8n webhook URL is
  a secret — it's masked in the UI and kept out of job records; don't
  paste it into chats/docs. No Google credentials are stored anywhere
  in Studio; Drive access stays with the Muse connector / your browser.
- **Back up the data dir** (`Assets/ Scenes/ Projects/ Audio/ Exports/
  Characters/ Series/ Integrations/` + `MasterRig.puppet`): it's the
  whole studio. Project bundles (`.neo-project.zip`) back up single
  projects; finished work also goes to Drive under Neo Productions as
  you go.
- **Dev vs production:** this repo/compose instance is for development
  (isolated volume, localhost bind by default). Production migration
  needs backup + verification of the existing volume first
  (`docs/MIGRATION.md`); never point dev at the production data dir.
- **Before big changes:** snapshot/export, note the current
  `MasterRig.puppet` hash (`/rig-master-status`), and keep the previous
  export until the new one is verified in Director/Character Animator.
- **Generation budget:** local Wan/ComfyUI work costs time/GPU, not
  credits — but cloud generation elsewhere has limits that retakes burn
  fast. Draft-first locally; save finished scenes immediately.

---

## 14. v1 limits (honest list)

- `/integrations` + `/manual` routes and the integrations API still need
  the small `app.py` wiring listed in `integrations.py`; Dockerfile will
  also need `integrations.py` added to its COPY list at that point.
  (Deliberately not done in the change that added these files.)
- Drive import queues and tracks files; it does not download them
  (no credentials by design — connector/manual upload moves the bytes).
- The saved n8n webhook URL doesn't yet drive the existing
  `/prepare/…` flow, which reads `N8N_WEBHOOK_URL` from the environment.
- Server render stitches scene clips + soundtrack only; browser puppet
  performance isn't rendered server-side.
- Animate Draft/Final is 544×960 native, single-GPU, short shots;
  upscale is resize-only; hands/props can still morph.
- Universal-import variant artwork (expressions/head turns/props) is
  placeholder-generated; wiring is real, artwork may need replacing.
- Mouth movement is audio-signal-driven, not speech recognition.
- Series manager is a text bible/roster; it doesn't drive casting yet.
- No user authentication anywhere. LAN/Tailscale only.

## 15. Voicebox and VoiceStudio (custom voices)

- Voicebox http://192.168.1.177:31031/ Qwen3-TTS design+cloning GPU. Neo /voice creates cast profiles Sid/Sharon/Daz/Chardonnay/Tyler/Barry/Pritchard/Big Dave; Buster silent.
- Clone: add clean 10-30s reference sample + exact transcript to profile in Voicebox, only voices you own/have permission for.
- Existing: Northern Satire Narrator (designed), Jame O`brein (cloned).
- VoiceStudio http://192.168.1.177:3900/ healthy, API key required; Neo uses Voicebox primary.
- Script Build+synthesise writes wav, Director Clip bin, timing/viseme JSON.

## 16. Auto mouth rig (`/mouth-rig`)

Replaces LatentSync-style lip-sync for clay characters: instead of regenerating
the face (which made mouths float and Barry's eyes morph), a parametric clay
mouth is placed on a tracked face anchor and cannot drift off the head.

- Pick a scene clip (`Scenes/`), dialogue audio (`Audio/`, wav preferred — its
  energy gates mouth openness) and a reference still (`Assets/`).
- **Auto-detect anchor** estimates mouth/eyes from the still (skin-tone
  clustering; clay faces defeat normal detectors, so confidence is modest).
  Always check the red marker sits on the mouth; click the still or use the
  X/Y sliders to nudge. Manual anchor always wins.
- **View**: front, three-quarter, profile-left or profile-right. Profile
  mouths are wedges at the face edge — use them for side-on shots. If a
  character turns during a clip (Barry scene 2), split into two segments.
- **Blink overlay** draws closed-eye sprites on a natural blink cycle.
  **Stabilise eyes** replaces the eyes entirely with clean clay eyes — use it
  when the Wan clip morphs the eyes.
- Visemes (closed/open/O/teeth/smile/rest) come from the dialogue text timed
  across the line and gated by real audio energy, smoothed to avoid popping.
- The original mouth is covered by a skin-toned patch sampled from the cheek
  each frame; the anchor is tracked frame-by-frame with a fixed eye/nose
  template that is never updated, so a moving generated mouth cannot drag it.
- API: `POST /mouth-rig` (spec JSON: shots + segments with anchors/lines),
  `GET /mouth-rig/status?id=`, `GET /mouth-rig/jobs`,
  `POST /mouth-rig/detect` `{asset}`. Output lands in Exports / Recordings.
- Limits v1: one anchor per character per segment; head scale changes
  (push-ins) are tracked for position, not mouth size; very small faces
  (background characters) get simple mouths.

## 17. RGB MoCap (separate TrueNAS app)

toyxyz RGB MoCap runs as its own TrueNAS custom app **rgbmocap** (not part of
Neo Studio). Open it from TrueNAS Apps → Web UI:
http://192.168.1.177:31049/ (noVNC desktop; the Qt app auto-starts).
Data lives in `/mnt/APP_POOL/rgbmocap` (repo in `app/`, projects in
`projects/`); the container is Ubuntu 24.04 with GPU passthrough.

- Film yourself (fixed camera, whole body in frame), open the clip in the
  desktop app or use the CLI inside the container:
  `RGBMoCapCLI.sh reconstruct <clip> --model gvhmr --project <folder>`
  then `correct`, then `export` for BVH/FBX (Blender 4.5 is installed).
- CLI via SSH: `sudo docker exec ix-rgbmocap-mocap-1 bash -lc 'cd /rgbmocap/app && HOME=/rgbmocap/home ./RGBMoCapCLI.sh ...'`
- Installed 2026-12-31: runtimes for ExMR/FlowHMR/GVHMR + Blender, and public
  models for GVHMR (YOLO, HMR2, ViTPose, FootMR, HandFlow, HaMeR, FlowHMR,
  ExMR, Sapiens2, RIFE).
- **Licence-gated, Christian must download manually** (free provider account +
  accept terms, then Model Manager → Import): SMPL-X Neutral (GVHMR/ExMR),
  AMASS SMPL-H Neutral + MANO Right (FlowHMR), SAM 3D Body + MHR
  (FlowHMR/ExMR), VGGT-Omega 512 (gated Hugging Face). SMPL/SMPL-X/MANO terms
  are non-commercial — check before using output in monetised videos.
- PVA-Net (`pvanet.pt`) is public but its Google Drive file is currently
  quota-limited; retry Model Manager download later.
- Resource Safety is OFF in `app/config/local.json` because the server's ZFS
  ARC leaves <4 GB "available" RAM and the app otherwise stops every job;
  automatic batching/Low Memory/OOM recovery still apply.

## 18. Web UI portals — standing rule (added 2026-12-31)

**Every TrueNAS app installed or built on this server must have a working Web UI portal in Apps** (the "Web UI" button), pointing at the app's main web endpoint, verified with a live HTTP check before the work is reported done. This applies to all future apps, not just existing ones.

- Custom (compose) apps: include an `x-portals` entry in the app config, e.g. `x-portals: [{name: "Web UI", scheme: "http", host: "192.168.1.177", port: <host port>, path: "/"}]`. Note: on TrueNAS 25.10, `app.update` does **not** regenerate portal metadata for custom apps (middleware TODO in `app/crud.py`), and some apps' update validation strips `x-portals`; if the button does not appear, also set the `portals` key in `/mnt/.ix-apps/app_configs/<app>/metadata.yaml` (same shape middleware writes at create time: `{"Web UI": "http://192.168.1.177:<port>/"}`) and run `midclt call app.metadata.generate`.
- Apps with no web service at all (daemons, API-only services, headless workers) are exempt — record why. Current exemptions: tailscale, rust-desk (relay only), ollama (API only; UI is Open WebUI, which has its own portal), forgejo-runner, flaresolverr (API only), cloudflared, liv-reel-renderer (worker, network_mode: none).
- Databases/redis/queues inside a stack stay internal; the parent app's portal points at the stack's main UI.
- A full audit on 2026-12-31 gave every web-serving app a verified portal (including both DCAMs, Neo Studio production, VoiceStudio, qBittorrent-VPN, Documenso, Osmantic, CCI-to-ISO, LIV Full Song Studio).

## 19. Neo Studio v2 (port 31050)

Neo Studio v2 is a separate app (neo-studio-v2-dev) with the same tools
plus a unified home dashboard at `/`: project/character/scene/export
counts, GPU status (via ComfyUI), a production pipeline view
(script -> voice -> scene -> mouth rig -> render -> export), a job
queue across render/scene/mouth-rig/rig-import, a character library
with puppet export validation status (Ch import checks: PSD
4-channel composite, skin layer tree + bindings, template identity),
and links to ComfyUI, Voicebox, RGB MoCap, DCAM and the old dev /
production studios. Puppet Studio itself lives at `/studio` in v2;
every other v1 dev route is unchanged. Data is a snapshot copy of the
dev data taken when v2 was installed, so v2 work does not disturb
the 31048 dev app or 31047 production.

## 20. Universal Standard Rig (v2 default import)

Every character imported in v2 (POST /universal-import, alias
/standard-import) is normalised to the Universal Standard Rig unless
a request explicitly sets "standard": false:

- Same canvas for everyone: 2172x2896.
- Same character height for everyone: 2750 px, feet on baseline
  y=2872, centred on x=1086. The report's `standard_rig` block gives
  the scale factor applied to that character.
- Same skeleton proportions: detected joints are blended 50% toward
  the template fractions in standard_rig.TEMPLATE_FRACTIONS (neck
  .085, shoulders .115, elbows .315, wrists .475, hips .500, knees
  .735, ankles .965 of height), keeping each character's own x
  positions and build.
- Same trigger set, same Walk parameters and same root behaviours
  as every other cast member, so characters are the same size in
  Character Animator and share movements and replays.

GET /api/v2/standard returns the full standard. Sid and Bootneck
were imported through it as a test: both reports show canvas
2172x2896, placed height 2750 and baseline 2872 (scale factors
differ per character - that is the point).

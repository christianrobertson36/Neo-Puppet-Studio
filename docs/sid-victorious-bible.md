# Sid Victorious — Series Bible

**Production:** Neo Productions
**Series:** *Sid Victorious — Britain's Most Unreasonable Man*
**Format:** Claymation / puppet comedy-satire — clay/puppet characters performing in detailed 3D animated British sets (see §5 Art direction; locations are NOT flat clay). Episodes 5–8 minutes, plus vertical Shorts cut from the same scenes.
**Setting:** Grimlington — a fictional British town where the council, the supermarket, the jobcentre and the neighbours all have it in for one man. Or so he says.
**Status:** Season 1 in production. This bible is the single reference for tone, characters, locations, episode structure and production rules. If a script, scene or render disagrees with this document, this document wins until Christian changes it.

---

## 1. The show in one paragraph

Sid Victorious is an ordinary British bloke who has decided that modern Britain is run by idiots, jobsworths and people who want his money — and he is not having it. Every episode, some small everyday outrage (a parking ticket, a self-checkout, a council letter, a pothole) becomes, in Sid's head, a full-scale war for common sense. He schemes, rants, recruits his mate Daz, embarrasses his family, winds up the neighbours, and usually loses — but he loses loudly, on his own terms, and convinced he has won. The comedy is dark British satire: the targets are bureaucracy, profiteering, petty authority, media panic and Sid himself. Sid is never the hero of the piece; he is the most unreasonable man in the room, and the room knows it.

## 2. Audience and what the numbers say

- **Core audience:** 40–75, skewing 55+ and male. People who remember when things worked, who have stood in the queue, filled in the form, and been told "computer says no."
- **Channel analytics at time of writing:** 139 subscribers, 56,382 total views. The breakout video is the BBC one at 39,368 views — roughly 70% of all views. Lesson: topical British institutions and grievances travel far beyond the subscriber base. Titles and cold opens should name the institution/grievance plainly so a non-subscriber instantly gets it.
- **Retention warning:** viewers drop off between 12 and 22 seconds. Therefore the cold open must land a joke — Sid mid-rant or mid-disaster — inside the first 12 seconds, before any title, sting or setup. No slow establishing shots, no "previously on", no logo first. Joke first, branding after. The Neo Productions intro (where used) goes after the cold-open joke or is kept to a sting; for Shorts it is built natively for the vertical screen, never a zoomed crop.
- Write for a viewer who has never seen Sid before: every episode must make sense standalone, with the grievance clear in the first scene.

## 3. Tone

- **Dark British satire.** Dry, deadpan, understatement next to explosion. The world is grey and petty; Sid is the only one shouting, which is exactly why he's funny.
- Sid's rants are the engine, but the joke is usually on Sid: his logic starts from a real annoyance everyone recognises, then marches proudly off a cliff.
- Supporting characters are the voice of reality — tired, fond, exasperated. They never deliver lectures; they deflate Sid with one line and get on with their day.
- Swearing is sparing and characterful, not constant. A well-placed "bloody" beats a stream of it, and keeps the videos advertiser-friendlier.
- No punching down at protected groups or real private individuals. Targets are institutions, policies, companies-as-archetypes, public figures in their public role, and Sid. Topical claims must be verified before scripting (see §9) — satire works best when the underlying fact is true.
- Endings: Sid rarely wins. He declares victory anyway. Final line is his, and it is wrong.

## 4. Characters

Reusable character assets live in Neo Studio; the manager seed data mirrors this list. Keep each character's reference image, rig and voice consistent across episodes — no drift (see §9).

**Character design (whole cast):** everyone is built in the same clay look as Sid — long face, big nose, spiky proportions (tall, lanky, exaggerated features), textured clothing with visible fabric/leather/knit detail, and presented in a neutral A-pose for reference sheets and rigging. New characters must read as belonging to the same clay world as Sid at a glance; if a design looks smooth, glossy or generic-3D, it is wrong.

**Sid reference:** Christian's uploaded reference is `workspace/user/media_library/image/Sid.png` — spiky blond hair, long face, big round nose, ear ring, Union Jack leather jacket over a red/black striped jumper, ripped jeans, black boots, A-pose. **The Santa hat in that image is the Christmas variant only. Sitcom Sid does NOT wear a Santa hat unless Christian specifically says so** — generate/regenerate sitcom Sid bare-headed with the spiky hair showing, and treat any Santa hat appearing in a non-Christmas scene as a fault to redo.

**Style-reference stills vs character identity:** Christian's style references `workspace/user/media_library/image/3.jpg`, `4.jpg`, `5.jpg` and `9.jpg` (see §5) set the look of the *sets, lighting and rendering*, and show the cast performing big — exaggerated expressions, wide eyes, broad gestures and flushed/red noses (Sid's nose reads bright red in those stills, as do the officials' faces). That exaggeration is performance/rendering in those Christmas TV-licence stills, **not a character redesign**. Sid's identity stays locked to `Sid.png`: same face, proportions and costume, big round skin-tone nose — do not turn him into the red-nosed caricature from the stills, and do not copy the Santa hat he wears in all four stills into sitcom scenes. Supporting characters may be exaggerated in expression and proportion, but must stay recognisably themselves and belong to the same world.

### Sid Victorious — lead
Britain's most unreasonable man. Middle-aged, permanently aggrieved, certain that common sense died and he is its last surviving relative. Loyal to his family in his own useless way, generous with opinions, allergic to forms, apps, queues, charges and being told what to do. Catchphrase energy: everything is "a bloody liberty" / "you couldn't make it up" — use sparingly so it stays funny. He schemes big and executes badly. Underneath: he wants respect, a quiet life and a pint, in that order on weekdays, reversed at weekends.

### Sharon — wife
The household's actual government. Dry, unimpressed, has heard every rant since 1998 and can finish them. Loves Sid, manages Sid, and is the only person who can shut him down with a look. Her comedy is economy: one sentence where Sid needed forty. She has her own life and job; she is not a nagging-wife cliché — she's the competent adult and the audience's surrogate.

### Daz — mate, schemes
Sid's best mate and partner in terrible plans. Enthusiastic, loyal, easily led, always knows a bloke. Daz supplies the scheme's missing ingredient (a van, a ladder, a mate at the depot) and its fatal flaw. Where Sid is angry, Daz is cheerful; the double-act works because Daz never doubts the plan until it's already on fire.

### Chardonnay — daughter, influencer
Sid and Sharon's daughter. Lives online, films everything, speaks fluent algorithm. Mortified by her dad and also quietly monetising him — Sid's rants do numbers. She is the bridge to the modern world Sid hates: ring lights, brand deals, "content". Comedy comes from the clash: she can explain any trend and none of his references.

### Tyler — son, tech
Sid and Sharon's son. The family's IT department: phones, routers, passwords, "Dad, you can't shout at the self-checkout, it doesn't care." Calm, deadpan, secretly fond of the chaos. Tyler fixes in seconds the problems Sid has spent the episode declaring war on — usually just after Sid has made them worse.

### Barry — neighbour, council reporter
Next door. Keeps a notebook. Reports Sid to the council for bins, hedges, noise, parking, flags, and once for "suspicious optimism". Barry believes rules are rules and that he is merely a concerned resident; Sid believes Barry is Grimlington's secret police. Their fence-line confrontations are a reusable set piece. Barry is petty, not evil — and occasionally, annoyingly, right.

### Councillor Pritchard — expenses
Grimlington council's smiling face. Fluent in consultation-speak, allergic to straight answers, famous locally for expenses claims (fact-finding trips, "stakeholder lunches") that Sid can recite from memory. Pritchard never loses his temper; he loses Sid in procedure. The satire target is the system that protects him, not just the man.

### Big Dave — landlord, Crown & Crisis
Landlord of Sid's local, the Crown & Crisis. Big, calm, has seen everything twice. The pub is neutral ground where Sid's war council meets and where Big Dave delivers the verdict of ordinary Britain: "Sit down, Sid." He extends credit, cuts Sid off, and occasionally reveals he agrees with him — which frightens everyone.

### Buster — dog
The family dog. Says nothing, judges everything. Buster is the visual punchline: asleep through rants, awake for sausages, somehow always in the shot when Sid's plan collapses. Keep his design and size consistent; he is grounded on the floor like everyone else.

## 5. Locations

Build each location once as a reusable set/background and reuse it across episodes (see §9). Grimlington should feel like one real town: same house, same pub, same high street.

### Art direction — Christian's style references (sets the look)

Christian's reference stills are the art-direction target for every location. Match them; do not invent a different look:

| Reference | Location it locks | What to match |
|---|---|---|
| `workspace/user/media_library/image/3.jpg` | Bathroom | Mint-green wall tiles (lower half, visible grout) under cream plaster, patterned lino floor, white toilet and pedestal sink, radiator, floral curtains on a frosted window, lived-in clutter (plunger, loo roll, toothbrushes). Warm daylight. |
| `workspace/user/media_library/image/4.jpg` | Sid's house — exterior | Red-brick British terraced house: cream-framed bay window with warm interior glow and curtains, front door up a brick step, pavement, matching terraced houses opposite. Brick, mortar and stone detail throughout. |
| `workspace/user/media_library/image/5.jpg` | Street (Grimlington terraced street) | Full terraced street both sides — red brick, bay windows, coloured front doors, chimneys and aerials — cobbled road, Victorian-style street lamps with warm glow, wet-cobble reflections, dusk/overcast sky against warm windows. |
| `workspace/user/media_library/image/9.jpg` | Living room | Patterned/floral wallpaper, fireplace with mantel, plaid armchairs and sofa, carpet, wooden coffee table, curtains, framed posters/photos, warm lamp light; front door opening onto the terraced street. |

**The rule that follows from these stills:**

- **Detailed 3D animated sets, not flat clay.** Locations are fully built, dimensional British interiors/exteriors — real depth (foreground / midground / background), tactile materials (brick and mortar, tile and grout, wallpaper pattern, wood grain, fabric, carpet, lino), and lived-in props and clutter. A flat clay backdrop, a plain coloured wall, a smooth generic-3D room or a minimal set is wrong, even if the characters in front of it are right.
- **Warm lighting.** Practical warmth is part of the look: lamps, fireplace, glowing windows and street lamps against cooler daylight/dusk outside. Avoid flat, cold or evenly-lit renders.
- **British terraced-house world.** Sid's house and street are the red-brick terraced archetype in `4.jpg`/`5.jpg` — bay windows, front step, pavement, cobbles, lamps. Other Grimlington locations (pub, council offices, supermarket, high street…) are built to the same detailed, warm, lived-in standard so the town reads as one place.
- **Four locations already have Christian reference stills — bathroom (`3.jpg`), house exterior (`4.jpg`), street (`5.jpg`) and living room (`9.jpg`).** These are not to be designed from scratch or reimagined: build/reuse them to match the stills. Only the remaining locations in the table below still need first designs, and those must match this art direction.
- **Characters vs sets:** the stills' exaggerated, red-nosed character rendering does not override character identity (see §4 — Sid stays locked to `Sid.png`, no Santa hat in the sitcom). Take the sets, materials and lighting from the stills; take Sid from `Sid.png`.

### Set layout & staging standards (character space first)

Every set is built for the characters to perform in, not just to look good empty. A detailed set that leaves Sid nowhere to stand, sit, enter or walk is a failed set, however good the wallpaper is. Apply these to every location, interior and exterior:

- **Character space first.** Design the playing area before the dressing: enough clear room for the cast in the scene to stand, gesture, turn and react without overlapping furniture or each other. If a set cannot hold the characters the script puts in it, the set is too small or too full — fix the set, not the blocking.
- **Clear central floor / staging area.** Keep a defined, unobstructed central floor area as the main staging zone where most dialogue and action happens. The floor plane there stays visible so feet can be grounded and checked (see §9); no rug edges, cables, boxes or props scattered across it unless the script makes one a gag — and then it is placed deliberately, not as clutter.
- **Furniture at the edges.** Sofas, armchairs, tables, counters, desks, beds and other large furniture sit around the edges of the room / against walls, framing the staging area rather than filling it. A coffee table may sit in front of a sofa only if it leaves the central floor and walk paths clear.
- **Defined walk paths.** Every set has clear, readable walk paths connecting its entrances, seating and key props (door → staging area → sofa/chair → kitchen counter, pavement → front step → door, etc.). Paths are wide enough for a character to walk naturally, stay unobstructed in every shot, and are the routes characters actually take on screen.
- **Floor anchors.** Mark fixed floor-anchor positions for where characters stand for recurring beats (rant position, two-shot positions, fence-line position, pub-table position…). Anchors keep eyelines, spacing and scale consistent between shots and episodes, and give generation/animation a target so characters land in the same place every take instead of drifting.
- **Foreground / background layers.** Build depth deliberately: a foreground layer (door frame, fence, lamp post, edge of counter — framing, never blocking faces or feet), the midground staging area where the characters play, and a dressed background layer (walls, windows, shelves, street) that carries the lived-in detail. Detail lives mainly in the background and at the edges; the midground stays readable.
- **No clutter in the character zone.** Lived-in clutter is part of the look (§5 art direction), but it belongs on shelves, mantels, counters, walls and the set edges — never piled in the central staging area, on walk paths, or around characters' feet where it hides grounding, trips the eye, or collides with movement.
- **Wide shot as the master.** Each location needs a wide master shot that shows the whole playing space — central floor, furniture at the edges, walk paths, doors and seating — so staging can be planned and checked before closer shots are cut from it. Closer framings must still keep feet/floor contact visible whenever a character stands or walks; never crop so tight that floating or clipping cannot be seen.
- **Characters never walk through furniture or props.** Movement follows the walk paths and routes around sofas, tables, counters, bins, fences and every other solid object. Walking through, clipping into, or passing behind/through furniture and props is a reject-and-redo fault, same as floating feet (§9). Check every walking shot frame by frame for collisions.
- **Seating and door anchors.** Every seat a character uses (sofa, armchair, pub stool, desk chair, car seat…) and every door/gate they enter or exit through has a fixed anchor position, kept consistent across shots and episodes: seat height and position so sitting characters contact the seat properly with feet on the floor, and door position/swing kept clear so entrances and exits read cleanly and never clip the character or nearby furniture. Characters sit *on* seats and come *through* doors — never hover over, sink into, or materialise beside them.

| Location | Use |
|---|---|
| Sid's house — exterior | Establishing, Barry confrontations, council letters, bin wars. |
| Living room | Family scenes, TV news reactions, rant HQ. |
| Kitchen | Sharon's territory; morning rows, kettle diplomacy. |
| Bathroom | Mirror speeches, plumbing disasters, hiding from visitors. |
| Bedroom | Night-time grievances, 3 a.m. "and another thing…" |
| Garden | Fence-line with Barry, DIY schemes, Buster's domain. |
| Neighbours' house (Barry's) | Curtain-twitching, the notebook, counter-surveillance. |
| The Crown & Crisis (pub) | War council with Daz, Big Dave's verdicts, regulars as chorus. |
| Council offices | Pritchard, forms, queues, "take a ticket". |
| Supermarket | Self-checkouts, loyalty-card conspiracies, price rage. |
| Jobcentre | Appointments, sanctions talk, computer-says-no. |
| High street | Grimlington itself: closed shops, charity shops, roadworks. |
| GP surgery | The Appointment: waiting room, receptionist as final boss. |
| Police station | Sid reporting crimes against common sense; desk sergeant patience. |
| Sid's car | Interior rants, parking tickets, Daz in the passenger seat. |
| News studio | Cutaway parody of rolling news covering Sid's latest outrage. |

## 6. Episode structure (5–8 minutes)

1. **Cold open (0:00–0:12) — joke first.** Sid already mid-rant or mid-disaster. The grievance and the laugh land before 12 seconds, ahead of the 12–22s retention cliff. No titles before the joke.
2. **Titles/sting (short).** Neo Productions sting; episode title if used. Keep it seconds, not a sequence.
3. **The grievance escalates (act 1).** The everyday outrage is explained through family/pub reaction — Sharon deflates, Daz inflames, Chardonnay films, Tyler explains the app.
4. **The scheme (act 2).** Sid and Daz act: letter, protest, workaround, disguise, petition. Barry/Pritchard/the institution responds with procedure. Things get worse in a way Sid caused.
5. **The collapse (act 3).** The plan backfires publicly — pub, high street, news studio cutaway. Big Dave or Sharon delivers the verdict.
6. **Tag.** Sid, defeated, declares victory in one line. Buster asleep. End card points viewers to the channel (@neoproductionsmusic) and, for teasers, COMING SOON where relevant.
7. **Shorts:** cut 1–3 vertical Shorts per episode from the cold open and the biggest rant; native vertical framing, joke in the first 2 seconds, original audio in sync.

Songs (e.g. "Bring Back the 90s") follow the same rule: scenes in lyric order, original song kept in sync with mouth and guitar movement, lip sync finished once all scenes exist.

## 7. Season 1 episodes

Working loglines — titles are fixed; loglines can sharpen in scripting.

1. **Every Little Helps** — Sid declares war on the supermarket: self-checkouts, loyalty cards and prices that only go up. Tyler has to rescue him from the "unexpected item in bagging area".
2. **Licence to Thrill** — A TV licence letter sends Sid into full resistance mode; Sharon points out he watches the news every night to shout at it.
3. **Bin and Gone** — Bin day becomes a border dispute with Barry, who reports Sid's recycling to the council before the lorry has even arrived.
4. **Great British Pothole** — Sid adopts Grimlington's worst pothole, names it, and campaigns until the council fills it — and digs up his road instead.
5. **Cash Is King** — Everywhere is card-only; Sid goes cash-only on principle and discovers principles don't work in car parks.
6. **Bring Back the 90s** — Sid's musical nostalgia trip: younger Sid, the songs, the prices, the telly — and the bill for all of it.
7. **Benefits of Friendship** — Daz needs help with a form; Sid helps so hard they both end up in trouble at the jobcentre.
8. **Net Zero Common Sense** — The council's green scheme meets Sid's boiler, his car and his opinions about both. Pritchard unveils a consultation.
9. **The Appointment** — Sid versus the GP surgery: phone queues, the receptionist, and an appointment that may not exist.
10. **Vote for Sid** — Season finale. Sid stands for the council against Pritchard on a platform of common sense. Grimlington votes. Barry counts.

## 8. Titles, thumbnails, packaging

- Title = grievance + institution, plain words, searchable: the BBC video's 39,368 views say clarity beats cleverness.
- Thumbnail: Sid's face big, one prop, three words maximum. No clutter; the 55+ audience reads thumbnails on phones and TVs.
- Description: one-line hook, episode number, channel handle. Pin a comment asking the audience for their own version of the grievance — comments are the next episode's research.

## 9. Production rules (non-negotiable)

- **Grounded feet.** Characters stand on the floor/ground plane. Nobody floats, hovers or drifts upward mid-scene. Check every generated shot frame by frame for float before accepting it.
- **Exactly two hands.** Count hands and fingers in every shot, especially pointing/gesture shots. Extra hands = reject and redo, no exceptions.
- **No drift.** Character design, face, costume, size and proportions stay locked to the reference across scenes and episodes. Sid must always look like Sid. Preserve the Sid reference image/rig (`workspace/user/media_library/image/Sid.png`) as the source of truth; regenerate from it rather than from a previous generation. The Santa hat in that reference is the Christmas variant — sitcom Sid has no Santa hat unless Christian says otherwise. Whole cast shares Sid's clay look: long face, big nose, spiky proportions, textured clothing, A-pose references.
- **Art direction (§5).** Locations are detailed 3D animated British sets with warm practical lighting, matched to Christian's style references (`workspace/user/media_library/image/3.jpg` bathroom mint tiles, `4.jpg` terraced house exterior, `5.jpg` terraced street, `9.jpg` living-room wallpaper/fireplace) — never flat clay backdrops or smooth generic-3D rooms. Bathroom, house exterior, street and living room already have Christian reference stills: match/reuse them, don't redesign them. The stills' exaggerated red-nosed character rendering is not a redesign — Sid's identity stays locked to `Sid.png`.
- **Set layout & staging (§5).** Sets give characters room to perform: clear central floor/staging area, furniture at the edges, defined walk paths, floor anchors, foreground/background layers, and no clutter in the character zone. Stage from a wide master shot; characters follow walk paths and never walk through furniture or props, and seating/door anchors stay fixed so sitting and entrances/exits contact properly.
- **Reusable assets first.** Characters, locations (§5), props and rigs are built once, saved in Neo Studio/Drive, and reused. New episode = new script and arrangement, not new assets, unless the story truly needs one.
- **Local server-first, low credits.** Render and generate on the local server (ComfyUI/Wan and Neo Studio on TrueNAS) wherever possible. Cloud generation credits are the last resort, budgeted per episode, and never burned on retakes that a frame-check would have caught. Save finished scenes as you go so a limit never strands work.
- **Sync.** Original song/audio stays in sync with mouth and instrument movement; lip sync is finished after all scenes exist, in lyric order for songs.
- **Verify topical claims.** Any real-world claim in a script (prices, policy, licence rules, council powers, statistics) is checked against a current source before recording. If it can't be verified, it becomes Sid's opinion, clearly his, not a stated fact.
- **QA before publish.** Watch the full episode once at full size: feet grounded, two hands, no drift, no Santa hat on sitcom Sid, Sid's identity matching `Sid.png` (not the red-nosed stills), sets detailed 3D and warmly lit per §5 (not flat clay) with clear central staging, walk paths and seating/door anchors respected — nobody walking through furniture or props — sync tight, joke inside 12 seconds, audio levels even, end card correct. Christian should never be the first person to spot a fault.

## 10. Series/Character/Location manager

Neo Studio (dev) holds the machine-readable version of this bible: JSON manifests under `/tmp/NeoStudio/Series/` in the data volume — one folder per series with `series.json`, `characters/<id>.json` and `locations/<id>.json` — seeded with Sid Victorious, the nine characters and sixteen locations above. The `/series` page and `/api/series` endpoints list and edit them. When this bible changes, update the seed/manifests to match; when a manifest changes in the UI, note it here at the next bible revision.

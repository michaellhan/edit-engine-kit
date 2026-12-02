# AVANT: 24 original edit forms, and the techniques that make them programmable

Most TikTok edits come from the same toolkit: cut on the beat, flash, shake, slow-mo the hero shot, glow some
captions. This document skips that toolkit. Each concept below is its own **form**: a rule about how image, time,
sound and language relate, strong enough that viewers recognise it and could build a trend on it. Each one names:

- **Identity**: what a single frame looks like.
- **Feeling**: the emotion it is built to produce.
- **Structure**: how it maps onto the song (intro / build / drop / outro).
- **Signature**: the techniques that define it.
- **Why it spreads**: the mechanism that makes people rewatch, comment or copy it.
- **Engine**: which programmable primitive implements it (`avant/` + `remotion/src/Avant.tsx`), or what
  still needs building.

The rule stays the same as the rest of the engine: **code owns timing, AI owns taste.** Every frame below,
whether a stamp, a sync, a scan line or a subliminal insert, is computed from the measured beat grid and
energy curve. A concept is a JSON recipe (`src/edit_engine/avant/concepts/*.json`), not a code path.

---

## I. Perception: what the viewer is allowed to see

### 1. GHOST PROTOCOL: "Only what moves exists"
- **Identity:** a black void. Only motion is rendered, as cold phosphor residue: lips, hands, rotor blades,
  a soldier's turn. The static world (walls, desks, sky) does not exist. A talking head becomes a floating
  mask of intent.
- **Feeling:** predatory dread, like seeing through a machine that only cares about change. Then revelation.
- **Structure:** the quote/build plays entirely in ghost. The phosphor thickens in the last bar (the threshold
  falls and persistence rises). On the drop's downbeat the whole world floods in at full exposure. After that,
  the last beat of every second bar flickers back to ghost, as if reality keeps failing to load.
- **Signature:** temporal-difference rendering, phosphor persistence (each pixel decays by a factor per frame),
  bloom, and a real-image mix envelope.
- **Why it spreads:** the reveal. A template anyone can reuse on any footage ("show me only what moves").
  People rewatch to see what the ghost was hiding.
- **Engine:** `ghost` treatment. ✅

### 2. CHRONOPHOTOGRAPH: "You can see the rhythm in the motion"
- **Identity:** Marey/Muybridge strobe photography. Each moving subject leaves a trail of frozen past selves,
  and every echo is stamped on a past beat or sixteenth. The trail is the beat grid laid out in space.
- **Feeling:** awe and inevitability. Chaos turns out to be choreographed.
- **Structure:** the speaker's gestures are stamped once per beat (five echoes deep). In the drop the stamps
  switch to sixteenths, so fast action turns into stroboscopic sculpture.
- **Signature:** beat-quantised stamping, lighten/darken compositing chosen per shot, age-weighted decay.
- **Why it spreads:** physics-of-rhythm satisfaction. People pause on frames to count the echoes.
- **Engine:** `trails` treatment. ✅

### 3. SUBLIMINAL CHANNEL: "The edit is whispering"
- **Identity:** a normal-looking edit with single-frame inserts (1/30 s) on off-beat sixteenths: a word, an
  inverted frame, a frame from the *ending* (precognition). Read in order, the text inserts spell one sentence
  across the whole video. The sentence is visible only frame by frame.
- **Feeling:** unease you can't place. "Did I just see that?"
- **Structure:** inserts appear only in tension sections, never on the drop, so the drop lands clean.
- **Signature:** frame-exact inserts on the sixteenth grid, an acrostic message, future-frame inserts.
- **Why it spreads:** frame-stepping hunts and comment-section ARGs ("frame 212, what is that"). Rewatching
  is the whole point.
- **Engine:** `subliminal` fx. ✅

### 4. PROPAGANDA PRINT: "Developed by the beat"
- **Identity:** the footage as a 1-bit photocopied leaflet: ordered dither in two inks (iron-gall black on
  newsprint, or red on bone). Every kick *develops* the image a little more. It moves from 2 tones to 4 to 8,
  and the drop arrives in full continuous-tone colour.
- **Feeling:** archival, state-made, Cold War. Images that someone printed *on purpose*.
- **Structure:** tone depth follows the energy curve and each kick spikes it. The drop is the photograph.
- **Signature:** Bayer-matrix dithering with energy-driven depth, a two-ink gradient map, and a crossfade to
  the photograph.
- **Why it spreads:** every paused frame works as a poster. The look is instantly recognisable.
- **Engine:** `dither` treatment. ✅

---

## II. Time: the edit as a time machine

### 5. TURNTABLISM: "Scratching time itself"
- **Identity:** hero moments get scratched like vinyl. Time rubs back and forth (baby scratch), juggles one
  gesture on sixteenths (stutter), rewinds into a snare roll, and freezes dead on a downbeat.
- **Feeling:** playful power and control. The editor is performing, not assembling.
- **Structure:** patterns land on phrase ends and fills; the downbeat is always a hard freeze or a resume.
- **Signature:** frame-exact time-remap maps (stutter, rewind, scratch, boomerang, freeze) generated from the
  rhythm grid.
- **Why it spreads:** "how did they do that." It suits sports highlights, dance and any action footage.
- **Engine:** `remap` fx (Remotion `<Freeze>` per frame). ✅

### 6. SLIT-SCAN CATHEDRAL: "Time becomes architecture"
- **Identity:** each row of the frame comes from a different moment. Bodies become liquid columns and a
  speaker's face drips into stalactites. The delay map follows the bass, so each kick bends time from the
  bottom of the frame upward.
- **Feeling:** hypnotic, sacred, like a dream you can't wake from.
- **Structure:** used for breakdowns and quotes; the drop snaps back to normal time and the contrast hits hard.
- **Signature:** time-displacement maps (gradient, wave, centre-out) scaled by the bass envelope, with a
  rolling wave phase.
- **Why it spreads:** "what is this effect" comments, and it loops hypnotically.
- **Engine:** `slitscan` treatment. ✅

### 7. PALINDROME: "The ending is the beginning"
- **Identity:** the edit plays forward to its midpoint. Then every shot plays backward in mirrored order
  while the song keeps going. The final frame *is* the first frame.
- **Feeling:** déjà vu and fate. The second half re-reads the first.
- **Structure:** the cut points mirror around the midpoint (the drop). Reversed shots keep their beat-aligned
  cuts.
- **Signature:** palindromic clip order with reverse time maps, and a loop-perfect first/last frame.
- **Why it spreads:** TikTok autoplay loops it seamlessly, so watch time inflates. "Wait, it's the same?"
- **Engine:** `palindrome` technique → `remap` events. From the bar nearest the middle of its range, every
  frame t shows what t' = 2·mid − 1 − t showed, so the cut points mirror and the shots play backward to the
  opening frame. Recipe `palindrome` (the post-drop half re-reads itself). ✅

### 8. HEARTBEAT: "The edit has a pulse, and it is panicking"
- **Identity:** cuts come in lub-dub doublets (beat and its sixteenth after) that accelerate through the build.
  The frame inhales and exhales in scale. A thin ECG line traces the bottom edge, flatlines at the drop,
  then spikes.
- **Feeling:** psychological tension that the body reads before the mind does.
- **Signature:** doublet cut grids, breathing scale tracks, an ECG trace driven by the beat grid.
- **Engine:** tracks exist; an ECG overlay and doublet grid are 🔧 (small `hud` extension).

---

## III. Space: the frame is not a rectangle

### 9. PANOPTICON: "Everything, everywhere, watched"
- **Identity:** the screen fractures into a surveillance wall that subdivides on downbeats: 1 → 4 → 9 → 16
  feeds, each a different camera at a different moment, with hairline gutters and tiny `CAM 07 · 23:41:07`
  labels. On the last beat before the drop, *every cell snaps to the same frame*. Then the wall collapses
  into one full-frame image.
- **Feeling:** overload, then a terrifying unity ("they were all the same camera").
- **Structure:** the subdivision ladder runs over the last bars before the drop; sync lands on the final beat
  and the collapse on the downbeat.
- **Signature:** the panels layer (any clip at any frame, looped), per-cell time offsets, a sync step, and a
  one-frame cell flash on entry.
- **Why it spreads:** the sync moment is a chills-and-screenshot moment.
- **Engine:** `panels` fx. ✅

### 10. KALEIDOSCOPE STATE: "Power as ornament"
- **Identity:** missiles, crowds and server halls folded into Busby-Berkeley mandalas. The fold count climbs
  with the music (4 → 6 → 8 → 12) and the whole pattern snaps rotation on beats. State power becomes
  decoration.
- **Feeling:** seductive, unsettling beauty. You enjoy something you shouldn't.
- **Signature:** radial mirror wedges (alternating reflections), fold count per bar, beat-snapped rotation.
- **Why it spreads:** a hypnotic loop that looks good with any footage.
- **Engine:** `mirror` fx. The apex goes where the repeated source wedge (the downward sector, see
  `fxmath.wedges`) holds the most texture and is neither black nor blown out (`mirror_apex`). ✅

### 11. PORTAL: "Every shot lives inside the last one"
- **Identity:** no cuts. Each new shot is found inside the previous one as a small lit window, and the camera
  dives through it at exponential speed. The old world freezes as you leave it. The edit is one continuous
  descent.
- **Feeling:** vertigo and inevitability. Infinite depth.
- **Structure:** a portal on every downbeat cut of the drop. The window opens near the outgoing shot's subject.
- **Signature:** an exponential zoom about the fixed point that maps the window onto the screen, a held
  outgoing frame, a hairline window frame.
- **Why it spreads:** infinite-zoom loops; people try to spot where each world hides the next.
- **Engine:** `portal` fx. ✅

### 12. THE SCANNER: "A line passes; the world is replaced"
- **Identity:** a single laser line sweeps the frame once per bar. Wherever it passes, the old image becomes
  the new one, and it leaves a phosphor wake. It is locked to the bar like a metronome, the one constant in a
  changing world.
- **Feeling:** hypnotic control, like a document scanner reading reality.
- **Structure:** every bar-boundary cut becomes a one-beat scan. With Ghost Protocol, the scan line turns the
  ghost world into the real one.
- **Signature:** a held (or live) outgoing layer, a glowing edge, a negative band just behind the line.
- **Why it spreads:** a hypnotic constant ("watch the line").
- **Engine:** `scan` fx. ✅

---

## IV. Language: type as architecture

### 13. THE WORD IS THE WINDOW: "Language is the only opening"
- **Identity:** a solid field of bone white or ink with giant condensed words punched through it, stretched into
  brutalist towers. Reality shows only through the letterforms. Each spoken word replaces the window. On the
  drop the camera dives into a letter's stroke until the footage fills the screen.
- **Feeling:** claustrophobic and intellectual, then a physical release.
- **Structure:** the quote plays word by word on transcript timing; the last word before the drop is the dive.
  After the drop, single words return as one-beat windows on downbeats.
- **Signature:** knockout type masks, vertical stretch, a dive into the thickest point of a glyph (found by
  rasterising the word).
- **Why it spreads:** typographic satisfaction and quotability. Lyric-video creators will copy it.
- **Engine:** `typeMask` fx. ✅

### 14. TERMS OF SERVICE: "By watching, you agreed"
- **Identity:** a corporate legal document over the footage. Numbered clauses in tiny grey type
  (`§4.2 Your attention is collected for quality purposes.`). Black redaction bars, choreographed to the
  eighth notes, sweep across the *imagery*, never across spoken words or lyrics. At the end the picture
  freezes and dims, and a checkbox ticks itself on the last hit: **☑ I have read and agree.**
- **Feeling:** complicity, dark humour, unease.
- **Signature:** beat-choreographed redaction, one-frame clauses, a self-ticking consent card.
- **Why it spreads:** people frame-step to read the hidden clauses. "The last clause got me."
- **Engine:** `redact` + `subliminal` + `consent` fx. ✅

### 15. WORDS BECOME THE FACE: "He is made of what he said"
- **Identity:** the speaker rendered as a glyph mosaic built from the letters of their own quote, in order.
  Each glyph's brightness and colour come from the image. The text scrolls one character per beat, so the
  face is always re-reading itself. At the drop the glyphs dissolve into the photograph.
- **Feeling:** it reads as an artwork. People pause to read the face.
- **Signature:** an atlas-based glyph mosaic, a character stream from the transcript, a beat-driven scroll,
  a photo mix envelope.
- **Engine:** `glyphs` treatment. Cell luma is locally equalised, so a light face on a light wall still
  separates. `spot` lights the text wall from the largest face (YuNet, smoothed between detections), so
  the words fall into darkness away from the head. ✅

---

## V. Matter: the image as a material

### 16. DATAMOSH MEMORY: "The new image inherits the old one's ghosts"
- **Identity:** at a cut, the incoming shot's motion drags the previous shot's pixels. A face smears into a
  jet's contrail, and the speaker's eyes are pulled into a missile's arc. The cut becomes a melt, and the new
  image only slowly bleeds through.
- **Feeling:** memory corruption, grief, intoxication.
- **Structure:** used only at emotional turns: the quote→drop handoff, a bar-boundary, the final shot.
- **Signature:** optical-flow propagation of the outgoing frame along the incoming shot's motion (synthetic
  P-frame repetition), amplified flow, eased "I-frame bleed".
- **Why it spreads:** satisfying in the glitch-art tradition, and it can't be made in CapCut.
- **Engine:** `datamosh` treatment. ✅

### 17. PIXEL RAPTURE: "Ascension by brightness"
- **Identity:** at the climax, every pixel brighter than a threshold sorts upward into vertical streaks, as if
  the image is evaporating toward heaven. The threshold falls with the riser, so more of the world ascends.
- **Feeling:** transcendence, or annihilation, depending on the footage.
- **Signature:** span pixel sorting (numba), with an energy-driven threshold.
- **Engine:** `pixelsort` treatment. ✅

### 18. BLUEPRINT: "Everything is a schematic"
- **Identity:** footage as an edge-detected technical drawing, white on blueprint blue. Dimension lines and
  callouts measure things on beat ("ROTOR Ø 11.2 m"). Full colour returns on the drop.
- **Feeling:** cold competence, the engineer's gaze.
- **Engine:** `blueprint` treatment: CLAHE first, so soft faces draw (eyes, glasses, mouth), then Canny
  linework with a glow on blueprint blue over a drafting grid. A per-clip edge-density cap raises the
  thresholds on busy texture (terrain, foliage) once, from the clip's first frame, so lines never flicker.
  `hud` with `labels: "measure"` adds the callouts ("FIG. 1 · BARRACUDA · Ø 35.3 M ■ LOCK"), with the noun
  taken from the shot's file name. Recipe `blueprint`: everything before the drop, then every second shot. ✅

### 19. DOUBLE EXPOSURE PALIMPSEST: "His silhouette contains the war"
- **Identity:** a luma-keyed double exposure. The speaker's dark silhouette is a window onto battlefields,
  and the exposure balance follows his voice, so the world appears as he talks.
- **Engine:** `palimpsest` treatment. The speaker is pushed high-key (the wall turns to paper, the figure
  stays dark) and screen-blended with the edit's own later shots, which switch every two beats. The fill's
  exposure follows the smoothed music energy. Recipe `palimpsest`. ✅

---

## VI. Tone: absurdity, irony, the fourth wall

### 20. LUXURY CATALOGUE OF THE APOCALYPSE: "Interceptor No. 4. Price on request."
- **Identity:** museum-white negative space. The footage floats as an object in a perfume ad: centred inset,
  Didone serif captions with catalogue numbers, a third of the normal pace. One violent full-bleed cut at the
  drop, then it returns to calm luxury.
- **Feeling:** absurd and chilling: the tone of luxury with the content of power.
- **Engine:** `catalogue` technique: a one-cell `panels` plate on museum paper with a soft shadow, the
  shot boomeranged so it holds until the next plate, "No. 07" above it and "Northrop. Price on request." in
  italic Cormorant below. Captions and titles in range are hidden. The paper colour is pre-compensated for the
  grade and the global contrast/brightness tracks (`paint_for`), so it stays one paper across a drop that
  lifts the contrast. Recipe `luxury_catalogue`: the hook is plate No. 01, and after the drop every second
  shot is a plate between full-bleed cuts. ✅

### 21. SIDEQUEST.EXE: "Achievement unlocked: Deterrence"
- **Identity:** the edit is a video game. An HP bar drains on every kick, an objective line sits at the top,
  a combo counter counts beats, loading-screen tips run during the hook, and **ACHIEVEMENT UNLOCKED** lands on
  the drop.
- **Feeling:** absurdist, internet-native humour that disarms heavy footage.
- **Engine:** 🔧 a `hud` extension (bars and counters bound to the beat index).

### 22. SILENCE IS THE DROP: "The rug pull"
- **Identity:** the music cuts out exactly where the drop should be. The visual drop (white flash, freeze,
  the biggest image) happens in total silence, and the beat comes back one bar later.
- **Feeling:** shock. Silence becomes the loudest moment.
- **Engine:** `silence` technique: the music is muted from the drop to a beat-snapped bar later (12 ms fade
  out, 3 ms fade in, written to the job's own copy of the wav, never the base job's). The drop's first frame
  freezes, every impact in the gap (the drop flash included) is removed, and a flash plus punch land on the
  return. Recipe `silence_drop`. ✅

### 23. THE EDITOR IS WATCHING: "The edit edits itself"
- **Identity:** the fourth wall breaks. The edit reveals its own timeline: a playhead races, clips get dragged
  in on beats by an invisible cursor, and the final render "fails" into a frozen error frame that reads like a
  confession.
- **Feeling:** meta-unease, delight.
- **Engine:** `timeline` fx, drawn from the EditPlan itself. A panel slides up over the lowest quarter
  with a ruler (beat and bar ticks), T1 text blocks, V1 clip blocks (thumbnail, file name, colour by
  section), the A1 waveform from the real music energy (played part lit), and a red playhead. The header reads
  `PALANTIR_v37_FINAL_final2.prproj` with "Exporting… N%". Upcoming clips are dragged in by a cursor on the
  beat. On the last bar the export fails: the picture freezes, the music cuts, and a dialog reads "The render
  could not be completed because the viewer is still watching." Recipe `editor_watching`. ✅

### 24. ONE TAKE (THE ANTI-EDIT): "No cuts. All edit."
- **Identity:** one unbroken wide shot for the whole song. The edit happens in a virtual camera that reframes
  on every beat (punch-ins, whip-pans, rotation snaps), choreographing attention instead of cutting it.
- **Feeling:** confidence. It challenges "more cuts = better."
- **Engine:** global x/y/scale/rotation tracks over a fitted wide source (tracks exist); recipe 🔧
  (needs a wide single-take source).

---

## Hybrids: concepts compose

Primitives stack, so concepts do too. The ones worth trying first:

- **GHOST × SCANNER:** the scan line turns the ghost world real, one bar at a time.
- **PANOPTICON × SUBLIMINAL:** one cell of sixteen shows a frame from the ending.
- **WORD WINDOW × DATAMOSH:** the dive into the letter lands on a mosh into the drop.
- **PROPAGANDA PRINT × TERMS OF SERVICE:** a printed leaflet with redaction bars and a consent card.

## How the techniques are programmed

```
avant/concepts/<name>.json   a recipe: [{technique, where, params, hideTexts?}] (data, not code). The base
                             edit's words stay; "hideTexts": ["caption", ...] on a rule hides those presets
                             inside its range, and a top-level "stripTexts" drops presets for the whole edit
avant/compile.py             resolves `where` against the measured music (beats, bars, drop, energy,
                             sections) and emits frame-exact events and treatments
avant/treatments.py          numpy/OpenCV/numba per-proxy processors: ghost, trails, slitscan, datamosh,
                             dither, pixelsort, glyphs, blueprint, palimpsest (deterministic, streamed,
                             cached by input; KIND_VERSIONS re-runs one processor when its output changes)
avant/run.py                 stages a finished edit (short-GOP proxies, hard links; the base job is never
                             touched), applies the recipe, mutes music ranges, runs cached treatments, renders
EditPlan.fx                  Remotion events: remap, panels, mirror, portal, scan (picture layer) and
                             typeMask, redact, subliminal, consent, hud, timeline (overlay layer; subliminal
                             cards draw above the captions)
remotion/src/fxmath.ts       pure frame math (unit tested); Avant.tsx renders it
```

Run a concept over any finished edit:

```bash
heavy .venv/bin/edit-engine avant <job or candidate dir> --concept ghost_protocol [--scale 0.5] [--label name]
.venv/bin/edit-engine avant --list                     # the recipes
.venv/bin/edit-engine avant <job> --concept X --no-render   # stage only (inspect work/jobs/*-avant-X/plan.json)
```

Output goes to `output/avant/<concept>-<label>.mp4`; the job is in `work/jobs/<stamp>-avant-<concept>/`
(plan.json, avant.json with the recipe and notes). Iterating on a recipe re-runs only the treatments whose
inputs changed.

## Status

21 of the 24 forms are built, as 21 recipes: 20 forms plus the Ghost × Scanner hybrid. Subliminal Channel
(3) runs inside `terms_of_service`. `--concept` also takes any recipe JSON path. Each one was checked on contact sheets
of the Deterrence (Palantir) edit. On 2026-11-28, 14 of them were rendered at full resolution over 14
different create edits (11 subjects, 14 songs) to `output/avant/<HHMM>-<concept>.mp4`. Each render's form,
base and known flaws are listed in `output/avant/review.html`.

| # | Form | Recipe |
|---|------|--------|
| 1 | Ghost Protocol | `ghost_protocol` |
| 2 | Chronophotograph | `chronophotograph` |
| 3 | Subliminal Channel | inside `terms_of_service` |
| 4 | Propaganda Print | `propaganda_print` |
| 5 | Turntablism | `turntablism` |
| 6 | Slit-Scan Cathedral | `slitscan_cathedral` |
| 7 | Palindrome | `palindrome` |
| 9 | Panopticon | `panopticon` |
| 10 | Kaleidoscope State | `kaleidoscope_state` |
| 11 | Portal | `portal_descent` |
| 12 | The Scanner | `scanner` |
| 13 | The Word Is the Window | `word_window` |
| 14 | Terms of Service | `terms_of_service` |
| 15 | Words Become the Face | `words_become_face` |
| 16 | Datamosh Memory | `datamosh_memory` |
| 17 | Pixel Rapture | `pixel_rapture` |
| 18 | Blueprint | `blueprint` |
| 19 | Palimpsest | `palimpsest` |
| 20 | Luxury Catalogue | `luxury_catalogue` |
| 22 | Silence Is the Drop | `silence_drop` |
| 23 | The Editor Is Watching | `editor_watching` |
| 1 × 12 | Ghost × Scanner (hybrid) | `ghost_scanner` |

### What the user's ratings taught (2026-11-28)

The user rated the 14 renders: **love** for chronophotograph (Wembanyama), double exposure (Oppenheimer), words
become the face (Alpöge), silence drop (Palantir) and portal (Nvidia); **ok** for luxury catalogue, datamosh,
ghost protocol and slit-scan; **no** for kaleidoscope, terms of service, blueprint, editor watching and
turntablism. The recipes now follow the rules that came out of it:

- **Open on the person.** No treatment touches the first shot or the intro clip; a form starts after the drop.
- **Effects are seasoning.** A treatment covers about half the shots at most (`every: 2`, `every: 3`), mixed
  with plain shots or another light form (chronophotograph mixes trails with an occasional portal).
- **The intro's own music never meets the song.** Every speech piece is mixed with `voice_only`: demucs
  (`voice.py`, cached in `work/cache/voice/`) strips the source's music bed when it is louder than -24 dB
  under the voice; a clean line stays untouched. Any failure keeps the original.
- **No watermarks.** `assets/<project>/watermarks.json` (`{"file glob": [[x0, y0, x1, y1], ...]}`) marks logo
  boxes as hard; every fill crop (tracked, scorebug and static) slides off them (`cliprender.avoid_hard`).
- **Non-English speech gets English captions.** `create --intro` translates a non-English intro line
  (`soundbites.translate_line`, one director call) and the captions show the English.
- **Catalogue entries name what is in the shot.** `items: [{match, from?, to?, name, line?}]` (source file
  name + source-time window) gives the real name and maker ("B-2 Spirit — Northrop Grumman"); unmatched shots
  fall back to the file's last word, never an invented price.
- **A silence drop must hit harder.** `boost` (dB) sinks the build, closes a low-pass over its last bars,
  goes fully silent, then slams the drop back with a boom and an impact; the mix is re-rendered and
  re-mastered, so the drop lands far louder than the build.
- **Full 9:16 frame, always** (user rule, later the same day). No square or letterbox band and no small
  picture inside black, even when a reference edit has one; no built-in style has a band any more. Forms that
  leave the frame mostly non-picture (panels with black gutters, typeMask's footage seen only through
  letters) count against it, so new work keeps to full-frame forms. A fitted shot (fitBlur: the whole 16:9 or
  4:3 frame as a band over a blurred copy) counts too: the round-2 renders set every fitted footage shot to
  fill (a 1965 4:3 Oppenheimer close-up, an anime intro whose face was wider than the crop, graphics), with
  a zoom where the crop's rows had to clear a logo; only curated stills (`still_*`) keep their fit.
- **Full resolution.** Create candidates are prepped at preview scale; `avant/run.full_res_base` re-preps
  them at the render's size (every render before 18:30 that day upscaled 540x960 proxies).

Not built yet: 8 Heartbeat (an ECG overlay), 21 Sidequest.exe (HUD bars and counters), 24 One Take (needs a
wide single-take source).

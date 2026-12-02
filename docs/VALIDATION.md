# Validation log

Two kinds of evidence, never mixed:

- **Synthetic (automated, `make test`)** proves mechanics against exact ground truth: generated media
  whose beats, bars, sections, cuts, rotations etc. are known. Passing these says the code does what it
  was designed to do. It says nothing about taste or about how messy real media behaves.
- **Real-world (this file)** is what happened on actual footage and music: the CC/public-domain corpus
  in `assets/real/` (licences in `assets/real/SOURCES.md`, git-ignored) and, later, the user's reference
  edits. Real-world findings are observations, often without exact ground truth; each says how it was
  judged (frame inspection, independent measurement, catalogue metadata) and what remains unverified.

Corpus (2026-11-27): 16 clips (VP9/VP8/AV1/Theora/H.264, 720p-1080p, one vertical, edited news packages,
handheld, stage lighting), 4 tracks (two EDM/club, one Asian-influenced acoustic, one orchestral with
rubato).

---

## M1 — ingest and shot detection (2026-11-27)

**Ingest.** All 16 clips ingested. Both Theora files (`budots_dance_video.ogv`,
`yokohama_lion_dance_vertical.ogv`) were flagged `codec:theora` (OpenCV cannot read them reliably) and
normalized to H.264 mezzanines; AV1/VP8/VP9 decode directly. The vertical clip keeps 720x1280. VFR was
reported for two clips by the downloader; ffprobe's average and nominal rates agree within 0.3% and packet
intervals are regular, so no normalization was triggered. *Unverified:* real HDR (PQ/HLG) footage — only
synthetic HDR-tagged clips were tested, so the VideoToolbox tone-mapping quality is unknown.

**Shot detection — failures found on real footage and fixed.**

| clip | old detector (HSV adaptive) | judged by | new (luma+edge + layout verification) |
|---|---|---|---|
| singhtoo_masked_lion_dance (static stage shot, colour lights) | 14 cuts at 59–67 s | frame strips: one continuous wide shot | 0 false cuts |
| tbilisoba_georgian_street_dance (handheld) | 0 | — | 5 candidates, all rejected by verification (layout corr 0.83–0.92) |
| zhangjiajie_tianmen_parkour_news (news package) | 2 cuts | frame strips around candidates | 4 cuts (20.7, 25.9, 31.2, 64.1) |
| nasa_orion_mission_control_broll | 3 | — | 3 (same) |
| nyc_chinatown parade (news package) | 10 | — | 12 candidates, all verified (corr < 0.31) |

Verification separates cleanly on this corpus: real cuts correlate < 0.35, lighting changes / handheld
jitter > 0.83 (threshold 0.55). **Open:** recall on news packages is still incomplete (several
zhangjiajie candidates at 13–18 s, 42–56 s are probably real but low-contrast; the clip is a grey/red set
throughout). A second, layout-based within-segment check is planned in M3.

## M2 — music structure (2026-11-27)

| track | tempo | judged by | structure |
|---|---|---|---|
| macleod_edm_detection_mode | 127.99 BPM, steady | catalogue: 128 BPM | drops 15.0 / 135.0 / 210.0 s. The first drop matches an independent measurement (low band jumps 29.7 → 42.5 dB between 14 and 15 s). Downbeat confidence low (0.01): the bass line is syncopated (onset pairs 0.35 s apart), so bar phase is uncertain. |
| macleod_club_diver | 93.33 BPM | catalogue: 140 BPM | **Mismatch.** 93.3 = dotted quarter at 140; the kick pattern is likely 3-3-2. Cuts still land on kicks, but bars/phrases are mis-measured. Known limitation (meter detection in syncopated music). |
| macleod_ishikari_lore | 82.0 BPM | not verified | two drops (46.1, 116.4 s) with builds before each; plausible from the energy curve, not listened to. |
| brahms_hungarian_dance_1 (strings) | flagged tempo-varying (spread 0.08) | rubato piece | correct classification; beats follow the local tempo curve. Section labels on orchestral music use EDM vocabulary and are only a rough guide. |

Before the pulse-clarity mask, the 6-minute EDM track was wrongly flagged as tempo-varying (spread 0.21,
from beatless breakdowns), which also left its tempo unrefined (129.2 BPM).

*Nothing here was judged by listening.* A human listening pass over drop/build placement is still owed.

## M3 — footage QC (2026-11-27)

Synthetic (`tests/test_qc.py`, one defect per clip, ground truth exact): black → blank (hard), heavy
blur → blurry, washed out → low_contrast, burned-in subtitles → text (boxes in the lower band), corner
logo → watermark (box located top-right), re-encoded/cropped copy → duplicate of the original (original
kept), 0.6 s cross-dissolve the shot detector misses → split there. Clean controls get no flags.

Real corpus, judged by inspecting frame strips with the detected boxes drawn:

| clip | finding | verdict |
|---|---|---|
| zhangjiajie_tianmen_parkour_news | station logo top-left (whole clip); date/location lower third 0–6 s; outro card 64–69 s; grey set flagged low_contrast in places | logo, lower third, outro all correct; low_contrast is a fair description of the flat grey set |
| budots_dance_video | channel logo bottom-left found as watermark; the bottom-right logo (fragmented red lettering) is not, but shows up as text where the background is bright | partial: both logos end up as avoid boxes for the crop, by two routes |
| jumpstyle_shuffle_dance (handheld) | first version: 20 false splits and text on foliage/limbs in 40% of segments. After requiring each side of a transition to be stable over its whole half-window, and captions to persist across samples: 1 split, 1 weak text hit | fixed (and still 0 text hits after the persistent-edge change); the remaining split at ~5 s is a camera lurch, not a cut |
| nyc_chinatown parade (news package) | "CNS" bug top-left found; captions run through most shots. A single-frame text detector found them only over calm backgrounds (2 of 6 inspected frames); running it on edges that persist over 0.33 s (captions hold still, crowds move) found 5 of 6 (the 6th is mid fade-in) and 18 of 36 segments flagged text | logo correct; caption recall much improved, still not complete (text flag is a soft penalty, not an exclusion) |

What did not work and was dropped: flagging "subject too wide for a 9:16 crop" from motion alone. On
synthetic footage a zoom and two subjects far apart give the same motion profile; the measure
(`crop_capture`) is recorded but not flagged. Subject boxes from Gemini (M4) are meant to decide this.

Known limits: the text detector is heuristic (no OCR model) and misses captions that touch dense
texture (seen on a fractal background in synthetic tests); stylised or fragmented logos can be missed;
duplicate detection is perceptual-hash based and finds re-encodes/crops, not the same scene shot
twice from different angles.

## M4 — Gemini footage analysis and storyboard director (2026-11-27)

Mocked (`tests/test_ai.py`, fake transport, no network): response cache (survives a new job, keyed on
model, role, prompt, schema and image content), per-job call budget, retries on 429/5xx, role -> model
routing, tag cleaning (clamped scores, unknown enums, degenerate subject boxes), subject box -> crop
centre and `wide_subject`, budget exhaustion -> heuristic tags, storyboard slots identical to the plan's,
director mistakes rejected by the planner (unknown ids, back-to-back repeats, slow motion in high-energy
slots or styles without it, picks too short for their slot), Gemini failure -> heuristic storyboard,
pipeline records usage and storyboard in analysis.json.

Live (`make test-gemini`, real key, `gemini-3.8-flash`, max 4 calls): tags returned for synthetic
segments and a storyboard that fills every slot.

Real footage (6 CC clips: Shanghai light show, Lujiazui timelapse, Shanghai night skyline, Hong Kong drone,
Beijing park games, Zhangjiajie news package; Kevin MacLeod "Ishikari Lore"; topic "China rising: neon
megacities and ancient mountains"):

- Budget: 10 calls on the first run (8 tagging batches of up to 16 segments, 2 director: brief +
  storyboard), 33k prompt / 21k output tokens; all 90 usable segments got Gemini tags. A re-run with
  unchanged inputs costs 1 call or none (cache).
- Tags read correctly on the frames checked (e.g. "magenta light fan bursts from the Oriental Pearl
  Tower", "drone retreats, unveiling a curved sandy beach"); every Zhangjiajie segment was tagged
  `logo` (correct: station bug) and 15 `captions` (correct: lower thirds).
- Storyboard: concept "a cinematic journey bridging coastal ridges with Shanghai's laser-lit skyline";
  hook = aerial bay reveal, hero + punch on the drop = light-show burst, outro = the drone pull-back. A
  coherent arc, though "ancient mountains" ended up represented by the Hong Kong coastline: the only
  mountain footage (Zhangjiajie) carries a logo and captions, which the director was told to avoid.
- Found and fixed on this run:
  - QC flagged all 14 Lujiazui segments `watermark`: a white roof in a locked-off timelapse passes the
    persistence test exactly like a logo. Gemini, which sees the frames, listed no logo for any of them
    and a logo for all 24 Zhangjiajie segments, so a Gemini look without a logo now vetoes the
    deterministic watermark flag (38 -> 24 flags, all correct).
  - 2 of 10 director picks were shorter than their slots and were silently replaced. Rejections are now
    written to plan notes, and a short pick first grows into the contiguous pieces of the same cut-free
    shot (segments are <= 3 s chunks of longer shots).
  - Tagging took 348 s for 8 calls, and 250 s even when every response was cached: building the cache key
    required the JPEG strips, and OpenCV seeking in VP9/webm hit 44 s stream timeouts under load. Strips
    now come from one ffmpeg decode per batch, the cache key is file identity + segment spans (a cached
    run decodes nothing), and 3 batches run concurrently.

## M5 — reference edits -> presets (2026-11-27)

No real reference edits yet (the user will add some); everything below is synthetic or a round trip.

Synthetic (`tests/test_reference.py`): FFmpeg-built 17 s vertical "edits" with their own 120 BPM music,
built independently of the planner so the ground truth does not share its assumptions. Reference A cuts
every 2 beats, flashes white for 2 frames on every 4th cut, has one 2x frame-repeat slow-motion shot, one
decaying impact shake, a grade (saturation x0.45, contrast x1.25, warm colour balance) and 10% letterbox
bars. Reference B cuts every beat with no effects or grade; A_raw is A without the grade (colour
statistics depend on content, so the grade is measured against its own ungraded control).

| measured | truth | result |
|---|---|---|
| cuts (A, B) | 16, 32 frame-exact | all within 1 frame, no extras |
| tempo | 120 | 119.9 |
| median shot in beats | 2, 1 | 2.0, 1.0; 93-97% of cuts on a beat, none on the off-beat |
| flashes (A) | 4 at known frames | 4, exact frames; 0 in B (whose bright/dark shots alternate every 15 frames, which a naive luma-spike test called 9 flashes) |
| shake (A) | one burst in a known shot | one, inside that shot; 0 in B |
| slow-motion share (A) | 1.0 s of 17.1 s = 0.058 | 0.051 |
| letterbox | 0.10 | 0.099 |
| saturation vs ungraded | x0.45 (plus the colour-balance effect) | x0.575, stable over 3 seeds |
| warm cast (Lab b vs ungraded) | positive | +1.1 to +1.7 |

The resulting presets differ the way the references do (2 vs 1 beats per cut in groove/drop, flashes and
drop shakes only for A, letterbox only for A, warm tint for A), and planning the same music with each
gives slots of 2 vs 1 beats. Gemini insight (mocked) flows into the preset's description, typography and
creative instructions, and from there into the storyboard prompt; a Gemini failure still yields the
measured preset.

Found while building it:
- HSV saturation went *up* on the graded reference (x0.97 on one seed): a warm cast adds saturation.
  Saturation is now Lab chroma spread around the frame's mean colour, so cast and saturation are separate.
- Shake from raw shift magnitude fired on rotating/animated synthetic content (0.29 events/s with no
  shake); it now needs confident phase correlation and a direction reversal within 3 frames.
- Slow motion from "frames that barely change" counted static shots (0.28 share with one 1 s slow-mo
  shot); it now needs a near-zero difference between two moving frames. Blended or optical-flow slow
  motion leaves no repeats and is not detected.
- Averaging one letterboxed and one plain reference gave a half-height bar; letterbox now needs a
  majority. Measured shot-length bounds only widen the base style's limits, so short references cannot
  make a section's pacing unreachable.
- One synthetic cut (cellular automaton -> grid) is missed by the adaptive shot detector in a variant
  layout: two sparse high-contrast patterns look alike to luma + edge statistics. Not seen on real cuts so
  far; the default synthetic layout avoids that pairing, and the test allows one miss.

Not measured yet: zooms/punch-ins, transitions, speed ramps, text animation; typography beyond "is there
text, where, at the start" is left to Gemini.

### M4/M5 real render and round trip (2026-11-27)

The China run above, rendered (`output/older/m4/m4-real-china.mp4`, verify OK: 1080x1920, 30 fps, 17.58 s,
h264/aac; 9 Gemini calls after the cache-key change, all director picks accepted). Contact sheet
judgement: crops keep the Oriental Pearl Tower and skyline in frame, the drone reveal bookends the edit,
letterbox + grade read as "cinematic". Not yet worth posting: 6 of 10 shots show the same tower, two flat
daytime timelapse shots sag in the middle, and the topic's "ancient mountains" are absent (the only
mountain footage carries a station logo and captions). This is the kind of judgement the critique loop
(M6) is meant to act on.

Round trip: `analyze_reference` on that render, checked against its own plan.json and style:
all 9 cuts found at the exact frame with no extras; tempo 81.99 (plan 82.0); letterbox 0.099 (style
0.10); 1 of 2 flashes found (the other is a 0.9-intensity flash over an already bright frame); no false
shakes; slow-motion share 0.015 (none used, below the 0.15 threshold). Vignette measured 0.50 for style
0.45, so the preset factor was changed from x1.5 (a guess) to x0.9. Two weak spots: downbeat sync reads
0% (the excerpt's own bar phase differs from the full track's), and the small letter-spaced title was not
detected as text, so typography is left to Gemini insight.

## M6 — critique loop and three interpretations (2026-11-27)

Mocked / synthetic (`tests/test_variants.py`): interpretation transforms (slow_burn doubles beats per cut
outside drops, rapid_fire halves them, signature is the style unchanged); a second music window overlaps
the first by at most half; the three hook strategies open on different shots (calm opener moves less than
the kinetic one; this caught a blanket "suits: hook" bonus that made all three strategies pick the same
shot); three variants of the synthetic job are pairwise distinct by the measured test, with cut rates
ordered rapid_fire > signature > slow_burn; revisions (replace, swap, effect, retitle, pacing; invalid
ones ignored with a note) leave their inputs untouched; after a pacing change picks are remapped onto
the new slots; the loop keeps every version, picks the best score (v1 of v0..v2 in the test), writes
index.md and compare.mp4, and stops when a revision changes nothing (found when a "flash on slot 0"
revision produced an identical plan and its critique came back from the response cache). E2E: real
540x960 previews with audio for two versions, the second reusing every cached proxy.

### M6 real: China, three interpretations with critique (2026-11-27)

`make --variants 3 --critique 2` on the six China sources and the 82 BPM folk track (critic and director
`gemini-3.8-flash`). Judged from `variants/index.md`, each `versions/index.md` with the critic's verdicts,
and contact sheets of the finals.

- All three variants pass the distinctness check. Cut rate goes rapid_fire > signature > slow_burn; their
  music windows and hooks differ. Every final passes verify.
- Gemini usage stayed far below the 60-call cap: 12 real calls plus 9 cache hits on the first run; the
  reruns mostly hit the cache.
- **Critic scores plateau at 4/10 (one 5) on every version.** The critic is consistent and specific. It
  names broadcast captions on the parkour news clip, three Pudong skyline sources that look alike, and
  the "ancient mountains" half of the topic that the footage cannot show. None of that is fixable by
  re-editing this corpus, so v0 usually stays the best version. Scores do not fall either.
- What the loop showed and what changed:
  - It reversed its own pacing advice (asked for a faster drop, then called rapid cutting off-brief). The
    critic now gets its earlier rounds and is told not to undo a revision unless the preview got worse.
  - After a pacing change, a split slot was filled with an off-theme shot. Split slots now take an unused
    shot from the parent's source.
  - It asked twice for a replacement that the per-shot cap rejected, because the rejection was silent.
    The alternatives it sees now leave out shots at the cap. Planner rejections of its picks are written
    into the round history ("slot 5 pick … rejected (more than 2 pieces of one shot)").
  - It "fixed" a captioned clip with another piece of the same captioned news package, chosen by its
    file name (zhangjiajie). The alternatives now leave out text- and logo-flagged segments when at least
    five clean ones exist, and show each one's QC issues.
- A failed preview render (Remotion frame timeout while `calm` paused the heavy job) used to crash the
  whole job. It now ends the loop, keeps the best version so far, and renders that one. The Remotion
  timeout is 180 s with one retry (`EDIT_ENGINE_RENDER_TIMEOUT_MS`).

Final run (`output/latest/china-{signature,slow_burn,rapid_fire}.mp4`, job 20261127-034158). It had the
history fix and the per-shot cap, but not yet the alternatives filter. All three finals pass verify.
Gemini: 12 calls, 9 cache hits (3 director, 9 critic). Contact sheets:

- signature (10 clips) moves from aerial coast to tai chi to the skyline at dusk, then the laser show,
  then back to the coast. One captioned parkour clip remains.
- rapid_fire (20 clips) cuts in short sequences: 3 coast aerials, 3 tai chi, skyline, lasers. But it
  opens on parkour and ends on four parkour pieces, two of them captioned. There is one near-black frame.

The "planning" timing reads 420 s. Unverified: it is likely wall time spent while `calm` runs from
other sessions paused the heavy job, since the timings record wall time, not CPU time.

## M7 — real-world eval (2026-11-27)

`heavy edit-engine eval` runs four scenarios over the corpus and writes `work/eval/<stamp>/report.md`
with verify status, plan statistics, a round-trip measurement of the rendered MP4 (planned cuts found
again by the reference analyzer), and a contact sheet per edit. Quality was judged from the contact
sheets and the director's and planner's notes.

First eval, before the fixes below (work/eval/20261127-024730):

| scenario | clips | cuts/s | on beat | sources | render check |
|---|---|---|---|---|---|
| china | 10 | 0.51 | 89% | 4 | 9/9 |
| tech | 23 | 1.23 | 100% | 2 | 19/22, +1 |
| dance (read as 93.3 BPM) | 20 | 1.07 | 100% | 4 | 18/19, +1 |
| rubato | render failed (Remotion frame timeout under machine load) | | | | |

Final eval (work/eval/20261127-033836), all four verify OK:

| scenario | clips | cuts/s | on beat | sources | render check |
|---|---|---|---|---|---|
| china | 10 | 0.51 | 89% | 6 | 9/9 |
| tech | 23 | 1.23 | 100% | 3 | 19/22, +1 |
| dance (140.0 BPM) | 30 | 1.69 | 100% | 7 | 27/29, +1 |
| rubato (136 BPM, tempo drifts) | 30 | 1.53 | 100% | 3 | 26/29, +1 |

The render check finds 90-100% of planned cuts in the rendered video. Misses are cuts between two similar
shots of one source. A flash creates the one extra cut. China's 89% on-beat is not a timing error: one
cut sits on an onset in a half-beat slot.

Findings and fixes:

- **3:2 tempo error.** Club Diver (140 BPM) was tracked at 93.3 BPM because its dotted kick pattern
  favours a ternary reading. Fix: a binary-metre score (high-band onset autocorrelation at 1, 2, 4 and 8
  beats) tests tempo x1.5 and /1.5. It switches only if the alternative wins by more than 1.15x.
  Synthetic test on a constructed envelope; real check: 140.02 BPM. A synthetic audio reproduction did not
  work, because the synth hats sit above the high band and the kick click leaks into it.
- **One subject everywhere.** The China edit showed the Oriental Pearl Tower in most slots. The tech edit
  used 7 of 23 slots for pieces of one rocket-streak tracking shot. Fixes:
  - storyboard prompt rules: no subject in more than about a third of slots; at most two pieces of a shot;
  - a planner cap on director picks per shot, max(2, ceil(1.5·slots/shots));
  - a fill penalty for repeated shots.
- **Round-robin cutting.** The fill alternated sources on every cut. Now it groups 2-4 related shots into
  short sequences: a weaker same-source penalty, plus a prompt rule.
- **Dark low-contrast shots and untagged blur picked as heroes.** low_contrast is now shown to the
  director as an issue. The catalog lists Gemini-tagged segments first, and the QC quality weight in the
  fill went up.
- **A title card in a drop.** Gemini described it as a title card, but the text detector missed it.
  Descriptions that match card words now add the text flag.
- **Contact sheets were silently empty.** FFmpeg 8 removed `-vsync`; now `-fps_mode vfr`, with a
  regression test.
- **Flaky QC tests.** FFmpeg's `gradients` source is not deterministic without explicit colours and
  points, even single-threaded. synth.py now passes them.

Corpus limits (not engine bugs): "zhangjiajie" is a captioned parkour news package with no mountains; three
of six China sources show the same Pudong skyline; the "servers" clip is one static captioned globe
infographic; the falcon launch is one long tracking shot that goes near-black.

Open issues, not fixed:

- Big signage crops: subject-aware crops sometimes frame a sign, e.g. SPACE lettering in the tech edit.
- The per-shot cap is loose when the pool has few shots. Tech still uses about 4 dark streak pieces
  (cap 6).
- Captioned footage is penalised but still used when the pool is thin (China, one parkour shot).
- Critic scores plateau at 4-5/10 on this corpus. The loop can only re-edit, not find better footage.
- No cross-job learning: critic lessons apply within one job. Lasting improvements come from code rules
  like the ones above, and analysis/Gemini caches make reruns fast.
- Rubato: beats track a steady 136 BPM while the strings drift. Cuts land on tracked beats; they are not
  verified against the music's real pulse changes.

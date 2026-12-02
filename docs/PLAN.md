# edit-engine — Plan

Goal: given a topic, music and footage, produce vertical 1080x1920 edits that perform on TikTok: people stop
scrolling, watch to the end, rewatch and share. **The finished video is the only measure.** Tests, line
counts and features are not evidence of a good edit; 2,000 lines that make exceptional edits beat 20,000
that make mediocre ones.

**New goal (2026-11-29): an autonomous creative studio, not an automated editor.** It should make original
audiovisual work the user would post: edits that start from an artistic premise, feel recognisably ours,
and reward a second watch. The Palantir milestone still stands as the hardest test of that.

## Studio review (2026-11-29): what three days of output actually show

Evidence: 14 avant verdicts with notes, 91 songs rated by ear, the Palantir notes, 11 references the user
found, the gallery's top 10, and frame strips of every loved edit. The taste model (`taste_model.json`,
docs/TASTE.md) records what the user said; this section says what I conclude from it.

1. **Our best work was directed by eye, not designed by the LLM.** The top 10 is hand-curated story specs,
   template remakes and avant forms chosen per subject. `create` (Gemini designs) rarely reaches it. The part
   that works is a director who *watches* the footage and a compiler that owns every frame. So the studio's
   director is the agent with eyes (Claude looking at frames and sheets). Gemini is cheap bulk eyes (tags,
   transcripts) and a weak judge. Build tools for that director: search, sheets, animatics, checks. Not more
   autonomous LLM layers.
2. **Effects came last, so they decorated.** Avant forms re-cut a finished montage whose footage was chosen
   for a different idea, so most forms only acted before or after the drop. Every form the user loved was a
   metaphor for its subject: memory over Trinity, a mathematician made of words, a portal into NVIDIA.
   Every rejection was decoration ("why does the style ... fit jensen"). **The premise has to pick the
   technique, the technique picks the shots, and the shots are found for it.**
3. **Audio is the most frequent failure and the least invested part.** 5 of 14 avant notes and 2 of 5
   Palantir notes are about sound: the intro's own music under the song, a level jump at 10 s, a drop that
   isn't louder after the silence, speech not from the person on screen. The judge can't hear any of it (it
   called a 233 ms offset identical). Sound needs measured checks and craft (stems, loudness contour, hits
   tied to picture), not more visual effects.
4. **Volume over depth.** 100+ renders in three days across 5 pipelines (make, create, avant, remake,
   story, plus mog). The user now reviews daily and has said: no rerenders until they've watched a version and
   asked; make new edits instead. Each render has to be considered: judge it as an animatic first, render
   once.
5. **The judge is not taste.** Gemini is position-biased and sync-blind, and 1 fps until yesterday. The
   user's verdicts are the only ground truth, and real audience numbers are the next one. Nothing posted yet
   means no audience data yet.
6. **Footage is still the ceiling, and it is gathered by topic, not by need.** Libraries come from topic
   searches (keynotes, promos, highlight reels). A concept like "the orb that watches" needs specific shapes:
   an iris, a lens, a radar dome, the planet. Discovery has to start from the shot list a premise writes.
7. **Nothing is designed for the rewatch or the share.** No loops, no hidden detail that only lands the
   second time, no recognisable signature. A format becomes a trend when its device is instantly readable and
   copyable: one move you would know anywhere. That is what "original" should mean here, not more effects.
8. **Iteration latency is the shared machine.** Two heavy slots held for hours by other jobs, `calm` holds,
   and a memory crash this morning. Waiting for a full prep and render to learn that a cut is in the wrong
   place is the slowest loop we have. An ffmpeg animatic answers that in seconds.

## Priorities (ruthless: ordered by impact on the finished video)

**S1. Treatment-first edits** *(started 2026-11-29: `treatment.py`)*. A treatment is a story spec that starts
with a premise (idea, why this subject, setup / turn / payoff, edit type), names its technique, and builds the
technique into the cut rather than painting it on. New original devices, each with a reason to exist:
- **Chant**: the subject's own line chopped into the build on the song's grid (1/4, then 1/8, then 1/16
  notes), the picture stuttering on their mouth in sync, and the drop on the frame after. Repetition turns a
  sentence into a mantra, or a sales pitch into a prophecy. The sound *is* the edit.
- **Orb lock** (eye-trace continuity as a form): every shot cropped so its anchor (an iris, a lens, a radar
  dome, a head, the Earth) sits at one screen point and one size, so each cut transforms the orb instead of
  jumping. Palantír means seeing stone; the stone never moves, the world around it does.
- **Afterimage**: a flash burns a negative print of its shape into every shot after it, fading and flaring on
  the downbeats, the way a retina does. Trauma as a visual motif: he can never unsee it.
- **Made of moments**: the last shot zooms out from one tile to the subject's face built from every frame of
  the edit, then loops to the first frame (rewatch reward: the whole edit was the portrait).
- **Silhouette window** (needs the matte, S6): the subject's outline becomes a window onto their work. The
  clean double exposure the user asked for.
Every treatment passes `taste spec` (premise.why) before a frame is rendered.

Status 2026-11-29:
- **Chant: built and rendered.** `treatment.py` chant. Beat-grid steps end exactly on the drop, with
  subdivisions, silent holds and speech onsets snapped. Each slice is levelled to its whole hit. The build plays
  over the song's demucs instrumental, and each hit's picture stays inside one camera shot. Edit:
  `output/studio/jensen-more-you-buy-chant.mp4` (Gangnam Style, 18.3 s; taste check clean, drop +6.3 dB).
- **Afterimage: built and rendered.** `afterimage.py`. A burn beat masks the bright region of the planned proxy
  frame and works out the complementary colour. The ghost shows from the next cut, fixed on screen and
  difference-blended (ClipOverlay mode `difference`). It halves every N beats, swells on the beat, wipes on a
  clear beat, and carries into the loop. `before` shots, `hush` and `@black` let a black, silent beat before the
  drop show only the ghosts. Edit: `output/studio/starship-every-explosion-burned-in.mp4` (Live Another Day).
  Previewing the ghosts before the render: composite 0.25-scale proxies at chosen frames (about 5 s), because the
  animatic does not draw overlays: `python -m edit_engine.afterimage preview <job> --frames ...` writes that sheet.
- **Orb lock:** `anchors.py` (circle / eye anchors, `crop_for`, `scan`) is ready. It waits for footage: the
  Palantir library has no large iris or lens for the payoff shot (S4).
- **Silhouette window: built.** `window.py`. A treatment `window` entry names a beat, which picks the shot. That
  shot's planned proxy gets a Vision person matte; the layer renders as the shot's twin and is composited inside the
  silhouette (luma blend shaded by the subject's tones, outside dimmed or kept, `ramp` eases it in). The result is
  cached and attached as ClipOverlay mode `replace`. With `into: "next"` the window shows the next shot's own footage,
  ending on that shot's first frame: the subject sees it a beat before we do, and on the cut it fills the screen in
  continuous motion. Layer `zoom` frames past a source's UI text. An off-beat drop gets a fractional beat position.
  Edit: `output/studio/karp-sees-it-first.mp4` (Alex Karp, ski slopes). Preview the windows before the render with
  0.25-scale composites (`afterimage preview` shows replace overlays): about 1 min per window at 0.25 scale.
- **Made of moments:** not started.

**S2. Audio craft.** Stems by default for any intro with a music bed (demucs is installed). A loudness contour
the compiler plans: build, silence, the drop as the loudest moment, measured by `taste check`. SFX only where
the picture motivates them (an impact on a hit, a riser into a silence), never spam. Level jumps checked on
every render. **Drop lift before the render: built 2026-11-29** (`droplift.py`, run by every treatment). It mixes and
masters the plan's audio the way the render will, about 4 s, and measures it the way `taste check` does. If the drop
is not 2 dB over the loudest moment before it, everything before the drop is lowered. It predicted -2.27 dB on the
Starship plan, and the render measured -2.3. Next: run it in `story`, `create` and `remake` too (story.py was being
edited by another session).

**S3. Taste in the loop.** `taste brief` goes into every director prompt and every spec I write; `taste check`
runs on every render and its findings go into the review page next to the video. Each rating round adds evidence
to principles, and promotes or drops hypotheses. Blocker found 2026-11-29: the gallery's ratings worker
answered 404/403 (not deployed, and Python's user agent is blocked). **Resolved the same day:** `sitegallery status`
sends its own user agent and the worker answers; it held 0 ratings at 04:48.

**S4. Need-driven footage discovery.** The treatment writes a shot list ("a radar dome filling the frame, centred").
A cross-library index of every tagged segment (descriptions, subjects, composition) answers it from what we
have; `anchors scan` finds shapes; what's missing is fetched (yt-dlp, archive.org) and tagged into the project.
Prefer one perfect shot over three adequate ones.

**S5. Iteration speed.** `animatic` (ffmpeg rough cut from a plan in seconds: no prep, no Remotion, beat ticks,
flashes) is the default preview; `--frames A-B` previews one moment; render only once the animatic convinces.
Proxies already cache by content; keep it that way.

**S6. Compositing instruments.** A person matte via Apple Vision (on-device, no download; `matte.py`): clean
double exposure, silhouette windows, text behind the subject, trails only on the subject. A few precise
instruments beat twenty effects.

**S7. Converge the pipelines.** Treatment/story specs are the one hand-curated format. `create` should emit a
treatment for the director to refine, not render on its own. Delete the legacy `make` path once `eval` runs on
`create`.

**S8. Audience truth.** Once the user posts, attach views, watch time, completion and shares per edit (the niche
probe already reads public TikTok metrics) and weight them above my judgment and the judge's.

Not doing (decided): more avant overlays over finished edits; more Gemini judge prompt rules; more styles as
JSON variants of the same montage.

## First-principles review (2026-11-28)

What actually stood between the engine and a great edit, most fundamental first:

1. **The judge was half-blind.** Every video sent to Gemini (pairwise judge, reference critic, reference
   study) went without `fps`, so Gemini sampled **1 frame per second**. On Dominance it reported cuts on a
   1-second grid and missed 5 of 15 shots; at 8 fps it found all 14 cuts within 0.05 s, plus the ramps and
   flashes. Every "promotion", every judge-derived prompt rule and the whole reference playbook were built
   on a model that could not see the editing. **Fixed** (`ai/gemini.py` `video_image`: 8 fps, capped at 480
   frames). The playbook was re-studied at 8 fps and overturned three rules (below).
2. **The judge is also noisy and biased.** Re-judged at 8 fps, seed 11 beats Dominance in both orders on
   gemini-4-neon, but gemini-4-argon picks whichever video it sees first (pure position bias), and so did neon
   on seed 12 vs Dominance (each order: "clear" win for the video shown first). Literature:
   position bias flips ~25% of verdicts and a judge prefers its own model's output. A "slight" verdict is a coin
   flip; the old prompt was a patchwork of rules each justified by one such verdict (hill-climbing on noise).
   **Rule from now on:** a change is kept only if it wins both orders, and a prompt rule needs either the
   user's words or a pattern across several references, never one verdict. The user's A/B picks are the
   only ground truth, and the judge must be calibrated against them.
3. **The director chose shots blind.** It saw 240 lines of text tags ("jet, impact 0.8") and could not tell
   a breathtaking flyover from a flat dashboard. **Fixed:** contact sheets (`ai/board.py`, 14 sheets of 18
   numbered 9:16 tiles, ~20k tokens) go with every design call; the prompt says choose with your eyes.
   The sheets also exposed how much filler the library carries (conference networking, data tables).
4. **The idea came last.** Shots and pacing were designed in one call; the "concept" was whatever the
   top-ranked quote implied, and the three bets differed only in structure. Every edit the user loves is
   an idea first (the news anchor reinstating Jensen, "if it works" over SPQR, a Thiel line answered by a
   logo roll call). **Fixed:** `ai/concepts.py` writes several ranked premises (setup, turn, payoff,
   ending, risk) and each parallel design executes a different one.
5. **Shots started at an arbitrary frame.** Every clip began at its segment's first frame, so the action
   peak fell wherever it fell. The most cited technique among pro editors is landing the motion apex on
   the beat. **Fixed:** `apex.py` measures each shot's motion peak (synthetic ground truth: within 2 frames)
   and the compiler moves the in-point so the peak opens a beat-length shot, lands on a held shot's inner
   beat, or falls in a ramp's slow moment.
6. **The look didn't match the references.** The references measure saturation ~0.06 after the drop
   (near monochrome) with a natural-colour quote before it; our grade was saturate 0.55 everywhere.
   **Fixed:** two-world grade (`styles.DropGrade`, palantir: x0.3 saturation, x1.12 contrast from the
   quote -> drop cut).
7. **The footage ceiling.** Most of the library is promo and conference video found by search. The board
   makes it obvious: there are maybe 40 truly striking shots. Better selection can't fix missing footage.
   Needs the user (below) and later topic-driven discovery.
8. **Iteration is slow.** A create run is ~20 min (library 35 s cached, design ~5 min, compile+render
   ~3 min, critique ~5 min). Most of it is model latency and full re-renders of unchanged clips.

Rules overturned by the 8 fps playbook (they came from the 1 fps study or judge):
- "ONE speed ramp, forced onto the drop's hero shot": the Palantir references play footage at normal
  speed. The compiler no longer forces a ramp; at most one survives, on a shot with a real motion peak.
- "Never four equal shot lengths in a row": the references' drop is mostly one beat per cut; variety comes
  from content clusters that escalate in scale, a mid-montage breather and one recognition spike.
- "Only a plain hard cut into the drop": also a pre-drop bridge (punchline word stamped, logo over the
  speaker, a half-beat black pause).
Confirmed: no shake (16 of 20 refs), flashes only at chapter pivots (now capped at 3/s, WCAG), few SFX.

## Principles

- **The AI designs, code compiles.** Gemini designs the idea, hook, structure, soundbites, shots, accents
  and ending in musical/content units; deterministic code turns it into frames, measures what it must
  (beats, words, motion peaks, subjects) and validates every choice. Same inputs + seed + cache = same plan.
- **References define taste**: principles extracted by watching them properly (8 fps, with audio), plus
  measured evidence. The user's picks and words outrank references; references outrank the judge.
- **Judge pairwise, both orders, matched resolution, against the user's calibration.** No absolute scores.
- **Ruthless about code**: a feature that doesn't measurably improve the edit is deleted, not maintained.
- Shared Mac: renders and long analysis under `heavy`, test suites under `calm`.

## Roadmap (ruthlessly ordered by impact on the Palantir edit)

### Done in this review
- 8 fps video for every Gemini call; Palantir playbook re-studied; prompt and compiler rules re-derived.
- Visual director (contact sheets), concept-first designs, motion-apex in-points, two-world grade, flash cap.
- The critique loop keeps a revision only if it wins both orders (`judge.compare_both_orders`); it used one
  order with the parent always shown first, which with this judge almost always kept the parent.

### R1 Calibrate taste to the user (judge side done 2026-11-28; user agreement waits for picks)
- **Done: calibration harness** `python -m edit_engine.ai.judgecal --base <edits> --real a::b` builds
  known-answer pairs (an edit vs a copy with one defect: 7-frame A/V offset, 1.5 s freeze, blurred first 2 s,
  washed-out grade, cut-off ending), judges both orders per variant and writes work/judgecal/<stamp>/report.md.
  The user's review-page favourites join automatically as pairs (favourite beats each other candidate).
- **Done: matched resolution**: every judged video is a cached 540x960 copy (`judge.matched`).
- **Done: debiased judge**: promotions use `noted` (notes on each video, then the comparison, one call).
  gemini-4-neon, 10 known-answer pairs: `pair` and `noted` 8 right / 0 wrong; `noted` no splits, 0.50
  first-shown, same verdict in both orders on 5/5 real pairs (`pair`: split on 2 of 3). Text-only `notes`
  breaks its JSON half the time; per-video score totals got 3/10 wrong. gemini-4-argon scores the same on
  the known-answer pairs (both variants 8 / 0 / 0 split), so they can't separate the models; argon's real-pair
  consistency is unmeasured (it followed position on the one real pair tried earlier). Neon stays.
- **Finding: the judge is blind to sync.** Both models call an edit and its 233 ms-late copy "identical".
  Beat and lip sync must stay deterministic (compiler, apex); never let the judge arbitrate timing.
- **Done: QC burned-in text**: Gemini's footage tags list "captions" for shots the line detector misses (the
  Bilderberg lower third); they now flag `text`. 7 of 8 sampled extra flags really carry text.
- **Open (needs the user): judge agreement.** Pick favourites in review.html (seed 11, seed 12); judgecal
  then reports agreement. Until it is >75% on 20+ pairs, the user's picks decide promotions.

### R2 Footage that deserves the edit (needs the user, then ~2 days)
- Curate a "hero shelf": the ~40 striking shots (board + user picks) the director must prefer.
- Topic-driven discovery: the concept names missing shots ("Karp with the sword", "Maven targeting HUD",
  "NYSE bell"); search yt-dlp for them, ingest, tag, show on the board. Generative fill (Gemini Omni Flash
  ~$0.10/s, needs AI label) only for generic shots, only with the user's OK.
- Source resolution: re-download 720p sources at max quality (punch-ins and crops starve at 720p).

### R3 The cut itself (~2-3 days)
- Elastic rhythm (BEAT 2026): a dynamic program over bars weighted by energy decides where the montage
  cuts fast and where it holds, instead of the director guessing beats per shot.
- Motion continuity: match direction and screen position across cuts (pairs from the board), match cuts.
- Clusters that escalate (software -> one aircraft -> fleets -> orbit) checked by the compiler.
- Seamless loop ending (the references' match-motion bookend) as a compiler option.

### R4 Polish layer in Remotion (~2 days; Remotion 4.0.547 already ships it)
- `@remotion/effects` (GPU): real LUT grade, film burn / light leak at chapter pivots, chromatic aberration
  on the climax, shutter-angle motion blur; `--gl=angle` so WebGL uses Metal. Move effects out of the
  per-clip Python prep so changing a look no longer re-preps clips.
- **Done 2026-11-28: typography pass** (the user: our text was "very bad aesthetically"; study of 20+
  reference frames). Every text now cuts in and out on integer frames (no slam, blur, shake, pop or fade) and
  never wears the outline rim. Impact = a one-line Tinos (Times) stamp on the speaker's eye line, word by word;
  `drop` = one word filling the frame (Thorfinn "YOU", optional 2/2 strobe); kinetic = League Gothic caps with
  wide tracking, a word per beat, repeated words stacked; captions small and centred (symmetric margins),
  the key word picked by meaning (`ai/emphasis.py`) lifted grey-to-white (`bright`), in an accent (`color`) or
  big above the line (`tier`); the name tag is a cream corner tag. Real italics bundled. Stamps hold <= 2 s.
  Styles carry a type pair (body + display). Still to do: logo roll call, knockout / footage-filled letters,
  person matte so a drop word can sit behind the head.

### R5 Fast iteration (~1-2 days)
- Cache compiled clips by content hash; re-render only clips that changed; `--frames` partial renders.
- Design-only reruns against a cached library (target: < 5 min from prompt change to watchable preview).
- Delete the legacy `make` path (planner, storyboard, variants, critic, evaluate, director and most of
  pipeline: ~1.9k lines plus their tests) once `create` covers `eval`; one pipeline to maintain.

### R6 Learn from TikTok (when an edit is worth posting)
- Post, then attach views / average watch time / completion / shares per edit; the creative parameters of
  each render are already saved. Treat duration, cut rate, hook type as experiment variables.

## What I need from the user
0. **(2026-11-29) Rate the studio edits** on `output/studio/review.html` (served at
   http://127.0.0.1:8780/studio/review.html by `reviewpage serve output/`) with a note on each: they test the
   new formats (chant, afterimage), and a note on *why* teaches the taste model more than the verdict does.
   Orb lock needs footage with a clear circle or eye (a launch through a porthole, a lens, a moon); a link helps.
1. **10 minutes in `review.html`**: pick the better of each pair and type a note. This calibrates the judge
   (R1); nothing else improves taste as fast.
2. **More Palantir/Karp edits you like, and 2-3 you dislike** (links are fine). The liked set is 5, mostly
   other topics; the Palantir playbook still leans on ones I found.
3. **Better source footage** where you have it: AIPCon keynotes and Palantir product films (Gotham,
   Maven, TITAN, AIP) at max resolution, Karp clips where he fills the frame, CNBC/Bloomberg segments
   (ticker, NYSE), the Karp sword clip at full quality.
4. **Music**: the TikTok sounds the top Palantir edits use (names are enough; post with the TikTok sound).
5. **Decisions**: OK to try generative video for generic missing shots (~$1-5 per usable shot, AI label)?
6. Later: post the best edit and share its analytics.

---

## History
- Phases 0-2 (2026-11-26/27): ingest (VFR, rotation, HDR, interlace), shot detection, QC, music analysis
  (tempo + 3:2 correction, beats, sections, drops), Gemini tagging with cache and budget, slot planner,
  critique loop, reference metrics, `eval`, Remotion render + verify. See docs/VALIDATION.md.
- Milestone P work (2026-11-27): mlx-whisper soundbites, mixer (ducking, silence, SFX, lead-ins),
  tracking + cliprender (reframing, ramps, blur), EditDesign -> compiler, `create`, pairwise judge and
  review page, UI punch-ins, stars, music bar maps and beat grids. Best render before the review:
  `output/palantir/palantir-dominance-16s.mp4`.
- Review (2026-11-28): first both-order promotion, seed 12 "clandestine in the woods" v1 (19.7 s) beats
  Dominance -> `output/palantir/palantir-clandestine-20s.mp4`. Seed 11 v1 vs it is a split (seed 11 hook, its montage).

## Decisions log
- 2026-11-26: pip + venv (no uv). Low-band beat cue.
- 2026-11-27: HDR->SDR via VideoToolbox. Tempo 3:2 correction. yt-dlp sourcing, mlx-whisper, stronger
  Gemini models for director/critic, YuNet face tracking (mediapipe clashes with opencv-python).
- 2026-11-28 (review): Gemini videos at 8 fps (cache keys include fps). Director sees contact sheets.
  Concept-first designs. Motion-apex in-points. Two-world grade for Palantir. No forced ramp. Flash cap 3/s.
  Promotions need both orders; judge to be calibrated on the user's picks.

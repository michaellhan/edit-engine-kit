# edit-engine (kit)

A standalone copy of Michael's edit-engine, exported from his repo at `26429670dc` (2026-12-24) (KIT.json). It runs every job
on this computer: an Apple-silicon Mac or a Windows 10/11 PC (x64). Updates arrive with `make update` (Mac) or
`powershell -ExecutionPolicy Bypass -File setup.ps1 -Update` (Windows). Don't edit the engine's code here unless you
mean to keep a local change: the next update can conflict with it.

Fully automated, AI-assisted short-form video editor. Input: a topic, source footage, music (and later,
reference edits). Output: a finished, beat-synchronized 1080x1920 TikTok edit — no CapCut, no manual editing.

Initial target styles: Palantir / corporate-dystopian aura edits, China cinematic edits, cultural
dance / music mashups. The architecture must stay subject- and style-agnostic: styles are data
(`src/edit_engine/styles/*.json`), not code paths.

## How this copy differs from Michael's setup

- **Everything runs here.** KIT.json switches the engine to standalone (`config.standalone()`): no Mac mini, no
  ssh offload, no edits site, no rerender queue, no footage offload. Whole jobs, renders and whisper run on this
  machine. Text in docs/ or code comments about the Mac mini, `heavy`, `calm`, michael-han.com, the site gallery,
  the rerender queue, `assetclean`, `~/.edits` or `local_overflow.sh` describes Michael's setup. Ignore it here.
- **One job at a time.** A create / story / remake job with a render can take several GB of memory. Run one at a
  time and wait for it to finish before starting the next. No `heavy` / `calm` wrappers exist here.
- **"The user" in the taste rules below is Michael.** The rules come from his ratings and notes on ~200 edits.
  They are this engine's defaults. The person running this copy can override any of them, and their word wins.
- **Edits land in `output/`.** Rate them with `.venv/bin/python -m edit_engine.reviewpage serve output/` (love /
  ok / no + a note at http://127.0.0.1:8780/). A note that says it is for all edits ("from now on...", "for every
  edit") becomes a standing rule in `src/edit_engine/user_rules.json`, like Michael's.
- **Music and footage are not included** (copyright, and size). Download them per edit, see "Getting footage and
  music" below.

## On Windows

- **Same commands.** setup.ps1 makes `.venv\bin` a junction to `.venv\Scripts`, so every `.venv/bin/...` command in
  this file works as written, in Git Bash (Claude Code's shell) and in PowerShell (`.venv\bin\edit-engine ...`).
  There is no `make`: setup and updates are `powershell -ExecutionPolicy Bypass -File setup.ps1 [-Update]`, tests are
  `.venv/bin/python -m pytest -q` and `cd remotion && npx vitest run`, the demo is `.venv/bin/edit-engine demo`.
- **UTF-8.** setup.ps1 sets `PYTHONUTF8=1` for the user. A terminal opened before setup doesn't have it, and the
  engine then warns that accented names can fail to load: open a new terminal.
- **Whisper runs on the CPU** (faster-whisper, the same large-v3-turbo model, ~1.6 GB download on first use), slower
  than on a Mac's GPU, so a long interview takes a while. Transcripts are cached, so each file is transcribed once.
  `EDIT_ENGINE_WHISPER_DEVICE=cuda` uses an NVIDIA GPU when CUDA 12 and cuDNN 9 are installed.
- **Mac-only features fall back.** Apple Vision does the person matte and caption OCR, so on Windows giant words show
  in front of the subject instead of behind it, and treatment silhouette windows / double exposures and
  `captionstudy` refuse with "needs macOS". Everything else (create, story, remake, mog, treatment, avant, captions,
  music, renders) runs the same.
- **YouTube cookies**: Chrome's cookies can't be read on Windows; use `--cookies-from-browser firefox` (or edge) if
  YouTube asks to sign in.

## Core principle

**Deterministic code owns timing; AI owns taste.** Beats, onsets, cut frames, clip in-points and effect
frames are computed from measured audio/visual features and quantized to integer frames exactly once, in
the planner. LLMs (Gemini) may choose styles, titles, rank footage, critique renders — they never emit
timestamps that go straight onto the timeline. Same inputs + same seed => byte-identical plan.

## Architecture

```
inputs (videos, music, topic, optional style preset learned from reference edits)
  │
  ├─ ingest.py     probe sources (VFR, rotation, HDR, interlace, SAR, codec); cached CFR SDR mezzanine if needed
  ├─ audio.py      librosa: tempo (+ tempo curve), beats, onsets, energy; select_window() (avoid= for variants)
  ├─ structure.py  downbeats, phrases, sections (intro/groove/build/drop/breakdown/outro), drops, builds
  ├─ scenes.py     adaptive shot detection (+ lighting-change verification) -> cut-free segments (≤3 s)
  ├─ visual.py     OpenCV per-segment features: motion, brightness, sharpness, subject, text/overlay boxes
  ├─ qc.py         flags: blank/duplicate/short (excluded), blurry/low_contrast/text/watermark (penalised)
  ├─ ai/gemini.py  client: roles (analysis/director/critic models), cache, per-job call budget, fallbacks
  ├─ ai/footage.py Gemini tags per segment (strips, batched, cached by source identity) or heuristic tags
  ├─ ai/director.py  topic -> CreativeBrief (style, title)
  ├─ ai/storyboard.py  director fills the planner's music-derived slots (concept, hook, heroes, accents)
  │
  ├─ planner.py    plan_slots() (section pacing) + validated storyboard picks -> EditPlan
  ├─ edl.py        EditPlan pydantic model = THE contract with Remotion (camelCase JSON props)
  ├─ variants.py   3 interpretations (signature / slow_burn / rapid_fire) + measured distinctness
  ├─ ai/critic.py  Gemini watches a 540x960 preview -> scores + typed revisions -> re-plan (pipeline.refine)
  ├─ reference.py  reference edits -> metrics -> Style preset (+ Gemini insight / instructions)
  │
  ├─ prep.py       FFmpeg: per-clip frame-exact CFR proxies (subject/logo-aware crop, slow-mo retime)
  ├─ render.py     `remotion render` (--scale for previews); remux +faststart
  ├─ verify.py     ffprobe stream checks + full error-checked decode
  └─ evaluate.py   `eval`: scenarios over the CC corpus -> report.md with contact sheets
design-first path (`create`, the one being developed; the slot path above is legacy):
  ├─ ai/concepts.py  ranked premises (setup/turn/payoff); each parallel design executes one
  ├─ ai/board.py     contact sheets of the director's footage list (numbered 9:16 tiles): it chooses by eye
  ├─ ai/design.py    EditDesign (moments, shots by segment id, accents) in beats/bars, never seconds
  ├─ compiler.py     EditDesign -> EditPlan frames; validates every choice (notes); apex in-points
  ├─ apex.py         each shot's motion peak (frame-difference energy) so the compiler lands it on the beat
  ├─ ai/judge.py     pairwise judge (both orders) + critic vs references; ai/refstudy.py -> playbook.md
  ├─ refmusic.py     `ref-music`: a reference edit's song (Gemini + lyric search -> SoundCloud/YouTube),
  │                 verified by chroma cross-correlation (rate/pitch scan), drop marked -> music/ref_*.wav
  ├─ intro.py        `create --intro`: the user's clip opens every design; the song's drop lands on the cut
  ├─ introflow.py    talking intro -> edit (user rules): the song heard from frame 0 (bed_lift, lead_fill loops its
  │                 opening bars), the cut flows (flow_cut: push in, settle, swell); story / remake / compiler
  └─ create.py       library -> concepts -> designs -> compile -> render -> review.html -> critique
avant forms (`edit-engine avant`, docs/AVANT.md): recipes that re-cut a finished edit into an original form
  ├─ avant/compile.py    recipe [{technique, where, params}] -> EditPlan.fx events + per-proxy treatments,
  │                      every frame resolved from the beat grid / drop / bars / energy
  ├─ avant/treatments.py ghost, trails, slitscan, datamosh, dither, pixelsort, glyphs, blueprint, palimpsest
  │                      (streamed numpy/OpenCV, cached by input; bump KIND_VERSIONS when output changes)
  └─ avant/run.py        stage (short-GOP proxies, base job never touched) -> apply -> mute -> treat -> render
remakes (`edit-engine remake`): a loved reference's exact structure, new intro + new clips
  └─ remake.py       templates/<name>.json (measured cut frames, per-slot colour world warm/cold/mono/black,
                     want, fx) + <project>/remake.json (intro spans, song/speech placement, notes) -> Gemini
                     picks shots by eye from 16:9 sheets (validated) -> graded extracts -> EditPlan; the length
                     after the intro equals the reference's (rumbling: pivot 612, drop 725, end 1621 = 54.05 s)
story formats (`edit-engine story`, docs/STORY_FORMATS.md): ajm_films movie dialogue->drop and
locoprezident43 NBA storyline (quote/label/stat text), both rendered full 9:16 with subject-tracked crops
  └─ story.py        <project>/story/<name>.json: story shots (own audio, voice_only, word-timed captions,
                     fit_words) then a montage cut on the song's beats from its drop, snapped inside one camera shot
  └─ meme.py         a meme sound re-captioned for any topic (tempest3.xpp ref): meme_sounds/<sound>.json (word times,
                     parts, punch, drop) + spec "meme" {swap, parts, crush} -> word-timed red/black caption boxes, the
                     victim crushed red word by word, receipts cut on the beat from the sound's drop
  └─ redrank.py       red ranking edits (t4ctix ref): portraits -> Vision cut-outs -> "rank" cards -> a story spec; the two
                     other 2026-12-15 formats (erased dialogue, transformation) are plain story specs, see STORY_FORMATS.md
studio treatments (docs/PLAN.md S1): a story spec + premise (idea, why, setup/turn/payoff); the technique is the cut
  ├─ treatment.py    chant (a line cut on the beat grid into a stutter ending on the drop, over the demucs stem),
  │                 before shots (beat-length, end on the drop), hush, @black; -> output/studio/<name>.mp4 + taste check
  ├─ afterimage.py   bright frames burn complementary ghosts that persist across cuts (ClipOverlay "difference")
  ├─ window.py       silhouette window: Vision matte on the planned proxy, a second source inside the subject's
  │                 outline (into: next = the next shot's own footage, he sees it first); ClipOverlay "replace"
  ├─ animatic.py     ffmpeg rough cut of any plan in seconds (no overlays); anchors.py circle/eye anchors (orb lock)
  └─ matte.py        Apple Vision person matte (tools/vision_matte): double exposure, behind-subject, matte-gated fx
caption design: the user's "franz captions" (the 4 inbox-1129 refs' kinetic type; their feedback uses that name)
  ├─ captiondesign.py  timed words (spoken captions; with lyrics, the song's Whisper words) -> designed cards: what to
  │                   emphasise (whisper / normal / punch tiers), face, weight, case, colour (the speaker's, the shot's
  │                   accent, else contrast), place (off faces and mouths), giant punch words snapped to the beat and
  │                   strobed; a "Reporter-" label makes that voice a small aside. Styles are data (caption_styles/
  │                   franz.json); story spec "caption_style": "franz" (+ "lyric_captions": true); `--board out.mp4`
  │                   renders just the cards over frozen frames of their shots (a test, not the edit)
  ├─ behind.py         giant words behind the subject: when the subject covers 6-42% of a giant word (franz.json
  │                   "behind"), Vision mattes the clip's proxy (person matte, else subject lift for anime) -> per-
  │                   frame mask PNGs (work/cache/behind, staged by prep_all into public/mattes); Remotion masks the
  │                   word inside the clip's own transforms (Texts.tsx BehindSubject), the picture is never redrawn
  └─ captionstudy.py   measures reference edits' captions (tools/vision_text: Apple Vision OCR + squash passes for
                      stretched type): tiers by height, durations, colours, placement, timing vs beats / cuts ->
                      work/caption_study/<name>/report.md + profile.json (franz.json's "measured" block comes from it)
music pairing (docs/MUSIC_TASTE.md):
  ├─ musiccatalog.py + music_catalog.json  every song tagged (lane, moods, energy, fits edit types, user rating);
  │                 suggest / describe / pairing_guide feed `create`'s director
  ├─ musictaste.py   by-ear rating pages (output/music-taste*/review.html): full songs from their drop;
  │                 `pairing` -> output/music-pairing: songs rated per edit type beside a loop of that edit
  ├─ trending.py + trending_accounts.json -> trending_sounds.json  what TikTok edit accounts post with now (scan,
  │                 list, rank); trendlib.py fetch / tag puts the top sounds in assets/music-library + the catalog
  ├─ songverdict.py  the user's "wrong song" / "song fits" site notes -> per-song verdicts (suggest ranks by them)
  └─ songswap.py     a finished spec's song swapped: copy named for the new song, drop / payoff re-timed
niche research (`python -m edit_engine.niches`, docs/NICHES.md):
  └─ niches/         probe (public TikTok metrics, the only source of numbers) -> build (re-fetch, score, rank)
                     -> data/niches.json: 60 micro-niches, evidence-levelled, each with style, brief, footage
remotion/src/
  ├─ Edit.tsx      composition: Sequences of OffthreadVideo, grade (CSS filter + tint blend), vignette,
  │                letterbox, flash/shake/punch, title
  ├─ effects.ts    pure frame-deterministic effect math (unit tested)
  ├─ Avant.tsx     PictureFx / OverlayFx for EditPlan.fx (remap, panels, mirror, portal, scan, typeMask,
  │                redact, subliminal, consent, hud, timeline); its pure math lives in fxmath.ts
  └─ types.ts      TS mirror of EditPlan
```

Job artifacts land in `work/jobs/<stamp>-<style>-s<seed>/` (plan.json, storyboard.json, analysis.json,
props.json, public/clips, remotion.log, verify.json; `variants/<name>/` with --variants, `versions/vN/` +
compare.mp4 + index.md with --critique). Analysis is cached in `work/cache/` keyed by file
path+size+mtime; Gemini responses in `work/cache/gemini/`. Learned presets go to `work/presets/`. Rendered
videos go to `output/`. `assets/`, `work/`, `output/` and all media extensions are git-ignored.

## Taste rules (Michael's, from his ratings)

Full screen (user rule, 2026-11-28): every edit fills the whole 9:16 vertical frame. No square or letterbox
band, no small picture over black, even when the reference edit has one ("why in a square not full vertical";
"this applies in general... want to use up full screen"). Copy a reference's pacing, grade and music, never its frame shape.

Music pairing (user rule, 2026-11-28): pair the music type with the edit type ("sad cinematic could work also
Hardtekk is fine just needs to be with the right type of edit"). Decide the edit type first (rage, hype, aura,
sad, nostalgic, epic, ironic, glamour, triumph, dance, speed, eerie), then pick from the lanes that fit it:
`python -m edit_engine.musiccatalog suggest "<topic/brief>"` ranks the catalogued songs by fit, then by the user's
by-ear rating (docs/MUSIC_TASTE.md; UK rap is their strongest lane). Tag every new song in
`src/edit_engine/music_catalog.json` (`musiccatalog check` lists untagged ones). `create` shows the director each
track's catalog line and the pairing guide. The user's verdicts on a song heard inside an edit type (the
`musictaste pairing` page, fits / maybe / doesn't fit) outrank their songs-alone ratings. Mark a song you put under
an edit with `musiccatalog use STEM TOPIC`; `suggest --fresh` leaves used songs out, except those from
edits the user loved, which are meant to come back.

One talking intro (user rule, 2026-11-29): ONE talking clip opens an edit. Never two talking clips back to back,
even related ones ("dont like two back to back intro talking clips even if some relevance maybe could pull off a
second tlaking clip in the middle after the first intro clip"). A second speaker comes later, in the middle: after the
drop (a montage shot with audio + captions, a voiceover over the montage, the outro). Enforced in code: story / mog /
treatment refuse two talking story shots from different sources with under 2 s of other footage between them
(`story.check_talking_intro`; cuts of one source are one clip), remake refuses an intro built from two files, and the
design compiler drops a quote straight after another clip's quote.

Speech cuts land between words (user rule, 2026-11-29): intro cuts were a "tiny bit too long sometimes clip the last
half of last word". Whisper's word times are off by up to ~0.2 s, so never place a cut at whisper time + a fixed tail.
`soundbites.clean_span` measures the last word's decay and the next word's onset on the source audio and keeps the cut
between them; story talking shots (fit_words lead / tail default to the measured edges; an explicit one never reaches
the next word), remake intro spans and `create --intro` all go through it. Check plan notes for "(word edges)".

Naming finished edits (user rule, 2026-11-28): `<topic>-<what makes this version different>.mp4`. The topic is the
specific subject, never the look or style: `caleb-detroit`, `wemby`, `alpoge`, `lelouch`, `gukesh-vs-sindarov`, `karp`.
Versions of one topic differ only in the suffix, which says what is different (`caleb-detroit-routine-podium-to-comeback`,
`caleb-detroit-nonstop-beat-cuts`). No numbers, timestamps or look names at the front. output/RENAMES.md maps old names.

Standing rules: a note on one edit that says it is for all edits became a rule. Every Gemini director and critic
prompt gets the active rules (`src/edit_engine/user_rules.json`, docs/USER_RULES.md). Follow them in every spec
you write by hand (story, treatment, remake, mog, avant) too:

<!-- user-rules:start -->
- **Don't over-zoom: keep faces whole and centred in the 9:16 crop and the frame on the action; when unsure, zoom out.** (from the note on `bond-craig-silva-resurrection-drop`, 2026-11-29)
- **Start the edit's song at the very beginning, under the talking intro clip (quiet under the voice), not halfway through the speech.** (from the note on `bond-craig-silva-resurrection-drop`, 2026-11-29)
- **Sports edits: zoom with care. Keep the player and the play whole and readable in the 9:16 crop; no tight punch-ins that lose the action.** (from the note on `caleb-detroit-ghost`, 2026-11-29)
- **Make the cut from the intro clip into the edit smooth and motivated, never abrupt: carry the song, a sound or a motion across the cut so the intro flows into the edit.** (from the note on `jensen-fall-and-return`, 2026-11-29)
- **One talking clip opens the edit: never two talking clips back to back, even related ones. A second speaker can come later, in the middle, after the drop.** (from the note on `chat`, 2026-11-29)
- **Cut speech between words: end a talking clip just after its last word dies away, never running on into half of the next word and never clipping the last word.** (from the note on `chat`, 2026-11-29)
- **Keep the song starting from the very first frame of the clip (loved on aot-2203-vertical). Captions on the spoken lines are welcome, as long as they stay out of the way of faces and the action.** (from the note on `aot-2203-vertical`, 2026-11-29)
- **Said again (the user keeps repeating it): no over-zoomed crops, and start the music earlier, from the very start of the intro clip.** (from the note on `wemby-move-people`, 2026-11-29)
- **NVIDIA / Jensen Huang edits: include one clip of Jensen looking cool and end on the NVIDIA caption. No @laserboat tag for now (the no-tag-watermark rule, 2026-11-30, replaces the tag the user asked for here).** (from the note on `nvidia-keynote-found-footage`, 2026-11-29)
- **Captions: emphasise the line's whole punch phrase, not just its last word: a loaded verb and its object ('CONQUER DEATH', never just 'death'), an adjective and its noun, a name or a number, or both sides of a contrast (ai/emphasis.py does this by default for story and create captions). Also look for a better-fitting song for the edit type.** (from the note on `alexander-gaugamela-charge`, 2026-11-29)
- **Said again: the talking intro must flow into the edit. The song is clearly heard under the intro (about 12 dB under the voice, never buried), the intro's last line lands clean (its room or crowd fades to the voice) and the song carries the cut into the first shot; never an abrupt switch.** (from the note on `mccain-decent-family-man`, 2026-11-30)
- **Sports edits (NBA, NFL, football...): include several clips of the player scoring, the ball going through the net, the touchdown, the goal, not just walking, talking or celebrating. A crop that follows the ball is welcome.** (from the note on `durant-ill-be-ready-for-that-too`, 2026-11-30)
- **Never cut off the end of the intro clip: its last word is heard whole and dies away before the cut; a little silence before the drop is fine (said on about ten edits by 2026-11-30, once in capitals: STOP DOING THAT).** (from the note on `gladiator-are-you-not-entertained-switch-up`, 2026-11-30)
- **Music must fit the edit (the most repeated note: 'song doesn't fit' on about 20 edits, then 'wrong song' on most of 60 on 2026-12-02): pick a trending TikTok sound for this edit's emotion (see trending-tiktok-audio-only), never a song for its title. Start it where its energy fits from the first frame, and mix the real clip's own sound in at key moments (the crowd, a '3, 2, 1, go', a gunshot synced to the beat).** (from the note on `horigome-last-trick-for-gold`, 2026-11-30)
- **No face-only shots (said on several edits): in the 9:16 frame a face is whole with room around it and the surroundings in view (shoulders, the action, the place). Avoid source close-ups that turn into a face filling the frame or a head cut off at the top, keep readable text (a title, a screen) whole, and use some environment shots. Story prints a FRAMING block for such shots: swap them before rendering.** (from the note on `muhammad-ali-corner-roar-to-foreman-ko`, 2026-11-30)
- **Too much UK / British drill (said twice, the second time in capitals): vary the genres across edits and pick more niche songs that fit (the user suggests NLE Choppa, e.g. Capo); UK drill only where it truly fits the edit.** (from the note on `edwards-dont-know-his-name`, 2026-11-30)
- **No watermark or tag on edits for now: no @laserboat end tag, no handle or channel stamp (the user, on kaneki-what-is-1000-minus-7-unravel, 2026-11-30). End on the edit itself (its last shot, a title or the subject’s name when it fits).** (from the note on `kaneki-what-is-1000-minus-7-unravel`, 2026-11-30)
- **Captions must be easy to see on every shot (said on hinata, L, cole-hocker and luffy, 2026-11-30, with 'tell all edits: emphasis on caption visibility, colour, placement, sizing'). Every text, franz cards included, stands out from the picture behind it: never white or yellow on pale skin or a bright track, never a blend that turns a giant word grey, never tiny type. Story, mog, treatment and create jobs check every text against its shot (captiondesign.legible_captions): small text grows to 54 px, a blended word turns solid, a franz card flips to the colour that reads, anything else gets a black outline.** (from the note on `hinata-because-i-love-you`, 2026-11-30)
- **When someone shouts or speaks a line in Japanese (or any language other than English) in an edit, show an English subtitle for it, timed to the line (the user, on luffy-gear5-warrior-of-liberation-drums, 2026-11-30).** (from the note on `luffy-gear5-warrior-of-liberation-drums`, 2026-11-29)
- **Said again on an NBA edit (kyrie, 2026-11-29, 'gonna stop repeating myself for nba edits'): every NBA edit shows several clips of the player making shots (the ball through the net, the finish at the rim), and the cut from the talking intro into the edit is smooth, carried by the song, the crowd or motion.** (from the note on `chat`, 2026-11-29)
- **Songs: use trending TikTok audios, the sounds edit accounts are posting with right now, picked for the edit's emotion (the user, 2026-12-02, after about 60 edits, most marked 'wrong song'). What worked: Dernière danse (Indila), Alors on danse (Stromae), Another Love (Tom Odell) with a slowed montagem, slowed phonk (Lunatic), EsDeeKid, Skepta, Hoppipolla. HARD NO, whatever the topic: classic and dad rock (Summer of '69, Queen, AC/DC, Journey, RHCP, Rage Against the Machine, Talking Heads, Huey Lewis, Johnny Cash, Bowie's Heroes), 60s-90s oldies, crooners and soft rock (Sinatra, Badfinger, Steam, R.E.M., Phil Collins), novelty and stadium party songs (Who Let the Dogs Out, The Final Countdown, Eye of the Tiger, Tubthumping, Waka Waka, Sandstorm), bossa nova / samba / Cuban son (Mas Que Nada, Chan Chan), national and patriotic songs (Chak De India, Dil Dil Pakistan, Muchachos), and a film's own main theme. Never pick a song because its title names the subject, their country, the sport or the stat (Jessica, Summer of '69, Snow (Hey Oh), Born to Run, Perfect 10, Goldfinger). The one exception: the song actually heard in that scene or event (Rock and Roll Part 2 on the Joker stairs, Space Oddity on the Starman launch). No experimental picks (the user, 2026-12-02: "just use what's trending on tiktok no need to be experimental there"): a new edit uses only a sound that 2 or more TikTok edit accounts post with now (trending_sounds.json, rescanned every day or two) or a song the user liked inside an edit; never a sound one account used, a niche library song or an untagged file. musiccatalog suggest offers only those, and story, mog, treatment and create refuse anything else unless the user named the song themselves (song.asked = their words) or it is a rerender of an edit already made with it.** (from the note on `chat`, 2026-12-02)
- **Songs: often reuse the songs from the edits the user liked (rated love on the site), wherever they fit the edit's type; rotate through them so back-to-back new edits don't share one. A love in one edit is not a pass everywhere: the song still has to fit, and the hard-no list stands. `musiccatalog suggest` ranks them first and keeps them with --fresh.** (from the note on `chat`, 2026-12-15)
- **Open on the line: the talking clip's first word is heard within the first second, with its caption on screen, and it is the strongest line there is (a surprise, a question, a threat, a stake). Cut throat-clearing ('let me say something') off the front, and put scenic, silent or walking-in shots after the drop. An edit with no speech has words on screen in the first second instead. The other rules stand: one talking clip, its last word whole, the song under it from frame 0.** (from the note on `chat`, 2026-12-24)
<!-- user-rules:end -->

## Getting footage and music

- **Footage**: download at the best resolution there is, and keep its source so the clip can be found again:
  `yt-dlp -S res,fps --write-info-json -o "assets/<project>/footage/%(title).80s.%(ext)s" URL`
  (`--download-sections "*1:05-1:40"` for one span). YouTube's bot check: add `--cookies-from-browser chrome`.
  Photos and screenshots: `edit-engine stills assets/<project>/stills assets/<project>/footage`.
- **Music**: choose the edit type first (rage, hype, aura, sad, nostalgic, epic, ironic, glamour, triumph, dance,
  speed, eerie), then `.venv/bin/python -m edit_engine.musiccatalog suggest "<topic / brief>"` ranks the catalogued
  songs by fit and by Michael's by-ear rating. Download the pick as a wav named by its catalog stem:
  `yt-dlp -x --audio-format wav -o "assets/<project>/music/<stem>.%(ext)s" "ytsearch1:<artist> <title> audio"`.
  Use the song's original version unless the catalog line names a sped-up / slowed one. To take the exact song of
  a reference TikTok edit: `edit-engine ref-music assets/<project> <tiktok url>`.

## Commands

```bash
./setup.sh                         # Mac: install or refresh everything (Homebrew tools, venv, Remotion); safe to re-run
make update                        # Mac: pull Michael's latest engine, then refresh what changed
powershell -ExecutionPolicy Bypass -File setup.ps1 [-Update]   # Windows: the same two (winget tools, venv, Remotion)
```

```bash
.venv/bin/edit-engine demo         # synthesize test assets if missing, render output/demo-*.mp4
.venv/bin/edit-engine make --videos <files|dirs> --audio song.mp3 --topic "Palantir" [--style ...] [--seed N]
.venv/bin/edit-engine make ... --plan-only     # analysis + plan only (fast; inspect work/jobs/*/plan.json)
.venv/bin/edit-engine make ... --variants 3 --critique [N]   # interpretations + Gemini critique loop
.venv/bin/edit-engine learn NAME refs...       # preset from reference edits -> make --style NAME
.venv/bin/edit-engine create assets/X --topic T --style S [--brief "..."] [--music-each]  # design-first; --music-each = one song per design
                                   # one design, no critique round (no-rerender rule); --designs 3 --rounds 1 = judge + redesign
                                   # cost: --drafts flash|neon (flash), --critique best|all (best: judge's pick only)
.venv/bin/edit-engine ref-music assets/X <tiktok url|clip> [--song "title"] [--song-url URL]
                                   # find + fetch + verify the reference's song -> assets/X/music/ref_<name>.wav (+ drop marks)
.venv/bin/edit-engine create assets/X ... --music ref_<name> --intro clip.mp4@57.2-76.2
                                   # our own intro clip, then the reference song's drop on the cut after it
.venv/bin/edit-engine remake assets/X [--spec F] [--final] [--plan-only] [--name L]
                                   # template remake (assets/X/remake.json); preview 0.5 scale, --final -> output/X/
.venv/bin/python -m edit_engine.mog assets/X/story/S.json [--final] [--plan-only]
                                   # mogged edit: story spec + "mog" list -> black MOGGED bar on the victim's eyes
                                   # (YuNet-tracked through the crop), per-shot "pan" keyframes; preview -> output/unreviewed/
.venv/bin/python -m edit_engine.meme assets/X/story/S.json [--final] [--plan-only]
                                   # meme sound re-captioned for the topic (docs/STORY_FORMATS.md tempest3.xpp)
.venv/bin/edit-engine story assets/X/story/NAME.json [--plan-only] [--final]
                                   # hand-curated dialogue->drop / storyline edit; preview 0.5 -> output/unreviewed/
.venv/bin/python -m edit_engine.treatment assets/X/treatment/NAME.json [--plan-only] [--animatic]
                                   # premise-first studio edit (chant / afterimage); one full render -> output/studio/
.venv/bin/python -m edit_engine.captiondesign work/jobs/J/plan.json [--lyrics] [--out P] [--board x.mp4]
                                   # franz captions on a plan: notes per card; --board = the cards rendered over stills
.venv/bin/python -m edit_engine.captionstudy refs/*.mp4 --out work/caption_study/NAME [--fps 15]
                                   # measure reference captions (one video at a time; OCR cached)
.venv/bin/edit-engine stills assets/X/stills assets/X/footage  # photos / tweet_* / doc_* screenshots -> still_*.mp4
                                   # (still_* clips are curated: QC never drops them as blank/dark/duplicate/text)
.venv/bin/edit-engine eval [scenario]    # full pipeline on assets/real -> work/eval/<stamp>/report.md
.venv/bin/python -m edit_engine.niches list|show ID|brief ID 3   # niche DB: ranked niches, production variants
.venv/bin/python -m edit_engine.musiccatalog suggest "Kobe tribute" | --type rage   # songs that fit the edit type
.venv/bin/python -m edit_engine.musictaste build [--only P --out DIR]   # by-ear rating page; then `musiccatalog refresh`
.venv/bin/python -m edit_engine.musictaste pairing   # songs rated per edit type (fits/maybe/no); then `musiccatalog refresh`
.venv/bin/python -m edit_engine.musiccatalog use STEM TOPIC   # this edit uses the song; `suggest --fresh` skips it unless loved
.venv/bin/python -m edit_engine.trending scan | list [--niche X]   # trending TikTok sounds on edit accounts (public)
.venv/bin/python -m edit_engine.trendlib fetch -n 110 && .venv/bin/python -m edit_engine.trendlib tag   # into the library
.venv/bin/python -m edit_engine.songswap SPEC STEM [--payoff T]   # copy of a spec with another song, re-timed
.venv/bin/edit-engine avant <job|candidate dir> --concept NAME [--scale 0.5] [--label L]
                                   # an avant form over a finished edit -> output/avant/; --list, --no-render
.venv/bin/edit-engine verify output/x.mp4
.venv/bin/python -m edit_engine.reviewpage output/   # after writing any output/**/review.html: love/ok/no + notes that survive refresh
.venv/bin/python -m edit_engine.reviewpage serve output/  # http://127.0.0.1:8780/<folder>/review.html -> ratings saved to <folder>/ratings.json
.venv/bin/edit-engine styles | analyze-audio <file> | scenes <videos> | synth | gemini-models
.venv/bin/edit-engine gemini-spend [--days 7]   # estimated Gemini spend (all jobs + sessions) and today's cap
make test                     # pytest (unit, offline) + vitest + tsc  (~1.5 min)
make test-e2e                 # full renders + verify + cuts-on-beats + preview render (~1.5 min)
make test-gemini                   # opt-in live Gemini smoke test (real key, <= 4 calls)
cd remotion && npm run studio      # Remotion Studio (default placeholder props)
```

## Engineering conventions

- Python 3.12 venv at `.venv` (pip + pyproject; no uv installed on this Mac). Node 24, npm, exact pins in
  `remotion/package.json`. Remotion 4.0.547 (all `@remotion/*` must share the exact same version).
- `opencv-python` only — never add `opencv-python-headless` (PySceneDetect requires the non-headless wheel;
  both installed = clashing `cv2`).
- librosa is 1.x: keyword-only arguments everywhere.
- All timeline values are integer frames at 30 fps. Convert seconds->frames only in the planner.
- New effect? Pure math in `effects.ts` + unit test, then use it in `Edit.tsx`. New style? JSON file only.
  Styles also set `impacts.flash_mode` ("invert" = negative flash frames, "mixed" = a white blow-out hit frame that falls into a negative frame) and `audio` (`bass_db` low-shelf on
  the music bus, `target_lufs` master loudness; edit audios sit near -9). `grade.letterbox` 0.21875 = a 1:1 band (the user wants full 9:16 vertical for edits, 2026-11-28; rage_mono has no band).
- Changing EditPlan: update `edl.py`, `types.ts`, regenerate `tests/fixtures/edit_plan.sample.json`
  (see `tests/test_contract.py`) so both the pytest and vitest contract checks pass.
- Synthetic media with ground truth (`synth.py`) backs every analysis test; add a synthetic case for any
  new detector before trusting it on real footage.
- Secrets only via `.env` (git-ignored); `.env.example` documents variables. Never commit media.
- Output quality (user, 2026-11-29: no quality lost for no reason; review copies can be lower). Finals (scale 1):
  CRF 10 proxies, PNG frames, CRF 16, 320k AAC; previews (scale < 1): CRF 16 proxies, JPEG frames, CRF 26. Both are
  BT.709-tagged (`render.py`, `prep.proxy_crf`); mezzanines are libx264 CRF 12. The real ceiling is the source:
  a 9:16 crop of 1080p 16:9 footage is only 608x1080, so download footage at the best resolution there is
  (yt-dlp `-S res,fps`, 2160p when offered), never a capped 720p/1080p format.

## Gemini

Your own key goes in `.env` (`GEMINI_API_KEY`, from https://aistudio.google.com/apikey). The kit's `.env.example`
caps estimated spend at $5 a day (`EDIT_ENGINE_GEMINI_DAILY_USD`). Without a key everything still runs, with
simpler offline choices.

`google-genai` SDK via `ai/gemini.py` only. Roles and models: `GEMINI_MODEL` (footage analysis, default
`gemini-3.8-flash`, verified with `edit-engine gemini-models`), `GEMINI_DIRECTOR_MODEL` (brief, storyboard,
reference insight), `GEMINI_CRITIC_MODEL` (critique); each falls back to the previous. Hard cap
`EDIT_ENGINE_GEMINI_MAX_CALLS` (default 60) real calls per job; responses cached in `work/cache/gemini/`.
Spend: every real request (retries too) goes to the machine-wide ledger `work/gemini_ledger/<day>.jsonl`
(`ai/ledger.py`) with prompt, output and **thinking** tokens (billed as output, uncounted before 2026-11-28; on
Neon they were ~4.6x the visible output even on a one-word answer) and an estimated cost. A daily cap shared by
every job and session, `EDIT_ENGINE_GEMINI_DAILY_USD` (default $20), raises DailyCapReached (a BudgetExceeded,
so callers fall back). Google's own monthly spending cap on the billing account (429 "exceeded its monthly spending
cap", raised only by the user in AI Studio) is never retried: SpendingCapReached at once, and every client on the
machine skips its calls for 10 min (`work/gemini_ledger/spending_cap.json`), then one tries again (2026-11-29: 4,888
capped requests each retried with backoff kept jobs sleeping in their mini slots). `edit-engine gemini-spend [--days N]` reports by day, model, command and task. Prices are
estimates (`GEMINI_PRICES`); the real bill is in Google AI Studio / Cloud Billing. Two days of uncapped work
(2026-11-27/28) cost the user $200+, mostly Neon director/critic calls.
Cost defaults (user's choice 2026-11-28): `create` drafts concepts + designs on Flash (`--drafts flash`; `neon`
= the old way), the Flash judge picks one candidate (knockout, both orders, `<job>/selection.json`) and only it
gets the Neon critique + redesign (`--critique best`, runs even without `--references`; `all` = every candidate).
Since 2026-11-29 (no-rerender rule) `create` defaults to `--designs 1 --rounds 0`: no judge, no critique and no
redesign render unless the user asks for them.
Director/critic calls think at `GEMINI_LOW_THINKING` (LOW) except designs and the critique's redesign
(`ai/gemini.py` FULL_THINKING). Neon rejects MINIMAL; numeric thinking budgets are only hints to it.
Without a key everything runs offline (heuristic tags, director and storyboard; critique skipped). Any
Gemini failure falls back — the LLM must never block a render — and the model never emits timestamps: the
planner owns all timing and validates every pick (rejections are written to plan notes). Videos go to
Gemini only via `video_image` (8 fps): without `fps` Gemini samples 1 frame/s and cannot see cuts, flashes
or ramps (every judge verdict before 2026-11-28 was made that way). Tests are
offline unless marked `gemini` (conftest removes the key); mock with `GeminiClient(transport=...)`.

## Known limitations / gotchas

- Bar phase (downbeat) detection is a heuristic (phase with most low-band onset energy); it is one beat
  off on the synthetic track where every kick is equal. It only affects window-start bonus and bar flashes.
- Beat tracking assumes a steady tempo (good for edit music); on rubato strings it tracks one steady tempo
  and cuts are not checked against the real pulse. 3:2 tempo errors (dotted kicks) are corrected by a
  high-band binary-metre heuristic (`audio._fix_ternary`); a genuinely ternary track could be misread.
- Critic scores plateau at 4-5/10 on the CC corpus: it can only re-edit, not find better footage. It has
  no memory across jobs. The per-shot cap is loose when a pool has few shots; captioned footage is still
  used when nothing else fits. See docs/VALIDATION.md (M7) for the open issues.
- Remotion licensing: free for individuals and companies ≤3 people; larger companies need a license.
- `ref-music` has no built-in Shazam. A scratch venv with shazamio (user OK'd 2026-11-28) identifies "original sound"
  edits: loop a short drop section 2-3x and try ±5% speed. Then pass `--song "artist title"`. YouTube downloads hit the bot check
  without cookies, so SoundCloud is searched first. A candidate is only used if chroma matching scores
  >= 0.8 (right song ~0.98, wrong songs <= 0.62); otherwise the clip's own audio is used.
- Letterboxed styles (grade.letterbox) crop fill clips to the band's aspect, not 9:16, so the band shows a
  widescreen window of the source instead of a cut-off 9:16 frame. A shot too soft to fill the band is
  fitted over black (not blur), centred, so it reads as a wider letterbox.
- FFmpeg here is built without freetype (no `drawtext`); all text is rendered in Remotion.

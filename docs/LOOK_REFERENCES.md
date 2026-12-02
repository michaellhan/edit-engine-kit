# Look references

Real, top-performing TikTok edits for the six looks being built (aura, cinematic, velocity, interview_drop,
techno_renaissance, math_edit), taken from the niche database (`src/edit_engine/niches/data/niches.json`).
They exist so the five edits per look can differ for real. These are references, not taste rules.

**Evidence.** Views, followers, likes, dates and sound titles are **verified**: fetched from TikTok's public
page by `niches.probe` on the date given. The craft columns are **model_observed**:
Gemini (gemini-3.8-flash at 8 fps) watched our downloaded copy, and the text below is
my condensed version of its description. Times are approximate, Gemini can be wrong, and song names it
suggests are unconfirmed. vpf = views ÷ the creator's current followers. Machine-readable version:
`src/edit_engine/niches/data/look_references.json`, which includes Gemini's full notes per video.

## What the 29 examples share, and where they split

About 20 of the 29 share one skeleton: a slow open (few or no cuts for 6–37 s), a hard cut on the beat drop,
then a beat-synced montage at 1–4 cuts/s. In 15 of those the slow open is someone speaking (interview,
press conference, film dialogue, voiceover). Five edits built on that skeleton will feel alike whatever the
grade. The examples that don't use it:

- **No cuts at all:** @ejayoffical (neon single take), @spacex.aerospace (locked-off launch). Both cinematic.
- **No drop:** @thieldihrider (sentimental ballad), @iaries11 (typographic voiceover over an ambient drone),
  @imperator.caesar (map simulation into an elegy).
- **Montage from the first second:** @karlsefni_002 (scale alternation), @heisenberg_sss (equation strobe),
  @veyroeditz (glamour loop replayed faster).
- **Found footage, untouched:** @hammer__78 (two phone takes, one flash), @ejayoffical.
- **Structure carried by a graphic device:** a timeline of year cards (@goneditsz), a split screen with a
  board (@checkmatecentral), a conquest map (@b5rkpasha), a siege map with a counter (@imperator.caesar), a
  typographic horizon (@iaries11), text behind the subject (@kaylanedits_).
- **The hook isn't a speech:** a comedic film exchange (@focsy.vfx), a cartoon skit (@jamaloncc), a
  staged skit (@b5rkpasha), bodycam footage (@natediazedits6), a mood caption over a held shot
  (@ryan.gosling193).

Grades also split widely within a look: full black-and-white (@mercurytm, @bankster.ss, @ryan.gosling193,
@vvexeyy's drop), an extreme neon (@ejayoffical), a glamour bloom (@veyroeditz), a warm golden letterbox
(@kaylanedits_), cold-then-warm (@focsy.vfx, @realitytvfan1), and none at all (@hammer__78, @thieldihrider).

Footage note: many of these run on film, broadcast or league footage (restricted; see the niche DB's
`footage_sources`). The moves transfer. The footage doesn't.

## aura

Corporate / technocapital aura: a figure plus the machine around them.

| creator | niche | views / followers (vpf) | likes | posted | length | sound (verified) | macro shape |
|---|---|---|---|---|---|---|---|
| [@583097_](https://www.tiktok.com/@583097_/video/7695844518960172310) | alex_karp_palantir | 549K / 290 (**1893x**) | 51K | 2026-10-12 | 26 s | original sound | speech hold → drop |
| [@goneditsz](https://www.tiktok.com/@goneditsz/video/7697926833429318934) | elon_tesla_roadster | 1.3M / 746 (**1743x**) | 226K | 2026-10-18 | 28 s | original sound | prophecy timeline |
| [@vvexeyy](https://www.tiktok.com/@vvexeyy/video/7698873996753800450) | bobby_fischer_aura | 4.3M / 5K (**849x**) | 449K | 2026-10-20 | 27 s | original sound - Vvexeyy | long interview → collage drop |
| [@mercurytm](https://www.tiktok.com/@mercurytm/video/7701095341470354721) | american_defense_tech_stack | 836K / 1K (**710x**) | 103K | 2026-10-26 | 22 s | audio originale | speech → mono tactical montage |
| [@iaries11](https://www.tiktok.com/@iaries11/video/7705331199845223702) | ai_labs_agi | 194K / 249 (**779x**) | 37K | 2026-11-07 | 26 s | All I Need | typographic horizon, no footage |

- **@583097_**: Two boardroom speech clips held ~7 s, then a hard cut on the drop into defense renders and HUD graphics cut every 1–2 s; it ends on an off-beat human moment (Karp fencing in a lobby).
- **@goneditsz**: Centred serif year cards ('2018:', '2026:', '8 years later:') turn a podcast doubt into a payoff; a meme reaction card is the hinge into CGI vehicle shots on the trap drop. The podcast footage is nearly black-and-white.
- **@vvexeyy**: One ~18 s interview shot with word-by-word coloured captions, then a black-and-white drop of white-outlined sticker cutouts over chessboard and newspaper collage, with constant horizontal glitch slices.
- **@mercurytm**: At the drop (~6 s) the interview turns black-and-white and a red serif 'I AM' is stamped across the face; then about 18 cuts of military footage under Palantir HUD and dashboard overlays.
- **@iaries11**: No real footage: a fixed curved horizon with serif words of a voiceover sitting on it, while the half below flips abstract textures every 2–4 frames; a calm voice over an ambient drone, with no drop.

## cinematic

Scale, light and stillness; the edit gets out of the footage's way.

| creator | niche | views / followers (vpf) | likes | posted | length | sound (verified) | macro shape |
|---|---|---|---|---|---|---|---|
| [@ejayoffical](https://www.tiktok.com/@ejayoffical/video/7687168169550597389) | china_cyberpunk_megacity | 421K / 445 (**946x**) | 29K | 2026-09-19 | 13 s | 原創音樂 | single take |
| [@karlsefni_002](https://www.tiktok.com/@karlsefni_002/video/7682515696378645783) | alex_honnold_free_solo | 1.5M / 2K (**699x**) | 157K | 2026-09-06 | 19 s | original sound | scale alternation |
| [@spacex.aerospace](https://www.tiktok.com/@spacex.aerospace/video/7502556564553829674) | nasa_artemis_space | 12.2M / 30K (**407x**) | 204K | 2025-05-09 | 19 s | original sound | single locked-off take |
| [@ryan.gosling193](https://www.tiktok.com/@ryan.gosling193/video/7575886165925039362) | blade_runner_2049_cyberpunk | 1.0M / 2K (**524x**) | 144K | 2025-11-23 | 19 s | original sound | held mood shot → vocal-cut montage |

- **@ejayoffical**: Zero cuts: one 13 s handheld tilt-up from rain-wet neon pavement to a megacity skyline, with a lone walker; an extreme magenta/cyan grade over an ambient synth.
- **@karlsefni_002**: About 17 cuts in 19 s alternate macro close-ups of fingers on the rock with ultra-wide drone and telephoto shots of the exposure, on a bouncy trap beat; a natural documentary grade, with the red shirt as the only colour accent.
- **@spacex.aerospace**: Zero cuts: one 19 s static telephoto from ignition to the rocket leaving frame; the engine roar mixed with a cinematic synth, and no text.
- **@ryan.gosling193**: One snow close-up held 11.5 s under a relatable caption ('how this winter feels (again)'), then about 14 cuts of 0.3–0.7 s on the vocal cadence; fully black-and-white.

## velocity

Speed sports: the drop carries the motion.

| creator | niche | views / followers (vpf) | likes | posted | length | sound (verified) | macro shape |
|---|---|---|---|---|---|---|---|
| [@kaylanedits_](https://www.tiktok.com/@kaylanedits_/video/7608257607005916437) | isle_of_man_tt | 3.0M / 2K (**1657x**) | 379K | 2026-02-18 | 53 s | original sound - Kaylan | voiceover documentary → drop |
| [@natediazedits6](https://www.tiktok.com/@natediazedits6/video/7655812560469462286) | gervonta_davis | 3.9M / 2K (**1794x**) | 511K | 2026-06-26 | 32 s | original sound | controversy cold open → KO montage |
| [@pilo.f1](https://www.tiktok.com/@pilo.f1/video/7710961913596808480) | max_verstappen | 1.6M / 9K (**171x**) | 307K | 2026-11-22 | 24 s | original sound | trash-talk with punchline cutaway |
| [@veyroeditz](https://www.tiktok.com/@veyroeditz/video/7540492885293124882) | charles_leclerc | 8.7M / 14K (**600x**) | 1.1M | 2025-08-20 | 18 s | original sound | glamour loop |
| [@1k._xtra](https://www.tiktok.com/@1k._xtra/video/7578609851199147278) | lamine_yamal_barcelona | 6.2M / 14K (**456x**) | 846K | 2025-11-30 | 17 s | X (feat. Maluma & Ozuna) (Remix) | lyric karaoke + let a goal breathe |

- **@kaylanedits_**: Kinetic word-by-word text masked behind the rider (text behind subject), letterboxed and in a warm golden grade; a ~37 s racer voiceover with stats builds to a hip-hop drop with onboard POV.
- **@natediazedits6**: Opens on police bodycam footage and a press-conference argument with no music for 22 s, then the drop brings slow-motion knockout punches cut to the rap vocal.
- **@pilo.f1**: A press-conference quote is interrupted by the actual crash it refers to (a cutaway as punchline), then a phonk drop over crushed-black, vignetted victory portraits with a white silhouette matte flash.
- **@veyroeditz**: A soft-bloom glamour grade (diffused highlights, boosted Ferrari red, chromatic edges); a rapid portrait sequence is replayed at higher speed over the chorus loop, with glass-ripple / prism flashes on the drum hits.
- **@1k._xtra**: Screen-filling serif syllables flash for a single frame on vocal accents, over karaoke lyrics; one goal clip plays uncut for 3.5 s with the live commentary under the song.

## interview_drop

A spoken line is the hook; the drop pays it off.

| creator | niche | views / followers (vpf) | likes | posted | length | sound (verified) | macro shape |
|---|---|---|---|---|---|---|---|
| [@matthype_editz](https://www.tiktok.com/@matthype_editz/video/7559876191184850183) | lee_kuan_yew_singapore | 737K / 709 (**1040x**) | 51K | 2025-10-11 | 29 s | original sound - MattHypeEditz | archival speech → strobe portraits |
| [@thes1lkroad](https://www.tiktok.com/@thes1lkroad/video/7690842196987170070) | victor_gao_china_statecraft | 5.6M / 4K (**1390x**) | 1.0M | 2026-09-29 | 25 s | original sound | webcam punchline → infrastructure |
| [@bankster.ss](https://www.tiktok.com/@bankster.ss/video/7691194057330150688) | victor_gao_china_statecraft | 15.3M / 13K (**1168x**) | 3.0M | 2026-09-30 | 24 s | Originalton | mono warning → missiles and skylines |
| [@realitytvfan1](https://www.tiktok.com/@realitytvfan1/video/7463617793393577262) | corporate_dystopia_tv | 986K / 2K (**569x**) | 118K | 2025-01-24 | 18 s | original sound | TV dialogue → licensed-song dance |
| [@thieldihrider](https://www.tiktok.com/@thieldihrider/video/7692865509137665313) | peter_thiel | 392K / 624 (**628x**) | 41K | 2026-10-04 | 54 s | original sound - thieldihrider | sentimental, no drop |

- **@matthype_editz**: One unbroken 19 s archival speech with word-by-word captions (key phrase in italic green script), then a white flash into 2–4 cuts per second of multi-era portraits with directional blur and black dips.
- **@thes1lkroad**: A webcam debate line ('and we survived') lands on the drop at 10 s, followed by steady 2 s cuts of clean, saturated Chinese city infrastructure.
- **@bankster.ss**: A 14 s desaturated talking head with flag emojis cuts on the word 'Why?' into an extreme black-and-white montage of missiles and night drone skylines; German rap.
- **@realitytvfan1**: Cold teal office dialogue, then a jump cut and square zoom-crop on the beat into the show's dance scene, alternating clinical and magenta party lighting; the drop is the song the dialogue names.
- **@thieldihrider**: About 10 cuts in 47 s: Karp's loyalty quotes over an acoustic indie ballad, slow-motion paparazzi walks and floating heart stickers; a mixed-source look with no grade and no beat drop.

## techno_renaissance

History, paintings and folk/sacred material on modern beats.

| creator | niche | views / followers (vpf) | likes | posted | length | sound (verified) | macro shape |
|---|---|---|---|---|---|---|---|
| [@focsy.vfx](https://www.tiktok.com/@focsy.vfx/video/7685023301860773136) | napoleon_bonaparte_aura | 12.6M / 36K (**350x**) | 1.6M | 2026-09-13 | 26 s | original sound - 𝙛𝙤𝙘𝙨𝙮® | film comedy → painting drop |
| [@jamaloncc](https://www.tiktok.com/@jamaloncc/video/7676404108236131591) | ancient_commanders_aura | 2.8M / 6K (**439x**) | 338K | 2026-08-21 | 41 s | original sound | cartoon skit → painting blends |
| [@b5rkpasha](https://www.tiktok.com/@b5rkpasha/video/7646929577020837141) | ottoman_mehter_edits | 585K / 3K (**217x**) | 35K | 2026-06-03 | 17 s | B5rk - orijinal ses | skit → map conquest |
| [@imperator.caesar](https://www.tiktok.com/@imperator.caesar/video/7611614743886908694) | byzantine_constantinople_chant | 1.1M / 3K (**317x**) | 69K | 2026-02-27 | 54 s | audio originale | map simulation + elegy, slow |
| [@hammer__78](https://www.tiktok.com/@hammer__78/video/7287151369692237064) | hasidic_jewish_dance_techno | 19.1M / 15K (**1248x**) | 1.0M | 2023-10-07 | 59 s | original sound | found footage + countdown → techno |

- **@focsy.vfx**: Four cuts in 18 s keep a comedic film exchange in a blue-grey grade; a hard cut on the punchline drop into a warm golden montage at 2–3 cuts per second that ends on neoclassical paintings of the same scenes.
- **@jamaloncc**: A 26 s voice-acted 2D cartoon scene, then 0.3–0.5 s swaps of battle paintings and marble busts joined by ghosted cross-dissolves; a warm, vignetted grade.
- **@b5rkpasha**: A staged airplane skit as the hook, then cut-out figures dancing over animated territorial conquest maps, with horizontal glitch slices on the beat; a reggaeton bed.
- **@imperator.caesar**: A 38 s satellite-map siege replay with a ticking defender counter and a cut-out bust, then 4 slow paintings and a fade to black under a slowed, reverbed elegy (Gemini: an ABBA cover). Grief instead of hype.
- **@hammer__78**: Two uncut phone takes from a wedding: an Apollo countdown over the build-up, then a flash at the drop into 4-on-the-floor techno matched to the dancers' hops; no grade, no text.

## math_edit

Equations, diagrams, boards and data as the footage.

| creator | niche | views / followers (vpf) | likes | posted | length | sound (verified) | macro shape |
|---|---|---|---|---|---|---|---|
| [@heisenberg_sss](https://www.tiktok.com/@heisenberg_sss/video/7448802993681485063) | physics_genius_edits | 4.4M / 23K (**195x**) | 416K | 2024-12-16 | 14 s | suono originale | equation strobe |
| [@thephysiksnerd](https://www.tiktok.com/@thephysiksnerd/video/7303649921591233825) | physics_genius_edits | 5.2M / 34K (**152x**) | 372K | 2023-11-20 | 63 s | Originalton | biopic + holographic overlays |
| [@jamaloncc](https://www.tiktok.com/@jamaloncc/video/7674954247531793671) | physics_genius_edits | 806K / 6K (**126x**) | 86K | 2026-08-17 | 35 s | original sound | explainer → drop |
| [@checkmatecentral](https://www.tiktok.com/@checkmatecentral/video/7452598677673233671) | magnus_carlsen_gm_aura | 1.7M / 1K (**1377x**) | 71K | 2024-12-26 | 50 s | original sound - CHECKMATE | split screen: broadcast over board |
| [@econpill](https://www.tiktok.com/@econpill/video/7627103813479976200) | hedge_fund_quant | 1.3M / 34K (**39x**) | 106K | 2026-04-10 | 16 s | original sound - econpill | film meme → photo flip |

- **@heisenberg_sss**: 2–6 cuts per second strobing chalk and digital equations and flickering Tesla/Einstein/Oppenheimer portraits, with RGB ghosting and scanlines on 3D physics renders; a stuttering vocal-chop phonk.
- **@thephysiksnerd**: Period biopic footage with glowing blue schematic overlays and equations tracked into the scene, building slowly to a drop of Tesla-coil arcs cut fast.
- **@jamaloncc**: A calm voiceover explainer (macro LED shots, RGB Venn diagram, exploded 3D semiconductor layers) for 31 s, then 3–4 cuts per second on a phonk drop.
- **@checkmatecentral**: Archival match broadcast on top and a synced 2D chess board animation below; red asterisk stage directions ('*ARRIVES LATE*', '*SHOCKED*'); zoom-blur resets between phases.
- **@econpill**: The Big Short 'that's my quant' scene with bracketed lowercase captions, then 22 still photos (Jane Street, blackboards, trading desks) cut every ~0.5 s on the beat.

Metrics fetched 2026-11-28 to 2026-11-28. Refresh: `python -m edit_engine.niches probe <url>`.

<!-- night3-looks:start -->
## Night 3 additions (2026-11-29): 83 more, by lane

Collected to widen the lanes (method and every file: `docs/REFERENCES.md`, round 3). Same evidence rules as above: views, followers, likes,
dates and sound are **verified** by `niches.probe`; format, macro shape and moves are **model_observed** (Gemini at 8 fps, condensed);
cuts/s and median shot are **measured**. Songs say where the name came from (TikTok's tag, Shazam, or Gemini's unconfirmed guess).

Against the skeleton: 32 of these 83 hold a speech before the drop, the same shape as before. The other 51 don't. Start there when five
edits of one look must differ:

- **Montage from the first frame, no hook:** the five biggest (@mxdhav.aep, @maderezs, @monofut, @zorxy7.aep, @giannis.productions), @sameditsfx's
  amber whip-zoom film edit, @.dxdgn's motion-graphics physics, @izografiya.tt's father/son face alternation.
- **Played twice:** @dobronxsae, @7aevexi, @mute.aep and @mauritsvd repeat one 8–11-clip run identically; the second pass is the rewatch.
- **Bait, then switch:** @mastermatcha.tt (headline), @gth_editzz (robot meme, sarcastic "MVP"), @noobeditor41 ("Best president" + countdown),
  @premoteks (vintage cartoon), @emars_amv (shamisen), @major.saif (Gigachad cutout over a diplomatic exchange), @luctrix.editz (GTA meme → ultimatum).
- **Typography carries it:** @.toxicq (black title cards against slit cutaways), @domivfx26 (3D lyric type on Michael Jackson's stabs),
  @.shoumist (Hamilton lyric type + overlaid comments), @theroninedits (3D type behind McGregor, word for word with Bruce Buffer).
- **Story, not drop:** @man_ia_c (HUD countdown + first-person captions), @masteringdiscipiine (McConaughey's story over his film roles),
  @youthvoicesalliance (speeches chained over one instrumental).
- **One graphic rule per cut:** colour → black-and-white on impact (@ppeditz0), a stacked lineup that grows on each kick (@kilbisinka),
  split-panel mosaics (@re1nyn, @fathz.kyfilms), a metronomic 1.5 s cadence (@headquarters), meme-horror flashes (@4lan._.an).

Full-screen rule: several of these use a letterbox or slit as a device (@.toxicq, @emars_amv). Ours keep the 9:16 frame full and can draw
the slit as a graphic inside it.

### sports hype: NBA

Montage-from-start dominates the big ones; the speech edits that work use a punchline as the drop trigger (@officialbucketz "F*ck Paul Pierce", @crashmadethat's stat rant).

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@giannis.productions](https://www.tiktok.com/@giannis.productions/video/7637791605772242179) | 27.0M / 662K (**41x**) | 1.2M | 2026-05-09 | 26 s | 0.56 · 1.3 s | TOMA NO CU (Maria Gasolina) – DJ EXE & CACAU CHUU | montage_from_start | highlight build -> celebration drop |
| [@crashmadethat](https://www.tiktok.com/@crashmadethat/video/7638738707117264141) | 20.3M / 20K (**1015x**) | 3.4M | 2026-05-11 | 25 s | 0.04 · 12.7 s | Cyber Noise – Zoe Hart (Shazam at 17 s) | speech_hold_drop | speech rant -> glitch -> drop |
| [@ppeditz0](https://www.tiktok.com/@ppeditz0/video/7588717101649530126) | 15.6M / 34K (**453x**) | 1.8M | 2025-12-28 | 22 s | 0.32 · 2.6 s | Spin Thru Ya Block (Bass Boosted) – Lor Slick (Shazam at 9 s) | montage_from_start | color drive -> slam b&w |
| [@framez_00](https://www.tiktok.com/@framez_00/video/7625159414747630861) | 14.1M / 142K (**100x**) | 1.9M | 2026-04-05 | 60 s | 0.28 · 2.4 s | Love Me Orchestral – love1688z (Shazam at 30 s) | other | 3D montage -> interview sequence -> couch composite |
| [@officialbucketz](https://www.tiktok.com/@officialbucketz/video/7689544653208685837) | 8.6M / 575K (**15x**) | 1.1M | 2026-09-25 | 68 s | 0.38 · 1.1 s | RAGING WOLF – Sematary (Shazam at 35 s) | speech_hold_drop | speech hold -> punchline -> drop montage |
| [@wowzeys](https://www.tiktok.com/@wowzeys/video/7673242812992736543) | 4.7M / 215K (**22x**) | 413K | 2026-08-12 | 49 s | 0.45 · 1.1 s | Ain't It Fun – Paramore | speech_hold_drop | interviews build -> car sing -> drop |

- **@giannis.productions**: Combines dynamic top-down and ground-level velocity ramps on Anthony Edwards' scoring plays, leading into a buzzer-beater crescendo and a rhythmic celebration montage timed to Brazilian funk beats.
- **@crashmadethat**: A streamer delivers an absurd statistical comparison between the Hantavirus death rate and Stephen Curry's career three-point percentage, escalating into a punchy red glitch cut that drops into a ghostly, black-and-white Steph Curry montage.
- **@ppeditz0**: Every highlight begins in full broadcast color during Anthony Edwards' drive, then snaps instantly to high-contrast black-and-white exactly on the rim impact of each monstrous poster dunk.
- **@framez_00**: Blends elaborate 2.5D/3D motion graphics and rotating jersey galleries with a multi-legend interview sequence, climaxing in a surreal scene where Jordan, Curry, and Kobe watch LeBron's press conference together on a couch.
- **@officialbucketz**: An extended narrative interview clip sets up an iconic punchline ('F*ck Paul Pierce'), which triggers a hard bass drop into aggressive Kobe Bryant celebration and clutch highlights.
- **@wowzeys**: Stacking four NBA legends claiming Oscar Robertson's triple-double record is unbreakable, answered by Westbrook's iconic 'Why Not' quote and viral car singalong that explodes into his MVP highlight reel.

### sports hype: NFL

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@nospoct](https://www.tiktok.com/@nospoct/video/7575473518712769823) | 12.2M / 19K (**656x**) | 1.7M | 2025-11-22 | 20 s | 0.64 · 0.7 s | Cannonball – Lithe & Don Toliver (Shazam at 8 s) | speech_hold_drop | movie skit intro -> drop montage |

- **@nospoct**: Pairs Snoop Dogg locking dozens of cockpit doors in Soul Plane ('This motherfucker is locked') as a thematic punchline for Baltimore Ravens lockdown cornerback Nate Wiggins. Transitions on the drop into punchy NFL highlights punctuated by a stylized 4-panel vertical split-screen.

### sports hype: football

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@monofut](https://www.tiktok.com/@monofut/video/7594099351698279692) | 36.1M / 74K (**490x**) | 4.6M | 2026-01-11 | 44 s | 0.62 · 0.7 s | Feet Don't Fail Me Now – Joy Crookes (Shazam at 22 s) | montage_from_start | stylized graphic career timeline |
| [@zorxy7.aep](https://www.tiktok.com/@zorxy7.aep/video/7704264802872331542) | 33.9M / 396K (**86x**) | 2.3M | 2026-11-04 | 18 s | 1.06 · 0.8 s | MONTAGEM INFERNIA (Slowed) – Artefxct | montage_from_start | buildup shot -> drop -> fast montage |
| [@dxtzzs](https://www.tiktok.com/@dxtzzs/video/7677448953561943309) | 16.0M / 82K (**195x**) | 3.0M | 2026-08-24 | 25 s | 1.07 · 0.8 s | Burning Bright – Gina Gates (Shazam at 11 s) | montage_from_start | handshake build -> title card -> drop |
| [@madebyftbl](https://www.tiktok.com/@madebyftbl/video/7637360817414901022) | 15.8M / 25K (**627x**) | 1.8M | 2026-05-08 | 18 s | 0.95 · 0.6 s | LaMano (sdp interlude) – whosweizs (Shazam at 7 s) | speech_hold_drop | title card -> presser -> aesthetic drop |
| [@mauritsvd](https://www.tiktok.com/@mauritsvd/video/7669064680861633814) | 5.7M / 2.2M (**3x**) | 506K | 2026-08-01 | 10 s | 1.11 · 0.6 s | MONTAGEM GUERREIRO - Slowed – Avenxir & SUNJI | montage_from_start | two-cycle beat-synced loop montage |

- **@monofut**: Combines elaborate multi-layered graphic design poster cards and paper/rotoscope cutouts with iconic match footage tracing Lionel Messi's career from his early Barcelona contract to World Cup victory, tightly synchronized to Joy Crookes' vocals and lyrical beats.
- **@zorxy7.aep**: Uses rotoscoped cutout overlays of 2008 Manchester United Cristiano Ronaldo wiping over previous clips right on hard bass hits, contrasting his later career with his youthful prime.
- **@dxtzzs**: Compiles Raphinha and Lamine Yamal's signature handshake celebration across various kits and lighting setups, transitioning through a clean centered title card into a beat-synced skill montage.
- **@madebyftbl**: Pairs Luis Enrique's viral 'Ousmane Ballon d'Or' press conference soundbite with rhythmic luxury/stealth-wealth inserts (Rolex, F1, Saint Laurent, Black Panther) juxtaposed against Dembélé's slickest dribbles and finishes.
- **@mauritsvd**: Fast-paced rhythmic montage synchronized to a Brazilian phonk beat, utilizing high-contrast desaturation flashes and subtle motion-tracking elements like eye censor bars and crest overlays.

### sports hype: UFC / MMA

Announcer and podcast builds (Bruce Buffer, Rampage on Jon Jones), repeat-loop montages, and @mmaone.1's slow dream-match builds (walkouts + Tale of the Tape, ~3 s shots). Includes @zyzi.mmx's Diego Lopes comeback (found through a presser creator).

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@dobronxsae](https://www.tiktok.com/@dobronxsae/video/7627138026824551702) | 24.3M / 168K (**144x**) | 1.6M | 2026-04-10 | 19 s | 0.83 · 0.6 s | MONTAGEM SETHRON - Super Slowed – SASORIIXPP & Zhanbxqq & DJ Javi26 | other | celebration buildup -> repeating drop montage |
| [@mmaone.1](https://www.tiktok.com/@mmaone.1/video/7671241100614520096) | 20.4M / 177K (**115x**) | 1.4M | 2026-08-07 | 72 s | 0.29 · 2.9 s | Goat – ismailty (Shazam at 37 s) | montage_from_start | faceoff hook -> walkouts -> octagon start |
| [@mmaone.1](https://www.tiktok.com/@mmaone.1/video/7640196472931241248) | 19.8M / 177K (**112x**) | 984K | 2026-05-15 | 66 s | 0.23 · 3.1 s | The City – MVSTEERIOUS (Shazam at 34 s) | montage_from_start | staredown -> walkouts -> stats -> octagon hype |
| [@nflcole](https://www.tiktok.com/@nflcole/video/7703401934362856717) | 12.7M / 127K (**100x**) | 2.3M | 2026-11-02 | 36 s | 0.49 · 0.9 s | Press – Babydropp (Shazam at 17 s) | speech_hold_drop | dialogue buildup -> beat drop montage |
| [@trxmma](https://www.tiktok.com/@trxmma/video/7654068540412038414) | 8.0M / 83K (**97x**) | 479K | 2026-06-22 | 15 s | 1.18 · 0.8 s | BUENATEKK – ya boi ivan & djchrono & torlano | montage_from_start | stare tease -> rhythmic combat drop |
| [@zyzi.mmx](https://www.tiktok.com/@zyzi.mmx/video/7708301213313338645) | 7.7M / 194K (**40x**) | 176K | 2026-11-15 | 55 s | 0.29 · 2.8 s | BLOODY BRAZIL (Ultra Slowed) – TENZOO (Shazam at 27 s) | montage_from_start | struggle to standup comeback montage |
| [@theroninedits](https://www.tiktok.com/@theroninedits/video/7659785365993065741) | 7.5M / 75K (**100x**) | 1.2M | 2026-07-07 | 17 s | 0.70 · 0.9 s | National Treasures – Drake (Shazam at 6 s) | speech_hold_drop | announcer build -> beat drop montage |
| [@rawcontentt](https://www.tiktok.com/@rawcontentt/video/7674591674521226527) | 6.7M / 185K (**36x**) | 1.3M | 2026-08-16 | 63 s | 0.75 · 0.5 s | Lately – January 18th (Shazam at 16 s) | speech_hold_drop | dismissive critique -> vulnerable confessions -> emotional drop |
| [@man1cae](https://www.tiktok.com/@man1cae/video/7653945050895846687) | 3.2M / 40K (**81x**) | 431K | 2026-06-21 | 61 s | 0.35 · 1.3 s | Fish – 443RAVES (Shazam at 46 s) | speech_hold_drop | speech hold -> drop montage |
| [@rawcontentt](https://www.tiktok.com/@rawcontentt/video/7705420231270878495) | 3.0M / 185K (**16x**) | 492K | 2026-11-07 | 60 s | 0.88 · 0.5 s | My Nigga (feat. Jeezy & Rich Homie Quan) – YG (Shazam at 45 s) | speech_hold_drop | multi-podcast build -> silhouette -> drop montage |

- **@dobronxsae**: A sustained shot of Islam Makhachev screaming in the Octagon builds tension before dropping into a hyper-sharpened photo/clip montage that repeats the exact same sequence of eight ferocious poses twice across consecutive beat cycles.
- **@mmaone.1**: Constructs a hypothetical dream match between Shara Magomedov and Khamzat Chimaev by stitching real UFC 294 entrance clips, crowd reactions, and a custom Tale of the Tape graphic. The slow, brooding chant soundtrack syncs with fighter walkouts and intense in-cage staredowns up to the referee's fight signal.
- **@mmaone.1**: Constructs a fantasy dream match between Islam Makhachev and Khamzat Chimaev by intercutting stylized walkout footage with a custom UFC championship Tale of the Tape graphic. Uses aggressive voiceover roars and hyper-sharpened HDR visuals rather than rapid cuts to build heavy atmospheric tension.
- **@nflcole**: Two separate celebrity soundbites (Rampage Jackson admitting Jones is better, then Shaq recounting an intimidation scare) build Jones' aura before dropping into aggressive phonk-fueled fight highlights.
- **@trxmma**: Intercuts Max Holloway's bloodied corner focus with Charles Oliveira's feral crouching snarl before exploding into rapid-fire strike impacts synched to heavy beat claps.
- **@zyzi.mmx**: Synchronizes brutal strike impacts with rhythmic phonk kicks using subtle camera shakes and speed-ramping, preserving raw fight commentary to tell Diego Lopes' comeback story.
- **@theroninedits**: Rotoscoped 3D typography placed behind Conor McGregor synced word-for-word with Bruce Buffer's arena introduction, transitioning seamlessly through an overhead cage shot into a hard-hitting fight montage.
- **@rawcontentt**: Juxtaposes condescending podcast commentary calling fighters 'losers' against intensely emotional post-fight confessions of family loss and Sean Strickland's existential monologue, dropping into visceral backstage heartbreak rather than highlight-reel violence.
- **@man1cae**: Pairs street-level gym folklore about Jon Jones' wild personality with Rampage Jackson's humbled admission that Bones is simply better, delaying the drop for over 36 seconds before unleashing vintage UFC finish highlights.
- **@rawcontentt**: Strings together comedic podcast clips from Usman, DC, and Shannon Sharpe discussing Max Holloway's alter-ego 'Jerome' before a silhouette mask smash cuts into a high-energy fight montage on the beat drop.

### sports hype: boxing

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@4lan._.an](https://www.tiktok.com/@4lan._.an/video/7690291018318597408) | 24.2M / 73K (**330x**) | 3.9M | 2026-09-27 | 17 s | 0.85 · 0.6 s | The Void – Alpha Ako (Shazam at 7 s) | other | knockout -> reaction meme -> repeat |
| [@daily_box2](https://www.tiktok.com/@daily_box2/video/7655695287373008135) | 4.4M / 54K (**82x**) | 470K | 2026-06-26 | 17 s | 0.29 · 2.6 s | La Cheyenne – El De Las R's (Shazam at 6 s) | montage_from_start | montage of head movement slips |

- **@4lan._.an**: Combines a brutal combat sports knockout and savage celebration with jarring, dark meme flash reactions (crying face, creepy uncanny visage, IShowSpeed shock face) timed to eerie, distorted audio.
- **@daily_box2**: Focuses purely on Canelo Alvarez's evasive head movement and punch-slipping defense across major bouts, synchronized to a slowed, rhythmic vocal loop. Each cut matches Canelo cleanly avoiding a flurry before smoothly rolling out of danger.

### sports hype: F1

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@neferrr_01](https://www.tiktok.com/@neferrr_01/video/7615765402781568274) | 7.7M / 10K (**789x**) | 1.6M | 2026-03-10 | 71 s | 0.88 · 0.9 s | Thunderstruck – AC/DC (Shazam at 36 s) | montage_from_start | rapid cycle teaser -> roster showcase |
| [@f1edits.ae](https://www.tiktok.com/@f1edits.ae/video/7650859268417096982) | 6.3M / 512K (**12x**) | 1.3M | 2026-06-13 | 18 s | 0.93 · 0.7 s | la la la – Swifty Sounds & speed up songs (Shazam at 7 s) | speech_hold_drop | teaser -> logo build -> drop montage |
| [@kilbisinka](https://www.tiktok.com/@kilbisinka/video/7634981792990203157) | 3.6M / 3K (**1101x**) | 423K | 2026-05-01 | 18 s | 0.21 · 2.9 s | MUTILATOR (SLOWED) – ZMAJOR & Lurk | montage_from_start | logo intro -> stacked driver reveals |

- **@neferrr_01**: Rapid-fire cycling of logos, car side-profiles, and driver cards that accelerates anticipation before locking into a rhythmic, team-by-team 2026 F1 lineup reveal. Each team segment showcases a 3D car livery render followed by stylized studio portraits of both drivers with custom typographic badges.
- **@f1edits.ae**: An opening barrage of onboard visor pull-downs snaps into the official F1 logo reveal before David Croft's famous 'lights out' call triggers a high-tempo celebratory race montage.
- **@kilbisinka**: An animated logo roulette leads into team-by-team sequences where four iconic drivers per team pop into a stacked horizontal lineup on each hard bass kick.

### political / speech

Four shapes: clapback/contrast, long emotional hold → warm montage, a metronomic nostalgia montage, and a speech chain over one instrumental.

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@youthvoicesalliance](https://www.tiktok.com/@youthvoicesalliance/video/7684388692944801037) | 18.6M / 37K (**500x**) | 5.0M | 2026-09-11 | 78 s | 0.06 · 8.6 s | I'll Believe In Anything – Wolf Parade (Shazam at 40 s) | compilation | sequential speeches -> anthem buildup |
| [@_perspective_brand_](https://www.tiktok.com/@_perspective_brand_/video/7615635774989536526) | 12.5M / 42K (**294x**) | 2.2M | 2026-03-10 | 38 s | 0.44 · 0.7 s | GIVE ME MORE – 7YE (Shazam at 18 s) | speech_hold_drop | speech hold -> drop |
| [@lacy.mp3](https://www.tiktok.com/@lacy.mp3/video/7416145994707995946) | 9.3M / 119K (**78x**) | 2.1M | 2024-09-19 | 24 s | 1.05 · 0.5 s | FIELD TRIP – ¥$, Kanye West & Ty Dolla $ign (Shazam at 11 s) | speech_hold_drop | speech hold -> drop |
| [@the.al.gore.era](https://www.tiktok.com/@the.al.gore.era/video/7670749452126162207) | 9.1M / 17K (**532x**) | 2.1M | 2026-08-06 | 32 s | 0.52 · 0.9 s | Love Letter – AGOK GUK GUK (Shazam at 15 s) | speech_hold_drop | speech hold -> emotional montage |
| [@flextapeae](https://www.tiktok.com/@flextapeae/video/7426510683308657950) | 9.0M / 103K (**87x**) | 1.4M | 2024-10-16 | 60 s | 0.53 · 1.4 s | KRUSHKRUSH! (Super Slowed) – Hussain Ali (Shazam at 30 s) | speech_hold_drop | dialogue setup -> bass drop montage |
| [@.shoumist](https://www.tiktok.com/@.shoumist/video/7659183902514318608) | 8.1M / 4K (**1981x**) | 1.7M | 2026-07-05 | 21 s | 0.66 · 1.1 s | Non-Stop – Leslie Odom Jr. & Lin-Manuel Miranda & Renée Elise Goldsberry & Phillipa Soo & Christopher Jackson & Original Broadway Cast of Hamilton | typographic | lyric typography -> comments -> debate montage |
| [@headquarters](https://www.tiktok.com/@headquarters/video/7685781548439735582) | 7.6M / 6.3M (**1x**) | 2.2M | 2026-09-15 | 24 s | 0.41 · 1.5 s | Take Me As I Am – Mary J. Blige (Shazam at 10 s) | montage_from_start | beat-synced nostalgia montage |
| [@noobeditor41](https://www.tiktok.com/@noobeditor41/video/7655867376335883551) | 5.4M / 8K (**658x**) | 658K | 2026-06-27 | 21 s | 0.70 · 1.1 s | Sir Henry and the Enchanted Forest – Kindermusik International (Shazam at 9 s) | switch_up_bait | bait -> countdown -> switch montage |
| [@masteringdiscipiine](https://www.tiktok.com/@masteringdiscipiine/video/7558284511532846358) | 4.8M / 83K (**58x**) | 644K | 2025-10-07 | 60 s | 0.33 · 2.5 s | En paix (Le Doc Presents Soledad & L.E. King) – Soledad & L.E. King (Shazam at 15 s) | story_captions | story speech -> movie b-roll montage |
| [@editsofourtimes](https://www.tiktok.com/@editsofourtimes/video/7700244432615968014) | 4.7M / 4K (**1084x**) | 1.0M | 2026-10-24 | 21 s | 0.88 · 0.9 s | Solace – Txmy | speech_hold_drop | speech hold -> archival montage |
| [@.magafx](https://www.tiktok.com/@.magafx/video/7708890044882341151) | 2.5M / 194K (**13x**) | 286K | 2026-11-16 | 16 s | 1.37 · 0.7 s | Miyagi & Andy Panda - Патрон (Patron) (Gemini guess, unconfirmed) | switch_up_bait | contrast setup -> drop montage |
| [@chamaeditsz](https://www.tiktok.com/@chamaeditsz/video/7708892923374472461) | 1.3M / 18K (**74x**) | 140K | 2026-11-16 | 44 s | 0.52 · 0.5 s | Nope your too late i already died (Instrumental cover) – wifiskeleton archive (Shazam at 32 s) | speech_hold_drop | speech hold -> slow drop montage |

- **@youthvoicesalliance**: Chains together famous feminist addresses from Pharrell Williams, Sheryl Lee Ralph, Emma Watson, and Chimamanda Ngozi Adichie over the instrumental of Beyoncé's '***Flawless'. The edit naturally crescendos by landing on Adichie's speech, which was famously sampled in that exact song.
- **@_perspective_brand_**: An extended 20-second unbroken speech setup where Barack Obama pauses as a heckler repeatedly shouts 'Jesus Christ is God!', concluding with Obama replying 'I agree' right before dropping into an aggressive phonk montage.
- **@lacy.mp3**: An uncut comedic interview clip of Barack Obama declaring himself 'The Rizzard of Oz' builds anticipation before dropping directly into a high-contrast swagger montage set to a laid-back Detroit trap beat.
- **@the.al.gore.era**: Holds on a long, vulnerable interview clip where Zohran Mamdani chokes up recounting death threats, before dropping into a warm, uplifting community montage over his voiceover citing Toni Morrison.
- **@flextapeae**: Sets up Kamala Harris's famous 'I'm speaking' debate lines against Donald Trump turning it back on her, before dropping into a high-energy phonk montage glorifying Trump's 'aura'. Rapid-fire clips repeat across two rhythmic beat cycles with impact zoom shakes.
- **@.shoumist**: Synchronizes the theatrical cadence of Hamilton's 'Non-Stop' with kinetic, high-fashion typography over clips of political debater Dean Withers, accentuating his viral rise with overlaid TikTok comments.
- **@headquarters**: Cuts at a rigid, metronomic 1.5-second cadence directly to the rhythm of slowed Lana Del Rey. Blends iconic presidential and campaign iconography with relatable 2010s economic artifacts to construct a feeling of political and cultural nostalgia.
- **@noobeditor41**: Sets up Donald Trump awkwardly dancing under the sarcastic text '"Best president"' with an audio countdown before abruptly cutting on the beat drop to Barack Obama displaying effortless presidential swagger and charisma.
- **@masteringdiscipiine**: Matthew McConaughey's reflective childhood story on hustle and grief acts as the continuous vocal anchor, accented by thematically matched cuts to his most iconic film performances like Interstellar and The Wolf of Wall Street.
- **@editsofourtimes**: Obama's iconic 2012 victory speech voiceover anchors a rapid chronological flashback through his 2007-2008 grassroots campaign, matching his roll call of identities to energized crowds.
- **@.magafx**: A political contrast edit pairing eccentric lifestyle photos of Kamala Harris's stepdaughter against sharp, slow-motion footage of Barron Trump in suits timed to a heavy Russian hip-hop beat drop.
- **@chamaeditsz**: Holds an unusually long, emotionally charged 33-second debate exchange before finally releasing into a slowed, reflective hero montage of stage appearances and rally moments.

### switch-up intro

The hook is a bait that the drop overturns. Two came from @gth_editzz, a presser-bar creator, and are filed in `assets/references/presser/`.

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@mastermatcha.tt](https://www.tiktok.com/@mastermatcha.tt/video/7605230778275876126) | 25.0M / 10K (**2451x**) | 4.5M | 2026-02-10 | 16 s | 0.18 · 2.5 s | Get It – Morenok (Shazam at 6 s) | other | headline hold -> drop montage |
| [@luctrix.editz](https://www.tiktok.com/@luctrix.editz/video/7612770980095724830) | 11.2M / 64K (**176x**) | 1.5M | 2026-03-02 | 36 s | 0.19 · 2.7 s | Be On (feat. Enphamus) – Da Getta (Shazam at 17 s) | speech_hold_drop | meme hook -> speech build -> drop |
| [@major.saif](https://www.tiktok.com/@major.saif/video/7673847281862429974) | 7.3M / 656K (**11x**) | 1.0M | 2026-08-14 | 12 s | 0.79 · 0.5 s | MONOLITH – KXRDELIUS & ZXVABEAT (Shazam at 4 s) | switch_up_bait | press clip -> meme zoom -> drop |
| [@gth_editzz](https://www.tiktok.com/@gth_editzz/video/7653921295624719630) | 2.0M / 9K (**227x**) | 196K | 2026-06-21 | 18 s | 0.95 · 0.4 s | Obito – Yasu3 (Shazam at 7 s) | switch_up_bait | meme bait -> match cut -> montage |
| [@gth_editzz](https://www.tiktok.com/@gth_editzz/video/7492170052473457962) | 1.6M / 9K (**182x**) | 241K | 2025-04-11 | 22 s | 0.57 · 1.5 s | 2 30de (Mega Slowed) – lagoyo (Shazam at 10 s) | switch_up_bait | bait -> black strobe -> drop montage |

- **@mastermatcha.tt**: A provocative viral news graphic is held through the song intro before dropping into a cinematic, slow-motion 'sigma' montage of Xi Jinping exuding power and international stature.
- **@luctrix.editz**: Pairs a viral GTA San Andreas meme soundbite over foreign protest footage with a solemn presidential ultimatum, releasing tension into a thunderous military aviation montage.
- **@major.saif**: A tense diplomatic exchange between Wang Yi and Benjamin Netanyahu is interrupted by a meme cutout of 'Gigachad Xi Jinping' zooming full-screen, dropping into a high-energy Chinese military parade phonk montage.
- **@gth_editzz**: Opens with a viral clip of a humanoid robot getting crossed over and falling, then match-cuts to Joel Embiid sprawled in the exact same position before turning into a dominant highlight reel.
- **@gth_editzz**: Contrasts sarcastic clips of Shai Gilgeous-Alexander labelled 'MVP' with a sudden shift to high-contrast monochrome Nikola Jokic staring menacingly and bulldozing opponents, timed to deep sub-bass impacts and haunting vocals.

### presser / interview story

Interview-story holds of 30–40 s before the drop; only @visonflims shows presser caption bars.

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@jpmixtapes](https://www.tiktok.com/@jpmixtapes/video/7703745265164979486) | 9.5M / 34K (**275x**) | 1.5M | 2026-11-03 | 60 s | 0.32 · 1.4 s | -36 Degrees (Interlude) – Kenny Moss (Shazam at 15 s) | speech_hold_drop | storytelling hold -> highlight drop |
| [@jpmixtapes](https://www.tiktok.com/@jpmixtapes/video/7697270110754540830) | 4.1M / 34K (**119x**) | 703K | 2026-10-16 | 60 s | 0.72 · 0.5 s | Broken Window Serenade – Whiskey Myers (Shazam at 30 s) | speech_hold_drop | speech hold -> music drop montage |
| [@zyzi.mmx](https://www.tiktok.com/@zyzi.mmx/video/7701578547332189458) | 4.0M / 194K (**21x**) | 516K | 2026-10-28 | 41 s | 0.07 · 2.8 s | unknown (Shazam: no match) | speech_hold_drop | speech hold -> drop |
| [@visonflims](https://www.tiktok.com/@visonflims/video/7674041934070992158) | 1.6M / 1K (**1512x**) | 215K | 2026-08-15 | 44 s | 0.22 · 1.9 s | Team – Lorde (Shazam at 22 s) | presser_captions | presser hold -> emotional drop |
| [@man1cae](https://www.tiktok.com/@man1cae/video/7660211708199210271) | 1.2M / 40K (**30x**) | 139K | 2026-07-08 | 61 s | 0.72 · 0.9 s | LEGACY – PIXY (Shazam at 46 s) | speech_hold_drop | speech narrative -> punchline -> drop montage |

- **@jpmixtapes**: An extended 39-second narrative build cross-cutting multiple interview perspectives on Larry Bird's savage trash talk before triggering a high-energy vintage highlight montage on his punchline.
- **@jpmixtapes**: Builds deep emotional resonance by holding Jimmy Kimmel's interview and Elle Duncan's iconic ESPN 'girl dad' eulogy before releasing tension into Kendrick Lamar's 'PRIDE.' The post-drop montage juxtaposes legendary on-court triumphs with tender father-daughter moments.
- **@zyzi.mmx**: An unusually long, hypnotic 35-second build holding a single slow-motion take of Bruce Buffer's full fighter introduction before abruptly flashing into a high-contrast black-and-white combat montage on the bass drop.
- **@visonflims**: Pairs LeBron's full press conference soundbite defending Kyrie Irving's zero-assist game with a cathartic transition into Frank Ocean's 'Godspeed' over their 2016 championship embraces.
- **@man1cae**: Sets up a serious debate between Terence Crawford and Joe Rogan regarding race and fight promotion, resolving in Conor McGregor's viral press conference punchline as the immediate trigger for the beat drop. The drop montage loops a tight set of iconic McGregor knockouts and ring celebrations twice, perfectly synchronized to…

### long-take, just music

Long takes: @highlightcentral19 (a new play every ~5–6 s by eye), @dunkman43 (median shot 4.0 s), @a378827bhs (2.0 s). Each lets a play finish before the cut, over one song. Scene-cut counts undercount letterboxed sports footage; check by eye.

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@a378827bhs](https://www.tiktok.com/@a378827bhs/video/7635147632263892238) | 19.5M / 33K (**584x**) | 2.4M | 2026-05-02 | 60 s | 0.33 · 2.0 s | Sisther Jaen – Master Deep RZA (Shazam at 45 s) | compilation | continuous highlight sequence |
| [@highlightcentral19](https://www.tiktok.com/@highlightcentral19/video/7710912247983361311) | 13.3M / 53K (**250x**) | 722K | 2026-11-22 | 53 s | 0.04 · 8.1 s | Vibin – Wxoda | compilation | continuous highlight reel compilation |
| [@dunkman43](https://www.tiktok.com/@dunkman43/video/7589294808737352990) | 11.5M / 134K (**86x**) | 1.1M | 2025-12-29 | 60 s | 0.23 · 4.0 s | RunningBack QuarterBack – StarEasy & Nitty 2 PoTz (Shazam at 15 s) | compilation | continuous rap beat compilation |

- **@a378827bhs**: Pairs the effortless cool and strutting tempo of Michael Jackson's 'Billie Jean' with baseball's smoothest athletic highlights—from frictionless slides to miraculous tag evasions.
- **@highlightcentral19**: A curated compilation of improbable, iconic NFL and college football plays strung together over an energetic Michigan rap soundtrack, tied together by a persistent discussion-starter text overlay.
- **@dunkman43**: Pairs classic, jaw-dropping NFL plays and hurdles with a steady, rhythmic hip-hop track. Each highlight is allowed to play out its full athletic climax before cutting on beat to the next clip.

### anime

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@maderezs](https://www.tiktok.com/@maderezs/video/7634264929352043783) | 61.2M / 4.4M (**14x**) | 9.4M | 2026-04-29 | 17 s | 0.46 · 1.1 s | Runaway – AURORA (Shazam at 7 s) | other | 3D intro -> logo flash -> aesthetic montage |
| [@.toxicq](https://www.tiktok.com/@.toxicq/video/7471768318530096427) | 25.9M / 17K (**1551x**) | 3.1M | 2025-02-15 | 34 s | 0.40 · 1.7 s | Motivation GooseBumps – Lofi Seducer (Shazam at 16 s) | typographic | kinetic typography -> wide letterbox clips |
| [@emars_amv](https://www.tiktok.com/@emars_amv/video/7623117366309768465) | 24.0M / 94K (**256x**) | 4.2M | 2026-03-30 | 60 s | 0.93 · 0.6 s | Shamisen Hunter – Satxri (Shazam at 30 s) | switch_up_bait | shamisen intro -> snap drop -> sakuga montage |
| [@animefightamvs](https://www.tiktok.com/@animefightamvs/video/7658898010352520478) | 21.7M / 960K (**23x**) | 3.9M | 2026-07-05 | 19 s | 1.49 · 0.5 s | Deadz (feat. 2 Chainz) – Migos (Shazam at 8 s) | speech_hold_drop | speech hold -> drop |
| [@myst.17](https://www.tiktok.com/@myst.17/video/7597515846927355158) | 17.7M / 56K (**314x**) | 3.3M | 2026-01-20 | 35 s | 0.53 · 0.8 s | Hit #2 – 125 Rue Montmartre (Shazam at 17 s) | speech_hold_drop | speech hold -> drop |
| [@cinemvtic_](https://www.tiktok.com/@cinemvtic_/video/7621685841978494222) | 16.5M / 161K (**102x**) | 2.6M | 2026-03-26 | 30 s | 0.96 · 0.9 s | No Hands (feat. Roscoe Dash & Wale) – Waka Flocka Flame (Shazam at 14 s) | speech_hold_drop | triptych intro -> domain expansion -> drop montage |
| [@izografiya.tt](https://www.tiktok.com/@izografiya.tt/video/7704039848046300437) | 9.5M / 58K (**162x**) | 3.1M | 2026-11-03 | 15 s | 1.71 · 0.6 s | Ritmox – JonyDj (Shazam at 5 s) | montage_from_start | rapid face alternates -> beat drop |

- **@maderezs**: Opens with an original 3D CGI camera glide across a glowing blue Nichirin blade that dives into a cave logo reveal, then bursts through an intense white flash into a collection of hyper-smooth, saturated Demon Slayer character beauty shots.
- **@.toxicq**: Alternating stark black typography title cards with ultra-wide horizontal slit letterbox cutaways of iconic Attack on Titan scenes. Key words are emphasized in Survey Corps dark green, timed strictly to Erwin Smith's speech and heavy bass hits.
- **@emars_amv**: Zenitsu aggressively playing the shamisen gradually forces open black letterbox bars in time with traditional string plucks, culminating in Nakime's biwa strike to trigger an explosive multi-anime sakuga montage. Punchy beat drops synchronize with hard martial arts impacts, slicing animations, and dynamic split-screen pop-ins.
- **@animefightamvs**: An iconic anime voiceover line ('My magic is never giving up!') plays over a suspenseful build with a glowing demon clover and eye zoom, dropping abruptly into a bouncy trap track synced to heavy action beats.
- **@myst.17**: An extended 25-second live-action dialogue setup from The Good Doctor explaining Eren Jaeger's motives drops precisely on the word 'FREEDOM' into a melancholic anime retrospective montage.
- **@cinemvtic_**: Combines high-fidelity Sendai Colony fan animation with large, elegant serif title cards ('TRANCE', 'NO HANDS') integrated behind the subject. Drops directly from a three-way Domain Expansion dialogue into synchronized combat choreography.
- **@izografiya.tt**: Rapid alternating cuts between Toji and Megumi match facial angles to rhythmic ticking percussion before transitioning into punchy father-son parallel shots on the beat drop.

### film (4K cinematic)

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@mxdhav.aep](https://www.tiktok.com/@mxdhav.aep/video/7472771605064617247) | 91.7M / 311K (**295x**) | 8.4M | 2025-02-18 | 18 s | 0.65 · 1.1 s | Runaway – AURORA (Shazam at 7 s) | montage_from_start | scenic montage -> title reveal -> emotional beauty shots |
| [@domivfx26](https://www.tiktok.com/@domivfx26/video/7633104792285351190) | 23.2M / 328K (**71x**) | 4.1M | 2026-04-26 | 13 s | 0.45 · 1.6 s | Bad – Michael Jackson (Shazam at 4 s) | typographic | title intro -> kinetic lyric montage |
| [@sameditsfx](https://www.tiktok.com/@sameditsfx/video/7590420073756495105) | 20.7M / 38K (**549x**) | 3.9M | 2026-01-01 | 29 s | 0.54 · 1.5 s | ISOLATION (Perfectly Slowed) – N!GHTvisiøn (Shazam at 13 s) | montage_from_start | beat-synced motion montage |
| [@jur.aep](https://www.tiktok.com/@jur.aep/video/7674281591903915278) | 4.6M / 41K (**113x**) | 526K | 2026-08-15 | 61 s | 0.76 · 1.1 s | Mr.Wyslee (Stay Tuned) – Speek Wyslee (Shazam at 31 s) | speech_hold_drop | speech hold -> drop |

- **@mxdhav.aep**: Combines Disney CGI trailer footage with an aggressive hyper-sharpened HDR color grade, pacing slow scenic landscape reveals to the soaring vocal cadence of AURORA.
- **@domivfx26**: Combines energetic kinetic 3D typography precisely mapped to Michael Jackson's lyrical vocal stabs with fast-paced motion-blurred match cuts of his iconic dance moves.
- **@sameditsfx**: Hyper-sharpened amber CC paired with violent directional whip zooms and rotational motion blurs timed precisely to every heavy bass hit.
- **@jur.aep**: Builds a solemn, tragic origin narrative for Doctor Doom using an extended emotional voiceover and cinematic character close-ups before detonating into an explosive, rapid-fire comic panel montage at 'for I am Doom'.

### science / math

Diagrams cut like hype edits, physics motion graphics, and Einstein/Tesla photo montages. @man_ia_c is not a beat edit; it is kept as a captioned-story format.

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@tocrus_](https://www.tiktok.com/@tocrus_/video/7284849391066795297) | 24.8M / 300K (**83x**) | 4.0M | 2023-10-01 | 17 s | 1.52 · 0.6 s | ecstacy (slowed) – SUICIDAL-IDOL (Shazam at 7 s) | montage_from_start | lyric intro -> collage -> drop montage |
| [@.dxdgn](https://www.tiktok.com/@.dxdgn/video/7554150835245059342) | 24.0M / 47K (**507x**) | 2.0M | 2025-09-25 | 13 s | 0.74 · 1.2 s | AcTuGmAtU3M.. - Slowed – AV3RN1X | montage_from_start | icon build -> beat drop -> outro watermark |
| [@ilikescrolling1256](https://www.tiktok.com/@ilikescrolling1256/video/7605207833239506183) | 21.1M / 29K (**738x**) | 2.9M | 2026-02-10 | 15 s | 0.89 · 0.9 s | TRILLIUM HARDTEKK – S3RL & Bearn (Shazam at 6 s) | montage_from_start | intro build -> title cards -> drop montage |
| [@man_ia_c](https://www.tiktok.com/@man_ia_c/video/7693494009494342945) | 19.7M / 331K (**60x**) | 2.3M | 2026-10-06 | 80 s | 0.06 · 8.3 s | unknown (Shazam: no match) | story_captions | countdown -> wireframe -> whiteout -> aftermath |
| [@.nexusfx](https://www.tiktok.com/@.nexusfx/video/7378666671608794410) | 12.4M / 29K (**429x**) | 2.1M | 2024-06-10 | 33 s | 0.83 · 1.0 s | Telescope – rexqer (Shazam at 16 s) | speech_hold_drop | speech hold -> flash -> drop montage -> outro |
| [@fathz.kyfilms](https://www.tiktok.com/@fathz.kyfilms/video/7607316467096358165) | 10.6M / 13K (**791x**) | 1.1M | 2026-02-16 | 17 s | 1.30 · 0.6 s | CARAMEL JUMP (Slowed) – Wrongritual (Shazam at 11 s) | montage_from_start | past vs future -> crew reveal -> launch drop |
| [@pitochk](https://www.tiktok.com/@pitochk/video/7682421411322907937) | 9.5M / 1.7M (**6x**) | 2.2M | 2026-09-06 | 18 s | 1.58 · 0.4 s | WANNABE TEKK - Slowed – wharoxmane | speech_hold_drop | drawn intro -> drop -> science montage |
| [@mathpill0](https://www.tiktok.com/@mathpill0/video/7688464709158325535) | 9.4M / 55K (**171x**) | 1.7M | 2026-09-22 | 17 s | 0.17 · 1.2 s | Obsessed – SadCuteBoi (Shazam at 6 s) | switch_up_bait | rapid teaser -> title hold -> showcase drop |
| [@raven48480](https://www.tiktok.com/@raven48480/video/7695132003766701343) | 6.6M / 73K (**91x**) | 918K | 2026-10-10 | 20 s | 0.64 · 1.1 s | Cradles (Bass Boosted) – you and stuff & dollvirus (Shazam at 8 s) | speech_hold_drop | speech hold -> drop |

- **@tocrus_**: Combines historic black-and-white Einstein imagery with modern phonk/pop meme culture, punctuated by a rapid magazine cover collage revealing an Einstein popularity hashtag. The drop transitions into high-fps, colorized, interpolated archival clips synced to the upbeat bounce of the track.
- **@.dxdgn**: High-intensity motion graphics edit animating mathematical and scientific phenomena (Einstein equations, Bohr atom, fractals, molecules) to a hard-hitting phonk beat. Uses striking dual-tone crimson and white neon glows over pure black with inverted negative flash transitions.
- **@ilikescrolling1256**: Applies hype fan-edit conventions (beat-synced zooms, Dutch angle tilts, flash transitions) humorously to textbook math function graphs, treating algebraic curves like anime or sports edit subjects.
- **@man_ia_c**: Combines a real-time HUD countdown timer with evocative first-person italicized captions, visualizing a scientific apocalyptic thought experiment through stylized 3D low-poly wireframes and planetary scale destruction.
- **@.nexusfx**: Tense narrative standoff held with word-by-word bold subtitles before a high-contrast whiteout flash drops into a drill rap montage showcasing Einstein's coldest character moments, culminating in an elaborate 3D glitch watermark card.
- **@fathz.kyfilms**: Juxtaposes 1969 Apollo footage against the upcoming Artemis II mission, using a sequential four-panel split-screen crew reveal to build anticipation before exploding into rocket launches synced to the beat.
- **@pitochk**: The creator hand-drew ~200 colored pencil frames for the dramatic speech buildup before morphing a sketched stalking cat into live footage and a rapid CGI science documentary montage.
- **@mathpill0**: Applies high-end fan edit aesthetics to mathematics, presenting standard function plots with moody R&B pacing and glowing particle tracers synced precisely to the musical rhythm.
- **@raven48480**: Uses a street trivia clip's naive question ('What does he do?') as the build-up before detonating into a high-octane phonk montage of Nikola Tesla's iconic high-voltage laboratory photos.

### history

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@th3_e1ect](https://www.tiktok.com/@th3_e1ect/video/7677188854666874132) | 18.4M / 29K (**643x**) | 2.0M | 2026-08-23 | 28 s | 1.14 · 0.5 s | Ainsi Bas La Vida – Indila (Shazam at 12 s) | speech_hold_drop | speech hold -> drop montage |
| [@re1nyn](https://www.tiktok.com/@re1nyn/video/7689071446341012743) | 10.6M / 22K (**477x**) | 1.5M | 2026-09-24 | 20 s | 0.78 · 0.9 s | Amour plastique – Videoclub, Adèle Castillon & Mattyeux (Shazam at 8 s) | montage_from_start | rhythmic split-panel -> cross-dissolve montage |
| [@kairosyncc](https://www.tiktok.com/@kairosyncc/video/7687268765150612767) | 3.6M / 29K (**123x**) | 517K | 2026-09-19 | 12 s | 1.83 · 0.5 s | RAGING WOLF – Sematary (Shazam at 4 s) | montage_from_start | beat sync montage from start |
| [@tiktik.752](https://www.tiktok.com/@tiktik.752/video/7702747459302264082) | 2.0M / 23K (**86x**) | 285K | 2026-10-31 | 21 s | 1.61 · 0.6 s | My Ordinary Life – Speedy Radio (Shazam at 9 s) | montage_from_start | childhood rivalry -> royal map -> battlefield |
| [@_honorable._](https://www.tiktok.com/@_honorable._/video/7705939880617970974) | 1.2M / 1K (**1140x**) | 186K | 2026-11-08 | 21 s | 0.84 · 0.9 s | LIKE THAT (freestyle) – Bousmara Division N°1 (Shazam at 9 s) | montage_from_start | intro -> map -> montage |

- **@th3_e1ect**: Pairs the iconic speech from Napoleon: Total War ('My enemies are many, my equals are none') over an animated coalition map with an energetic French pop drop that alternates between animated territorial conquest maps and classic Napoleon portraits.
- **@re1nyn**: Utilizes rhythmic split-panel mosaic reveals (vertical and horizontal three-way slices) synced tightly to the percussion before shifting into flowing cross-dissolves depicting Napoleon's campaigns and eventual solitary exile.
- **@kairosyncc**: A relentless, high-contrast showcase of Galactic Empire military might cut aggressively on every heavy 808 distortion hit. The entire sequence is anchored visually by a pulsing, glowing red Galactic Empire crest watermark fixed dead center.
- **@tiktik.752**: Uses a smooth match dissolve to age the royal cousins from children playing with toy soldiers to their adult monarch counterparts, before contrasting their grand posturing with the brutal industrial slaughter of World War I.
- **@_honorable._**: Syncs Mongolian conquest art and reenactments to a Doja Cat pop beat, featuring a pulsing empire expansion map with rapid casualty counters and animated Soyombo emblem graphics.

### mog / aura

Mog/aura: one literal 'mogged' censor-bar edit (@kbeditz99), the rest aura montages with bait intros or loops.

| creator | views / followers (vpf) | likes | posted | length | cuts/s · median shot | song | format | macro shape |
|---|---|---|---|---|---|---|---|---|
| [@premoteks](https://www.tiktok.com/@premoteks/video/7696673933092883764) | 10.4M / 179K (**58x**) | 1.6M | 2026-10-14 | 26 s | 0.79 · 0.7 s | ELA PEIDA TEKK (feat. DJ llz) [Ultra Slowed] – Dj v2be, DJ SMG, XSKAY11 & h3mnyy (Shazam at 12 s) | switch_up_bait | cartoon bait -> phonk montage |
| [@7aevexi](https://www.tiktok.com/@7aevexi/video/7706597688384490774) | 9.7M / 21K (**453x**) | 1.1M | 2026-11-10 | 23 s | 1.24 · 0.8 s | Shotta's – Season 25 | montage_from_start | build -> drop montage -> loop repeat |
| [@sskevo](https://www.tiktok.com/@sskevo/video/7177504022104919301) | 8.3M / 18K (**449x**) | 469K | 2022-12-15 | 15 s | 0.64 · 0.9 s | METAMORPHOSIS (Slowed + Reverb) – INTERWORLD (Shazam at 6 s) | other | walking intro -> phonk drop |
| [@kbeditz99](https://www.tiktok.com/@kbeditz99/video/7659778040389438741) | 6.5M / 70K (**93x**) | 410K | 2026-07-07 | 24 s | 0.29 · 1.5 s | unknown (Shazam: no match) | speech_hold_drop | speech hold -> drop |
| [@returnofmxnster](https://www.tiktok.com/@returnofmxnster/video/7707498753669762334) | 6.0M / 218K (**27x**) | 944K | 2026-11-13 | 15 s | 0.26 · 3.2 s | CRAMPS (Super Slowed) – NEVORA & zhyar (Shazam at 6 s) | speech_hold_drop | speech comparison -> beat drop montage |
| [@mute.aep](https://www.tiktok.com/@mute.aep/video/7496590575177714966) | 2.4M / 39K (**61x**) | 116K | 2025-04-23 | 21 s | 1.46 · 0.6 s | unknown (Shazam: no match) | montage_from_start | montage -> loop repeat -> outro |

- **@premoteks**: An extended vintage cartoon meme clip builds anticipation before a jarring hard-cut drop into a high-contrast, charismatic Patrick Jane aura montage synced to heavy Brazilian funk beats.
- **@7aevexi**: Builds tension using heated referee confrontations and training clips before hitting a hard flash drop into an 11-clip swagger montage that repeats identically across both rap bars.
- **@sskevo**: Holds the iconic office headphone walking shot for nearly six seconds to build anticipation before exploding into high-impact, beat-synced cuts with intense glow flashes on the phonk drop.
- **@kbeditz99**: A podcast/vlog debate about looksmaxxing and whether Marlon moggs transitions via a red 'mogged' censor bar and a vertical slide-up into a heavy bass drop montage highlighting Marlon's jawline and facial symmetry.
- **@returnofmxnster**: Juxtaposes two Streamer Awards presentation clips ('2025' and '2026') announcing Flight as the winner to an empty seat, before exploding into a high-energy flex montage of Flight's music videos synced to heavy 808s.
- **@mute.aep**: Hyper-stylized high-contrast black-and-silver color grade paired with halftone dot raster transitions, glowing cross/rune vector animations, and a seamless two-cycle loop.

Night-3 metrics fetched 2026-11-29 to 2026-11-29 by `niches.probe`; craft notes Gemini (gemini-3.8-flash at 8 fps), measured columns from `reference.analyze_reference` (scene cuts, so dissolves are missed and flashes can count).
<!-- night3-looks:end -->

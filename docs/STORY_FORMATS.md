# Story formats (`edit-engine story`)

**Full 9:16 screen (user rule, 2026-11-28).** Our edits always fill the vertical screen, even when the
reference doesn't. ajm_films posts 16:9 and locoprezident43 uses a 4:5 band: those frames are recorded below
as what the references do, **not something to copy**. `canvas: "vertical"` (the default) crops every shot to
9:16 with a window that follows its subject (faces via YuNet, else saliency; `tracking.subject_track`).
`crop_bottom` keeps a broadcast scorebug out of the crop. `vertical_band` remains only to compare against the
references. **Exception (user ask, 2026-11-29):** true 16:9 edits are wanted too (`canvas: "landscape"`, 1920x1080),
after the realizedsanth reference below. TikTok plays them with its "Full screen" button. The rule against a band
or a small picture inside a 9:16 frame still stands.

Two accounts the user pointed at on 2026-11-28 as doing very well. 10 edits from each are in
`assets/references/ajm_films/` and `assets/references/locoprezident43/` (git-ignored, with `.info.json`).
Numbers below come from the measured references: cuts, shot lengths, beats per cut, flashes, luma and text.

## ajm_films: movie dialogue → drop (16:9 landscape)

**The one to copy (the user, 2026-12-20: "make like 5 to 10 in this style"):** "It was foolish of you to come here
tonight Tom" (Dumbledore, 34 s, 2.6M views, 550K likes, EsDeeKid; `assets/references/ajm_films/TikTok_7700561670376148256.mp4`).
- **The scene is an exchange, not a monologue:** ~20 s of one scene (Order of the Phoenix, Dumbledore's escape from
  his office) where several people talk (Fudge, Umbridge, Kingsley, Dumbledore). It is one source, so one talking
  clip. The room turns against the hero, he answers with a flex, and the last line is someone else naming it:
  Kingsley's "you may not like it, Minister, but you can't deny... Dumbledore's got *style*", the drop on "style".
  Cutaways inside the scene (the phoenix, the fire, Harry's face) keep the picture moving under the talk.
- **Captions are the look:** 2-4 words a card, stacked in 2-3 lines with every word its own size (a ladder:
  "I / HAVE / **NO** / intention"), in the film's own display face, a new bright colour each card (lime, hot pink,
  yellow, purple, white) on the punch word, set beside the speaker's face, cut on with the words. Ours: `caption_style:
  "ajm"` (caption_styles/ajm.json: franz with at most 3 words a card and one serif face, the `emph` word 1.6x and
  coloured) with `emph` on each line's punch word, short ones too ("no"). Not plain franz: in speech it sends a card of
  4+ words to the small whisper tier, which drops the emphasis.
- **Montage after the drop:** ~11 s of the character's biggest moments in colour-clashing shots (green spell fire,
  orange blaze, pink-blue duel), 1.5-2 beats each, a flash on the drop, then one held last shot (~2.5 s).

- **Canvas (theirs, not to copy):** 1920x1080 landscape, posted as is (TikTok letterboxes it). Ours fill 9:16.
- **Length:** 26-34 s. Usually 0.5-1.0 cuts/s overall, median shot 0.5-1.4 s.
- **Shape:** a famous scene plays first with its own sound for about 10-17 s. Word-timed captions sit mid-frame,
  and a song creeps in underneath (a build or intro). On the frame after the last line the song's drop
  hits. Then comes a fast montage of the character's iconic moments, about 1.5-2 beats per cut. The last shot
  is held for a title stamp.
- **Look:** dark, high-contrast film grade with a strong vignette (0.35-0.6). White flash hits on about 15% of
  cuts, a light shake now and then, almost no slow motion.
- **Text:** captions only during the dialogue. They are white or gold, in caps, sit mid-frame, and pick out
  a few words in an emphasis colour. There is no text over the montage except the final stamp.
- **Preset:** `styles/ajm_movie.json`.

## locoprezident43: NBA storyline (9:16)

- **Canvas (theirs, not to copy):** 1080x1920. Each broadcast clip is cropped to a **4:5 window** across the middle (about 70% of
  the height). The space above and below is filled with a blurred, darkened copy of the same window. A
  hook title sits in the top band.
- **Length:** 28-61 s. Slow by edit standards: 0.34-0.6 cuts/s, median shot 1.0-2.8 s, 2-5 beats per cut.
- **Shape:** a hook ("Luka had the Spurs down 20..."), then the story told in clips with their own game,
  commentary or mic'd-up sound over a soft song. On the turn there's a warm flash, and the reactions are in
  slow motion (10-23% of runtime). The payoff lands on the song's drop.
- **Text:** yellow outlined quote captions (what the commentator or player says), red caps labels
  ("IGNORES LAMELO") and green stat counters ("52 PTS"). All in heavy Poppins with a black stroke.
- **Look:** warm, saturated, with an orange flash colour and a soft vignette. Broadcast score bugs stay in.
  Channel logos in the corners fall outside the 4:5 window.
- **Preset:** `styles/loco_nba.json`.

## ca.editz: text-over-music storyline (Chris Paul, 61 for his grandpa)

The user's model edit (2026-11-29: "great model edit with text over music, storytelling, great transition from
the long intro to the edit"): https://www.tiktok.com/t/ZPNm9Q8V8/ (ca.editz5, 990K views, 185K likes, 60 s,
720x720). Copy in `assets/references/user/https_www_tiktok_com_t_ZPNm9Q8V8_.mp4`. Measured:

- **No voice at all.** The story is told only in on-screen text over one song. Nothing from the source audio.
- **Text:** white condensed bold (Anton-like), sentence case, each line in curly quotes, a thin black outline
  plus a drop shadow, small, low in the frame. A sentence is broken into 2-5 word fragments ("Several teenagers
  tried to" / "Rob Chris's grandfather."), each held about 1.0-2.0 s, back to back with no gaps. 27 lines in
  40 s. Lines change on their own clock, not on the cuts.
- **Shape (60 s):** 0-9 s the tragedy (grandfather's house, news footage, his portrait held ~6 s);
  9-14 s the player's grief (looking up on the bench, kneeling, walking to the funeral); 14-40 s the tribute game
  told play by play over grainy footage ("demanded to play", "his only mission was to reach 61 points",
  "one for every year of his grandpa's life", then the twist: he missed the free throw on purpose to stay at 61);
  the payoff line ("crying his eyes out.") ends at 40.6 s.
- **The transition:** the song plays softly the whole intro, then its bass and beat come in (+4 dB low band) on
  the frame after the payoff line. That's where the montage starts: highlights cut on the beat, about one beat
  (0.4-0.8 s) per cut, with motion-blurred plays. The bass steps up again around 52 s.
- **Ending:** the montage slows to the grief shots from the start (looking up, the funeral walk) as bookends.
- **Story shots:** 1.5-6 s each, ~16 shots in 40 s, slow pushes on photos, no flashes until the drop.

`edit-engine story` does this with `narration` (spec-level lines, back to back from frame 0, timed by reading
length, `hold` adds a pause, `dur` overrides) and a song whose drop is its own beat entry. The story section is
sized so its last line ends exactly on the drop. First build: `assets/isaiah-thomas/story/isaiah-thomas-53-for-chyna.json`
(Isaiah Thomas's sister Chyna, 53 points on her 23rd birthday) over Runaway (slowed), whose piano runs alone for
42.31 s before the drums.

## amusadagreat: political clapback (attack -> comeback -> drop)

The user's political references (2026-11-29: "want some political edits too make some in these style"):
https://www.tiktok.com/t/ZPNmxD85B/ (3.8M views, 54 s) and https://www.tiktok.com/t/ZPNm9yTF8/ (128K, 40 s), both
Abdul El-Sayed answering Trump, both on "vintage vuitton" by earfzilla. Copies in `assets/references/user/`.

- **Canvas (theirs, not to copy):** a near-square band over black. Ours fill 9:16.
- **Shape:** the attacker's line first (a rally or press clip, 11 s, its own sound), then the target's answer
  (11-25 s, crowd erupting). Both get thin pale-yellow lowercase word captions mid-frame (2-3 words at a time).
  The song creeps in under the answer, and its drop hits on the frame after the comeback lands (22 s and 36 s
  into the two refs).
- **Montage:** 12-15 s of the winner cut every beat or two: campaign-ad b-roll (walking the city, the gym), family
  photos, graduation, a gas-pump price ticking, title cards ("HIS NAME..?", "MICHIGAN'S OWN ABDUL EL-SAYED").
  Warm, faded, retro-TV grade with a strong vignette and bloomy white flashes.
- **Ending:** one more line from the winner, captioned, over the song ("let them know tomorrow that the bad guys
  lost"). `outro` shots in the spec do this: they play at their own length after the montage, with their own sound.
- **Preset:** `styles/clapback_politics.json`.
- **Real words only.** Every line comes from the real clip at its real time, and the captions are whisper's
  words (`fix_words` only fixes mishearings). Never cut a quote so that it says something the speaker didn't mean.

## houseofqing: Victor Gao quote -> grey China montage on "ski slopes"

User pointer (2026-11-29: "lots of overlap similar clips and ideas, copy them exactly, esp their music, they use one song
for like half their edits"). @houseofqing: 41K followers, 104 videos listed, a China account since 2026-09-26 (before
that, low-view wealth/sports edits). 16 top videos in `assets/references/houseofqing/` (git-ignored, `.info.json`);
full listing in `work/refs/houseofqing/listing.json`.

- **The song:** "ski slopes" by Lex Amarni, on 28 of the 69 China edits (median 247K, best 5.8M / 3.9M / 2.8M / 2.7M).
  Chroma match 0.98-0.99 on all 4 checked: the **original** version at normal speed, playing **from 0:00**. Its 10 s
  intro (no bass) runs under the quote; the bass drops at **10.13 s**, exactly on the cut into the montage. 95.7 bpm;
  a one-bar bass gap at 19.0-19.9 s. File: `assets/china/music/ski_slopes.wav` (SoundCloud, Lex Amarni's upload).
- **The other half** ("original sound", 41 videos, median 405K, best 9.4M) is the same skeleton with other songs
  (RAGING WOLF instrumental, L'amour Toujours) or longer speech clips (30-58 s).
- **Shape (20-25 s):** hook 8-10 s: one interview line with its own sound (Victor Gao on Channel 4 / documentary /
  podcast, Xi, Wang Yi, Trump-Xi), sometimes the interviewer's question first ("China will lose the US market, 15%"
  -> "we don't care, China has been here for 5,000 years"). Then 11-15 s of montage, a cut every 1-2 beats (0.6-1.3 s):
  Shanghai/Chongqing at night, PLA march-past, J-20s and tankers, Tiananmen, Xi, Great Wall, Zhangjiajie.
- **Captions:** one word at a time, white bold serif caps (Times) with a soft shadow, low in the picture; only on the
  quote. A documentary hook keeps its small baked sentence subtitles instead.
- **Look:** dark and faded, nearly colourless (mean luma ~60/255, highlights held ~110-140, saturation low, neutral
  grey), no flashes, no shakes, no title. Posted 16:9 in black bars (theirs, not to copy: ours fill 9:16).
- **Topics repeat:** the same 4-5 Gao lines ("no second shot", "we don't care", "tit for tat", "5,000 years",
  "the demise") are re-cut again and again with different B-roll, 1-2 posts a day.
- **Preset:** `styles/qing.json`. Specs: `assets/china/story/victor-gao-*.json` (footage in `assets/china/footage/`,
  from YouTube with Chrome cookies).

## realizedsanth: the switch-up ("There can only be one Empire", 16:9)

User pointer (2026-11-29: "another great edit to learn from especially the high quality clips and horizontal with
option for full screen ... great song and clip selection and style too and transition from intro ... the switch up on
the intro is clean"). @realizedsanth, 778K views / 146K likes, 28.2 s, **1920x1080**, posted as is so TikTok shows
its "Full screen" button. File: `assets/references/user/https_www_tiktok_com_t_ZPNm43Q7u_.mp4`.

- **The switch-up (0-3.8 s):** bait first. 0-1.25 s Xi's New Year address with a "WASSUP BEIJING" caption, 1.25-2.0 s
  a PLA march-past, both under the rival's meme song ("wassup beijing", y2ktears, Shazam), which is **cut dead** at
  2.0 s. 2.0-3.6 s: black, and an a cappella line ("you really oughta go home", not from either song) is read word
  by word in glowing condensed caps, centred: "YOU / YOU REALLY / YOU REALLY OUGHTA", cleared, "GO / GO HOME." About
  a frame of silence, then at 3.8 s the real song's drop on the hardest shot (a bald eagle striking the water) and a
  white blow-out frame.
- **The song:** "Phantom", EsDeeKid & Rico Ace (UK rap, rated love), from **13.75 s** in the song (chroma 0.99, same
  speed and pitch), 140 bpm. Its bass drops out twice in every 8 beats (beats 4-5 and 6.5-8 after the drop); the
  "your national anthem" line lands about 5 s after the drop. It plays to the end and fades over a black tail.
- **Montage (3.8-25 s, about 50 beats):** a cut every **1.5 beats** (0.64 s), on UK drill's 3-3-2 bass rather than
  the quarter-note grid, with a few 1-beat and half-beat shots. US military footage, sharp and 16:9 (ad and
  recruiting-film quality, no news footage, no logos): eagle, jets on afterburner, cockpit POV, carriers, missile launches,
  Iwo Jima flag, night-vision raid, Blue Angels, F-22, F-35 low over water, tanks, helicopters, Statue of Liberty,
  the flag. About one white frame every 4-6 cuts on the bass returns, a black breath on the second bass gap of every
  8 beats.
- **Ending:** the waving flag drains to black and white, cut to black, the creator's handle typed in (theirs; we
  end on black).
- **Look:** cold, desaturated cinema grade (the flag keeps some red), crushed shadows, strong vignette, no shakes,
  no text over the montage.
- **Ours:** `canvas: "landscape"` (a true 1920x1080 edit; films with baked-in 2.39:1 bars are zoomed to fill),
  style `switch_up`. The spec carries the switch-up: `bait` (a second song by time, cut dead), a story shot with
  `picture: "black"` (the taunt line's own sound and captions on black), `song.enter: "drop"` (the real song
  silent until the first montage frame), montage `beats: 1.5` (fractional beats interpolate the grid) and
  `"src": "@black"` breaths. One talking intro holds here too: the bait is picture plus its own music, with no
  dialogue (a story shot with `audio` and no captions, cut before any word), and only the black card talks.
  Specs: `assets/{paul-atreides,hamilton,isle-of-man-tt}/story/*.json`.

## mma_chaos2: long takes, just music (Anderson Silva, 900K views)

The user's reference (2026-11-29, https://www.tiktok.com/t/ZPNmqFjRQ/): "a long edit with long clips and just music
nothing fancy doing very well". 70 s, 9 shots (about 7.5 s each, cuts at 8, 19, 23.7, 27.8, 39.2, 42.2, 45.5, 54,
62.1 s): Anderson Silva clowning Chris Weidman round after round, then the knockout. No source sound, one 87 bpm song
from the first frame to the last, no flashes, zooms, speed ramps or beat cuts. One meme caption over the first ~12 s
("The type of stuff a fighter does when u bet your house on him"). It is posted as 16:9 inside a 9:16 frame with black
bars: do not copy that (full-screen rule). Use a true 16:9 canvas for broadcast footage where two people or the
action must stay whole, or 9:16 for a vertical subject.

Why it works: one moment told in order, uncut, so the viewer watches it happen; the caption sets up the payoff.

Built as story specs with only `story` shots (no montage, `audio: false`), style `long_take` (true broadcast colour,
no hits), `song.enter: "under"`, `start` picked so a swell lands on the payoff cut where the song has one:
- `assets/topuria/story/topuria-holloway-never-been-knocked-out.json`: UFC 308, Gangsta's Paradise, landscape
- `assets/isle-of-man-tt/story/hickman-136mph-public-roads.json`: Hickman's 136.358 mph lap onboard, Midnight City, landscape
- `assets/starship/story/starship-catch-it-with-chopsticks.json`: SN10 flight then the Flight 5 catch, No Time for
  Caution (swell at 155.9 s on the cut to the catch), vertical with static crops

Picking shots: highlight packages hide dissolves and whip transitions that `scenes` and frame differencing miss.
Check every boundary by eye on 0.2 s frame strips and keep about 0.2 s inside each shot. Quick-cut compilations
(the Lamine Yamal best-of) have no usable long takes: their only long shots are tiny far-wide views.

## gth_editzz: presser bar -> highlights (Kevin Durant "Bar.", 1.1M views)

The user's reference (2026-11-29, https://www.tiktok.com/t/ZPNmqaMc6/, "another solid nba edit to use as inspo"):
gth_editzz, 39.7 s, 151K likes, posted 1080x1088 (ours fill 9:16). Copy in
`assets/references/nba/TikTok_7704813888721849613.mp4`. Song: "Shotta's" (Season 25), 136 bpm. Measured:

- **0-16.3 s: one presser exchange.** KD at the Rockets podium after the Celtics win, defending Jabari Smith Jr.
  The reporter's question and KD's answers play with their own sound. Dead air is trimmed: jump cuts on the same
  framing. Word captions build up word by word, low in the frame, italic, in curly quotes. The reporter's lines
  are yellow behind a "Reporter-" tag, KD's are white, and the bar ("Jabari isn't the 5th leading in...") is red.
- **The song is under it from frame 0** (bass under the voice). It drops out for the 3 s of the bar (13-16 s), then
  the **drop at 16.3 s** hits on the frame after the last word.
- **16.3-39.7 s: the player's plays from this season**, about 14 shots, each a whole move (1.5-3 s, 3-6 beats):
  crossovers, dunks, swishes, with close reaction shots between them (a laugh with a teammate on the drop, a
  jersey tug, a walk-off). Crisp broadcast colour, no flashes, shakes or text. A close-up is held at the end.

Why it works: a real exchange where the player wins the room, in under 15 s, and the highlights back it up.

Built as a story spec with style `presser_bar`. Story shots from one presser clip (one talking clip, so the
reporter and the player both count as it) carry `caption_color` and `caption_prefix` per shot: the reporter
`"Reporter-"` + yellow, the player white, the bar red. Pick a song whose quiet opening sits under the voice and
whose drop follows a riser; `lead_fill` loops the opening bars when the presser runs longer than it.
- `assets/sga/story/sga-false-stat-dont-trust-ai.json`: SGA corrects a reporter's AI-sourced stat ("That's a false
  stat... Game 4 against Indiana, I didn't have an assist the whole game" / "Don't trust AI." / "Yeah, don't do
  it."), Thunder postgame Nov 13 2026, then his 2026-27 plays on BAND4BAND (Central Cee ft. Lil Baby, drop 13.84 s).

Picking plays: wide broadcast angles crop to tiny players in 9:16. Use the replay and close angles: sideline iso
crossovers, the low angle from behind, baseline and stanchion cameras, close reactions. The NBA's own season "top
handles" package is mostly such angles.

## p4pulya: one animated work, cut on every beat (Summit of the Gods, 6.1M views)

The user's reference (2026-11-29, https://www.tiktok.com/t/ZPNmgFCa4/, "another great edit to learn from the whole
acc does very well"): p4pulya's Summit of the Gods edit. The whole account (13 copies in
`assets/references/p4pulya/`, top edits 19.3M Sekiro, 7.6M Fujimoto, 6.1M this one, 3.4M Black Clover) runs one
formula:

- **12-16 s, true 16:9, ONE beautifully animated work**: an anime film, a game cinematic or trailer. Never mixed.
- **One slow heavy sound**: phonk or slowed hardstyle at 86-97 bpm (NOCTYX by PHYNXR on three of the top four, from
  the song's first second; Cool For The Summer (hardstyle slowed), Misery., matrix, addiction (slowed), Situation).
- **A cut on every beat** (about 0.62 s at 96 bpm), **two beats of black on the song's gap**, sub-beat flicker
  bursts (four quarter-beat shots), a held close-up at the end. No flashes, zooms, shakes, grade or text.
- **The quote variant** (this edit): the line's first words stutter over three or four quick close-ups, each with
  those words in red serif caps over the picture ("YOU DEATH"). Then the whole line plays on black, ONE word at a
  time, in big white Times caps (a 9-letter word fills about 60% of the frame width, ~150-190 px at 1080p), with the
  stuttered words red again. Then the drop hits a montage of 0.13-0.4 s shots.

Why it works: the animation is the star. Every beat shows a new frame worth pausing on, and the black breath makes
the drop land.

Built as story specs with style `sakuga_cut` (no hits, no grade, Tinos caps, red emphasis), `canvas: "landscape"`,
montage `beats` 1 / 0.5 / 0.25 and an `@black` montage shot on the gap. Trailers with a channel bug inside the
picture (Netflix) take `x` so the bug falls outside the 16:9 window of the 2.39:1 picture.
- The one-word card: `captions` with `max_words: 1` (one word on screen at a time instead of groups of up to 3),
  `font_family` Tinos, `weight` 400, `size` 190 (150 fills only ~40% of the width with a 9-letter word; the reference ~60%), `y` 0.5, `shadow` "none", `case` "upper", `emph_color` #c1121f,
  and the black card shots take `picture: "black"`, `audio`, `voice_only`, `fit_words`, `emphasis` words.
- The stutter words: a story label with `kind: "accent"` takes the captions' font, case and shadow in the
  `emph_color` (red), at `label_size` (150). The stuttered sound is a `voiceover` cue of the word repeated.
- Red words follow the caption emphasis rule: the words the line turns on (both sides of a contrast).
- `assets/spider-verse/story/spider-verse-do-my-own-thing-black-card.json`: the quote variant. "Every-" twice
  (voiceover cues) over three 0.42 s close-ups (Gwen, Miles upside down, Miles's eyes), each with a red EVERYONE.
  Then "Everyone keeps telling me how my story is supposed to go" and "Nah, I'm gonna do my own thing" on black,
  one word at a time (everyone / own thing red). RockWave (EsDeeKid) drop at 26.86 s on the cut, 143 bpm, then
  16 one-, half- and three-beat shots of the Across the Spider-Verse trailer.
- `assets/wukong/story/wukong-noctyx-every-beat.json`: Black Myth: Wukong trailers on NOCTYX (the account's own
  sound), the CG close-up then a cut on every beat from 1.09 s, black on the 3.25-3.5 s gap.
- `assets/arcane/story/arcane-venom-every-beat.json`: Arcane season 2 trailer on Venom (Little Simz): three two-beat
  close-ups, black on the dip before the bass (37.78 s), then one- and two-beat cuts.

Picking shots: trailers hide dissolves inside fast cuts, and the montage's shot-snapping misses many cuts in
stylised animation (flashes, glitch frames, painted dissolves): a "one" shot can hold two or three. Pick from 1 fps
contact sheets, then check each planned in-point on a 10-15 fps strip of its own beats (`ffmpeg -ss T -t 0.6 -vf
fps=10,tile=6x1`) before the one render. A half-beat shot at 140 bpm is only 0.21 s: it must start well inside
its camera shot. Avoid title cards, release-date cards and corner bugs. `song.drop` must sit within 0.08 s of
a beat the engine measures (`edit-engine analyze-audio`), so take the drop from that grid, not from by-ear times.

## inbox-1129: one claim, text in the picture, the grade turns (four refs, 2026-11-29)

The user's four references (copies in `assets/references/inbox-1129/`, "this is the best" = bnx.sfx):

| ref | subject | claim | sound | frame |
|---|---|---|---|---|
| bnx.sfx | Demon Slayer (Tanjiro) | "the mark has appeared" | NOSTYLIST (Destroy Lonely), 161 bpm, stop-start gaps | 16:9 |
| 4.vfxxx | Kirishima (MHA) | "unbreakable" | Sage (mxsty), phonk 108 bpm, loud from bar 1 under the voice | 16:9 |
| dodobowe | Gojo (JJK) | "the strongest" | Flashing Lights, silence until the beat at 15.5 s | square |
| gucciprodz_ | Quincy Hall, Paris 400 m | "who wants it more" | quiet for the whole race, drop on the finish line | 9:16 |

What they share:

- **One subject, one claim, the drop pays it off.** Every shot serves it.
- **Three text tiers** (the user's "franz captions", `captiondesign.py`): the spoken line as small centred caps one
  word at a time; one punch word filling 60-90% of the frame height, coloured by the shot, sometimes strobed on the
  beat (word frame, picture frame); and the Gojo title list, one epithet every 0.4 s in a tall serif, then the name
  fills the frame. Function words never go giant.
- **Poster layouts**: a name card ("TANJIRO KAMADO" in a box with HUD marks), a freeze of ~1.5 s mid-montage.
- **The grade tells the story**: colour to black and white the moment the race is won (Quincy), the last 4 s in
  black and white (Demon Slayer), all monochrome (Gojo), crushed to silhouettes (Kirishima).
- **Flash frames as punctuation** (~30 in 38 s, ~14 in Kirishima's second half). Median shot 0.65-0.8 s.
- **Endings**: a slow black-and-white close-up, then the creator's tag. Ours is off for now (no-tag-watermark rule, 2026-11-30): story drops an `end_text` starting with "@" (`story.TAGS_OFF`), so end on the last shot, a title or the subject's name.

Built with these story-spec pieces (added for this batch):

- Shot `saturate` / `contrast` / `brightness`: a per-clip grade on top of the style's (Remotion multiplies them).
  A style with saturation 0 can't be coloured back per shot, so a black-and-white payoff uses a colour style and
  `saturate: 0` on the shots that turn.
- Label `style`: any `TextOverlay` field over the label kind's look. Big words need `"preset": "franz"`, the only
  preset that reads `fill` (the word's height as a share of the frame; it fits `width` first, then stretches
  vertically up to 5x), `strobe` and `blend` ("difference" lets the picture show through a giant word).
- A title list: an `@black` story shot with one label per epithet (0.42 s each, franz Tinos, upper, fill 0.14).
- A real-time race: the race in long story shots with `audio: false`, and ONE `voiceover` cue of the broadcast
  commentary from the first story frame, so the call runs on across the angle changes. Sync the angles by the race
  clock on each feed; the drop is the finish frame (the first montage shot).

Styles: `silhouette_red` (contrast 1.5, saturation 0.42, dark red tint: Kirishima), `mono_poster` (saturation 0,
invert flashes: Gojo), `finish_line` (long_take with a stronger flash: Quincy).

The four edits (`assets/<project>/story/`):
- `ichigo/ichigo-substitute-soul-reaper-capo.json`: "Who are you anyway?" / "Ichigo Kurosaki. Substitute Soul
  Reaper." (VIZ), Capo (NLE Choppa) drop on the cut, a manga name-card freeze, the last shots black and white.
- `luffy-gear5/luffy-gear5-warrior-of-liberation-drums.json`: the Gojo title list on black (Straw Hat, Fifth Emperor,
  Warrior of Liberation, Sun God Nika, Joy Boy), "Is that really Straw Hat? Luffy!" in black and white, a giant
  LUFFY, then colour on the Drums of Liberation drop (16:9; Crunchyroll's TOEI bug cropped out at zoom 1.25).
- `cole-hocker/cole-hocker-who-dat-boy-paris-1500.json`: the Quincy format on the Paris 1500 m, "everyone came for
  kerr vs ingebrigtsen", the last 200 m in real time with the Olympic commentary, Who Dat Boy's drop on the line,
  then a black-and-white recap.
- `kaneki/kaneki-what-is-1000-minus-7-unravel.json`: the Kirishima format on Kaneki vs Jason (Blu-ray English dub), Unravel phonk loud from bar 1; "What's 1000 minus 7?" plays over black (the Blu-ray puts the credits on it) and the two number words fuse into one punch card (fix_words + skip_words, hand-set span).

Lessons from building them: franz punches single words, so a phrase ("Straw Hat", "1000-7") becomes one card with
`fix_words {"Straw": "Straw Hat?"}` + `skip_words ["hat"]`. Do that on a shot with hand-set start/end only: with
`fit_words` on, skipped words also leave the fitted audio span (Luffy's line was cut to "Is that really Straw").
Whisper spells names its own way per run ("Luffy!" came back as "Loopy!"), so read captions.txt after every plan and
skip both spellings. Montage in-points: the snap only searches a few seconds around the pick, so check flickering or
1-frame shots on a 10-15 fps strip; and with `song.end "phrase"` the montage beats must add up to the song's line or
the last shot is stretched or cut to fit. A crop contact sheet still pays before the one render: on the Hocker spec the
tracker framed the finish-desk official, a steward and the Norway fans instead of Hocker, and NBC's side angle showed its
"Final Lap" bar (hand windows + `crop_bottom` fixed them). Ichigo's render (before the fix) runs 4 frames of the pink name
card at the end of its intro: the source cuts to it through one blended frame, which `source_cuts` did not see, so the
last word's settle ran past the cut. It now finds such cuts (12 more on the Luffy / Kaneki / Olympic sources, all real).

## homa_dsp: real struggle -> pencil sketch -> designed cards (15M / 13M / 13M views)

The user, 2026-12-01: "another great account learned heavily from here". 209K followers, 34M likes, ~11 posts a
week, 17% of recent posts over 1M (median 26K). Every top post is the same ~20 s template with a new hook clip;
copies of the top 14 are in `assets/references/homa_dsp/`.

- 0-9 s, the hook: ONE real, already-viral clip of someone (or something) struggling and not stopping: a delivery
  rider in a downpour, a hamster climbing again and again, a penguin crossing a breaking ice sheet, a girl through
  chemotherapy to recovery, a student taking the stairs while the class rides the escalator. Natural sound low, the
  song (slowed hardtekk / slowed phonk; "Undress Rehearsal (Hardtekk - Slowed)" on one) quiet under it. A full red
  frame on the first beat, then a red tint that falls off. Heavy vignette, slightly crushed and desaturated.
- ~8-9 s, the bridge: the hook's subject redrawn in pencil as Sisyphus with the boulder (the rider and his
  yellow bag pushing a scribbled ball uphill). It appears as a small white card over the clip, holds, then grows to
  fill the frame; a red flash frame, then the drop.
- 9-20 s, the cards, one per beat or two, on black (sometimes paper), each settling in out of blur and leaving
  with a zoom-through: a dictionary definition in a light serif ("Winner. /wɪnər/ noun someone who does not make
  excuses", first frames on red), iOS toggles (Motivation off, Discipline on, green), a decision tree drawing in
  ("If you -> Try / Don't try -> Win / Lose", the camera pushing into "Win"), a highlighter swiping over book text
  on paper ("If you are tired, then do it tired"), a struck line and its answer ("I FAILED AGAIN." -> "I WILL TRY
  AGAIN."), a stack fading down ("Try Again. & Again & Again..."), a chat bubble and a bold reply, a map pin
  ("YOUR POTENTIAL") far outside a "COMFORT ZONE" circle, heavy stacked sans ("remember / why / you / started."),
  serif one-liners ("Born to Win."), statues, Vagabond panels, "you vs you" chess in a mirror. 1-2 short returns to
  the hook footage between cards. Ends on their logo (we end on the last card: no watermark rule).

What they do differently: the hook is borrowed proof (no talking head, nothing to explain), the sketch makes the
clip a symbol, and the cards are clean motion graphics, not stock photos with captions. Caption + hashtags are
always a one-word title ("Obsession.", "Peak.", "Father").

Engine: story spec + style `motivation_cards`, designed cards (`Shot.cards`, `edl.Card`,
`remotion/src/Cards.tsx`): `flash` (the red frame), `sketch` (pencil still of a hook frame, `sketch.py`, pops in),
`definition`, `toggle`, `branch`, `highlight`, `strike`, `stack`, `chat`, `pin`, `statement`. A card beat is a
montage shot `{"src": "@black", "start": 0, "beats": 3, "cards": [{...}]}`; a card over a shot uses `at` / `dur`.
Card knobs: `bg` (black, paper, red, none = over the picture), `enter` (blur, pop, fade), `exit` (zoom, blur,
fade, none), `params` (toggle `from`/`to` bit strings, branch `win`, sketch `s0`/`grow`/`w`, definition
`flash_frames`, statement `face` serif|heavy|sans and `reveal`). Two-person static shots: `"keep_x": true` stops
the face re-centre from moving the window onto one of them. Check `tools/cropsheet.py <plan.json>` before the render.
First one: `assets/redmond/story/redmond-father-finish-what-you-started.json` (Derek Redmond, Barcelona 1992).

## isaac3or: meme pills and re-reads (4.2M / 2.1M / 2.0M views)

The user, 2026-12-01: "pretty good account". 115K followers, 1:1 square posts (we keep 9:16: full screen rule),
spiky (median 1.6K, a few 1-4M). Copies of the top 16 in `assets/references/isaac3or/`. The working devices:

- Real -> anime twin (4.2M, the top): Kaoru Mitoma crying after Japan's 2022 World Cup exit, captioned ("I just
  have to wait for next world cup... to win... I really wanted to win"), ~11 s, then a hard cut on the drop into
  ~8 s of Blue Lock (the anime striker who wins). The real heartbreak answered by its anime version.
- Question -> "just X" pill (2.0M): a white serif quoted question over 3D-figure confusion stock ("How can I
  increase my IQ when its genetics?"), then the answer in red ("just take long walks") stays on screen over B&W
  archive photos of famous men walking, screenshot evidence (lists, brain scans) and moody B&W images; slow dark song.
- Re-read (375K, A Silent Voice): a sweet colour scene plays with its own dialogue, then the colour drains to crushed
  B&W, a "THE DARK TRIAD" triangle stamps in and a dark dictionary panel ("ma-nip-u-la-tor") sits over the montage.
- One meme caption over one clip (2.1M: Kratos on his throne, "How teachers feel after saying 'I'll wait' during a
  conversation"); one held, grainy panel under a villain monologue (972K, Omni-Man); a creator's own clip turned
  ironic (1.4M, Dax Flames "Man vs. Himself").
- Not copied: his looksmax / "genetic determinism" / hypergamy / "chud" posts (incel-coded, one tags Elliot Rodger).

Engine: the same story + cards path. Overlays for the re-read: `dictionary`, `symbol` (triangle stamp with side
labels), `evidence` (a source line and a finding with its key phrase marked; real studies only, never invented
numbers); per-shot `saturate: 0` / `contrast` / `brightness` turn the B&W; captions colour per shot.

## tempest3.xpp: a meme sound re-captioned (any subject; Sindarov, 127K views in 2 days)

The user, 2026-12-12: "a good example of a solid TikTok edit" ... "this isnt just chess this can work for a lot of
things". The audio is a reused meme sound, not the subject's voice: "What is your favorite thing to do in Minecraft?
Hmm, good question. Maybe kill little f*cking kids like you with my diamonds." (12.9 s, the bass drops at 6.45 s).
The editor re-captions it for the topic ("...to do in CHESS?? ... BEAT little f*cking kids like you IN THE WCC 3
TIMES??#!"), word by word in black caption boxes with the swapped and punch words in red, over the subject
(question: him thinking; "hm, good question": a look away; the flex: him at his best; "like you": the rival, turned
red and black one word at a time). On the bass, the receipts cut on the beat (the score, the win, whip cuts, red /
black flash frames), ending on a frame that loops. One joke, 13 s. The format is the sound: any topic with a winner
and a victim fits (a fighter and the man he knocked out, a player and the team he beat, a CEO and a rival company).

Engine: `python -m edit_engine.meme assets/X/story/NAME.json` (a story spec + a `"meme"` block; `meme.py`):

- `src/edit_engine/meme_sounds/<sound>.json`: the sound's template, measured once: its audio
  (`assets/memesounds/<sound>.wav`, sent to the mini with the shared assets), whisper word times, the parts
  (`question`, `think`, `flex`, `victim`: where each starts), the punch words, the censor map, the drop, the bpm
  (the montage grid is strict from the drop) and how many beats of receipts it holds (`payoff_beats`).
- `"meme": {"sound", "swap": {heard words: new words}, "parts": {part: [shots]}, "crush": {"montage:i": "red" |
  "mono"}}`. A swap's new words share the heard run's time in proportion to their length. The parts' shots fill
  the story to the drop (split evenly; a part with no shots extends the one before). `montage` is the usual list
  cut on the beats from the drop.
- Captions: one black box per phrase, words cut on as heard; a new box at a part change, a colour change or a
  sentence end; red = swapped words + the sound's punch words (or `"red": [...]`). No spoken captions.
- The crush: the `victim` part's shots go red and black deeper on each of its words (`meme.crush_frame`, a
  replace overlay on the planned proxy, cached in work/cache/meme_crush); `crush` adds full red / mono receipts.
- No reverse swell on the drop (the sound's own bass is the hit); the song is the sound (`song.asked`).
- A new sound: download it, whisper it (`transcribe.transcribe`), measure the drop on the bass, write its template.
- First edit: `assets/gervonta-davis/story/gervonta-davis-favorite-thing-meme-rolly.json` (Tank Davis, "KNOCK
  OUT little f*cking kids like you IN ROUND 6??#!", Rolly Romero crushed red).

## Three references from 2026-12-15 (t4ctix, div1echelon, amidtrd)

The user: "make some in this style" for each, then "From these 3, you can start making 10." References:
`assets/references/{t4ctix-g20-red,div1echelon-erased,amidtrd-shadow-diver}/`. Ours fill 9:16 with their own words, clips
and songs.

**Red ranking (t4ctix "G20").** A list told in crimson and black: giant condensed caps partly behind a cut-out
portrait that flips between silhouette and lit on the beat. `redrank.py`: portraits in `assets/X/portraits/` (free
licence, SOURCES.json), `redrank cutouts assets/X`, the list in `assets/X/rank/N.json`, `redrank spec` writes a normal
story spec of "rank" cards. Every figure carries its source on screen, checked on two pages. An arm or a neighbour left
in a cut-out goes with an outline in `erase.json` (a box leaves stumps).

**Erased (div1echelon).** ~13 s of one quiet scene in two or three held shots, then white, ~8 s of montage, ~1 s black.
- Captions: `"captions": {"font_family": "Tinos", "weight": 700, "case": "lower", "shadow": "none", "max_words": 5,
  "box": "#000000"}`. With `box` the plate holds only the words said so far, so it grows with the line.
- White-out on the last word: a card `{"kind": "flash", "color": "#ffffff", "params": {"rise": 10}}` at the shot's end;
  the first montage shot opens out of white (a flash card with `hold` 1).
- A line in another language: the English goes in labels with the caption look (`"preset": "caption", "phrase": true,
  "box": ...`), one label per step of the growing line ("why", "why didn't", ...), timed to the measured voice. Keep each
  label under 0.2 s a word (repeat it to hold longer): a longer one is split into single words.
- A reply over a source close-up that fills the crop with half a face: run the line as a `voiceover` and show a wide shot.

**Transformation (amidtrd).** ~11 s, nobody talks: one unbroken transformation (~3.5 s, white flashes in the first
0.6 s), one nearly still shot (~2.3 s), a title card in crimson brush lettering for one beat with the drop on it, then
15 half-beat shots jumping between colours with red as the thread, ending on an action shot.
- Style `sakuga_cut` (no zooms, flashes or grade). Flashes are cards; `fx: "punch"` on the title shot removes the
  default white flash. The title is an image card on "@black" (params `w` 1, `s0` 1, `s1` 1, `drift` 0), drawn inside the frame.
- Give every half-beat shot its own `x` and `"track": false`: the tracker has too few frames to settle. A subject that
  moves across a long shot (Eddie turning into Venom) needs a panned crop made first with ffmpeg (keep a `.source.json`).
- The reference's song: "You Could Be the One" by Snow Strippers, from about 79.9 s at original speed (Shazam match, not
  checked by chroma); `assets/music-library/music/you_could_be_the_one_snow_strippers.m4a`.
- An official clip's end card can follow its last shot by one frame: end the final shot 3+ frames before that cut.

## icreateyouconsume: "lean back", a strange little story that runs backwards (2026-12-15)

The user: "This is a very experimental edit that did well. Can you make some in this style?" Reference:
`assets/references/icreateyouconsume-lean-back/` (a skeleton unicorn turns villagers to bones, ~9.5 s, Young Thug
"Playin With It"). The shape: one strange little story in one world and one palette, about four states, each change
hidden in a full white-out on the beat (one every ~2 s), dead-still holds between the bursts, the picture acting out a
lyric, then the story played backwards as the last surprise. Ours end on their first frame, so they loop.
- Style `sakuga_cut`; every shot `"track": false, "keep_x": true, "keep_start": true, "close_ok": true` with a hand-set
  `x` and an `area` for pillarbox / thin bars. White-out = a `rise` flash card over a shot's last 0.3 s, the next shot
  opens out of white (a flash card with `hold` 1). `fx: "punch"` on the first montage shot removes the default flash.
- Reverse playback: story.py has none, so cut reversed extracts with ffmpeg (`-vf reverse`) and a `.source.json`.
- One palette: a black-and-white source gets a duotone made by ffmpeg `curves` before the plan (the Skeleton Dance:
  navy shadows, hot pink mids, bone highlights). An HDR (PQ) source needs a tone-map to SDR first: this ffmpeg has no
  zscale, so map PQ -> linear -> BT.709 in numpy (`snow-white/footage/hag_sdr.mp4`).
- Songs used (all from loved edits; Toxic is not trending, so it was left out): Alors on danse (drop 51.08, the hook),
  The Perfect Girl ("turn you upside down", drop 148.47), Cradles (Slowed) ("ink and bleach", drop 34.99, its low-band
  kick). Specs: `assets/{skeleton-dance,snow-white,coraline}/story/*.json`.
- The user's verdicts: Coraline loved ("no need for weird transitoin soound in middl rest fine"), the other two ok ("choose
  a cooler song", "Song doesn't fit"). So set `song.swell: false` (no reverse swell into the drop: with nobody talking it
  is a sound from nowhere), and pick a dark, stylish trending sound whose bass stops before a hard drop, not a sing-along.
  Rerendered 2026-12-21 with FUNK NANA (slowed) (drop 76.52, 103.45 bpm) and u want me by vowl. (drop 23.33, 125 bpm),
  both `grid: "strict"`, every story shot a whole number of beats long.
- Rebuilding a reversed extract from a URL: put `-t` before `-i`. After it, ffmpeg reverses the whole rest of the video first.

## kkodaa7: "lwk tuff", candid celebration dance in an HDR look (2026-12-20)

The user: "get on this trend. Should be very easy to make 10 of them right now. Just find good clips and use good
songs." Reference: https://www.tiktok.com/t/ZPFP3yDNC/ (kkodaa7, "lwk tuff #hdr #jewish #dance #tuff #edit", 14.2 s,
105K views and 21K likes in its first day: a 20% like rate, very high). Phone footage of a Hasidic wedding: one man
dancing alone in front of packed stands, hat in hand, then the men's circle dance on the hall floor, then a shaky
handheld shot inside the circle.
- **Shape:** no intro, no text, no talking. 5 shots cut at 2.8 / 4.6 / 7.8 / 10.6 s (about 2.8 s each, 5 beats at the
  sound's ~104 BPM), each one an uncut stretch of real dancing; the song runs from frame 0 to the end. The picture
  does the work: one standout dancer the crowd is watching, then the whole room moving.
- **Look ("#hdr"):** the TikTok "HDR" filter look: bright, punchy, saturated, lifted highlights, crisp. The source is
  plain SDR BT.709 phone video; the look is a grade. Ours: style `long_take` timing with a vivid grade (contrast
  ~1.15, saturate ~1.35, brightness ~1.05, a little sharpness), no flashes, shakes or punch-ins.
- **Sound:** "original sound - Play" (~104 BPM, a hard bouncy beat). Ours: a trending / loved song for a hype or
  dance edit (`musiccatalog suggest --type dance` or `--type hype`), loud from the start, the first cut on a downbeat.
- **Footage:** candid celebration dancing where one person (or a small group) is unreasonably good and the crowd
  reacts: Hasidic weddings (the hat dance, the mitzvah tantz, chair lifts), Simchat Torah in the street, yeshiva
  bochurim circles, and the same energy elsewhere (Greek / Pontic weddings, Cossack hopak, bhangra at a wedding,
  Irish set dancing at a pub, a grandmother taking over a dance floor). 2-4 sources a video, 4-6 shots, 12-16 s.
  Prefer vertical phone footage at its best resolution; keep it full 9:16 with the dancer whole (feet in frame where
  the source allows). Celebrate the dancers: no mocking captions or meme text about the people or their faith.
- One topic per edit (`hasidic-wedding-hat-dance-...`, `simchat-torah-street-...`), a different song each, never a
  song chosen for its title.

The first batch uses five shots per edit and ten different songs. The archival Cossack performance keeps its
original soft film texture. The other performances use the candid footage's own lighting and camera motion.

| Edit | Sound |
| --- | --- |
| Hasidic wedding hat toss | That's Not Me · Skepta |
| Hasidic table dance | JOGAR (slowed) · Honeywood |
| Bobov wedding mitzvah tantz | Praise The Lord (Da Shine) · A$AP Rocky feat. Skepta |
| Hasidic wedding circle dance | Gangnam Style · PSY |
| Bhangra wedding dance floor | Ladbroke Grove · AJ Tracey |
| Zeibekiko floor slap | AFTERPARTY FUNK · DJ Maldito |
| Sirtaki kick line | Feet Don't Fail Me Now · Joy Crookes |
| Irish wedding and pub dance | Right Before My Eyes 4x4 · Grant Nelson |
| Hopak jumps | BREGA DO SANS · Sekimane |
| Cossack dance, 1965 | SICKO MODE · Travis Scott |

## Find and fix flaws before the final render (every new edit, the user 2026-12-15)

"if you know flaws why doesnt maker just fix them". A maker never hands over an edit with a known, fixable flaw.

1. Before `--final`, run `--plan-only`, read its notes and look at the crop sheet (`tools/cropsheet.py PLAN OUT.jpg`,
   three frames per shot) from first shot to last.
2. Look for: the subject leaving the frame or the head touching the top edge; a face-only shot; the speaker's line
   playing over someone else's picture; a subtitle, watermark, scoreboard or channel mark; white, near-black, empty or
   blurred frames; the same take or pose twice; a shot running past the end of its source; a wrong caption word; a
   drop quieter than the moment before it ("drop lift" note, aim for +2 dB).
3. Fix each one in the spec, then plan again: move `start`, set `x` / `keep_x` / `keep_start`, crop a mark out with
   `area`, shorten to 1 beat, swap the shot, pick a stronger drop, or lower the intro with the story shot's `gain_db`.
   When the source cuts away from the speaker, make a clip with the line's audio over another shot of them (ffmpeg on
   the mini, into the project's `footage/`).
4. Render once. Check the finished video at the timestamps that had problems.
5. In the report, list only what the footage could not fix, and why. Never list a flaw that has a fix.

## Making one

A spec lives at `assets/<project>/story/<name>.json` (see `src/edit_engine/story.py` `StorySpec`). Shots are
picked by eye from contact sheets, with source spans in seconds:

- `story`: shots at their own length.
  - `audio` plays the source sound.
  - `voice_only` strips its music bed when the bed is audible.
  - `captions` adds word-timed captions (mlx-whisper).
  - `fit_words` tightens the span to the speech, and the word list goes into the plan notes. The cut sits in
    the quiet just before the first word and just after the last word's decay, measured on the audio
    (`soundbites.clean_span`); `lead` / `tail` hold extra seconds but never reach into a neighbouring word.
    Every talking shot gets the same check on its hand-set edges: a cut inside a word moves out of it.
  - ONE talking clip opens the edit (user rule 2026-11-29). Two talking shots from different sources with
    under 2 s of other footage between them are refused at plan time; put the second speaker after the drop
    (a montage shot with `audio` + `captions`, a `voiceover` over the montage, or the `outro`).
  - `labels` adds quote, label, stat or title text.
- `outro`: shots after the montage at their own length, with their own sound and captions over the song.
- `montage`: shots cut on the song's measured beats from `song.drop`. Each runs `beats` beats and is moved,
  or slowed down to 0.6x at most, so it never straddles a source cut.
- `narration`: lines of read-only story text (no voice), back to back from frame 0 in curly quotes
  (`narration_quotes`), white Anton at `narration_y`; for the text-over-music format.
- `voiceover`: sound laid on the timeline apart from the cuts (`path`, `at`, source `start`/`end`, `duck_db`,
  `voice_only`). It can be a narrator reading the narration, or a clip's own words that keep playing while the
  picture cuts away.
  - A narrator: `tools/kokoro_narration.py` reads a script with Kokoro (a local voice model kept in its own venv;
    setup in its docstring). It writes the wav and each line's measured start time, so line durations and shot
    lengths follow the voice. The worked example is `assets/isaiah-thomas/voice/` (`build_narrated_spec.py`):
    the narrator tells the story, then Isaiah's own postgame words run over his interview, Chyna's photo and
    his raised arm, then the drop.
- `canvas`: `vertical` (always, per the rule above). The per-shot `track: false` gives a static crop at `x`/`y`.

The song is placed so its drop lands on the first montage frame. Code owns every frame, so the same spec
always gives the same plan.

```bash
heavy .venv/bin/edit-engine story assets/X/story/name.json --plan-only   # notes: word timings, snaps
heavy .venv/bin/edit-engine story assets/X/story/name.json               # 0.5 preview -> output/unreviewed/
heavy .venv/bin/edit-engine story assets/X/story/name.json --final       # -> output/X/name.mp4
```

Facts in labels (scores, stats, "eliminated") must come from a source you can check, such as the official
highlight's description or the broadcast graphic. Never invent them.

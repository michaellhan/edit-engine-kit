# The user's music taste for edits

From the user rating songs by ear (2026-11-28), two rounds:
- `output/music-taste/review.html`: 62 songs we already had.
- `output/music-taste-2/review.html`: 29 new candidates fetched into `assets/music-taste/music/`.

Raw ratings are in each folder's `ratings.json`. `python -m edit_engine.musictaste profile [--out DIR]` writes the
joined list to `work/feedback/`. Pair the music type with the edit type first, then prefer the **love** list (see the rule below). Run another round with new candidates to keep refining this.

## The rule: pair the music type with the edit type

The user, 2026-11-28: "some sad cinematic could work also Hardtekk is fine just needs to be with the right type of
edit ... pair music type w edit type". The ratings below were heard **alone**, out of context. A "no" there mostly
means "nothing fits this on its own", not "never". So:

1. Decide the edit type first: rage, hype, aura, sad, nostalgic, epic, ironic, glamour, triumph, dance, speed or eerie
   (`python -m edit_engine.musiccatalog types`).
2. Pick music from the lanes that fit that type: `python -m edit_engine.musiccatalog suggest "<topic or brief>"`
   (or `--type sad`). It ranks by fit, then by the user's rating.
3. Inside the right lane, prefer what the user loved. A loved song in the wrong edit still fails (Gangnam Style
   doesn't go under a tribute), and a sad cinematic piece is right for a tribute.

Every song is tagged in `src/edit_engine/music_catalog.json` (lane, moods, energy, vocals, fits, the user's
rating and note). `create` shows the director each offered track's catalog line and this pairing guide. Tag new
songs there when you add them (`musiccatalog check` lists untagged ones) and run `musiccatalog refresh` after a
rating round.

### Round 3: songs judged inside their edit type

`python -m edit_engine.musictaste pairing` builds `output/music-pairing/review.html`. It has one section per edit type,
each with a muted 9:16 loop of an edit of that type, so the user hears each song next to the picture it would go under.
Each section has 5 songs:
- the catalog's 3 best fits;
- the best fit the user said no to (or never heard) alone;
- one wildcard from a lane the type doesn't pair with yet.

The user rates the **pairing** (fits / maybe / doesn't fit, plus a note). Ratings save to `ratings.json` there, keyed
`<type>/<stem>`. `musiccatalog refresh` copies them into each song's `pairs` / `pair_notes`. In `suggest` these
verdicts replace the songs-alone rating for that type (fits x1.3, maybe x0.85, no x0.2), and a "fits" adds the type
even when the song's tags missed it. The director's catalog line quotes them.

### Songs already used

`musiccatalog use STEM TOPIC` records that an edit uses a song (`used_by`). `suggest` marks those songs, and
`suggest --fresh` leaves them out, so every edit doesn't end up on the same EsDeeKid track. Taken on 2026-11-28:
- 4 Raws: Gojo; Euphoria: Lelouch; Mist: Asta; Phantom: Thorfinn
- Sprinter: Bond; Shutdown: Neville; Empire State Pt. 2: Wemby
- Close Eyes: Pain; Metamorphosis: Light; Memory Reboot: Palantir; Göransson: Oppenheimer

## Loved (23)

| Lane | Songs (file) |
|---|---|
| **UK rap / drill**, the strongest lane (9 of 10 heard were loved) | EsDeeKid "Mist" (`anime/mist_esdeekid_rico_ace`), "4 Raws", "LV Sandals", "Phantom", "Century"; Skepta "Shutdown" (`neville/skepta_shutdown`), Skepta & JME "That's Not Me"; Stormzy "Vossi Bop"; Central Cee "Doja" (Lumasi Flip) |
| **US rap with attitude** | Kendrick "Not Like Us" (`nba/`), "Euphoria", "tv off"; Maf Teeski "All White" (`nfl/`); Kanye "Runaway" (slowed, `nba/`), "Stronger" (the ZAC mashup with Dom Dolla's "Miracle Maker") |
| **Iconic pop with a hook**: swagger, sexy or playful | ABBA "Money Money Money" (`palantir/`), "Gimme! Gimme! Gimme!"; Psy "Gangnam Style" (`palantir/`); Britney "Toxic" (Bassbilanz rmx); Teriyaki Boyz "Tokyo Drift"; MGMT "Little Dark Age" (`napoleon/`, "needs a specific type of edit") |
| **Hardtekk**: only these two | "Bubblegum" (`alpoge/`, "very solid good edit music"), "Screamtekk" slowed (`ai/`) |

Round-2 files are in `assets/music-taste/music/<stem>` (e.g. `phantom_esdeekid_rico_ace.m4a`). Pass them with
`--music` after copying them into the project's `music/`.

## Lukewarm ("ok": only with an edit built around them)

- **Rasputin** ("would have to be fitting edit"), **Dragostea Din Tei**, **Sandstorm**, **Pump It Up**, **L'amour Toujours**.
- **JME "Man Don't Care"**, **Ken Carson "ss"** ("not good for an edit?").
- **Other hardtekk**: Lean On ("doesn't fit an edit maybe"), Dame Tu Cosita ("boring"), Kiat Jud Dai ("ehhh").
  Hardtekk is fine with the right edit (rage, speed, party), per the user.
- **Kordhell / Interworld / montagem phonk**, Sahara (used on the Vinland edit: "bit generic"), Close Eyes, Memory
  Reboot, Billie Jean ("nothingburger").

## Heard alone, these were a no (fine only with an edit that truly fits)

- **Slow or ambient**, the biggest complaint: "so slow wtf nothing works w this it's for an EDIT" (In the Air
  Tonight). Also Hans Zimmer "Time", super-slowed "dereal", "sdp interlude", "Burn This Shit Down".
- **Generic drift phonk / montagem funk**: "boring", "corny generic", "too phonky generic". Inferno, Passo Bem
  Solto, Killka, Why Not, Override, Dream Space, Pros Bandido.
- **Sad / cinematic**: vertigo, Achilles Come Down, Children, Wolf Totem, Odium, Ominous.
- **Rock / house / retro that doesn't hit**: Black Hole Sun, Thunderstruck, Sonne, Ferrari, Intoxicated, Starboy,
  Daddy Cool ("wouldn't fit"), MGMT "Kids" ("just so boring").
- **Rap without edit energy**: Kanye "Power" ("not good for edit"), Carti "Sky", Ya Dig, Meltdown (instrumental).
  Travis "FE!N" was a no, but only as an amapiano remix.
- **Wrong uploads**: the "Black Skinhead" and "Shut Up" we fetched were fan re-uploads ("wtf is this not the kanye
  song, I think the real song could work"). Both were deleted. The real Black Skinhead is worth trying if a clean
  copy turns up.

## What it adds up to

- **UK rap is the lane.** EsDeeKid went 5 for 5. Menacing, confident vocals over a hard beat.
- **Energy, attitude, personality.** A rapper with a voice, or a pop song with swagger everyone knows, beats an
  anonymous instrumental built "for edits". Every reject note says "slow", "boring", "generic", "corny" or
  "doesn't fit an edit".
- **Not slow for a hype or rage edit.** Slow, sad or cinematic music belongs to sad, tribute, nostalgic and
  epic edits; there it is right.
- **Remixes are fine** when they keep the song and add punch (Doja flip, Stronger mashup, Toxic rmx).
- **Fun classics split.** Swagger or sexy (ABBA, Toxic, Tokyo Drift, Gangnam) is loved. Disco-novelty
  (Daddy Cool, Rasputin) and indie (Kids) are not.
- The user doesn't know song names: offer songs by ear (the musictaste page), not by title.

## 2026-12-02: trending TikTok audios only, hard-no genres

The user, after rating ~60 new edits, most "wrong song": "your song selection is mostly atrocious stick to trending
tiktok audios ... some genres are hard nos". The cause: the old "title relates to the subject" clause produced
title-pun oldies and classic rock (Summer of '69 under Summer McIntosh, Born to Run under Kipchoge, Waka Waka under
Iniesta). Standing rule `trending-tiktok-audio-only` (src/edit_engine/user_rules.json) says what worked and what never
goes in. In code:

- **Hard no** (`musiccatalog.hard_no`): the catalog's `hard_no_lanes` (rock, retro_pop, novelty) and a `hard_no`
  reason on songs in other lanes (oldies, crooners, bossa / samba / son, national songs, film themes...). Never
  offered by `suggest`, refused by `musiccatalog use` and by story / mog / treatment (`story.check_song`) unless the
  spec's `song.scene` names the scene the song is actually heard in (the Joker stairs: Rock and Roll Part 2). Songs
  with a `scene` in the catalog are those exceptions. `musiccatalog hardno` lists them.
- **No title puns** (`musiccatalog.title_pun`): a song whose title shares a word with the topic is refused the same way.
- **TikTok tier** (`musiccatalog.tiktok_tier`): `trending` (2+ edit accounts post with it now, from
  `trending_sounds.json`: `TREND_MIN_ACCOUNTS`), `liked` (the user liked it inside an edit), `seen` (one edit account
  used it in 45 days: not a trend), `edit_audio` (phonk, funk, hardtekk, slowed rap, hyperpop: a lane guess).
- **No experimental picks** (the user, later on 2026-12-02: "make sure the songs are good for next batches just use
  what's trending on tiktok no need to be experimental there"): a new edit may only use `trending` or `liked`
  (`OK_TIERS`). `suggest` offers nothing else (`--any` shows the rest, for looking only); `song_guard` refuses the
  rest and any uncatalogued file in story / mog / treatment / songswap, and `create` leaves such tracks out. Only
  three things let one through: `song.scene` (heard in that scene), `song.asked` (the user's own words naming the
  song) or a render of that spec name already existing (a rerender keeps its song). The pool is small (~35 sounds
  clear the bar plus the liked ones): widen it by adding edit accounts to `trending_accounts.json` and rescanning,
  never by lowering the bar.
- **Verdicts inside edits** (`songverdict.py` -> `work/feedback/song_verdicts.json`): the user's site notes ("wrong
  song", "song fits") mapped to the song under each edit. A song rejected inside an edit ranks far lower
  (`REJECTED_WEIGHT` per rejection) and `describe` says WRONG SONG; refreshed when older than 6 h.

### Trending sounds: scan, fetch, tag

    python -m edit_engine.trending scan                 # 166 edit accounts' latest posts (public, yt-dlp), ~12 min
    python -m edit_engine.trending list [--niche nba]   # the ranking: accounts using it, videos, views, recency
    python -m edit_engine.trendlib fetch -n 110         # download the top sounds not in the catalog yet
    python -m edit_engine.trendlib tag                  # drops (loudness), one Gemini listen each, catalogue them

`trending_accounts.json` lists the accounts (13 niches). The 2026-12-02 scan: 2,195 videos, 73% "original sound"
(re-uploads, song unknown); slowed Brazilian montagem / phonk lead soccer, motorsport and fighting, US rap leads NBA
and NFL. Only ~40 named sounds are used by two or more accounts, so treat the ranking below that as a preference, not
proof. Re-scan every day or two (pulls are cached 12 h). Fetched files land in `assets/music-library/music/` with
`.src.txt`, `.info.json` and `.trend.json` (the sound's numbers); catalog notes start "trending TikTok sound #N".

### Swapping the song of a finished edit

    python -m edit_engine.songswap assets/P/story/SPEC.json STEM [--payoff T]

Copies the spec to `<name without the old song>-<new song>.json`, copies the song into the project, and re-times it:
a `drop` spec gets the new song's strongest drop; a long-take `start` spec keeps its payoff on a hit (T = the
payoff's timeline second, estimated from the old song when not given). The original spec and render are untouched.
The 2026-12-02 redos (`work/redo_songs/`: plan.json, driver.py, state.json, logs/) used it for every edit the user
marked "wrong song" (on the Queue tab) and for the best of the 175 unrated edits with hard-no songs, which were moved
off the New tab to `output/superseded/hard-no-song/` (README there lists each and how to restore it).

## Night 3 library (2026-11-29): unrated, picked from TikTok evidence

`assets/music-library/music/` holds 103 songs added for the batch-B edits: the songs under our reference TikToks
(docs/REFERENCES.md: the China edits, locoprezident43 storylines, the chess and switch-up references) and proven
edit staples (phonk and Brazilian funk montagems, slowed + reverb, UK and NY drill, hyperpop, anime openings,
trailer and orchestral builds, classics). None has been rated by ear yet. Each catalog note says why the song is
there (reference views, or what made it a staple), when the beat first hits (a quiet intro leaves room for a
talking clip), the biggest drop, the bpm and the upload it came from. Two new lanes: `hyperpop` and `anime_op`.
16 of them, the songs
identified under tonight's reference TikToks, were tagged without a Gemini listen (Google's monthly spending cap
was hit): their notes say "NOT HEARD" (tags guessed from genre and label credits) or "tagged from knowing the song".
Rate them in the next `musictaste build` round (the page picks up the folder), then `musiccatalog refresh`.

## Fetching

SoundCloud only: YouTube asks for a signed-in browser. Many official uploads (Kendrick, Travis, Kanye, Stormzy,
Central Cee) are DRM-locked there, so check that a re-upload is really the song (uploader and length), or the user
gets a fan version (`.src.txt` next to each file names the upload).

YouTube works too with `--cookies-from-browser chrome` (allowed). For the night 3 library a YouTube Music songs
search (`https://music.youtube.com/search?q=...#songs`) found the album audio on the artist's Topic channel, not
a music video with skits or a different length.

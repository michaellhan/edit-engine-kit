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

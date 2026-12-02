# Niche research report

Generated from `src/edit_engine/niches/data/niches.json` (2026-11-28T04:46:30Z). Every number below was fetched from TikTok's public pages by `niches.probe` (or measured from downloaded samples) and is re-fetched on every build; nothing is typed in. Scores and craft notes say what kind of evidence they rest on (see [NICHES.md](NICHES.md)).

**In the database**: 60 niches (49 verified, 11 partial, 0 hypothesis); 335 fetched videos from 184 creators; 98 repeatable small-account entries; 0 niches with measured craft; 28 niches with at least one footage source whose licence permits reuse.

## Key findings

- **Corporate / intellectual is the strongest category for us.** History-commander edits (Napoleon, ancient
  commanders), the defense-tech montage (Palantir, Anduril, SpaceX), Peter Thiel, chess (Fischer, Carlsen) and
  physics-genius edits combine verified small-account outperformance with footage we can legally use
  (public-domain paintings, DVIDS, NASA, Lichess) and a montage format the engine already makes.
- **Sports has the biggest reach and the worst footage.** Gervonta Davis, Verstappen, Hamilton and Lamine Yamal
  show the highest views per follower, but league and broadcast footage is rights-managed: fan accounts run on
  it, and we record it as `restricted` rather than pretending it is allowed. Alex Honnold is the only sports
  niche with a permitted source for part of the edit (NPS Yosemite B-roll); every other sports niche needs
  licensed clips or an accepted rights risk.
- **Ironic edits win on music, not footage.** Ottoman mehter, Byzantine chant, Hasidic dance-techno and
  Lezginka edits pair a folk or sacred sound with an aura grade. Reach is high but most small accounts post
  rarely, so repeatability is lower. Template niches (bird aura, "aura of letter") are easy to automate but
  crowded.
- **User-named examples:** Palantir/Karp, Magnus Carlsen, Max Verstappen and Hasidic wedding mashups are
  verified. Jane Street has little of its own and sits inside the hedge-fund/quant niche. Chinese megaprojects
  showed no small accounts and sits inside China megacities. Dune is the weakest niche in the database
  (partial evidence).

## Gaps

- Discovery used web search over tiktok.com (TikTok's own search needs a login) and hit the search budget, so
  this is a sample of each niche, not a census. A niche's numbers describe the videos we found.
- Views per follower uses today's follower count; an account that grew from a video looks less outperforming
  than it was.
- Competition, automation fit and footage are judged scores, not measurements.
- Concept seeds and engine styles are hypotheses until rendered and judged against the niche's references.
- Excluded on ethics grounds: Soviet / North Korean military choir and parade edits. Statecraft niches
  (Victor Gao) are kept but flagged as politically sensitive.


Columns: overall = weighted score; viral = verified reach and views per follower of small accounts; rep = repeatability of the best small accounts; comp = low competition (judged, 10 = open); foot = footage availability/permission (judged); auto = automation fit (judged); rep. acc = repeatable small accounts; median = median niche video views; vpf = median views per follower of small-account niche videos.

## Corporate / intellectual / futuristic

| # | niche | overall | viral | rep | comp | foot | auto | status | rep. acc | median | vpf |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | [Napoleon Bonaparte history aura](#napoleon_bonaparte_aura) | **7.5** | 8.0 | 8.0 | 4 | 7 | 8 | verified | 5 | 901K | 146.56x |
| 2 | [Ancient Rome & commanders (Caesar, Hannibal, Alexander)](#ancient_commanders_aura) | **7.3** | 7.2 | 8.0 | 5 | 7 | 8 | verified | 4 | 445K | 130.76x |
| 3 | [American defense-tech montage (Palantir, Anduril/Palmer Luckey, SpaceX)](#american_defense_tech_stack) | **7.1** | 6.9 | 4.4 | 8 | 9 | 9 | verified | 3 | 351K | 119.27x |
| 4 | [Peter Thiel aura / 'thielpill' edits](#peter_thiel) | **7.0** | 7.3 | 6.8 | 6 | 6 | 8 | verified | 3 | 442K | 139.88x |
| 5 | [Physics & math geniuses (Einstein, Tesla, Feynman, equations)](#physics_genius_edits) | **7.0** | 6.5 | 4.9 | 8 | 8 | 9 | verified | 1 | 437K | 64.11x |
| 6 | [Bobby Fischer aura edits (1 man vs the Soviet chess machine)](#bobby_fischer_aura) | **6.9** | 7.7 | 6.1 | 6 | 6 | 8 | verified | 2 | 816K | 118.18x |
| 7 | [Elon Musk / Tesla Roadster & 'real-life Iron Man' edits](#elon_tesla_roadster) | **6.9** | 7.2 | 7.1 | 4 | 8 | 7 | verified | 3 | 899K | 60.11x |
| 8 | [Chess aura (Magnus Carlsen, Hikaru, Kasparov; brilliant-move board renders)](#magnus_carlsen_gm_aura) | **6.9** | 7.3 | 6.4 | 6 | 6 | 8 | verified | 2 | 1.7M | 33.7x |
| 9 | [AI leaders & labs aura (Jensen Huang/Nvidia, Sam Altman/OpenAI, Anthropic)](#ai_labs_agi) | **6.9** | 6.2 | 8.5 | 7 | 4 | 8 | verified | 4 | 437K | 44.25x |
| 10 | [Alex Karp / Palantir CEO aura](#alex_karp_palantir) | **6.5** | 6.8 | 4.8 | 6 | 6 | 9 | verified | 3 | 196K | 246.03x |
| 11 | [Wall Street prestige firms (JP Morgan, Goldman, Blackstone, McKinsey)](#wall_street_banks) | **6.5** | 7.4 | 6.3 | 7 | 4 | 7 | verified | 1 | 1.5M | 44.78x |
| 12 | [Space launches aura (NASA Artemis, SpaceX Starship, Shuttle)](#nasa_artemis_space) | **6.3** | 4.2 | 4.4 | 6 | 10 | 9 | verified | 2 | 461K | 5.06x |
| 13 | [Empire & military history (Prussia, winged hussars, redcoats, nations)](#nation_empire_edits) | **6.1** | 4.5 | 5.7 | 7 | 7 | 8 | verified | 2 | 66K | 57.2x |
| 14 | [Quant / hedge fund aura (Jane Street, Citadel, Renaissance)](#hedge_fund_quant) | **6.0** | 6.0 | 5.5 | 8 | 4 | 7 | verified | 1 | 652K | 24.48x |
| 15 | [China statecraft speech edits (Victor Gao, Xi Jinping)](#victor_gao_china_statecraft) | **5.7** | 8.1 | 2.9 | 5 | 4 | 7 | verified | 1 | 2.1M | 66.09x |
| 16 | [China futurist megacities & megaprojects (Chongqing night, Shenzhen, bridges, high-speed rail)](#china_cyberpunk_megacity) | **5.3** | 5.5 | 3.1 | 5 | 4 | 9 | verified | 2 | 204K | 47.1x |
| 17 | [Lee Kuan Yew / Singapore founding aura](#lee_kuan_yew_singapore) | **5.2** | 4.8 | 3.3 | 7 | 4 | 8 | verified | 2 | 1.1M | 119.58x |
| 18 | [Corporate-dystopia TV (Severance, Succession: Mr Milchick, Logan Roy)](#corporate_dystopia_tv) | **4.9** | 4.8 | 4.8 | 5 | 4 | 6 | verified | 3 | 640K | 240.64x |
| 19 | [Blade Runner 2049 / cyberpunk 'literally me' edits](#blade_runner_2049_cyberpunk) | **4.4** | 3.8 | 3.2 | 5 | 4 | 7 | verified | 2 | 134K | 12.53x |
| 20 | [Dune / Paul Atreides edits](#dune_paul_atreides) | **3.7** | 3.7 | 1.5 | 2 | 4 | 7 | partial | 0 | 865K | 22.13x |

## Sports

| # | niche | overall | viral | rep | comp | foot | auto | status | rep. acc | median | vpf |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | [Gervonta 'Tank' Davis knockout edits](#gervonta_davis) | **6.5** | 8.2 | 7.1 | 5 | 4 | 6 | verified | 3 | 2.3M | 69.36x |
| 2 | [Alex Honnold / free solo climber edits](#alex_honnold_free_solo) | **6.4** | 8.1 | 2.8 | 8 | 6 | 8 | verified | 1 | 731K | 340.58x |
| 3 | [Lewis Hamilton GOAT / Ferrari-era edits](#lewis_hamilton) | **6.2** | 7.4 | 7.1 | 4 | 4 | 6 | verified | 2 | 912K | 72.33x |
| 4 | [Max Verstappen aura edits](#max_verstappen) | **6.1** | 7.5 | 7.1 | 3 | 4 | 6 | verified | 3 | 1.1M | 67.66x |
| 5 | [Oleksandr Usyk heavyweight edits](#oleksandr_usyk) | **5.9** | 5.3 | 7.7 | 6 | 4 | 6 | verified | 1 | 3.5M | 79.73x |
| 6 | [Isle of Man TT 'deadliest race' edits](#isle_of_man_tt) | **5.9** | 7.0 | 3.6 | 7 | 4 | 8 | partial | 0 | 1.6M | 27.41x |
| 7 | [Ilia Topuria 'El Matador' edits](#ilia_topuria) | **5.9** | 5.5 | 7.3 | 6 | 4 | 6 | verified | 2 | 478K | 20.03x |
| 8 | [Lamine Yamal / new Barcelona edits](#lamine_yamal_barcelona) | **5.8** | 9.9 | 3.4 | 2 | 4 | 6 | verified | 1 | 4.7M | 455.88x |
| 9 | [New York Knicks 2026 title era (Brunson, OG Anunoby, MSG)](#new_york_knicks_title_era) | **5.5** | 5.1 | 6.8 | 5 | 4 | 6 | verified | 2 | 590K | 10.11x |
| 10 | [Coach rivalry nostalgia (Mourinho, Klopp, Guardiola)](#champions_league_coach_rivalries) | **5.4** | 5.0 | 4.7 | 7 | 4 | 7 | verified | 2 | 529K | 10.91x |
| 11 | [NBA GOAT legacy (LeBron, Michael Jordan, Kobe)](#lebron_james_legacy) | **5.4** | 7.7 | 3.1 | 3 | 4 | 7 | verified | 1 | 1.4M | 68.27x |
| 12 | [Classic rally / Group B legends (Colin McRae, Michèle Mouton)](#classic_rally_legends) | **5.3** | 6.6 | 2.1 | 6 | 4 | 8 | verified | 1 | 1.1M | 27.21x |
| 13 | [Kimi Antonelli rise edits (2026 champion per captions)](#kimi_antonelli) | **5.3** | 5.9 | 4.1 | 7 | 4 | 6 | partial | 1 | 669K | 22.55x |
| 14 | [Victor Wembanyama 'alien' aura edits (Spurs)](#victor_wembanyama_alien) | **5.3** | 4.6 | 6.8 | 4 | 4 | 6 | verified | 3 | 262K | 14.63x |
| 15 | [Patrick Mahomes / Kansas City Chiefs edits](#patrick_mahomes_chiefs) | **5.3** | 5.8 | 4.9 | 5 | 4 | 6 | verified | 1 | 144K | 96.3x |
| 16 | [Neymar skills / 'style' edits (After Effects, funk slowed)](#neymar_skills_aep) | **5.1** | 6.6 | 4.4 | 3 | 5 | 5 | verified | 1 | 2.0M | 14.68x |
| 17 | [Detroit Lions fan edits (Dan Campbell era)](#detroit_lions) | **5.1** | 6.1 | 3.5 | 6 | 4 | 6 | verified | 2 | 810K | 21.56x |
| 18 | [Charles Leclerc fan edits (Ferrari heartthrob)](#charles_leclerc) | **5.1** | 5.9 | 5.7 | 3 | 4 | 5 | verified | 1 | 4.3M | 296.56x |
| 19 | [NHL young stars: Macklin Celebrini, Connor Bedard, Team Canada juniors](#nhl_young_stars_celebrini_bedard) | **4.8** | 4.6 | 3.5 | 7 | 4 | 6 | verified | 2 | 144K | 27.49x |
| 20 | [Anthony Edwards ('Ant-Man') edits](#anthony_edwards_ant) | **4.6** | 3.7 | 4.8 | 5 | 4 | 6 | verified | 1 | 173K | 8.39x |

## Unexpected / ironic

| # | niche | overall | viral | rep | comp | foot | auto | status | rep. acc | median | vpf |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | [Ottoman / Mehmed II aura on the mehter march](#ottoman_mehter_edits) | **6.3** | 7.9 | 4.9 | 4 | 6 | 7 | verified | 2 | 576K | 213.96x |
| 2 | [Byzantine Empire / Fall of Constantinople edits with Byzantine chant](#byzantine_constantinople_chant) | **6.2** | 8.0 | 3.2 | 7 | 6 | 7 | verified | 1 | 676K | 195.04x |
| 3 | ['Tuffest bird' seagull / razorbill / pigeon aura edits](#bird_aura_tuff_edits) | **6.0** | 6.0 | 5.8 | 4 | 5 | 8 | verified | 1 | 7.3M | 1594.04x |
| 4 | [Hasidic wedding dance x techno / hardstyle mashups](#hasidic_jewish_dance_techno) | **6.0** | 8.9 | 3.5 | 7 | 6 | 4 | verified | 2 | 2.9M | 112.3x |
| 5 | [Railfan train edits (Czech/Polish locomotives, Japanese trains, metros)](#railfan_train_edits) | **5.9** | 5.2 | 3.4 | 7 | 8 | 8 | verified | 2 | 98K | 76.68x |
| 6 | [Lezginka (Chechen / Dagestani / Caucasus) dance clips and folk-trap remixes](#lezginka_caucasus_dance) | **5.8** | 6.5 | 6.3 | 6 | 6 | 4 | verified | 2 | 675K | 40.75x |
| 7 | [Italian brainrot / meme-character funk & aura edits (Tung Tung Sahur, Tralalero, Yara Yara)](#italian_brainrot_meme_funk) | **5.8** | 8.2 | 5.0 | 2 | 3 | 7 | verified | 1 | 929K | 171.62x |
| 8 | [Mongolian throat singing (khoomei, 'Praise of Chinggis Khaan') and its remixes / memes](#mongolian_throat_singing) | **5.6** | 4.8 | 5.5 | 7 | 6 | 6 | partial | 1 | 4.2M | -x |
| 9 | ['The Aura of Letter X' template (characters sharing an initial)](#aura_of_letter_template) | **5.0** | 5.5 | 4.4 | 4 | 4 | 6 | verified | 1 | 7.3M | 86.91x |
| 10 | [Pope Leo XIV aura edits](#pope_leo_xiv_edits) | **4.8** | 6.0 | 3.3 | 5 | 3 | 6 | verified | 1 | 8.8M | 1755.84x |
| 11 | [Chinese internet cats aura (Tole Tole, Uncle Bao) incl. ironic 'epic war' edits](#chinese_viral_cats_toletole_unclebao) | **4.7** | 4.4 | 4.9 | 5 | 3 | 6 | verified | 4 | 778K | 89.58x |
| 12 | [Tom cat 'Yara Yara' aura meme (Tom & Jerry template)](#tom_cat_yara_yara_aura) | **4.7** | 7.9 | 1.6 | 4 | 2 | 6 | partial | 0 | 611K | 189.63x |
| 13 | [Haka & Pacific war dances (All Blacks, Tonga sipi tau, Samoa siva tau)](#pacific_haka_war_dance_edits) | **4.6** | 5.2 | 3.3 | 6 | 4 | 5 | verified | 2 | 307K | 22.76x |
| 14 | ['Hardest ___ edit ever?' on absurd subjects (Shark Tank pitches)](#shark_tank_absurd_hardest_edit) | **4.4** | 5.3 | 1.5 | 8 | 4 | 5 | partial | 0 | 3.1M | 100.0x |
| 15 | [Dabke and zaffe (Levantine/Arab wedding drummers and line dance)](#dabke_zaffe_arab_wedding) | **4.2** | 6.0 | 0.0 | 7 | 6 | 4 | partial | 0 | 8.3M | 456.04x |
| 16 | [Ocean liner edits (SS United States, Britannic, Olympic class)](#ocean_liner_edits) | **4.2** | 2.0 | 1.6 | 7 | 6 | 8 | partial | 0 | 33K | 7.96x |
| 17 | [Monk chant x techno (Tibetan chordal chant, Gregorian chant)](#monk_chant_techno) | **4.1** | 2.0 | 0.5 | 8 | 8 | 7 | partial | 0 | 30K | 36.16x |
| 18 | [Christian / Orthodox 'Jesus edits' with chant and slowed phonk](#christian_orthodox_jesus_edits) | **4.0** | 3.2 | 1.2 | 3 | 7 | 7 | verified | 1 | 314K | 23.82x |
| 19 | [Ronald McDonald 'tuff' aura edits (RackaRacka Ronald)](#ronald_mcdonald_edits) | **4.0** | 4.5 | 1.0 | 8 | 4 | 5 | partial | 0 | 259K | 12.84x |
| 20 | [Farm machinery edits (John Deere / Fendt, Hungarian socialist-era 'TSZ' machines)](#farm_machinery_edits) | **3.4** | 1.9 | 1.7 | 6 | 1 | 8 | partial | 0 | 180K | 4.87x |

## Proposed accounts (hypothesis)

- **Techno-capital aura (Palantir, Thiel, defense tech, AI, space)** (`technocapital`): alex_karp_palantir, peter_thiel, american_defense_tech_stack, elon_tesla_roadster, ai_labs_agi, nasa_artemis_space. The strongest corporate cluster: many tiny accounts win on Karp/Thiel/defense-tech; DVIDS, NASA and SpaceX give permitted footage; the engine's palantir/ai styles already target it.
- **High finance prestige (banks, PE, quant)** (`high_finance`): wall_street_banks, hedge_fund_quant. econpill shows brand-new prestige-firm edits median >1M views; one account evidenced, so a test.
- **Geniuses & grandmasters (chess, physics)** (`grandmasters`): bobby_fischer_aura, magnus_carlsen_gm_aura, physics_genius_edits. Fischer/Magnus/physics edits: archive photos + CC0 chess renders = high automation and permitted footage.
- **Empire history aura (Napoleon, Rome, Prussia, Ottoman, Byzantium)** (`empire_history`): napoleon_bonaparte_aura, ancient_commanders_aura, nation_empire_edits, ottoman_mehter_edits, byzantine_constantinople_chant. The deepest bench of repeatable tiny accounts; public-domain paintings make it the safest footage story.
- **Statecraft & megacities (China, Singapore)** (`statecraft`): victor_gao_china_statecraft, china_cyberpunk_megacity, lee_kuan_yew_singapore. Statecraft speech edits are news-driven with very high views but politically sensitive; night-megacity and Singapore edits are the safer, evergreen side of the same audience.
- **F1 drivers** (`f1`): max_verstappen, lewis_hamilton, charles_leclerc, kimi_antonelli. Several small multi-driver accounts break out every GP; footage is FOM-restricted (claim risk).
- **Combat sports (Tank, Topuria, Usyk)** (`combat`): gervonta_davis, ilia_topuria, oleksandr_usyk. Knockout edits: dedicated tiny accounts with 15-20x medians.
- **Extreme & speed (Honnold, TT, rally)** (`extreme`): alex_honnold_free_solo, isle_of_man_tt, classic_rally_legends. Low competition; interchangeable footage suits automation; Yosemite B-roll is public domain.
- **NBA aura** (`hoops`): victor_wembanyama_alien, lebron_james_legacy, new_york_knicks_title_era, anthony_edwards_ant. Wemby/GOAT/Knicks: steady small-account hits; restricted footage.
- **Football (soccer) aura** (`football`): lamine_yamal_barcelona, neymar_skills_aep, champions_league_coach_rivalries. Biggest views but most crowded; coach rivalries are the open lane.
- **NFL & NHL** (`gridiron_ice`): detroit_lions, patrick_mahomes_chiefs, nhl_young_stars_celebrini_bedard. Lions/NHL: low competition, loyal fanbases.
- **Absurd aura (brainrot, birds, Shark Tank, Ronald)** (`absurd_aura`): italian_brainrot_meme_funk, shark_tank_absurd_hardest_edit, pope_leo_xiv_edits, ronald_mcdonald_edits, bird_aura_tuff_edits, aura_of_letter_template, chinese_viral_cats_toletole_unclebao, tom_cat_yara_yara_aura. Ironic one-off formats with huge ceilings; needs fast trend-timing.
- **Folk beats (lezginka, Hasidic, throat singing, chant)** (`folk_beats`): lezginka_caucasus_dance, hasidic_jewish_dance_techno, christian_orthodox_jesus_edits, mongolian_throat_singing, dabke_zaffe_arab_wedding, monk_chant_techno, pacific_haka_war_dance_edits. Cultural mashups: high views, low edit competition; ethics and dance-timing constraints.
- **Machines & liners (trains, ocean liners, farm machines)** (`machines`): railfan_train_edits, ocean_liner_edits, farm_machinery_edits. Loyal hobby audiences, self-shot or archival footage, low competition, lower ceiling.

## Caveats

- Follower counts are at fetch time, not at posting time: an account that grew from a hit shows a lower views/follower ratio for that hit than it had when posted.
- Discovery was via web search over tiktok.com plus profile snowballing (TikTok search needs a login), so niches with poor search-engine coverage are under-represented.
- Competition and automation-fit scores are judgments, not measurements.

## Niches in detail

## Corporate / intellectual / futuristic (detail)

<a id="napoleon_bonaparte_aura"></a>
### 1. Napoleon Bonaparte history aura

`napoleon_bonaparte_aura` · status **verified** · evidence strong · overall 7.45 (#1 of all) · style `genius` (alt `china_cinematic`, `techno_renaissance`) · account `empire_history`

Napoleon montages (paintings, Ridley Scott's 2023 film, Waterloo/Austerlitz battle scenes) with 'Long live the Emperor' and 'my enemies are many, my equals are none' lines. tapewormeater21 (6.9K followers) posts almost only Napoleon and has a 21.76 median views/follower over 30 videos; focsy.vfx (36K) reached 12.6M; jamaloncc (6.4K) 954.9K; prussianeditor (37.2K) multiple 1M+ Napoleon edits.

**Verified evidence** (13 videos, 9 from small accounts; newest 2026-10-31):
- [@literallynapoleon324](https://www.tiktok.com/@literallynapoleon324/video/7567850335960714526): 3.6M views on 8K followers (**446.37x**), 394K likes, 35K shares, posted 2025-11-01, 14 s, sound "original sound"
- [@focsy.vfx](https://www.tiktok.com/@focsy.vfx/video/7685023301860773136): 12.6M views on 36K followers (**350.0x**), 1.6M likes, 95K shares, posted 2026-09-13, 26 s, sound "original sound - 𝙛𝙤𝙘𝙨𝙮®"
- [@tapewormeater21](https://www.tiktok.com/@tapewormeater21/video/7636851799353298198): 1.6M views on 7K followers (**233.3x**), 234K likes, 13K shares, posted 2026-05-06, 28 s, sound "original sound - God first"
- [@xuanswens](https://www.tiktok.com/@xuanswens/video/7610722186575301908): 1.3M views on 6K followers (**208.37x**), 169K likes, 12K shares, posted 2026-02-25, 9 s, sound "original sound - 𝒿𝑜𝓈𝑒𝓅𝒽𝒾𝓃𝑒"

**Accounts** (latest videos, all topics):
- [@tapewormeater21](https://www.tiktok.com/@tapewormeater21) small_outperformer: 7K followers, median 149K views over 30 videos (21.76x), 63% over 100K, 0.9/week, 2026-03-20 to 2026-10-29
- [@focsy.vfx](https://www.tiktok.com/@focsy.vfx) small_outperformer: 36K followers, median 57K views over 30 videos (1.58x), 33% over 100K, 2.8/week, 2026-09-13 to 2026-11-27
- [@prussianeditor](https://www.tiktok.com/@prussianeditor) small_outperformer: 37K followers, median 136K views over 30 videos (3.67x), 53% over 100K, 0.3/week, 2024-12-07 to 2026-11-21
- [@jamaloncc](https://www.tiktok.com/@jamaloncc) one_hit: 6K followers, median 4K views over 30 videos (0.55x), 17% over 100K, 1.6/week, 2026-07-14 to 2026-11-23

**Sounds on the top videos** (verified): "original sound" (𝓓𝓪𝓻𝓴𝓸); "original sound - 𝙛𝙤𝙘𝙨𝙮®" (𝙛𝙤𝙘𝙨𝙮®); "original sound - God first" (God first); "original sound - 𝒿𝑜𝓈𝑒𝓅𝒽𝒾𝓃𝑒" (𝒿𝑜𝓈𝑒𝓅𝒽𝒾𝓃𝑒); "original sound" (ᴊ)

**Researcher notes**:
- *music* (observed): FUNK LOADING (yhorikedits), All The Stars - Kendrick Lamar/SZA (retroedits_777); tapewormeater21 credits remix makers ('sound:@katabatic.tunes')
- *hook* (observed): Quote-driven: 'Long Live The Emperor!', 'My enemies are many, my equals are none', 'youre gonna regret that in about 20 years'
- *footage* (observed): Mix of the 2023 Napoleon film, paintings ('has there ever been a bad napoleon painting?') and versus formats (Napoleon vs Alexander, x Mehmed)
- *grade* (observed): retroedits_777 credits a colour pack ('CC: Vintage CC'): warm vintage grade
- *structure* (observed): Captions follow a fixed '<subject> edit || <note> || #tags' pattern; many posts are labelled 'Filler edit', i.e. short, low-effort cuts still perform.

**Footage**: [Wikimedia Commons (public-domain paintings, PD-Art reproductions, CC BY/BY-SA/CC0 photos)](https://commons.wikimedia.org/wiki/Commons:Licensing) = **permitted**; Napoleon (2023, Ridley Scott; Apple/Sony) film clips = **restricted**; [Napoleon paintings (David, Gros, Delaroche etc.) on Commons](https://commons.wikimedia.org/wiki/Commons:Licensing) = **permitted**; 19th-century paintings of Napoleon (David, Delaroche, Gros etc.) = **unclear**; Feature films (Napoleon 2023, Waterloo 1970, War and Peace) = **restricted**; [OverSimplified animation](https://www.tiktok.com/@oversimplfed/video/7326029003985292550) = **restricted**

**Scores**: viral 8.0 (over the 10 videos from the last 12 months: median 901,050 views; small-account videos median 146.56x followers (n=9)); repeatability 8.0 (@literallynapoleon324 (8,065 followers, median 274,650 views, 69% over 100K of 16), @tapewormeater21 (6,858 followers, median 149,250 views, 63% over 100K of 30)); competition 4.0 (several active small accounts plus established movie-edit accounts); footage 7.0 (David/Gros/Delaroche paintings are public domain on Commons; films restricted); automation 8.0 (public-domain paintings as stills cards + film clips; montage-led)

**Risks**: Film clip claims · Saturation: many Napoleon edits · Film footage claims if using movie clips · Low political risk; Napoleon is not a live political figure in most markets · Teen-dominated audience: comments/parasocial 'I love him' framing; keep it affectionate

**Concept seeds** (hypothesis):
- Painting-only Napoleon: David's 'Crossing the Alps' push-in, drop on Austerlitz sun
- 'My enemies are many' quote card -> coalition flags grid -> Napoleon portrait slam
- Napoleon vs Alexander vs Caesar tier-list countdown
- Rise and fall in 25 s: Corsica -> Emperor -> Waterloo -> St Helena, tempo slows at the end

<a id="ancient_commanders_aura"></a>
### 2. Ancient Rome & commanders (Caesar, Hannibal, Alexander)

`ancient_commanders_aura` · status **verified** · evidence strong · overall 7.31 (#2 of all) · style `genius` (alt `techno_renaissance`) · account `empire_history`

Same template as Napoleon, applied to ancient commanders. jamaloncc (6.4K followers) got 2.8M on Hannibal and 1.8M on Alexander within a week of each other in Aug 2026; tapewormeater21 445.2K on Caesar ('et tu brute'); focsy.vfx 330.8K Napoleon vs Alexander and 277.6K Napoleon x Mehmed x Alexander; prussianeditor 104.7K Carthage.

**Verified evidence** (9 videos, 9 from small accounts; newest 2026-11-04):
- [@jamaloncc](https://www.tiktok.com/@jamaloncc/video/7676404108236131591): 2.8M views on 6K followers (**438.53x**), 338K likes, 14K shares, posted 2026-08-21, 41 s, sound "original sound"
- [@lander.ae](https://www.tiktok.com/@lander.ae/video/7601647366260690197): 224K views on 569 followers (**393.32x**), 12K likes, 288 shares, posted 2026-01-31, 40 s, sound "оригінальний аудіозапис – Lander"
- [@jamaloncc](https://www.tiktok.com/@jamaloncc/video/7675735740352941320): 1.8M views on 6K followers (**281.91x**), 237K likes, 15K shares, posted 2026-08-19, 51 s, sound "original sound"
- [@lander.ae](https://www.tiktok.com/@lander.ae/video/7606370478361677076): 92K views on 569 followers (**161.34x**), 9K likes, 323 shares, posted 2026-02-13, 23 s, sound "оригінальний аудіозапис – Lander"

**Accounts** (latest videos, all topics):
- [@jamaloncc](https://www.tiktok.com/@jamaloncc) one_hit: 6K followers, median 4K views over 30 videos (0.55x), 17% over 100K, 1.6/week, 2026-07-14 to 2026-11-23
- [@tapewormeater21](https://www.tiktok.com/@tapewormeater21) small_outperformer: 7K followers, median 149K views over 30 videos (21.76x), 63% over 100K, 0.9/week, 2026-03-20 to 2026-10-29
- [@prussianeditor](https://www.tiktok.com/@prussianeditor) small_outperformer: 37K followers, median 136K views over 30 videos (3.67x), 53% over 100K, 0.3/week, 2024-12-07 to 2026-11-21
- [@lander.ae](https://www.tiktok.com/@lander.ae) small_outperformer: 569 followers, median 34K views over 20 videos (59.23x), 5% over 100K, 0.6/week, 2026-01-13 to 2026-09-14

**Sounds on the top videos** (verified): "оригінальний аудіозапис – Lander" (Lander); "original sound" (ᴊ); "original sound" (𝓓𝓪𝓻𝓴𝓸); "original sound - God first" (God first); "original sound" (PʀᴜssɪᴀɴEᴅɪᴛᴏʀ⚜️)

**Researcher notes**:
- *footage* (observed): Hannibal edit credits 'Digimons' in caption (likely the source/series used); others use film/TV (e.g. Rome, Alexander 2004) - hypothesis for the latter
- *structure* (observed): Versus and lineup formats (King vs Emperor, Napoleon x Mehmed x Alexander) recur
- *footage* (observed): lander.ae cuts HBO Rome (2005) footage and labels the source in every caption ('|| Rome HBO ||').
- *music* (observed): Edits use the editor's own uploaded audio ('original audio - Lander' in Ukrainian), not trending sounds.
- *transitions* (hypothesis): Bio 'AE 2023' suggests After Effects work (velocity ramps, shakes) rather than CapCut templates.

**Footage**: [Wikimedia Commons (public-domain paintings, PD-Art reproductions, CC BY/BY-SA/CC0 photos)](https://commons.wikimedia.org/wiki/Commons:Licensing) = **permitted**; Films/series (Alexander 2004, Rome HBO, Netflix Roman Empire / Rise of Empires: Ottoman) = **restricted**; [Classical statues/coins/maps photographed on Commons](https://commons.wikimedia.org/wiki/Commons:Licensing) = **permitted**; HBO Rome (2005-2007) = **restricted**; Classical sculpture/painting photos (Wikimedia Commons) = **unclear**; [OverSimplified Punic Wars animation](https://www.tiktok.com/@oversimplfed/video/7326029003985292550) = **restricted**

**Scores**: viral 7.2 (over the 9 videos from the last 12 months: median 445,200 views; small-account videos median 130.76x followers (n=9)); repeatability 8.0 (@literallynapoleon324 (8,065 followers, median 274,650 views, 69% over 100K of 16), @tapewormeater21 (6,858 followers, median 149,250 views, 63% over 100K of 30)); competition 5.0 (fewer dedicated accounts than Napoleon; the same editors rotate subjects); footage 7.0 (classical statues/coins/paintings are public domain on Commons; HBO Rome restricted); automation 8.0 (statues, coins, maps and paintings as stills + series clips)

**Risks**: Mehmed/Ottoman and Alexander can draw nationalist comment fights (Greek/Turkish/Macedonian) · Film clip claims · HBO footage claims · Some 'Rome is civilization' / 'save Europe' history edits drift into nationalist politics; avoid that framing (seen in search: an 'I am European / Save Europe Act' history edit)

**Concept seeds** (hypothesis):
- Cannae map animation: double envelopment closing on the drop
- Hannibal crossing the Alps: elephants + snow, 'I will either find a way or make one'
- Caesar 'et tu, Brute' -> 23 stab flashes on hi-hats
- Marcus Aurelius Meditations quote over bust push-in (stoic slow-burn variant)

<a id="american_defense_tech_stack"></a>
### 3. American defense-tech montage (Palantir, Anduril/Palmer Luckey, SpaceX)

`american_defense_tech_stack` · status **verified** · evidence strong · overall 7.12 (#3 of all) · style `corporate_dystopia` (alt `palantir`) · account `technocapital`

Company-level edits stacking Palantir, Anduril and SpaceX (rockets, autonomous jets, drones) as one techno-patriotic montage. Tiny accounts (290-2.3K followers) got 199K-1.1M views. Hypothesis: works without a person's face - footage is spectacle (launches, Fury/Roadrunner tests) and the 'arsenal of democracy' framing.

**Verified evidence** (9 videos, 9 from small accounts; newest 2026-10-26):
- [@mercurytm](https://www.tiktok.com/@mercurytm/video/7701095341470354721): 836K views on 1K followers (**710.02x**), 103K likes, 10K shares, posted 2026-10-26, 22 s, sound "audio originale"
- [@583097_](https://www.tiktok.com/@583097_/video/7700289970879204630): 199K views on 290 followers (**686.21x**), 20K likes, 2K shares, posted 2026-10-24, 26 s, sound "original sound"
- [@aggi.cc](https://www.tiktok.com/@aggi.cc/video/7639624802000489750): 1.1M views on 2K followers (**592.67x**), 91K likes, 12K shares, posted 2026-05-14, 16 s, sound "original sound"
- [@casketbasket_](https://www.tiktok.com/@casketbasket_/video/7696280437487832333): 351K views on 2K followers (**150.11x**), 55K likes, 6K shares, posted 2026-10-13, 13 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@mercurytm](https://www.tiktok.com/@mercurytm) one_hit: 1K followers, median 2K views over 30 videos (1.36x), 10% over 100K, 0.5/week, 2025-10-16 to 2026-11-28
- [@aggi.cc](https://www.tiktok.com/@aggi.cc) small_outperformer: 2K followers, median 8K views over 30 videos (4.2x), 20% over 100K, 0.5/week, 2025-05-05 to 2026-06-16
- [@583097_](https://www.tiktok.com/@583097_) one_hit: 290 followers, median 374K views over 2 videos (1289.83x), 100% over 100K, 1.2/week, 2026-10-12 to 2026-10-24
- [@casketbasket_](https://www.tiktok.com/@casketbasket_) small_outperformer: 2K followers, median 11K views over 23 videos (4.75x), 26% over 100K, 0.8/week, 2026-05-03 to 2026-11-24

**Sounds on the top videos** (verified): "original sound" (Anduril Appreciator); "original sound" (casketbasket_); "audio originale" (mercury.DV); "original sound" (583097_); "original sound" (Aggi.cc)

**Researcher notes**:
- *footage* (observed): Captions name the stack explicitly ('SpaceX/Palantir/Anduril edit', 'Palantir/Anduril/BillyBounce')
- *music* (observed): Original sounds (creator mixes); mercurytm edits in DaVinci Resolve per bio
- *pacing* (observed): 13-26 s in reference set
- *hook* (observed): Persona hooks: 'Why does Palmer Luckey always wear Hawaiian shirts?', 'the Real-Life Tony Stark'.
- *footage* (observed): Interview clips (60 Minutes, podcasts) plus Anduril product footage (Fury, Roadrunner).

**Footage**: [DVIDS (US Department of War visual information)](https://www.dvidshub.net/about/copyright) = **permitted**; [NASA images and video](https://www.nasa.gov/nasa-brand-center/images-and-media/) = **permitted**; [SpaceX media on Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:Media_by_SpaceX) = **permitted**; [Broadcast/interview clips (60 Minutes Luckey interview)](https://www.tiktok.com/@60minutes/video/7505941527517023531) = **restricted**; Anduril official product videos = **restricted**; Anduril official product videos / press = **unclear**; DVIDS (US military footage of programs Anduril supplies) = **permitted**; [60 Minutes / CNBC / Bloomberg interviews](https://www.tiktok.com/@60minutes/video/7505941527517023531) = **restricted**

**Scores**: viral 6.9 (over the 9 videos from the last 12 months: median 351,100 views; small-account videos median 119.27x followers (n=9)); repeatability 4.4 (@casketbasket_ (2,339 followers, median 11,100 views, 26% over 100K of 23), @aggi.cc (1,856 followers, median 7,790 views, 20% over 100K of 30)); competition 8.0 (only one-off hits from multifandom editors; no dedicated account); footage 9.0 (DVIDS and NASA are public domain, SpaceX media on Commons is CC0: abundant); automation 9.0 (montage of interchangeable hardware/launch footage; public-domain DVIDS/NASA/SpaceX)

**Risks**: Militarism / weapons glorification - TikTok may limit reach of weapons content (hypothesis). · Marked defense footage: DVIDS asks to obscure distinctive markings for commercial use. · Political (Gaza/Ukraine contexts). · Weapons/war content: platform sensitivity, polarised comments · Broadcaster footage claims · Overlap with defense-tech montage niche already in DB

**Concept seeds** (hypothesis):
- Starship catch -> Anduril Fury takeoff -> Palantir map UI, each hit on a downbeat, title 'THE NEW ARSENAL'
- Luckey 'world gun store' line -> drop on drone swarm montage (DVIDS)
- Tolkien naming angle: Palantir / Anduril / Mithril names as LOTR-style title cards over defense footage
- 'world police -> world gun store' Luckey quote -> Fury drone flight on the drop

<a id="peter_thiel"></a>
### 4. Peter Thiel aura / 'thielpill' edits

`peter_thiel` · status **verified** · evidence strong · overall 6.99 (#4 of all) · style `palantir` (alt `techno_renaissance`) · account `technocapital`

Admiring-to-ironic Thiel edits (stare, interview pauses, 'antichrist' lectures, PayPal mafia). Three tiny accounts (624-3.7K followers) post mostly Thiel and get median 10K-92K views, tops 390K-710K. Hypothesis: Thiel's antichrist lecture tour and political profile keep him in the feed; edits work as both stan and irony content.

**Verified evidence** (8 videos, 8 from small accounts; newest 2026-10-17):
- [@thieldihrider](https://www.tiktok.com/@thieldihrider/video/7692865509137665313): 392K views on 624 followers (**628.21x**), 41K likes, 7K shares, posted 2026-10-04, 54 s, sound "original sound - thieldihrider"
- [@thieldihrider](https://www.tiktok.com/@thieldihrider/video/7688003667873516833): 174K views on 624 followers (**279.33x**), 12K likes, 685 shares, posted 2026-09-21, 22 s, sound "original sound - thieldihrider"
- [@paypalthiel](https://www.tiktok.com/@paypalthiel/video/7690098713955421454): 709K views on 4K followers (**192.17x**), 55K likes, 4K shares, posted 2026-09-27, 11 s, sound "song in bio"
- [@xpalantir](https://www.tiktok.com/@xpalantir/video/7697724281186159880): 452K views on 3K followers (**153.88x**), 58K likes, 4K shares, posted 2026-10-17, 17 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@paypalthiel](https://www.tiktok.com/@paypalthiel) small_outperformer: 4K followers, median 92K views over 30 videos (24.87x), 43% over 100K, 2.7/week, 2026-08-10 to 2026-10-29
- [@thieldihrider](https://www.tiktok.com/@thieldihrider) small_outperformer: 624 followers, median 10K views over 15 videos (16.03x), 13% over 100K, 1.5/week, 2026-09-15 to 2026-11-26
- [@xpalantir](https://www.tiktok.com/@xpalantir) small_outperformer: 3K followers, median 70K views over 25 videos (23.77x), 36% over 100K, 0.6/week, 2026-02-06 to 2026-11-26
- [@gaylrd.ae](https://www.tiktok.com/@gaylrd.ae) one_hit: 14K followers, median 8K views over 30 videos (0.63x), 10% over 100K, 1.2/week, 2026-02-09 to 2026-08-08

**Sounds on the top videos** (verified): "original sound - thieldihrider" (thieldihrider); "original sound" (xpalantir); "song in bio" (DVSPAIR); "SCREAMTEKK - Slowed" (wharoxmane); "original sound" (★彡)

**Researcher notes**:
- *music* (observed): Slowed hardtekk/phonk tracks: 'SCREAMTEKK - Slowed', 'IM SEXY AND I KNOW IT (HARDTEKK) - SLOWED', 'Talking body slowed', 'never be the same'
- *text* (observed): Captions are short punchy verdicts ('Peter Thiel does not bs.', 'Ruthless stare', 'Which one had the most aura') - comment bait
- *structure* (observed): xpalantir posts the same hashtag block (#faustian #faustianspirit) on every video: a series identity
- *hook* (hypothesis): Ranking/versus formats ('Which one had the most aura' billionaires) drive comments

**Footage**: [Wikimedia Commons: Category Peter Thiel](https://commons.wikimedia.org/wiki/Category:Peter_Thiel) = **unclear**; [Broadcast/interview clips (Thiel interviews/podcasts)](https://www.tiktok.com/@eddiethemediatrainer/video/7521152372928810296) = **restricted**; [DVIDS (US Department of War visual information)](https://www.dvidshub.net/about/copyright) = **permitted**

**Scores**: viral 7.3 (over the 8 videos from the last 12 months: median 442,200 views; small-account videos median 139.88x followers (n=8)); repeatability 6.8 (@paypalthiel (3,689 followers, median 91,750 views, 43% over 100K of 30), @xpalantir (2,936 followers, median 69,800 views, 36% over 100K of 25)); competition 6.0 (3-4 dedicated micro accounts, no large one); footage 6.0 (1 permitted / 1 rights-managed / 1 unclear sources cited); automation 8.0 (quote-led spine from interviews/talks, archive stills)

**Risks**: Highly political figure (Vance, antichrist lectures, network states); expect hostile comments. · Some 'thielite' captions are parasocial/ironic ('dilfs', 'my beautiful king') - tone is ambiguous; a brand account should pick admiring-but-witty, not thirst. · Interview audio is claimable.

**Concept seeds** (hypothesis):
- 'Competition is for losers' Zero to One line -> montage of monopolies (Google, PayPal, Palantir) on the drop
- PayPal mafia lineup: Thiel, Musk, Hoffman, Levchin cards with beat-synced name slams
- Thiel stare + slowed hardtekk, 3 s stills punch-in (low effort, matches what works)
- Antichrist lecture quote as white serif text over dark grade, cathedral -> data center cut

<a id="physics_genius_edits"></a>
### 5. Physics & math geniuses (Einstein, Tesla, Feynman, equations)

`physics_genius_edits` · status **verified** · evidence moderate · overall 6.97 (#5 of all) · style `genius` (alt `techno_renaissance`) · account `grandmasters`

Genius-scientist aura edits and 'math behind X' equation edits. thephysiksnerd (34.2K) has a 4.91 median views/follower (Tesla 5.2M, Relativity 2.8M, E=mc2 1.7M), mostly from 2023-2024; heisenberg_sss (22.6K) has 4.4M physics and 5.3M chemistry edits (2024); jamaloncc (6.4K) got 805.9K on 'the blue LED' in Aug 2026. Recent posts from these accounts are weaker.

**Verified evidence** (4 videos, 2 from small accounts; newest 2026-11-24):
- [@heisenberg_sss](https://www.tiktok.com/@heisenberg_sss/video/7448802993681485063): 4.4M views on 23K followers (**194.69x**), 416K likes, 38K shares, posted 2024-12-16, 14 s, sound "suono originale"
- [@thephysiksnerd](https://www.tiktok.com/@thephysiksnerd/video/7303649921591233825): 5.2M views on 34K followers (**152.05x**), 372K likes, 7K shares, posted 2023-11-20, 63 s, sound "Originalton"
- [@jamaloncc](https://www.tiktok.com/@jamaloncc/video/7674954247531793671): 806K views on 6K followers (**126.22x**), 86K likes, 3K shares, posted 2026-08-17, 35 s, sound "original sound"
- [@thephysiksnerd](https://www.tiktok.com/@thephysiksnerd/video/7711760249568447777): 69K views on 34K followers (**2.01x**), 9K likes, 400 shares, posted 2026-11-24, 17 s, sound "Originalton"

**Accounts** (latest videos, all topics):
- [@thephysiksnerd](https://www.tiktok.com/@thephysiksnerd) small_outperformer: 34K followers, median 168K views over 29 videos (4.91x), 55% over 100K, 0.2/week, 2023-04-13 to 2026-11-24
- [@heisenberg_sss](https://www.tiktok.com/@heisenberg_sss) one_hit: 23K followers, median 2.9M views over 4 videos (128.32x), 75% over 100K, 0.0/week, 2024-11-29 to 2026-08-06
- [@jamaloncc](https://www.tiktok.com/@jamaloncc) one_hit: 6K followers, median 4K views over 30 videos (0.55x), 17% over 100K, 1.6/week, 2026-07-14 to 2026-11-23

**Sounds on the top videos** (verified): "Originalton" (The Physics Nerd); "suono originale" (alfyus); "original sound" (ᴊ)

**Researcher notes**:
- *footage* (observed): Equations and diagrams as visuals ('Maths behind E=mc2', 'Maxwell's Equation', 'Superposition explained') mixed with archival portraits
- *music* (observed): Original/unknown audio ('Originalton', 'suono originale'); one uses 'Can You Hear The Music' (Oppenheimer score)

**Footage**: [Wikimedia Commons (public-domain paintings, PD-Art reproductions, CC BY/BY-SA/CC0 photos)](https://commons.wikimedia.org/wiki/Commons:Licensing) = **permitted**; [NASA image and video library / NASA media usage guidelines](https://www.nasa.gov/multimedia/guidelines/index.html) = **permitted**; Generated equation/diagram renders (our own) = **permitted**

**Scores**: viral 6.5 (over the 2 videos from the last 12 months: median 437,400 views; small-account videos median 64.11x followers (n=2)); repeatability 4.9 (@thephysiksnerd (34,200 followers, median 167,800 views, 55% over 100K of 29), @heisenberg_sss (22,600 followers, median 2,900,000 views, 75% over 100K of 4)); competition 8.0 (few dedicated accounts and they post rarely); footage 8.0 (3 permitted / 0 rights-managed / 0 unclear sources cited); automation 9.0 (archive photos + equation renders + NASA visuals; the genius style exists)

**Risks**: Low: mostly PD photos and own renders · Factual errors in 'explained' captions draw corrections

**Concept seeds** (hypothesis):
- Tesla vs Edison: AC waveform render, each beat a coil spark flash
- E=mc2 build-up: terms typeset one per beat, drop = Trinity test still
- Perelman refuses the $1M: Poincare sphere morph + quote card
- Blue LED: 30 years of failure -> Nakamura's breakthrough, colour shift to blue on the drop

<a id="bobby_fischer_aura"></a>
### 6. Bobby Fischer aura edits (1 man vs the Soviet chess machine)

`bobby_fischer_aura` · status **verified** · evidence strong · overall 6.94 (#6 of all) · style `chess` (alt `genius`) · account `grandmasters`

Short phonk/funk-slowed montages of Bobby Fischer (archival photos, 1972 Reykjavik match, interviews) framed as 'one man vs one nation'. Several unrelated tiny accounts (2.6K-12K followers) got 1-4M views in 2024-2026, and nico69isbanned did it again in Nov 2026. Hypothesis: the lone-genius-vs-USSR story plus brazilian-funk audio is a reliable aura template, and the subject is evergreen.

**Verified evidence** (8 videos, 7 from small accounts; newest 2026-11-24):
- [@patis.editz.cc](https://www.tiktok.com/@patis.editz.cc/video/7434415883587538184): 4.0M views on 3K followers (**1514.58x**), 157K likes, 7K shares, posted 2024-11-07, 19 s, sound "DEATH RATTLE - SLOW VERSION"
- [@vvexeyy](https://www.tiktok.com/@vvexeyy/video/7698873996753800450): 4.3M views on 5K followers (**849.3x**), 449K likes, 15K shares, posted 2026-10-20, 27 s, sound "original sound - Vvexeyy"
- [@kesha_based_edits](https://www.tiktok.com/@kesha_based_edits/video/7611451502028197136): 295K views on 673 followers (**438.78x**), 30K likes, 2K shares, posted 2026-02-27, 23 s, sound "original sound"
- [@nico69isbanned](https://www.tiktok.com/@nico69isbanned/video/7711782850517044488): 1.5M views on 12K followers (**126.05x**), 326K likes, 29K shares, posted 2026-11-24, 14 s, sound "MONTAGEM POLYCHROME - Super Slowed"

**Accounts** (latest videos, all topics):
- [@vvexeyy](https://www.tiktok.com/@vvexeyy) one_hit: 5K followers, median 3K views over 30 videos (0.58x), 10% over 100K, 0.3/week, 2025-04-06 to 2026-11-28
- [@nico69isbanned](https://www.tiktok.com/@nico69isbanned) one_hit: 12K followers, median 5K views over 30 videos (0.44x), 17% over 100K, 9.5/week, 2026-11-05 to 2026-11-27
- [@patis.editz.cc](https://www.tiktok.com/@patis.editz.cc) one_hit: 3K followers, median 11K views over 7 videos (4.13x), 28% over 100K, 0.2/week, 2024-11-07 to 2025-08-23
- [@kesha_based_edits](https://www.tiktok.com/@kesha_based_edits) small_outperformer: 673 followers, median 4K views over 21 videos (5.21x), 14% over 100K, 0.6/week, 2025-07-10 to 2026-03-22

**Sounds on the top videos** (verified): "MONTAGEM POLYCHROME - Super Slowed" (NTLXSQ? & ?VLNS? & RONVXER & TRXSHBXY); "DEATH RATTLE - SLOW VERSION" (Miguel Angeles); "original sound - Vvexeyy" (Vvexeyy); "original sound" (KESHAWELLX3BASEDEDITS); "original sound - 𝐋𝐈𝐕𝐄𝐙" (𝐋𝐈𝐕𝐄𝐙)

**Researcher notes**:
- *music* (observed): Brazilian funk / 'montagem' tracks, slowed: FUNK DO EVIL - Slowed, MONTAGEM POLYCHROME - Super Slowed, DEATH RATTLE - Slow Version
- *hook* (observed): Caption frames the story as David vs Goliath: '1 man vs 1 nation', 'bro dominated the USSR'
- *footage* (observed): Some edits use animated Fischer clips made by muhmandeod (credited 'Animations:@muhmandeod')
- *pacing* (hypothesis): Very short (probe duration_s mostly under 30 s), cut hard to the funk drops

**Footage**: [Wikimedia Commons Category:Bobby Fischer (36 files + subcats)](https://commons.wikimedia.org/wiki/Category:Bobby_Fischer) = **unclear**; [Lichess open game database (PGN of rated games)](https://database.lichess.org/) = **permitted**; 1972 match newsreels / documentaries (e.g. 'Bobby Fischer Against the World', Pawn Sacrifice film) = **restricted**

**Scores**: viral 7.7 (over the 7 videos from the last 12 months: median 816,500 views; small-account videos median 118.18x followers (n=7)); repeatability 6.1 (@muhmandeod (46,000 followers, median 339,350 views, 93% over 100K of 30), @kesha_based_edits (673 followers, median 3,504 views, 14% over 100K of 21)); competition 6.0 (many one-off small editors, no Fischer-only account); footage 6.0 (1 permitted / 1 rights-managed / 1 unclear sources cited); automation 8.0 (archive photos + newsreels + rendered boards from CC0 Lichess games)

**Risks**: Archival and documentary footage is rights-managed · Fischer's later antisemitic statements: avoid quoting his post-1990s interviews · Phonk/funk audio may be muted or claimed on reuse

**Concept seeds** (hypothesis):
- '1 man vs 1 nation': Soviet grandmasters' faces in grid -> drop lands on Fischer in Reykjavik 1972
- Fischer's Game of the Century (1956, age 13) rendered move-by-move from PGN, queen sacrifice on the drop
- Young Fischer photos -> 'I don't believe in psychology, I believe in good moves' style quote card -> checkmate board flash
- Fischer vs Magnus 'who is the GOAT' split-screen countdown

<a id="elon_tesla_roadster"></a>
### 7. Elon Musk / Tesla Roadster & 'real-life Iron Man' edits

`elon_tesla_roadster` · status **verified** · evidence strong · overall 6.94 (#7 of all) · style `ai` (alt `corporate_dystopia`) · account `technocapital`

Hype edits around the Tesla Roadster reveal (Oct 2026) and 'Elon builds everything' framing. Four separate small accounts (746-9.4K followers) hit 260K-1.3M views within days in mid-Oct 2026, plus a 64K account at 1M. Hypothesis: event-driven spike - fresh product footage + Iron Man comparison.

**Verified evidence** (6 videos, 6 from small accounts; newest 2026-10-19):
- [@goneditsz](https://www.tiktok.com/@goneditsz/video/7697926833429318934): 1.3M views on 746 followers (**1742.63x**), 226K likes, 13K shares, posted 2026-10-18, 28 s, sound "original sound"
- [@_marcoeditzz_](https://www.tiktok.com/@_marcoeditzz_/video/7698407805165997314): 1.1M views on 2K followers (**459.87x**), 177K likes, 17K shares, posted 2026-10-19, 12 s, sound "Shape of you GoldZoro Hardtekk"
- [@mersin.alt](https://www.tiktok.com/@mersin.alt/video/7697280340116720918): 798K views on 9K followers (**85.3x**), 113K likes, 10K shares, posted 2026-10-16, 8 s, sound "som original"
- [@mersin.alt](https://www.tiktok.com/@mersin.alt/video/7697193131657317635): 327K views on 9K followers (**34.93x**), 39K likes, 8K shares, posted 2026-10-16, 8 s, sound "som original"

**Accounts** (latest videos, all topics):
- [@goneditsz](https://www.tiktok.com/@goneditsz) one_hit: 746 followers, median 70K views over 5 videos (94.1x), 40% over 100K, 0.2/week, 2026-06-02 to 2026-11-20
- [@_marcoeditzz_](https://www.tiktok.com/@_marcoeditzz_) small_outperformer: 2K followers, median 70K views over 30 videos (29.06x), 27% over 100K, 0.2/week, 2024-02-05 to 2026-11-03
- [@mersin.alt](https://www.tiktok.com/@mersin.alt) small_outperformer: 9K followers, median 190K views over 14 videos (20.36x), 64% over 100K, 1.7/week, 2026-09-12 to 2026-11-10
- [@s1gma_aep](https://www.tiktok.com/@s1gma_aep) small_outperformer: 64K followers, median 94K views over 30 videos (1.46x), 50% over 100K, 1.6/week, 2026-07-17 to 2026-11-23

**Sounds on the top videos** (verified): "som original" (Chefão); "original sound" (gon); "Shape of you GoldZoro Hardtekk" (goldzoroprod); "asl audio" (Sigma AEP)

**Researcher notes**:
- *music* (observed): Hardtekk: 'Shape of you GoldZoro Hardtekk' (goldzoroprod) on the 1.1M edit; others are creator 'original sound'/'som original' re-uploads
- *music* (observed): s1gma_aep's caption credits 'Loucura Letal Funk (Slowed)' (probe sound: 'asl audio' by Sigma AEP); mersin.alt captions credit a song starting 'Retines...' (truncated)
- *text* (observed): Caption pattern: hype line + emoji + '| Tesla Edit |' + song credit
- *hook* (observed): 'Realife ironman?' comparison hook

**Footage**: [SpaceX media on Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:Media_by_SpaceX) = **permitted**; [NASA images and video](https://www.nasa.gov/nasa-brand-center/images-and-media/) = **permitted**; Tesla event livestreams / product videos = **restricted**

**Scores**: viral 7.2 (over the 6 videos from the last 12 months: median 898,850 views; small-account videos median 60.11x followers (n=6)); repeatability 7.1 (@mersin.alt (9,352 followers, median 190,400 views, 64% over 100K of 14), @_marcoeditzz_ (2,392 followers, median 69,500 views, 27% over 100K of 30)); competition 4.0 (Elon is a mass topic with many big edit accounts; small ones win only on event spikes); footage 8.0 (2 permitted / 1 rights-managed / 0 unclear sources cited); automation 7.0 (event-bound: needs the latest unveiling footage fast)

**Risks**: Polarising figure; politics in comments. · Event-driven: decays fast after the news cycle (hypothesis). · Tesla/SpaceX livestream footage is rights-managed.

**Concept seeds** (hypothesis):
- Roadster 0-60 clip with speed-ramp on the drop, 'IRON MAN IS REAL' title
- Starship catch (CC0 stills + NASA footage) -> Roadster -> Optimus, 'he builds everything' list edit
- Musk 2008 near-bankruptcy quote -> Falcon 1 failure -> first landing, rise arc

<a id="magnus_carlsen_gm_aura"></a>
### 8. Chess aura (Magnus Carlsen, Hikaru, Kasparov; brilliant-move board renders)

`magnus_carlsen_gm_aura` · status **verified** · evidence strong · overall 6.89 (#8 of all) · style `chess` (alt `genius`) · account `grandmasters`

Aura montages of modern grandmasters: Magnus arriving late and still winning, 'Define Aura', young Magnus vs Kasparov, Hikaru 'IQ' edits, and animated GM edits. Small accounts (1.2K, 5.8K, 42K followers) reached 0.2-3M views; muhmandeod (46K) has a 7.38 median views/follower on animated Magnus/Gotham/Fischer edits.

**Verified evidence** (11 videos, 4 from small accounts; newest 2026-11-15):
- [@checkmatecentral](https://www.tiktok.com/@checkmatecentral/video/7452598677673233671): 1.7M views on 1K followers (**1376.52x**), 71K likes, 995 shares, posted 2024-12-26, 50 s, sound "original sound - CHECKMATE"
- [@atomic_vfx](https://www.tiktok.com/@atomic_vfx/video/7223708678145281281): 3.0M views on 6K followers (**516.44x**), 213K likes, 23K shares, posted 2023-04-19, 24 s, sound "original sound - Atomic"
- [@checkmatecentral](https://www.tiktok.com/@checkmatecentral/video/7454422578787028231): 401K views on 1K followers (**324.94x**), 24K likes, 822 shares, posted 2024-12-31, 16 s, sound "original sound - CHECKMATE"
- [@muhmandeod](https://www.tiktok.com/@muhmandeod/video/7657357018205818143): 4.1M views on 46K followers (**89.13x**), 347K likes, 23K shares, posted 2026-07-01, 15 s, sound "MTG PRISM (Super Slowed)"

**Accounts** (latest videos, all topics):
- [@muhmandeod](https://www.tiktok.com/@muhmandeod) small_outperformer: 46K followers, median 339K views over 30 videos (7.38x), 93% over 100K, 0.8/week, 2026-03-22 to 2026-11-27
- [@checkmatecentral](https://www.tiktok.com/@checkmatecentral) small_outperformer: 1K followers, median 15K views over 12 videos (12.07x), 25% over 100K, 0.1/week, 2023-03-04 to 2025-01-06
- [@flashccfx](https://www.tiktok.com/@flashccfx) one_hit: 43K followers, median 8K views over 30 videos (0.18x), 17% over 100K, 7.7/week, 2026-10-30 to 2026-11-26
- [@atomic_vfx](https://www.tiktok.com/@atomic_vfx) one_hit: 6K followers, median 4K views over 30 videos (0.63x), 10% over 100K, 0.2/week, 2023-01-26 to 2025-12-29

**Sounds on the top videos** (verified): "original sound - CHECKMATE" (CHECKMATE); "original sound - Atomic" (atomic); "MTG PRISM (Super Slowed)" (ZMAJOR & -Prey & zxnc & Scythermane); "оригінальний звук" (WorldPop 🎶); "suono originale" (alfyus)

**Researcher notes**:
- *music* (observed): Slowed 'montagem'/funk tracks: MONTAGEM DOMER, FUNK DO EVIL, MTG PRISM (all Super Slowed)
- *footage* (observed): muhmandeod draws its own animations of the players ('Magnus Carlsen animation', 'Gothamchess animation made by me', 'headbop'); a 'no intro' re-post of the same edit is a recurring tactic
- *hook* (observed): Story beats: Magnus arriving late vs Kasparov, 'Define Aura', young Magnus vs Kasparov
- *text* (observed): Captions name the trick: 'Brilliant Mate in 11', 'Most Galactic Knight Fork', 'The Underpromotion That Won the Game'
- *music* (observed): chessfxs tags #Phonk and #skyfall: phonk or cinematic songs

**Footage**: [Wikimedia Commons Category:Magnus Carlsen (8 files + 'by year' subcats)](https://commons.wikimedia.org/wiki/Category:Magnus_Carlsen) = **unclear**; [Lichess open game database (PGN of rated games)](https://database.lichess.org/) = **permitted**; Tournament broadcasts (Norway Chess, FIDE, Chess.com/Twitch streams) = **restricted**

**Scores**: viral 7.3 (over the 5 videos from the last 12 months: median 1,700,000 views; small-account videos median 33.7x followers (n=4)); repeatability 6.4 (@muhmandeod (46,000 followers, median 339,350 views, 93% over 100K of 30), @heisenberg_sss (22,600 followers, median 2,900,000 views, 75% over 100K of 4)); competition 6.0 (big chess accounts do boards, not personality aura; scattered small editors); footage 6.0 (1 permitted / 1 rights-managed / 1 unclear sources cited); automation 8.0 (the engine's chess style: quote + reactions + board renders)

**Risks**: Broadcast footage claims (FIDE/Chess.com) · Hans Niemann cheating controversy: defamation risk if implied · Low: original renders. Music claims only · Copying a famous account's visual signature too closely

**Concept seeds** (hypothesis):
- Magnus arrives late, opponent waiting -> clock starts on the downbeat -> resignation on the drop
- Kasparov 2004 vs 13-year-old Magnus: then/now split
- Hikaru 'speed chess king': bullet-game board rendered from PGN, premove flashes on hi-hats
- Immortal Game (Anderssen 1851) rendered with glow trails, bishop sac on the drop

<a id="ai_labs_agi"></a>
### 9. AI leaders & labs aura (Jensen Huang/Nvidia, Sam Altman/OpenAI, Anthropic)

`ai_labs_agi` · status **verified** · evidence strong · overall 6.88 (#9 of all) · style `ai` (alt `genius`) · account `technocapital`

Edits framing frontier AI as a civilisational turning point (Claude, AGI, 'AI revolution'). A 249-follower account got 194K; anuk_36 got 65K on a Claude edit; econpill's 'Big 4 AI' got 527K. Evidence is thinner and spread across accounts that do it occasionally.

**Verified evidence** (10 videos, 7 from small accounts; newest 2026-11-25):
- [@iaries11](https://www.tiktok.com/@iaries11/video/7705331199845223702): 194K views on 249 followers (**778.71x**), 37K likes, 2K shares, posted 2026-11-07, 26 s, sound "All I Need"
- [@anuk_36](https://www.tiktok.com/@anuk_36/video/7707721920803818784): 484K views on 1K followers (**329.61x**), 59K likes, 7K shares, posted 2026-11-13, 11 s, sound "original sound"
- [@anuk_36](https://www.tiktok.com/@anuk_36/video/7711428497234873633): 390K views on 1K followers (**265.28x**), 66K likes, 8K shares, posted 2026-11-23, 15 s, sound "original sound"
- [@anuk_36](https://www.tiktok.com/@anuk_36/video/7712171468880104743): 65K views on 1K followers (**44.25x**), 9K likes, 838 shares, posted 2026-11-25, 13 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@iaries11](https://www.tiktok.com/@iaries11) small_outperformer: 249 followers, median 762 views over 16 videos (3.06x), 12% over 100K, 1.1/week, 2026-08-19 to 2026-11-25
- [@anuk_36](https://www.tiktok.com/@anuk_36) one_hit: 1K followers, median 3K views over 30 videos (1.79x), 20% over 100K, 4.3/week, 2026-10-07 to 2026-11-25
- [@econpill](https://www.tiktok.com/@econpill) small_outperformer: 34K followers, median 1.2M views over 17 videos (35.82x), 100% over 100K, 0.5/week, 2026-03-04 to 2026-10-18
- [@viktermanuel](https://www.tiktok.com/@viktermanuel) small_outperformer: 5K followers, median 58K views over 19 videos (11.76x), 26% over 100K, 0.6/week, 2026-04-25 to 2026-11-28

**Sounds on the top videos** (verified): "original sound" (Anuk); "All I Need" (Clams Casino); "original sound" (pslcoon); "vertigo" (insensible & énouement); "original sound - econpill" (econpill)

**Researcher notes**:
- *music* (observed): 'All I Need' (Clams Casino) used on the 194K iaries11 AI edit
- *hook* (observed): Claim-style captions ('Claude solved it after 167years' Riemann) - sensational hooks
- *music* (observed): 'vertigo' on the viktermanuel Altman clip
- *music* (observed): 'LUNATIC - Slowed' (CASAP), 'BREGA DO SANS' (SEKIMANE & DJ K3YVE) on the big-account Jensen edits; anuk_36 uses original sound
- *hook* (observed): Comeback narrative caption ('hes baack', 'Jensen saved Nvidia')

**Footage**: Lab keynotes / product launch videos = **restricted**; [Broadcast/interview clips (Vanity Fair Altman interview)](https://www.tiktok.com/@vanityfair/video/7693220365308333325) = **restricted**; [Wikimedia Commons: Videos of Jen-Hsun Huang](https://commons.wikimedia.org/wiki/Category:Videos_of_Jen-Hsun_Huang) = **unclear**; Nvidia GTC/Computex keynotes = **restricted**

**Scores**: viral 6.2 (over the 10 videos from the last 12 months: median 436,950 views; small-account videos median 44.25x followers (n=7)); repeatability 8.5 (@econpill (33,500 followers, median 1,200,000 views, 100% over 100K of 17), @paypalthiel (3,689 followers, median 91,750 views, 43% over 100K of 30)); competition 7.0 (no dedicated small account found for labs or Altman); footage 4.0 (0 permitted / 3 rights-managed / 1 unclear sources cited); automation 8.0 (quote-led spine (CEO lines) over product/robot montage)

**Risks**: Misinformation risk (e.g. unverified 'Claude solved Riemann' claim in a probed caption). · Rapid news churn; parody/AI-generated footage in this space (search results flagged AI parodies of Altman/Amodei). · Polarising; heavy critical coverage (e.g. Ronan Farrow investigation post in search results). · Thin evidence. · The Nov 2026 scandal storyline (espionage allegation) is contested - avoid stating claims as fact; search snippets flagged several AI-parody videos. · Keynote footage is Nvidia's.

**Concept seeds** (hypothesis):
- 'Scaling laws' chart animation -> datacenter -> model release headlines on the drop
- Lab founders lineup (Altman, Amodei, Hassabis) cards, versus format
- Altman 'AGI is coming' line -> datacenter build-out montage (Stargate)
- OpenAI board-crisis 5 days timeline edit

<a id="alex_karp_palantir"></a>
### 10. Alex Karp / Palantir CEO aura

`alex_karp_palantir` · status **verified** · evidence strong · overall 6.54 (#10 of all) · style `palantir` (alt `corporate_dystopia`, `techno_renaissance`) · account `technocapital`

Karp interview soundbites (verified captions quote lines like "if you're evil, you're not bad", "on OCCASION", warnings to adversaries) cut over Palantir/defense B-roll. Several unrelated accounts with 250-5K followers repeatedly get 90K-550K views in Oct-Nov 2026. Hypothesis: Karp's odd delivery (hair, tai chi, combative lines) gives a quotable hook and Palantir's stock/news cycle keeps it topical.

**Verified evidence** (8 videos, 8 from small accounts; newest 2026-11-14):
- [@583097_](https://www.tiktok.com/@583097_/video/7695844518960172310): 549K views on 290 followers (**1893.45x**), 51K likes, 5K shares, posted 2026-10-12, 26 s, sound "original sound"
- [@rope.over.abyss](https://www.tiktok.com/@rope.over.abyss/video/7702108175641709855): 338K views on 318 followers (**1063.52x**), 44K likes, 5K shares, posted 2026-10-29, 11 s, sound "original sound - rope.over.abyss"
- [@iaries11](https://www.tiktok.com/@iaries11/video/7706488739328986390): 188K views on 249 followers (**753.82x**), 25K likes, 2K shares, posted 2026-11-10, 26 s, sound "original sound - iEdits"
- [@iaries11](https://www.tiktok.com/@iaries11/video/7707946205770255638): 92K views on 249 followers (**367.47x**), 11K likes, 1K shares, posted 2026-11-14, 18 s, sound "original sound - iEdits"

**Accounts** (latest videos, all topics):
- [@casketbasket_](https://www.tiktok.com/@casketbasket_) small_outperformer: 2K followers, median 11K views over 23 videos (4.75x), 26% over 100K, 0.8/week, 2026-05-03 to 2026-11-24
- [@iaries11](https://www.tiktok.com/@iaries11) small_outperformer: 249 followers, median 762 views over 16 videos (3.06x), 12% over 100K, 1.1/week, 2026-08-19 to 2026-11-25
- [@viktermanuel](https://www.tiktok.com/@viktermanuel) small_outperformer: 5K followers, median 58K views over 19 videos (11.76x), 26% over 100K, 0.6/week, 2026-04-25 to 2026-11-28
- [@583097_](https://www.tiktok.com/@583097_) one_hit: 290 followers, median 374K views over 2 videos (1289.83x), 100% over 100K, 1.2/week, 2026-10-12 to 2026-10-24

**Sounds on the top videos** (verified): "original sound - iEdits" (iEdits); "original sound" (casketbasket_); "original sound" (583097_); "original sound - rope.over.abyss" (Lucerné); "Bad Love (Slowed)" (Mannequin & GHOSTSHELL)

**Researcher notes**:
- *hook* (observed): Caption is a quoted Karp line in quotation marks; the edit opens on that soundbite
- *music* (observed): Mostly 'original sound' (creator-mixed audio: interview VO over a track); viktermanuel used 'Bad Love (Slowed)' by Mannequin & GHOSTSHELL and 'dereal (Super Slowed)'
- *pacing* (observed): Short: 11-26 s in reference set
- *structure* (hypothesis): Quote -> drop -> defense montage (drones, command centers, AIP UI) is the common shape

**Footage**: [Wikimedia Commons: Category Alex Karp](https://commons.wikimedia.org/wiki/Category:Alex_Karp) = **unclear**; [DVIDS (US Department of War visual information)](https://www.dvidshub.net/about/copyright) = **permitted**; [Broadcast/interview clips (CNBC Karp interviews)](https://www.tiktok.com/@cnbc/video/7568880214927871287) = **restricted**; Palantir official YouTube (AIPCon, earnings, demos) = **restricted**

**Scores**: viral 6.8 (over the 8 videos from the last 12 months: median 196,350 views; small-account videos median 246.03x followers (n=8)); repeatability 4.8 (@viktermanuel (4,941 followers, median 58,100 views, 26% over 100K of 19), @casketbasket_ (2,339 followers, median 11,100 views, 26% over 100K of 23)); competition 6.0 (six small accounts active but no dominant one; the scene rotates between the same editors); footage 6.0 (1 permitted / 2 rights-managed / 1 unclear sources cited); automation 9.0 (the engine's palantir style was built on these references: Karp soundbite then montage)

**Risks**: Political polarisation: comments split between fans and critics (Palantir surveillance / ICE / Gaza contracts); some accounts in this scene drift into far-right figures (casketbasket_ later posted Richard Spencer edits, observed in probe captions) - keep the account clearly about companies/tech, avoid that adjacency. · Broadcast interview audio is claimable (CNBC, Fox, Axios). · Stock-promotion perception (PLTR retail investors).

**Concept seeds** (hypothesis):
- Karp 'we will scare our enemies' type soundbite -> drop on DVIDS drone/jet montage with Palantir-style map-UI overlays (hypothesis)
- Earnings-day edit: Karp shareholder-letter line as kinetic text, stock chart ramp, beat-synced
- Karp vs short sellers: CNBC rant line -> hard cut to black + title
- 'Philosopher CEO': Karp PhD/Frankfurt school stills (Commons) -> boardroom -> battlefield triptych

<a id="wall_street_banks"></a>
### 11. Wall Street prestige firms (JP Morgan, Goldman, Blackstone, McKinsey)

`wall_street_banks` · status **verified** · evidence moderate · overall 6.50 (#12 of all) · style `corporate_dystopia` (alt `techno_renaissance`) · account `high_finance`

Institution-as-protagonist edits: 'JP Morgan edit', 'Investment banking', 'Morgan Stanley edit' - towers, trading floors, suits, money, to a hard track. econpill (33.5K followers) gets 1.5M-2.5M on each. Hypothesis: aspirational career content for students (finance-bro aesthetic) with a recurring institution format that can be templated per firm.

**Verified evidence** (9 videos, 9 from small accounts; newest 2026-10-18):
- [@econpill](https://www.tiktok.com/@econpill/video/7625611075710438676): 4.5M views on 34K followers (**134.33x**), 481K likes, 18K shares, posted 2026-04-06, 14 s, sound "original sound - econpill"
- [@econpill](https://www.tiktok.com/@econpill/video/7619678410083814676): 2.5M views on 34K followers (**74.63x**), 272K likes, 11K shares, posted 2026-03-21, 13 s, sound "original sound - econpill"
- [@grizzly.aep](https://www.tiktok.com/@grizzly.aep/video/7646938999277292830): 1.8M views on 25K followers (**72.87x**), 288K likes, 19K shares, posted 2026-06-02, 35 s, sound "original sound"
- [@econpill](https://www.tiktok.com/@econpill/video/7613282687037721876): 2.1M views on 34K followers (**62.69x**), 236K likes, 10K shares, posted 2026-03-04, 14 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@econpill](https://www.tiktok.com/@econpill) small_outperformer: 34K followers, median 1.2M views over 17 videos (35.82x), 100% over 100K, 0.5/week, 2026-03-04 to 2026-10-18
- [@grizzly.aep](https://www.tiktok.com/@grizzly.aep) one_hit: 25K followers, median 23K views over 30 videos (0.92x), 27% over 100K, 1.2/week, 2026-05-29 to 2026-11-20

**Sounds on the top videos** (verified): "original sound - econpill" (econpill); "original sound" (Grizz); "original sound" (econpill)

**Researcher notes**:
- *structure* (observed): One institution per video, named in the caption ('JP Morgan edit', 'Morgan Stanley edit | Wealth Management edit'); 'I AM NOT AFFILIATED WITH JP MORGAN CHASE' disclaimer
- *music* (observed): Original sound per edit (creator-made mix)
- *structure* (observed): Double-keyword captions ('Private Equity edit | Blackstone edit') for search
- *hook* (observed): Question hook on the critical version ('Do you think BlackRock is a bad company?')
- *structure* (observed): Caption 'McKinsey edit | Consulting edit' - firm + category keywords

**Footage**: Stock B-roll of NYC/finance districts = **unclear**; Film footage (The Wolf of Wall Street, Margin Call, Succession) = **restricted**; [Broadcast/interview clips (Schwarzman/Fink interviews)](https://www.tiktok.com/@wallstreetoasis/video/7378124194883718406) = **restricted**; Stock office/city B-roll = **unclear**

**Scores**: viral 7.4 (over the 9 videos from the last 12 months: median 1,500,000 views; small-account videos median 44.78x followers (n=9)); repeatability 6.3 (@econpill (33,500 followers, median 1,200,000 views, 100% over 100K of 17), @grizzly.aep (24,700 followers, median 22,650 views, 27% over 100K of 30)); competition 7.0 (one brand account (econpill) wins repeatedly; few others); footage 4.0 (0 permitted / 2 rights-managed / 2 unclear sources cited); automation 7.0 (skyline/trading-floor B-roll + logos + one line; film clips are restricted)

**Risks**: Single-account evidence - could be econpill-specific (account promotes its finance game praxisecon.com per bio). · Trademark/brand use: add a non-affiliation note as econpill does. · Political (housing, 'BlackRock owns everything' conspiracy content). · Single dominant pro account. · Single account. · Firms are litigious about trademark misuse (hypothesis); add non-affiliation note.

**Concept seeds** (hypothesis):
- 'Goldman Sachs edit': 200 West St exterior -> trading floor -> deal tombstones, kinetic firm name
- Bulge-bracket tier list edit (versus/ranking format)
- 'Analyst to MD' career-ladder edit with salaries as kinetic numbers
- '$1 trillion' Blackstone milestone -> asset montage (Hilton, real estate) with counting numbers on beats

<a id="nasa_artemis_space"></a>
### 12. Space launches aura (NASA Artemis, SpaceX Starship, Shuttle)

`nasa_artemis_space` · status **verified** · evidence strong · overall 6.26 (#15 of all) · style `corporate_dystopia` (alt `china_cinematic`) · account `technocapital`

Space-mission hype edits. Only evidence: thephysiksnerd's Artemis 3 explainer edit at 242.9K views (7.1x followers, Jan 2024). Search budget ran out before space-specific accounts could be found. Hypothesis: high potential because all NASA footage is reusable.

**Verified evidence** (8 videos, 2 from small accounts; newest 2026-10-13):
- [@spacex.aerospace](https://www.tiktok.com/@spacex.aerospace/video/7502556564553829674): 12.2M views on 30K followers (**406.67x**), 204K likes, 10K shares, posted 2025-05-09, 19 s, sound "original sound"
- [@vxcuumnoheaven](https://www.tiktok.com/@vxcuumnoheaven/video/7696284408801922336): 461K views on 61K followers (**7.6x**), 65K likes, 4K shares, posted 2026-10-13, 17 s, sound "original sound"
- [@thephysiksnerd](https://www.tiktok.com/@thephysiksnerd/video/7328162469938056481): 243K views on 34K followers (**7.1x**), 13K likes, 285 shares, posted 2024-01-25, 60 s, sound "Originalton"
- [@spacex.aerospace](https://www.tiktok.com/@spacex.aerospace/video/7470189368280485166): 80K views on 30K followers (**2.68x**), 2K likes, 233 shares, posted 2025-02-11, 25 s, sound "Gulf war theme"

**Accounts** (latest videos, all topics):
- [@thephysiksnerd](https://www.tiktok.com/@thephysiksnerd) small_outperformer: 34K followers, median 168K views over 29 videos (4.91x), 55% over 100K, 0.2/week, 2023-04-13 to 2026-11-24
- [@spacex.aerospace](https://www.tiktok.com/@spacex.aerospace) one_hit: 30K followers, median 25K views over 14 videos (0.85x), 7% over 100K, 0.4/week, 2024-11-08 to 2025-06-19
- [@vxcuumnoheaven](https://www.tiktok.com/@vxcuumnoheaven) small_outperformer: 61K followers, median 40K views over 30 videos (0.66x), 33% over 100K, 3.1/week, 2026-08-23 to 2026-10-29
- [@launchheaven](https://www.tiktok.com/@launchheaven) established: 1.4M followers, median 38K views over 30 videos (0.03x), 40% over 100K, 2.5/week, 2026-08-26 to 2026-11-17

**Sounds on the top videos** (verified): "original sound" (spacex.aerospace); "original sound" (sportclippa); "Originalton" (The Physics Nerd); "Gulf war theme" (commonwealthlegion); "оригинальный звук" (A E R O Z O O M I E)

**Researcher notes**:
- *text* (observed): Explainer caption ('Artemis 3 is a planned space mission under NASA's Artemis program...')
- *hook* (observed): 'wait for the sound...' caption; the raw engine roar is the payoff (12.2M views).
- *music* (observed): Epic/ambient sounds on catch edits: 'Gulf war theme', 'All For Nothing'; launchheaven's phonk edit is 'оригинальный звук'.
- *footage* (observed): Official SpaceX tower-view / drone footage of Flight 14 and catches is the base material of the biggest reposts.
- *music* (observed): Artemis II fan edits use Harry Styles 'Sign of the Times', Vicetone 'Nevada' (slowed), Interstellar piano.

**Footage**: [NASA image and video library / NASA media usage guidelines](https://www.nasa.gov/multimedia/guidelines/index.html) = **permitted**; [NASA Image and Video Library / mission video (Artemis, Shuttle, Apollo)](https://nasa.gov/nasa-brand-center/images-and-media) = **permitted**; [SpaceX Flickr photos](https://petapixel.com/2015/03/23/spacex-is-now-publishing-its-photos-into-the-public-domain-thanks-to-a-tweet) = **permitted**; [SpaceX launch webcasts / tower-view videos on X](https://www.tiktok.com/@launchheaven/video/7690683070092987678) = **restricted**

**Scores**: viral 4.2 (over the 3 videos from the last 12 months: median 461,400 views; small-account videos median 5.06x followers (n=2)); repeatability 4.4 (@thephysiksnerd (34,200 followers, median 167,800 views, 55% over 100K of 29), @vxcuumnoheaven (60,700 followers, median 40,050 views, 33% over 100K of 30)); competition 6.0 (not well researched (search budget); launch-day news accounts are big); footage 10.0 (NASA footage is public domain; SpaceX media on Commons CC0); automation 9.0 (public-domain launch footage, montage-led)

**Risks**: Must not imply NASA endorsement; no NASA insignia as branding · Overlaps with SpaceX/Starship (excluded company slice) · SpaceX webcast footage is not licensed · Musk-related political polarisation in comments · Disaster footage (Challenger/Columbia, Starship anomalies) needs respectful handling · NASA logo/insignia not covered by public-domain status

**Concept seeds** (hypothesis):
- SLS launch countdown: T-10 numbers on beats, ignition on the drop (NASA footage, permitted)
- Apollo 11 -> Artemis split-screen 'we're going back'
- Earthrise / Earthset stills with a slow-burn build
- 'wait for the sound' format: 3 s silent tower view -> Raptor ignition hits on the drop

<a id="nation_empire_edits"></a>
### 13. Empire & military history (Prussia, winged hussars, redcoats, nations)

`nation_empire_edits` · status **verified** · evidence strong · overall 6.12 (#19 of all) · style `genius` (alt `techno_renaissance`) · account `empire_history`

A whole country or empire treated as an aura character: monuments, maps, parades, leaders. prussianeditor (37.2K followers) has a 3.67 median views/follower with 0.97 of videos above follower count: Egypt 6.7M, Napoleon 2.6M, USA 1.1M, USSR 479K. Only one small account was evidenced in depth.

**Verified evidence** (7 videos, 6 from small accounts; newest 2026-11-15):
- [@luffewafte](https://www.tiktok.com/@luffewafte/video/7666872921297620238): 39K views on 131 followers (**300.0x**), 2K likes, 126 shares, posted 2026-07-26, 18 s, sound "original sound"
- [@prussianeditor](https://www.tiktok.com/@prussianeditor/video/7564252438786608414): 6.7M views on 37K followers (**180.11x**), 513K likes, 65K shares, posted 2025-10-23, 14 s, sound "original sound"
- [@luffewafte](https://www.tiktok.com/@luffewafte/video/7659139065744215310): 23K views on 131 followers (**172.52x**), 2K likes, 125 shares, posted 2026-07-05, 14 s, sound "original sound"
- [@luffewafte](https://www.tiktok.com/@luffewafte/video/7662082376188628254): 13K views on 131 followers (**101.53x**), 2K likes, 54 shares, posted 2026-07-13, 20 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@prussianeditor](https://www.tiktok.com/@prussianeditor) small_outperformer: 37K followers, median 136K views over 30 videos (3.67x), 53% over 100K, 0.3/week, 2024-12-07 to 2026-11-21
- [@luffewafte](https://www.tiktok.com/@luffewafte) small_outperformer: 131 followers, median 13K views over 11 videos (101.53x), 0% over 100K, 1.7/week, 2026-06-16 to 2026-07-31
- [@hdcbonaparte](https://www.tiktok.com/@hdcbonaparte) small: 24K followers, median 15K views over 30 videos (0.62x), 7% over 100K, 5.4/week, 2026-10-19 to 2026-11-27

**Sounds on the top videos** (verified): "original sound" (🇫🇷Napoleon🇺🇸); "original sound" (PʀᴜssɪᴀɴEᴅɪᴛᴏʀ⚜️); "original sound" (🏴󠁧󠁢󠁳󠁣󠁴󠁿hdc🇪🇺)

**Researcher notes**:
- *structure* (observed): Formats: single nation edit, 'Big 3 / Big 4' lineups, 'best rival generals', collabs
- *music* (observed): Winged-hussar edits commonly use Sabaton's 'Winged Hussars' (TikTok sound page found).
- *text* (observed): Captions use epithet-style hooks ('Angels of death', 'The goats of history', 'The one who started it all').

**Footage**: [Wikimedia Commons (public-domain paintings, PD-Art reproductions, CC BY/BY-SA/CC0 photos)](https://commons.wikimedia.org/wiki/Commons:Licensing) = **permitted**; [NASA image and video library / NASA media usage guidelines](https://www.nasa.gov/multimedia/guidelines/index.html) = **permitted**; Public-domain newsreels / US government archives (hypothesis: US federal works are PD) = **unclear**; Period paintings (Menzel's Frederick, Battle of Vienna paintings) = **unclear**; Films/series (Waterloo, Sharpe, 'Barry Lyndon') = **restricted**

**Scores**: viral 4.5 (over the 6 videos from the last 12 months: median 66,300 views; small-account videos median 57.2x followers (n=6)); repeatability 5.7 (@prussianeditor (37,200 followers, median 136,500 views, 53% over 100K of 30), @luffewafte (131 followers, median 13,300 views, 0% over 100K of 11)); competition 7.0 (two or three small accounts; lower competition than Napoleon/Rome); footage 7.0 (period paintings and maps are public domain; films/series restricted); automation 8.0 (period paintings, maps and flags as stills; montage-led)

**Risks**: Nationalism/war-glorification comments; USSR/Stalin edits can be read as apologia · Map edits that touch disputed borders · Nationalist comment wars (Macedonia vs Greece on Alexander, Poland/Germany/Russia) · Prussian/German militarism can attract far-right audiences; keep it historical

**Concept seeds** (hypothesis):
- Egypt: pyramids drone -> hieroglyph flashes -> Abu Simbel sun alignment on the drop
- Soviet space firsts: Sputnik, Gagarin, Vostok, each on a downbeat (NASA/Roscosmos-era PD archive stills)
- Prussia: from duchy to empire map growth animation
- Vienna 1683: hussar charge, drop exactly when 'the winged hussars arrived' title hits

<a id="hedge_fund_quant"></a>
### 14. Quant / hedge fund aura (Jane Street, Citadel, Renaissance)

`hedge_fund_quant` · status **verified** · evidence moderate · overall 5.97 (#21 of all) · style `genius` (alt `corporate_dystopia`) · account `high_finance`

'Hedge fund edit | Citadel edit' (1.2M) and 'Quant Finance edit | Jane Street Edit' (1.3M) by econpill. Serious prestige framing (not the student 'quant larp' meme, which belongs to the ironic slice).

**Verified evidence** (5 videos, 4 from small accounts; newest 2026-06-03):
- [@econpill](https://www.tiktok.com/@econpill/video/7627103813479976200): 1.3M views on 34K followers (**38.81x**), 106K likes, 6K shares, posted 2026-04-10, 16 s, sound "original sound - econpill"
- [@econpill](https://www.tiktok.com/@econpill/video/7647190772432948487): 1.2M views on 34K followers (**35.82x**), 98K likes, 4K shares, posted 2026-06-03, 13 s, sound "original sound - econpill"
- [@aahilnj](https://www.tiktok.com/@aahilnj/video/7617725364218907926): 104K views on 8K followers (**13.14x**), 10K likes, 2K shares, posted 2026-03-16, 34 s, sound "original sound"
- [@aahilnj](https://www.tiktok.com/@aahilnj/video/7612656763778632983): 50K views on 8K followers (**6.24x**), 3K likes, 111 shares, posted 2026-03-02, 89 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@econpill](https://www.tiktok.com/@econpill) small_outperformer: 34K followers, median 1.2M views over 17 videos (35.82x), 100% over 100K, 0.5/week, 2026-03-04 to 2026-10-18
- [@aahilnj](https://www.tiktok.com/@aahilnj) one_hit: 8K followers, median 6K views over 30 videos (0.72x), 3% over 100K, 3.5/week, 2026-09-28 to 2026-11-27
- [@wall.street.world](https://www.tiktok.com/@wall.street.world) small: 24K followers, median 2K views over 30 videos (0.09x), 0% over 100K, 0.6/week, 2025-05-25 to 2026-06-01

**Sounds on the top videos** (verified): "original sound - econpill" (econpill); "original sound" (aahil); "original sound" (Wall Street World)

**Researcher notes**:
- *structure* (observed): Same institution template as econpill's bank edits
- *footage* (observed): Jane Street edit draws on The Big Short 'that's my quant' scene style; firm has little public footage of its own.
- *text* (observed): Larp format: self-aware captions ('we are all doing project Jane street in the big 26', #larp #quant).
- *music* (observed): Original sounds on all probed Jane Street videos.

**Footage**: [Broadcast/interview clips (Ken Griffin interviews (CNBC, Bloomberg))](https://www.tiktok.com/@cnbc/video/7502156815854095659) = **restricted**; Jane Street's own YouTube (tech talks, recruiting) = **restricted**; [Film clips (The Big Short, Margin Call)](https://www.tiktok.com/@wall.street.world/video/7383308728944086318) = **restricted**

**Scores**: viral 6.0 (over the 4 videos from the last 12 months: median 652,100 views; small-account videos median 24.48x followers (n=4)); repeatability 5.5 (@econpill (33,500 followers, median 1,200,000 views, 100% over 100K of 17), @aahilnj (7,931 followers, median 5,695 views, 3% over 100K of 30)); competition 8.0 (no other small edit account found; Jane Street TikTok is recruiting content); footage 4.0 (0 permitted / 3 rights-managed / 0 unclear sources cited); automation 7.0 (abstract data visuals + founder soundbites; little licensed footage)

**Risks**: Thin evidence; topic sits close to the ironic 'quant larp' slice - keep it serious. · Citadel has a reputation for legal aggressiveness (hypothesis). · Very little licensable footage of the firm · Viral unverified claims (e.g. '$15B loss in 30 days') circulate; avoid · Brand/trademark use of firm name

**Concept seeds** (hypothesis):
- Citadel Miami HQ render + Griffin quote, 'the market maker' title
- Jane Street puzzle-shirt / OCaml code aesthetic -> trading screens montage
- Jane Street interview puzzle on screen -> solution reveal on the drop, OCaml code b-roll
- 'That's my quant' Big Short beat -> trading-floor montage (licensed stock)

<a id="victor_gao_china_statecraft"></a>
### 15. China statecraft speech edits (Victor Gao, Xi Jinping)

`victor_gao_china_statecraft` · status **verified** · evidence moderate · overall 5.65 (#30 of all) · style `china_cinematic` (alt `interview_drop`) · account `statecraft`

Clips of Victor Gao's TV interviews ('China has been here for 5000 years', 'tit for tat', 'no second shot') and Xi speeches, cut as aura edits with red-flag/military imagery. Very strong small-account signal in Sep-Nov 2026: thes1lkroad (4K followers) 5.6M; bankster.ss (13.1K) 15.3M and 1M; houseofqing (41.2K) has a 1.34 median views/follower with five 1M+ Gao/Xi edits in three weeks.

**Verified evidence** (7 videos, 6 from small accounts; newest 2026-11-19):
- [@thes1lkroad](https://www.tiktok.com/@thes1lkroad/video/7690842196987170070): 5.6M views on 4K followers (**1389.92x**), 1.0M likes, 43K shares, posted 2026-09-29, 25 s, sound "original sound"
- [@bankster.ss](https://www.tiktok.com/@bankster.ss/video/7691194057330150688): 15.3M views on 13K followers (**1167.94x**), 3.0M likes, 303K shares, posted 2026-09-30, 24 s, sound "Originalton"
- [@bankster.ss](https://www.tiktok.com/@bankster.ss/video/7692411993608785184): 1.0M views on 13K followers (**76.34x**), 166K likes, 12K shares, posted 2026-10-03, 24 s, sound "Originalton"
- [@houseofqing](https://www.tiktok.com/@houseofqing/video/7710009583615446305): 2.3M views on 41K followers (**55.83x**), 444K likes, 22K shares, posted 2026-11-19, 57 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@houseofqing](https://www.tiktok.com/@houseofqing) small_outperformer: 41K followers, median 55K views over 30 videos (1.34x), 33% over 100K, 10.5/week, 2026-11-07 to 2026-11-27
- [@bankster.ss](https://www.tiktok.com/@bankster.ss) one_hit: 13K followers, median 11K views over 30 videos (0.86x), 20% over 100K, 4.0/week, 2026-09-30 to 2026-11-22
- [@thes1lkroad](https://www.tiktok.com/@thes1lkroad) one_hit: 4K followers, median 0 views over 7 videos (0.0x), 14% over 100K, 1.5/week, 2026-09-26 to 2026-10-29
- [@kazakhmarxist](https://www.tiktok.com/@kazakhmarxist) established: 412K followers, median 97K views over 30 videos (0.23x), 50% over 100K, 1.3/week, 2026-06-06 to 2026-11-17

**Sounds on the top videos** (verified): "original sound" (qing); "Originalton" (BANKSTERS); "original sound" (Fishy 🐟); "original sound" (Channel 4 News)

**Researcher notes**:
- *structure* (observed): A spoken line is the backbone ('original sound' = interview audio), with short captions summarising the line ('tit for tat', 'Very simple logic', 'no second shot')
- *music* (observed): Some use phonk under the speech: AGRESSAO, FMJTEKK - Slowed, 'ski slopes'
- *footage* (observed): Source clip popularity: Channel 4 News' own Victor Gao clip has 29.9M views

**Footage**: [Broadcast interviews (Channel 4 News, CGTN, Al Jazeera, BBC)](https://www.tiktok.com/@c4news/video/7491984703789042977) = **restricted**; Chinese state media (CCTV/Xinhua) parade and infrastructure footage = **unclear**

**Scores**: viral 8.1 (over the 6 videos from the last 12 months: median 2,150,000 views; small-account videos median 66.09x followers (n=6)); repeatability 2.9 (@houseofqing (41,200 followers, median 55,400 views, 33% over 100K of 30), @bankster.ss (13,100 followers, median 11,300 views, 20% over 100K of 30)); competition 5.0 (new small accounts riding a news-driven trend; one big adjacent account); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 7.0 (one spoken line then montage (the user's own Xi reference is this format))

**Risks**: Political / state-propaganda content: brand and platform-policy risk; can read as pro-CCP messaging · Broadcaster claims · Trend may be short-lived (news-cycle driven) · Comment sections get heated (Israel/Iran tags seen on bankster.ss)

**Concept seeds** (hypothesis):
- '5000 years' line -> dynasty timeline montage (Qin -> Tang -> Qing -> today) on the drop
- 'Tit for tat' tariff numbers rising as on-screen counters, cut per beat
- Neutral variant: Chinese megaproject B-roll (bridges, HSR) under a statesman quote, no partisan captions

<a id="china_cyberpunk_megacity"></a>
### 16. China futurist megacities & megaprojects (Chongqing night, Shenzhen, bridges, high-speed rail)

`china_cyberpunk_megacity` · status **verified** · evidence strong · overall 5.33 (#35 of all) · style `china_cinematic` (alt `corporate_dystopia`) · account `statecraft`

Short (8-40 s) night or sunset drone/skyline edits of Chinese megacities framed as 'cyberpunk' / 'Blade Runner' / 'living in the future'. Several tiny accounts (445, 4.3K, 13.2K followers) got 100K-4M views on single Chongqing/Shanghai clips. Hypothesis: the 'is this real or AI?' reaction and the China-futurism meme (#chinamaxxing) drive shares/saves.

**Verified evidence** (15 videos, 5 from small accounts; newest 2026-10-29):
- [@ejayoffical](https://www.tiktok.com/@ejayoffical/video/7687168169550597389): 421K views on 445 followers (**945.84x**), 29K likes, 6K shares, posted 2026-09-19, 13 s, sound "原創音樂"
- [@weix7n](https://www.tiktok.com/@weix7n/video/7320728921824169249): 4.0M views on 13K followers (**303.03x**), 506K likes, 17K shares, posted 2024-01-05, 15 s, sound "resonance"
- [@ejayoffical](https://www.tiktok.com/@ejayoffical/video/7697473843908152590): 109K views on 445 followers (**245.84x**), 5K likes, 1K shares, posted 2026-10-17, 12 s, sound "原創音樂"
- [@samjohnsonn_](https://www.tiktok.com/@samjohnsonn_/video/7568779609039211797): 2.7M views on 44K followers (**61.09x**), 472K likes, 40K shares, posted 2025-11-04, 11 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@weix7n](https://www.tiktok.com/@weix7n) small_outperformer: 13K followers, median 43K views over 22 videos (3.28x), 27% over 100K, 4.1/week, 2024-01-01 to 2024-02-08
- [@ejayoffical](https://www.tiktok.com/@ejayoffical) small_outperformer: 445 followers, median 1K views over 30 videos (2.69x), 7% over 100K, 2.4/week, 2026-08-20 to 2026-11-15
- [@tomorroworld_](https://www.tiktok.com/@tomorroworld_) small: 90K followers, median 44K views over 30 videos (0.49x), 17% over 100K, 0.5/week, 2025-09-24 to 2026-10-13
- [@samjohnsonn_](https://www.tiktok.com/@samjohnsonn_) one_hit: 44K followers, median 13K views over 30 videos (0.29x), 13% over 100K, 0.4/week, 2024-12-10 to 2026-07-09

**Sounds on the top videos** (verified): "原創音樂" (EJaytrip); "resonance" (batsmoocher); "original sound" (Jas); "Limerence sedyy edit" (SedyyFilms); "original sound" (3D SPECTRA)

**Researcher notes**:
- *footage* (observed): Night / sunset drone or rooftop shots of Chongqing (Raffles City, Hongya Cave, Liziba), Shanghai Lujiazui, Shenzhen Futian; no talking, no text beyond caption.
- *music* (observed): Atmospheric/slowed sounds: 'resonance' (weix7n 4M), 'Limerence sedyy edit' (feibosi), 'Simpsonwave 1995 spaceshipsounds' (cityviews888), 'MEMORIZING (SUPER SLOWED)' (tomorroworld_ top-5).
- *pacing* (observed): Very short: 8-9 s clips (feibosi 8 s, tomorroworld_ 9 s) do as well as longer ones; likely a single slow move or 2-4 cuts, loop-friendly.
- *text* (observed): Captions are hashtag-only or one line ('Raining night in cyberpunk city.'); hashtags #cyberpunk #bladerunner2049 #nightcity.
- *grade* (hypothesis): Teal/orange neon night grade, rain/wet streets favoured (hypothesis from captions 'Raining night', 'neonlights').

**Footage**: [Creator drone/travel footage on TikTok/Douyin](https://www.tiktok.com/@victoriachmel/video/7644934615408332064) = **restricted**; Wikimedia Commons Chongqing/Shanghai CC BY-SA photos and video = **unclear**; Own stock purchase (Pond5/Artgrid/Storyblocks Chongqing night aerials) = **unclear**; [Xinhua / People's Daily / CGTN / China Daily photo and video](https://en.people.cn/n3/2026/0414/c90000-20446345.html) = **restricted**; [CCCC (China Communications Construction) official TikTok aerials](https://www.tiktok.com/@ccccltdofficial/video/7367670370637335838) = **restricted**; Wikimedia Commons (Huajiang / Beipanjiang bridge photos) = **unclear**

**Scores**: viral 5.5 (over the 7 videos from the last 12 months: median 204,300 views; small-account videos median 47.1x followers (n=5)); repeatability 3.1 (@ejayoffical (445 followers, median 1,198 views, 7% over 100K of 30), @weix7n (13,200 followers, median 43,300 views, 27% over 100K of 22)); competition 5.0 (several small accounts win on night-city edits; one big established account; megaproject (bridge/rail/dam) aura edits have no small account at all); footage 4.0 (0 permitted / 3 rights-managed / 3 unclear sources cited); automation 9.0 (interchangeable city/infrastructure footage, montage-led; the china_cinematic style exists)

**Risks**: Footage ownership: most edits repost other people's drone footage · Political framing (China-vs-US comparisons) can attract hostile comments; keep it aesthetic · AI-generated city clips circulate; must not pass AI footage off as real · Seen as state propaganda; comment sections polarised (China vs US) · Unverified superlative claims circulate (e.g. AI-paved highway); fact-check captions · State-media footage is rights-managed

**Concept seeds** (hypothesis):
- Chongqing Liziba monorail through the building -> drop on the train entering, then Raffles City skybridge pull-back (hypothesis)
- 'Is this real?' hook: 1 s of black text, then rain-soaked Hongya Cave night drone, slowed sound, 9 s loop
- Three cities in 15 s: Shanghai Lujiazui sunset -> Shenzhen Futian light show -> Chongqing layered highways, cut on each downbeat
- Blade Runner 2049 audio motif under a Chongqing night flight (pairs with blade_runner_2049_cyberpunk niche)

<a id="lee_kuan_yew_singapore"></a>
### 17. Lee Kuan Yew / Singapore founding aura

`lee_kuan_yew_singapore` · status **verified** · evidence strong · overall 5.17 (#40 of all) · style `interview_drop` (alt `china_cinematic`) · account `statecraft`

Edits around the 1980 'Whoever governs Singapore must have that iron in him' rally quote and the 1965 tearful independence speech. A 709-follower account hit 737K and a 23.9K account hit 3M; Singapore skyline clips also over-perform (weix7n 1.5M Singapore sunset walk).

**Verified evidence** (6 videos, 4 from small accounts; newest 2025-10-11):
- [@matthype_editz](https://www.tiktok.com/@matthype_editz/video/7559876191184850183): 737K views on 709 followers (**1039.77x**), 51K likes, 6K shares, posted 2025-10-11, 29 s, sound "original sound - MattHypeEditz"
- [@palizum](https://www.tiktok.com/@palizum/video/7406621312992464146): 3.0M views on 24K followers (**125.52x**), 288K likes, 22K shares, posted 2024-08-24, 46 s, sound "original sound - Palizum"
- [@weix7n](https://www.tiktok.com/@weix7n/video/7324788543132421409): 1.5M views on 13K followers (**113.64x**), 134K likes, 10K shares, posted 2024-01-16, 6 s, sound "original sound"
- [@historyogi](https://www.tiktok.com/@historyogi/video/7401402113873562898): 495K views on 128K followers (**3.87x**), 20K likes, 3K shares, posted 2024-08-10, 120 s, sound "original sound - Historyogi | Singapore History"

**Accounts** (latest videos, all topics):
- [@matthype_editz](https://www.tiktok.com/@matthype_editz) small_outperformer: 709 followers, median 2K views over 10 videos (2.67x), 20% over 100K, 0.1/week, 2025-04-05 to 2026-09-27
- [@palizum](https://www.tiktok.com/@palizum) one_hit: 24K followers, median 3K views over 30 videos (0.12x), 17% over 100K, 0.3/week, 2023-10-14 to 2026-01-08
- [@historyogi](https://www.tiktok.com/@historyogi) established: 128K followers, median 6K views over 30 videos (0.04x), 0% over 100K, 0.4/week, 2025-06-25 to 2026-10-14
- [@weix7n](https://www.tiktok.com/@weix7n) small_outperformer: 13K followers, median 43K views over 22 videos (3.28x), 27% over 100K, 4.1/week, 2024-01-01 to 2024-02-08

**Sounds on the top videos** (verified): "original sound - MattHypeEditz" (MattHypeEditz); "original sound - Palizum" (Palizum); "original sound" (⃝⃝); "original sound - Historyogi | Singapore History" (Historyogi | Singapore History); "original sound - CNA" (CNA)

**Researcher notes**:
- *hook* (observed): Open on the 1980 quote 'Whoever governs Singapore must have that iron in him. Or give it up. This is not a game of cards.'
- *text* (observed): Caption is just 'Aura.' plus #leekuanyew #singapore #edit.
- *music* (observed): Original/edited sounds (creator-owned audio names) on both hits; meme variants use a track called 'BLAH!'.
- *structure* (hypothesis): Archival speech audio -> modern Singapore skyline (then-vs-now) is the implied arc (hypothesis).

**Footage**: National Archives of Singapore (audiovisual) = **unclear**; [CNA / Mediacorp archive clips](https://www.tiktok.com/@channelnewsasia/video/7278876482519272711) = **restricted**; [Singapore Tourism Board / Visit Singapore media](https://www.tiktok.com/@visit_singapore/video/7506092839474924818) = **unclear**

**Scores**: viral 4.8 (over all 6 videos (fewer than 2 from the last 12 months: x0.6): median 1,118,600 views; small-account videos median 119.58x followers (n=4)); repeatability 3.3 (@matthype_editz (709 followers, median 1,891 views, 20% over 100K of 10), @weix7n (13,200 followers, median 43,300 views, 27% over 100K of 22)); competition 7.0 (a few small accounts, one mid-size history account); footage 4.0 (0 permitted / 1 rights-managed / 2 unclear sources cited); automation 8.0 (one famous spoken line ('iron in him') then skyline/archive montage: interview_drop format)

**Risks**: Political figure: Singapore audiences sensitive to mockery; keep tribute tone · Mediacorp footage rights · Meme variants (e.g. Malaysia breakup jokes) can offend

**Concept seeds** (hypothesis):
- 1980 'iron in him' audio over 1965 black-and-white -> Marina Bay drone at the drop
- 1965 tearful independence speech -> 2026 skyline, 'from third world to first'
- Changi / HDB / port timelapses as the 'built brick by brick' montage
- Founders trio: LKY, Goh Keng Swee, S. Rajaratnam title cards on bar lines

<a id="corporate_dystopia_tv"></a>
### 18. Corporate-dystopia TV (Severance, Succession: Mr Milchick, Logan Roy)

`corporate_dystopia_tv` · status **verified** · evidence strong · overall 4.94 (#45 of all) · style `corporate_dystopia` (alt `interview_drop`)

Character and scene edits from Severance (Lumon, Milchick dance) and Succession (Logan/Kendall). Tiny accounts went far past their size: 2.1K followers -> 899K (Severance finale), 1.7K -> 986K (Milchick), 10.5K -> 640K (Logan Roy). Spikes follow season drops (hypothesis).

**Verified evidence** (5 videos, 4 from small accounts; newest 2025-06-10):
- [@realitytvfan1](https://www.tiktok.com/@realitytvfan1/video/7463617793393577262): 986K views on 2K followers (**568.8x**), 118K likes, 23K shares, posted 2025-01-24, 18 s, sound "original sound"
- [@theoffcutau](https://www.tiktok.com/@theoffcutau/video/7484132508376845586): 899K views on 2K followers (**420.38x**), 77K likes, 9K shares, posted 2025-03-21, 17 s, sound "DIM"
- [@cc.stxrk](https://www.tiktok.com/@cc.stxrk/video/7238758119529073921): 640K views on 10K followers (**60.9x**), 53K likes, 4K shares, posted 2023-05-29, 45 s, sound "original sound"
- [@romulusedits](https://www.tiktok.com/@romulusedits/video/7514416031683677470): 160K views on 43K followers (**3.71x**), 20K likes, 2K shares, posted 2025-06-10, 19 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@theoffcutau](https://www.tiktok.com/@theoffcutau) small_outperformer: 2K followers, median 12K views over 30 videos (5.82x), 23% over 100K, 0.6/week, 2025-03-21 to 2026-03-19
- [@realitytvfan1](https://www.tiktok.com/@realitytvfan1) small_outperformer: 2K followers, median 5K views over 30 videos (2.85x), 30% over 100K, 0.6/week, 2025-10-27 to 2026-10-31
- [@cc.stxrk](https://www.tiktok.com/@cc.stxrk) one_hit: 10K followers, median 1.3M views over 6 videos (123.81x), 100% over 100K, 0.0/week, 2022-09-17 to 2025-03-29
- [@romulusedits](https://www.tiktok.com/@romulusedits) small_outperformer: 43K followers, median 113K views over 30 videos (2.61x), 53% over 100K, 2.7/week, 2026-09-08 to 2026-11-26

**Sounds on the top videos** (verified): "original sound" (realitytvfan1); "DIM" (Yves); "original sound" (sns); "original sound" (carolineisediting); "HYPED" (Coolio)

**Researcher notes**:
- *music* (observed): Severance finale edit on 'DIM'; Milchick dance edits on 'HYPED' and Robyn 'Dancing On My Own' (the latter observed in search).
- *text* (observed): Character-name captions ('MR MILKSHAKE', 'L to the OG') with show hashtags.
- *footage* (observed): Lumon office corridors (filmed at Bell Works, Holmdel NJ) are the visual signature.
- *music* (observed): ODESZA's 'Entering Lumon' remix of Theodore Shapiro's score exists as an official sound.

**Footage**: Apple TV+ (Severance) and HBO (Succession) episodes/trailers = **restricted**; [Bell Works (real Lumon building) own-shot b-roll](https://www.tiktok.com/@nashvillewithcaitlin/video/7488705359184432426) = **unclear**

**Scores**: viral 4.8 (over all 5 videos (fewer than 2 from the last 12 months: x0.6): median 639,500 views; small-account videos median 240.64x followers (n=4)); repeatability 4.8 (@romulusedits (43,200 followers, median 112,950 views, 53% over 100K of 30), @realitytvfan1 (1,734 followers, median 4,946 views, 30% over 100K of 30)); competition 5.0 (small accounts land single hits around finales; romulusedits mid-size); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 6.0 (needs the right scenes and lines; series footage restricted)

**Risks**: Studio copyright claims (Apple, HBO) · Audience spikes only around season releases · Overlaps with 'mastermind TV characters' already in DB (Logan Roy)

**Concept seeds** (hypothesis):
- Lumon corridor walk -> MDR screen numbers 'scary' -> drop on the elevator doors
- Milchick 'music dance experience' cut exactly on a phonk beat
- Logan Roy 'I love you, but you're not serious people' -> Waystar boardroom montage
- Corporate-dystopia triad: Lumon, Waystar Royco, Wallace Corp (Blade Runner) title cards

<a id="blade_runner_2049_cyberpunk"></a>
### 19. Blade Runner 2049 / cyberpunk 'literally me' edits

`blade_runner_2049_cyberpunk` · status **verified** · evidence strong · overall 4.44 (#52 of all) · style `corporate_dystopia` (alt `techno_renaissance`)

Gosling-as-K 'literally me' / 'real' edits and cyberpunk schizowave edits. A 1.9K-follower dedicated BR2049 account has three videos at 222K-1M; a 3.1K account hit 150K; a 10.7K military/cyberpunk edit account hit 134K on a Cyberpsychosis edit.

**Verified evidence** (7 videos, 3 from small accounts; newest 2026-10-20):
- [@ryan.gosling193](https://www.tiktok.com/@ryan.gosling193/video/7575886165925039362): 1.0M views on 2K followers (**524.11x**), 144K likes, 15K shares, posted 2025-11-23, 19 s, sound "original sound"
- [@ryan.gosling193](https://www.tiktok.com/@ryan.gosling193/video/7477745136365997335): 497K views on 2K followers (**260.64x**), 56K likes, 6K shares, posted 2025-03-04, 18 s, sound "original sound"
- [@ryan.gosling193](https://www.tiktok.com/@ryan.gosling193/video/7440271981057936662): 222K views on 2K followers (**116.35x**), 30K likes, 2K shares, posted 2024-11-23, 37 s, sound "original sound"
- [@jaidenfed](https://www.tiktok.com/@jaidenfed/video/7685994157885754637): 150K views on 3K followers (**48.04x**), 20K likes, 6K shares, posted 2026-09-16, 34 s, sound "original sound - 6'2jaiden"

**Accounts** (latest videos, all topics):
- [@ryan.gosling193](https://www.tiktok.com/@ryan.gosling193) small_outperformer: 2K followers, median 6K views over 8 videos (3.06x), 38% over 100K, 0.1/week, 2024-11-11 to 2025-11-23
- [@jaidenfed](https://www.tiktok.com/@jaidenfed) small_outperformer: 3K followers, median 14K views over 30 videos (4.47x), 10% over 100K, 0.8/week, 2026-03-10 to 2026-11-22
- [@oldmanbuh](https://www.tiktok.com/@oldmanbuh) one_hit: 11K followers, median 8K views over 30 videos (0.79x), 7% over 100K, 2.1/week, 2026-08-14 to 2026-11-22
- [@yaniksksks](https://www.tiktok.com/@yaniksksks) established: 306K followers, median 14K views over 30 videos (0.05x), 23% over 100K, 2.2/week, 2026-08-05 to 2026-11-10

**Sounds on the top videos** (verified): "original sound" (ryan gosling); "original sound - 6'2jaiden" (6'2jaiden); "original sound - omb" (omb); "оригинальный звук - yaniksksks" (yaniksksks)

**Researcher notes**:
- *text* (observed): One-word ironic captions: 'Real', 'real', 'crazy caption'.
- *music* (observed): Narvent 'Her Eyes' (yaniksksks 1.4M, sound named in caption); VØJ x Narvent 'Memory Reboot (Slowed)' also common.
- *transitions* (observed): Schizowave / After Effects heavy edits (#aftereffects).
- *grade* (hypothesis): Orange-haze Las Vegas and teal-rain LA palettes from the film (hypothesis).

**Footage**: Blade Runner 2049 (Warner Bros / Alcon) film clips = **restricted**; [Real cyberpunk cities (Chongqing etc.)](https://www.tiktok.com/@cityviews888/video/7256777794187693338) = **restricted**

**Scores**: viral 3.8 (over the 3 videos from the last 12 months: median 134,100 views; small-account videos median 12.53x followers (n=3)); repeatability 3.2 (@jaidenfed (3,120 followers, median 13,950 views, 10% over 100K of 30), @ryan.gosling193 (1,908 followers, median 5,843 views, 38% over 100K of 8)); competition 5.0 (a dedicated small account plus scattered film editors); footage 4.0 (0 permitted / 2 rights-managed / 0 unclear sources cited); automation 7.0 (film-clip montage with a strong look; footage restricted)

**Risks**: Studio copyright · 'Literally me' / sigma framing can read as incel-coded; keep it aesthetic · Narvent/phonk music claims

**Concept seeds** (hypothesis):
- K walking through orange Las Vegas haze -> Chongqing neon night (real-world 2049) on the drop
- Joi hologram 'you look lonely' line -> rain cityscape montage
- Wallace Corp as the corporate-dystopia logo reveal (pairs with Severance niche)

<a id="dune_paul_atreides"></a>
### 20. Dune / Paul Atreides edits

`dune_paul_atreides` · status **partial** · evidence weak · overall 3.69 (#59 of all) · style `china_cinematic` (alt `corporate_dystopia`)

Paul Atreides 'SILENCE' / Voice / Lisan al-Gaib scenes as aura edits. arca.cc (49.7K) got 1.1M (22x) and asxmble71 (now 408.1K) 18.9M on its first Paul edit, both 2024; lennyeditss 864.6K in 2025. Hypothesis: Dune: Part Three's release (scheduled for December 2026) should bring a fresh wave.

**Verified evidence** (5 videos, 1 from small accounts; newest 2025-07-15):
- [@asxmble71](https://www.tiktok.com/@asxmble71/video/7355583777567001889): 18.9M views on 408K followers (**46.31x**), 2.1M likes, 60K shares, posted 2024-04-08, 64 s, sound "Originalton"
- [@arca.cc](https://www.tiktok.com/@arca.cc/video/7446465688199318806): 1.1M views on 50K followers (**22.13x**), 188K likes, 19K shares, posted 2024-12-09, 49 s, sound "originalljud"
- [@lennyeditss](https://www.tiktok.com/@lennyeditss/video/7527426315549543702): 865K views on 191K followers (**4.52x**), 105K likes, 5K shares, posted 2025-07-15, 60 s, sound "original sound"
- [@ajmal_vfxedits](https://www.tiktok.com/@ajmal_vfxedits/video/7512026593317948694): 368K views on 224K followers (**1.64x**), 32K likes, 1K shares, posted 2025-06-04, 30 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@arca.cc](https://www.tiktok.com/@arca.cc) one_hit: 50K followers, median 30K views over 30 videos (0.6x), 20% over 100K, 0.7/week, 2026-01-16 to 2026-11-16
- [@asxmble71](https://www.tiktok.com/@asxmble71) established: 408K followers, median 564K views over 30 videos (1.38x), 73% over 100K, 0.4/week, 2025-07-28 to 2026-11-25

**Sounds on the top videos** (verified): "Originalton" (ᗩ𝘀ͥ𝘅ͣ𝗺ͫ𝗯𝗹𝗲𝟳𝟭); "originalljud" (arca); "original sound" (Lenny); "original sound" (𝗔𝗷𝗺𝗮𝗹 𝗩𝗙𝗫 🎬); "original sound" (dzqly)

**Researcher notes**:
- *hook* (observed): The 'SILENCE' Voice moment is the anchor line; 'Wait til the end' captions
- *music* (observed): FE!N (Travis Scott), Yeat 'tell me' slowed + reverb

**Footage**: Dune films (Legendary / Warner Bros.) = **restricted**

**Scores**: viral 3.7 (over all 5 videos (fewer than 2 from the last 12 months: x0.6): median 864,600 views; small-account videos median 22.13x followers (n=1)); repeatability 1.5 (@arca.cc (49,700 followers, median 29,950 views, 20% over 100K of 30)); competition 2.0 (big film-edit accounts dominate around releases); footage 4.0 (0 permitted / 1 rights-managed / 0 unclear sources cited); automation 7.0 (film-clip montage; strong look; footage fully restricted)

**Risks**: Studio claims, especially around a theatrical release · Saturation

**Concept seeds** (hypothesis):
- 'Silence' Voice line cuts the music dead -> drop on the sandworm ride
- Paul's arc in 3 bars: kneel (Part 1) -> SILENCE (Part 2) -> emperor (Part 3)
- Spice-orange grade, letterboxed widescreen window (engine already supports letterbox styles)

## Sports (detail)

<a id="gervonta_davis"></a>
### 1. Gervonta 'Tank' Davis knockout edits

`gervonta_davis` · status **verified** · evidence strong · overall 6.53 (#11 of all) · style `nba` (alt `interview_drop`) · account `combat`

Short (11-32 s) Tank Davis edits (knockouts, training) are the most repeatable boxing niche: yyah1rr has a 434.6K median on 27.8K followers, and several unrelated tiny accounts have 1-4M-view Tank edits (verified).

**Verified evidence** (7 videos, 5 from small accounts; newest 2026-11-09):
- [@natediazedits6](https://www.tiktok.com/@natediazedits6/video/7655812560469462286): 3.9M views on 2K followers (**1793.93x**), 511K likes, 6K shares, posted 2026-06-26, 32 s, sound "original sound"
- [@yyah1rr](https://www.tiktok.com/@yyah1rr/video/7700785906348821773): 2.8M views on 28K followers (**100.72x**), 510K likes, 22K shares, posted 2026-10-26, 16 s, sound "original sound"
- [@notoriousss4life](https://www.tiktok.com/@notoriousss4life/video/7706233064975863041): 1.2M views on 17K followers (**69.36x**), 170K likes, 7K shares, posted 2026-11-09, 19 s, sound "original sound"
- [@yyah1rr](https://www.tiktok.com/@yyah1rr/video/7698998036084706573): 1.8M views on 28K followers (**64.75x**), 286K likes, 10K shares, posted 2026-10-21, 17 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@yyah1rr](https://www.tiktok.com/@yyah1rr) small_outperformer: 28K followers, median 435K views over 30 videos (15.63x), 83% over 100K, 3.8/week, 2026-10-03 to 2026-11-26
- [@natediazedits6](https://www.tiktok.com/@natediazedits6) one_hit: 2K followers, median 4K views over 18 videos (1.92x), 6% over 100K, 0.8/week, 2026-06-16 to 2026-11-27
- [@notoriousss4life](https://www.tiktok.com/@notoriousss4life) small_outperformer: 17K followers, median 86K views over 30 videos (4.99x), 43% over 100K, 9.3/week, 2026-11-05 to 2026-11-27
- [@lnf.fx](https://www.tiktok.com/@lnf.fx) established: 104K followers, median 19K views over 30 videos (0.18x), 13% over 100K, 2.0/week, 2026-07-25 to 2026-11-06

**Sounds on the top videos** (verified): "original sound" (𝒴💫); "original sound" (NateDiazEdits6); "original sound" (𝑁𝑂𝑇𝑂𝑅𝐼𝑂𝑈𝑆); "original sound" (CHRYSTAL); "original sound" (BoxingArchive ♛)

**Researcher notes**:
- *pacing* (observed): very short: yyah1rr's top posts are 14-17 s; other accounts 11-32 s
- *text* (observed): minimal captions: name + one emoji ('Gervonta Tank Davis 💀'), same 5 hashtags every post
- *footage* (observed): training/bag-work clips perform as well as fights ('Tank Davis Training' 4.5M)
- *music* (observed): user's reference (boxing_hub40 Tank edit) has no Shazam match: likely a slowed/edited remix

**Footage**: [Boxing broadcasters / promoters (DAZN, PBC, Matchroom, Ring Magazine)](https://www.tiktok.com/@sulik_boxing/video/7695017401234017568) = **restricted**; [Wikimedia Commons: Category:Videos of boxing (1890s-1910 fight films)](https://commons.wikimedia.org/wiki/Category:Videos_of_boxing) = **permitted**

**Scores**: viral 8.2 (over the 6 videos from the last 12 months: median 2,300,000 views; small-account videos median 69.36x followers (n=5)); repeatability 7.1 (@yyah1rr (27,800 followers, median 434,600 views, 83% over 100K of 30), @notoriousss4life (17,300 followers, median 86,350 views, 43% over 100K of 30)); competition 5.0 (many small editors; one posts Tank 4x a week with a 15x median); footage 4.0 (fights are DAZN/PBC rights-managed; permitted Commons boxing films are 1891-1910 only); automation 6.0 (needs knockout moments; slow-mo + flash on the punch; user liked this reference)

**Risks**: broadcaster (PBC/Showtime/Amazon/DAZN) claims · Davis's legal issues: edits glorifying him can draw backlash; keep to boxing · music claims

**Concept seeds** (hypothesis):
- 'Small man, big power': size comparison text, then three one-punch KOs, each on a kick
- Bag-work training montage with the punch sounds as percussion, KO on the drop
- Quote hook ('I'm not here to play') -> Ryan Garcia KO in slow motion

<a id="alex_honnold_free_solo"></a>
### 2. Alex Honnold / free solo climber edits

`alex_honnold_free_solo` · status **verified** · evidence moderate · overall 6.43 (#13 of all) · style `interview_drop` (alt `china_cinematic`) · account `extreme`

Free-solo edits of Honnold (and Dean Potter): calm interview lines, then El Capitan exposure shots on the drop. Two tiny accounts (emc.cc 3.7K, karlsefni_002 2.1K) each have 0.6-1.5M-view Honnold edits in 2026 (verified).

**Verified evidence** (5 videos, 4 from small accounts; newest 2026-11-27):
- [@karlsefni_002](https://www.tiktok.com/@karlsefni_002/video/7682515696378645783): 1.5M views on 2K followers (**699.3x**), 157K likes, 10K shares, posted 2026-09-06, 19 s, sound "original sound"
- [@karlsefni_002](https://www.tiktok.com/@karlsefni_002/video/7682836157104917783): 1.2M views on 2K followers (**559.44x**), 172K likes, 5K shares, posted 2026-09-07, 15 s, sound "original sound"
- [@emc.cc](https://www.tiktok.com/@emc.cc/video/7712645634305559821): 647K views on 4K followers (**177.06x**), 143K likes, 9K shares, posted 2026-11-27, 46 s, sound "original sound"
- [@karlsefni_002](https://www.tiktok.com/@karlsefni_002/video/7689152679708282134): 261K views on 2K followers (**121.72x**), 30K likes, 2K shares, posted 2026-09-24, 19 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@emc.cc](https://www.tiktok.com/@emc.cc) one_hit: 4K followers, median 4K views over 30 videos (0.97x), 7% over 100K, 1.2/week, 2026-05-31 to 2026-11-27
- [@karlsefni_002](https://www.tiktok.com/@karlsefni_002) small_outperformer: 2K followers, median 6K views over 29 videos (2.69x), 24% over 100K, 1.5/week, 2026-06-29 to 2026-11-12

**Sounds on the top videos** (verified): "original sound" (Karlsefni_002); "original sound" (EMC.CC)

**Researcher notes**:
- *structure* (observed): interview line on camera with word captions, then the montage hits on the drop
- *music* (observed): emc.cc reference uses 'I Really Want to Stay at Your House' (Rosa Walton), verified by ref-music chroma match 0.997
- *footage* (observed): adjacent subjects work for the same accounts: Dean Potter, mountaineering/gorpcore

**Footage**: [Free Solo (National Geographic, 2018) and Netflix 'Skyscraper Live' (Taipei 101, Jan 2026)](https://press.nationalgeographic.com/2017/06/06/media-alert-first-video-of-most-dangerous-rope-free-climb-ever/) = **restricted**; [NPS Yosemite stock footage (2009 and 2021 B-roll)](https://www.nps.gov/yose/learn/photosmultimedia/videos.htm) = **permitted**

**Scores**: viral 8.1 (over the 4 videos from the last 12 months: median 730,550 views; small-account videos median 340.58x followers (n=4)); repeatability 2.8 (@karlsefni_002 (2,145 followers, median 5,760 views, 24% over 100K of 29), @emc.cc (3,651 followers, median 3,527 views, 7% over 100K of 30)); competition 8.0 (thin: few dedicated edit accounts); footage 6.0 (NPS Yosemite B-roll public domain for scenery; Free Solo footage restricted); automation 8.0 (interview_drop style exists from the user's emc.cc reference; NPS Yosemite B-roll is public domain)

**Risks**: studio footage (NatGeo, Netflix) claims · death-adjacent subject (Dean Potter died BASE flying): keep it respectful

**Concept seeds** (hypothesis):
- Honnold 'I don't feel fear' interview line -> Boulder Problem crux on the drop
- Taipei 101: city-scale exposure, floor counter on screen, top-out on the last beat
- Dean Potter tribute: slackline silhouettes, quiet song, no crash footage
- NPS public-domain El Capitan B-roll as establishing shots (permitted)

<a id="lewis_hamilton"></a>
### 3. Lewis Hamilton GOAT / Ferrari-era edits

`lewis_hamilton` · status **verified** · evidence strong · overall 6.20 (#17 of all) · style `nba` (alt `interview_drop`) · account `f1`

'THE greatest driver' tribute edits mixing his Mercedes title years with the Ferrari era; small editors get 50-350x their followers on single posts (verified). Hypothesis: nostalgia for 2016-2020 plus Ferrari-era doubt makes emotional 'he is still the greatest' edits share well.

**Verified evidence** (4 videos, 3 from small accounts; newest 2026-10-04):
- [@bela.films](https://www.tiktok.com/@bela.films/video/7389468552807451934): 5.7M views on 16K followers (**349.69x**), 877K likes, 60K shares, posted 2024-07-09, 20 s, sound "original sound"
- [@pilo.f1](https://www.tiktok.com/@pilo.f1/video/7627078704417525025): 912K views on 9K followers (**97.43x**), 134K likes, 10K shares, posted 2026-04-10, 17 s, sound "original sound"
- [@pilo.f1](https://www.tiktok.com/@pilo.f1/video/7692791038808722721): 677K views on 9K followers (**72.33x**), 111K likes, 7K shares, posted 2026-10-04, 17 s, sound "original sound"
- [@_mc.44_](https://www.tiktok.com/@_mc.44_/video/7636506518241709334): 1.4M views on 27K followers (**51.66x**), 222K likes, 18K shares, posted 2026-05-05, 60 s, sound "son original"

**Accounts** (latest videos, all topics):
- [@pilo.f1](https://www.tiktok.com/@pilo.f1) small_outperformer: 9K followers, median 170K views over 30 videos (18.2x), 63% over 100K, 0.8/week, 2026-02-20 to 2026-11-25
- [@_mc.44_](https://www.tiktok.com/@_mc.44_) small_outperformer: 27K followers, median 161K views over 30 videos (5.96x), 60% over 100K, 0.9/week, 2026-04-06 to 2026-11-27
- [@bela.films](https://www.tiktok.com/@bela.films) one_hit: 16K followers, median 914K views over 5 videos (56.1x), 80% over 100K, 0.1/week, 2024-07-09 to 2026-03-06

**Sounds on the top videos** (verified): "original sound" (𝐏𝐈𝐋𝐎); "original sound" (bela.films); "son original" (𝐌𝐂𝟒𝟒)

**Researcher notes**:
- *music* (observed): pilo.f1 builds a series around one song ('Lewis Hamilton X Worry', 'Worry Version 2')
- *structure* (observed): pole-lap edits ('His pole laps are so satisfying'): one qualifying lap cut to the beat
- *hook* (observed): team-radio quote as the opening line ('Hey, wake ur ass up', 2016 era)
- *grade* (hypothesis): bela.films (5.7M on 16K followers) is a VFX/marketing editor: polished compositing rather than raw clips

**Footage**: [Formula 1 (FOM) broadcast / F1 TV / official social footage](https://www.formula1.com/en/toolbar/guidelines.html) = **restricted**; [Team media sites (e.g. Mercedes-Benz media / Mercedes-AMG F1)](https://media.mercedes-benz.com/en/article/1af834e6-efcd-409c-892b-a1155c95f9ea) = **unclear**; [Wikimedia Commons: Category:Videos of Formula One](https://commons.wikimedia.org/wiki/Category:Videos_of_Formula_One) = **permitted**

**Scores**: viral 7.4 (over the 3 videos from the last 12 months: median 912,000 views; small-account videos median 72.33x followers (n=3)); repeatability 7.1 (@pilo.f1 (9,361 followers, median 170,350 views, 63% over 100K of 30), @_mc.44_ (27,100 followers, median 161,450 views, 60% over 100K of 30)); competition 4.0 (many fan editors; the same multi-driver accounts); footage 4.0 (FOM broadcast footage is rights-managed (F1 guidelines forbid copying); the permitted Commons F1 video category is tiny); automation 6.0 (race and interview moments from restricted broadcasts)

**Risks**: FOM claims · music claims · fan wars

**Concept seeds** (hypothesis):
- Seven titles in 20 s: one shot per title year, each landing on a downbeat, ending on the Ferrari red reveal
- Pole-lap edit: one full qualifying lap, sector times as on-screen text, cut on kicks
- 'Still I rise' quote -> drop on his first Ferrari podium celebration

<a id="max_verstappen"></a>
### 4. Max Verstappen aura edits

`max_verstappen` · status **verified** · evidence strong · overall 6.12 (#18 of all) · style `nba` (alt `interview_drop`) · account `f1`

Short (15-35 s) Verstappen edits: interview line or radio message, then race/onboard footage on the beat. Several different small accounts get 10-170x their followers on Verstappen posts in 2026 (verified). Hypothesis: the 2026 'Max struggles / mad Max returns' storyline gives fresh hooks every race weekend.

**Verified evidence** (6 videos, 5 from small accounts; newest 2026-11-22):
- [@pilo.f1](https://www.tiktok.com/@pilo.f1/video/7710961913596808480): 1.6M views on 9K followers (**170.92x**), 307K likes, 32K shares, posted 2026-11-22, 24 s, sound "original sound"
- [@_mc.44_](https://www.tiktok.com/@_mc.44_/video/7675152975307771168): 2.0M views on 27K followers (**73.8x**), 381K likes, 35K shares, posted 2026-08-17, 35 s, sound "son original"
- [@pilo.f1](https://www.tiktok.com/@pilo.f1/video/7617061907291278624): 633K views on 9K followers (**67.66x**), 125K likes, 11K shares, posted 2026-03-14, 15 s, sound "original sound"
- [@sarstappen](https://www.tiktok.com/@sarstappen/video/7684338968204283156): 175K views on 5K followers (**36.55x**), 44K likes, 3K shares, posted 2026-09-11, 24 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@pilo.f1](https://www.tiktok.com/@pilo.f1) small_outperformer: 9K followers, median 170K views over 30 videos (18.2x), 63% over 100K, 0.8/week, 2026-02-20 to 2026-11-25
- [@sarstappen](https://www.tiktok.com/@sarstappen) small_outperformer: 5K followers, median 14K views over 30 videos (3.02x), 10% over 100K, 2.3/week, 2026-08-26 to 2026-11-27
- [@_mc.44_](https://www.tiktok.com/@_mc.44_) small_outperformer: 27K followers, median 161K views over 30 videos (5.96x), 60% over 100K, 0.9/week, 2026-04-06 to 2026-11-27
- [@lestappenbest](https://www.tiktok.com/@lestappenbest) small: 52K followers, median 41K views over 30 videos (0.78x), 13% over 100K, 3.7/week, 2026-09-30 to 2026-11-26

**Sounds on the top videos** (verified): "original sound" (𝐏𝐈𝐋𝐎); "son original" (𝐌𝐂𝟒𝟒); "original sound" (sarah); "original sound" (𝐅𝟏 𝐄𝐃𝐈𝐓𝐒); "original sound" (MCVL)

**Researcher notes**:
- *hook* (observed): opens on a Verstappen interview clip (Las Vegas interview) before the montage
- *structure* (observed): edits are pegged to the current race weekend (China Sprint 2026, Brazil comeback, Singapore pole)
- *music* (observed): every top video uses an 'original sound' uploaded by the editor (a re-uploaded song or remix), so the song title is hidden
- *footage* (observed): editors credit scene packs ('scp @...') and tag each other; footage is broadcast clips collected by scene-pack accounts
- *pacing* (observed): small editors' top posts run 15-35 s; the big account f1edits.ae runs 59 s

**Footage**: [Formula 1 (FOM) broadcast / F1 TV / official social footage](https://www.formula1.com/en/toolbar/guidelines.html) = **restricted**; [Red Bull Content Pool](https://redbullmediahouse.com/en/red-bull-content-pool) = **unclear**; [Team media sites (e.g. Mercedes-Benz media / Mercedes-AMG F1)](https://media.mercedes-benz.com/en/article/1af834e6-efcd-409c-892b-a1155c95f9ea) = **unclear**; [Wikimedia Commons: Category:Videos of Formula One](https://commons.wikimedia.org/wiki/Category:Videos_of_Formula_One) = **permitted**

**Scores**: viral 7.5 (over the 6 videos from the last 12 months: median 1,116,700 views; small-account videos median 67.66x followers (n=5)); repeatability 7.1 (@pilo.f1 (9,361 followers, median 170,350 views, 63% over 100K of 30), @_mc.44_ (27,100 followers, median 161,450 views, 60% over 100K of 30)); competition 3.0 (crowded: f1edits.ae (511K) and many small editors, though small ones still break out); footage 4.0 (FOM broadcast footage is rights-managed (F1 guidelines forbid copying); the permitted Commons F1 video category is tiny); automation 6.0 (needs race moments (overtakes, onboard) from broadcasts within days of each GP)

**Risks**: FOM footage claims/takedowns; F1 guidelines forbid copying video and require a licence for AI use · song claims on re-uploaded 'original sound' audio · fandom toxicity (Max vs Lewis) in comments

**Concept seeds** (hypothesis):
- Post-race reaction edit within 12 h: his team-radio line as the hook, the decisive overtake landing on the drop
- 'Mad Max returns' arc: three seasons of title-clinching moments, slow-mo helmet close-up on the last bar
- Verstappen vs 2026 rookies: older champion stare-down vs young pole-sitter cuts, quote -> drop
- Interview deadpan line ('simply lovely') as a meme hook, then onboard lap on the beat

<a id="oleksandr_usyk"></a>
### 5. Oleksandr Usyk heavyweight edits

`oleksandr_usyk` · status **verified** · evidence moderate · overall 5.92 (#23 of all) · style `nba` · account `combat`

Minimal-caption Usyk edits ('💀', 'USYK VS FURY') by usyk_edit: 43.9K followers, median 1.3M over its last 30 posts, every post over its follower count (verified). Moderate because it is one account posting rarely (0.3/week) and most top posts are 2024-2025.

**Verified evidence** (3 videos, 3 from small accounts; newest 2025-03-26):
- [@usyk_edit](https://www.tiktok.com/@usyk_edit/video/7412637838879001862): 11.5M views on 44K followers (**261.96x**), 1.1M likes, 27K shares, posted 2024-09-09, 19 s, sound "оригинальный звук"
- [@usyk_edit](https://www.tiktok.com/@usyk_edit/video/7485956455099632901): 3.5M views on 44K followers (**79.73x**), 362K likes, 29K shares, posted 2025-03-26, 37 s, sound "оригинальный звук"
- [@usyk_edit](https://www.tiktok.com/@usyk_edit/video/7443711716044655927): 3.3M views on 44K followers (**75.17x**), 349K likes, 52K shares, posted 2024-12-02, 56 s, sound "оригинальный звук"

**Accounts** (latest videos, all topics):
- [@usyk_edit](https://www.tiktok.com/@usyk_edit) small_outperformer: 44K followers, median 1.3M views over 30 videos (29.61x), 93% over 100K, 0.3/week, 2024-08-25 to 2026-06-30

**Sounds on the top videos** (verified): "оригинальный звук" (Usyk edit)

**Researcher notes**:
- *text* (observed): captions are just an emoji and 2-3 hashtags
- *music* (observed): Russian-language 'оригинальный звук' original sounds: re-uploaded audio, title hidden
- *structure* (observed): giant-slayer framing (Usyk vs Fury / Klitschko brothers)

**Footage**: [Boxing broadcasters / promoters (DAZN, PBC, Matchroom, Ring Magazine)](https://www.tiktok.com/@sulik_boxing/video/7695017401234017568) = **restricted**

**Scores**: viral 5.3 (over all 3 videos (fewer than 2 from the last 12 months: x0.6): median 3,500,000 views; small-account videos median 79.73x followers (n=3)); repeatability 7.7 (@usyk_edit (43,900 followers, median 1,300,000 views, 93% over 100K of 30)); competition 6.0 (one dominant small editor, Russian/Ukrainian-language audience); footage 4.0 (0 permitted / 1 rights-managed / 0 unclear sources cited); automation 6.0 (fight moments + interview lines)

**Risks**: broadcaster claims (DAZN/Riyadh Season events) · war/national-identity comments: keep edits about boxing

**Concept seeds** (hypothesis):
- Giant slayer: height/weight text vs each heavyweight, the knockdown on the drop
- Undisputed: four belts appear one per bar
- Cruiserweight -> heavyweight two-act edit

<a id="isle_of_man_tt"></a>
### 6. Isle of Man TT 'deadliest race' edits

`isle_of_man_tt` · status **partial** · evidence moderate · overall 5.90 (#25 of all) · style `nba` (alt `corporate_dystopia`) · account `extreme`

Road-racing edits framed as danger/legend ('The deadliest race on earth', 'Dark side of the TT'); isleofmantt.edits (62K) hit 2.2M and 1.1M in Oct 2026 and tiny kaylanedits_ (1.8K) got 3M (verified). Hypothesis: the danger story is a strong hook outside motorsport fans.

**Verified evidence** (4 videos, 4 from small accounts; newest 2026-10-27):
- [@kaylanedits_](https://www.tiktok.com/@kaylanedits_/video/7608257607005916437): 3.0M views on 2K followers (**1656.54x**), 379K likes, 20K shares, posted 2026-02-18, 53 s, sound "original sound - Kaylan"
- [@isleofmantt.edits](https://www.tiktok.com/@isleofmantt.edits/video/7695488824528375062): 2.2M views on 62K followers (**35.37x**), 388K likes, 18K shares, posted 2026-10-11, 23 s, sound "original sound"
- [@kaylanedits_](https://www.tiktok.com/@kaylanedits_/video/7660207819425172757): 35K views on 2K followers (**19.44x**), 3K likes, 123 shares, posted 2026-07-08, 39 s, sound "original sound - Kaylan"
- [@isleofmantt.edits](https://www.tiktok.com/@isleofmantt.edits/video/7701439605295418646): 1.1M views on 62K followers (**17.68x**), 176K likes, 7K shares, posted 2026-10-27, 60 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@isleofmantt.edits](https://www.tiktok.com/@isleofmantt.edits) one_hit: 62K followers, median 49K views over 30 videos (0.79x), 23% over 100K, 2.1/week, 2026-08-10 to 2026-11-18
- [@kaylanedits_](https://www.tiktok.com/@kaylanedits_) one_hit: 2K followers, median 35K views over 7 videos (19.44x), 28% over 100K, 0.2/week, 2026-02-18 to 2026-10-20

**Sounds on the top videos** (verified): "original sound - Kaylan" (Kaylan); "original sound" (Isleofmantt.edits)

**Researcher notes**:
- *hook* (observed): danger framing in the caption/title ('The deadliest race on earth', 'Dark side of the TT ☠️')
- *footage* (observed): roadside fly-bys and onboards; editors credit ttracesofficial and roadside filmers
- *music* (observed): a pdr__editz TT edit uses 'Bring Me to Life'

**Footage**: [Isle of Man TT official footage (Isle of Man Department for Enterprise)](https://iom-tt-races-2022.s3.eu-west-1.amazonaws.com/competitor-media-policy-v1-7.pdf) = **restricted**

**Scores**: viral 7.0 (over the 4 videos from the last 12 months: median 1,650,000 views; small-account videos median 27.41x followers (n=4)); repeatability 3.6 (@kaylanedits_ (1,811 followers, median 35,200 views, 28% over 100K of 7), @isleofmantt.edits (62,200 followers, median 48,900 views, 23% over 100K of 30)); competition 7.0 (few dedicated accounts); footage 4.0 (0 permitted / 1 rights-managed / 0 unclear sources cited); automation 8.0 (onboard speed footage is interchangeable: montage-led)

**Risks**: fatalities: the danger angle must not celebrate crashes or deaths · Department for Enterprise footage rights

**Concept seeds** (hypothesis):
- '37.73 miles of public road': speed counter text over roadside fly-bys, each pass on a snare
- Dunlop dynasty: Joey -> Robert -> Michael, archive to modern, quiet ending
- Village-street fly-by POV with house fronts, crowd gasp audio as the hook

<a id="ilia_topuria"></a>
### 7. Ilia Topuria 'El Matador' edits

`ilia_topuria` · status **verified** · evidence strong · overall 5.88 (#26 of all) · style `nba` (alt `interview_drop`) · account `combat`

Topuria knockout / 'pure domination' / rich-lifestyle edits. Three different small-to-mid UFC editors each have 250-550K-view Topuria posts in Oct-Nov 2026 (verified); matadormmx (9.9K followers) has a 243K median. Hypothesis: a Spanish + Georgian dual fanbase plus his trash talk gives both hype and quote hooks.

**Verified evidence** (5 videos, 5 from small accounts; newest 2026-11-12):
- [@matadormmx](https://www.tiktok.com/@matadormmx/video/7692113708142644512): 553K views on 10K followers (**55.77x**), 57K likes, 3K shares, posted 2026-10-02, 24 s, sound "original sound"
- [@notoriousss4life](https://www.tiktok.com/@notoriousss4life/video/7705778535822150919): 553K views on 17K followers (**31.95x**), 74K likes, 4K shares, posted 2026-11-08, 14 s, sound "original sound"
- [@notoriousss4life](https://www.tiktok.com/@notoriousss4life/video/7704617598909959432): 347K views on 17K followers (**20.03x**), 48K likes, 3K shares, posted 2026-11-05, 21 s, sound "original sound"
- [@mmartist.2](https://www.tiktok.com/@mmartist.2/video/7698321514508094751): 478K views on 87K followers (**5.48x**), 44K likes, 2K shares, posted 2026-10-19, 37 s, sound "Never Knew"

**Accounts** (latest videos, all topics):
- [@matadormmx](https://www.tiktok.com/@matadormmx) small_outperformer: 10K followers, median 243K views over 30 videos (24.49x), 83% over 100K, 3.4/week, 2026-09-26 to 2026-11-27
- [@notoriousss4life](https://www.tiktok.com/@notoriousss4life) small_outperformer: 17K followers, median 86K views over 30 videos (4.99x), 43% over 100K, 9.3/week, 2026-11-05 to 2026-11-27
- [@mmartist.2](https://www.tiktok.com/@mmartist.2) one_hit: 87K followers, median 27K views over 30 videos (0.31x), 23% over 100K, 4.9/week, 2026-10-14 to 2026-11-26

**Sounds on the top videos** (verified): "original sound" (𝑁𝑂𝑇𝑂𝑅𝐼𝑂𝑈𝑆); "original sound" (🦔); "Never Knew" (Apex); "SYNTHETIC" (moshc0re)

**Researcher notes**:
- *hook* (observed): quote/captioned-line hooks ('Many many things…', 'How you alive?')
- *music* (observed): mmartist.2 credits named tracks on each edit ('Never Knew', 'SYNTHETIC'); notoriousss4life uses song-title captions ('How deep is your love')
- *text* (observed): Spanish + Georgian flag emoji in captions

**Footage**: [UFC fight footage / UFC Fight Pass](https://www.ufc.com/terms) = **restricted**

**Scores**: viral 5.5 (over the 5 videos from the last 12 months: median 477,500 views; small-account videos median 20.03x followers (n=5)); repeatability 7.3 (@matadormmx (9,907 followers, median 242,650 views, 83% over 100K of 30), @notoriousss4life (17,300 followers, median 86,350 views, 43% over 100K of 30)); competition 6.0 (several small weekly editors, no dominant one); footage 4.0 (0 permitted / 1 rights-managed / 0 unclear sources cited); automation 6.0 (knockout moments + walkouts + press lines)

**Risks**: UFC takedowns · fight outcomes change the narrative fast (a loss kills the 'undefeated' framing)

**Concept seeds** (hypothesis):
- 'Undefeated' counter: each KO adds one to an on-screen record, the last lands on the drop
- Trash-talk press-conference line -> Volkanovski/Holloway KO in slow motion
- Spain + Georgia: two flags, two anthems' swells, walkout to the belt

<a id="lamine_yamal_barcelona"></a>
### 8. Lamine Yamal / new Barcelona edits

`lamine_yamal_barcelona` · status **verified** · evidence moderate · overall 5.82 (#28 of all) · style `anime` (alt `nba`) · account `football`

Yamal skill/dance edits, often a song mash ('lamine yamal x old town road', 'suave, suavecito'). A 13.6K account got 6.2M and 829.9K on Yamal posts (both Nov 2025); big AE accounts (1omarfx, crannyjr_utd) post him constantly. Caption claims he won the 2026 World Cup (reliquent caption, observed). Hypothesis: the youngest global star, so the audience skews to the TikTok core.

**Verified evidence** (4 videos, 1 from small accounts; newest 2026-10-13):
- [@1k._xtra](https://www.tiktok.com/@1k._xtra/video/7578609851199147278): 6.2M views on 14K followers (**455.88x**), 846K likes, 58K shares, posted 2025-11-30, 17 s, sound "X (feat. Maluma & Ozuna) (Remix)"
- [@1k._xtra](https://www.tiktok.com/@1k._xtra/video/7570408747022011703): 830K views on 14K followers (**61.02x**), 147K likes, 7K shares, posted 2025-11-08, 19 s, sound "original sound"
- [@1omarfx](https://www.tiktok.com/@1omarfx/video/7694573614644989192): 4.7M views on 639K followers (**7.36x**), 633K likes, 31K shares, posted 2026-10-09, 20 s, sound "ABYS5 - Slowed"
- [@crannyjr_utd](https://www.tiktok.com/@crannyjr_utd/video/7696120814474775860): 1.7M views on 302K followers (**5.62x**), 205K likes, 14K shares, posted 2026-10-13, 10 s, sound "original sound - CrannyAE"

**Accounts** (latest videos, all topics):
- [@1k._xtra](https://www.tiktok.com/@1k._xtra) small_outperformer: 14K followers, median 44K views over 30 videos (3.23x), 33% over 100K, 0.4/week, 2025-06-02 to 2026-11-25
- [@1omarfx](https://www.tiktok.com/@1omarfx) established: 639K followers, median 347K views over 30 videos (0.54x), 97% over 100K, 3.2/week, 2026-09-23 to 2026-11-27
- [@crannyjr_utd](https://www.tiktok.com/@crannyjr_utd) established: 302K followers, median 89K views over 30 videos (0.29x), 47% over 100K, 1.8/week, 2026-08-03 to 2026-11-27

**Sounds on the top videos** (verified): "X (feat. Maluma & Ozuna) (Remix)" (Nicky Jam & J Balvin); "original sound" (xtra☆); "ABYS5 - Slowed" (dj Samir & VUTRA); "original sound - CrannyAE" (CrannyAE)

**Researcher notes**:
- *music* (observed): The 6.2M small-account hit uses a reggaeton remix ('X (feat. Maluma & Ozuna) (Remix)', Nicky Jam & J Balvin), not phonk.
- *music* (observed): Big-account Yamal hit uses 'ABYS5 - Slowed'.
- *structure* (observed): Song-mash framing ('x old town road', 'YAMAL X GTA IV') and dance/celebration focus.

**Footage**: Club/league match broadcasts and club social clips = **restricted**; [Wikimedia Commons category: Lamine Yamal](https://commons.wikimedia.org/wiki/Category:Lamine_Yamal) = **unclear**

**Scores**: viral 9.9 (over the 3 videos from the last 12 months: median 4,700,000 views; small-account videos median 455.88x followers (n=1)); repeatability 3.4 (@1k._xtra (13,600 followers, median 43,950 views, 33% over 100K of 30)); competition 2.0 (very crowded at the top (accounts with 300-640K followers)); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 6.0 (skill moments from restricted broadcasts)

**Risks**: Broadcast claims · Minor (born 2007): avoid sexualised or personal-life content · Saturation by big AE editors

**Concept seeds** (hypothesis):
- Yamal x unexpected genre (country, bossa nova) mash, cut on the song's hits (hypothesis)
- 'La Masia' lineage: Messi-era stills -> Yamal clips with matching poses (hypothesis)
- Celebration-only edit: every goal celebration in beat order (hypothesis)

<a id="new_york_knicks_title_era"></a>
### 9. New York Knicks 2026 title era (Brunson, OG Anunoby, MSG)

`new_york_knicks_title_era` · status **verified** · evidence moderate · overall 5.53 (#32 of all) · style `nba` · account `hoops`

Knicks fan edits after the 2026 championship (caption-observed: 'NEW YORK WINS THE CHAMPIONSHIP'). A 17.9K-follower editor got 1M on 'The Greatest Shot In New York Knicks History' and re-posted the same moment four days later (62.6K). Hypothesis: a huge, emotionally invested fanbase that just ended a long drought rewards nostalgia/celebration edits all season.

**Verified evidence** (4 videos, 3 from small accounts; newest 2026-11-23):
- [@swish.cc4](https://www.tiktok.com/@swish.cc4/video/7711299312860400916): 1.0M views on 18K followers (**55.87x**), 178K likes, 5K shares, posted 2026-11-23, 24 s, sound "original sound"
- [@halftime.prod](https://www.tiktok.com/@halftime.prod/video/7651114672543894798): 3.4M views on 203K followers (**16.77x**), 482K likes, 26K shares, posted 2026-06-14, 61 s, sound "Empire State of Mind (Part II) Broken Down [These streets will make you feel brand new]"
- [@swish.cc4](https://www.tiktok.com/@swish.cc4/video/7711258066766843157): 181K views on 18K followers (**10.11x**), 34K likes, 3K shares, posted 2026-11-23, 25 s, sound "original sound"
- [@opp.vfx](https://www.tiktok.com/@opp.vfx/video/7644339292453555486): 88K views on 65K followers (**1.34x**), 9K likes, 921 shares, posted 2026-05-26, 24 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@swish.cc4](https://www.tiktok.com/@swish.cc4) small_outperformer: 18K followers, median 131K views over 30 videos (7.34x), 63% over 100K, 16.5/week, 2026-11-15 to 2026-11-27
- [@opp.vfx](https://www.tiktok.com/@opp.vfx) small_outperformer: 65K followers, median 147K views over 30 videos (2.26x), 70% over 100K, 0.9/week, 2026-03-20 to 2026-11-16
- [@halftime.prod](https://www.tiktok.com/@halftime.prod) established: 203K followers, median 60K views over 30 videos (0.3x), 33% over 100K, 1.3/week, 2026-06-14 to 2026-11-22

**Sounds on the top videos** (verified): "original sound" (swish.cc); "Empire State of Mind (Part II) Broken Down [These streets will make you feel brand new]" (Alicia Keys); "original sound" (opp)

**Researcher notes**:
- *music* (observed): The 3.4M title edit uses Alicia Keys 'Empire State of Mind (Part II) Broken Down' - a city anthem rather than phonk.
- *hook* (observed): Superlative captions ('The Greatest Shot In New York Knicks History') carry the hook; swish.cc4 re-posted the same moment 4 days later.
- *footage* (observed): Courtside-celebrity moments (caption names a celebrity courtside) also travel.

**Footage**: [NBA game footage / NBA.com and league social clips](https://www.nba.com/termsofuse) = **restricted**; [Wikimedia Commons: Videos of basketball](https://commons.wikimedia.org/wiki/Category:Videos_of_basketball) = **unclear**

**Scores**: viral 5.1 (over the 4 videos from the last 12 months: median 590,450 views; small-account videos median 10.11x followers (n=3)); repeatability 6.8 (@swish.cc4 (17,900 followers, median 131,350 views, 63% over 100K of 30), @opp.vfx (65,100 followers, median 147,250 views, 70% over 100K of 30)); competition 5.0 (one big generalist; small editors keep hitting 100K); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 6.0 (needs game moments within days)

**Risks**: NBA footage claims · Commercial anthem tracks (Jay-Z/Alicia Keys) may be muted or claimed off-platform · Recency: title glow fades if the 2026-27 season goes badly

**Concept seeds** (hypothesis):
- Drought-to-parade: archival-looking grade for the losing years, colour snaps back at the title clinch (hypothesis)
- OG Anunoby game-winner told in 3 beats: inbound, release, MSG roar, with crowd-noise riser (hypothesis)
- 'King of New York' Brunson edit with skyline b-roll between plays (hypothesis)

<a id="champions_league_coach_rivalries"></a>
### 10. Coach rivalry nostalgia (Mourinho, Klopp, Guardiola)

`champions_league_coach_rivalries` · status **verified** · evidence strong · overall 5.38 (#33 of all) · style `interview_drop` (alt `nba`) · account `football`

Spanish-language nostalgia edits of Champions League coach rivalries and Real Madrid eras ('Recuerdos de este Duo', 'Nunca puede con el rey', 'Guardiola domado'). A 48.5K account has median 124K (2.56 views/follower); moody.aepp's Mourinho 'The special one' got 182.5K. Hypothesis: touchline reactions and press-conference lines give character beats that player edits lack.

**Verified evidence** (4 videos, 3 from small accounts; newest 2026-11-16):
- [@nkhelios](https://www.tiktok.com/@nkhelios/video/7626465686738636052): 547K views on 48K followers (**11.28x**), 35K likes, 833 shares, posted 2026-04-08, 17 s, sound "sonido original"
- [@nkhelios](https://www.tiktok.com/@nkhelios/video/7616456214494465301): 529K views on 48K followers (**10.91x**), 38K likes, 1K shares, posted 2026-03-12, 82 s, sound "sonido original"
- [@moody.aepp](https://www.tiktok.com/@moody.aepp/video/7708863131799325973): 182K views on 18K followers (**10.14x**), 5K likes, 290 shares, posted 2026-11-16, 22 s, sound "Royal Funk"
- [@nkhelios](https://www.tiktok.com/@nkhelios/video/7535174070162214150): 365K views on 48K followers (**7.53x**), 44K likes, 3K shares, posted 2025-08-05, 52 s, sound "sonido original"

**Accounts** (latest videos, all topics):
- [@nkhelios](https://www.tiktok.com/@nkhelios) small_outperformer: 48K followers, median 124K views over 30 videos (2.56x), 53% over 100K, 0.5/week, 2025-08-05 to 2026-10-26
- [@moody.aepp](https://www.tiktok.com/@moody.aepp) small_outperformer: 18K followers, median 43K views over 30 videos (2.4x), 37% over 100K, 6.2/week, 2026-10-24 to 2026-11-27

**Sounds on the top videos** (verified): "sonido original" (nkhelios); "Royal Funk" (Artefxct)

**Researcher notes**:
- *text* (observed): Short Spanish captions ('Recuerdos', 'Nunca puede con el rey'): Spanish-speaking audience.
- *music* (observed): Mourinho edit uses 'Royal Funk' (Artefxct), captioned FUNK ROYAL (Slowed).
- *structure* (observed): Coach-vs-coach framing (Klopp-Mourinho duo, Guardiola vs Real Madrid) rather than single-player.

**Footage**: Club/league match broadcasts and club social clips = **restricted**; [Wikimedia Commons: Videos of association football](https://commons.wikimedia.org/wiki/Category:Videos_of_association_football) = **unclear**

**Scores**: viral 5.0 (over the 3 videos from the last 12 months: median 529,000 views; small-account videos median 10.91x followers (n=3)); repeatability 4.7 (@nkhelios (48,500 followers, median 124,000 views, 53% over 100K of 30), @moody.aepp (18,000 followers, median 43,150 views, 37% over 100K of 30)); competition 7.0 (one dedicated small account; otherwise one-offs); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 7.0 (press-conference lines + touchline reactions: quote-led)

**Risks**: Broadcast and press-conference footage claims (UEFA/club) · Spanish-language market: captions should match

**Concept seeds** (hypothesis):
- Mourinho 'I am a special one' press line as intro, touchline sprint at Old Trafford on the drop (hypothesis)
- Klopp vs Pep handshake-to-celebration rivalry in 3 eras (hypothesis)
- Ancelotti eyebrow raise as the beat accent across Real Madrid comebacks (hypothesis)

<a id="lebron_james_legacy"></a>
### 11. NBA GOAT legacy (LeBron, Michael Jordan, Kobe)

`lebron_james_legacy` · status **verified** · evidence moderate · overall 5.38 (#34 of all) · style `nba` (alt `interview_drop`) · account `hoops`

LeBron legacy edits around the 2016 3-1 comeback, 'The Block' and the GOAT debate. A 24.9K editor got 1.7M and 1.4M on two LeBron 3-1 edits two weeks apart; into.ball's 'Lebron is the GOAT.' got 2.7M. Hypothesis: GOAT framing is comment bait and his late-career news keeps it current.

**Verified evidence** (6 videos, 3 from small accounts; newest 2026-10-28):
- [@kpzy.hd](https://www.tiktok.com/@kpzy.hd/video/7698457403909475616): 990K views on 1K followers (**766.33x**), 166K likes, 10K shares, posted 2026-10-19, 33 s, sound "original sound"
- [@flxer.editzz](https://www.tiktok.com/@flxer.editzz/video/7696991201383271694): 1.7M views on 25K followers (**68.27x**), 260K likes, 47K shares, posted 2026-10-15, 17 s, sound "original sound"
- [@flxer.editzz](https://www.tiktok.com/@flxer.editzz/video/7701681194554969357): 1.4M views on 25K followers (**56.22x**), 195K likes, 17K shares, posted 2026-10-28, 15 s, sound "original sound"
- [@into.ball](https://www.tiktok.com/@into.ball/video/7503542681767775496): 2.7M views on 62K followers (**43.76x**), 494K likes, 29K shares, posted 2025-05-12, 36 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@flxer.editzz](https://www.tiktok.com/@flxer.editzz) one_hit: 25K followers, median 24K views over 30 videos (0.94x), 23% over 100K, 1.7/week, 2026-07-24 to 2026-11-27
- [@into.ball](https://www.tiktok.com/@into.ball) small_outperformer: 62K followers, median 78K views over 30 videos (1.26x), 40% over 100K, 0.4/week, 2025-05-12 to 2026-11-04
- [@kpzy.hd](https://www.tiktok.com/@kpzy.hd) one_hit: 1K followers, median 856 views over 30 videos (0.66x), 7% over 100K, 5.7/week, 2026-09-29 to 2026-11-05
- [@hoopsme4](https://www.tiktok.com/@hoopsme4) established: 131K followers, median 153K views over 30 videos (1.17x), 56% over 100K, 1.6/week, 2026-05-13 to 2026-09-24

**Sounds on the top videos** (verified): "original sound" (ball.); "original sound" (Will); "original sound" (ᶠᴸˣᴱᴿ); "original sound" (Teepee Edits)

**Researcher notes**:
- *hook* (observed): Confused/meme captions ('I don't even know what this is', 'HOW YOU ALIVE//WTF EDIT') around a famous moment.
- *music* (observed): Sounds are 'original sound' including one credited to another creator ('Teepee Edits'), i.e. reused edit audio.
- *transitions* (observed): flxer.editzz also posts 'shake' and 'headbop' animation edits (Steph Curry animation shake edit 149.2K).
- *text* (observed): Two-to-three word captions ending in a full stop ('MJ's aura.', 'Mamba mentality.', 'MJ -🐐.'): minimal text, footage does the talking.
- *music* (observed): All three use 'original sound'.

**Footage**: [NBA game footage / NBA.com and league social clips](https://www.nba.com/termsofuse) = **restricted**; [Wikimedia Commons: Videos of basketball](https://commons.wikimedia.org/wiki/Category:Videos_of_basketball) = **unclear**

**Scores**: viral 7.7 (over the 3 videos from the last 12 months: median 1,400,000 views; small-account videos median 68.27x followers (n=3)); repeatability 3.1 (@into.ball (61,700 followers, median 78,050 views, 40% over 100K of 30), @flxer.editzz (24,900 followers, median 23,500 views, 23% over 100K of 30)); competition 3.0 (among the most-edited NBA subjects; tiny accounts still land 1M); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 7.0 (evergreen archive highlights; GOAT-debate framing; montage-led)

**Risks**: NBA footage claims · Fan-war comments (GOAT debate) · NBA archive footage claims · Kobe content: the 2020 death is sensitive (into.ball's 'Kobe was innocent' caption shows controversy bait - avoid)

**Concept seeds** (hypothesis):
- 3-1 comeback in 4 sections: down 3-1 (desaturated) -> Game 5/6 -> The Block (freeze + flash) -> 'Cleveland this is for you' (hypothesis)
- Year-by-year LeBron: one clip per season, a beat each, age counter overlay (hypothesis)
- 'The Block' only: the chase-down rebuilt from 3 angles with speed ramps (hypothesis)
- 'The Last Shot' 1998: one play told in 3 bars with crowd-noise build (hypothesis)

<a id="classic_rally_legends"></a>
### 12. Classic rally / Group B legends (Colin McRae, Michèle Mouton)

`classic_rally_legends` · status **verified** · evidence moderate · overall 5.30 (#36 of all) · style `nba` (alt `china_cinematic`) · account `extreme`

Retro rally edits (80s-90s cars, Colin McRae, Michèle Mouton) cut to named dance/house tracks; rallyledit (70.8K followers) had 0.7-3.3M views in Nov 2026 (verified). A second small WRC account (edits.wrc) does not outperform, so the evidence rests on one account.

**Verified evidence** (4 videos, 4 from small accounts; newest 2026-11-12):
- [@rallyledit](https://www.tiktok.com/@rallyledit/video/7705030939293895958): 3.3M views on 71K followers (**46.61x**), 424K likes, 25K shares, posted 2026-11-06, 61 s, sound "No Limit"
- [@edits.wrc](https://www.tiktok.com/@edits.wrc/video/7692710517063912726): 115K views on 3K followers (**33.23x**), 24K likes, 2K shares, posted 2026-10-04, 60 s, sound "son original"
- [@rallyledit](https://www.tiktok.com/@rallyledit/video/7703683926442675478): 1.5M views on 71K followers (**21.19x**), 239K likes, 17K shares, posted 2026-11-02, 63 s, sound "Get a Way (Airplay Mix)"
- [@rallyledit](https://www.tiktok.com/@rallyledit/video/7707335319955328278): 724K views on 71K followers (**10.22x**), 136K likes, 10K shares, posted 2026-11-12, 61 s, sound "No Limit"

**Accounts** (latest videos, all topics):
- [@rallyledit](https://www.tiktok.com/@rallyledit) small_outperformer: 71K followers, median 54K views over 30 videos (0.76x), 37% over 100K, 2.7/week, 2026-09-09 to 2026-11-27
- [@edits.wrc](https://www.tiktok.com/@edits.wrc) one_hit: 3K followers, median 1K views over 30 videos (0.41x), 3% over 100K, 3.5/week, 2026-09-28 to 2026-11-27

**Sounds on the top videos** (verified): "No Limit" (2 Unlimited); "son original" (Info & Edits WRC); "Get a Way (Airplay Mix)" (Maxx)

**Researcher notes**:
- *music* (observed): named songs rather than original sounds: 'No Limit', 'Get a Way (Airplay Mix)', 'Renegade Masta', 'I'm Not Alone (2009 Remaster)': upbeat dance/house, not phonk
- *text* (observed): legend-title captions ('Colin McRae THE BEST', 'Michele Mouton THE QUEEN OF RALLY') with country flags
- *footage* (observed): Group B edits pair footage with hard techno/house (e.g. 'Hear Me' by Square Perception)

**Footage**: [WRC / rally broadcast and archive footage (WRC Promoter, Group B archive holders)](https://www.tiktok.com/@wrc) = **restricted**

**Scores**: viral 6.6 (over the 4 videos from the last 12 months: median 1,111,900 views; small-account videos median 27.21x followers (n=4)); repeatability 2.1 (@rallyledit (70,800 followers, median 54,100 views, 37% over 100K of 30), @edits.wrc (3,461 followers, median 1,408 views, 3% over 100K of 30)); competition 6.0 (one dominant small account; generic car-edit accounts overlap); footage 4.0 (0 permitted / 1 rights-managed / 0 unclear sources cited); automation 8.0 (archive rally footage is interchangeable: montage-led)

**Risks**: archive footage claims · crash footage (Group B fatalities): avoid celebrating fatal crashes

**Concept seeds** (hypothesis):
- Colin McRae 'If in doubt, flat out' quote card -> Subaru jumps on every kick
- Michèle Mouton 1981 San Remo: the only woman to win a WRC round, on-screen year counter
- Group B in 20 s: one car per bar (Quattro, 037, 205 T16, Delta S4)

<a id="kimi_antonelli"></a>
### 13. Kimi Antonelli rise edits (2026 champion per captions)

`kimi_antonelli` · status **partial** · evidence moderate · overall 5.29 (#37 of all) · style `nba` · account `f1`

Edits celebrating Antonelli; a _mc.44_ caption calls him 'the youngest ever champion of THE WORLD' (observed, not independently checked). A new young champion is a fresh subject with fewer established editors (hypothesis).

**Verified evidence** (2 videos, 2 from small accounts; newest 2026-11-04):
- [@_mc.44_](https://www.tiktok.com/@_mc.44_/video/7704310560879398177): 1.1M views on 27K followers (**40.59x**), 230K likes, 22K shares, posted 2026-11-04, 60 s, sound "son original"
- [@lestappenbest](https://www.tiktok.com/@lestappenbest/video/7703689355063299361): 237K views on 52K followers (**4.52x**), 49K likes, 3K shares, posted 2026-11-02, 20 s, sound "Originalton"

**Accounts** (latest videos, all topics):
- [@_mc.44_](https://www.tiktok.com/@_mc.44_) small_outperformer: 27K followers, median 161K views over 30 videos (5.96x), 60% over 100K, 0.9/week, 2026-04-06 to 2026-11-27
- [@lestappenbest](https://www.tiktok.com/@lestappenbest) small: 52K followers, median 41K views over 30 videos (0.78x), 13% over 100K, 3.7/week, 2026-09-30 to 2026-11-26

**Sounds on the top videos** (verified): "son original" (𝐌𝐂𝟒𝟒); "Originalton" (MCVL)

**Researcher notes**:
- *text* (observed): Italian-flag hook text ('FORZA KIMI')
- *footage* (observed): editors borrow from each other ('ib: le @UFUK' = inspired by)

**Footage**: [Formula 1 (FOM) broadcast / F1 TV / official social footage](https://www.formula1.com/en/toolbar/guidelines.html) = **restricted**; [Team media sites (e.g. Mercedes-Benz media / Mercedes-AMG F1)](https://media.mercedes-benz.com/en/article/1af834e6-efcd-409c-892b-a1155c95f9ea) = **unclear**

**Scores**: viral 5.9 (over the 2 videos from the last 12 months: median 668,550 views; small-account videos median 22.55x followers (n=2)); repeatability 4.1 (@_mc.44_ (27,100 followers, median 161,450 views, 60% over 100K of 30), @lestappenbest (52,400 followers, median 40,800 views, 13% over 100K of 30)); competition 7.0 (no dedicated small Antonelli editor found (early-mover room)); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 6.0 (race moments from restricted broadcasts)

**Risks**: FOM claims · title claim comes from a fan caption; verify before using it on screen

**Concept seeds** (hypothesis):
- Teen karting -> F1 champion in 20 s, age counter as on-screen text
- 'The seat': Hamilton leaves Mercedes -> Antonelli inherits it -> title, three acts
- Italian anthem swell as the drop over the championship-winning finish

<a id="victor_wembanyama_alien"></a>
### 14. Victor Wembanyama 'alien' aura edits (Spurs)

`victor_wembanyama_alien` · status **verified** · evidence strong · overall 5.28 (#38 of all) · style `nba` · account `hoops`

Edits framing Wembanyama as an alien / supervillain (Dr Doom, 'new york's villain', 'WEMBY IS AN ALIEN'). Four different small/mid NBA editors each got 100K-1.1M on a Wemby post in 2026. Hypothesis: his unreal proportions make the 'not human' framing self-evident in one shot, and each 50-point game / Finals run gives a fresh news peg.

**Verified evidence** (5 videos, 5 from small accounts; newest 2026-11-24):
- [@lividprodz](https://www.tiktok.com/@lividprodz/video/7711778324170804511): 906K views on 11K followers (**80.85x**), 164K likes, 20K shares, posted 2026-11-24, 24 s, sound "original sound"
- [@opp.vfx](https://www.tiktok.com/@opp.vfx/video/7649835959306964254): 1.1M views on 65K followers (**16.9x**), 155K likes, 10K shares, posted 2026-06-10, 34 s, sound "original sound"
- [@swish.cc4](https://www.tiktok.com/@swish.cc4/video/7708318730236759316): 262K views on 18K followers (**14.63x**), 35K likes, 3K shares, posted 2026-11-15, 33 s, sound "original sound"
- [@swish.cc4](https://www.tiktok.com/@swish.cc4/video/7710848690012851476): 122K views on 18K followers (**6.84x**), 20K likes, 1K shares, posted 2026-11-22, 19 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@lividprodz](https://www.tiktok.com/@lividprodz) one_hit: 11K followers, median 11K views over 30 videos (0.94x), 13% over 100K, 2.9/week, 2026-09-17 to 2026-11-28
- [@swish.cc4](https://www.tiktok.com/@swish.cc4) small_outperformer: 18K followers, median 131K views over 30 videos (7.34x), 63% over 100K, 16.5/week, 2026-11-15 to 2026-11-27
- [@opp.vfx](https://www.tiktok.com/@opp.vfx) small_outperformer: 65K followers, median 147K views over 30 videos (2.26x), 70% over 100K, 0.9/week, 2026-03-20 to 2026-11-16
- [@into.ball](https://www.tiktok.com/@into.ball) small_outperformer: 62K followers, median 78K views over 30 videos (1.26x), 40% over 100K, 0.4/week, 2025-05-12 to 2026-11-04

**Sounds on the top videos** (verified): "original sound" (swish.cc); "original sound" (𝑳𝑰𝑽𝑰𝑫); "original sound" (opp); "original sound" (ball.)

**Researcher notes**:
- *hook* (observed): Captions frame him as non-human or a villain: 'WEMBY IS AN ALIEN', 'new york's villain', 'Victor Wembanyama X Victor Von Doom'.
- *music* (observed): All probed Wemby videos use 'original sound' (editor-cut audio), so the track is not identifiable from metadata.
- *structure* (observed): into.ball uses a classic-song frame ('My Way - Victor Wembanyama', Frank Sinatra tag): old crooner over modern highlights.
- *footage* (observed): Cross-over with movie villains (Dr Doom / Avengers Doomsday trailer) piggybacks on film hype.
- *pacing* (hypothesis): Short (about 20 s) news-peg edits posted within a day of the game.

**Footage**: [NBA game footage / NBA.com and league social clips](https://www.nba.com/termsofuse) = **restricted**; [Wikimedia Commons category: Victor Wembanyama](https://commons.wikimedia.org/wiki/Category:Victor_Wembanyama) = **unclear**; [Wikimedia Commons: Videos of basketball](https://commons.wikimedia.org/wiki/Category:Videos_of_basketball) = **unclear**

**Scores**: viral 4.6 (over the 5 videos from the last 12 months: median 261,900 views; small-account videos median 14.63x followers (n=5)); repeatability 6.8 (@swish.cc4 (17,900 followers, median 131,350 views, 63% over 100K of 30), @opp.vfx (65,100 followers, median 147,250 views, 70% over 100K of 30)); competition 4.0 (4+ small/mid editors plus big NBA aura accounts); footage 4.0 (0 permitted / 1 rights-managed / 2 unclear sources cited); automation 6.0 (needs highlight moments (blocks, threes) from restricted broadcasts)

**Risks**: NBA broadcast footage: claims/takedowns · Music claims if a commercial track is used instead of 'original sound' · News-peg format needs fast turnaround after games

**Concept seeds** (hypothesis):
- 'Not from this planet': Wemby blocks and step-back threes, cut on every kick, with a slow-zoom 'signal lost' glitch on the drop (hypothesis)
- Villain arc: Spurs-Knicks Finals moments graded cold green, title card 'NEW YORK'S VILLAIN' (hypothesis)
- Scale shots: Wemby next to guards, letterbox, crooner-song intro then phonk drop (hypothesis)
- 50-point night recap within 24 h using a fixed template so only footage changes (hypothesis)

<a id="patrick_mahomes_chiefs"></a>
### 15. Patrick Mahomes / Kansas City Chiefs edits

`patrick_mahomes_chiefs` · status **verified** · evidence moderate · overall 5.27 (#39 of all) · style `nfl` · account `gridiron_ice`

Mahomes throwing-motion and GOAT-debate edits. A 1.5K-follower account got 165.4K and 123.3K on Mahomes edits in 2026; a 17.9K NFL editor got 7M (2024); 44creates (25K) got 394.1K. Hypothesis: his no-look/sidearm throws are inherently 'edit-able' moments and he polarises fans.

**Verified evidence** (4 videos, 2 from small accounts; newest 2026-04-10):
- [@flockkninerss](https://www.tiktok.com/@flockkninerss/video/7408040584729873706): 7.0M views on 18K followers (**391.06x**), 686K likes, 37K shares, posted 2024-08-28, 60 s, sound "original sound"
- [@rxe.motion](https://www.tiktok.com/@rxe.motion/video/7614625105125149966): 165K views on 1K followers (**110.34x**), 13K likes, 886 shares, posted 2026-03-07, 13 s, sound "original sound"
- [@rxe.motion](https://www.tiktok.com/@rxe.motion/video/7627282194175692045): 123K views on 1K followers (**82.25x**), 14K likes, 812 shares, posted 2026-04-10, 22 s, sound "original sound"
- [@44creates](https://www.tiktok.com/@44creates/video/7466547052885904671): 394K views on 25K followers (**15.76x**), 40K likes, 3K shares, posted 2025-02-01, 27 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@rxe.motion](https://www.tiktok.com/@rxe.motion) one_hit: 1K followers, median 3K views over 30 videos (1.95x), 10% over 100K, 0.8/week, 2026-03-02 to 2026-11-11
- [@flockkninerss](https://www.tiktok.com/@flockkninerss) small_outperformer: 18K followers, median 124K views over 30 videos (6.91x), 60% over 100K, 0.2/week, 2024-06-30 to 2026-10-25
- [@44creates](https://www.tiktok.com/@44creates) one_hit: 25K followers, median 20K views over 30 videos (0.8x), 23% over 100K, 0.3/week, 2024-12-17 to 2026-11-22

**Sounds on the top videos** (verified): "original sound" (rxe.motion); "original sound" (M); "original sound" (44creates)

**Researcher notes**:
- *hook* (observed): Debate captions ('Buddy is not the best', 'If Mahomes 3-peats, is he the GOAT?').
- *pacing* (observed): Editor notes quick turnaround ('super easy took me like 30 minutes', 'put it in 2x').
- *music* (observed): All probed videos use 'original sound'.

**Footage**: NFL game broadcasts / NFL and team social clips = **restricted**; [DVIDS (US military public affairs media)](https://www.dvidshub.net/about/copyright) = **permitted**

**Scores**: viral 5.8 (over the 2 videos from the last 12 months: median 144,350 views; small-account videos median 96.3x followers (n=2)); repeatability 4.9 (@flockkninerss (17,900 followers, median 123,750 views, 60% over 100K of 30), @rxe.motion (1,499 followers, median 2,917 views, 10% over 100K of 30)); competition 5.0 (several small NFL editors); footage 4.0 (only broadcasts show the players; the DVIDS source covers flyovers and anthems, not the game); automation 6.0 (highlight moments from restricted broadcasts)

**Risks**: NFL footage claims · Fan polarisation (Chiefs fatigue) cuts both ways

**Concept seeds** (hypothesis):
- Every no-look/sidearm throw, one per beat, ball-tracking zoom (hypothesis)
- '3-peat?' Super Bowl rings as title cards between drives (hypothesis)
- Mahomes vs Josh Allen rivalry split-screen (hypothesis)

<a id="neymar_skills_aep"></a>
### 16. Neymar skills / 'style' edits (After Effects, funk slowed)

`neymar_skills_aep` · status **verified** · evidence moderate · overall 5.13 (#41 of all) · style `anime` (alt `nba`) · account `football`

Skill-highlight edits of Neymar (mostly Barcelona/PSG/Brazil archive) cut to Brazilian funk 'slowed' tracks in an After Effects style. One sub-100K editor (aeibraep, 97.2K) posts almost only Neymar and has median 169K views; the largest football edit in our seeds (reliquent, 64.9M) is also Neymar. Hypothesis: Neymar's flair skills suit beat-synced cuts better than any current player.

**Verified evidence** (4 videos, 2 from small accounts; newest 2026-11-27):
- [@reliquent](https://www.tiktok.com/@reliquent/video/7640135747974073630): 64.9M views on 272K followers (**238.95x**), 11.4M likes, 826K shares, posted 2026-05-15, 20 s, sound "Parado no Bailão"
- [@aeibraep](https://www.tiktok.com/@aeibraep/video/7669442207786601736): 2.0M views on 97K followers (**20.58x**), 344K likes, 27K shares, posted 2026-08-02, 31 s, sound "som original - IBRAEP🇧🇷"
- [@aeibraep](https://www.tiktok.com/@aeibraep/video/7685095151731019029): 853K views on 97K followers (**8.78x**), 129K likes, 12K shares, posted 2026-09-13, 23 s, sound "som original - IBRAEP🇧🇷"
- [@aeibraep](https://www.tiktok.com/@aeibraep/video/7712853196837899541): 698K views on 97K followers (**7.18x**), 180K likes, 18K shares, posted 2026-11-27, 38 s, sound "MALEMO (Slowed)"

**Accounts** (latest videos, all topics):
- [@aeibraep](https://www.tiktok.com/@aeibraep) small_outperformer: 97K followers, median 169K views over 30 videos (1.74x), 63% over 100K, 0.6/week, 2026-01-01 to 2026-11-27
- [@reliquent](https://www.tiktok.com/@reliquent) established: 272K followers, median 2.3M views over 30 videos (8.47x), 93% over 100K, 0.8/week, 2026-03-19 to 2026-11-27
- [@r2e.aep](https://www.tiktok.com/@r2e.aep) established: 360K followers, median 27K views over 30 videos (0.08x), 37% over 100K, 2.5/week, 2026-09-04 to 2026-11-27
- [@1omarfx](https://www.tiktok.com/@1omarfx) established: 639K followers, median 347K views over 30 videos (0.54x), 97% over 100K, 3.2/week, 2026-09-23 to 2026-11-27

**Sounds on the top videos** (verified): "som original - IBRAEP🇧🇷" (IBRAEP🇧🇷); "Parado no Bailão" (MQ I dU ViMtA); "MALEMO (Slowed)" (Zericxxn & Vultury)

**Researcher notes**:
- *music* (observed): Brazilian funk / montagem tracks, usually 'Slowed' (FUNK TAKA, SUNMOMI SLOWED, MALEMO, FUNK MANDALA, SULCO Super Slowed).
- *music* (observed): Top sound on the 64.9M reliquent video is 'Parado no Bailão'.
- *structure* (observed): Named-match framing ('Neymar Vs FC Nantes', 'vs Spain 2013', 'Bilbao 2015') and 'style' variants ('Neymar 2015 style', 'in another style').
- *transitions* (observed): Editors advertise After Effects ('3 months using Ae', '6 months using Ae') and transition edits; anime crossovers (One Piece, Sharingan) recur.

**Footage**: Club/league match broadcasts and club social clips = **restricted**; [Agência Brasil (Brazilian public news agency)](https://agenciabrasil.ebc.com.br/en/about) = **unclear**; [kremlin.ru (2018 FIFA World Cup official events, via Commons)](https://commons.wikimedia.org/wiki/Template:Kremlin.ru/uk) = **permitted**; [Wikimedia Commons: Videos of association football](https://commons.wikimedia.org/wiki/Category:Videos_of_association_football) = **unclear**

**Scores**: viral 6.6 (over the 3 videos from the last 12 months: median 2,000,000 views; small-account videos median 14.68x followers (n=2)); repeatability 4.4 (@aeibraep (97,200 followers, median 169,200 views, 63% over 100K of 30)); competition 3.0 (crowded with big After Effects editors); footage 5.0 (match footage restricted; a few CC-BY 2018 World Cup clips (kremlin.ru via Commons)); automation 5.0 (the 'style' is After Effects transitions the engine doesn't have yet)

**Risks**: Broadcast footage claims · Funk tracks are usually TikTok-library sounds (fine on TikTok, risky elsewhere) · Very competitive craft bar (AE transitions)

**Concept seeds** (hypothesis):
- 'Neymar 2015 style': MSN-era Barcelona skills, one skill per beat, white flash on each nutmeg (hypothesis)
- Neymar vs <one opponent> mini-series: a fixed template per match (hypothesis)
- Santos-to-Brazil career arc in 4 sections matched to the song's build/drop (hypothesis)

<a id="detroit_lions"></a>
### 17. Detroit Lions fan edits (Dan Campbell era)

`detroit_lions` · status **verified** · evidence strong · overall 5.11 (#42 of all) · style `nfl` · account `gridiron_ice`

Team-loyal Lions edits mixing current players with Barry Sanders / Megatron nostalgia, each cut to a rap or rock track (artist tagged in hashtags). A 60.3K Lions-only account has median 66.7K with 1.5M/1.1M hits; a 1K-follower account got 195.8K. Hypothesis: a long-suffering, newly winning fanbase with strong Detroit identity.

**Verified evidence** (4 videos, 4 from small accounts; newest 2026-09-14):
- [@sports.lions.edits](https://www.tiktok.com/@sports.lions.edits/video/7685400565555137805): 196K views on 1K followers (**186.83x**), 27K likes, 2K shares, posted 2026-09-14, 31 s, sound "original sound"
- [@motown.football](https://www.tiktok.com/@motown.football/video/7596442731648503071): 1.5M views on 60K followers (**24.88x**), 181K likes, 4K shares, posted 2026-01-17, 32 s, sound "original sound"
- [@motown.football](https://www.tiktok.com/@motown.football/video/7596717726375087390): 1.1M views on 60K followers (**18.24x**), 179K likes, 22K shares, posted 2026-01-18, 30 s, sound "original sound"
- [@motown.football](https://www.tiktok.com/@motown.football/video/7669563949192334606): 520K views on 60K followers (**8.62x**), 97K likes, 5K shares, posted 2026-08-02, 60 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@motown.football](https://www.tiktok.com/@motown.football) small_outperformer: 60K followers, median 67K views over 30 videos (1.11x), 37% over 100K, 0.7/week, 2025-12-13 to 2026-10-03
- [@sports.lions.edits](https://www.tiktok.com/@sports.lions.edits) small_outperformer: 1K followers, median 3K views over 30 videos (2.86x), 3% over 100K, 0.7/week, 2026-01-20 to 2026-10-27

**Sounds on the top videos** (verified): "original sound" (Motown); "original sound" (sports.lions.edits)

**Researcher notes**:
- *music* (observed): Artist hashtags indicate rap/rock/alt tracks per edit (Incubus, Pink Floyd, The Police, Tool, Type O Negative, Westside Gunn, Carti, J. Cole).
- *structure* (observed): Nostalgia hooks ('When 9-8 meant something', Megatron 'Hudson hornet', Barry Sanders 'Hit the a gap') alongside current stars.
- *music* (observed): All Lions videos probed report 'original sound'.

**Footage**: NFL game broadcasts / NFL and team social clips = **restricted**; [DVIDS (US military public affairs media)](https://www.dvidshub.net/about/copyright) = **permitted**

**Scores**: viral 6.1 (over the 4 videos from the last 12 months: median 809,800 views; small-account videos median 21.56x followers (n=4)); repeatability 3.5 (@sports.lions.edits (1,048 followers, median 2,994 views, 3% over 100K of 30), @motown.football (60,300 followers, median 66,650 views, 37% over 100K of 30)); competition 6.0 (two small Lions-dedicated accounts; no big Lions editor surfaced); footage 4.0 (only broadcasts show the players; the DVIDS source covers flyovers and anthems, not the game); automation 6.0 (game moments + Dan Campbell press lines)

**Risks**: NFL footage claims · Commercial music (rock/rap tracks) claims · Mood swings with team results

**Concept seeds** (hypothesis):
- Barry Sanders -> Jahmyr Gibbs: same cut, two eras, side-by-side on the beat (hypothesis)
- Dan Campbell press-conference line as the intro, hard cut to a defensive highlight drop (hypothesis)
- 'When 9-8 meant something': lean-years archive grade -> current playoff colour (hypothesis)

<a id="charles_leclerc"></a>
### 18. Charles Leclerc fan edits (Ferrari heartthrob)

`charles_leclerc` · status **verified** · evidence moderate · overall 5.09 (#43 of all) · style `anime` (alt `nba`) · account `f1`

Fan-girl leaning Leclerc edits (looks, birthday, 'that water bottle') rather than pure aura; veyroeditz has a 1M median on 14.5K followers (verified), but its posts are 2025 to May 2026 and it is the only small Leclerc editor probed, hence moderate. Note the audience is different from hype edits: softer songs, face close-ups (hypothesis).

**Verified evidence** (4 videos, 4 from small accounts; newest 2025-10-16):
- [@veyroeditz](https://www.tiktok.com/@veyroeditz/video/7540492885293124882): 8.7M views on 14K followers (**600.0x**), 1.1M likes, 162K shares, posted 2025-08-20, 18 s, sound "original sound"
- [@veyroeditz](https://www.tiktok.com/@veyroeditz/video/7561944232974404872): 5.0M views on 14K followers (**344.83x**), 857K likes, 73K shares, posted 2025-10-16, 18 s, sound "original sound"
- [@veyroeditz](https://www.tiktok.com/@veyroeditz/video/7495938952906411270): 3.6M views on 14K followers (**248.28x**), 522K likes, 41K shares, posted 2025-04-22, 21 s, sound "original sound"
- [@bela.films](https://www.tiktok.com/@bela.films/video/7407363386113117483): 914K views on 16K followers (**56.1x**), 146K likes, 13K shares, posted 2024-08-26, 40 s, sound "original sound - Béla David"

**Accounts** (latest videos, all topics):
- [@veyroeditz](https://www.tiktok.com/@veyroeditz) small_outperformer: 14K followers, median 1.0M views over 15 videos (68.97x), 80% over 100K, 0.2/week, 2025-03-19 to 2026-05-19
- [@bela.films](https://www.tiktok.com/@bela.films) one_hit: 16K followers, median 914K views over 5 videos (56.1x), 80% over 100K, 0.1/week, 2024-07-09 to 2026-03-06
- [@f1edits.ae](https://www.tiktok.com/@f1edits.ae) established: 512K followers, median 249K views over 30 videos (0.49x), 77% over 100K, 5.7/week, 2026-10-21 to 2026-11-27

**Sounds on the top videos** (verified): "original sound" (ᴠᴇʏʀᴏᴇᴅɪᴛᴢ); "original sound - Béla David" (bela.films)

**Researcher notes**:
- *text* (observed): lowercase, flirty captions ('how is he so good looking', 'bubblegum') and creator credits ('cc : @16chleclerc')
- *footage* (hypothesis): off-track footage (paddock, interviews, water-bottle moment) matters more than racing
- *pacing* (observed): made in After Effects ('after effects 2026' in bio)

**Footage**: [Formula 1 (FOM) broadcast / F1 TV / official social footage](https://www.formula1.com/en/toolbar/guidelines.html) = **restricted**; [Team media sites (e.g. Mercedes-Benz media / Mercedes-AMG F1)](https://media.mercedes-benz.com/en/article/1af834e6-efcd-409c-892b-a1155c95f9ea) = **unclear**

**Scores**: viral 5.9 (over all 4 videos (fewer than 2 from the last 12 months: x0.6): median 4,300,000 views; small-account videos median 296.56x followers (n=4)); repeatability 5.7 (@veyroeditz (14,500 followers, median 1,000,000 views, 80% over 100K of 15), @bela.films (16,300 followers, median 914,500 views, 80% over 100K of 5)); competition 3.0 (big fan-girl edit community); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 5.0 (fan-girl edits lean on specific candid moments and face shots)

**Risks**: FOM claims · thirst-edit framing may not fit an 'aura' brand · posting cadence of top account is low: hard to tell if a new account can repeat it

**Concept seeds** (hypothesis):
- Monaco home-hero edit: childhood karting photo -> 2024 Monaco win, slow song, slow-mo tears on the drop
- Ferrari tifosi roar edit: Monza crowd audio as the hook, then his win
- 'Birthday month' edit format each October (observed seasonal hook)

<a id="nhl_young_stars_celebrini_bedard"></a>
### 19. NHL young stars: Macklin Celebrini, Connor Bedard, Team Canada juniors

`nhl_young_stars_celebrini_bedard` · status **verified** · evidence strong · overall 4.75 (#47 of all) · style `nfl` (alt `nba`) · account `gridiron_ice`

Fan edits/clips of the NHL's young stars and the World Juniors. Two small hockey accounts (2.5K and 11.2K followers) have repeat 100K+ posts in Sep-Nov 2026 (575.4K on the 2.5K account); a third (prods.mdy, 11.4K) hit 254.7K on a Bedard edit in 2025. Hypothesis: hockey fan-editing is far less saturated than NBA/football, and a young, online fanbase follows these players.

**Verified evidence** (5 videos, 4 from small accounts; newest 2026-11-16):
- [@connorbedardsveeners](https://www.tiktok.com/@connorbedardsveeners/video/7703032299952016670): 575K views on 3K followers (**225.56x**), 74K likes, 40K shares, posted 2026-11-01, 8 s, sound "original sound"
- [@connorbedardsveeners](https://www.tiktok.com/@connorbedardsveeners/video/7684372992620580109): 105K views on 3K followers (**41.16x**), 12K likes, 137 shares, posted 2026-09-11, 9 s, sound "original sound"
- [@prods.mdy](https://www.tiktok.com/@prods.mdy/video/7497855512168385823): 255K views on 11K followers (**22.34x**), 25K likes, 1K shares, posted 2025-04-27, 21 s, sound "original sound"
- [@hockey_prodz2k](https://www.tiktok.com/@hockey_prodz2k/video/7701090930819861812): 155K views on 11K followers (**13.83x**), 19K likes, 1K shares, posted 2026-10-26, 13 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@connorbedardsveeners](https://www.tiktok.com/@connorbedardsveeners) small_outperformer: 3K followers, median 8K views over 30 videos (3.16x), 7% over 100K, 1.9/week, 2026-07-28 to 2026-11-16
- [@hockey_prodz2k](https://www.tiktok.com/@hockey_prodz2k) one_hit: 11K followers, median 19K views over 30 videos (1.7x), 17% over 100K, 4.1/week, 2026-10-07 to 2026-11-27
- [@prods.mdy](https://www.tiktok.com/@prods.mdy) small_outperformer: 11K followers, median 31K views over 27 videos (2.75x), 22% over 100K, 0.4/week, 2025-02-09 to 2026-04-11

**Sounds on the top videos** (verified): "original sound" (Connor Bedard’s Veneers); "original sound" (𝐇𝐨𝐜𝐤𝐞𝐲 𝐩𝐫𝐨𝐝𝐳); "original sound" (〽️d.ʏ)

**Researcher notes**:
- *hook* (observed): Event pegs (World Juniors 'canada for gold', rookie of the year race) and personality moments (warmup discomfort, teammate banter).
- *footage* (hypothesis): Mix of edits and lightly edited fan clips; not all are beat-synced edits.

**Footage**: NHL / broadcaster game footage = **restricted**; [DVIDS (US military public affairs media)](https://www.dvidshub.net/about/copyright) = **permitted**

**Scores**: viral 4.6 (over the 4 videos from the last 12 months: median 144,100 views; small-account videos median 27.49x followers (n=4)); repeatability 3.5 (@connorbedardsveeners (2,551 followers, median 8,070 views, 7% over 100K of 30), @prods.mdy (11,400 followers, median 31,400 views, 22% over 100K of 27)); competition 7.0 (small accounts dominate results; only the official NHL is big); footage 4.0 (only broadcasts show the players; the DVIDS source covers flyovers and anthems, not the game); automation 6.0 (highlight moments from restricted broadcasts)

**Risks**: Broadcast claims · Young players (some under 20): keep it to on-ice content, avoid shipping/romance edits (dalibrinii-style)

**Concept seeds** (hypothesis):
- World Juniors gold run: one goal per beat, Canada red grade, final-whistle freeze (hypothesis)
- Celebrini vs Bedard: 'the one to beat' rivalry split edit (hypothesis)
- Rookie-of-the-year race: stat cards between goals (hypothesis)

<a id="anthony_edwards_ant"></a>
### 20. Anthony Edwards ('Ant-Man') edits

`anthony_edwards_ant` · status **verified** · evidence moderate · overall 4.61 (#50 of all) · style `nba` · account `hoops`

Ant Edwards dunk/trash-talk edits. A 14K account got 6.1M (2025) on an Ant edit; swish.cc4 (17.9K) gets 159-184K on Ant news-peg edits; flxer.editzz about 161K on Ant & Melo. Hypothesis: posterising dunks plus a loud personality give both the highlight and the caption hook.

**Verified evidence** (3 videos, 2 from small accounts; newest 2026-11-19):
- [@rem_ck](https://www.tiktok.com/@rem_ck/video/7482470363327221014): 6.1M views on 14K followers (**435.71x**), 745K likes, 38K shares, posted 2025-03-16, 30 s, sound "original sound"
- [@swish.cc4](https://www.tiktok.com/@swish.cc4/video/7709773408564808961): 184K views on 18K followers (**10.3x**), 33K likes, 2K shares, posted 2026-11-19, 21 s, sound "original sound"
- [@flxer.editzz](https://www.tiktok.com/@flxer.editzz/video/7706304636386299149): 161K views on 25K followers (**6.48x**), 36K likes, 4K shares, posted 2026-11-09, 18 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@swish.cc4](https://www.tiktok.com/@swish.cc4) small_outperformer: 18K followers, median 131K views over 30 videos (7.34x), 63% over 100K, 16.5/week, 2026-11-15 to 2026-11-27
- [@flxer.editzz](https://www.tiktok.com/@flxer.editzz) one_hit: 25K followers, median 24K views over 30 videos (0.94x), 23% over 100K, 1.7/week, 2026-07-24 to 2026-11-27
- [@rem_ck](https://www.tiktok.com/@rem_ck) one_hit: 14K followers, median 2K views over 30 videos (0.15x), 7% over 100K, 0.5/week, 2024-06-16 to 2025-09-22

**Sounds on the top videos** (verified): "original sound" (REM); "original sound" (swish.cc); "original sound" (Rmedy!!)

**Researcher notes**:
- *hook* (observed): Dominance captions ('Anthony Edwards Owns The Denver Nuggets Now', 'Ended John Collins Career With This Dunk').
- *footage* (observed): rem_ck credits a logo-less scene pack ('scp - twizzylogoless'), i.e. editors trade clean broadcast clips.

**Footage**: [NBA game footage / NBA.com and league social clips](https://www.nba.com/termsofuse) = **restricted**; [Wikimedia Commons: Videos of basketball](https://commons.wikimedia.org/wiki/Category:Videos_of_basketball) = **unclear**

**Scores**: viral 3.7 (over the 2 videos from the last 12 months: median 172,900 views; small-account videos median 8.39x followers (n=2)); repeatability 4.8 (@swish.cc4 (17,900 followers, median 131,350 views, 63% over 100K of 30), @flxer.editzz (24,900 followers, median 23,500 views, 23% over 100K of 30)); competition 5.0 (a regular subject for small NBA editors); footage 4.0 (0 permitted / 1 rights-managed / 1 unclear sources cited); automation 6.0 (dunk/quote moments from restricted broadcasts)

**Risks**: NBA footage claims · Scene packs of unknown provenance

**Concept seeds** (hypothesis):
- Poster-dunk countdown, each dunk on a drop with a white flash and shake (hypothesis)
- Ant trash-talk quote as the intro, cut to the dunk on the drop (hypothesis)
- Ant + Ja 'young guards' dunk duel split-screen (hypothesis)

## Unexpected / ironic (detail)

<a id="ottoman_mehter_edits"></a>
### 1. Ottoman / Mehmed II aura on the mehter march

`ottoman_mehter_edits` · status **verified** · evidence strong · overall 6.29 (#14 of all) · style `china_cinematic` (alt `genius`) · account `empire_history`

History aura edits of the Ottoman Empire (Mehmed II, janissaries, 1453) scored with the Ottoman military-band march 'Ceddin Deden' (often slowed + reverb) or phonk versions of it. Verified: a 3.5K-follower history account got 1M on an Ottoman edit with Ceddin Deden, and a 2.7K-follower Turkish account has a median of 46.7K views (17x followers). Hypothesis: Turkish national pride plus Greek/Balkan comment rivalry drives shares.

**Verified evidence** (8 videos, 5 from small accounts; newest 2026-08-11):
- [@halleyumm2](https://www.tiktok.com/@halleyumm2/video/7392182036171132166): 58K views on 49 followers (**1181.63x**), 761 likes, 47 shares, posted 2024-07-16, 21 s, sound "Ceddin Deden"
- [@imperator.caesar](https://www.tiktok.com/@imperator.caesar/video/7596040133510548758): 1.0M views on 3K followers (**288.43x**), 32K likes, 3K shares, posted 2026-01-16, 47 s, sound "suono originale"
- [@b5rkpasha](https://www.tiktok.com/@b5rkpasha/video/7646929577020837141): 585K views on 3K followers (**217.23x**), 35K likes, 6K shares, posted 2026-06-03, 17 s, sound "B5rk - orijinal ses"
- [@b5rkpasha](https://www.tiktok.com/@b5rkpasha/video/7641744376300981511): 576K views on 3K followers (**213.96x**), 32K likes, 9K shares, posted 2026-05-20, 28 s, sound "B5rk - orijinal ses"

**Accounts** (latest videos, all topics):
- [@b5rkpasha](https://www.tiktok.com/@b5rkpasha) small_outperformer: 3K followers, median 47K views over 30 videos (17.32x), 23% over 100K, 1.1/week, 2026-05-07 to 2026-11-23
- [@imperator.caesar](https://www.tiktok.com/@imperator.caesar) small_outperformer: 3K followers, median 18K views over 30 videos (5.15x), 13% over 100K, 0.5/week, 2025-09-05 to 2026-10-18
- [@halleyumm2](https://www.tiktok.com/@halleyumm2) one_hit: 49 followers, median 1K views over 6 videos (22.84x), 0% over 100K, 8.2/week, 2024-07-16 to 2024-07-21
- [@surprisync](https://www.tiktok.com/@surprisync) established: 126K followers, median 97K views over 30 videos (0.77x), 47% over 100K, 1.0/week, 2024-02-08 to 2024-09-05

**Sounds on the top videos** (verified): "B5rk - orijinal ses" (B5rk); "Ceddin Deden" (Serdar Erbaşı); "suono originale" (Augustus II 🦅); "original sound" (Surprisync); "Ceddin Deden" (Yıldıray Gürgen)

**Researcher notes**:
- *music* (observed): Ceddin Deden slowed & reverb is named as the soundtrack of the 1M Ottoman edit.
- *music* (observed): Phonk / bass-boosted remixes of mehter marches and 'Ottoman phonk' tracks are a recognised edit-audio category.
- *footage* (observed): Footage comes from Turkish TV dramas (Kuruluş Osman, Mehmed: Fetihler Sultanı), the Netflix docudrama Rise of Empires: Ottoman, strategy games and Minecraft roleplay servers.
- *hook* (observed): Rivalry framing ('Greek girl edit', 'Why you lost your power venizelos?', 'Crusader army trying to stop Bayezid?') gets the biggest numbers on b5rkpasha.

**Footage**: [Wikimedia Commons: Category:Mehter (videos of the Mehteran band, Topkapı Palace and Istanbul Military Museum shows)](https://commons.wikimedia.org/wiki/Category:Mehter) = **permitted**; [Ceddin Deden (march): melody traditional, likely 17th c.; specific recordings are copyrighted](https://www.tiktok.com/@halleyumm2/video/7392182036171132166) = **unclear**; Turkish TV series / Netflix Rise of Empires: Ottoman = **restricted**

**Scores**: viral 7.9 (over the 5 videos from the last 12 months: median 576,200 views; small-account videos median 213.96x followers (n=5)); repeatability 4.9 (@b5rkpasha (2,693 followers, median 46,650 views, 23% over 100K of 30), @imperator.caesar (3,467 followers, median 17,850 views, 13% over 100K of 30)); competition 4.0 (crowded on the Turkish side, thinner in English); footage 6.0 (Ottoman-era paintings public domain; Mehter videos on Commons; series restricted); automation 7.0 (paintings + series clips over a traditional march; stills-led)

**Risks**: Nationalism: Turkish-Greek-Armenian-Balkan rivalry dominates comments; 'Greek girl' bait and conquest glorification can read as hostile. Avoid mocking other nations, Armenian genocide-era figures (b5rkpasha posts Enver Pasha) and 1453 triumphalism aimed at Greeks. · Footage is mostly copyrighted TV drama; music recordings are claimable. · Overlaps the ironic_mundane slice's history-edit niches (Rome, early-modern armies); here the differentiator is the traditional mehter music.

**Concept seeds** (hypothesis):
- Mehter davul hits as the cut grid: one cut per drum stroke during the march intro, then a phonk Ceddin Deden drop on the janissary charge.
- Commons Mehteran band footage (permitted) intercut with Topkapı architecture: 'the world's oldest military band' aura edit.
- Slowed Ceddin Deden over 1453 maps and cannons, title card 'The day Rome ended' (pair with the Byzantine niche for a two-sided series).

<a id="byzantine_constantinople_chant"></a>
### 2. Byzantine Empire / Fall of Constantinople edits with Byzantine chant

`byzantine_constantinople_chant` · status **verified** · evidence moderate · overall 6.20 (#16 of all) · style `genius` (alt `china_cinematic`) · account `empire_history`

Elegiac edits of Byzantium (fall of Constantinople, Belisarius) with Byzantine/Orthodox chant or neo-Byzantine compositions (Farya Faraji's 'Belisarius'). Verified: a 3.5K-follower account got 1.1M on a Fall of Constantinople edit. Evidence is mostly one account, so repeatability is not established.

**Verified evidence** (4 videos, 2 from small accounts; newest 2026-02-27):
- [@imperator.caesar](https://www.tiktok.com/@imperator.caesar/video/7611614743886908694): 1.1M views on 3K followers (**317.28x**), 69K likes, 4K shares, posted 2026-02-27, 54 s, sound "audio originale"
- [@imperator.caesar](https://www.tiktok.com/@imperator.caesar/video/7559613948165688598): 403K views on 3K followers (**116.21x**), 26K likes, 2K shares, posted 2025-10-10, 29 s, sound "son original - Augustus II 🦅"
- [@imperator.caesar](https://www.tiktok.com/@imperator.caesar/video/7585203664814624003): 252K views on 3K followers (**72.8x**), 16K likes, 238 shares, posted 2025-12-18, 17 s, sound "suono originale"
- [@byzantine.orthodox](https://www.tiktok.com/@byzantine.orthodox/video/7297277560516365601): 52K views on 123K followers (**0.43x**), 6K likes, 172 shares, posted 2023-11-03, 22 s, sound "Originalton"

**Accounts** (latest videos, all topics):
- [@imperator.caesar](https://www.tiktok.com/@imperator.caesar) small_outperformer: 3K followers, median 18K views over 30 videos (5.15x), 13% over 100K, 0.5/week, 2025-09-05 to 2026-10-18
- [@byzantine.orthodox](https://www.tiktok.com/@byzantine.orthodox) established: 123K followers, median 10K views over 30 videos (0.09x), 0% over 100K, 1.7/week, 2026-06-21 to 2026-10-24

**Sounds on the top videos** (verified): "audio originale" (Augustus II 🦅); "son original - Augustus II 🦅" (Augustus II 🦅); "suono originale" (Augustus II 🦅); "Originalton" (Byzantine Orthodox)

**Researcher notes**:
- *music* (observed): 'Belisarius' by Farya Faraji (neo-Byzantine chant with modern instrumentation) is the recurring Byzantine edit song.
- *footage* (observed): imperator.caesar builds edits from game footage (Anno 117) and maps.
- *hook* (observed): Mourning framing ('The saddest day in entire history... Oh Constantinople') outperformed triumphal framing on the same account.

**Footage**: [Anno 117 game footage](https://www.tiktok.com/@imperator.caesar/video/7585203664814624003) = **unclear**; [Wikimedia Commons: Category:Gregorian_chant (Western chant audio; Byzantine chant not checked)](https://commons.wikimedia.org/wiki/Category:Gregorian_chant) = **permitted**

**Scores**: viral 8.0 (over the 2 videos from the last 12 months: median 676,200 views; small-account videos median 195.04x followers (n=2)); repeatability 3.2 (@imperator.caesar (3,467 followers, median 17,850 views, 13% over 100K of 30)); competition 7.0 (small; rides the broader Roman meme); footage 6.0 (Byzantine art public domain; Commons chant audio; game footage unclear); automation 7.0 (paintings/maps + chant; stills-led)

**Risks**: Greek-Turkish rivalry in comments (mirror of the Ottoman niche). · Composer-owned music (Farya Faraji) is claimable.

**Concept seeds** (hypothesis):
- Byzantine chant drone -> silence -> single cannon boom at the cut to the walls (1453).
- Belisarius: a 'last of the Romans' arc in three acts, one per chant phrase.
- Hagia Sophia through the ages (permitted Commons photos) with an Orthodox chant build.

<a id="bird_aura_tuff_edits"></a>
### 3. 'Tuffest bird' seagull / razorbill / pigeon aura edits

`bird_aura_tuff_edits` · status **verified** · evidence moderate · overall 6.00 (#20 of all) · style `nba` (alt `cultural_mashup`) · account `absurd_aura`

Birds given 'tuff' aura treatment (slow-mo stare, rap/phonk drop). Observed: daking069 (4.5K followers) got 14.3M on 'tuffest bird' (seagull + razorbill); txg_euw (6.5K, a League of Legends montage account) got 232K on 'Tuff pigeon doctor aura farming'. Two different small accounts, one hit each. Hypothesis: animals with menacing faces read as 'aura' without context, so the format is cheap and universal.

**Verified evidence** (2 videos, 2 from small accounts; newest 2026-03-04):
- [@daking069](https://www.tiktok.com/@daking069/video/7501514243334868267): 14.3M views on 5K followers (**3152.56x**), 1.4M likes, 223K shares, posted 2025-05-07, 12 s, sound "original sound - wang.audios"
- [@txg_euw](https://www.tiktok.com/@txg_euw/video/7613450322236722454): 232K views on 7K followers (**35.51x**), 22K likes, 2K shares, posted 2026-03-04, 8 s, sound "son original - Tug"

**Accounts** (latest videos, all topics):
- [@daking069](https://www.tiktok.com/@daking069) one_hit: 5K followers, median 746K views over 5 videos (164.55x), 60% over 100K, 0.1/week, 2025-04-24 to 2026-07-16
- [@txg_euw](https://www.tiktok.com/@txg_euw) small_outperformer: 7K followers, median 93K views over 30 videos (14.17x), 43% over 100K, 0.4/week, 2025-06-08 to 2026-10-18

**Sounds on the top videos** (verified): "original sound - wang.audios" (wang.audios); "son original - Tug" (Tug)

**Researcher notes**:
- *hook* (observed): Caption tags #unexpectededit #tuff; audio from an audio-supplier account ('original sound - wang.audios').

**Footage**: Wildlife footage on Wikimedia Commons / own footage = **unclear**

**Scores**: viral 6.0 (over all 2 videos (fewer than 2 from the last 12 months: x0.6): median 7,266,100 views; small-account videos median 1594.04x followers (n=2)); repeatability 5.8 (@txg_euw (6,539 followers, median 92,650 views, 43% over 100K of 30), @daking069 (4,536 followers, median 746,400 views, 60% over 100K of 5)); competition 4.0 (many one-off 'bird aura' posts); footage 5.0 (abundant wildlife clips; CC-licensed ones exist on Commons but licences are per file (not cited)); automation 8.0 (wildlife clips are interchangeable: montage-led)

**Risks**: One-hit evidence per account (daking069 hit is from 2025-05; txg_euw's from 2026-03) · Low risk otherwise

**Concept seeds** (hypothesis):
- Shoebill stork stare-down with bass drop on the bill clack
- 'Birds ranked by aura' with beat-cut tiers
- Seagull stealing chips edited as a heist

<a id="hasidic_jewish_dance_techno"></a>
### 4. Hasidic wedding dance x techno / hardstyle mashups

`hasidic_jewish_dance_techno` · status **verified** · evidence strong · overall 5.95 (#22 of all) · style `cultural_mashup` · account `folk_beats`

Footage of Hasidic men dancing in circles at weddings or Simchat Torah, set to techno, hardstyle or rap ('When tradition meets techno!'). Verified: a 15.3K-follower account got 19.1M, 8.5M and 3.3M on three such videos in October 2023; a 58K Jewish-podcast account got 5.8M in February 2026 on one dance clip. Hypothesis: the ecstatic, synchronized jumping matches a 4/4 kick, so the incongruity looks intentional.

**Verified evidence** (8 videos, 2 from small accounts; newest 2026-08-27):
- [@hammer__78](https://www.tiktok.com/@hammer__78/video/7287151369692237064): 19.1M views on 15K followers (**1248.37x**), 1.0M likes, 254K shares, posted 2023-10-07, 59 s, sound "original sound"
- [@hammer__78](https://www.tiktok.com/@hammer__78/video/7286027683069267218): 8.5M views on 15K followers (**555.56x**), 269K likes, 65K shares, posted 2023-10-04, 19 s, sound "original sound"
- [@hammer__78](https://www.tiktok.com/@hammer__78/video/7289814021056892178): 3.3M views on 15K followers (**215.69x**), 233K likes, 27K shares, posted 2023-10-14, 28 s, sound "original sound"
- [@larpergod69](https://www.tiktok.com/@larpergod69/video/7678520633868799253): 13K views on 105 followers (**124.76x**), 329 likes, 241 shares, posted 2026-08-27, 25 s, sound "BROOKLYNBLOODJUMP!"

**Accounts** (latest videos, all topics):
- [@hammer__78](https://www.tiktok.com/@hammer__78) small_outperformer: 15K followers, median 6K views over 14 videos (0.36x), 36% over 100K, 0.1/week, 2023-10-04 to 2026-08-10
- [@livinglchaim](https://www.tiktok.com/@livinglchaim) one_hit: 58K followers, median 889 views over 30 videos (0.02x), 0% over 100K, 4.7/week, 2026-10-13 to 2026-11-26
- [@larpergod69](https://www.tiktok.com/@larpergod69) small_outperformer: 105 followers, median 811 views over 30 videos (7.72x), 0% over 100K, 12.2/week, 2026-08-26 to 2026-09-12
- [@friedavizel](https://www.tiktok.com/@friedavizel) small: 61K followers, median 20K views over 30 videos (0.33x), 20% over 100K, 5.5/week, 2026-10-20 to 2026-11-27

**Sounds on the top videos** (verified): "original sound" (Hammer 🔨); "original sound" (Living Lchaim); "BROOKLYNBLOODJUMP!" (HARDX & dmitry.rx); "original sound - Frieda Vizel" (Frieda Vizel); "original sound" (DJ WHOO KID)

**Researcher notes**:
- *music* (observed): Techno replaces the klezmer/wedding band audio; hammer__78 uses an original sound (re-dubbed track).
- *music* (observed): Small accounts pair the same footage with hardstyle/jumpstyle tracks ('BROOKLYNBLOODJUMP!').
- *hook* (observed): Search descriptions show a whole 'Jews dancing to X' meme family (Waka Flocka, Rammstein, King Von, techno).

**Footage**: [Wikimedia Commons: Category:Hasidic_Judaism](https://commons.wikimedia.org/wiki/Category:Hasidic_Judaism) = **permitted**; [Wedding/community videos posted by insiders (friedavizel, yochevedgross, livinglchaim)](https://www.tiktok.com/@friedavizel/video/7383896267262348586) = **restricted**

**Scores**: viral 8.9 (over the 2 videos from the last 12 months: median 2,906,550 views; small-account videos median 112.3x followers (n=2)); repeatability 3.5 (@larpergod69 (105 followers, median 811 views, 0% over 100K of 30), @hammer__78 (15,300 followers, median 5,514 views, 36% over 100K of 14)); competition 7.0 (no dedicated small edit account; scattered one-offs); footage 6.0 (1 permitted / 1 rights-managed / 0 unclear sources cited); automation 4.0 (dance timing must be kept; community footage restricted; framing must be affectionate)

**Risks**: Antisemitism risk is high: 'Jews dancing to X' memes attract hateful comments, and larpergod69's captions reference Netanyahu and money ('💵'), which reads as mocking. Only affectionate framing, credit the community, moderate comments. · Real identifiable people at religious events, often filmed without consent; Haredi communities are camera-averse. · Israel-Gaza politics spill into comments.

**Concept seeds** (hypothesis):
- Simchat Torah circle: hold the slow niggun, then the techno kick lands as the circle starts jumping (apex on the jump).
- 'When tradition meets techno' with a Hava Nagila techno arrangement (public-domain melody, own production).
- Insider-narrated version: a community member explains the mitzvah tantz, then the drop (collab, affectionate).

<a id="railfan_train_edits"></a>
### 5. Railfan train edits (Czech/Polish locomotives, Japanese trains, metros)

`railfan_train_edits` · status **verified** · evidence strong · overall 5.91 (#24 of all) · style `china_cinematic` (alt `corporate_dystopia`) · account `machines`

Trainspotters edit their own locomotive footage with Brazilian funk/phonk and 'orbiting' camera effects. Observed: vlakoveyy (19.5K followers, a train conductor who 'makes trains look cooler') has median views close to its follower count with 160K-177K peaks. Adjacent observed hits: aahilnj's TfL strikes video (178.8K on 7.9K followers) and Meester_edits' Amsterdam Centraal metro station edit (1.2M). Hypothesis: transit is a mundane subject with a passionate, pan-European railfan audience.

**Verified evidence** (7 videos, 3 from small accounts; newest 2026-11-26):
- [@vngiabonguyn](https://www.tiktok.com/@vngiabonguyn/video/7641423117109218567): 17K views on 111 followers (**150.45x**), 592 likes, 101 shares, posted 2026-05-19, 17 s, sound "âm thanh gốc - PAU"
- [@ibrahim_d120](https://www.tiktok.com/@ibrahim_d120/video/7676703360480726292): 17K views on 223 followers (**76.68x**), 256 likes, 21 shares, posted 2026-08-22, 24 s, sound "suara asli - 𝐈𝐁𝐑𝟐 🦅"
- [@aahilnj](https://www.tiktok.com/@aahilnj/video/7712597855864622358): 179K views on 8K followers (**22.54x**), 36K likes, 3K shares, posted 2026-11-26, 6 s, sound "suara asli - andi opi"
- [@vlakoveyy](https://www.tiktok.com/@vlakoveyy/video/7507673921295093014): 177K views on 20K followers (**9.06x**), 9K likes, 983 shares, posted 2025-05-23, 14 s, sound "SHAKE IT TO THE MAX (FLY) [REMIX]"

**Accounts** (latest videos, all topics):
- [@vlakoveyy](https://www.tiktok.com/@vlakoveyy) one_hit: 20K followers, median 19K views over 30 videos (0.98x), 7% over 100K, 0.3/week, 2025-02-26 to 2026-11-11
- [@aahilnj](https://www.tiktok.com/@aahilnj) one_hit: 8K followers, median 6K views over 30 videos (0.72x), 3% over 100K, 3.5/week, 2026-09-28 to 2026-11-27
- [@chielmeester](https://www.tiktok.com/@chielmeester) established: 684K followers, median 101K views over 30 videos (0.15x), 50% over 100K, 2.6/week, 2026-09-05 to 2026-11-26
- [@ibrahim_d120](https://www.tiktok.com/@ibrahim_d120) small_outperformer: 223 followers, median 774 views over 8 videos (3.47x), 0% over 100K, 0.5/week, 2026-08-17 to 2026-11-28

**Sounds on the top videos** (verified): "original sound" (𝙫𝙡𝙖𝙠𝙤𝙫𝙚𝙮𝙮🦅); "âm thanh gốc - PAU" (PAU); "suara asli - 𝐈𝐁𝐑𝟐 🦅" (𝐈𝐁𝐑𝟐 🦅); "suara asli - andi opi" (andi opi); "SHAKE IT TO THE MAX (FLY) [REMIX]" (MOLIY & Shenseea & Skillibeng & Silent Addy)

**Researcher notes**:
- *music* (observed): Brazilian funk / phonk (caption: 'train edit x brazilian funk'; top sound 'SHAKE IT TO THE MAX (FLY) [REMIX]').
- *transitions* (observed): 'Orbiting around class 151' implies a 3D orbit/rotation effect around the locomotive.
- *text* (observed): Locomotive class numbers and line names as captions (class 151, class 371, R15) for the railfan in-group.
- *music* (observed): Funk tagged on Japanese locomotive edits (#japantrain #funk).
- *structure* (observed): 'silent speed' framing for the E5 Hayabusa (speed + quietness as the aura).

**Footage**: Self-shot trackside footage = **permitted**; Wikimedia Commons railway videos = **unclear**; Railway operators' press/media libraries (ČD, PKP, TfL) = **unclear**; [Wikimedia Commons Shinkansen categories](https://commons.wikimedia.org/wiki/Category:Hokuriku_Shinkansen) = **permitted**; Japanese railfan YouTube footage (cab views, passing shots) = **restricted**

**Scores**: viral 5.2 (over the 4 videos from the last 12 months: median 97,950 views; small-account videos median 76.68x followers (n=3)); repeatability 3.4 (@vngiabonguyn (111 followers, median 318 views, 0% over 100K of 30), @ibrahim_d120 (223 followers, median 774 views, 0% over 100K of 8)); competition 7.0 (active tags but few high-craft editors); footage 8.0 (2 permitted / 1 rights-managed / 2 unclear sources cited); automation 8.0 (interchangeable trackside footage, montage-led; self-shot is permitted)

**Risks**: Footage supply: needs real train footage (stock libraries are thin for specific classes) · Low risk otherwise · Thin evidence: only 17K-view outliers from sub-300-follower accounts. · Footage mostly from railfans' own videos (claims).

**Concept seeds** (hypothesis):
- Class 151 'orbit' intro -> phonk drop on the horn blast
- Night freight passing at speed, cuts locked to wagon joints
- Shinkansen vs ČD Pendolino 'aura battle' split-screen
- Metro station hyperlapse edited like a heist intro

<a id="lezginka_caucasus_dance"></a>
### 6. Lezginka (Chechen / Dagestani / Caucasus) dance clips and folk-trap remixes

`lezginka_caucasus_dance` · status **verified** · evidence strong · overall 5.83 (#27 of all) · style `cultural_mashup` · account `folk_beats`

Short clips of lezginka dancing (weddings, street circles, diaspora dance groups in Germany/Austria) cut to Caucasus folk tracks or folk-x-trap / jersey remixes. Verified: a 30K-follower dancer (9aka5) gets a median 366K views with 87% of posts over 100K; a Vietnamese compilation account and a 1.4K-follower Vienna dance school also break out. Hypothesis: the dance itself is the hook (speed, eagle arms, knee drops), it reads as 'aura' without any added effects, and Chechen/Caucasus diaspora pride drives shares.

**Verified evidence** (9 videos, 4 from small accounts; newest 2026-11-16):
- [@9aka5](https://www.tiktok.com/@9aka5/video/7474934565216242966): 3.7M views on 30K followers (**122.11x**), 295K likes, 17K shares, posted 2025-02-24, 27 s, sound "Айъа той"
- [@9aka5](https://www.tiktok.com/@9aka5/video/7356919537247259936): 3.4M views on 30K followers (**112.21x**), 245K likes, 14K shares, posted 2024-04-12, 26 s, sound "оригинальный звук"
- [@9aka5](https://www.tiktok.com/@9aka5/video/7553245670434589955): 1.8M views on 30K followers (**59.41x**), 61K likes, 9K shares, posted 2025-09-23, 33 s, sound "origineel geluid"
- [@9aka5](https://www.tiktok.com/@9aka5/video/7659110128196668704): 1.5M views on 30K followers (**49.5x**), 69K likes, 7K shares, posted 2026-07-05, 24 s, sound "origineel geluid"

**Accounts** (latest videos, all topics):
- [@9aka5](https://www.tiktok.com/@9aka5) small_outperformer: 30K followers, median 366K views over 30 videos (12.08x), 87% over 100K, 0.2/week, 2024-04-12 to 2026-10-25
- [@ritm.kavkasa](https://www.tiktok.com/@ritm.kavkasa) small_outperformer: 1K followers, median 9K views over 30 videos (6.2x), 0% over 100K, 0.2/week, 2024-07-07 to 2026-11-25
- [@ufc.tng.hp](https://www.tiktok.com/@ufc.tng.hp) one_hit: 22K followers, median 2K views over 30 videos (0.08x), 3% over 100K, 17.1/week, 2026-11-15 to 2026-11-27
- [@lezginka.kvkz](https://www.tiktok.com/@lezginka.kvkz) established: 307K followers, median 321K views over 30 videos (1.05x), 87% over 100K, 0.2/week, 2024-06-28 to 2026-11-20

**Sounds on the top videos** (verified): "origineel geluid" (ᴄᴀᴜᴄᴀꜱᴜꜱ ᴀᴇꜱᴛʜᴇᴛɪᴄꜱ); "Айъа той" (Макка Межиева); "оригинальный звук" (𝓖𝓐𝓑𝓑𝓐𝓝𝓐); "Originalton" (ritm.kavkasa); "âm thanh gốc - Phố Nhạc Remix" (Phố Nhạc Remix)

**Researcher notes**:
- *music* (observed): Georgian/Chechen folk melodies re-produced as trap remixes ('Acharuli Gandagana - Trap Remix', 'Chechnya - Trap Remix') and even a jersey-club remix ('Maps jersey remix') are the mashup format: traditional melody, modern 808/kick.
- *footage* (hypothesis): Top performers are real dance footage, mostly one continuous phone shot of a circle at a party or rehearsal; little visible editing.
- *hook* (observed): Comment-bait captions in German ('Wie findet ihr es', 'Bin fast hingefallen') and bare emoji; the dance carries the video.
- *structure* (observed): Cross-over angle: Vietnamese account frames Chechen dance with Khamzat Chimaev (UFC) hashtags.

**Footage**: [Wikimedia Commons: Category:Lezginka](https://commons.wikimedia.org/wiki/Category:Lezginka) = **permitted**; [Dancers' own TikTok/Instagram clips (9aka5, ritm.kavkasa)](https://www.tiktok.com/@9aka5) = **restricted**

**Scores**: viral 6.5 (over the 4 videos from the last 12 months: median 675,100 views; small-account videos median 40.75x followers (n=4)); repeatability 6.3 (@9aka5 (30,300 followers, median 366,150 views, 87% over 100K of 30), @ritm.kavkasa (1,380 followers, median 8,552 views, 0% over 100K of 30)); competition 6.0 (one established compilation account; top clips are dancers' own posts); footage 6.0 (1 permitted / 1 rights-managed / 0 unclear sources cited); automation 4.0 (dance timing must be kept; footage is performers' own (restricted))

**Risks**: Real, identifiable private individuals (incl. women at weddings, filmed in a conservative culture): reposting without consent is an ethics and takedown risk. · Chechnya is politically sensitive (Kadyrov regime, war imagery); keep to dance and culture, avoid political symbols. · Remix tracks are commercial releases; music claims possible off-platform.

**Concept seeds** (hypothesis):
- Folk-trap remix: hold on the circle forming for the intro, then cut on every kick when the 808 drops, landing knee-drop and spin moves on downbeats (apex in-points).
- 'Lezginka vs X' tempo battle: one dancer per bar, alternating Chechen, Dagestani, Georgian, Ahiska styles, with title cards.
- Khamzat Chimaev's lezginka -> drop into a montage of wedding circles (fighters x folk).
- Slow-burn: drum (doli) intro in black and white, colour on the accordion melody.

<a id="italian_brainrot_meme_funk"></a>
### 7. Italian brainrot / meme-character funk & aura edits (Tung Tung Sahur, Tralalero, Yara Yara)

`italian_brainrot_meme_funk` · status **verified** · evidence moderate · overall 5.76 (#29 of all) · style `cultural_mashup` (alt `anime`) · account `absurd_aura`

Absurd AI-born meme characters given phonk/funk aura edits or 'funk' songs made from meme audio. Observed: modfypfreaky (11K followers) has a median of ~250K views with several 1M+ posts; 4kuwatchdog's 'Tung Tung Tung Sahur Aura' did 734K on a 3.8K-follower account. Hypothesis: very young audience, the characters are memetic and self-renewing, so the format survives each character's decline.

**Verified evidence** (5 videos, 4 from small accounts; newest 2026-09-07):
- [@modfypfreaky](https://www.tiktok.com/@modfypfreaky/video/7639722186693037332): 3.8M views on 11K followers (**336.28x**), 370K likes, 158K shares, posted 2026-05-14, 18 s, sound "Mi Pan x Yara Yara"
- [@4kuwatchdog](https://www.tiktok.com/@4kuwatchdog/video/7634954790644026655): 734K views on 4K followers (**192.8x**), 89K likes, 85K shares, posted 2026-05-01, 59 s, sound "original sound"
- [@modfypfreaky](https://www.tiktok.com/@modfypfreaky/video/7666796982194818324): 1.7M views on 11K followers (**150.44x**), 95K likes, 34K shares, posted 2026-07-26, 31 s, sound "original sound - modfypfreaky"
- [@modfypfreaky](https://www.tiktok.com/@modfypfreaky/video/7668375980985142548): 929K views on 11K followers (**82.19x**), 137K likes, 56K shares, posted 2026-07-30, 36 s, sound "yumeshipper PHONK"

**Accounts** (latest videos, all topics):
- [@modfypfreaky](https://www.tiktok.com/@modfypfreaky) small_outperformer: 11K followers, median 250K views over 21 videos (22.13x), 71% over 100K, 0.3/week, 2025-06-28 to 2026-10-06
- [@4kuwatchdog](https://www.tiktok.com/@4kuwatchdog) one_hit: 4K followers, median 2K views over 30 videos (0.55x), 17% over 100K, 0.6/week, 2025-11-24 to 2026-11-01
- [@allendo051](https://www.tiktok.com/@allendo051) established: 270K followers, median 39K views over 30 videos (0.14x), 20% over 100K, 2.0/week, 2026-08-10 to 2026-11-21

**Sounds on the top videos** (verified): "Mi Pan x Yara Yara" (modfypfreaky); "original sound" (𝘽 𝙉 𝙂); "original sound - modfypfreaky" (modfypfreaky); "yumeshipper PHONK" (modfypfreaky); "som original" (allen)

**Researcher notes**:
- *music* (observed): modfypfreaky's hits are its own meme-funk tracks ('Mi Pan x Yara Yara', 'Goobydingus Funk', 'YUMEPHONKER'); the edit is the song.
- *text* (observed): Caption style is emoji-stacked (skulls, cold faces) plus character names as hashtags.
- *hook* (observed): '<character> Aura' title format with #satire tag (4kuwatchdog).

**Footage**: Italian brainrot character images/clips (AI-generated by various creators) = **unclear**

**Scores**: viral 8.2 (over the 5 videos from the last 12 months: median 928,700 views; small-account videos median 171.62x followers (n=4)); repeatability 5.0 (@modfypfreaky (11,300 followers, median 250,100 views, 71% over 100K of 21), @4kuwatchdog (3,808 followers, median 2,106 views, 17% over 100K of 30)); competition 2.0 (huge volume, big music and reaction accounts; fast decay); footage 3.0 (AI-generated meme characters with disputed rights; no licence source); automation 7.0 (character images + funk audio: stills-led montage)

**Risks**: Trend decay: individual characters burn out in weeks · Rights to specific AI characters are disputed · Audience skews very young (brand-safety)

**Concept seeds** (hypothesis):
- 'The aura of Tung Tung Tung Sahur': slow-mo walk-in with a phonk drop and freeze-frame title
- Brainrot character tier list where each tier change lands on a downbeat
- Original absurd mascot generated in-engine, given a full cinematic aura intro

<a id="mongolian_throat_singing"></a>
### 8. Mongolian throat singing (khoomei, 'Praise of Chinggis Khaan') and its remixes / memes

`mongolian_throat_singing` · status **partial** · evidence moderate · overall 5.62 (#31 of all) · style `china_cinematic` (alt `cultural_mashup`) · account `folk_beats`

Throat-singing performance clips (often at the Genghis Khan statue complex or on ridges), techno remixes (Ummet Ozcan's 'Mongolian Jingle Bells') and memes that dub throat singing over streamers ('Bobby Khan'). Verified: big performers get 6-22x their followers on top posts (erklen 5.4M on 241K, throatsinger 4.2M on 213K); a 46K clip account got 6.8M on a throat-singing meme. Small dedicated edit accounts were not found.

**Verified evidence** (6 videos, 0 from small accounts; newest 2026-09-29):
- [@4alldadawgs](https://www.tiktok.com/@4alldadawgs/video/7543369679054867734): 6.8M views on 46K followers (**147.51x**), 855K likes, 187K shares, posted 2025-08-27, 20 s, sound "original sound"
- [@erklen](https://www.tiktok.com/@erklen/video/7591178935535160631): 5.4M views on 241K followers (**22.38x**), 538K likes, 68K shares, posted 2026-01-03, 50 s, sound "original sound"
- [@throatsinger](https://www.tiktok.com/@throatsinger/video/7667314590019030294): 4.2M views on 213K followers (**19.76x**), 480K likes, 105K shares, posted 2026-07-27, 42 s, sound "origineel geluid"
- [@throatsinger](https://www.tiktok.com/@throatsinger/video/7608323318600437024): 2.4M views on 213K followers (**11.29x**), 225K likes, 162K shares, posted 2026-02-18, 34 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@4alldadawgs](https://www.tiktok.com/@4alldadawgs) small_outperformer: 46K followers, median 175K views over 30 videos (3.79x), 73% over 100K, 0.6/week, 2025-08-20 to 2026-07-14
- [@erklen](https://www.tiktok.com/@erklen) established: 241K followers, median 7K views over 30 videos (0.03x), 13% over 100K, 2.1/week, 2026-08-16 to 2026-11-26
- [@throatsinger](https://www.tiktok.com/@throatsinger) established: 213K followers, median 12K views over 30 videos (0.06x), 17% over 100K, 3.5/week, 2026-09-28 to 2026-11-26
- [@ummetozcantiktok](https://www.tiktok.com/@ummetozcantiktok) established: 1.7M followers, median 123K views over 30 videos (0.07x), 53% over 100K, 0.7/week, 2026-01-23 to 2026-11-21

**Sounds on the top videos** (verified): "original sound" (Erklen); "original sound" (Bro); "origineel geluid" (Rowan Lee Hartsuiker); "original sound" (Rowan Lee Hartsuiker); "Mongolian Jingle Bells" (Ummet Ozcan)

**Researcher notes**:
- *footage* (observed): Location is part of the hook: Genghis Khan statue complex, windy ridges (Batzorig Vaanchig's famous Bayan-Ölgii clip).
- *music* (observed): Techno x throat singing works at scale (17.9M on a 4/4 remix).
- *hook* (observed): Novelty pairings ('Delay Lama vs Throat singing', 'throat singing chicken') carry the biggest erklen posts.

**Footage**: [Wikimedia Commons: Category:Throat_singing (Khoomei, Alash Ensemble, Yat-Kha, Turan Ensemble subcategories; Drepung monks chanting video)](https://commons.wikimedia.org/wiki/Category:Throat_singing) = **permitted**; [Performers' own videos (Batzorig Vaanchig, The HU official)](https://www.tiktok.com/@throatsinger/video/7608323318600437024) = **restricted**

**Scores**: viral 4.8 (over the 5 videos from the last 12 months: median 4,200,000 views; small-account videos median Nonex followers (n=0)); repeatability 5.5 (@4alldadawgs (46,100 followers, median 174,600 views, 73% over 100K of 30)); competition 7.0 (performers dominate; no small edit account found); footage 6.0 (1 permitted / 1 rights-managed / 0 unclear sources cited); automation 6.0 (steppe/horse footage + throat-singing tracks; performance footage restricted)

**Risks**: Treating sacred/heritage song ('Praise of Chinggis Khaan') as a meme may offend Mongolians; keep it heroic, not comic. · Performer recordings are copyrighted.

**Concept seeds** (hypothesis):
- Steppe horse charge on a throat-singing drone; the kick enters with the morin khuur riff.
- Commons Tuvan/Mongolian ensemble clips + Naadam wrestling/archery: 'the empire still sings'.
- Throat singing x phonk: cut each overtone whistle to a flash.

<a id="aura_of_letter_template"></a>
### 9. 'The Aura of Letter X' template (characters sharing an initial)

`aura_of_letter_template` · status **verified** · evidence moderate · overall 4.95 (#44 of all) · style `anime` · account `absurd_aura`

A subject-agnostic ironic template: every character whose name starts with one letter gets an aura shot, set to Brazilian 'montagem'. Observed: xeditz74 (84K followers) has median 272K views and 10.3M on letter M. Others copy it (e.g. 'Aura of Letter O' with Obama, 'Aura of Letter T' with Tung Tung Sahur). Hypothesis: the list format plus 'who's missing?' comments drive replays and engagement.

**Verified evidence** (2 videos, 2 from small accounts; newest 2025-11-15):
- [@xeditz74](https://www.tiktok.com/@xeditz74/video/7572694025812053270): 10.3M views on 84K followers (**122.62x**), 699K likes, 22K shares, posted 2025-11-14, 24 s, sound "MONTAGEM RUGADA. Unreleased"
- [@xeditz74](https://www.tiktok.com/@xeditz74/video/7573062529279085846): 4.3M views on 84K followers (**51.19x**), 274K likes, 6K shares, posted 2025-11-15, 25 s, sound "MONTAGEM RUGADA. Unreleased"

**Accounts** (latest videos, all topics):
- [@xeditz74](https://www.tiktok.com/@xeditz74) small_outperformer: 84K followers, median 272K views over 30 videos (3.24x), 60% over 100K, 0.6/week, 2025-11-09 to 2026-10-06

**Sounds on the top videos** (verified): "MONTAGEM RUGADA. Unreleased" (cape.)

**Researcher notes**:
- *music* (observed): One sound across the series: 'MONTAGEM RUGADA. Unreleased'.
- *structure* (observed): Numbered parts per letter (Pt.2, Pt.3) and a fixed hashtag set (#PhonkEdit #AuraEdit #SigmaVibes).

**Footage**: Cartoon/anime/film characters = **restricted**

**Scores**: viral 5.5 (over all 2 videos (fewer than 2 from the last 12 months: x0.6): median 7,300,000 views; small-account videos median 86.91x followers (n=2)); repeatability 4.4 (@xeditz74 (84,000 followers, median 272,400 views, 60% over 100K of 30)); competition 4.0 (the creator plus copycats; template peaked late 2025); footage 4.0 (0 permitted / 1 rights-managed / 0 unclear sources cited); automation 6.0 (needs a character set per letter; restricted character footage)

**Risks**: Heavy use of copyrighted characters · Template may be past peak (top hits 2025-11/12)

**Concept seeds** (hypothesis):
- 'Aura of letter N' with only historical figures (Napoleon, Nelson, Nero, Newton): public-domain portraits
- 'Aura of letter C' for companies/mascots (Costco, Clippy, Colonel Sanders)
- Letter series as a recurring weekly format for an ironic account

<a id="pope_leo_xiv_edits"></a>
### 10. Pope Leo XIV aura edits

`pope_leo_xiv_edits` · status **verified** · evidence moderate · overall 4.78 (#46 of all) · style `china_cinematic` (alt `genius`) · account `absurd_aura`

Edits giving the new pope (elected May 2025) sports-star or rapper-style aura: walkout shots, Easter Mass, set to phonk or rap. Observed: noinu.ae's 'brainrot pope' edit got 16.6M (31K followers); baldsbizarreadventure (336 followers) got 1M editing Easter Mass to a Megan Thee Stallion song. Hypothesis: incongruity plus genuine affection from Catholic viewers.

**Verified evidence** (2 videos, 2 from small accounts; newest 2026-04-13):
- [@baldsbizarreadventure](https://www.tiktok.com/@baldsbizarreadventure/video/7628299014403837214): 1.0M views on 336 followers (**2976.19x**), 202K likes, 23K shares, posted 2026-04-13, 23 s, sound "original sound"
- [@noinu.ae](https://www.tiktok.com/@noinu.ae/video/7502884679876496662): 16.6M views on 31K followers (**535.48x**), 893K likes, 186K shares, posted 2025-05-10, 23 s, sound "LOS VOLTAJE"

**Accounts** (latest videos, all topics):
- [@noinu.ae](https://www.tiktok.com/@noinu.ae) one_hit: 31K followers, median 10K views over 29 videos (0.33x), 28% over 100K, 0.5/week, 2025-05-06 to 2026-05-18
- [@baldsbizarreadventure](https://www.tiktok.com/@baldsbizarreadventure) small_outperformer: 336 followers, median 2K views over 20 videos (5.31x), 15% over 100K, 0.4/week, 2025-07-27 to 2026-07-12
- [@icyfrvst](https://www.tiktok.com/@icyfrvst) established: 332K followers, median 49K views over 30 videos (0.15x), 43% over 100K, 0.8/week, 2026-02-20 to 2026-11-18

**Sounds on the top videos** (verified): "original sound" (Bald); "LOS VOLTAJE" (Sayfalse & Yb Wasg'ood & Ariis)

**Researcher notes**:
- *music* (observed): 'LOS VOLTAJE' (Brazilian phonk) on the 16.6M edit.
- *footage* (observed): Easter Mass broadcast footage re-cut to a rap song (title says the edit was 'cleared', i.e. passed copyright).

**Footage**: Vatican Media broadcast footage = **unclear**

**Scores**: viral 6.0 (over all 2 videos (fewer than 2 from the last 12 months: x0.6): median 8,800,000 views; small-account videos median 1755.84x followers (n=2)); repeatability 3.3 (@baldsbizarreadventure (336 followers, median 1,785 views, 15% over 100K of 20), @noinu.ae (31,000 followers, median 10,300 views, 28% over 100K of 29)); competition 5.0 (event-driven; one big hit account); footage 3.0 (Vatican Media footage terms not verified; event coverage is broadcaster-owned); automation 6.0 (event-bound (papal events); respectful framing required)

**Risks**: Religious sensitivity: must be affectionate, never mocking · Event-driven: little evergreen demand · Two small-account hits only, both from accounts that post other fandoms

**Concept seeds** (hypothesis):
- Conclave white smoke as the build, balcony reveal on the drop
- Popemobile entrance edited like an F1 driver walkout
- Pope Leo's Chicago roots: White Sox cap moment as the hook

<a id="chinese_viral_cats_toletole_unclebao"></a>
### 11. Chinese internet cats aura (Tole Tole, Uncle Bao) incl. ironic 'epic war' edits

`chinese_viral_cats_toletole_unclebao` · status **verified** · evidence strong · overall 4.70 (#48 of all) · style `cultural_mashup` (alt `china_cinematic`) · account `absurd_aura`

Fan edits of a small set of named Chinese internet cats (Tole Tole/Mei Mei aka 'Vro', her brother Uncle Bao, Rigby), which first went viral on Douyin. Two registers: cute-to-music edits (liqhtr28, mioumioumioumiaou) and ironic epic edits that cast the cats in medieval-war or horror framing ('INCH BY INCH THE SIEGE TOWER CRAWLS...', 'Fear of Vro #medieval'; toletolefan99). Many very small accounts get 50-560x followers. Hypothesis: a recurring cast of 'characters' with names and lore lets the audience follow storylines, like a fandom.

**Verified evidence** (8 videos, 8 from small accounts; newest 2026-07-16):
- [@liqhtr28](https://www.tiktok.com/@liqhtr28/video/7527797062717459734): 1.6M views on 3K followers (**559.64x**), 310K likes, 59K shares, posted 2025-07-16, 19 s, sound ""
- [@saint_edits42](https://www.tiktok.com/@saint_edits42/video/7663112338312072478): 233K views on 685 followers (**339.85x**), 24K likes, 6K shares, posted 2026-07-16, 17 s, sound "original sound"
- [@liqhtr28](https://www.tiktok.com/@liqhtr28/video/7523589976538287382): 737K views on 3K followers (**257.89x**), 132K likes, 30K shares, posted 2025-07-05, 19 s, sound ""
- [@liqhtr28](https://www.tiktok.com/@liqhtr28/video/7519844986821692694): 338K views on 3K followers (**118.12x**), 38K likes, 9K shares, posted 2025-06-25, 8 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@liqhtr28](https://www.tiktok.com/@liqhtr28) small_outperformer: 3K followers, median 36K views over 24 videos (12.61x), 33% over 100K, 0.3/week, 2024-09-21 to 2026-07-07
- [@saint_edits42](https://www.tiktok.com/@saint_edits42) small_outperformer: 685 followers, median 2K views over 15 videos (2.86x), 13% over 100K, 0.3/week, 2025-11-09 to 2026-09-08
- [@toletolefan99](https://www.tiktok.com/@toletolefan99) small_outperformer: 78K followers, median 174K views over 30 videos (2.23x), 67% over 100K, 2.2/week, 2024-06-13 to 2024-09-17
- [@mioumioumioumiaou](https://www.tiktok.com/@mioumioumioumiaou) small: 38K followers, median 35K views over 30 videos (0.92x), 23% over 100K, 0.5/week, 2025-05-07 to 2026-06-20

**Sounds on the top videos** (verified): "original sound - Vro......" (Vro......); "original sound" (saint); "original sound" (⭐️); "original sound" (Tomodachilife)

**Researcher notes**:
- *structure* (observed): Epic-war framing of cats: all-caps narrative captions written like a war-film trailer, medieval tags.
- *footage* (observed): Some edits are 3D re-creations in Blender rather than the original clips ('Vro Cat Tole Tole Blender 3D Cat Edits').
- *text* (observed): Captions teach the lore (the cat's real name, origin on Douyin, siblings), which may drive saves and shares.
- *music* (hypothesis): First-try edits by tiny accounts already break 700K-1.6M, so music choice seems to matter less than the cast (hypothesis).

**Footage**: [Original owners' Douyin / Xiaohongshu clips (Tole Tole owner named in a caption as tangtang_656)](https://www.tiktok.com/@saint_edits42/video/7663112338312072478) = **restricted**; [Original 3D re-creation (Blender) of the cat characters](https://www.tiktok.com/@toletolefan99/video/7383775079420792096) = **unclear**

**Scores**: viral 4.4 (over all 8 videos (fewer than 2 from the last 12 months: x0.6): median 778,100 views; small-account videos median 89.58x followers (n=8)); repeatability 4.9 (@liqhtr28 (2,859 followers, median 36,050 views, 33% over 100K of 24), @saint_edits42 (685 followers, median 1,960 views, 13% over 100K of 15)); competition 5.0 (several small fan editors; trend peaked 2024-25); footage 3.0 (all footage is the cat owners' own Douyin posts); automation 6.0 (clips are the owners' Douyin footage (restricted); the war-epic framing is montage-led)

**Risks**: Footage belongs to the cats' owners; claims possible. Prefer licensed owner clips or self-made 3D. · Trend decay: the cats peaked in 2024-25; check fresh 2026 performance before investing. · Animal welfare optics: the original clips show the cat being squeezed (per search snippets); avoid content that looks like handling stress.

**Concept seeds** (hypothesis):
- Vro as a medieval warlord: siege-tower narration captions, war drums, cut on each paw slap (hypothesis)
- Uncle Bao 'glow-up' aura edit: before/after, phonk drop on the glow-up shot
- Tole Tole family tree lore edit: Mei Mei, Uncle Bao, Rigby introduced like a film's cast cards
- Cats as a corporate-dystopian board meeting (Palantir-style grade) for cross-over with the engine's house style

<a id="tom_cat_yara_yara_aura"></a>
### 12. Tom cat 'Yara Yara' aura meme (Tom & Jerry template)

`tom_cat_yara_yara_aura` · status **partial** · evidence moderate · overall 4.67 (#49 of all) · style `anime` · account `absurd_aura`

Aura-farming edits of Tom from Tom & Jerry (often in a Peaky-Blinders suit) on the 'Yara Yara' phonk track: a 2026 meme template. One 3.2K-follower account hit 1.2M (370x followers); a second 2.5K account got 9x. Hypothesis: a pure meme-template wave, likely short-lived.

**Verified evidence** (2 videos, 2 from small accounts; newest 2026-05-26):
- [@casprincedraculla](https://www.tiktok.com/@casprincedraculla/video/7637735425938820373): 1.2M views on 3K followers (**370.26x**), 49K likes, 11K shares, posted 2026-05-09, 60 s, sound "original sound"
- [@theunlisteddash3](https://www.tiktok.com/@theunlisteddash3/video/7644149255086574855): 22K views on 2K followers (**9.01x**), 604 likes, 171 shares, posted 2026-05-26, 21 s, sound "original sound - 𝐃𝐚𝐬𝐡🦇"

**Accounts** (latest videos, all topics):
- [@casprincedraculla](https://www.tiktok.com/@casprincedraculla) one_hit: 3K followers, median 610 views over 30 videos (0.19x), 3% over 100K, 2.9/week, 2026-09-16 to 2026-11-27
- [@theunlisteddash3](https://www.tiktok.com/@theunlisteddash3) one_hit: 2K followers, median 12K views over 7 videos (4.87x), 14% over 100K, 0.3/week, 2026-04-17 to 2026-09-07

**Sounds on the top videos** (verified): "original sound" (We luv u 𝐂𝐀𝐒✩); "original sound - 𝐃𝐚𝐬𝐡🦇" (𝐃𝐚𝐬𝐡🦇)

**Researcher notes**:
- *music* (observed): Captions credit 'Yara Yara phonk' (slowed version on one), though the probe lists the audio as an original sound.
- *footage* (observed): Search snippets describe a green-screen template of Tom walking in a suit, reused by many creators.

**Footage**: Tom & Jerry cartoons (Warner Bros. Discovery) = **restricted**

**Scores**: viral 7.9 (over the 2 videos from the last 12 months: median 611,200 views; small-account videos median 189.63x followers (n=2)); repeatability 1.6 (@theunlisteddash3 (2,485 followers, median 12,100 views, 14% over 100K of 7), @casprincedraculla (3,241 followers, median 610 views, 3% over 100K of 30)); competition 4.0 (meme template with copycats); footage 2.0 (Tom & Jerry is Warner Bros property); automation 6.0 (template-driven; Warner Bros footage restricted)

**Risks**: Studio IP (Warner Bros.) takedowns. · Meme half-life: probably weeks to months. · Weak fit for an automated engine that should build durable niche accounts.

**Concept seeds** (hypothesis):
- Tom aura origin story: classic slapstick losses -> suit walk on the drop (hypothesis)
- Cartoon underdog aura series (Tom, Wile E. Coyote) with the same template

<a id="pacific_haka_war_dance_edits"></a>
### 13. Haka & Pacific war dances (All Blacks, Tonga sipi tau, Samoa siva tau)

`pacific_haka_war_dance_edits` · status **verified** · evidence strong · overall 4.58 (#51 of all) · style `cultural_mashup` (alt `interview_drop`) · account `folk_beats`

Short edits built around a team's pre-match war dance (All Blacks haka, Tonga's sipi tau, Samoa's siva tau, Kahuku High's haka), often with the opposing side's response ('Haka vs Welsh Dragon'), then big hits. Several different small accounts get 5-120x their followers on these posts. Hypothesis: the dance gives a built-in hook and crescendo (call, stamp, stare-down), and Pacific diaspora audiences share it as identity content. The 2026 Rugby League World Cup and Nations Series keep the subject in the news.

**Verified evidence** (7 videos, 5 from small accounts; newest 2026-11-22):
- [@braze_edit](https://www.tiktok.com/@braze_edit/video/7668728921134730529): 1.6M views on 14K followers (**118.52x**), 188K likes, 4K shares, posted 2026-07-31, 32 s, sound "оригинальный звук"
- [@deesky_2003](https://www.tiktok.com/@deesky_2003/video/7650720015888420116): 443K views on 7K followers (**61.59x**), 52K likes, 6K shares, posted 2026-06-13, 27 s, sound "original sound"
- [@tuaxtlg](https://www.tiktok.com/@tuaxtlg/video/7268797627003817217): 882K views on 15K followers (**58.4x**), 81K likes, 2K shares, posted 2023-08-18, 22 s, sound "original sound"
- [@braze_edit](https://www.tiktok.com/@braze_edit/video/7710985062010965281): 307K views on 14K followers (**22.76x**), 69K likes, 3K shares, posted 2026-11-22, 25 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@braze_edit](https://www.tiktok.com/@braze_edit) one_hit: 14K followers, median 7K views over 30 videos (0.53x), 7% over 100K, 1.2/week, 2026-06-06 to 2026-11-22
- [@deesky_2003](https://www.tiktok.com/@deesky_2003) one_hit: 7K followers, median 6K views over 30 videos (0.86x), 3% over 100K, 1.0/week, 2026-04-30 to 2026-11-21
- [@tuaxtlg](https://www.tiktok.com/@tuaxtlg) small_outperformer: 15K followers, median 47K views over 24 videos (3.11x), 38% over 100K, 0.3/week, 2023-06-01 to 2025-02-08
- [@multi_update_official](https://www.tiktok.com/@multi_update_official) small_outperformer: 9K followers, median 39K views over 30 videos (4.21x), 20% over 100K, 3.2/week, 2026-09-20 to 2026-11-25

**Sounds on the top videos** (verified): "оригинальный звук" (CAPYBARA); "original sound" (꧁★𝗗𝗘𝗘𝗦𝗞𝗬★꧂); "original sound" (𝐓🇹🇴🇼🇸); "original sound" (⃟); "The One That Got Away" (Katy Perry)

**Researcher notes**:
- *hook* (observed): Opens on the war dance or a face-off with the opposing team's response ('Haka VS Welsh Dragon').
- *music* (observed): Top haka edits use uploaded 'original sound' audio (no licensed library track); the dance chant itself is likely kept as the audio bed (hypothesis).
- *structure* (observed): Diaspora-identity framing in captions ('Polynesian Cultures', 'MMT', 'proud Tongan/Maori who decided to represent his Tongan side') rather than plain highlights.
- *pacing* (hypothesis): The dance's own rhythm (stamps, slaps, shouted calls) gives natural beat points; cutting on those instead of on the music beat is likely the craft lever.

**Footage**: [All Blacks / NZ Rugby official TikTok and broadcast footage](https://www.tiktok.com/@allblacks) = **restricted**; [NRL / RLWC 2026 official clips (Toa Samoa siva tau)](https://www.tiktok.com/@nrl/video/7697155020780948757) = **restricted**; [Haka Ka Mate Attribution Act 2014 (NZ)](https://www.legislation.govt.nz/act/public/2014/18/en/latest/) = **unclear**

**Scores**: viral 5.2 (over the 5 videos from the last 12 months: median 307,200 views; small-account videos median 22.76x followers (n=5)); repeatability 3.3 (@multi_update_official (9,274 followers, median 39,050 views, 20% over 100K of 30), @tuaxtlg (15,100 followers, median 46,950 views, 38% over 100K of 24)); competition 6.0 (four small accounts beating their follower counts, no dominant edit account); footage 4.0 (0 permitted / 2 rights-managed / 1 unclear sources cited); automation 5.0 (the dance's own timing and chant must be kept; rugby footage is broadcaster-owned)

**Risks**: Cultural sensitivity: the haka is a taonga. Edits must be reverent (pride, mana), never parody or 'meme' the dance. Ironic register is wrong here; play it straight-epic. · Ka Mate attribution required by NZ law for public/commercial use (credit Te Rauparaha / Ngāti Toa). · Broadcast footage takedowns (rugby broadcasters are active rights holders). · Do not use private individuals' haka clips (graduations, funerals): e.g. @i5a14h._'s graduation haka (10.9M views on a 5.5K account) is a personal family moment, not edit material.

**Concept seeds** (hypothesis):
- Haka call-and-response cut so each stamp lands on a beat, final stare-down -> hard cut to black -> first big tackle on the drop (hypothesis)
- 'Haka vs Welsh Dragon / Cibi vs Sipi Tau' face-off split screen: both sides' war cries, drop on kickoff
- RLWC 2026 Tonga MMT: sipi tau -> crowd in red -> slow-mo try, captioned in Tongan
- Kahuku High haka -> college/NFL alumni tackles (Polynesian pipeline story)

<a id="shark_tank_absurd_hardest_edit"></a>
### 14. 'Hardest ___ edit ever?' on absurd subjects (Shark Tank pitches)

`shark_tank_absurd_hardest_edit` · status **partial** · evidence moderate · overall 4.37 (#53 of all) · style `interview_drop` (alt `palantir`) · account `absurd_aura`

An After Effects editor applies full anime-style aura editing (velocity ramps, slowed Brazilian phonk) to things nobody edits: a Shark Tank pitch, Scrub Daddy, King Charles with a dog. Observed: noinu.ae (31K followers) got 51M on the Ring pitch and 3.1M on Scrub Daddy. Hypothesis: the 'Hardest X edit ever?' question invites argument in comments, and the incongruity is the hook.

**Verified evidence** (3 videos, 3 from small accounts; newest 2025-05-29):
- [@noinu.ae](https://www.tiktok.com/@noinu.ae/video/7502436479004708118): 51.0M views on 31K followers (**1645.16x**), 6.9M likes, 215K shares, posted 2025-05-09, 47 s, sound "PASSO BEM SOLTO - Slowed"
- [@noinu.ae](https://www.tiktok.com/@noinu.ae/video/7503131803700464898): 3.1M views on 31K followers (**100.0x**), 501K likes, 8K shares, posted 2025-05-11, 48 s, sound "LOS VOLTAJE"
- [@noinu.ae](https://www.tiktok.com/@noinu.ae/video/7509857504801656086): 1.2M views on 31K followers (**38.71x**), 83K likes, 2K shares, posted 2025-05-29, 51 s, sound "MUNDO VEM (Slowed)"

**Accounts** (latest videos, all topics):
- [@noinu.ae](https://www.tiktok.com/@noinu.ae) one_hit: 31K followers, median 10K views over 29 videos (0.33x), 28% over 100K, 0.5/week, 2025-05-06 to 2026-05-18

**Sounds on the top videos** (verified): "PASSO BEM SOLTO - Slowed" (ATLXS); "LOS VOLTAJE" (Sayfalse & Yb Wasg'ood & Ariis); "MUNDO VEM (Slowed)" (ARXF)

**Researcher notes**:
- *music* (observed): Slowed Brazilian phonk/montagem tracks: 'PASSO BEM SOLTO - Slowed', 'LOS VOLTAJE', 'MUNDO VEM (Slowed)'.
- *hook* (observed): Caption is a question ('Hardest ring edit ever?') rather than a statement.
- *transitions* (hypothesis): Hashtag #aeedit: After Effects edit style (hypothesis: ramps, shakes, flashes as in anime edits).

**Footage**: Shark Tank (ABC / Sony Pictures Television) = **restricted**; Royal family press footage = **restricted**

**Scores**: viral 5.3 (over all 3 videos (fewer than 2 from the last 12 months: x0.6): median 3,100,000 views; small-account videos median 100.0x followers (n=3)); repeatability 1.5 (@noinu.ae (31,000 followers, median 10,300 views, 28% over 100K of 29)); competition 8.0 (one account evidenced and it stopped posting the format); footage 4.0 (0 permitted / 2 rights-managed / 0 unclear sources cited); automation 5.0 (the joke needs a well-chosen absurd subject and pitch line)

**Risks**: Single-account evidence; the 51M hit is from 2025-05 · Founders are real people: edit should glorify, not mock · Broadcast footage claims

**Concept seeds** (hypothesis):
- Dragons' Den / Shark Tank 'I'm out' moments as villain arcs, drop on the deal handshake
- Scrub Daddy founder pitch -> slowed phonk -> sales-figure title card on the drop
- Ring doorbell founder rejected on Shark Tank -> Amazon $1B acquisition as the payoff
- Mundane household product (sponge, stapler) gets the full anime aura intro

<a id="dabke_zaffe_arab_wedding"></a>
### 15. Dabke and zaffe (Levantine/Arab wedding drummers and line dance)

`dabke_zaffe_arab_wedding` · status **partial** · evidence weak · overall 4.20 (#54 of all) · style `cultural_mashup` · account `folk_beats`

Wedding-entrance drummers and dabke lines filmed at Arab weddings. Verified: a 18.2K wedding-drummer business got 8.3M (456x followers) on one dabke clip in March 2025, but its median is 883, so it is a one-off.

**Verified evidence** (1 videos, 1 from small accounts; newest 2025-03-11):
- [@mabrookentertainment](https://www.tiktok.com/@mabrookentertainment/video/7480336416271125765): 8.3M views on 18K followers (**456.04x**), 815K likes, 66K shares, posted 2025-03-11, 26 s, sound "original sound - The Wedding Drummers"

**Accounts** (latest videos, all topics):
- [@mabrookentertainment](https://www.tiktok.com/@mabrookentertainment) one_hit: 18K followers, median 883 views over 30 videos (0.05x), 0% over 100K, 2.9/week, 2026-09-17 to 2026-11-27

**Sounds on the top videos** (verified): "original sound - The Wedding Drummers" (The Wedding Drummers)

**Researcher notes**:
- *hook* (observed): Caption frames skill ('They make it look EASY😅').

**Footage**: [Wikimedia Commons: Category:Dabke (5 videos: Lebanon UNESCO theatre 2007, Manchester, Leeds, Palestinian dabke)](https://commons.wikimedia.org/wiki/Category:Dabke) = **permitted**

**Scores**: viral 6.0 (over all 1 videos (fewer than 2 from the last 12 months: x0.6): median 8,300,000 views; small-account videos median 456.04x followers (n=1)); repeatability 0.0 (@mabrookentertainment (18,200 followers, median 883 views, 0% over 100K of 30)); competition 7.0 (wedding-vendor content, few edit accounts); footage 6.0 (1 permitted / 0 rights-managed / 0 unclear sources cited); automation 4.0 (dance timing must be kept; private wedding footage)

**Risks**: Palestinian dabke is politically charged since 2023; comments turn to the war. · Real wedding guests.

**Concept seeds** (hypothesis):
- Tabl drum rolls as the cut grid; the line's stomp lands on the downbeat.
- Dabke x drill/afro-house mashup, permitted Commons footage.

<a id="ocean_liner_edits"></a>
### 16. Ocean liner edits (SS United States, Britannic, Olympic class)

`ocean_liner_edits` · status **partial** · evidence moderate · overall 4.20 (#55 of all) · style `genius` (alt `china_cinematic`) · account `machines`

Teen 'shiptok' editors make tribute/aura edits of historic ocean liners (not the Titanic film). Observed: hi._001_ (5K followers, median above follower count) and oceanlinerfan3 (3K, median ~0.9x). The SS United States farewell (the ship was being prepared for scuttling as a reef) drove a 61K-view hit. Titanic film edits (titncs, 677K) are a separate, crowded romance niche. Hypothesis: liners are a mundane-to-most subject with an intense micro-fandom.

**Verified evidence** (4 videos, 4 from small accounts; newest 2026-11-12):
- [@hi._001_](https://www.tiktok.com/@hi._001_/video/7707125995995811102): 61K views on 5K followers (**12.27x**), 5K likes, 403 shares, posted 2026-11-12, 16 s, sound "sonido original"
- [@hi._001_](https://www.tiktok.com/@hi._001_/video/7695631479228976415): 42K views on 5K followers (**8.49x**), 6K likes, 395 shares, posted 2026-10-12, 34 s, sound "original sound - hi"
- [@oceanlinerfan3](https://www.tiktok.com/@oceanlinerfan3/video/7612083201682509076): 23K views on 3K followers (**7.44x**), 706 likes, 70 shares, posted 2026-03-01, 148 s, sound "som original"
- [@oceanlinerfan3](https://www.tiktok.com/@oceanlinerfan3/video/7613813435234618644): 20K views on 3K followers (**6.49x**), 1K likes, 101 shares, posted 2026-03-05, 19 s, sound "som original"

**Accounts** (latest videos, all topics):
- [@hi._001_](https://www.tiktok.com/@hi._001_) one_hit: 5K followers, median 6K views over 30 videos (1.19x), 0% over 100K, 4.0/week, 2026-09-29 to 2026-11-21
- [@oceanlinerfan3](https://www.tiktok.com/@oceanlinerfan3) one_hit: 3K followers, median 3K views over 30 videos (0.9x), 0% over 100K, 1.1/week, 2026-02-15 to 2026-08-24
- [@olympictitanicbritannic](https://www.tiktok.com/@olympictitanicbritannic) small: 10K followers, median 19K views over 30 videos (1.99x), 7% over 100K, 0.2/week, 2021-11-21 to 2024-04-15
- [@titncs](https://www.tiktok.com/@titncs) established: 677K followers, median 313K views over 30 videos (0.46x), 63% over 100K, 0.4/week, 2025-05-04 to 2026-10-29

**Sounds on the top videos** (verified): "som original" (𝑶𝒄𝒆𝒂𝒏𝒊𝒄 ☆); "sonido original" (hi); "original sound - hi" (hi)

**Researcher notes**:
- *footage* (observed): Mix of 3D animations/simulations (e.g. Britannic sinking animation) and archival photos; made in CapCut.
- *music* (observed): Pop/romantic songs (e.g. 'I Like The Way You Kiss Me') rather than phonk; tribute/emotional tone.

**Footage**: Archival photographs of pre-1930 liners = **unclear**; Titanic (1997) / Britannic (2000) films = **restricted**

**Scores**: viral 2.0 (over the 4 videos from the last 12 months: median 32,600 views; small-account videos median 7.96x followers (n=4)); repeatability 1.6 (@hi._001_ (4,996 followers, median 5,952 views, 0% over 100K of 30), @oceanlinerfan3 (3,065 followers, median 2,766 views, 0% over 100K of 30)); competition 7.0 (several small accounts tagging each other); footage 6.0 (pre-1930 liner photographs are largely public domain; films restricted); automation 8.0 (archival photos as stills + film clips)

**Risks**: Maritime disasters involve real deaths; avoid gleeful sinking edits · Small audience ceiling

**Concept seeds** (hypothesis):
- SS United States: 1952 Blue Riband record speed -> decades rusting -> final tow, drop on the record title card
- Olympic-class sisters 'aura ranking' (Olympic, Titanic, Britannic)
- Edmund Fitzgerald with a Lightfoot-free original score, storm build to the drop

<a id="monk_chant_techno"></a>
### 17. Monk chant x techno (Tibetan chordal chant, Gregorian chant)

`monk_chant_techno` · status **partial** · evidence weak · overall 4.12 (#56 of all) · style `china_cinematic` · account `folk_beats`

Producers lay Tibetan or Gregorian chant over techno. Verified: an 838-follower producer got 30.3K (36x) once. The format is old (1990s 'chant' boom, Spanish act Gregotechno), with no repeat small-account evidence.

**Verified evidence** (1 videos, 1 from small accounts; newest 2024-03-15):
- [@iamjassyang](https://www.tiktok.com/@iamjassyang/video/7346611407321910536): 30K views on 838 followers (**36.16x**), 2K likes, 121 shares, posted 2024-03-15, 53 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@iamjassyang](https://www.tiktok.com/@iamjassyang) one_hit: 838 followers, median 795 views over 20 videos (0.95x), 0% over 100K, 0.2/week, 2022-07-28 to 2024-10-03

**Sounds on the top videos** (verified): "original sound" (楊威宇 JASS YANG)

**Researcher notes**:
- *music* (observed): Gregotechno turns Gregorian chant into techno and performed in a 14th-century cathedral in Lleida.

**Footage**: [Wikimedia Commons: Category:Gregorian_chant (audio + 'Gregorian Chant - Salve Regina.webm')](https://commons.wikimedia.org/wiki/Category:Gregorian_chant) = **permitted**; [Wikimedia Commons: Category:Throat_singing ('Monks chanting, Drepung monastery, Tibet.webm')](https://commons.wikimedia.org/wiki/Category:Throat_singing) = **permitted**

**Scores**: viral 2.0 (over all 1 videos (fewer than 2 from the last 12 months: x0.6): median 30,300 views; small-account videos median 36.16x followers (n=1)); repeatability 0.5 (@iamjassyang (838 followers, median 795 views, 0% over 100K of 20)); competition 8.0 (music-producer content rather than an edit niche); footage 8.0 (2 permitted / 0 rights-managed / 0 unclear sources cited); automation 7.0 (monastery/landscape footage + chant x techno)

**Risks**: Tibetan Buddhist ritual is sacred and politically sensitive (China/Tibet).

**Concept seeds** (hypothesis):
- Monastery stills and chant drone, techno kick enters on the bell strike.
- Gregorian 'Dies irae' over a dark corporate montage (crossover with the Palantir style).

<a id="christian_orthodox_jesus_edits"></a>
### 18. Christian / Orthodox 'Jesus edits' with chant and slowed phonk

`christian_orthodox_jesus_edits` · status **verified** · evidence moderate · overall 4.01 (#57 of all) · style `genius` (alt `techno_renaissance`) · account `folk_beats`

Aura edits of Christ, saints and Bible verses (Orthodox icons, film clips, scripture text) set to slowed songs, phonk or chant. Verified: jsher2u (7.8K) has a median of 23.4K views and 87% of posts beat its follower count; jude.thompson9 (41K) got 992K on a Jesus edit; the established tmuriiki (354K) has a median of 947K. Hypothesis: devout teens share them as identity posts.

**Verified evidence** (5 videos, 4 from small accounts; newest 2026-08-24):
- [@jsher2u](https://www.tiktok.com/@jsher2u/video/7429312056240672017): 314K views on 8K followers (**40.35x**), 11K likes, 111 shares, posted 2024-10-24, 19 s, sound "original sound - ♱ 𝕵𝖘𝖍𝖊𝖗2𝖚 ♱"
- [@tmuriiki](https://www.tiktok.com/@tmuriiki/video/7332911778457783594): 12.7M views on 354K followers (**35.85x**), 1.9M likes, 46K shares, posted 2024-02-07, 61 s, sound "original sound"
- [@jude.thompson9](https://www.tiktok.com/@jude.thompson9/video/7677576200612597005): 992K views on 41K followers (**23.97x**), 104K likes, 11K shares, posted 2026-08-24, 15 s, sound "original sound"
- [@jsher2u](https://www.tiktok.com/@jsher2u/video/7425053463027010824): 184K views on 8K followers (**23.67x**), 4K likes, 63 shares, posted 2024-10-13, 19 s, sound "original sound - ♱ 𝕵𝖘𝖍𝖊𝖗2𝖚 ♱"

**Accounts** (latest videos, all topics):
- [@jsher2u](https://www.tiktok.com/@jsher2u) small_outperformer: 8K followers, median 23K views over 30 videos (3.0x), 10% over 100K, 0.5/week, 2024-04-12 to 2025-05-10
- [@jude.thompson9](https://www.tiktok.com/@jude.thompson9) one_hit: 41K followers, median 2K views over 30 videos (0.05x), 3% over 100K, 2.1/week, 2026-08-21 to 2026-11-28
- [@tmuriiki](https://www.tiktok.com/@tmuriiki) established: 354K followers, median 947K views over 30 videos (2.67x), 97% over 100K, 0.3/week, 2023-09-30 to 2025-10-22

**Sounds on the top videos** (verified): "original sound - ♱ 𝕵𝖘𝖍𝖊𝖗2𝖚 ♱" (♱ 𝕵𝖘𝖍𝖊𝖗2𝖚 ♱); "original sound" (jude.thompson9); "original sound" (Millionairessteps)

**Researcher notes**:
- *music* (observed): Slowed songs ('Little Dark Age (slowed)', 'Protection Charm (slowed)') and phonk ('New Phonk 2025?') dominate; chant-based Orthodox edits exist (an Arabic chant of John Chrysostom with phonk tags).
- *text* (observed): Captions are scripture references ('matthew 4:10', 'Exodus 14'); verse text likely on screen.
- *structure* (observed): Edit-community culture: 'ib:' (inspired by) credits between small editors.

**Footage**: [Public-domain religious art (icons, Renaissance paintings) on Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:Gregorian_chant) = **permitted**; Film clips (The Chosen, The Passion of the Christ) = **restricted**

**Scores**: viral 3.2 (over all 5 videos (fewer than 2 from the last 12 months: x0.6): median 314,400 views; small-account videos median 23.82x followers (n=4)); repeatability 1.2 (@jsher2u (7,792 followers, median 23,400 views, 10% over 100K of 30), @jude.thompson9 (41,400 followers, median 2,150 views, 3% over 100K of 30)); competition 3.0 (large edit accounts and many small ones); footage 7.0 (icons and Renaissance religious art are public domain); automation 7.0 (public-domain icons and paintings as stills; chant x phonk)

**Risks**: Religious sensitivity: 'aura farming' Jesus can be read as irreverent; keep it devotional, not ironic. · Pope Leo XIV edits are covered by the ironic_mundane slice.

**Concept seeds** (hypothesis):
- Orthodox icon close-ups (PD) on a Byzantine chant build, phonk drop on 'Christ is risen' (Pascha).
- Bible verse word-by-word on beats over a slowed hymn.
- Desert Fathers / monastic life slow-burn with Gregorian chant, cut only on phrase ends.

<a id="ronald_mcdonald_edits"></a>
### 19. Ronald McDonald 'tuff' aura edits (RackaRacka Ronald)

`ronald_mcdonald_edits` · status **partial** · evidence moderate · overall 4.00 (#58 of all) · style `nba` (alt `corporate_dystopia`) · account `absurd_aura`

Fast-food mascot Ronald McDonald edited as an action hero/villain, mostly using RackaRacka's YouTube horror-comedy Ronald videos. Observed: adzey.films (20K) got 502.8K on 'Ronald aura'; 2005can0 (51.8K) got 658.8K on a Ronald RackaRacka edit. Hypothesis: childhood-nostalgia mascot treated with dead-serious action grading is the joke.

**Verified evidence** (3 videos, 2 from small accounts; newest 2026-08-28):
- [@adzey.films](https://www.tiktok.com/@adzey.films/video/7670240938291137814): 503K views on 20K followers (**24.89x**), 43K likes, 4K shares, posted 2026-08-04, 56 s, sound "original sound"
- [@2005can0](https://www.tiktok.com/@2005can0/video/7516523090130570518): 659K views on 52K followers (**12.72x**), 74K likes, 7K shares, posted 2025-06-16, 32 s, sound "original sound - can.ae🇹🇷🇦🇹"
- [@adzey.films](https://www.tiktok.com/@adzey.films/video/7679111390027599126): 16K views on 20K followers (**0.78x**), 810 likes, 95 shares, posted 2026-08-28, 35 s, sound "original sound"

**Accounts** (latest videos, all topics):
- [@adzey.films](https://www.tiktok.com/@adzey.films) one_hit: 20K followers, median 2K views over 30 videos (0.1x), 10% over 100K, 1.6/week, 2026-07-09 to 2026-11-17
- [@2005can0](https://www.tiktok.com/@2005can0) one_hit: 52K followers, median 25K views over 30 videos (0.48x), 23% over 100K, 11.8/week, 2025-06-15 to 2025-07-03

**Sounds on the top videos** (verified): "original sound" (Adzey.Films); "original sound - can.ae🇹🇷🇦🇹" (can.ae🇹🇷🇦🇹)

**Researcher notes**:
- *footage* (observed): Edits are cut from RackaRacka's Ronald McDonald videos (tagged #rackaracka).
- *structure* (observed): Same editors also do movie-character edits (Extraction, Dexter, Joker); Ronald is treated as one more 'character'.

**Footage**: [RackaRacka Ronald McDonald videos](https://www.tiktok.com/@rackaracka9) = **restricted**; Vintage McDonald's commercials (McDonaldland) = **restricted**

**Scores**: viral 4.5 (over the 2 videos from the last 12 months: median 259,300 views; small-account videos median 12.84x followers (n=2)); repeatability 1.0 (@2005can0 (51,800 followers, median 25,050 views, 23% over 100K of 30), @adzey.films (20,200 followers, median 1,991 views, 10% over 100K of 30)); competition 8.0 (two small editors with one-off hits); footage 4.0 (0 permitted / 2 rights-managed / 0 unclear sources cited); automation 5.0 (depends on RackaRacka clips (restricted); novelty)

**Risks**: Trademark/brand (McDonald's) and RackaRacka copyright · Mostly one-hit evidence

**Concept seeds** (hypothesis):
- Ronald vs Grimace boss fight, drop on the first punch
- Ronald 'walk out' through a McDonald's kitchen like a UFC entrance
- 'Mascot aura tier list' (Ronald, Grimace, Wendy, Burger King) with beat-cut rankings

<a id="farm_machinery_edits"></a>
### 20. Farm machinery edits (John Deere / Fendt, Hungarian socialist-era 'TSZ' machines)

`farm_machinery_edits` · status **partial** · evidence weak · overall 3.35 (#60 of all) · style `nba` · account `machines`

Farm machinery edits with phonk or folk songs; a Hungarian account posts nostalgic edits of collective-farm (TSZ) era machines. Observed: lorinc_234 (36.9K) gets 110K-180K on its top posts but median 0.4 views per follower; fendtpower (209K) is established and inactive since 2025-01. Hypothesis: steady farmer audience, low virality.

**Verified evidence** (1 videos, 1 from small accounts; newest 2026-05-16):
- [@lorinc_234](https://www.tiktok.com/@lorinc_234/video/7640512576178146582): 180K views on 37K followers (**4.87x**), 10K likes, 1K shares, posted 2026-05-16, 60 s, sound "Sárgul Már A Kukoricaszár"

**Accounts** (latest videos, all topics):
- [@lorinc_234](https://www.tiktok.com/@lorinc_234) small: 37K followers, median 15K views over 30 videos (0.4x), 17% over 100K, 0.9/week, 2025-12-19 to 2026-08-13
- [@.fendtpower](https://www.tiktok.com/@.fendtpower) established: 209K followers, median 17K views over 30 videos (0.08x), 10% over 100K, 0.9/week, 2024-05-15 to 2025-01-11

**Sounds on the top videos** (verified): "Sárgul Már A Kukoricaszár" (3+2+Zoli Bugyi)

**Researcher notes**:
- *music* (observed): lorinc_234 uses one Hungarian song on every top post ('Sárgul Már A Kukoricaszár').
- *music* (observed): Phonk + trollface tractor edits exist (John Deere 6830).

**Footage**: Own farm footage / manufacturer press kits = **unclear**

**Scores**: viral 1.9 (over all 1 videos (fewer than 2 from the last 12 months: x0.6): median 179,700 views; small-account videos median 4.87x followers (n=1)); repeatability 1.7 (@lorinc_234 (36,900 followers, median 14,850 views, 17% over 100K of 30)); competition 6.0 (dealer-promoted tag, mid-size accounts); footage 1.0 (0 permitted / 0 rights-managed / 1 unclear sources cited); automation 8.0 (interchangeable machinery footage)

**Risks**: Low virality evidence · Manufacturer trademarks

**Concept seeds** (hypothesis):
- Harvest at golden hour: combine reveal with a drop on the header engaging
- Socialist-era tractor nostalgia with archival photos and a folk-song build
- Tractor vs supercar 'aura battle'


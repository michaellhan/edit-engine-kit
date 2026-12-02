"""Writes src/edit_engine/niches/data/curation.json: the human-reviewable judgments behind the niche database.

Everything here is judgment (labelled `judged` in the database) or bookkeeping: which researched niches are
kept, merges of duplicates found by different researchers, the competition / automation-fit scores with
their reasons, the engine style for each niche, and the proposed account clusters. Metrics are never set
here: `python -m edit_engine.niches build` fetches them.

Rubrics (0-10, higher is better for us):
- low_competition: 10 = almost nobody works the niche; 5 = several small editors and no giant; 2 = big
  dedicated accounts own the top. Based on the accounts the researchers found and probed.
- automation_fit: how much of a strong edit the current engine (music-driven montage, quote-then-drop intro,
  stills cards, beat-locked effects) can make unattended from a footage library. Montage of many
  interchangeable clips or stills = 8-9; needs a specific spoken line = 7; needs exact event moments
  (a knockout, a goal) found in long broadcasts = 5-6; performance footage whose own dance timing must be
  kept, or a joke premise = 3-5.
- footage_availability (optional override): when the cited sources alone mislead (e.g. public-domain
  paintings for history niches are abundant even though the researcher cited no licence URL).
"""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data/curation.json"

C, S, I = "corporate_intellectual", "sports", "ironic"  # noqa: E741

N = {
    # ---------------- corporate / intellectual / futuristic ----------------
    "alex_karp_palantir": dict(
        low_competition=[6, "six small accounts active but no dominant one; the scene rotates between the same editors"],
        automation_fit=[9, "the engine's palantir style was built on these references: Karp soundbite then montage"],
        style="palantir", alt_styles=["corporate_dystopia", "techno_renaissance"], account="technocapital",
        footage_queries=["alex karp interview", "palantir AIP demo", "palantir aipcon", "DVIDS command center"]),
    "peter_thiel": dict(
        low_competition=[6, "3-4 dedicated micro accounts, no large one"],
        automation_fit=[8, "quote-led spine from interviews/talks, archive stills"],
        style="palantir", alt_styles=["techno_renaissance"], account="technocapital",
        footage_queries=["peter thiel interview", "peter thiel lecture zero to one", "paypal mafia photo"]),
    "american_defense_tech_stack": dict(
        merge=["anduril_palmer_luckey"], name="American defense-tech montage (Palantir, Anduril/Palmer Luckey, SpaceX)",
        low_competition=[8, "only one-off hits from multifandom editors; no dedicated account"],
        automation_fit=[9, "montage of interchangeable hardware/launch footage; public-domain DVIDS/NASA/SpaceX"],
        footage_availability=[9, "DVIDS and NASA are public domain, SpaceX media on Commons is CC0: abundant"],
        style="corporate_dystopia", alt_styles=["palantir"], account="technocapital",
        footage_queries=["DVIDS drone", "DVIDS command center", "spacex launch", "anduril"]),
    "elon_tesla_roadster": dict(
        low_competition=[4, "Elon is a mass topic with many big edit accounts; small ones win only on event spikes"],
        automation_fit=[7, "event-bound: needs the latest unveiling footage fast"],
        style="ai", alt_styles=["corporate_dystopia"], account="technocapital",
        footage_queries=["spacex starship", "tesla roadster unveil", "elon musk interview"]),
    "jensen_huang_nvidia": dict(
        low_competition=[4, "big multifandom accounts are jumping on it; one small outperformer"],
        automation_fit=[8, "keynote soundbite + chip/datacenter montage; the 'ai' style targets it"],
        style="ai", alt_styles=["techno_renaissance"], account="technocapital",
        footage_queries=["jensen huang keynote", "nvidia GTC", "datacenter"]),
    "ai_labs_agi": dict(
        merge=["sam_altman_openai", "jensen_huang_nvidia"],
        name="AI leaders & labs aura (Jensen Huang/Nvidia, Sam Altman/OpenAI, Anthropic)",
        low_competition=[7, "no dedicated small account found for labs or Altman"],
        automation_fit=[8, "quote-led spine (CEO lines) over product/robot montage"],
        style="ai", alt_styles=["genius"], account="technocapital",
        footage_queries=["sam altman interview", "openai event", "anthropic claude", "robot demo"]),
    "tech_dystopia_robots": dict(
        low_competition=[7, "few accounts; posting is irregular"],
        automation_fit=[8, "news-clip montage with cold grade; DVIDS covers the military side"],
        style="corporate_dystopia", account="technocapital",
        footage_queries=["humanoid robot demo", "DVIDS autonomous", "surveillance camera"]),
    "wall_street_banks": dict(
        merge=["private_equity_blackstone", "consulting_biglaw"],
        name="Wall Street prestige firms (JP Morgan, Goldman, Blackstone, McKinsey)",
        low_competition=[7, "one brand account (econpill) wins repeatedly; few others"],
        automation_fit=[7, "skyline/trading-floor B-roll + logos + one line; film clips are restricted"],
        style="corporate_dystopia", alt_styles=["techno_renaissance"], account="high_finance",
        footage_queries=["manhattan skyline night", "trading floor", "wall street"]),
    "hedge_fund_quant": dict(
        merge=["jane_street_quant"],
        name="Quant / hedge fund aura (Jane Street, Citadel, Renaissance)",
        low_competition=[8, "no other small edit account found; Jane Street TikTok is recruiting content"],
        automation_fit=[7, "abstract data visuals + founder soundbites; little licensed footage"],
        style="genius", alt_styles=["corporate_dystopia"], account="high_finance",
        footage_queries=["jane street", "ken griffin interview", "jim simons", "stock ticker"]),
    "eat_the_rich_corporate_critique": dict(
        low_competition=[5, "one small account plus big journalism outlets"],
        automation_fit=[6, "needs a factual narrative and accurate claims; risk of misinformation"],
        style="corporate_dystopia", account="",
        footage_queries=["congressional hearing", "blackrock", "nestle"]),
    "bobby_fischer_aura": dict(
        low_competition=[6, "many one-off small editors, no Fischer-only account"],
        automation_fit=[8, "archive photos + newsreels + rendered boards from CC0 Lichess games"],
        style="chess", alt_styles=["genius"], account="grandmasters",
        footage_queries=["bobby fischer 1972", "fischer spassky", "bobby fischer interview"]),
    "magnus_carlsen_gm_aura": dict(
        merge=["chess_brilliant_move_viz"],
        name="Chess aura (Magnus Carlsen, Hikaru, Kasparov; brilliant-move board renders)",
        low_competition=[6, "big chess accounts do boards, not personality aura; scattered small editors"],
        automation_fit=[8, "the engine's chess style: quote + reactions + board renders"],
        style="chess", alt_styles=["genius"], account="grandmasters",
        footage_queries=["magnus carlsen interview", "hikaru reaction", "norway chess"]),
    "chess_brilliant_move_viz": dict(
        low_competition=[4, "two big accounts own it but post rarely"],
        automation_fit=[6, "needs a board renderer from PGN (not built yet); fully licensable from Lichess CC0"],
        footage_availability=[10, "boards are rendered from CC0 Lichess game data: unlimited and permitted"],
        style="chess", account="grandmasters", footage_queries=["lichess brilliant move pgn"]),
    "napoleon_bonaparte_aura": dict(
        merge=["napoleon_bonaparte_edits"], name="Napoleon Bonaparte history aura",
        low_competition=[4, "several active small accounts plus established movie-edit accounts"],
        automation_fit=[8, "public-domain paintings as stills cards + film clips; montage-led"],
        footage_availability=[7, "David/Gros/Delaroche paintings are public domain on Commons; films restricted"],
        style="genius", alt_styles=["china_cinematic", "techno_renaissance"], account="empire_history",
        footage_queries=["napoleon painting", "napoleon 2023 film", "battle of austerlitz"]),
    "ancient_commanders_aura": dict(
        merge=["ancient_rome_caesar_edits"], name="Ancient Rome & commanders (Caesar, Hannibal, Alexander)",
        low_competition=[5, "fewer dedicated accounts than Napoleon; the same editors rotate subjects"],
        automation_fit=[8, "statues, coins, maps and paintings as stills + series clips"],
        footage_availability=[7, "classical statues/coins/paintings are public domain on Commons; HBO Rome restricted"],
        style="genius", alt_styles=["techno_renaissance"], account="empire_history",
        footage_queries=["julius caesar statue", "hannibal alps painting", "hbo rome"]),
    "nation_empire_edits": dict(
        merge=["early_modern_military_edits"],
        name="Empire & military history (Prussia, winged hussars, redcoats, nations)",
        low_competition=[7, "two or three small accounts; lower competition than Napoleon/Rome"],
        automation_fit=[8, "period paintings, maps and flags as stills; montage-led"],
        footage_availability=[7, "period paintings and maps are public domain; films/series restricted"],
        style="genius", alt_styles=["techno_renaissance"], account="empire_history",
        footage_queries=["frederick the great painting", "winged hussars painting", "prussian army"]),
    "victor_gao_china_statecraft": dict(
        name="China statecraft speech edits (Victor Gao, Xi Jinping)",
        low_competition=[5, "new small accounts riding a news-driven trend; one big adjacent account"],
        automation_fit=[7, "one spoken line then montage (the user's own Xi reference is this format)"],
        style="china_cinematic", alt_styles=["interview_drop"], account="statecraft",
        footage_queries=["victor gao interview", "xi jinping speech", "china military parade"]),
    "physics_genius_edits": dict(
        name="Physics & math geniuses (Einstein, Tesla, Feynman, equations)",
        low_competition=[8, "few dedicated accounts and they post rarely"],
        automation_fit=[9, "archive photos + equation renders + NASA visuals; the genius style exists"],
        style="genius", alt_styles=["techno_renaissance"], account="grandmasters",
        footage_queries=["einstein photo", "feynman lecture", "nikola tesla", "equation"]),
    "china_cyberpunk_megacity": dict(
        merge=["china_megaprojects"],
        name="China futurist megacities & megaprojects (Chongqing night, Shenzhen, bridges, high-speed rail)",
        low_competition=[5, "several small accounts win on night-city edits; one big established account; "
                            "megaproject (bridge/rail/dam) aura edits have no small account at all"],
        automation_fit=[9, "interchangeable city/infrastructure footage, montage-led; the china_cinematic style exists"],
        style="china_cinematic", alt_styles=["corporate_dystopia"], account="statecraft",
        footage_queries=["chongqing night drone", "shenzhen skyline", "beipanjiang bridge", "china high speed rail"]),
    "lee_kuan_yew_singapore": dict(
        low_competition=[7, "a few small accounts, one mid-size history account"],
        automation_fit=[8, "one famous spoken line ('iron in him') then skyline/archive montage: interview_drop format"],
        style="interview_drop", alt_styles=["china_cinematic"], account="statecraft",
        footage_queries=["lee kuan yew 1980 speech", "singapore skyline night", "singapore 1965"]),
    "blade_runner_2049_cyberpunk": dict(
        low_competition=[5, "a dedicated small account plus scattered film editors"],
        automation_fit=[7, "film-clip montage with a strong look; footage restricted"],
        style="corporate_dystopia", alt_styles=["techno_renaissance"], account="",
        footage_queries=["blade runner 2049", "cyberpunk city"]),
    "corporate_dystopia_tv": dict(
        name="Corporate-dystopia TV (Severance, Succession: Mr Milchick, Logan Roy)",
        low_competition=[5, "small accounts land single hits around finales; romulusedits mid-size"],
        automation_fit=[6, "needs the right scenes and lines; series footage restricted"],
        style="corporate_dystopia", alt_styles=["interview_drop"], account="",
        footage_queries=["severance milchick", "succession logan roy"]),
    "dune_paul_atreides": dict(
        low_competition=[2, "big film-edit accounts dominate around releases"],
        automation_fit=[7, "film-clip montage; strong look; footage fully restricted"],
        style="china_cinematic", alt_styles=["corporate_dystopia"], account="",
        footage_queries=["dune part two", "dune part three trailer"]),
    "mastermind_characters": dict(
        name="Genius TV/film characters (Patrick Jane, Hans Landa)",
        low_competition=[3, "large edit accounts jumped on the Nov 2026 Patrick Jane spike"],
        automation_fit=[6, "needs the right scenes and lines from series; restricted footage"],
        style="interview_drop", alt_styles=["genius"], account="",
        footage_queries=["the mentalist patrick jane", "hans landa"]),
    "nasa_artemis_space": dict(
        merge=["spacex_starship_nasa"], name="Space launches aura (NASA Artemis, SpaceX Starship, Shuttle)",
        low_competition=[6, "not well researched (search budget); launch-day news accounts are big"],
        automation_fit=[9, "public-domain launch footage, montage-led"],
        footage_availability=[10, "NASA footage is public domain; SpaceX media on Commons CC0"],
        style="corporate_dystopia", alt_styles=["china_cinematic"], account="technocapital",
        footage_queries=["artemis launch", "starship launch", "nasa sls"]),

    # ---------------- sports ----------------
    "max_verstappen": dict(
        footage_availability=[4, "FOM broadcast footage is rights-managed (F1 guidelines forbid copying); the permitted Commons F1 video category is tiny"],
        low_competition=[3, "crowded: f1edits.ae (511K) and many small editors, though small ones still break out"],
        automation_fit=[6, "needs race moments (overtakes, onboard) from broadcasts within days of each GP"],
        style="nba", alt_styles=["interview_drop"], account="f1",
        footage_queries=["verstappen onboard", "verstappen radio", "red bull racing"]),
    "lewis_hamilton": dict(
        footage_availability=[4, "FOM broadcast footage is rights-managed (F1 guidelines forbid copying); the permitted Commons F1 video category is tiny"],
        low_competition=[4, "many fan editors; the same multi-driver accounts"],
        automation_fit=[6, "race and interview moments from restricted broadcasts"],
        style="nba", alt_styles=["interview_drop"], account="f1",
        footage_queries=["hamilton ferrari", "hamilton radio", "hamilton interview"]),
    "charles_leclerc": dict(
        low_competition=[3, "big fan-girl edit community"],
        automation_fit=[5, "fan-girl edits lean on specific candid moments and face shots"],
        style="anime", alt_styles=["nba"], account="f1", footage_queries=["leclerc ferrari", "leclerc monaco"]),
    "kimi_antonelli": dict(
        low_competition=[7, "no dedicated small Antonelli editor found (early-mover room)"],
        automation_fit=[6, "race moments from restricted broadcasts"],
        style="nba", account="f1", footage_queries=["antonelli mercedes", "antonelli win"]),
    "gervonta_davis": dict(
        footage_availability=[4, "fights are DAZN/PBC rights-managed; permitted Commons boxing films are 1891-1910 only"],
        low_competition=[5, "many small editors; one posts Tank 4x a week with a 15x median"],
        automation_fit=[6, "needs knockout moments; slow-mo + flash on the punch; user liked this reference"],
        style="nba", alt_styles=["interview_drop"], account="combat",
        footage_queries=["gervonta davis knockout", "tank davis training"]),
    "ilia_topuria": dict(
        low_competition=[6, "several small weekly editors, no dominant one"],
        automation_fit=[6, "knockout moments + walkouts + press lines"],
        style="nba", alt_styles=["interview_drop"], account="combat",
        footage_queries=["topuria knockout", "topuria press conference"]),
    "oleksandr_usyk": dict(
        low_competition=[6, "one dominant small editor, Russian/Ukrainian-language audience"],
        automation_fit=[6, "fight moments + interview lines"],
        style="nba", account="combat", footage_queries=["usyk fury", "usyk training"]),
    "alex_honnold_free_solo": dict(
        low_competition=[8, "thin: few dedicated edit accounts"],
        automation_fit=[8, "interview_drop style exists from the user's emc.cc reference; NPS Yosemite B-roll is public domain"],
        footage_availability=[6, "NPS Yosemite B-roll public domain for scenery; Free Solo footage restricted"],
        style="interview_drop", alt_styles=["china_cinematic"], account="extreme",
        footage_queries=["alex honnold interview", "el capitan", "yosemite b-roll"]),
    "isle_of_man_tt": dict(
        low_competition=[7, "few dedicated accounts"],
        automation_fit=[8, "onboard speed footage is interchangeable: montage-led"],
        style="nba", alt_styles=["corporate_dystopia"], account="extreme",
        footage_queries=["isle of man tt onboard", "tt flyby"]),
    "classic_rally_legends": dict(
        low_competition=[6, "one dominant small account; generic car-edit accounts overlap"],
        automation_fit=[8, "archive rally footage is interchangeable: montage-led"],
        style="nba", alt_styles=["china_cinematic"], account="extreme",
        footage_queries=["group b rally", "colin mcrae", "michele mouton"]),
    "victor_wembanyama_alien": dict(
        low_competition=[4, "4+ small/mid editors plus big NBA aura accounts"],
        automation_fit=[6, "needs highlight moments (blocks, threes) from restricted broadcasts"],
        style="nba", account="hoops", footage_queries=["wembanyama block", "wembanyama highlights"]),
    "lebron_james_legacy": dict(
        merge=["michael_jordan_kobe_legacy"], name="NBA GOAT legacy (LeBron, Michael Jordan, Kobe)",
        low_competition=[3, "among the most-edited NBA subjects; tiny accounts still land 1M"],
        automation_fit=[7, "evergreen archive highlights; GOAT-debate framing; montage-led"],
        style="nba", alt_styles=["interview_drop"], account="hoops",
        footage_queries=["lebron 2016 block", "michael jordan last shot", "kobe 81"]),
    "new_york_knicks_title_era": dict(
        low_competition=[5, "one big generalist; small editors keep hitting 100K"],
        automation_fit=[6, "needs game moments within days"],
        style="nba", account="hoops", footage_queries=["knicks highlights", "brunson", "msg crowd"]),
    "anthony_edwards_ant": dict(
        low_competition=[5, "a regular subject for small NBA editors"],
        automation_fit=[6, "dunk/quote moments from restricted broadcasts"],
        style="nba", account="hoops", footage_queries=["anthony edwards dunk", "ant edwards interview"]),
    "lamine_yamal_barcelona": dict(
        low_competition=[2, "very crowded at the top (accounts with 300-640K followers)"],
        automation_fit=[6, "skill moments from restricted broadcasts"],
        style="anime", alt_styles=["nba"], account="football", footage_queries=["lamine yamal skills"]),
    "neymar_skills_aep": dict(
        footage_availability=[5, "match footage restricted; a few CC-BY 2018 World Cup clips (kremlin.ru via Commons)"],
        low_competition=[3, "crowded with big After Effects editors"],
        automation_fit=[5, "the 'style' is After Effects transitions the engine doesn't have yet"],
        style="anime", alt_styles=["nba"], account="football", footage_queries=["neymar skills"]),
    "champions_league_coach_rivalries": dict(
        name="Coach rivalry nostalgia (Mourinho, Klopp, Guardiola)",
        low_competition=[7, "one dedicated small account; otherwise one-offs"],
        automation_fit=[7, "press-conference lines + touchline reactions: quote-led"],
        style="interview_drop", alt_styles=["nba"], account="football",
        footage_queries=["mourinho press conference", "klopp celebration", "guardiola"]),
    "detroit_lions": dict(
        footage_availability=[4, "only broadcasts show the players; the DVIDS source covers flyovers and anthems, not the game"],
        low_competition=[6, "two small Lions-dedicated accounts; no big Lions editor surfaced"],
        automation_fit=[6, "game moments + Dan Campbell press lines"],
        style="nfl", account="gridiron_ice", footage_queries=["detroit lions highlights", "dan campbell press"]),
    "patrick_mahomes_chiefs": dict(
        footage_availability=[4, "only broadcasts show the players; the DVIDS source covers flyovers and anthems, not the game"],
        low_competition=[5, "several small NFL editors"],
        automation_fit=[6, "highlight moments from restricted broadcasts"],
        style="nfl", account="gridiron_ice", footage_queries=["mahomes highlights", "mahomes no look"]),
    "nhl_young_stars_celebrini_bedard": dict(
        footage_availability=[4, "only broadcasts show the players; the DVIDS source covers flyovers and anthems, not the game"],
        low_competition=[7, "small accounts dominate results; only the official NHL is big"],
        automation_fit=[6, "highlight moments from restricted broadcasts"],
        style="nfl", alt_styles=["nba"], account="gridiron_ice", footage_queries=["celebrini goal", "bedard goal"]),

    # ---------------- ironic / unexpected ----------------
    "pacific_haka_war_dance_edits": dict(
        name="Haka & Pacific war dances (All Blacks, Tonga sipi tau, Samoa siva tau)",
        low_competition=[6, "four small accounts beating their follower counts, no dominant edit account"],
        automation_fit=[5, "the dance's own timing and chant must be kept; rugby footage is broadcaster-owned"],
        style="cultural_mashup", alt_styles=["interview_drop"], account="folk_beats",
        footage_queries=["all blacks haka", "tonga sipi tau", "samoa siva tau"]),
    "chinese_viral_cats_toletole_unclebao": dict(
        name="Chinese internet cats aura (Tole Tole, Uncle Bao) incl. ironic 'epic war' edits",
        low_competition=[5, "several small fan editors; trend peaked 2024-25"],
        automation_fit=[6, "clips are the owners' Douyin footage (restricted); the war-epic framing is montage-led"],
        footage_availability=[3, "all footage is the cat owners' own Douyin posts"],
        style="cultural_mashup", alt_styles=["china_cinematic"], account="absurd_aura",
        footage_queries=["tole tole cat", "uncle bao cat"]),
    "tom_cat_yara_yara_aura": dict(
        name="Tom cat 'Yara Yara' aura meme (Tom & Jerry template)",
        low_competition=[4, "meme template with copycats"],
        automation_fit=[6, "template-driven; Warner Bros footage restricted"],
        footage_availability=[2, "Tom & Jerry is Warner Bros property"],
        style="anime", account="absurd_aura", footage_queries=["tom and jerry tom angry"]),
    "italian_brainrot_meme_funk": dict(
        footage_availability=[3, "AI-generated meme characters with disputed rights; no licence source"],
        low_competition=[2, "huge volume, big music and reaction accounts; fast decay"],
        automation_fit=[7, "character images + funk audio: stills-led montage"],
        style="cultural_mashup", alt_styles=["anime"], account="absurd_aura",
        footage_queries=["tung tung tung sahur", "tralalero tralala"]),
    "shark_tank_absurd_hardest_edit": dict(
        name="'Hardest ___ edit ever?' on absurd subjects (Shark Tank pitches)",
        low_competition=[8, "one account evidenced and it stopped posting the format"],
        automation_fit=[5, "the joke needs a well-chosen absurd subject and pitch line"],
        style="interview_drop", alt_styles=["palantir"], account="absurd_aura",
        footage_queries=["shark tank ring pitch", "scrub daddy shark tank"]),
    "pope_leo_xiv_edits": dict(
        footage_availability=[3, "Vatican Media footage terms not verified; event coverage is broadcaster-owned"],
        low_competition=[5, "event-driven; one big hit account"],
        automation_fit=[6, "event-bound (papal events); respectful framing required"],
        style="china_cinematic", alt_styles=["genius"], account="absurd_aura",
        footage_queries=["pope leo xiv", "vatican balcony"]),
    "ronald_mcdonald_edits": dict(
        low_competition=[8, "two small editors with one-off hits"],
        automation_fit=[5, "depends on RackaRacka clips (restricted); novelty"],
        style="nba", alt_styles=["corporate_dystopia"], account="absurd_aura",
        footage_queries=["rackaracka ronald mcdonald"]),
    "railfan_train_edits": dict(
        merge=["japanese_train_funk_edits"], name="Railfan train edits (Czech/Polish locomotives, Japanese trains, metros)",
        low_competition=[7, "active tags but few high-craft editors"],
        automation_fit=[8, "interchangeable trackside footage, montage-led; self-shot is permitted"],
        style="china_cinematic", alt_styles=["corporate_dystopia"], account="machines",
        footage_queries=["locomotive trackside", "train passing"]),
    "ocean_liner_edits": dict(
        low_competition=[7, "several small accounts tagging each other"],
        automation_fit=[8, "archival photos as stills + film clips"],
        footage_availability=[6, "pre-1930 liner photographs are largely public domain; films restricted"],
        style="genius", alt_styles=["china_cinematic"], account="machines",
        footage_queries=["ss united states", "rms olympic photo"]),
    "everyday_object_cinematic_edits": dict(
        low_competition=[5, "one dominant creator, no copycat surfaced"],
        automation_fit=[4, "depends on self-shot cinematic product footage (camera work, not editing)"],
        style="corporate_dystopia", account="machines", footage_queries=["self-shot object footage"]),
    "bird_aura_tuff_edits": dict(
        footage_availability=[5, "abundant wildlife clips; CC-licensed ones exist on Commons but licences are per file (not cited)"],
        low_competition=[4, "many one-off 'bird aura' posts"],
        automation_fit=[8, "wildlife clips are interchangeable: montage-led"],
        style="nba", alt_styles=["cultural_mashup"], account="absurd_aura",
        footage_queries=["seagull", "razorbill", "pigeon slow motion"]),
    "aura_of_letter_template": dict(
        low_competition=[4, "the creator plus copycats; template peaked late 2025"],
        automation_fit=[6, "needs a character set per letter; restricted character footage"],
        style="anime", account="absurd_aura", footage_queries=["characters starting with letter"]),
    "uk_student_internship_larp": dict(
        low_competition=[5, "many face-led student creators"],
        automation_fit=[3, "face-led, creator's own life; the engine cannot supply that"],
        style="techno_renaissance", account="", footage_queries=[]),
    "farm_machinery_edits": dict(
        low_competition=[6, "dealer-promoted tag, mid-size accounts"],
        automation_fit=[8, "interchangeable machinery footage"],
        style="nba", account="machines", footage_queries=["fendt tractor", "combine harvester"]),
    "lezginka_caucasus_dance": dict(
        low_competition=[6, "one established compilation account; top clips are dancers' own posts"],
        automation_fit=[4, "dance timing must be kept; footage is performers' own (restricted)"],
        style="cultural_mashup", account="folk_beats", footage_queries=["lezginka dance"]),
    "ottoman_mehter_edits": dict(
        name="Ottoman / Mehmed II aura on the mehter march",
        low_competition=[4, "crowded on the Turkish side, thinner in English"],
        automation_fit=[7, "paintings + series clips over a traditional march; stills-led"],
        footage_availability=[6, "Ottoman-era paintings public domain; Mehter videos on Commons; series restricted"],
        style="china_cinematic", alt_styles=["genius"], account="empire_history",
        footage_queries=["mehter band", "fall of constantinople painting"]),
    "hasidic_jewish_dance_techno": dict(
        name="Hasidic wedding dance x techno / hardstyle mashups",
        low_competition=[7, "no dedicated small edit account; scattered one-offs"],
        automation_fit=[4, "dance timing must be kept; community footage restricted; framing must be affectionate"],
        style="cultural_mashup", account="folk_beats", footage_queries=["hasidic wedding dance"]),
    "christian_orthodox_jesus_edits": dict(
        low_competition=[3, "large edit accounts and many small ones"],
        automation_fit=[7, "public-domain icons and paintings as stills; chant x phonk"],
        footage_availability=[7, "icons and Renaissance religious art are public domain"],
        style="genius", alt_styles=["techno_renaissance"], account="folk_beats",
        footage_queries=["orthodox icon", "byzantine chant"]),
    "mongolian_throat_singing": dict(
        low_competition=[7, "performers dominate; no small edit account found"],
        automation_fit=[6, "steppe/horse footage + throat-singing tracks; performance footage restricted"],
        style="china_cinematic", alt_styles=["cultural_mashup"], account="folk_beats",
        footage_queries=["mongolian steppe horses", "throat singing"]),
    "byzantine_constantinople_chant": dict(
        low_competition=[7, "small; rides the broader Roman meme"],
        automation_fit=[7, "paintings/maps + chant; stills-led"],
        footage_availability=[6, "Byzantine art public domain; Commons chant audio; game footage unclear"],
        style="genius", alt_styles=["china_cinematic"], account="empire_history",
        footage_queries=["hagia sophia", "byzantine mosaic"]),
    "dabke_zaffe_arab_wedding": dict(
        low_competition=[7, "wedding-vendor content, few edit accounts"],
        automation_fit=[4, "dance timing must be kept; private wedding footage"],
        style="cultural_mashup", account="folk_beats", footage_queries=["dabke"]),
    "cossack_hopak_hardbass": dict(
        low_competition=[6, "one dominant mid-size account; trend past peak"],
        automation_fit=[5, "dance clips must keep their timing"],
        style="cultural_mashup", account="folk_beats", footage_queries=["hopak dance"]),
    "monk_chant_techno": dict(
        low_competition=[8, "music-producer content rather than an edit niche"],
        automation_fit=[7, "monastery/landscape footage + chant x techno"],
        style="china_cinematic", account="folk_beats", footage_queries=["monks chanting", "monastery"]),
}

KEEP = {
    C: ["alex_karp_palantir", "peter_thiel", "american_defense_tech_stack", "elon_tesla_roadster", "ai_labs_agi",
        "wall_street_banks", "hedge_fund_quant", "bobby_fischer_aura", "magnus_carlsen_gm_aura",
        "napoleon_bonaparte_aura", "ancient_commanders_aura", "nation_empire_edits", "victor_gao_china_statecraft",
        "china_cyberpunk_megacity", "lee_kuan_yew_singapore", "physics_genius_edits", "nasa_artemis_space",
        "blade_runner_2049_cyberpunk", "corporate_dystopia_tv", "dune_paul_atreides"],
    S: ["max_verstappen", "lewis_hamilton", "charles_leclerc", "kimi_antonelli", "gervonta_davis", "ilia_topuria",
        "oleksandr_usyk", "alex_honnold_free_solo", "isle_of_man_tt", "classic_rally_legends",
        "victor_wembanyama_alien", "lebron_james_legacy", "new_york_knicks_title_era", "anthony_edwards_ant",
        "lamine_yamal_barcelona", "neymar_skills_aep", "champions_league_coach_rivalries", "detroit_lions",
        "patrick_mahomes_chiefs", "nhl_young_stars_celebrini_bedard"],
    I: ["italian_brainrot_meme_funk", "shark_tank_absurd_hardest_edit", "pope_leo_xiv_edits", "ronald_mcdonald_edits",
        "railfan_train_edits", "ocean_liner_edits", "bird_aura_tuff_edits",
        "aura_of_letter_template", "farm_machinery_edits", "lezginka_caucasus_dance", "ottoman_mehter_edits",
        "hasidic_jewish_dance_techno", "christian_orthodox_jesus_edits", "mongolian_throat_singing",
        "byzantine_constantinople_chant", "dabke_zaffe_arab_wedding", "monk_chant_techno",
        "pacific_haka_war_dance_edits", "chinese_viral_cats_toletole_unclebao", "tom_cat_yara_yara_aura"],
}

ACCOUNTS = [
    dict(id="technocapital", name="Techno-capital aura (Palantir, Thiel, defense tech, AI, space)", category=C,
         rationale="The strongest corporate cluster: many tiny accounts win on Karp/Thiel/defense-tech; DVIDS, NASA "
                   "and SpaceX give permitted footage; the engine's palantir/ai styles already target it."),
    dict(id="high_finance", name="High finance prestige (banks, PE, quant)", category=C,
         rationale="econpill shows brand-new prestige-firm edits median >1M views; one account evidenced, so a test."),
    dict(id="grandmasters", name="Geniuses & grandmasters (chess, physics)", category=C,
         rationale="Fischer/Magnus/physics edits: archive photos + CC0 chess renders = high automation and permitted footage."),
    dict(id="empire_history", name="Empire history aura (Napoleon, Rome, Prussia, Ottoman, Byzantium)", category=C,
         rationale="The deepest bench of repeatable tiny accounts; public-domain paintings make it the safest footage story."),
    dict(id="statecraft", name="Statecraft & megacities (China, Singapore)", category=C,
         rationale="Statecraft speech edits are news-driven with very high views but politically sensitive; "
                   "night-megacity and Singapore edits are the safer, evergreen side of the same audience."),
    dict(id="f1", name="F1 drivers", category=S,
         rationale="Several small multi-driver accounts break out every GP; footage is FOM-restricted (claim risk)."),
    dict(id="combat", name="Combat sports (Tank, Topuria, Usyk)", category=S,
         rationale="Knockout edits: dedicated tiny accounts with 15-20x medians."),
    dict(id="extreme", name="Extreme & speed (Honnold, TT, rally)", category=S,
         rationale="Low competition; interchangeable footage suits automation; Yosemite B-roll is public domain."),
    dict(id="hoops", name="NBA aura", category=S, rationale="Wemby/GOAT/Knicks: steady small-account hits; restricted footage."),
    dict(id="football", name="Football (soccer) aura", category=S,
         rationale="Biggest views but most crowded; coach rivalries are the open lane."),
    dict(id="gridiron_ice", name="NFL & NHL", category=S, rationale="Lions/NHL: low competition, loyal fanbases."),
    dict(id="absurd_aura", name="Absurd aura (brainrot, birds, Shark Tank, Ronald)", category=I,
         rationale="Ironic one-off formats with huge ceilings; needs fast trend-timing."),
    dict(id="folk_beats", name="Folk beats (lezginka, Hasidic, throat singing, chant)", category=I,
         rationale="Cultural mashups: high views, low edit competition; ethics and dance-timing constraints."),
    dict(id="machines", name="Machines & liners (trains, ocean liners, farm machines)", category=I,
         rationale="Loyal hobby audiences, self-shot or archival footage, low competition, lower ceiling."),
]


def main() -> None:
    niches = {}
    for cat, ids in KEEP.items():
        assert len(ids) == len(set(ids)), cat
        for nid in ids:
            niches[nid] = dict(N[nid], category=cat)
    OUT.write_text(json.dumps({"niches": niches, "accounts": [
        dict(a, niches=[n for n in niches if niches[n].get("account") == a["id"]]) for a in ACCOUNTS]},
        indent=1, ensure_ascii=False) + "\n")
    print({c: len(v) for c, v in KEEP.items()})


if __name__ == "__main__":
    main()

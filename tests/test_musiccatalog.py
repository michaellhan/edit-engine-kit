"""Music catalog: valid tags, edit-type reading, pairing suggestions, the director's catalog line."""

import json

import pytest

from edit_engine import musiccatalog as mc
from edit_engine.ai.concepts import concept_prompt
from edit_engine.ai.design import MusicOption


def test_every_song_is_tagged_with_known_lanes_and_edit_types():
    lanes, types = set(mc.load()["lanes"]), set(mc.edit_types())
    stems = [s["stem"] for s in mc.songs()]
    assert len(stems) == len(set(stems))
    for s in mc.songs():
        assert s["lane"] in lanes, s["stem"]
        assert s["fits"] and set(s["fits"]) <= types, s["stem"]
        assert 1 <= s["energy"] <= 5 and s["vocals"] in mc.VOCALS, (s["stem"], s["vocals"])
        assert s.get("rating", "") in mc.RATING_WEIGHT
    for et in mc.edit_types().values():
        assert set(et["lanes"]) <= lanes and et["words"]
    assert mc.invalid() == []  # what `musiccatalog check` reports


def test_off_schema_tags_are_caught_by_check_and_use(tmp_path, monkeypatch, capsys):
    """Catalog sessions wrote free-text vocals ("male", "crooner", "rap + sung", "none before the drop"): `check`
    names them and exits 1, and `use` refuses to put such a song under an edit."""
    assert set(mc.VOCALS) == {"rap", "sung", "chant", "vocoder", "none"}
    data = json.loads(mc.CATALOG.read_text())
    good, bad = data["songs"][0], data["songs"][1]
    assert mc.problems(good, data) == []
    for v in ("male", "crooner", "rap + sung", "none before the drop", "instrumental", None):
        assert any("vocals" in p for p in mc.problems({**good, "vocals": v}, data)), v
    assert mc.problems({**good, "energy": 6, "fits": ["not_a_type"], "rating": None}, data) != []
    bad["vocals"] = "male"
    data["songs"].append(dict(good))  # a stem tagged twice
    cat = tmp_path / "music_catalog.json"
    cat.write_text(json.dumps(data))
    monkeypatch.setattr(mc, "CATALOG", cat)
    monkeypatch.setattr(mc, "check", lambda root=mc.ASSETS: [])
    mc.load.cache_clear()
    try:
        assert {f"{bad['stem']}: " + mc.problems(bad, data)[0], f"{good['stem']}: stem used twice"} <= set(mc.invalid())
        assert mc.main(["check"]) == 1
        assert f"{bad['stem']}: vocals 'male'" in capsys.readouterr().err
        with pytest.raises(ValueError, match="vocals 'male'"):
            mc.use(bad["stem"], "test-edit")
        assert "used_by" not in mc.song(bad["stem"]) or "test-edit" not in mc.song(bad["stem"])["used_by"]
        assert "test-edit" in mc.use(good["stem"], "test-edit")
    finally:
        mc.load.cache_clear()


def test_types_for_reads_the_edit_type_from_a_topic():
    assert mc.types_for("rage")[0][0] == "rage"
    assert mc.types_for("Kobe Bryant tribute, RIP")[0][0] == "sad"
    assert mc.types_for("Napoleon's empire and his wars")[0][0] == "epic"
    assert mc.types_for("Isle of Man TT bikes racing")[0][0] == "speed"
    assert mc.types_for("a cooking video") == []
    # reference evidence (docs/REFERENCES.md): a game told with its commentary is a storyline, soft music under it
    assert mc.types_for("Wemby comeback storyline with commentary")[0][0] == "storyline"
    assert mc.edit_types()["aura"]["lanes"][0] == "uk_rap"  # ajm_films movie-dialogue aura edits run UK rap


def test_suggest_pairs_by_type_and_ranks_loved_songs_higher(monkeypatch):
    monkeypatch.setattr("edit_engine.songverdict.recent_songs", lambda: ())  # not this machine's job history
    rage = mc.suggest(edit_type="rage", n=50, on_disk=False)
    assert rage and all("rage" in p.song["fits"] for p in rage)
    top = rage[0].song
    assert top["lane"] in mc.edit_types()["rage"]["lanes"] and top.get("rating") == "love"
    # a sad edit gets sad / nostalgic music, not the hype songs the user loves
    sad = mc.suggest(edit_type="sad", n=5, on_disk=False)
    assert all(p.song["lane"] in {"sad_cinematic", "slowed_rap", "nostalgic", "epic_orchestral", "phonk",
                                  "dark_electronic", "dance_classic"} for p in sad)
    assert not any(p.song["stem"] == "skepta_shutdown" for p in sad)
    # a "no" heard alone ranks lower but is never banned (user: the right edit can make it work)
    s = dict(mc.song("vertigo_insensible_enouement"))
    no, _ = mc.score({**s, "rating": "no"}, [("sad", 1.0)])
    love, _ = mc.score({**s, "rating": "love"}, [("sad", 1.0)])
    assert 0 < no < love
    assert mc.suggest(edit_type="rage", n=50, on_disk=False, exclude=("mist_esdeekid_rico_ace",))[0].stem != \
        "mist_esdeekid_rico_ace"


def test_director_sees_the_catalog_line_and_the_pairing_guide():
    d = mc.describe("phantom_esdeekid_rico_ace@slowed")
    assert "Phantom" in d and "uk rap" in d and "rage" in d
    assert mc.describe("not_a_song") == ""
    opt = MusicOption(id="phantom_esdeekid_rico_ace", path="x.m4a", treatment="normal", tempo=98.0, duration=110.0,
                      bar_map="bar 1 ...")
    p = concept_prompt(topic="t", style_brief="", playbook="", feedback="", soundbites=[], sources={},
                       music=[opt], n=2)
    assert "catalog: \"Phantom\"" in p and "PAIR THE MUSIC TYPE WITH THE EDIT TYPE" in p


def test_pairing_verdict_outranks_the_songs_alone_rating():
    base = {"stem": "x", "title": "X", "lane": "sad_cinematic", "moods": ["sad"], "energy": 2, "vocals": "none",
            "fits": ["sad"], "rating": "no"}
    alone, _ = mc.score(base, [("sad", 1.0)])
    fits, _ = mc.score({**base, "pairs": {"sad": "fits"}}, [("sad", 1.0)])
    no, _ = mc.score({**base, "rating": "love", "pairs": {"sad": "no"}}, [("sad", 1.0)])
    assert fits > alone > no > 0
    # "fits" on a type the tags missed makes the song a candidate for it; other verdicts don't
    assert mc.score({**base, "pairs": {"rage": "fits"}}, [("rage", 1.0)])[0] > 0
    assert mc.score({**base, "pairs": {"rage": "maybe"}}, [("rage", 1.0)])[0] == 0


def test_refresh_reads_pairing_ratings(tmp_path, monkeypatch):
    import json

    page = tmp_path / "music-pairing"
    page.mkdir()
    stem = mc.songs()[0]["stem"]
    (page / "ratings.json").write_text(json.dumps({"folder": "music-pairing", "ratings": {
        f"sad/{stem}": {"r": "fits", "note": "perfect for a tribute"}, f"rage/{stem}": {"r": "no"},
        f"hype/{stem}": {"r": "", "t": "x"}}}))
    cat = tmp_path / "music_catalog.json"
    cat.write_text(mc.CATALOG.read_text())
    monkeypatch.setattr(mc, "CATALOG", cat)
    monkeypatch.setattr(mc, "PAIRING_PAGE", str(page))
    monkeypatch.setattr(mc, "TASTE_PAGES", ())
    mc.load.cache_clear()
    try:
        assert mc.refresh() == 1
        s = mc.song(stem)
        assert s["pairs"] == {"rage": "no", "sad": "fits"} and s["pair_notes"] == {"sad": "perfect for a tribute"}
        d = mc.describe(stem)
        assert "does NOT fit rage" in d and "fits sad / tribute / loss edits (\"perfect for a tribute\")" in d
        assert mc.refresh() == 0
    finally:
        mc.load.cache_clear()


def test_pairing_page_picks_cover_every_edit_type(tmp_path, monkeypatch):
    from edit_engine.musictaste import PAIR_VISUALS, pair_picks

    assert set(PAIR_VISUALS) == set(mc.edit_types())
    # Selection only checks availability. A worktree may contain just one production batch of songs.
    monkeypatch.setattr(mc, "find_file", lambda stem: tmp_path / f"{stem}.wav")
    monkeypatch.setattr(mc, "verdicts", lambda stem: {"bad": [], "good": [stem], "notes": {}})
    picks = pair_picks()
    assert set(picks) == set(mc.edit_types())
    for tid, p in picks.items():
        stems = [s["stem"] for s, _ in p]
        assert len(stems) == len(set(stems)) and len(stems) >= 3, tid
        assert sum(w for _, w in p) <= 1
        for s, wild in p:
            assert (tid not in s["fits"]) == wild or s.get("pairs", {}).get(tid) == "fits", (tid, s["stem"])


def test_used_songs_are_marked_and_skipped_when_fresh(tmp_path, monkeypatch):
    import json

    data = json.loads(mc.CATALOG.read_text())
    for s in data["songs"]:  # the live catalog can run out of unused songs for a type
        s.pop("used_by", None)
    cat = tmp_path / "music_catalog.json"
    cat.write_text(json.dumps(data))
    monkeypatch.setattr(mc, "CATALOG", cat)
    monkeypatch.setattr(mc, "verdicts", lambda stem: {"bad": [], "good": [stem], "loved": [], "notes": {}})
    mc.load.cache_clear()
    try:
        top = mc.suggest(edit_type="rage", n=1, on_disk=False, fresh=True)[0]
        assert "test-edit" in mc.use(top.stem, "test-edit")
        assert mc.use(top.stem, "test-edit").count("test-edit") == 1
        assert top.stem not in [p.stem for p in mc.suggest(edit_type="rage", n=50, on_disk=False, fresh=True)]
        again = [p for p in mc.suggest(edit_type="rage", n=50, on_disk=False) if p.stem == top.stem]
        assert again and "USED BY" in again[0].line()
    finally:
        mc.load.cache_clear()


def test_refresh_never_writes_a_null_rating(tmp_path, monkeypatch):
    """A cleared taste-page rating ("r": null) and a null already in the catalog both become "" (a RATING_WEIGHT
    key), so suggest() and the catalog check keep working."""
    import json

    data = json.loads(mc.CATALOG.read_text())
    a, b = data["songs"][0]["stem"], data["songs"][1]["stem"]
    data["songs"][1]["rating"] = None
    cat = tmp_path / "music_catalog.json"
    cat.write_text(json.dumps(data))
    monkeypatch.setattr(mc, "CATALOG", cat)
    monkeypatch.setattr(mc, "PAIRING_PAGE", str(tmp_path / "none"))
    monkeypatch.setattr(mc, "_taste_ratings", lambda: {a: {"r": None, "note": "kept"}})
    mc.load.cache_clear()
    try:
        mc.refresh()
        assert mc.song(a)["rating"] == "" and mc.song(a)["note"] == "kept"
        assert mc.song(b)["rating"] == ""
    finally:
        mc.load.cache_clear()


def test_an_over_used_lane_gives_way(tmp_path, monkeypatch):
    """"too much uk drill applies for all edits fix more niche songs": a lane past its fair share of the songs
    placed under edits has its songs ranked lower; lanes at or under it are untouched."""
    cat = tmp_path / "music_catalog.json"
    data = json.loads(mc.CATALOG.read_text())
    for s in data["songs"]:
        s["used_by"] = []
    uk = [s for s in data["songs"] if s["lane"] == "uk_rap"][:30]
    for i, s in enumerate(uk):
        s["used_by"] = [f"edit-{i}"]
    other = [s for s in data["songs"] if s["lane"] != "uk_rap"][:10]
    for i, s in enumerate(other):
        s["used_by"] = [f"other-{i}"]
    cat.write_text(json.dumps(data))
    monkeypatch.setattr(mc, "CATALOG", cat)
    monkeypatch.setattr("edit_engine.songverdict.recent_songs", lambda: ())
    mc.load.cache_clear()
    try:
        tired = mc.lane_tiredness()
        assert mc.LANE_TIRE_FLOOR <= tired["uk_rap"] < 0.8 and all(v < 1 for v in tired.values())
        assert all(lane == "uk_rap" or v > tired["uk_rap"] for lane, v in tired.items())
        p = next(p for p in mc.suggest(edit_type="aura", n=200, on_disk=False) if p.song["lane"] == "uk_rap")
        raw, _ = mc.score(p.song, [("aura", 1.0)])
        tier = mc.TREND_WEIGHT[mc.tiktok_tier(p.song)[0]] * mc.REJECTED_WEIGHT ** len(mc.verdicts(p.stem)["bad"])
        assert p.score == pytest.approx(raw * tier * tired["uk_rap"], abs=2e-3)
    finally:
        mc.load.cache_clear()


def test_hard_no_songs_are_never_offered_and_the_director_is_told(monkeypatch):
    """User rule trending-tiktok-audio-only (2026-12-02): classic rock, oldies, novelty, national songs and a film's
    own theme are hard nos, whatever the topic."""
    summer = mc.song("summer_of_69_bryan_adams") or next(s for s in mc.songs() if s["title"] == "Summer of 69")
    assert mc.hard_no(summer) == "classic and dad rock"
    for et in mc.edit_types():
        assert not [p for p in mc.suggest(edit_type=et, n=500, on_disk=False, any_song=True) if mc.hard_no(p.song)]
    assert "HARD NO" in mc.describe(summer["stem"])
    assert "TRENDING TIKTOK AUDIOS ONLY" in mc.pairing_guide()


def test_suggest_offers_only_tiktok_tiered_songs_unless_any(monkeypatch):
    monkeypatch.setattr(mc, "verdicts", lambda stem: {"bad": [], "good": [], "notes": {}})
    monkeypatch.setattr(mc, "trending_info", lambda s: {"accounts": 9} if s["stem"] == "not_like_us_kendrick_lamar"
                        else None)
    strict = mc.suggest(edit_type="hype", n=500, on_disk=False)
    assert strict and all(mc.tiktok_tier(p.song)[0] in mc.OK_TIERS for p in strict)
    assert strict[0].stem == "not_like_us_kendrick_lamar" or any(p.stem == "not_like_us_kendrick_lamar" for p in strict)
    loose = mc.suggest(edit_type="hype", n=500, on_disk=False, any_song=True)
    assert len(loose) > len(strict) and any(mc.tiktok_tier(p.song)[0] not in mc.OK_TIERS for p in loose)


def test_one_account_is_not_a_trend_and_edit_audio_is_not_offered(monkeypatch):
    """The user, 2026-12-02: "just use what's trending on tiktok no need to be experimental there". A sound one edit
    account used in 45 days is "seen", a phonk / funk lane guess is "edit_audio": neither is offered or allowed."""
    monkeypatch.setenv(mc.GATE_ENV, "on")
    monkeypatch.setattr(mc, "verdicts", lambda stem: {"bad": [], "good": [], "notes": {}})
    accounts = {"not_like_us_kendrick_lamar": 2}
    funk = next(s for s in mc.songs() if s["lane"] == "funk" and not mc.hard_no(s) and "hype" in s["fits"])
    accounts[funk["stem"]] = 1
    monkeypatch.setattr(mc, "trending_info", lambda s: {"accounts": accounts[s["stem"]]} if s["stem"] in accounts
                        else None)
    assert mc.tiktok_tier(mc.song("not_like_us_kendrick_lamar"))[0] == "trending"
    assert mc.tiktok_tier(funk)[0] == "seen"
    offered = {p.stem for p in mc.suggest(edit_type="hype", n=500, on_disk=False)}
    assert offered == {"not_like_us_kendrick_lamar"}
    refuse, _ = mc.song_guard(f"music/{funk['stem']}.m4a", topic="anyone", name="anyone-new-edit")
    assert refuse and "not a trending TikTok sound" in refuse[0] and "no need to be experimental" in refuse[0]
    assert "NOT a trending TikTok sound" in mc.describe(funk["stem"])
    refuse, notes = mc.song_guard("music/not_like_us_kendrick_lamar.m4a", topic="anyone")
    assert not refuse and any("2 edit accounts" in n for n in notes)


def test_song_guard_allows_an_untrending_song_only_when_asked_heard_or_rendered(tmp_path, monkeypatch):
    monkeypatch.setenv(mc.GATE_ENV, "on")
    monkeypatch.setattr(mc, "verdicts", lambda stem: {"bad": [], "good": [], "notes": {}})
    monkeypatch.setattr(mc, "trending_info", lambda s: None)
    s = next(s for s in mc.songs() if not mc.hard_no(s) and s["lane"] == "uk_rap")
    path = f"music/{s['stem']}.m4a"
    monkeypatch.chdir(tmp_path)
    assert mc.song_guard(path, topic="x", name="x-new")[0]
    refuse, notes = mc.song_guard(path, topic="x", name="x-new", asked="use this song for x")
    assert not refuse and any("the user asked for it" in n for n in notes)
    (tmp_path / "output" / "x").mkdir(parents=True)
    (tmp_path / "output" / "x" / "x-old.mp4").write_bytes(b"")
    refuse, notes = mc.song_guard(path, topic="x", name="x-old")
    assert not refuse and any("rerender" in n for n in notes)
    (tmp_path / "output" / ".offloaded").mkdir()
    manifest = {"host": "macbook", "files": [{"rel": "x/x-moved.mp4"}]}  # renderclean's list of moved renders
    (tmp_path / "output" / ".offloaded" / "macbook.json").write_text(json.dumps(manifest))
    assert not mc.song_guard(path, topic="x", name="x-moved")[0]
    assert mc.song_guard(path, topic="x", name="x-move")[0]


def test_a_song_rejected_inside_an_edit_ranks_lower(monkeypatch):
    monkeypatch.setattr(mc, "trending_info", lambda s: None)
    monkeypatch.setattr(mc, "verdicts", lambda stem: {"bad": [], "good": [], "notes": {}})
    picks = mc.suggest(edit_type="hype", n=500, on_disk=False, any_song=True)
    target = picks[0]
    monkeypatch.setattr(mc, "verdicts", lambda stem: {"bad": ["x", "y"] if stem == target.stem else [], "good": [],
                                                      "notes": {}})
    again = {p.stem: p.score for p in mc.suggest(edit_type="hype", n=500, on_disk=False, any_song=True)}
    assert again[target.stem] == pytest.approx(target.score * mc.REJECTED_WEIGHT ** 2, rel=0.02)


def test_use_refuses_hard_no_and_title_puns_unless_heard_in_the_scene(tmp_path, monkeypatch):
    cat = tmp_path / "music_catalog.json"
    cat.write_text(mc.CATALOG.read_text())
    monkeypatch.setattr(mc, "CATALOG", cat)
    mc.load.cache_clear()
    try:
        rock = next(s for s in mc.songs() if s["lane"] == "rock")
        with pytest.raises(ValueError, match="hard no"):
            mc.use(rock["stem"], "some-edit")
        assert "scene-edit" in mc.use(rock["stem"], "scene-edit", scene="the song plays in the scene")
        ok = next(s for s in mc.songs() if not mc.hard_no(s) and s["title"].split()[0].isalpha()
                  and len(s["title"].split()[0]) >= 5 and not mc.problems(s))
        topic = ok["title"].split()[0].lower() + "-smith"
        with pytest.raises(ValueError, match="title pun"):
            mc.use(ok["stem"], topic)
    finally:
        mc.load.cache_clear()


def test_title_pun_reads_the_topic_not_filler_words():
    assert mc.title_pun({"title": "Jessica"}, "jessica-ennis-hill") == "jessica"
    assert mc.title_pun({"title": "Summer of 69"}, "summer-mcintosh") == "summer"
    assert mc.title_pun({"title": "Another Love"}, "love-island") == ""
    assert mc.title_pun({"title": "Dernière danse"}, "teddy-riner") == ""


def test_song_guard_refuses_a_hard_no_song_in_a_spec(monkeypatch):
    monkeypatch.setenv(mc.GATE_ENV, "on")
    rock = next(s for s in mc.songs() if s["lane"] == "rock")
    refuse, _ = mc.song_guard(f"music/{rock['stem']}.m4a", topic="anyone")
    assert refuse and "hard no" in refuse[0]
    refuse, notes = mc.song_guard(f"music/{rock['stem']}.m4a", scene="heard in the film's scene", topic="anyone")
    assert not refuse and any("heard in the scene" in n for n in notes)
    refuse, notes = mc.song_guard("music/not_in_the_catalog_at_all.m4a")
    assert refuse and "not in the music catalog" in refuse[0]
    refuse, notes = mc.song_guard("music/not_in_the_catalog_at_all.m4a", asked="the user named it")
    assert not refuse and "not in the music catalog" in notes[0]


def test_songs_from_loved_edits_come_first_and_stay_in_fresh(monkeypatch):
    """The user, 2026-12-15: "all the edits I've liked, make sure it frequently uses the songs in them". A song from a
    loved edit outranks a trending one of equal fit, `fresh` keeps it, and one the last edits used steps back."""
    used = next(s for s in mc.songs() if s.get("used_by") and not mc.hard_no(s) and "hype" in s["fits"]
                and mc.score(s, [("hype", 1.0)])[0] > 0)
    loved = {"bad": [], "good": [], "loved": ["some-edit"], "notes": {}}
    none = {"bad": [], "good": [], "loved": [], "notes": {}}
    monkeypatch.setattr(mc, "verdicts", lambda stem: loved if stem == used["stem"] else none)
    monkeypatch.setattr(mc, "trending_info", lambda s: {"accounts": 9})
    monkeypatch.setattr("edit_engine.songverdict.recent_songs", lambda: ())
    assert mc.tiktok_tier(used)[0] == "loved" and mc.TREND_WEIGHT["loved"] > mc.TREND_WEIGHT["trending"]
    fresh = {p.stem: p.score for p in mc.suggest(edit_type="hype", n=500, on_disk=False, fresh=True)}
    assert used["stem"] in fresh
    assert all(not mc.song(st).get("used_by") for st in fresh if st != used["stem"])
    monkeypatch.setattr("edit_engine.songverdict.recent_songs", lambda: (used["stem"],))
    again = {p.stem: p.score for p in mc.suggest(edit_type="hype", n=500, on_disk=False, fresh=True)}
    assert again[used["stem"]] < fresh[used["stem"]]

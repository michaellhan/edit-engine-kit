import json

from edit_engine import songverdict as sv


def test_song_complaints_are_told_apart_from_timing_notes():
    bad = ["Wrong song", "Song doesn't fit", "song sucks good potential tho", "hate this song genre stop doing thes",
           "music sucks don tuse this type of music", "horrible song don tuse", "bad song rest fine",
           "intro clip could be bit better maybe slightly diff song", "music isnt amazing", "dont love the music",
           "really dislike the music but solid concept", "i don't thinko song fits maybe?", "music too slow and boring"]
    good = ["Song fits; some better clips", "solid good song add effects", "great music and intro"]
    neutral = ["music should start earlier", "music needs to start earlier into intro clip", "bad transition",
               "intro clip cut off fix for all cips"]
    assert all(sv.classify("ok", n) == "bad" for n in bad), [n for n in bad if sv.classify("ok", n) != "bad"]
    assert all(sv.classify("ok", n) == "good" for n in good)
    assert all(sv.classify("ok", n) == "" for n in neutral), [n for n in neutral if sv.classify("ok", n)]
    assert sv.classify("love", "") == "good" and sv.classify("love", "zoom weird") == "good"
    assert sv.classify("no", "") == ""


def test_verdicts_follow_the_edit_to_its_song(tmp_path):
    jobs = tmp_path / "jobs"
    for name, song in [("20261201-195423-mog-summer-mcintosh-summer-of-69", "summer_of_69_bryan_adams"),
                       ("20261202-010101-story-teddy-riner-derniere-danse", "derniere_danse_indila")]:
        (jobs / name).mkdir(parents=True)
        (jobs / name / "plan.json").write_text(json.dumps({"audio": {"source_path": f"/x/music/{song}.m4a"}}))
    songs = [{"stem": "summer_of_69_bryan_adams", "used_by": ["summer-mcintosh"]},
             {"stem": "derniere_danse_indila", "used_by": []}, {"stem": "chan_chan", "used_by": ["mijain-lopez"]}]
    ratings = {"summer-mcintosh-summer-of-69": {"r": "no", "note": "hate this song genre", "t": "1"},
               "teddy-riner-derniere-danse-fourth-gold": {"r": "love", "note": "", "t": "2"},
               "mijain-lopez-chan-chan-shoes": {"r": "ok", "note": "Song doesn't fit", "t": "3"}}
    out = sv.compute(ratings, songs, jobs)
    assert out["summer_of_69_bryan_adams"]["bad"] == ["summer-mcintosh-summer-of-69"]
    assert out["derniere_danse_indila"]["good"] == ["teddy-riner-derniere-danse-fourth-gold"]  # job name is shorter
    assert out["derniere_danse_indila"]["loved"] == ["teddy-riner-derniere-danse-fourth-gold"]
    assert out["summer_of_69_bryan_adams"]["loved"] == []
    assert out["chan_chan"]["bad"] == ["mijain-lopez-chan-chan-shoes"]  # no job: the catalog's used_by topic


def test_stale_verdicts_are_kept_when_ratings_cannot_be_read(tmp_path, monkeypatch):
    """The mini has the ratings file but lists none of the user's browsers: refresh() gives {}. The saved verdicts
    must still load, or every loved song is refused as "not trending" once the file is 6 h old."""
    import json
    import os

    from edit_engine import songverdict

    out = tmp_path / "song_verdicts.json"
    out.write_text(json.dumps({"songs": {"alors_on_danse_stromae": {"bad": [], "good": [], "loved": ["x"], "notes": {}}}}))
    old = out.stat().st_mtime - songverdict.STALE_S - 60
    os.utime(out, (old, old))
    ratings = tmp_path / "ratings.json"
    ratings.write_text("{}")
    monkeypatch.setattr(songverdict, "OUT", out)
    monkeypatch.setattr(songverdict, "RATINGS", ratings)
    monkeypatch.setattr(songverdict, "refresh", lambda path=out: {})
    songverdict.load.cache_clear()
    try:
        assert songverdict.load()["alors_on_danse_stromae"]["loved"] == ["x"]
    finally:
        songverdict.load.cache_clear()

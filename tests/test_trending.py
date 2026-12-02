"""Trending sounds: name normalisation, scoring / ranking on fake entries, trending_rank matching (offline)."""

from __future__ import annotations

import json

import pytest

from edit_engine import trending as tr

NOW = 1_796_300_000  # 2026-12-03 12:13 UTC
DAY = 86_400


# ---------------------------------------------------------------- normalisation

@pytest.mark.parametrize("raw, base, variant", [
    ("EXCALIBUR (Slowed)", "EXCALIBUR", "slowed"),
    ("BLOODY BRAZIL (Ultra Slowed)", "BLOODY BRAZIL", "ultra slowed"),
    ("2 30de (Mega Slowed)", "2 30de", "mega slowed"),
    ("Sage - Slowed + Reverb", "Sage", "slowed + reverb"),
    ("Mist slowed and reverb", "Mist", "slowed + reverb"),
    ("Runaway [Sped Up]", "Runaway", "sped up"),
    ("Metamorphosis (Speed Up)", "Metamorphosis", "sped up"),
    ("MONTAGEM XONADA (Phonk Remix)", "MONTAGEM XONADA", "phonk remix"),
    ("Deadz (feat. 2 Chainz)", "Deadz", None),
    ("Goat ft. Someone", "Goat", None),
    ("-36 Degrees (Interlude)", "-36 Degrees (Interlude)", None),
    ("MOGGNU", "MOGGNU", None),
    ("mankind -slowed", "mankind", "slowed"),
    ("BUCKSHOTS Super Slowed", "BUCKSHOTS", "super slowed"),
])
def test_split_variant(raw, base, variant):
    assert tr.split_variant(raw) == (base, variant)


def test_title_key_ignores_case_punctuation_fonts_and_labels():
    assert tr.title_key("EXCALIBUR (Slowed)") == tr.title_key("excalibur") == "excalibur"
    assert tr.title_key("Shotta's") == "shottas"
    assert tr.title_key("𝐌𝐎𝐆𝐆𝐍𝐔") == "moggnu"
    assert tr.title_key("Pokémon") == tr.title_key("pokemon")


@pytest.mark.parametrize("track", ["original sound", "Original Sound - someone", "оригинальный звук", "Originalton",
                                   "son original", "âm thanh gốc", "原声", "audio originale", "оригінальний аудіозапис",
                                   "oryginalny dźwięk – vexi", "B5rk - orijinal ses"])
def test_original_sound_in_any_language(track):
    assert tr.is_original(track)


@pytest.mark.parametrize("track", ["Original Love", "Originals", "Fallen Angel", "", None])
def test_named_sound_is_not_original(track):
    assert not tr.is_original(track)


def test_artist_norms_and_overlap():
    assert tr.artist_norms("EsDeeKid, Rico Ace") == {"esdeekid", "ricoace"}
    assert tr.artist_norms(["HARDX", "HRXSTAL"]) == {"hardx", "hrxstal"}
    assert tr.artist_norms("Kanye West feat. Pusha T & Rick Ross") == {"kanyewest", "pushat", "rickross"}
    assert tr.artists_overlap(tr.artist_norms("JohnMichael howell"), tr.artist_norms("John Michael Howell"))
    assert tr.artists_overlap(tr.artist_norms("HARDX"), tr.artist_norms("HARDX, HRXSTAL"))
    assert not tr.artists_overlap(tr.artist_norms("Vincce"), tr.artist_norms("DXVDLYVICE"))


# ---------------------------------------------------------------- ranking

def _v(vid, days_ago, views, track, artists):
    return {"id": str(vid), "url": f"https://www.tiktok.com/@x/video/{vid}", "timestamp": NOW - days_ago * DAY,
            "views": views, "track": track, "artists": artists}


def _fixture():
    accounts = [{"handle": "a1", "niche": "anime"}, {"handle": "a2", "niche": "anime"},
                {"handle": "n1", "niche": "nba"}, {"handle": "f1", "niche": "motorsport"}]
    pulls = [
        {"ok": True, "handle": "a1", "videos": [
            _v(1, 2, 50_000, "EXCALIBUR (Slowed)", ["DXVDLYVICE"]),
            _v(2, 3, 900_000, "Lonely Hit", ["Solo Artist"]),
            _v(3, 4, 900_000, "Lonely Hit", ["Solo Artist"]),
            _v(4, 5, 10_000, "original sound", ["a1"]),
            _v(5, 80, 9_000_000, "Old Song", ["Someone"]),          # outside the 45-day window
        ]},
        {"ok": True, "handle": "a2", "videos": [
            _v(6, 1, 20_000, "EXCALIBUR", ["DXVDLYVICE"]),
            _v(7, 6, 3_000, "оригинальный звук", ["QKReign"]),
        ]},
        {"ok": True, "handle": "n1", "videos": [
            _v(8, 10, 1_000, "Excalibur (Super Slowed)", ["dxvdlyvice"]),
            _v(9, 12, 5_000, "original sound", ["QKReign"]),
            _v(10, 12, 7_000, "Excalibur", ["Other Band"]),          # same title, different artist: another song
        ]},
        {"ok": True, "handle": "f1", "videos": [_v(11, 3, 4_000, "Lonely Hit (Sped Up)", ["Remixer Guy"])]},
        {"ok": False, "handle": "gone", "error": "no videos listed"},
    ]
    return pulls, accounts


def test_build_merges_variants_and_ranks_by_accounts_first():
    pulls, accounts = _fixture()
    r = tr.build(pulls, accounts, days=45, now=NOW)
    top = r["sounds"][0]
    assert (top["title"], top["artist"]) == ("EXCALIBUR", "DXVDLYVICE")
    assert top["accounts"] == 3 and top["handles"] == ["a1", "a2", "n1"] and top["videos"] == 3
    assert top["variants"] == {"slowed": 1, "original": 1, "super slowed": 1}
    assert top["niches"] == {"anime": 2, "nba": 1}
    assert top["median_views"] == 20_000 and top["total_views"] == 71_000
    assert top["first_seen"] == "2026-11-23" and top["last_seen"] == "2026-12-02"
    assert top["samples"][0].endswith("/1") and len(top["samples"]) == 3
    assert top["rank"] == 1 and top["key"] == "excalibur|dxvdlyvice"
    # a 900K single-account song ranks below the 3-account one; the other "Excalibur" is its own entry
    titles = [(s["title"], s["artist"]) for s in r["sounds"]]
    assert ("Excalibur", "Other Band") in titles
    assert ("Old Song", "Someone") not in titles
    # the sped-up re-upload by another author is a separate sound (authors don't overlap)
    lonely = [s for s in r["sounds"] if s["title"] == "Lonely Hit"]
    assert sorted(s["accounts"] for s in lonely) == [1, 1]


def test_build_tallies_original_sound_and_shared_reuploads():
    pulls, accounts = _fixture()
    r = tr.build(pulls, accounts, days=45, now=NOW)
    assert r["videos"] == 10 and r["videos_original_sound"] == 3 and r["original_sound_share"] == 0.3
    u = r["unidentified"]
    assert u["by_niche"]["anime"]["original_sound"] == 2 and u["by_niche"]["nba"]["original_sound"] == 1
    shared = u["shared_original_sounds"]
    assert len(shared) == 1 and shared[0]["author"] == "QKReign" and shared[0]["handles"] == ["a2", "n1"]
    assert r["accounts_scanned"] == 5 and r["accounts_ok"] == 4
    assert r["accounts_failed"] == [{"handle": "gone", "error": "no videos listed"}]


def test_score_prefers_accounts_then_views_and_recency():
    assert tr.sound_score(2, 2, 1_000, 2_000, 10, 1) > tr.sound_score(1, 3, 1_000_000, 3_000_000, 1, 1)
    assert tr.sound_score(1, 1, 100_000, 100_000, 1, 1) > tr.sound_score(1, 1, 1_000, 1_000, 1, 1)
    assert tr.sound_score(1, 1, 1_000, 1_000, 1, 1) > tr.sound_score(1, 1, 1_000, 1_000, 40, 1)
    assert tr.sound_score(2, 2, 1_000, 2_000, 1, 2) > tr.sound_score(2, 2, 1_000, 2_000, 1, 1)


def test_build_is_deterministic_and_dump_round_trips():
    pulls, accounts = _fixture()
    a = tr.build(pulls, accounts, days=45, now=NOW)
    b = tr.build(list(pulls), accounts, days=45, now=NOW)
    assert a == b
    assert json.loads(tr.dump(a)) == a


def test_slim_keeps_sound_fields():
    e = {"id": "77", "url": "https://www.tiktok.com/@p/video/77", "timestamp": NOW, "view_count": 5, "like_count": 1,
         "track": "MOGGNU", "artists": ["HARDX", "HRXSTAL"], "album": "MOGGNU (Versions)", "title": "cap"}
    s = tr.slim(e, "p")
    assert s["track"] == "MOGGNU" and s["artists"] == ["HARDX", "HRXSTAL"] and s["views"] == 5
    assert tr.slim({"id": "9", "artist": "Solo"}, "p")["artists"] == ["Solo"]
    assert tr.slim({"id": "9"}, "p")["url"] == "https://www.tiktok.com/@p/video/9"


# ---------------------------------------------------------------- trending_rank

SOUNDS = [
    {"rank": 1, "key": "excalibur|dxvdlyvice", "title": "EXCALIBUR", "artist": "DXVDLYVICE", "variant": "slowed",
     "accounts": 5, "videos": 7, "median_views": 40_000, "score": 60.0, "niches": {"anime": 3}},
    {"rank": 2, "key": "moggnu|hardx", "title": "MOGGNU", "artist": "HARDX, HRXSTAL", "variant": None,
     "accounts": 3, "videos": 4, "median_views": 2_000, "score": 40.0, "niches": {"anime": 2}},
    {"rank": 3, "key": "fallenangel|johnmichaelhowell", "title": "Fallen Angel", "artist": "John Michael Howell",
     "variant": None, "accounts": 2, "videos": 3, "median_views": 51_000, "score": 30.0, "niches": {"anime": 1}},
    {"rank": 4, "key": "goat|ismailty", "title": "Goat", "artist": "ismailty", "variant": None,
     "accounts": 2, "videos": 2, "median_views": 9_000, "score": 25.0, "niches": {"fighting": 2}},
]


def test_rank_exact_ignores_case_labels_and_feat():
    m = tr.trending_rank("Excalibur (Super Slowed)", "dxvdlyvice", sounds=SOUNDS)
    assert m["rank"] == 1 and m["match"] == "exact" and m["variant"] == "slowed"
    m = tr.trending_rank("moggnu (feat. Someone)", "HRXSTAL", sounds=SOUNDS)
    assert m["rank"] == 2
    assert tr.trending_rank("Fallen Angel", "JohnMichael howell", sounds=SOUNDS)["rank"] == 3


def test_rank_title_only_needs_exact_title():
    assert tr.trending_rank("Goat", None, sounds=SOUNDS)["rank"] == 4
    assert tr.trending_rank("Goats", None, sounds=SOUNDS) is None


def test_rank_fuzzy_title_needs_matching_artist():
    m = tr.trending_rank("Fallen Angels", "John Michael Howell", sounds=SOUNDS)
    assert m["rank"] == 3 and m["match"] == "fuzzy" and m["similarity"] < 1
    assert tr.trending_rank("Fallen Angels", "Somebody Else", sounds=SOUNDS) is None


def test_rank_same_title_different_artist_is_none():
    assert tr.trending_rank("Goat", "Rapper Z", sounds=SOUNDS) is None
    assert tr.trending_rank("Something Else", "DXVDLYVICE", sounds=SOUNDS) is None
    assert tr.trending_rank("", "DXVDLYVICE", sounds=SOUNDS) is None


def test_checked_in_files_load():
    accounts = tr.load_accounts()
    handles = [a["handle"] for a in accounts]
    assert len(handles) == len(set(handles)) >= 60
    assert all(a.get("niche") for a in accounts)
    if tr.SOUNDS_PATH.exists():
        data = json.loads(tr.SOUNDS_PATH.read_text())
        assert data["fetched"] and data["source"] and isinstance(data["sounds"], list)
        assert all({"key", "title", "artist", "accounts", "videos", "median_views", "samples"} <= set(s)
                   for s in data["sounds"])


def test_release_promos_are_not_part_of_the_title():
    from edit_engine.trending import split_variant

    assert split_variant("AGRESSAO Out November 13")[0] == "AGRESSAO"
    assert split_variant("FUNK BATALLA UNRELEASED")[0] == "FUNK BATALLA"
    assert split_variant("SONG - out now")[0] == "SONG"
    assert split_variant("Way Out Now")[0] == "Way Out Now"  # a real title ending in "Out Now" stays
    assert split_variant("Lights Out")[0] == "Lights Out"

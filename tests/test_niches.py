"""Niche database: probe parsing, scoring, build (offline, probe mocked), and the checked-in database."""

from __future__ import annotations

import json

import pytest

from edit_engine.niches import build as nb
from edit_engine.niches import craft, db, probe
from edit_engine.niches.schema import Account, AccountSummary, NicheDB


def _video_page(views=291_400, followers=2_339, handle="casketbasket_", vid="7694077721118412045"):
    return {"webapp.video-detail": {"statusCode": 0, "itemInfo": {"itemStruct": {
        "id": vid, "desc": "“if you’re evil” #palantir #ai", "createTime": "1791417077",
        "video": {"duration": 23}, "author": {"uniqueId": handle, "verified": False},
        "stats": {"playCount": views, "diggCount": 43_700, "commentCount": 283, "shareCount": 5_996,
                  "collectCount": "6593"},
        "authorStats": {"followerCount": followers, "videoCount": 23},
        "music": {"id": "1", "title": "original sound", "authorName": handle, "original": True},
        "challenges": [{"title": "palantir"}, {"title": "AI"}]}}}}


def test_parse_video_keeps_probe_fields():
    v = probe.parse_video(_video_page(), "u")
    assert v["ok"] and v["views"] == 291_400 and v["saves"] == 6593 and v["author_followers"] == 2_339
    assert v["views_per_follower"] == pytest.approx(124.58, abs=0.01)
    assert v["hashtags"] == ["palantir", "ai"] and v["posted"] == "2026-10-07"
    assert v["url"] == "https://www.tiktok.com/@casketbasket_/video/7694077721118412045"
    assert v["fetched_at"]


def test_parse_video_missing_item_is_error_not_guess():
    v = probe.parse_video({"webapp.video-detail": {"statusCode": 10204}}, "u")
    assert v == {"ok": False, "url": "u", "error": "no item (status 10204)"}


def test_parse_profile_uses_heart_not_overflowing_heartcount():
    p = probe.parse_profile({"webapp.user-detail": {"userInfo": {
        "user": {"uniqueId": "Big", "signature": "", "verified": True},
        "stats": {"followerCount": 10, "heart": 2_700_000_000, "heartCount": -1_597_141_730, "videoCount": 3}}}},
        "big")
    assert p["likes"] == 2_700_000_000 and p["handle"] == "big"


def test_summarize_recent():
    vids = [{"views": v, "timestamp": 1_790_000_000 + i * 86_400} for i, v in enumerate(
        [1_000, 50_000, 200_000, 2_000_000, 10_000, 150_000, 5_000, 120_000])]
    s = probe.summarize_recent(vids, followers=20_000)
    assert s["n"] == 8 and s["median_views"] == 85_000 and s["share_over_100k"] == 0.5
    assert s["share_over_1m"] == 0.12 and s["median_views_per_follower"] == 4.25
    assert s["posts_per_week"] == 8.0
    assert probe.summarize_recent([], 10) == {"n": 0}


def test_handle_of():
    assert probe.handle_of("https://www.tiktok.com/@Econpill/video/1") == "econpill"
    assert probe.handle_of("@x.y_z") == "x.y_z"


def _acc(handle, followers, **summ):
    return Account(handle=handle, url="u", followers=followers, recent=AccountSummary(n=20, **summ))


def test_repeatable_needs_small_and_consistent():
    assert nb.is_repeatable(_acc("a", 30_000, median_views_per_follower=2.5, share_over_100k=0.1))
    assert nb.is_repeatable(_acc("b", 30_000, median_views_per_follower=0.2, share_over_100k=0.4))
    assert not nb.is_repeatable(_acc("c", 30_000, median_views_per_follower=0.2, share_over_100k=0.05))
    assert not nb.is_repeatable(_acc("d", 500_000, median_views_per_follower=3, share_over_100k=1))


def test_scores_bounded_and_monotonic():
    lo = nb.NicheMetrics(videos=3, median_views=40_000, median_views_per_follower_small=1.2)
    hi = nb.NicheMetrics(videos=3, median_views=3_000_000, median_views_per_follower_small=150)
    a, b = nb.viral_score(lo).value, nb.viral_score(hi).value
    assert 0 <= a < b <= 10
    strong = [_acc("a", 20_000, share_over_100k=0.9, share_over_followers=1, median_views_per_follower=20),
              _acc("b", 40_000, share_over_100k=0.7, share_over_followers=1, median_views_per_follower=8)]
    assert nb.repeat_score(strong).value > nb.repeat_score(strong[:1]).value > 0
    assert nb.repeat_score([]).value == 0


def test_build_reverifies_and_drops_unfetchable(tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "research").mkdir(parents=True)
    raw = {"id": "karp", "name": "Karp", "category": "corporate_intellectual", "subjects": ["alex karp"],
           "summary": "s", "accounts": [{"handle": "casketbasket_"}, {"handle": "gone"}],
           "videos": [{"url": "https://www.tiktok.com/@casketbasket_/video/7694077721118412045", "views": 1},
                      {"url": "https://www.tiktok.com/@x/video/1", "views": 99_999_999}],
           "footage_sources": [{"name": "DVIDS", "permission": "permitted"}], "concept_seeds": ["c1", "c2"]}
    (data / "research" / "s.json").write_text(json.dumps({"slice": "s", "niches": [raw]}))
    (data / "curation.json").write_text(json.dumps({"niches": {"karp": {
        "low_competition": [6, "few"], "automation_fit": [8, "montage"], "style": "palantir",
        "account": "techno"}}, "accounts": [{"id": "techno", "name": "T", "category": "corporate_intellectual",
                                              "niches": ["karp"], "rationale": "r"}]}))
    monkeypatch.setattr(nb, "DATA_DIR", data)
    page = probe.parse_video(_video_page(), "u")
    monkeypatch.setattr(probe, "video", lambda url: page if "7694" in url else {"ok": False, "error": "404"})
    monkeypatch.setattr(probe, "recent", lambda h: {"ok": h != "gone", "fetched_at": "t", "summary": {
        "n": 20, "median_views": 5_000, "median_views_per_follower": 2.1, "share_over_100k": 0.35,
        "share_over_followers": 0.8}, "profile": {"ok": h != "gone", "handle": h, "url": f"https://www.tiktok.com/@{h}",
                                                 "followers": 2_339}})
    monkeypatch.setattr(probe, "profile", lambda h: {"ok": False})
    out = nb.build(tmp_path / "niches.json")
    n = out.niches[0]
    assert [v.views for v in n.videos] == [291_400]  # researcher's numbers ignored, bad URL dropped
    assert any("video https://www.tiktok.com/@x/video/1" in d for d in out.method["dropped"])
    assert any("account gone" in d for d in out.method["dropped"])
    assert n.accounts[0].role == "small_outperformer" and n.metrics.repeatable_small_accounts == 1
    assert n.engine.style == "palantir" and n.rank_overall == 1 and "Karp" in n.engine.brief
    NicheDB.model_validate_json((tmp_path / "niches.json").read_text())


def test_pick_samples_one_per_creator_small_first():
    vids = [{"handle": "a", "url": "1", "author_followers": 5_000, "views_per_follower": 50, "views": 1, "duration_s": 20},
            {"handle": "a", "url": "2", "author_followers": 5_000, "views_per_follower": 40, "views": 1, "duration_s": 20},
            {"handle": "b", "url": "3", "author_followers": 2e6, "views_per_follower": 1, "views": 9e6, "duration_s": 20},
            {"handle": "c", "url": "4", "author_followers": 9_000, "views_per_follower": 10, "views": 1, "duration_s": 20}]
    assert [v["url"] for v in craft.pick_samples(vids)] == ["1", "4", "3"]


# -- the checked-in database ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def real_db():
    path = nb.DATA_DIR / "niches.json"
    if not path.exists():
        pytest.skip("niches.json not built yet")
    return db.load(path)


def test_db_has_twenty_per_category(real_db):
    for cat in ("corporate_intellectual", "sports", "ironic"):
        assert len([n for n in real_db.niches if n.category == cat]) == 20, cat


def test_db_every_metric_is_fetched_evidence(real_db):
    for n in real_db.niches:
        for v in n.videos:
            assert probe.VIDEO_RE.search(v.url) and v.fetched_at, (n.id, v.url)
        for a in n.accounts:
            assert a.url.startswith("https://www.tiktok.com/@") and a.fetched_at, (n.id, a.handle)
        for c in n.craft:
            assert c.evidence in ("measured", "model_observed", "observed", "hypothesis"), (n.id, c)
        for k in nb.WEIGHTS:
            assert 0 <= getattr(n.scores, k).value <= 10
        if n.status == "verified":
            assert n.metrics.repeatable_small_accounts >= 1


def test_db_ranks_and_styles_resolve(real_db):
    from edit_engine.styles import load_style
    assert sorted(n.rank_overall for n in real_db.niches) == list(range(1, len(real_db.niches) + 1))
    ids = {n.id for n in real_db.niches}
    for n in real_db.niches:
        load_style(n.engine.style)
        for s in n.engine.alt_styles:
            load_style(s)
    for a in real_db.accounts:
        assert set(a.niches) <= ids, a.id


def test_variations_deterministic_and_distinct(real_db):
    n = db.select(real_db, top=1)[0]
    a, b = db.variations(n, 3, seed=1), db.variations(n, 3, seed=1)
    assert a == b and len({(v["concept"], v["style"]) for v in a}) == 3 or len(n.concept_seeds) < 3

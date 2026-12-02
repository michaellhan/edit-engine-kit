"""Taste model: ratings -> feature stats, director brief, spec premise check, and the measurable checks on
synthetic loudness curves and frames (offline, no media decoding)."""

import json

import numpy as np

from edit_engine import taste
from edit_engine.taste import HOP, Rating


def _model():
    return {
        "principles": [
            {"id": "p1", "statement": "Meaning first.", "why": "", "confidence": 0.9, "prompt": "Say why.",
             "evidence": [], "against": [], "checks": []},
            {"id": "p2", "statement": "Clean frame.", "why": "", "confidence": 0.5, "prompt": "Fill it.",
             "evidence": [], "against": [], "checks": []},
        ],
        "items": {
            "a": {"features": ["technique:portal", "subject:x"]},
            "b": {"features": ["technique:kaleidoscope", "issue:watermark"]},
            "c": {"features": ["technique:portal"]},
        },
    }


def test_feature_stats_shrink_and_rank():
    ratings = [Rating("r", "a", "love"), Rating("r", "b", "no"), Rating("r", "c", "love")]
    stats = taste.feature_stats(_model(), ratings)
    assert stats["technique:portal"]["n"] == 2
    assert stats["technique:portal"]["score"] == round(2 / 3, 3)  # (1 + 1) / (2 + 1)
    assert stats["technique:kaleidoscope"]["score"] == -0.5
    assert list(stats)[0] == "technique:portal"  # best first


def test_untagged_and_brief_lists_loved_and_rejected():
    ratings = [Rating("r", "a", "love"), Rating("r", "c", "love"), Rating("r", "b", "no"), Rating("r", "z", "ok")]
    assert [r.item for r in taste.untagged(_model(), ratings)] == ["z"]
    text = taste.brief(_model(), taste.feature_stats(_model(), ratings))
    assert text.index("Meaning first.") < text.index("Clean frame.")  # by confidence
    assert "loved" in text and "portal" in text
    assert "rejected" in text and "kaleidoscope" in text
    assert "watermark" in text


def test_shipped_model_is_well_formed():
    model = taste.load_model()
    ids = [p["id"] for p in model["principles"]]
    assert len(ids) == len(set(ids))
    for p in model["principles"]:
        assert 0 < p["confidence"] <= 1 and p["statement"] and p["prompt"]
        for e in p["evidence"]:
            assert e["verdict"] in ("love", "ok", "no", "note")
    for item in model["items"].values():
        assert all(":" in f or f in ("real-person", "mixed-media") for f in item["features"])


def test_spec_premise_check():
    bad = {"name": "x", "chant": {"src": "a.mp4"}}
    found = taste.check_spec(bad)
    assert any(f.check == "premise" and f.level == "fail" for f in found)
    good = {"name": "x", "chant": {"src": "a.mp4"},
            "premise": {"idea": "i", "why": "his own sales line became a prophecy", "setup": "s", "turn": "t", "payoff": "p"}}
    assert taste.check_spec(good) == []


def _curve(*parts):
    """Loudness curve from (seconds, dB) parts."""
    return np.concatenate([np.full(int(round(s / HOP)), db, float) for s, db in parts])


def test_drop_after_silence_must_be_loudest():
    db = _curve((6, -12), (1.0, -60), (4, -16))  # loud intro, silence, a quieter "drop"
    found = taste.check_audio(db, drop=7.0)
    assert any(f.check == "drop_lift" and f.level == "fail" for f in found)
    db = _curve((6, -14), (1.0, -60), (4, -8))
    found = taste.check_audio(db, drop=7.0)
    assert not any(f.check == "drop_lift" and f.level == "fail" for f in found)


def test_persistent_level_jump_is_flagged_away_from_the_drop():
    db = _curve((5, -14), (5, -26), (4, -14))  # music falls 12 dB at 5 s and stays
    found = taste.check_audio(db, drop=10.0)
    jumps = [f for f in found if f.check == "level_jumps"]
    assert jumps and abs(jumps[0].at - 5.0) <= 0.6
    flat = _curve((14, -14))
    assert not [f for f in taste.check_audio(flat, drop=7.0) if f.check == "level_jumps"]


def test_band_rows_detects_letterbox_and_blur_fill():
    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (192, 108, 3)).astype(np.uint8)
    top, bottom = taste._band_rows(frame)
    assert top < 0.02 and bottom < 0.02
    boxed = frame.copy()
    boxed[:40] = 0
    boxed[-40:] = 0
    top, bottom = taste._band_rows(boxed)
    assert top >= 0.2 and bottom >= 0.2
    stage = frame.copy()  # a dark stage above a head: black rows that end at the subject, not at a straight edge
    stage[:40] = 0
    stage[40:70] = 0
    stage[40:70, 40:68] = frame[40:70, 40:68]
    top, _ = taste._band_rows(stage)
    assert top == 0


def test_ingest_reads_review_ratings(tmp_path, monkeypatch):
    out = tmp_path / "output" / "avant"
    out.mkdir(parents=True)
    (out / "ratings.json").write_text(json.dumps({"ratings": {"nvidia-portal.mp4": {"r": "love", "note": "solid"},
                                                               "x.mp4": {"r": "", "note": ""}}}))
    monkeypatch.setattr(taste, "_repo", lambda: tmp_path)
    monkeypatch.setattr(taste, "get_settings", lambda: type("S", (), {"work_dir": tmp_path / "work"})())  # no real site ratings
    model = {"principles": [], "items": {}, "aliases": {"nvidia-portal.mp4": "nvidia-portal"}}
    rs = taste.collect_ratings(model)
    assert [(r.item, r.verdict, r.note) for r in rs] == [("nvidia-portal", "love", "solid")]

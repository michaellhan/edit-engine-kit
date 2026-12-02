"""Something blocking the lens inside a held shot (synthetic ground truth)."""

from edit_engine.occlusion import LEAD_S, covered_spans, frame_stats, occlusions, shot_covered
from edit_engine.scenes import Segment
from edit_engine.synth import make_burst_video, make_occluder_video, make_whip_pan_video


def _spans(p, t1, portrait=False):
    return covered_spans(*frame_stats(str(p), 0.0, t1, 0.5, portrait))


def test_passer_by_covering_the_lens_is_found_before_it_fills_the_frame(tmp_path):
    p = tmp_path / "occluder.mp4"
    enter, full = make_occluder_video(p, enter_at=2.0, cover_s=1.5)
    (a, b), = _spans(p, 5.0)
    assert enter - LEAD_S - 0.2 <= a <= enter  # the span starts as the shoulder enters, not once it fills
    assert b >= full + 1.0  # and lasts while the frame is covered


def test_fast_pans_and_brief_action_are_not_covers(tmp_path):
    pan = tmp_path / "pan.mp4"
    make_whip_pan_video(pan, duration=4.0)  # motion blur everywhere, colours spread rather than bunch
    assert _spans(pan, 4.0) == []
    burst = tmp_path / "burst.mp4"
    make_burst_video(burst, burst_at=1.6, duration=3.0)  # a bright block crossing for 0.2 s
    assert _spans(burst, 3.0) == []


def test_covers_are_cached_per_shot_and_keyed_by_source(tmp_path):
    p = tmp_path / "occluder.mp4"
    make_occluder_video(p, enter_at=1.8, duration=4.5)
    segs = [Segment(id=f"o#{i}", source=str(p), start=1.5 * i, end=1.5 * (i + 1), shot_index=0) for i in range(3)]
    spans = shot_covered(segs, tmp_path / "cache")
    assert len(spans) == 1 and len(list((tmp_path / "cache").glob("*.json"))) == 1
    assert occlusions(segs[:1], segs, tmp_path / "cache") == {str(p): [list(spans[0])]}

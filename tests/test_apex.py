"""Motion apex: the instant a shot's action peaks (synthetic ground truth)."""

from edit_engine.apex import find_apex, motion_apexes, motion_curve, segment_apex
from edit_engine.scenes import Segment
from edit_engine.synth import make_burst_video, make_moving_square_video


def test_burst_apex_found_within_two_frames(tmp_path):
    p = tmp_path / "burst.mp4"
    truth = make_burst_video(p, burst_at=1.4)
    t, m = motion_curve(str(p), 0.0, 3.0)
    apex = find_apex(t, m)
    assert apex is not None and abs(apex - truth) <= 2 / 15 + 1e-6


def test_steady_motion_has_no_apex(tmp_path):
    p = tmp_path / "steady.mp4"
    make_moving_square_video(p, frames=90)  # constant velocity: no single peak to land on the beat
    assert find_apex(*motion_curve(str(p), 0.0, 3.0)) is None


def test_apex_is_cached_per_segment(tmp_path):
    p = tmp_path / "burst.mp4"
    truth = make_burst_video(p, burst_at=0.9, duration=2.5)
    seg = Segment(id="b#0", source=str(p), start=0.3, end=2.2, shot_index=0)
    a = segment_apex(seg, tmp_path / "cache")
    assert a is not None and abs(a - truth) <= 2 / 15 + 1e-6
    assert len(list((tmp_path / "cache").glob("*.json"))) == 1
    assert motion_apexes([seg], tmp_path / "cache") == {"b#0": a}

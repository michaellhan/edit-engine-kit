from pathlib import Path

import pytest

from edit_engine.scenes import Shot, detect_shots, segment_shots
from edit_engine.synth import make_tracking_video
from edit_engine.visual import annotate_segments

FRAME = 1 / 30


@pytest.mark.parametrize("name", ["scenes_city.mp4", "cinematic.mp4"])
def test_detects_hard_cuts_within_one_frame(kit, name):
    shots = detect_shots(Path(kit["footage_dir"]) / name)
    detected = [s.start for s in shots[1:]]
    expected = kit["scene_cuts"][name]
    assert len(detected) == len(expected)
    for d, e in zip(detected, expected, strict=True):
        assert abs(d - e) <= FRAME + 1e-6


def test_segments_never_span_a_cut(kit):
    path = Path(kit["footage_dir"]) / "scenes_city.mp4"
    cuts = kit["scene_cuts"]["scenes_city.mp4"]
    for seg in segment_shots(detect_shots(path)):
        assert not any(seg.start < c < seg.end for c in cuts)


def test_segmentation_respects_max_len():
    segs = segment_shots([Shot("a.mp4", 0.0, 10.0), Shot("a.mp4", 10.0, 10.3)], max_len=3.0, min_len=0.5)
    assert all(s.duration <= 3.0 + 1e-6 for s in segs)
    assert len(segs) == 4  # 10 s shot -> 4 pieces; 0.3 s shot dropped as too short


def test_subject_tracking_finds_off_center_subject(tmp_path):
    for x_px in (400, 1500):
        p = tmp_path / f"track_{x_px}.mp4"
        make_tracking_video(p, x_px)
        seg = annotate_segments(segment_shots(detect_shots(p)))[0]
        assert seg.subject_x == pytest.approx(x_px / 1920, abs=0.03)


def test_visual_features_rank_motion(segments):
    by_id = {s.id.split("#")[0]: s for s in segments}
    # Cellular-automaton "dance" footage moves far more than the static-ish portrait test card.
    assert by_id["dance"].motion > 3 * by_id["portrait"].motion

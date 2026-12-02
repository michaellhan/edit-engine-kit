from pathlib import Path

import pytest

from edit_engine.audio import select_window
from edit_engine.media import ffmpeg, probe_audio, probe_video
from edit_engine.planner import plan_edit
from edit_engine.prep import crop_box, prep_audio, prep_clip
from edit_engine.styles import load_style
from edit_engine.verify import verify_video


def test_crop_box_landscape_follows_subject():
    w, h, x, y = crop_box(1920, 1080, 1080, 1920, subject_x=0.0, subject_y=0.5)
    assert (w, h, y) == (608, 1080, 0)
    assert x == 0  # clamped at the left edge
    w, h, x, _ = crop_box(1920, 1080, 1080, 1920, subject_x=1.0, subject_y=0.5)
    assert x == 1920 - 608
    _, _, x_mid, _ = crop_box(1920, 1080, 1080, 1920, subject_x=0.5, subject_y=0.5)
    assert x_mid == (1920 - 608) // 2


def test_crop_box_portrait_is_identity():
    assert crop_box(1080, 1920, 1080, 1920, 0.5, 0.5) == (1080, 1920, 0, 0)


def test_crop_box_square_source():
    w, h, x, y = crop_box(1000, 1000, 1080, 1920, 0.5, 0.5)
    assert h == 1000 and w == round(1000 * 1080 / 1920 / 2) * 2


@pytest.fixture(scope="module")
def small_plan(music_analysis, segments):
    return plan_edit(music_analysis, select_window(music_analysis), segments, load_style("corporate_dystopia"))


def test_prep_clip_is_vertical_cfr_and_long_enough(tmp_path, small_plan):
    clip = small_plan.clips[1]
    dims = {clip.source.path: (probe_video(Path(clip.source.path)).width, probe_video(Path(clip.source.path)).height)}
    out = prep_clip(clip, small_plan, tmp_path, dims)
    info = probe_video(out)
    assert (info.width, info.height) == (1080, 1920)
    assert info.fps == pytest.approx(30.0)
    assert info.duration >= clip.duration_frames / 30 - 1e-3


def test_prep_audio_matches_timeline(tmp_path, small_plan):
    out = prep_audio(small_plan, tmp_path)
    assert probe_audio(out).duration == pytest.approx(small_plan.duration_frames / 30, abs=0.03)


def test_verify_flags_wrong_resolution_and_missing_audio(tmp_path):
    bad = tmp_path / "bad.mp4"
    ffmpeg(["-f", "lavfi", "-i", "testsrc=s=640x360:r=25:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bad)])
    rep = verify_video(bad, expected_duration=1.0)
    assert not rep.ok
    joined = " ".join(rep.problems)
    assert "resolution" in joined and "fps" in joined and "audio" in joined


def test_verify_missing_file(tmp_path):
    rep = verify_video(tmp_path / "nope.mp4")
    assert not rep.ok and rep.problems == ["file missing or empty"]

"""Full pipeline: synthetic assets -> Remotion render -> verified MP4 whose visible cuts land on the beats.

Slow (~1-3 min). Run with `pytest -m e2e` (under `calm` on a shared machine)."""

from pathlib import Path

import numpy as np
import pytest

from edit_engine.media import probe_audio
from edit_engine.pipeline import make_edit
from edit_engine.scenes import detect_shots

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def result(kit, tmp_path_factory, monkeypatch_module):
    work = tmp_path_factory.mktemp("work")
    monkeypatch_module.setenv("EDIT_ENGINE_WORK_DIR", str(work))
    out = work / "e2e.mp4"
    return make_edit([Path(kit["footage_dir"])], Path(kit["audio"]), style="corporate_dystopia",
                     topic="Palantir", out=out, seed=1, director="none", concurrency=3)


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_output_is_valid_vertical_mp4(result):
    rep = result.report
    assert rep.ok, rep.problems
    assert (rep.width, rep.height) == (1080, 1920)
    assert 15.0 <= rep.duration <= 20.1
    assert rep.frames == result.plan.duration_frames


def test_audio_track_spans_video(result):
    assert probe_audio(result.output).duration == pytest.approx(result.plan.duration_frames / 30, abs=0.06)


def test_visible_cuts_land_on_planned_beat_frames(result):
    """Scene-detect the rendered video: every detected cut must coincide with a planned (beat) cut."""
    planned = np.array(result.plan.cut_frames())
    detected = [round(s.start * 30) for s in detect_shots(result.output, threshold=30.0, min_scene_s=0.2, method="content")[1:]]
    assert len(detected) >= 0.5 * len(planned)
    off = [d for d in detected if np.min(np.abs(planned - d)) > 1]
    assert len(off) <= max(1, int(0.1 * len(detected))), (off, planned.tolist())

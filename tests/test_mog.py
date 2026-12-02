import numpy as np

from edit_engine.mog import _pick, sel_in


def faces(*xs):
    # YuNet rows: x, y, w, h, 10 landmark values, score
    return np.array([[x, 100, w, w] + [0] * 10 + [0.9] for x, w in xs], dtype=float)


def test_pick_by_side_size_index_and_point():
    f = faces((800, 120), (100, 200), (450, 80))
    assert _pick(f, "left")[0] == 100
    assert _pick(f, "right")[0] == 800
    assert _pick(f, "largest")[0] == 100
    assert _pick(f, 1)[0] == 450
    assert _pick(f, 7) is None
    # the face whose centre is nearest (0.85, 0.15) of a 1000x1000 frame
    assert _pick(f, [0.85, 0.15], 1000, 1000)[0] == 800
    assert _pick(np.zeros((0, 15)), "largest") is None


def test_sel_in_maps_points_into_the_sub_image():
    assert sel_in("left", 10, 10, 20, 20, 100, 100) == "left"
    x, y = sel_in([0.5, 0.25], 400, 0, 800, 500, 1000, 1000)
    assert abs(x - 0.25) < 1e-9 and abs(y - 0.5) < 1e-9


def test_a_mog_job_lowers_everything_before_a_drop_that_is_not_the_loudest(kit, music_analysis, tmp_path,
                                                                         monkeypatch):
    """mog.run --plan-only: the mogged edit's plan has the build under its drop (droplift.guard; fake master)."""
    from edit_engine.edl import EditPlan
    from edit_engine.mog import run
    from edit_engine.story import Song
    from tests.test_droplift import assert_lifted, fake_master
    from tests.test_story import _drop_spec, _story_project

    fake_master(monkeypatch, 60)
    job = run(_story_project(kit, tmp_path, monkeypatch, {**_drop_spec(music_analysis.beats[6]), "mog": []}),
              plan_only=True)
    plan = EditPlan.model_validate_json((job / "plan.json").read_text())
    assert_lifted(plan, 60, {0: Song(path="music.wav").gain_db})

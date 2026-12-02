"""Silhouette window (window.py): composite math and the replace overlay end to end, with a synthetic matte
(offline: Vision is never called)."""

import json
import subprocess
from pathlib import Path

import numpy as np

from edit_engine.cliprender import render_clip
from edit_engine.edl import Clip, ClipSource, EditPlan
from edit_engine.window import Window, WindowLayer, apply, composite_frame, ramp_at

FPS = 30


def test_ramp_eases_the_window_open_over_the_visible_frames():
    assert ramp_at(3, 3, 31, (0.0, 1.0)) == 0.0  # first visible frame (after a 3-frame pre-roll)
    assert ramp_at(33, 3, 31, (0.0, 1.0)) == 1.0
    assert 0.45 < ramp_at(18, 3, 31, (0.0, 1.0)) < 0.55
    assert ramp_at(0, 3, 31, (0.2, 1.0)) == 0.2  # pre-roll holds the first value
    assert ramp_at(5, 0, 1, (0.0, 0.7)) == 0.7


def test_layer_shows_inside_the_silhouette_and_the_outside_goes_to_the_background_colour():
    base = np.full((40, 30, 3), 128, np.uint8)
    layer = np.zeros_like(base)
    layer[..., 2] = 255  # red (BGR)
    m = np.zeros((40, 30), np.uint8)
    m[10:30, 8:22] = 255
    w = Window(at=0, layer=WindowLayer(src="x.mp4", start=0), mode="replace", bg="color", bg_color="#000000")
    out = composite_frame(base, layer, m, w, 1.0)
    assert tuple(out[20, 15]) == (0, 0, 255)
    assert tuple(out[2, 2]) == (0, 0, 0)
    luma = composite_frame(base, layer, m, w.model_copy(update={"mode": "luma", "shade": 0.35}), 1.0)
    expect = 255 * (0.35 + 0.65 * 128 / 255)  # the layer shaded by the subject's own tone
    assert abs(int(luma[20, 15, 2]) - expect) <= 2 and luma[20, 15, 0] == 0
    half = composite_frame(base, layer, m, w, 0.5)  # ramp halfway: the whole effect half over the plain shot
    assert abs(int(half[20, 15, 2]) - (128 + 255) / 2) <= 1
    assert abs(int(half[2, 2, 0]) - 64) <= 1  # the background fades with it (no matte edge on frame 0)
    assert np.array_equal(composite_frame(base, layer, m, w, 0.0), base)


def test_into_next_leads_the_next_shot_into_its_first_frame():
    import pytest

    from edit_engine.window import lead_in

    with pytest.raises(ValueError):
        Window(at=0)
    with pytest.raises(ValueError):
        Window(at=0, layer=WindowLayer(src="x.mp4", start=0), into="next")
    cur = Clip(id="a", src="a.mp4", from_frame=0, duration_frames=38,
               source=ClipSource(path="/k.mp4", start=30.0, duration=1.27, segment_id="k"))
    nxt = Clip(id="b", src="b.mp4", from_frame=38, duration_frames=37, speed=0.5,
               source=ClipSource(path="/raid.mp4", start=6.5, duration=0.6, segment_id="r", subject_x=0.4))
    lay = lead_in(cur, nxt, FPS)
    assert lay.src == "/raid.mp4" and lay.x == 0.4 and lay.speed == 0.5
    assert abs(lay.start + 38 / FPS * 0.5 - 6.5) < 1e-9  # its last frame runs straight into the next shot


def _color(path: Path, c: str):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={c}:s=640x360:r=30:d=3",
                    "-pix_fmt", "yuv420p", str(path)], check=True)


def test_apply_attaches_a_replace_composite_that_the_clip_render_shows(tmp_path):
    fx = json.loads((Path(__file__).parent / "fixtures" / "edit_plan.sample.json").read_text())
    _color(tmp_path / "base.mp4", "gray")
    _color(tmp_path / "work.mp4", "red")
    fx["clips"] = []
    plan = EditPlan.model_validate(fx)
    plan.clips = [Clip(id="c0", src="clips/c0.mp4", from_frame=100, duration_frames=20, pre_roll=3,
                       source=ClipSource(path=str(tmp_path / "base.mp4"), start=1.0, duration=20 / FPS,
                                         segment_id="s"))]
    seen = {}

    def fake_matte(proxy, start, end, w):  # a centred box, the right length: the proxy's frame count
        n = round((end - start) * FPS)
        seen["n"] = n
        m = np.zeros((n, 96, 54), np.uint8)
        m[:, 24:72, 14:40] = 255
        return m

    w = Window(at=0, layer=WindowLayer(src="work.mp4", start=0.5), mode="replace", bg="color", choke=0, feather=0,
               scale=0.25)
    notes = apply(plan, [w], lambda b: 105, tmp_path, tmp_path / "cache", matte_fn=fake_matte)
    assert seen["n"] == 23 and any("work.mp4@0.5" in n for n in notes)
    ov = plan.clips[0].source.overlay
    assert ov is not None and ov.mode == "replace" and abs(ov.start - 3 / FPS) < 1e-9
    out = render_clip(plan.clips[0], plan, tmp_path / "c0.mp4", scale=0.25)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True, check=True).stdout
    got = np.frombuffer(raw, np.uint8).reshape(-1, 480, 270, 3)
    assert len(got) == 23
    centre, corner = got[-1, 230:250, 125:145].astype(int), got[-1, 0:40, 0:40].astype(int)
    assert centre[..., 2].mean() > 200 and centre[..., 1].mean() < 60  # the red work shows through the box
    assert corner.mean() < 20  # outside the silhouette: black
    p2 = plan.model_copy(deep=True)
    p2.clips[0].source.overlay = None
    apply(p2, [w], lambda b: 105, tmp_path, tmp_path / "cache",
          matte_fn=lambda *a: (_ for _ in ()).throw(AssertionError("cached composite re-made")))
    assert p2.clips[0].source.overlay.path == ov.path  # same inputs: the cached composite, no new matte


def test_an_off_beat_drop_gets_a_fractional_beat_position():
    from edit_engine.treatment import beat_time, drop_position

    beats = [9.333, 9.854, 10.456, 11.057]
    x = drop_position(beats, 10.13)  # a bass that enters on the 'and' (ski slopes)
    assert 1 < x < 2 and abs(beat_time(beats, x) - 10.13) < 1e-9
    assert drop_position(beats, 10.45) == 2.0  # on a beat: that beat's index

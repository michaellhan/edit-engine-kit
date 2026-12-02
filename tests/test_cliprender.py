"""Per-clip renderer: exact time maps, frame counts, layouts, tracking crops, motion blur, flow slow motion.
All sources are numpy-drawn synthetic clips with exact ground truth (synth.py)."""

import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest

from edit_engine.cliprender import ease, render_clip, source_span, speed_at, time_map
from edit_engine.edl import Clip, ClipOverlay, ClipSource, EditPlan, Keyframe
from edit_engine.media import probe_video
from edit_engine.synth import make_frame_index_video, make_moving_square_video, read_frame_index

FPS = 30
SCALE = 0.25  # 1080x1920 plan -> 270x480 proxies (fast)


@pytest.fixture(scope="module")
def plan() -> EditPlan:
    fx = json.loads((Path(__file__).parent / "fixtures" / "edit_plan.sample.json").read_text())
    fx["clips"] = []
    return EditPlan.model_validate(fx)


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("cliprender")
    idx = d / "index.mp4"
    make_frame_index_video(idx, frames=150)
    sq = d / "square.mp4"
    truth = make_moving_square_video(sq, frames=120, vx=120.0)
    return {"dir": d, "index": idx, "square": sq, "truth": truth}


def mk(path, *, start=1.0, dur=30, pre=0, post=0, speed=1.0, keys=(), **src) -> Clip:
    return Clip(id="c0", src="clips/c0.mp4", from_frame=100, duration_frames=dur, speed=speed, pre_roll=pre,
                post_roll=post,
                source=ClipSource(path=str(path), start=start, duration=dur / FPS, segment_id="s",
                                  speed_keys=[Keyframe(frame=f, value=v, easing=e) for f, v, e in keys], **src))


def decode(path: Path) -> np.ndarray:
    info = probe_video(path)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True, check=True).stdout
    n = len(raw) // (info.width * info.height * 3)
    return np.frombuffer(raw, np.uint8).reshape(n, info.height, info.width, 3)


def square_x(frame: np.ndarray) -> float:
    """Centroid x of the (orange-ish, B=40 G=200 R=255) square, in px of `frame`."""
    f = frame.astype(np.int16)
    m = ((f[..., 2] > 150) & (f[..., 1] > 120) & (f[..., 0] < 140)).astype(np.float64)
    m += ((f[..., 2] > 200) & (f[..., 1] > 200) & (f[..., 0] > 200))  # white texture lines
    ys, xs = np.nonzero(m)
    return float(xs.mean()) if len(xs) else math.nan


# ---------------------------------------------------------------------------------------------- time map


def test_time_map_constant_speed_with_rolls():
    c = mk("x.mp4", start=2.0, dur=10, pre=3, post=4, speed=0.5)
    t = time_map(c, FPS)
    assert len(t) == 17
    assert t[3] == pytest.approx(2.0, abs=1e-12)  # proxy frame pre_roll = local frame 0 = source.start
    assert np.allclose(t, 2.0 + (np.arange(17) - 3) * 0.5 / FPS, atol=1e-12)


def _integral(name: str) -> float:
    x = np.linspace(0, 1, 200001)
    return float(np.trapezoid(ease(name, x), x))


@pytest.mark.parametrize("easing,exact", [("linear", 0.5), ("easeIn", 0.25), ("easeOut", 0.75),
                                          ("easeInOut", 0.5), ("easeInExpo", None), ("easeOutExpo", None)])
def test_time_map_ramp_integrates_each_easing(easing, exact):
    ival = exact if exact is not None else _integral(easing)
    c = mk("x.mp4", start=1.0, dur=20, keys=[(0, 1.0, "linear"), (10, 3.0, easing)])
    t = time_map(c, FPS)
    # 10 frames ramping 1 -> 3 consume (10 + 2 * 10 * integral) frames of source; then 3x for 10 more.
    assert t[10] - t[0] == pytest.approx((10 + 20 * ival) / FPS, abs=1e-7)
    assert t[19] - t[10] == pytest.approx(9 * 3.0 / FPS, abs=1e-9)
    assert np.all(np.diff(t) > 0)


def test_time_map_hold_is_a_step_at_the_key():
    c = mk("x.mp4", start=0.0, dur=16, keys=[(0, 1.0, "linear"), (10, 3.0, "hold")])
    t = time_map(c, FPS)
    assert np.allclose(np.diff(t[:11]) * FPS, 1.0)
    assert np.allclose(np.diff(t[10:]) * FPS, 3.0)
    assert speed_at(c, [9.5, 10.0, 12])[1:].tolist() == [3.0, 3.0]


def test_pre_and_post_roll_run_at_first_and_last_speed():
    c = mk("x.mp4", start=5.0, dur=10, pre=3, post=3, keys=[(0, 2.0, "linear"), (10, 0.5, "easeInOut")])
    t = time_map(c, FPS)
    assert len(t) == 16 and t[3] == pytest.approx(5.0)
    assert np.allclose(np.diff(t[:4]) * FPS, 2.0)  # pre-roll goes backwards from source.start at 2x
    assert np.allclose(np.diff(t[13:]) * FPS, 0.5)  # post-roll continues at the last speed
    assert t[0] == pytest.approx(5.0 - 6 / FPS)


def test_source_span_includes_rolls_and_shutter():
    c = mk("x.mp4", start=2.0, dur=30, pre=2, post=2, speed=3.0, motion_blur=1.0)
    t0, t1 = source_span(c, FPS)
    t = time_map(c, FPS)
    assert t0 == pytest.approx(t[0] - 1.5 / FPS) and t1 == pytest.approx(t[-1] + 1.5 / FPS)
    slow = mk("x.mp4", start=2.0, dur=30, speed=0.5, motion_blur=1.0)
    assert source_span(slow, FPS) == pytest.approx((2.0, 2.0 + 29 * 0.5 / FPS))


# ---------------------------------------------------------------------------------------------- render


def test_render_exact_frames_and_source_times(tmp_path, plan, media):
    c = mk(media["index"], start=1.0, dur=24, pre=5, post=4)
    out = render_clip(c, plan, tmp_path / "a.mp4", scale=SCALE)
    frames = decode(out)
    assert frames.shape == (33, 480, 270, 3)
    assert probe_video(out).fps == pytest.approx(30.0)
    got = [read_frame_index(f, 0.0, 1.0) for f in frames]
    assert got == list(range(25, 58))  # source frame 30 at proxy frame 5, 5 frames of pre-roll before it


def test_render_ramp_frames_follow_time_map(tmp_path, plan, media):
    c = mk(media["index"], start=1.0, dur=30, keys=[(0, 2.5, "linear"), (15, 0.3, "easeInOut"),
                                                     (30, 1.5, "easeInOut")])
    frames = decode(render_clip(c, plan, tmp_path / "r.mp4", scale=SCALE))
    t = time_map(c, FPS)
    assert len(frames) == 30
    for f, tt in zip(frames, t, strict=True):
        pos = tt * FPS
        if abs(pos - round(pos)) < 0.05:  # frames that land on a source frame show exactly that frame
            assert read_frame_index(f, 0.0, 1.0) == round(pos)


def test_odd_scale_gives_even_size_and_cache_reuse(tmp_path, plan, media):
    c = mk(media["index"], dur=6)
    cache = tmp_path / "cache"
    a = render_clip(c, plan, tmp_path / "x" / "a.mp4", scale=0.2037, cache_dir=cache)
    info = probe_video(a)
    assert info.width % 2 == 0 and info.height % 2 == 0
    b = render_clip(c, plan, tmp_path / "y" / "b.mp4", scale=0.2037, cache_dir=cache)
    assert a.stat().st_ino == b.stat().st_ino  # hard link from the content-keyed cache
    c2 = mk(media["index"], dur=6, layout="fitBlack")
    d = render_clip(c2, plan, tmp_path / "z" / "d.mp4", scale=0.2037, cache_dir=cache)
    assert d.stat().st_ino != a.stat().st_ino


def test_fit_blur_geometry(tmp_path, plan, media):
    c = mk(media["square"], start=0.5, dur=4, layout="fitBlur")
    f = decode(render_clip(c, plan, tmp_path / "fb.mp4", scale=SCALE))[0].astype(np.float32)
    # 640x360 fitted to 270 wide -> 270x152, top at (480 - 152) * 0.42 = 137.76 -> 136 (even).
    top, fh = 136, 152
    fg = f[top + 2:top + fh - 2]
    bg_above, bg_below = f[: top - 4], f[top + fh + 4:]
    assert fg.std() > 2 * bg_above.std()  # sharp noise texture vs blurred copy
    assert bg_above.mean() < 0.7 * fg.mean() and bg_below.mean() < 0.7 * fg.mean()  # darkened
    assert np.abs(np.diff(bg_above, axis=1)).mean() < 2.0  # heavily blurred: smooth
    assert bg_above.mean() > 3  # not black
    black = decode(render_clip(mk(media["square"], start=0.5, dur=4, layout="fitBlack"), plan,
                               tmp_path / "fk.mp4", scale=SCALE))[0].astype(np.float32)
    assert black[: top - 4].max() < 24 and black[top + fh + 4:].max() < 24
    assert np.abs(black[top + 2:top + fh - 2] - fg).mean() < 3  # same foreground in both layouts


def test_static_fill_matches_crop_box(tmp_path, plan, media):
    truth = media["truth"]
    t = 0.5
    sx = truth.center(t)[0] / truth.w
    c = mk(media["square"], start=t, dur=1, subject_x=sx)
    f = decode(render_clip(c, plan, tmp_path / "s.mp4", scale=SCALE))[0]
    from edit_engine.prep import crop_box

    cw, ch, x, _ = crop_box(640, 360, 1080, 1920, sx, 0.5)
    expect = (truth.center(t)[0] - x) * 270 / cw
    assert square_x(f) == pytest.approx(expect, abs=2.0)


def test_track_crop_follows_moving_square(tmp_path, plan, media):
    truth = media["truth"]
    times = np.arange(0.0, 3.0, 0.2)
    track = [[float(t), truth.center(t)[0] / truth.w, 0.5, 1.0] for t in times]
    c = mk(media["square"], start=0.5, dur=45, track=track)
    frames = decode(render_clip(c, plan, tmp_path / "tr.mp4", scale=SCALE))
    xs = np.array([square_x(f) for f in frames])
    assert np.nanmax(np.abs(xs - 135)) < 4.0  # square stays at the crop centre (270 px wide output)


def test_motion_blur_only_when_fast(tmp_path, plan, media):
    def edge_softness(frames):
        # Width of the transition zone of the square's leading edge: count of "partial" pixels in its rows.
        f = frames[len(frames) // 2].astype(np.float32)
        row = f[200:280, :, 2]  # red channel: square ~255, background ~30-90
        return float(((row > 120) & (row < 230)).sum())

    sharp = decode(render_clip(mk(media["square"], start=1.5, dur=10, speed=3.0), plan, tmp_path / "a.mp4",
                               scale=SCALE))
    blurred = decode(render_clip(mk(media["square"], start=1.5, dur=10, speed=3.0, motion_blur=1.0), plan,
                                 tmp_path / "b.mp4", scale=SCALE))
    assert edge_softness(blurred) > 2.0 * edge_softness(sharp)
    slow_a = decode(render_clip(mk(media["square"], start=0.5, dur=10, speed=0.9), plan, tmp_path / "c.mp4",
                                scale=SCALE))
    slow_b = decode(render_clip(mk(media["square"], start=0.5, dur=10, speed=0.9, motion_blur=1.0), plan,
                                tmp_path / "d.mp4", scale=SCALE))
    assert np.array_equal(slow_a, slow_b)  # no blur at speed <= 1


def test_flow_slow_motion_makes_in_between_positions(tmp_path, plan, media):
    truth = media["truth"]
    c = mk(media["square"], start=2.0, dur=24, speed=0.25)  # 4 px/frame at source -> 1 px per output frame
    frames = decode(render_clip(c, plan, tmp_path / "slo.mp4", scale=1.0))  # full size: 1080x1920 from 202x360
    from edit_engine.prep import crop_box

    cw, _, x0, _ = crop_box(640, 360, 1080, 1920, 0.5, 0.5)
    k = 1080 / cw
    xs = np.array([square_x(f) for f in frames]) / k + x0  # back to source px
    expect = np.array([truth.center(2.0 + i * 0.25 / FPS)[0] for i in range(24)])
    steps = np.diff(xs)
    assert np.all(steps > 0.4)  # never a duplicated frame (nearest-frame slow-mo would repeat 3 of 4)
    assert np.abs(xs - expect).max() < 1.0  # in-betweens sit where the square really was


def test_prep_all_v3_renders_every_clip(tmp_path, plan, media):
    from edit_engine.prep import prep_all

    a = mk(media["index"], dur=8, pre=2)
    b = mk(media["square"], dur=6, layout="fitBlur", keys=[(0, 2.0, "linear"), (6, 0.5, "easeOut")])
    b.id, b.src = "c1", "clips/c1.mp4"
    p = plan.model_copy(deep=True)
    p.clips = [a, b]
    p.audio.source_path = str(media["dir"] / "tone.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=12", p.audio.source_path], check=True)
    p.audio.start, p.duration_frames = 0.0, 14
    prep_all(p, tmp_path / "public", scale=SCALE)
    assert len(decode(tmp_path / "public" / "clips" / "c0.mp4")) == 10
    assert len(decode(tmp_path / "public" / "clips" / "c1.mp4")) == 6
    assert (tmp_path / "public" / "audio.wav").exists()


def test_flow_slow_motion_along_a_moving_track(tmp_path, plan, media):
    truth = media["truth"]
    track = [[float(t), truth.center(t)[0] / truth.w, 0.5, 1.0] for t in np.arange(0.0, 4.0, 0.2)]
    c = mk(media["square"], start=1.0, dur=24, speed=0.25, track=track)
    frames = decode(render_clip(c, plan, tmp_path / "trs.mp4", scale=0.5))
    xs = np.array([square_x(f) for f in frames])
    assert np.nanmax(np.abs(xs - 270)) < 3.0  # in-betweens stay centred in the moving crop


# ---------------------------------------------------------------------------------------------- overlays


def _logo_on_black(path: Path) -> Path:
    """A white box on black, 640x360, 3 s: the shape of a logo / wordmark card."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=3",
                    "-vf", "drawbox=x=220:y=130:w=200:h=100:color=white:t=fill", "-pix_fmt", "yuv420p",
                    str(path)], check=True)
    return path


def test_screen_overlay_lets_the_logo_glow_through_and_keeps_frame_count(tmp_path, plan, media):
    logo = _logo_on_black(tmp_path / "logo.mp4")
    base = decode(render_clip(mk(media["square"], start=0.5, dur=12, pre=3), plan, tmp_path / "b.mp4",
                              scale=SCALE))
    ov = ClipOverlay(path=str(logo), start=0.5, segment_id="logo#0", mode="screen", opacity=0.85)
    got = decode(render_clip(mk(media["square"], start=0.5, dur=12, pre=3, overlay=ov), plan,
                             tmp_path / "o.mp4", scale=SCALE))
    assert got.shape == base.shape
    h, w = got.shape[1:3]
    centre = (slice(h // 2 - 20, h // 2 + 20), slice(w // 2 - 20, w // 2 + 20))
    corner = (slice(0, 40), slice(0, 40))
    assert got[-1][centre].mean() > base[-1][centre].mean() + 60  # the white mark shows over the footage
    assert abs(float(got[-1][corner].mean()) - float(base[-1][corner].mean())) < 6  # black adds nothing


def test_difference_overlay_prints_a_ghost_and_leaves_black_areas_untouched(tmp_path, plan, media):
    """The afterimage layer (afterimage.py): a full-frame 9:16 layer stretched to the frame, difference-blended."""
    layer = tmp_path / "ghost.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=108x192:r=30:d=2",
                    "-vf", "drawbox=x=27:y=48:w=54:h=96:color=0x3388ff:t=fill", "-pix_fmt", "yuv444p",
                    str(layer)], check=True)
    base = decode(render_clip(mk(media["square"], start=0.5, dur=12, pre=3), plan, tmp_path / "b.mp4",
                              scale=SCALE))
    ov = ClipOverlay(path=str(layer), start=3 / 30, segment_id="afterimage-c0", mode="difference", opacity=1.0)
    got = decode(render_clip(mk(media["square"], start=0.5, dur=12, pre=3, overlay=ov), plan,
                             tmp_path / "d.mp4", scale=SCALE))
    assert got.shape == base.shape
    h, w = got.shape[1:3]
    centre = (slice(h // 2 - 10, h // 2 + 10), slice(w // 2 - 10, w // 2 + 10))
    corner = (slice(0, 30), slice(0, 30))
    expect = np.abs(base[-1][centre].astype(int) - np.array([0x33, 0x88, 0xff])).mean()
    assert abs(float(got[-1][centre].astype(int).mean()) - expect) < 12  # |picture - ghost colour|
    assert abs(float(got[-1][corner].mean()) - float(base[-1][corner].mean())) < 6  # black layer adds nothing


def test_inset_overlay_is_a_bordered_card_over_the_darkened_clip(tmp_path, plan, media):
    idx = media["index"]
    ov = ClipOverlay(path=str(media["square"]), start=0.5, segment_id="sq#0", mode="inset", opacity=1.0)
    base = decode(render_clip(mk(idx, dur=10), plan, tmp_path / "b.mp4", scale=SCALE))
    got = decode(render_clip(mk(idx, dur=10, overlay=ov), plan, tmp_path / "i.mp4", scale=SCALE))
    assert got.shape == base.shape
    # 270 px frame: card 194x110 (+2x4 border); top = (480 - 110 - 8) * 0.42 = 152.
    iw, ih, bd, top = 194, 110, 4, 152
    left = (270 - iw - 2 * bd) // 2
    f = got[0].astype(np.float32)
    assert f[top + 1, left + iw // 2].min() > 200  # white top border
    assert f[top + bd + ih + 1, left + iw // 2].min() > 200  # bottom border
    outside = (slice(0, top - 10), slice(None))
    assert f[outside].mean() < base[0].astype(np.float32)[outside].mean()  # base darkened around the card


def test_overlay_changes_the_cache_key(tmp_path, plan, media):
    from edit_engine.cliprender import render_key
    ov = ClipOverlay(path=str(media["square"]), start=0.5, segment_id="sq#0", mode="inset")
    a = render_key(mk(media["index"], dur=6), plan, 270, 480)
    b = render_key(mk(media["index"], dur=6, overlay=ov), plan, 270, 480)
    c = render_key(mk(media["index"], dur=6, overlay=ov.model_copy(update={"mode": "screen"})), plan, 270, 480)
    assert len({a, b, c}) == 3


def test_screen_overlay_box_crops_the_card_to_its_mark(tmp_path, plan, media):
    logo = _logo_on_black(tmp_path / "logo.mp4")  # white box x 220..420, y 130..230 of 640x360
    box = [200 / 640, 120 / 360, 440 / 640, 240 / 360]
    ov = ClipOverlay(path=str(logo), start=0.5, segment_id="logo#0", mode="screen", opacity=1.0, box=box)
    f = decode(render_clip(mk(media["index"], dur=4, overlay=ov), plan, tmp_path / "o.mp4", scale=SCALE))[-1]
    h, w = f.shape[:2]
    row = f[h // 2].min(axis=1) > 200  # white across the row
    assert row.sum() > 0.6 * w  # the mark now spans most of the frame width (was ~0.3 without the box)


def test_fit_crop_bottom_cuts_the_scorebug_band(tmp_path, plan, media):
    """A fitted game shot drops the source's bottom band (scorebug): the fitted picture is shorter by that share."""
    def band(c, name):
        frames = decode(render_clip(c, plan, tmp_path / name, scale=SCALE))
        assert len(frames) == c.duration_frames
        rough = np.abs(np.diff(frames[0].astype(np.float32), axis=1)).mean(axis=(1, 2))
        return int((rough > 4 * np.median(rough[:40])).sum())  # sharp rows = the fitted picture
    full = band(mk(media["square"], start=0.5, dur=4, layout="fitBlur"), "full.mp4")
    cut = band(mk(media["square"], start=0.5, dur=4, layout="fitBlur", crop_bottom=0.75), "cut.mp4")
    assert abs(full - 152) <= 10
    assert abs(cut - 0.75 * 152) <= 10 and cut < full - 25


def test_letterboxed_style_crops_fill_clips_to_the_band(tmp_path, plan, media):
    """A letterbox style (the Honnold interview edit: 22 % bars) shows a widescreen window of the source in
    the band between the bars, not a 9:16 crop with its top and bottom masked off."""
    from edit_engine.cliprender import band_of

    lb = plan.model_copy(deep=True)
    lb.look.grade.letterbox = 0.22
    assert band_of(lb) == pytest.approx(0.56)
    truth = media["truth"]
    t = 0.5
    sx = truth.center(t)[0] / truth.w
    c = mk(media["square"], start=t, dur=1, subject_x=sx)
    f = decode(render_clip(c, lb, tmp_path / "band.mp4", scale=SCALE))[0].astype(np.float32)
    assert f.shape[:2] == (480, 270)
    band_h = 268  # even(480 * 0.56)
    top = (480 - band_h) // 2
    assert f[: top - 2].max() < 24 and f[top + band_h + 2:].max() < 24  # black where the bars go
    assert f[top + 2: top + band_h - 2].mean() > 30  # picture in the band
    from edit_engine.prep import crop_box

    cw, ch, x, _ = crop_box(640, 360, 1080, round(1920 * 0.56), sx, 0.5)
    assert cw > 1.5 * crop_box(640, 360, 1080, 1920, sx, 0.5)[0]  # a much wider window of the source
    expect = (truth.center(t)[0] - x) * 270 / cw
    assert square_x(f[top: top + band_h]) == pytest.approx(expect, abs=2.5)
    full = render_clip(c, plan, tmp_path / "full.mp4", scale=SCALE)
    assert decode(full)[0][:20].mean() > 24  # no letterbox: unchanged full-frame fill


def test_letterboxed_fit_black_is_centred_in_the_band(tmp_path, plan, media):
    """A shot too soft to fill the band (the 480p Karp interview) is fitted over black, centred, so the black
    around it lines up with the style's bars: a wider widescreen band, not a picture riding high in it."""
    lb = plan.model_copy(deep=True)
    lb.look.grade.letterbox = 0.22
    c = mk(media["square"], start=0.5, dur=1, layout="fitBlack")
    f = decode(render_clip(c, lb, tmp_path / "fb.mp4", scale=SCALE))[0].astype(np.float32)
    rows = np.where(f.mean(axis=(1, 2)) > 24)[0]
    fit_h = round(270 * 360 / 640)
    assert rows[-1] - rows[0] == pytest.approx(fit_h, abs=4)
    assert (rows[0] + rows[-1]) / 2 == pytest.approx(240, abs=3)  # centred in the frame = centred in the band

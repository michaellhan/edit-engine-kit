"""Subject tracking and crop checks (synthetic ground truth; YuNet itself only in a skippable smoke test)."""

import numpy as np
import pytest

from edit_engine.prep import crop_box
from edit_engine.synth import make_moving_square_video
from edit_engine.tracking import (
    MAX_UPSCALE,
    MAX_UPSCALE_FACE,
    base_crop,
    camera_path,
    crop_check,
    crop_rect,
    interp_track,
    max_zoom,
    subject_track,
    yunet_detector,
    yunet_model_path,
)


def square_detector(frame: np.ndarray) -> np.ndarray:
    """Fake face detector: the orange synthetic square is the 'face' (eyes at 40% of its height)."""
    f = frame.astype(np.int16)
    m = (f[..., 2] > 150) & (f[..., 1] > 120) & (f[..., 0] < 140)
    ys, xs = np.nonzero(m)
    if len(xs) < 20:
        return np.zeros((0, 15), np.float32)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    w, h = x1 - x0, y1 - y0
    ey = y0 + 0.4 * h
    row = [x0, y0, w, h, x0 + 0.3 * w, ey, x0 + 0.7 * w, ey, x0 + 0.5 * w, y0 + 0.6 * h,
           x0 + 0.35 * w, y0 + 0.8 * h, x0 + 0.65 * w, y0 + 0.8 * h, 0.95]
    return np.array([row], np.float32)


# ---------------------------------------------------------------------------------------------- geometry


def test_base_crop_and_rect_match_prep_crop_box():
    assert base_crop(1920, 1080, 1080, 1920) == crop_box(1920, 1080, 1080, 1920, 0.5, 0.5)[:2]
    x, y, w, h = crop_rect(1920, 1080, 1080, 1920, 0.0, 0.5, 1.0)
    assert (float(x), float(y), float(w), float(h)) == (0.0, 0.0, 608.0, 1080.0)  # clamped at the left edge
    x, y, w, h = crop_rect(1920, 1080, 1080, 1920, 0.5, 0.2, 2.0)
    assert float(w) == 304 and float(h) == 540 and float(y) == 0.0  # zoom tightens, still inside the frame
    assert max_zoom(1920, 1080, 1080, 1920) == pytest.approx(MAX_UPSCALE * 1080 / 1920)
    assert max_zoom(1280, 720, 1080, 1920) == 1.0


def test_interp_track_is_smooth_and_holds_at_the_ends():
    tr = [[0.0, 0.2, 0.5, 1.0], [1.0, 0.4, 0.5, 1.0], [2.0, 0.4, 0.5, 1.2]]
    cx, _, z = interp_track(tr, [-1.0, 0.5, 1.5, 3.0])
    assert cx[0] == pytest.approx(0.2) and cx[-1] == pytest.approx(0.4) and z[-1] == pytest.approx(1.2)
    assert 0.2 < cx[1] < 0.4 and cx[2] == pytest.approx(0.4)  # PCHIP: no overshoot past the plateau


# ---------------------------------------------------------------------------------------------- crop check


def test_crop_check_static_crop_flags():
    crop = crop_box(1920, 1080, 1080, 1920, 0.5, 0.5)  # x 656..1264
    centred = [0.45, 0.3, 0.55, 0.5]
    assert crop_check(crop, [centred], src_w=1920, src_h=1080) == []
    assert "face_cut" in crop_check(crop, [[0.32, 0.3, 0.40, 0.5]], src_w=1920, src_h=1080)
    assert "face_cut" in crop_check(crop, [[0.05, 0.3, 0.15, 0.5]], src_w=1920, src_h=1080)
    assert crop_check(crop, [[0.49, 0.3, 0.51, 0.34]], src_w=1920, src_h=1080) == ["face_tiny"]
    small = crop_box(1280, 720, 1080, 1920, 0.5, 0.5)
    assert crop_check(small, [], src_w=1280, src_h=720) == ["upscale_too_high"]  # 720p fill = 2.67x
    assert crop_check(crop, [], src_w=1920, src_h=1080, text_boxes=[[0.3, 0.8, 0.6, 0.9]]) == ["text_cut"]
    assert crop_check(crop, [], src_w=1920, src_h=1080, text_boxes=[[0.40, 0.8, 0.6, 0.9]]) == []


def test_crop_check_track_flags():
    faces = [[t, 0.2 + 0.2 * t - 0.04, 0.3, 0.2 + 0.2 * t + 0.04, 0.45] for t in (0.0, 0.5, 1.0, 1.5)]
    follow = [[t, 0.2 + 0.2 * t, 0.5, 1.0] for t in (0.0, 0.5, 1.0, 1.5)]
    still = [[0.0, 0.2, 0.5, 1.0]]
    assert crop_check(follow, faces, src_w=1920, src_h=1080) == []
    assert "face_cut" in crop_check(still, faces, src_w=1920, src_h=1080)
    zoomed = [[0.0, 0.5, 0.5, 1.5]]
    assert "upscale_too_high" in crop_check(zoomed, [], src_w=1920, src_h=1080)


# ---------------------------------------------------------------------------------------------- camera path


def test_camera_path_holds_still_inside_dead_zone():
    t = np.arange(40) / 5
    target = 0.5 + 0.03 * np.sin(t * 7.0)
    cam = camera_path(target, dead_zone=0.04, rate=5, lo=0.16, hi=0.84)
    assert np.ptp(cam) < 1e-9


def test_camera_path_follows_without_overshoot():
    target = np.concatenate([np.full(15, 0.3), np.linspace(0.3, 0.7, 20), np.full(15, 0.7)])
    cam = camera_path(target, dead_zone=0.04, rate=5, lo=0.16, hi=0.84)
    assert np.all(np.diff(cam) >= -1e-12)  # monotone: no overshoot or hunting
    assert cam.min() >= 0.3 - 1e-9 and cam.max() <= 0.7 + 1e-9
    assert np.abs(cam - target).max() <= 0.04 + 0.02
    assert np.ptp(cam[:8]) < 1e-3 and np.ptp(cam[-8:]) < 1e-3  # settled holds at both ends
    jerk = np.abs(np.diff(cam, 2)).max()
    assert jerk < 0.01  # eased: no sudden velocity changes


# ---------------------------------------------------------------------------------------------- subject_track


@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    d = tmp_path_factory.mktemp("track")
    moving = d / "moving.mp4"
    mt = make_moving_square_video(moving, frames=90, vx=110.0, x0=150.0)
    wobble = d / "wobble.mp4"
    wt = make_moving_square_video(wobble, frames=90, vx=0.0, x0=330.0, jitter=6.0)
    face = d / "face.mp4"
    ft = make_moving_square_video(face, w=1920, h=1080, frames=60, size=120, vx=150.0, x0=800.0, y=500.0)
    return {"moving": (moving, mt), "wobble": (wobble, wt), "face": (face, ft), "dir": d}


def test_salient_track_follows_moving_square(videos):
    path, truth = videos["moving"]
    tr = subject_track(path, 0.0, 2.8, detector=lambda f: np.zeros((0, 15), np.float32))
    assert tr.kind == "salient"
    cw_n = base_crop(640, 360, 1080, 1920)[0] / 640
    for t, cx, _, z in tr.samples:
        assert z == 1.0
        assert abs(cx - truth.center(t)[0] / 640) < 0.18 * cw_n + 0.01  # within the (looser) dead zone
    assert "face_cut" not in tr.flags


def test_salient_track_follows_a_subject_that_moves_out_of_its_box(videos):
    """A Gemini subject box is one sampled moment (the B-2 flying in): the crop must still follow the subject
    where it actually is, not hold on empty sky at the box."""
    path, truth = videos["moving"]
    box = [0.0, 0.0, 0.12, 1.0]  # far left strip: the square spends most of the clip outside it
    tr = subject_track(path, 0.0, 2.8, detector=lambda f: np.zeros((0, 15), np.float32), prefer_box=box,
                       default_xy=(0.06, 0.5))
    cw_n = base_crop(640, 360, 1080, 1920)[0] / 640
    for t, cx, _, _ in tr.samples:
        x = truth.center(t)[0] / 640
        assert abs(cx - min(max(x, cw_n / 2), 1 - cw_n / 2)) < 0.5 * cw_n  # the square stays in the crop


def test_track_does_not_jitter_for_a_wobbling_subject(videos):
    path, truth = videos["wobble"]
    tr = subject_track(path, 0.0, 2.8, detector=lambda f: np.zeros((0, 15), np.float32))
    xs = np.array([s[1] for s in tr.samples])
    assert np.ptp(xs) < 0.004  # < 2.5 px of camera movement on a 640 px source
    assert abs(xs.mean() - truth.x0 / 640) < 0.05


def test_face_track_frames_eyes_on_upper_third(videos, tmp_path):
    path, truth = videos["face"]
    tr = subject_track(path, 0.0, 1.8, detector=square_detector)
    assert tr.kind == "face" and len(tr.faces) == len(tr.samples)
    zmax = max_zoom(1920, 1080, 1080, 1920, MAX_UPSCALE_FACE)
    # a 120 px face in a 608 px crop (0.20) already fills FACE_FRAC_TARGET: no zoom (2026-11-30: wider), and never
    # past the face upscale cap
    assert 1.0 <= tr.zoom <= zmax
    assert tr.flags == []
    for (_t, cx, cy, z), face in zip(tr.samples, tr.faces, strict=True):
        x, y, w, h = crop_rect(1920, 1080, 1080, 1920, cx, cy, z)
        fx = (face[1] + face[3]) / 2 * 1920
        assert abs(fx - (x + w / 2)) < 0.15 * w  # face near the horizontal centre
        eyes = (face[2] + 0.4 * (face[4] - face[2])) * 1080
        assert 0.2 < (eyes - y) / h < 0.5  # eyes in the upper part (upper third when not clamped)
    # cached per source identity + span (detector=None path uses YuNet, so cache only that path)
    if yunet_model_path(download=False) is not None:
        cache = tmp_path / "c"
        a = subject_track(path, 0.0, 1.0, cache_dir=cache)
        assert list(cache.glob("track-*.json"))
        assert subject_track(path, 0.0, 1.0, cache_dir=cache).samples == a.samples


def test_star_box_follows_the_face_at_its_head_not_a_bigger_face_inside_it(videos):
    """A star box from one frame can hold two people (NBA: Wembanyama and a Timberwolf); the face nearest the
    box's head at the moment it was seen is the star, even if the other face is bigger."""
    path, _ = videos["face"]

    def two_faces(frame):
        h, w = frame.shape[:2]

        def row(cx, cy, s, conf):
            x0, y0 = cx * w - s / 2, cy * h - s / 2
            return [x0, y0, s, s, x0 + 0.3 * s, y0 + 0.4 * s, x0 + 0.7 * s, y0 + 0.4 * s, cx * w, y0 + 0.6 * s,
                    x0 + 0.35 * s, y0 + 0.8 * s, x0 + 0.65 * s, y0 + 0.8 * s, conf]
        return np.array([row(0.40, 0.32, 0.09 * w, 0.95), row(0.60, 0.22, 0.075 * w, 0.9)], np.float32)

    box = [0.32, 0.12, 0.76, 1.0]
    plain = subject_track(path, 0.0, 1.8, detector=two_faces, prefer_box=box)
    star = subject_track(path, 0.0, 1.8, detector=two_faces, prefer_box=box, prefer_t=0.9)
    assert plain.kind == star.kind == "face"
    assert abs(np.mean([f[1] + f[3] for f in plain.faces]) / 2 - 0.40) < 0.02  # bigger face wins without a time
    assert abs(np.mean([f[1] + f[3] for f in star.faces]) / 2 - 0.60) < 0.02  # the face at the box's head

    calls = []

    def star_seen_late(frame):  # the star's face only in the last ~quarter of the span (a missed camera cut)
        calls.append(1)
        rows = two_faces(frame)
        return rows if len(calls) > 15 else rows[:1]  # 4 of 19 samples: under the 0.3 face ratio

    late = subject_track(path, 0.0, 1.8, detector=star_seen_late, prefer_box=box, prefer_t=1.7, fps_sample=10)
    assert len(calls) == 19
    assert late.kind == "face" and abs(np.mean([f[1] + f[3] for f in late.faces]) / 2 - 0.60) < 0.02

    calls.clear()

    def small_star_seen_late(frame):  # mid-dunk: the star's face small and rarely detected -> no face zoom
        rows = star_seen_late(frame)
        if len(rows) > 1:
            rows = rows.copy()
            rows[1, 2:4] = rows[1, 2:4] * 0.4
        return rows

    small = subject_track(path, 0.0, 1.8, detector=small_star_seen_late, prefer_box=box, prefer_t=1.7,
                          fps_sample=10)
    assert small.kind != "face"


def test_yunet_smoke():
    if yunet_model_path(download=False) is None:
        pytest.skip("YuNet model not downloaded (work/models/); offline")
    det = yunet_detector()
    assert det is not None
    noise = (np.random.default_rng(0).random((360, 640, 3)) * 255).astype(np.uint8)
    out = det(noise)
    assert out.shape[1] == 15 and len(out) == 0


def test_active_area_finds_symmetric_letterbox_and_ignores_full_frames(tmp_path):
    import subprocess

    from edit_engine.tracking import active_area, fit_track_to_area

    boxed = tmp_path / "boxed.mp4"
    full = tmp_path / "full.mp4"
    # a 320x120 picture letterboxed into a 320x180 frame (30 px bars top and bottom)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x120:rate=10:duration=2",
                    "-vf", "pad=320:180:0:30:black", "-pix_fmt", "yuv420p", str(boxed)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=2",
                    "-pix_fmt", "yuv420p", str(full)], check=True)
    a = active_area(boxed, 0, 2)
    assert a is not None
    x, y, w, h = a
    assert abs(y - 30) <= 2 and abs(h - 120) <= 4 and w >= 316
    assert active_area(full, 0, 2) is None
    track, up = fit_track_to_area([[0.0, 0.5, 0.5, 1.0]], a, 320, 180, 1080, 1920)
    t, cx, cy, z = track[0]
    assert z >= 180 / h - 1e-6  # zoomed past the bars
    crop_h = 180 / z
    assert cy * 180 - crop_h / 2 >= y - 1 and cy * 180 + crop_h / 2 <= y + h + 1


def test_active_area_finds_uneven_bars_that_never_change(tmp_path):
    import subprocess

    from edit_engine.tracking import active_area

    uneven = tmp_path / "uneven.mp4"
    # bars of 28 and 42 px (Kill Bill's crazy-88 clip: 140 above, 140 + a dark strip below)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x110:rate=10:duration=2",
                    "-vf", "pad=320:180:0:28:black", "-pix_fmt", "yuv420p", str(uneven)], check=True)
    a = active_area(uneven, 0, 2)
    assert a is not None
    assert abs(a[1] - 28) <= 2 and abs(a[3] - 110) <= 4 and a[2] >= 316


def test_area_past_picture_flags_corners_written_as_a_size(tmp_path):
    import subprocess

    from edit_engine.tracking import area_past_picture

    boxed = tmp_path / "boxed.mp4"
    # a 320x120 picture letterboxed into a 320x180 frame: the picture is (0, 30, 320, 120)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x120:rate=10:duration=2",
                    "-vf", "pad=320:180:0:30:black", "-pix_fmt", "yuv420p", str(boxed)], check=True)
    assert area_past_picture(boxed, 0, 2, (0, 30, 320, 120)) is None  # the picture as [x, y, w, h]
    assert area_past_picture(boxed, 0, 2, (10, 35, 300, 110)) is None  # inside the picture
    msg = area_past_picture(boxed, 0, 2, (0, 30, 320, 150))  # corners (0, 30, 320, 150) read as a size
    assert msg is not None and "black band" in msg
    full = tmp_path / "full.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=2",
                    "-pix_fmt", "yuv420p", str(full)], check=True)
    assert area_past_picture(full, 0, 2, (0, 0, 300, 160)) is None  # no bars at all


def test_frame_text_boxes_keeps_logo_wall_whole_and_drops_chyrons():
    from edit_engine.tracking import crop_rect, frame_text_boxes

    face = [[0.0, 0.47, 0.22, 0.53, 0.36]]
    logo = [0.3656, 0.0333, 0.6344, 0.1528]
    (t, cx, cy, z), = frame_text_boxes([[0.0, 0.5, 0.41, 1.56]], [logo], face, 1920, 1080)
    x, y, w, h = crop_rect(1920, 1080, 1080, 1920, cx, cy, z)
    assert x <= logo[0] * 1920 and x + w >= logo[2] * 1920 and y <= logo[1] * 1080  # logo whole
    assert z < 1.56
    chyron = [0.1, 0.85, 0.9, 0.95]
    (t, cx, cy, z), = frame_text_boxes([[0.0, 0.5, 0.5, 1.3]], [chyron], face, 1920, 1080)
    x, y, w, h = crop_rect(1920, 1080, 1080, 1920, cx, cy, z)
    assert y + h <= chyron[1] * 1080 + 1  # chyron left out


def test_action_track_follows_and_frames_the_action_box():
    """The crop centre follows located action boxes between their sample times and one zoom frames the box
    with a margin; a face outside the action does not keep its face track."""
    from edit_engine.tracking import (
        SubjectTrack,
        action_track,
        base_crop,
        crop_rect,
        face_in_action,
        interp_track,
    )

    W, H = 1920, 1080
    boxes = [(10.0, [0.20, 0.40, 0.28, 0.75]), (11.0, [0.60, 0.40, 0.68, 0.75])]  # a player crossing the floor
    tr = action_track(boxes, 9.5, 11.5, src_w=W, src_h=H)
    assert tr.kind == "action" and tr.zoom > 1.0 and "upscale_too_high" not in tr.flags
    for t, b in boxes:
        cx, cy, z = (float(v[0]) for v in interp_track(tr.samples, t))
        x, y, w, h = (float(v) for v in crop_rect(W, H, 1080, 1920, cx, cy, z))
        assert x <= b[0] * W and b[2] * W <= x + w and y <= b[1] * H and b[3] * H <= y + h
    cw0, _ = base_crop(W, H, 1080, 1920)
    assert cw0 / tr.zoom < W * 0.5  # tighter than the plain 9:16 strip
    fan = SubjectTrack([[10.0, 0.9, 0.3, 1.5]], faces=[[10.0, 0.85, 0.2, 0.95, 0.4]], kind="face")
    star = SubjectTrack([[10.0, 0.24, 0.5, 1.5]], faces=[[10.0, 0.22, 0.42, 0.26, 0.5]], kind="face")
    assert not face_in_action(fan, boxes[:1]) and face_in_action(star, boxes[:1])


def test_a_source_already_framed_for_9_16_keeps_its_whole_frame(tmp_path):
    """The face tracker punched 1.86x into a vertical group photo (the nearest face was the back of a third
    player's head) and 2.8x onto a tweet card's avatar. A 9:16 source without baked-in bars, and every curated
    still, plays whole; a 9:16 source with a landscape picture inside its bars is still framed."""
    import subprocess

    from edit_engine import create
    from edit_engine.scenes import Segment

    def video(name: str, vf: str) -> str:
        p = tmp_path / name
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x808080:s=108x192:d=1:r=10",
                        "-vf", vf, "-pix_fmt", "yuv420p", str(p)], check=True)
        return str(p)

    def seg(src: str) -> Segment:
        return Segment(id="s", source=src, start=0.0, end=1.0, shot_index=0, src_width=1080, src_height=1920)

    full = video("tiktok.mp4", "noise=alls=20:allf=t")
    barred = video("repost.mp4", "crop=108:116,noise=alls=20:allf=t,pad=108:192:0:38:black")
    assert create._framing(seg(full), 0.0, 1.0, None, tmp_path) == ([], set())
    assert create._framing(seg(str(tmp_path / "still_tweet_x.mp4")), 0.0, 1.0, None, tmp_path) == ([], set())
    assert not create._framed_for(seg(barred), 1080, 1920, tmp_path)
    assert not create._framed_for(seg(full), 1080, round(1920 * 0.6), tmp_path)  # a letterboxed style's band


def test_shots_are_framed_in_parallel_with_the_results_of_one_at_a_time(monkeypatch):
    """create frames a plan's shots FRAMING_WORKERS at a time (cold, tracking was 53 of a 64 s compile). Results
    come back in order; the spans of one camera shot run in one worker one after another (its whole-shot track
    is computed once, then read from the cache); a plan's tracks and layouts are what one-at-a-time gave."""
    import json
    import threading
    import time
    from pathlib import Path
    from types import SimpleNamespace

    from edit_engine import create
    from edit_engine.edl import Clip, ClipSource, EditPlan
    from edit_engine.scenes import Segment

    calls: list[tuple[str, float, int]] = []
    busy: set[tuple[str, int]] = set()
    lock = threading.Lock()

    def framing(seg, t0, t1, lib, cache, out_w=1080, out_h=1920):
        key = (seg.source, seg.shot_index)
        with lock:
            assert key not in busy  # never two spans of one shot at once
            busy.add(key)
            calls.append((seg.id, t0, threading.get_ident()))
        time.sleep(0.01)
        with lock:
            busy.discard(key)
        if seg.id == "a#0" and t0 == 0.0:
            return [], {"face_cut"}  # no track: a later clip of it is framed again
        return [[t0, 0.5, 0.5, 1.0]], {"face_cut"} if seg.id == "b#0" else set()

    monkeypatch.setattr(create, "_framing", framing)
    segs = [Segment(id=f"{s}#{i}", source=f"{s}.mp4", start=float(i), end=float(i + 1), shot_index=i // 2)
            for s in "abc" for i in range(4)]
    items = [(g, g.start, g.end) for g in segs]
    lib = SimpleNamespace(segments=segs, star_boxes={}, subject_boxes={})
    got = create._framings(items, lib, None, 1080, 1920)
    assert got == [framing(g, g.start, g.end, None, None) for g in segs]
    threads = {}
    for sid, _, tid in calls[:len(segs)]:
        threads.setdefault(sid.split("#")[0] + str(int(sid.split("#")[1]) // 2), set()).add(tid)
    assert all(len(t) == 1 for t in threads.values())  # a shot stays on one worker

    fx = json.loads((Path(__file__).parent / "fixtures" / "edit_plan.sample.json").read_text())
    fx["clips"] = []
    plan = EditPlan.model_validate(fx)

    def clip(i, sid, start):
        return Clip(id=f"c{i}", src=f"clips/c{i}.mp4", from_frame=30 * i, duration_frames=30,
                    source=ClipSource(path=f"{sid[0]}.mp4", start=start, duration=1.0, segment_id=sid))

    plan.clips = [clip(0, "a#0", 0.0), clip(1, "b#0", 0.0), clip(2, "a#0", 0.5), clip(3, "b#0", 0.5),
                  clip(4, "c#2", 2.0), clip(5, "gone#0", 0.0)]
    calls.clear()
    tracks, layouts = create._tracks_for(plan, lib, None)
    # the first span of each segment in parallel, then a#0 again (its first framing had no track); b#0's repeat
    # is skipped as before
    assert sorted(c[:2] for c in calls[:3]) == [("a#0", 0.0), ("b#0", 0.0), ("c#2", 2.0)]
    assert [c[:2] for c in calls[3:]] == [("a#0", 0.5)]
    assert tracks == {"a#0": [[0.5, 0.5, 0.5, 1.0]], "b#0": [[0.0, 0.5, 0.5, 1.0]], "c#2": [[2.0, 0.5, 0.5, 1.0]]}
    assert layouts == {"a#0": "fitBlur", "b#0": "fitBlur"}


def test_one_cache_entry_asked_for_at_once_is_computed_once(monkeypatch, tmp_path):
    """Every quote of an interview shares its shot's letterbox area: workers asking at once wait for one ffmpeg
    pass, then read the cache."""
    import threading
    import time

    from edit_engine import tracking

    src = tmp_path / "talk.mp4"
    src.write_bytes(b"x")
    runs = []

    def slow(path, start, end, fps):
        runs.append(start)
        time.sleep(0.05)
        return (0, 140, 1920, 800)

    monkeypatch.setattr(tracking, "_active_area", slow)
    got = []
    threads = [threading.Thread(target=lambda: got.append(tracking.active_area(src, 0.0, 60.0, cache_dir=tmp_path)))
               for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert runs == [0.0] and got == [(0, 140, 1920, 800)] * 4
    assert tracking.active_area(src, 10.0, 60.0, cache_dir=tmp_path) and runs == [0.0, 10.0]  # another span: its own


def test_active_area_short_and_dark_spans(tmp_path):
    """A montage shot of a few frames still finds the bars (cropdetect skips its first 2 frames by default), and
    a shot that is all dark is judged by the footage around it; a full-frame file stays None either way."""
    import subprocess

    from edit_engine.tracking import active_area

    boxed = tmp_path / "boxed.mp4"
    full = tmp_path / "full.mp4"
    # 1 s of near-black picture, then 2 s of picture, letterboxed 320x120 in 320x180
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x060606:size=320x120:rate=10:duration=1",
                    "-f", "lavfi", "-i", "testsrc2=size=320x120:rate=10:duration=2", "-filter_complex",
                    "[0][1]concat=n=2:v=1,pad=320:180:0:30:black", "-pix_fmt", "yuv420p", str(boxed)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x060606:size=320x180:rate=10:duration=1",
                    "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=2", "-filter_complex",
                    "[0][1]concat=n=2:v=1", "-pix_fmt", "yuv420p", str(full)], check=True)
    short = active_area(boxed, 1.5, 1.8)  # 0.3 s: three frames
    assert short is not None and abs(short[1] - 30) <= 2 and abs(short[3] - 120) <= 4
    dark = active_area(boxed, 0.2, 0.6)  # nothing but near-black picture inside the bars
    assert dark is not None and abs(dark[1] - 30) <= 2
    assert active_area(full, 1.5, 1.8) is None
    assert active_area(full, 0.2, 0.6) is None


def test_active_area_keeps_real_bars_when_one_side_is_dark(tmp_path):
    """Symmetric top/bottom bars count even when the picture's left side is in shadow (cropdetect then trims that
    side too, so the box is lopsided across): the bars stay, the side crop goes. A dark sky alone is still not a
    letterbox."""
    import subprocess

    from edit_engine.tracking import active_area

    shaded = tmp_path / "shaded.mp4"
    sky = tmp_path / "sky.mp4"
    # 320x120 picture letterboxed in 320x180, its left 40 px near black (a staircase in shadow)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x120:rate=10:duration=1",
                    "-vf", "drawbox=x=0:y=0:w=40:h=120:color=0x050505:t=fill,pad=320:180:0:30:black",
                    "-pix_fmt", "yuv420p", str(shaded)], check=True)
    # full frame whose top 40 px are near black (a night sky): no bars
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=1",
                    "-vf", "drawbox=x=0:y=0:w=320:h=40:color=0x050505:t=fill", "-pix_fmt", "yuv420p", str(sky)],
                   check=True)
    a = active_area(shaded, 0.2, 0.43)
    assert a is not None
    x, y, w, h = a
    assert abs(y - 30) <= 2 and abs(h - 120) <= 4 and x == 0 and w == 320
    assert active_area(sky, 0.2, 0.43) is None


def test_framing_problems_flags_face_only_crops_and_heads_cut_by_the_source():
    """The user, 2026-11-30, on five edits: "dont want just face mostly". A 16:9 close-up keeps only its middle
    56% in 9:16, so the face fills the vertical frame; a source camera framed chin-to-forehead shows a mouth."""
    from edit_engine.tracking import framing_problems

    close = [[t, 0.35, 0.10, 0.65, 0.75] for t in (0.0, 0.5, 1.0)]  # 576 px wide in a 608 px wide 9:16 window
    assert any("close-up" in p for p in framing_problems(close, [], src_w=1920, src_h=1080))
    chin = [[t, 0.45, 0.0, 0.58, 0.4] for t in (0.0, 0.5, 1.0)]  # narrow enough, but the head is cut at the top
    assert framing_problems(chin, [], src_w=1920, src_h=1080) == [
        "the source frames the face cut off at the top (chin-to-forehead)"]
    medium = [[t, 0.46, 0.2, 0.54, 0.38] for t in (0.0, 0.5, 1.0)]  # a whole face with room around it
    assert framing_problems(medium, [], src_w=1920, src_h=1080) == []
    # the same face, but a 2.39:1 film filled to 9:16 (zoom 1.33): the window is narrower, the face fills it
    assert any("close-up" in p for p in framing_problems(
        [[t, 0.40, 0.2, 0.56, 0.5] for t in (0.0, 1.0)], [[0.0, 0.5, 0.5, 1.33], [1.0, 0.5, 0.5, 1.33]],
        src_w=1920, src_h=1080))
    assert framing_problems([], [], src_w=1920, src_h=1080) == []  # nothing detected: nothing claimed
    # the head touching the top of the picture inside baked-in bars counts as cut too
    assert "cut off" in framing_problems([[0.0, 0.45, 0.125, 0.55, 0.4]], [], src_w=1920, src_h=1080,
                                         area=[0, 135, 1920, 810])[0]


def test_static_window_that_loses_the_face_is_caught():
    """usain-bolt: a centre crop of an interview where he sat at the right showed his knees; conor: a fixed window on
    a handheld close-up had his face half out of frame. static_cut_share counts the face samples a fixed window cuts."""
    from edit_engine.tracking import SubjectTrack, static_cut_share, static_point

    right = [[t, 0.70, 0.10, 0.76, 0.25] for t in (0.0, 0.5, 1.0)]  # a face at x 0.73 of a 16:9 frame
    assert static_cut_share(right, src_w=1920, src_h=1080, cx=0.5, cy=0.5) == 1.0  # the window is 0.34-0.66
    assert static_cut_share(right, src_w=1920, src_h=1080, cx=0.73, cy=0.5) == 0.0
    drift = [[0.0, 0.30, 0.1, 0.40, 0.3], [0.5, 0.45, 0.1, 0.55, 0.3], [1.0, 0.60, 0.1, 0.70, 0.3]]  # handheld
    assert static_cut_share(drift, src_w=1920, src_h=1080, cx=0.5, cy=0.5) > 0.5  # no fixed window holds it
    assert static_cut_share([], src_w=1920, src_h=1080, cx=0.5, cy=0.5) == 0.0
    st = SubjectTrack(samples=[[0.0, 0.73, 0.5, 1.0], [1.0, 0.74, 0.5, 1.0], [2.0, 0.72, 0.5, 1.0]], faces=right,
                      kind="face", src_w=1920, src_h=1080)
    assert static_point(st) == (0.73, 0.5)
    assert static_point(SubjectTrack(samples=[[0.0, 0.5, 0.5, 1.0]], kind="default")) is None

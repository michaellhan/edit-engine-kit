"""Person matte (matte.py): cache keying, temporal smoothing, edge helpers and compositing on synthetic arrays;
the Swift/Vision tool itself only on macOS with swiftc (a person-free synthetic clip: shapes and frame count)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from edit_engine import matte as M


def _disc(h: int, w: int, cx: float, cy: float, r: float) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    return (((xx - cx) ** 2 + (yy - cy) ** 2) <= r * r).astype(np.uint8) * 255


# ---------------------------------------------------------------- cache


def test_cache_key_tracks_identity_span_and_settings(tmp_path):
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"x" * 100)
    k = M.cache_key(src, 1.0, 2.0, 30, "balanced", None)
    assert k == M.cache_key(src, 1.0, 2.0, 30, "balanced", None)
    assert k == M.cache_key(src, 1.0004, 2.0, 30, "balanced", 0)  # rounded to ms; no cap == 0
    assert k == M.cache_key(src, 1, 2, 30.0, "balanced", None)  # int and float spans share an entry
    others = {M.cache_key(src, 1.1, 2.0, 30, "balanced", None), M.cache_key(src, 1.0, 2.5, 30, "balanced", None),
              M.cache_key(src, 1.0, 2.0, 24, "balanced", None), M.cache_key(src, 1.0, 2.0, 30, "accurate", None),
              M.cache_key(src, 1.0, 2.0, 30, "balanced", 256)}
    assert k not in others and len(others) == 5
    os.utime(src, ns=(1, 1))  # touched source -> new key
    assert M.cache_key(src, 1.0, 2.0, 30, "balanced", None) != k
    src.write_bytes(b"x" * 101)
    assert M.cache_key(src, 1.0, 2.0, 30, "balanced", None) != k


def test_person_matte_runs_vision_once_then_reads_the_cache(tmp_path, monkeypatch):
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"video")
    calls = []
    raw = np.zeros((5, 6, 8), np.uint8)
    raw[2] = 255  # a one-frame pop that median smoothing removes

    def fake_run(s, start, end, out, **kw):
        calls.append((s, start, end, kw))
        np.save(out, raw)
        return {"frames": 5, "width": 8, "height": 6, "elapsed": 0.1}

    monkeypatch.setattr(M, "run_vision", fake_run)
    a = M.person_matte(src, 0.0, 5 / 30, cache_dir=tmp_path / "c", smooth=None)
    b = M.person_matte(src, 0.0, 5 / 30, cache_dir=tmp_path / "c", smooth="median")
    assert len(calls) == 1 and calls[0][3]["quality"] == "balanced"
    assert np.array_equal(a, raw) and b.max() == 0
    files = sorted(p.name for p in (tmp_path / "c").iterdir())
    assert len(files) == 2 and files[0].endswith(".json") and files[1].endswith(".npy")  # no temp left behind
    mm = M.person_matte(src, 0.0, 5 / 30, cache_dir=tmp_path / "c", smooth=None, mmap=True)
    assert isinstance(mm, np.memmap) and np.array_equal(mm, raw)
    M.person_matte(src, 0.0, 5 / 30, quality="fast", cache_dir=tmp_path / "c")
    assert len(calls) == 2  # another quality is another entry


def test_person_matte_fits_size_before_smoothing(tmp_path, monkeypatch):
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"video")
    raw = np.zeros((4, 30, 40), np.uint8)
    raw[:, 10:20, 10:30] = 255

    def fake_run(s, start, end, out, **kw):
        np.save(out, raw)
        return {"frames": 4, "width": 40, "height": 30, "elapsed": 0.1}

    monkeypatch.setattr(M, "run_vision", fake_run)
    small = M.person_matte(src, 0, 4 / 30, size=(20, 15), cache_dir=tmp_path)
    assert small.shape == (4, 15, 20) and small.dtype == np.uint8 and not isinstance(small, np.memmap)
    full = M.person_matte(src, 0, 4 / 30, smooth=None, cache_dir=tmp_path)
    assert not isinstance(full, np.memmap) and full.flags.writeable and np.array_equal(full, raw)


def test_failed_vision_run_leaves_no_cache_entry(tmp_path, monkeypatch):
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"video")

    def boom(s, start, end, out, **kw):
        Path(out).write_bytes(b"partial")
        raise M.MatteError("decode failed")

    monkeypatch.setattr(M, "run_vision", boom)
    with pytest.raises(M.MatteError):
        M.person_matte(src, 0.0, 1.0, cache_dir=tmp_path / "c")
    assert list((tmp_path / "c").iterdir()) == []


def test_bad_quality_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        M.run_vision(tmp_path / "x.mp4", 0, 1, tmp_path / "o.npy", quality="ultra")


# ---------------------------------------------------------------- temporal smoothing


def test_median3_removes_one_frame_pops_and_keeps_real_moves_without_lag():
    m = np.zeros((8, 4, 4), np.uint8)
    m[3, 1, 1] = 255  # flicker: one frame only
    m[5:, 2, 2] = 255  # a real change from frame 5 on
    out = M.median3(m)
    assert out[3, 1, 1] == 0
    assert list(out[:, 2, 2]) == [0, 0, 0, 0, 0, 255, 255, 255]
    assert out.dtype == np.uint8 and out.shape == m.shape
    assert np.array_equal(M.median3(m[:2]), m[:2])


def test_ema_is_zero_phase_and_keeps_constants():
    m = np.zeros((21, 1, 1), np.uint8)
    m[10] = 255
    out = M.ema(m, 0.5)[:, 0, 0].astype(int)
    assert int(np.argmax(out)) == 10  # no lag: the peak stays on its frame
    assert np.abs(out[10 - 3] - out[10 + 3]) <= 1  # symmetric spread
    assert np.array_equal(M.ema(np.full((6, 2, 2), 200, np.uint8)), np.full((6, 2, 2), 200, np.uint8))
    f = M.smooth_matte(np.full((4, 2, 2), 0.5, np.float32), "median+ema")
    assert f.dtype == np.float32 and np.allclose(f, 0.5)
    with pytest.raises(ValueError):
        M.smooth_matte(m, "gaussian")


# ---------------------------------------------------------------- edges


def test_refine_matte_choke_spread_and_feather():
    d = _disc(64, 64, 32, 32, 16)
    area = (d > 127).sum()
    assert (M.refine_matte(d, choke=3) > 127).sum() < area < (M.refine_matte(d, choke=-3) > 127).sum()
    soft = M.refine_matte(d, feather=2.0)
    assert ((soft > 10) & (soft < 245)).sum() > 0 and soft.dtype == np.uint8
    stack = M.refine_matte(np.stack([d, d]), choke=2, feather=1.0)
    assert stack.shape == (2, 64, 64)


def test_fit_matte_resizes_frames_and_stacks():
    truth = _disc(240, 320, 170, 120, 70)
    low = M.fit_matte(truth, (40, 30))  # what a coarse model gives
    assert low.shape == (30, 40) and low.dtype == np.uint8
    up = M.fit_matte(low, (320, 240))
    assert up.shape == (240, 320) and abs((up > 127).mean() - (truth > 127).mean()) < 0.01
    assert M.fit_matte(np.stack([low, low]), (320, 240)).shape == (2, 240, 320)
    f = M.fit_matte(np.full((3, 4), 0.25, np.float32), (8, 6))
    assert f.dtype == np.float32 and np.allclose(f, 0.25)


# ---------------------------------------------------------------- compositing


def test_mix_by_matte_picks_subject_and_background():
    a = np.full((2, 3, 3), 200, np.uint8)
    b = np.full((2, 3, 3), 40, np.uint8)
    m = np.array([[255, 0, 128], [255, 0, 128]], np.uint8)
    out = M.mix_by_matte(a, b, m)
    assert out[0, 0, 0] == 200 and out[0, 1, 0] == 40 and abs(int(out[0, 2, 0]) - 120) <= 1
    stack = M.mix_by_matte(np.stack([a, a]), np.stack([b, b]), np.stack([m, m]))
    assert stack.shape == (2, 2, 3, 3)
    shared = M.mix_by_matte(np.stack([a, b]), b, m)  # one background and one matte for every frame
    assert shared[0, 0, 0, 0] == 200 and shared[1, 0, 0, 0] == 40 and shared[0, 0, 1, 0] == 40
    with pytest.raises(ValueError):
        M.mix_by_matte(a, b, np.zeros((4, 4), np.uint8))
    with pytest.raises(ValueError):
        M.mix_by_matte(np.stack([a, a]), b, np.stack([m, m, m]))  # 3 mattes for 2 frames


def test_behind_subject_puts_text_behind_the_person():
    base = np.full((4, 4, 3), 100, np.uint8)
    over = np.zeros((4, 4, 4), np.uint8)
    over[:, :2] = (0, 0, 255, 255)  # opaque red title over the left half
    m = np.zeros((4, 4), np.uint8)
    m[0] = 255  # the person covers the top row
    out = M.behind_subject(base, over, m)
    assert tuple(out[0, 0]) == (100, 100, 100)  # person in front of the text
    assert tuple(out[2, 0]) == (0, 0, 255)  # text where there is no person
    assert tuple(out[2, 3]) == (100, 100, 100)  # transparent overlay leaves the frame


def test_double_exposure_modes_and_backgrounds():
    base = np.full((2, 2, 3), 100, np.uint8)
    layer = np.full((2, 2, 3), 200, np.uint8)
    m = np.array([[255, 0], [255, 0]], np.uint8)
    rep = M.double_exposure(base, layer, m, mode="replace", bg="color", bg_color=(10, 20, 30))
    assert tuple(rep[0, 0]) == (200, 200, 200) and tuple(rep[0, 1]) == (10, 20, 30)
    dim = M.double_exposure(base, layer, m, mode="screen", bg="dim", bg_amount=0.5)
    assert tuple(dim[0, 1]) == (50, 50, 50)
    screen = 255 * (1 - (1 - 100 / 255) * (1 - 200 / 255))
    assert abs(int(dim[0, 0, 0]) - screen) <= 1
    black = np.zeros_like(base)
    assert tuple(M.double_exposure(black, layer, m, mode="screen")[0, 0]) == (200, 200, 200)
    assert tuple(M.double_exposure(base, layer, m, mode="multiply", opacity=0.0, bg="keep")[0, 0]) == (100, 100, 100)
    lay_bg = M.double_exposure(base, layer, m, bg="layer", bg_amount=0.25)
    assert tuple(lay_bg[0, 1]) == (150, 150, 150)
    luma = M.double_exposure(np.full((2, 2, 3), 255, np.uint8), layer, m, mode="luma")
    assert tuple(luma[0, 0]) == (200, 200, 200)  # a white face shows the layer at full strength
    for kw in ({"mode": "dissolve"}, {"bg": "blur"}):
        with pytest.raises(ValueError):
            M.double_exposure(base, layer, m, **kw)


# ---------------------------------------------------------------- the Swift tool (macOS only)

needs_vision = pytest.mark.skipif(sys.platform != "darwin" or not M.available(),
                                  reason="Apple Vision person matte needs macOS with swiftc")


@pytest.fixture(scope="module")
def person_free_clip(tmp_path_factory):
    out = tmp_path_factory.mktemp("matte") / "testsrc.mp4"
    subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=320x240:rate=25:duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)],
                   check=True)
    return out


@needs_vision
def test_vision_matte_on_a_synthetic_clip(person_free_clip, tmp_path):
    m = M.person_matte(person_free_clip, 0.2, 0.7, fps=30, quality="fast", cache_dir=tmp_path, smooth=None)
    # 0.5 s at 30 fps; fast's native 256x192 mask resampled to the clip's 4:3 aspect
    assert m.shape == (15, 192, 256) and m.dtype == np.uint8
    side = list(tmp_path.glob("*.json"))
    assert len(side) == 1 and '"segmented"' in side[0].read_text()
    # past the clip's end: frames stop at the last decoded frame (held for at most one source frame)
    tail = M.person_matte(person_free_clip, 0.5, 2.0, fps=30, quality="fast", cache_dir=tmp_path,
                          max_side=128, smooth=None)
    assert 15 <= len(tail) <= 17 and tail.shape[1:] == (96, 128)


@needs_vision
def test_vision_matte_reports_unreadable_input(tmp_path):
    bad = tmp_path / "not_a_video.mp4"
    bad.write_text("hello")
    with pytest.raises(M.MatteError):
        M.run_vision(bad, 0, 1, tmp_path / "o.npy")


def test_subject_mode_has_its_own_cache_and_person_keys_are_unchanged(tmp_path, monkeypatch):
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"video")
    k_person = M.cache_key(src, 0.0, 1.0, 30, "balanced", None)
    assert M.cache_key(src, 0.0, 1.0, 30, "balanced", None, "person") == k_person  # old entries stay valid
    assert M.cache_key(src, 0.0, 1.0, 30, "balanced", None, "subject") != k_person
    with pytest.raises(ValueError):
        M.run_vision(src, 0, 1, tmp_path / "o.npy", mode="saliency")
    calls = []

    def fake_run(s, start, end, out, **kw):
        calls.append(kw)
        np.save(out, np.full((3, 4, 6), 255 if kw.get("mode") == "subject" else 0, np.uint8))
        return {"frames": 3, "width": 6, "height": 4, "elapsed": 0.1}

    monkeypatch.setattr(M, "run_vision", fake_run)
    sub = M.subject_matte(src, 0.0, 0.1, cache_dir=tmp_path / "c", smooth=None)
    per = M.person_matte(src, 0.0, 0.1, cache_dir=tmp_path / "c", smooth=None)
    assert sub.min() == 255 and per.max() == 0
    assert [c["mode"] for c in calls] == ["subject", "person"]
    M.subject_matte(src, 0.0, 0.1, cache_dir=tmp_path / "c")
    assert len(calls) == 2  # cached


@needs_vision
def test_subject_matte_on_a_synthetic_clip(tmp_path):
    # a bright figure on a flat background: the subject lift finds it; an empty frame gives an all-zero mask
    clip = tmp_path / "figure.mp4"
    subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=0x202830:size=320x240:rate=25:duration=0.6", "-vf",
                    "drawbox=x=120:y=40:w=80:h=170:color=0xf0c020:t=fill", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(clip)], check=True)
    m = M.subject_matte(clip, 0.0, 0.4, fps=30, cache_dir=tmp_path, smooth=None)
    assert m.shape[0] == 12 and m.dtype == np.uint8 and m.shape[1] * 4 == m.shape[2] * 3  # source aspect
    side = list(tmp_path.glob("*.json"))
    assert len(side) == 1 and '"mode": "subject"' in side[0].read_text()

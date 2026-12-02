"""Afterimage burns: mask, complementary colour, envelope, loop carry-over, layer encode (offline)."""

import subprocess

import numpy as np
import pytest

from edit_engine.afterimage import Burnt, burn_mask, complement, intensity, layer, looped, write_layer
from edit_engine.edl import MusicPiece
from edit_engine.story import FPS, Shot
from edit_engine.treatment import before_shots, hush_music

BEATS = [0.25 + 0.5 * i for i in range(80)]  # 120 bpm
DROP = BEATS[40]


def _disc(h=96, w=54, c=(255, 150, 40), r=8, bg=20):
    img = np.full((h, w, 3), bg, np.uint8)
    yy, xx = np.mgrid[:h, :w]
    img[(yy - 30) ** 2 + (xx - 27) ** 2 <= r * r] = c
    return img


def test_mask_follows_the_bright_shape_and_caps_a_white_frame():
    m = burn_mask(_disc(), 0.5, blur=0.02)
    assert m.max() == pytest.approx(1.0) and m[30, 27] > 0.9
    assert m[85, 5] < 0.01
    white = np.full((96, 54, 3), 255, np.uint8)
    assert burn_mask(white, 0.5, max_area=0.3).mean() <= 0.3 + 1e-6
    assert burn_mask(np.zeros((96, 54, 3), np.uint8), 0.5).max() == 0


def test_ghost_is_the_complementary_colour():
    img = _disc()
    m = burn_mask(img, 0.5)
    c = complement(img, m)
    assert c[2] > c[1] > c[0]  # orange fire -> azure ghost
    white = _disc(c=(255, 255, 255))
    assert np.allclose(complement(white, burn_mask(white, 0.5), tint="#8fb4ff"), [0x8f / 255, 0xb4 / 255, 1.0])


def _burn(appear=10, clear=None, strength=0.8):
    return Burnt(5, appear, np.ones((4, 4), np.float32), np.array([0.2, 0.5, 1.0], np.float32), strength, clear)


def test_envelope_appears_at_the_cut_halves_and_swells_on_the_beat():
    b = _burn()
    t = np.arange(0, 60)
    flat = intensity(b, t, half_life=20, beat_frames=np.array([]))
    assert flat[9] == 0 and flat[10] == pytest.approx(0.4) and flat[11] == pytest.approx(0.8 * 0.5 ** (1 / 20))
    assert flat[31] == pytest.approx(flat[11] / 2)
    swell = intensity(b, t, half_life=20, beat_frames=np.array([4, 30]), flare=0.5, flare_frames=5)
    assert swell[29] == pytest.approx(flat[29])  # the beat at frame 4 came before it appeared: no swell
    assert swell[30] == pytest.approx(flat[30] * 1.5)
    cleared = intensity(_burn(clear=20), t, half_life=20, beat_frames=np.array([]), clear_half_life=2)
    assert cleared[24] == pytest.approx(flat[24] / 4)


def test_loop_carries_the_last_glow_into_the_first_frame():
    late, early = _burn(appear=95), _burn(appear=10)
    wrap = looped([late, early], duration=100, half_life=10, clear_half_life=2)  # the early one faded long ago
    assert len(wrap) == 1 and wrap[0].appear == -5
    assert intensity(wrap[0], np.array([0]), 10, np.array([]))[0] == pytest.approx(0.8 * 0.5 ** (5 / 10))


def test_layer_is_mask_times_colour_and_encodes(tmp_path):
    b = _burn()
    level = np.array([[0.0, 0.5, 1.0]])
    assert layer([b], level, 0).max() == 0
    assert tuple(layer([b], level, 2)[0, 0]) == (51, 128, 255)
    big = Burnt(5, 10, np.ones((32, 18), np.float32), b.color, 0.8)
    out = write_layer([big], np.linspace(0, 1, 7)[None, :], tmp_path / "l.mp4", FPS)
    n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_frames", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout
    assert int(n) == 7


def test_before_shots_end_on_the_drop():
    shots = [Shot(src="a.mp4", start=1.0, beats=4), Shot(src="b.mp4", start=2.0, beats=2, speed=0.5),
             Shot(src="@black", start=0.0, beats=2)]
    out, frames = before_shots(shots, BEATS, DROP)
    assert frames == [60, 30, 30] and sum(frames) == 8 * 0.5 * FPS
    assert out[1].end == pytest.approx(2.0 + 30 / FPS * 0.5) and out[0].beats is None


def test_hush_splits_the_song_and_keeps_the_drop_on_its_frame():
    from edit_engine.edl import AudioMix, EditPlan

    plan = EditPlan.model_validate_json(open("tests/fixtures/edit_plan.sample.json").read())
    plan.audio.mix = AudioMix(music=[MusicPiece(path="s.wav", src_start=10.0, src_end=20.0, at_frame=0)])
    hush_music(plan, 90, 120)
    a, b = plan.audio.mix.music
    assert (a.at_frame, a.src_end) == (0, 13.0)
    assert (b.at_frame, b.src_start, b.src_end) == (120, 14.0, 20.0)

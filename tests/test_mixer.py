"""Mixer + SFX library: sample-exact placement, ducking, music edits, slowed treatment, loudness."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from edit_engine import mixer, sfx
from edit_engine.edl import AudioMix, AudioTrack, DialoguePiece, MusicPiece, SfxCue

SR = 48000
FPS = 30
SPF = SR // FPS  # samples per frame


@pytest.fixture(autouse=True)
def _no_library(tmp_path, monkeypatch):
    """Tests use the deterministic synthetic SFX, never whatever is in assets/sfx."""
    monkeypatch.setenv("EDIT_ENGINE_ASSETS_DIR", str(tmp_path / "no-assets"))


def _tone(freq: float, dur: float, amp: float = 0.3, sr: int = SR) -> np.ndarray:
    t = np.arange(int(dur * sr)) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def _write(path: Path, mono: np.ndarray, sr: int = SR) -> Path:
    sf.write(path, np.stack([mono, mono], axis=1), sr, subtype="FLOAT")
    return path


def _amp_at(y: np.ndarray, freq: float, s: int, e: int) -> float:
    """Amplitude of a sinusoid component in y[s:e] (left channel) by projection."""
    x = y[s:e, 0].astype(np.float64)
    t = np.arange(s, e) / SR
    c, d = np.cos(2 * np.pi * freq * t), np.sin(2 * np.pi * freq * t)
    return float(2 * np.hypot(x @ c, x @ d) / len(x))


def _db(a: float) -> float:
    return 20 * np.log10(max(a, 1e-12))


def _render(mix: AudioMix, frames: int, tmp_path: Path, name: str = "out.wav") -> np.ndarray:
    out = mixer.render_mix(mix, fps=FPS, duration_frames=frames, out_wav=tmp_path / name, cache_dir=tmp_path / "cache")
    y, sr = sf.read(out, always_2d=True)
    assert sr == SR and y.shape[1] == 2
    return y


# -- SFX library -------------------------------------------------------------------------------------------

def test_every_kind_synthesises_deterministically():
    for kind in sfx.KINDS:
        a = sfx.synthesize(kind, variant=0)
        b = sfx.synthesize(kind, variant=0)
        assert a.shape[1] == 2 and len(a) > 0
        assert np.array_equal(a, b), kind
        assert abs(_db(np.max(np.abs(a))) - sfx.PEAK_DBFS) < 0.01
        assert not np.array_equal(a[:2000], sfx.synthesize(kind, variant=1)[:2000]), kind


def test_alignment_conventions():
    for kind in sfx.KINDS:
        x = sfx.synthesize(kind, duration_s=1.5 if kind in sfx.END_ALIGNED else None)
        env = np.max(np.abs(x), axis=1)
        if kind in sfx.END_ALIGNED:
            assert len(x) == int(1.5 * SR)
            last = np.flatnonzero(env > 0.05)[-1]
            assert len(x) - 1 - last < 0.002 * SR, kind  # the hit is the last sample
            quarter = len(x) // 4
            assert np.mean(x[-quarter:] ** 2) > 10 * np.mean(x[:quarter] ** 2), kind  # it builds
        elif kind not in ("glitch", "whoosh"):  # a whoosh swells by design
            assert np.flatnonzero(env > 0.1)[0] < 0.002 * SR, kind  # attack at sample 0


def test_import_sound_trims_and_fits(tmp_path):
    raw = np.concatenate([np.zeros(SR // 2), _tone(200, 0.5) * np.exp(-np.arange(SR // 2) / 4000)])
    src = _write(tmp_path / "hit.wav", raw.astype(np.float32))
    dest = sfx.import_sound(src, "impact", "hit", dest_dir=tmp_path / "lib")
    x = sf.read(dest, always_2d=True)[0]
    assert np.flatnonzero(np.max(np.abs(x), axis=1) > 0.05)[0] < 0.002 * SR
    swell = np.concatenate([_tone(300, 2.0) * np.linspace(0, 1, 2 * SR) ** 2, np.zeros(SR // 2)]).astype(np.float32)
    rev = sf.read(sfx.import_sound(_write(tmp_path / "rev.wav", swell), "reverse", "rev", dest_dir=tmp_path / "lib"),
                  always_2d=True)[0]
    assert 1.7 * SR < len(rev) <= 2.0 * SR  # -40 dB lead-in and trailing silence trimmed
    assert np.max(np.abs(rev[-480:])) > 0.5  # ends on the peak
    fitted = sfx.fit_duration(rev, "reverse", 1.0)
    assert len(fitted) == SR
    assert sfx.fit_duration(rev, "reverse", 3.0) is None  # too short -> caller synthesises


def test_sfx_path_cached(tmp_path):
    a = sfx.sfx_path("whoosh", cache_dir=tmp_path, variant=2)
    b = sfx.sfx_path("whoosh", cache_dir=tmp_path, variant=2)
    assert a == b and a.exists()
    assert sf.info(str(a)).samplerate == SR


# -- placement ---------------------------------------------------------------------------------------------

def test_click_lands_on_its_exact_sample_and_length_is_exact(tmp_path):
    frames = 90
    y = _render(AudioMix(sfx=[SfxCue(kind="click", at_frame=45)]), frames, tmp_path)
    assert len(y) == frames * SPF
    env = np.max(np.abs(y), axis=1)
    first = int(np.flatnonzero(env > 0.3 * env.max())[0])
    assert abs(first - 45 * SPF) <= 3


def test_riser_ends_on_its_frame(tmp_path):
    y = _render(AudioMix(sfx=[SfxCue(kind="riser", at_frame=60, duration_frames=45)]), 90, tmp_path)
    env = np.max(np.abs(y), axis=1)
    nz = np.flatnonzero(env > 1e-3)
    assert abs(int(nz[-1]) - 60 * SPF) <= 0.002 * SR
    assert 15 * SPF - 2 <= int(nz[0]) <= 15 * SPF + 0.06 * SR  # 45 frames of build (quiet fade-in)
    last100 = np.mean(y[60 * SPF - 4800: 60 * SPF] ** 2)
    first100 = np.mean(y[15 * SPF: 15 * SPF + 4800] ** 2)
    assert last100 > 30 * first100


def test_music_pieces_placement_and_pause(tmp_path):
    # Music: quiet 110 Hz bed with a sharp marker click at 2.000 s and 5.000 s of the source.
    bed = _tone(110, 8.0, 0.1)
    for t in (2.0, 5.0):
        bed[int(t * SR): int(t * SR) + 48] += 0.9
    path = _write(tmp_path / "music.wav", bed)
    mix = AudioMix(music=[
        MusicPiece(path=str(path), src_start=1.0, src_end=3.0, at_frame=0),  # marker at 1.0 s
        MusicPiece(path=str(path), src_start=4.5, src_end=6.0, at_frame=90),  # 1 s pause, marker at 3.5 s
    ])
    y = _render(mix, 135, tmp_path)
    env = np.max(np.abs(y), axis=1)
    peaks = np.flatnonzero(env > 0.6 * env.max())
    assert abs(int(peaks[0]) - 1.0 * SR) <= 2
    assert abs(int(peaks[peaks > 2 * SR][0]) - 3.5 * SR) <= 2
    gap = y[int(2.0 * SR) + 300: int(3.0 * SR) - 10]
    assert np.max(np.abs(gap)) < 1e-4  # intentional silence is silent
    assert _amp_at(y, 110, int(0.2 * SR), int(0.8 * SR)) > 0.02
    # Edit points are de-clicked: the first and last samples of a piece ramp from/to zero.
    assert np.max(np.abs(y[int(2.0 * SR) - 20: int(2.0 * SR)])) < np.max(np.abs(y[int(1.5 * SR): int(1.9 * SR)])) * 0.5


def test_ducking_depth_and_timing(tmp_path):
    music = _write(tmp_path / "m.wav", _tone(100, 6.0, 0.2))
    speech = _write(tmp_path / "d.wav", _tone(1000, 4.0, 0.2))
    mix = AudioMix(
        music=[MusicPiece(path=str(music), src_start=0, src_end=6.0, at_frame=0)],
        dialogue=[DialoguePiece(path=str(speech), src_start=1.0, src_end=3.0, at_frame=60, duck_db=-12)],
    )
    y, _ = mixer.mix_to_array(mix, fps=FPS, duration_frames=180, cache_dir=tmp_path / "cache")
    base = _amp_at(y, 100, int(0.5 * SR), int(1.5 * SR))
    during = _amp_at(y, 100, int(2.2 * SR), int(3.8 * SR))
    after = _amp_at(y, 100, int(4.5 * SR), int(5.5 * SR))
    assert abs(_db(during / base) + 12) < 0.5
    assert abs(_db(after / base)) < 0.3
    env = mixer._duck_envelope(180 * SPF, [(2 * SR, 4 * SR, -12.0)])
    assert env[2 * SR] == pytest.approx(10 ** (-12 / 20), rel=1e-3)  # fully down when speech starts
    assert env[2 * SR - int(0.061 * SR)] == pytest.approx(1.0, abs=1e-6)  # attack starts 60 ms before
    assert _db(env[4 * SR + int(0.15 * SR)]) == pytest.approx(-6.0, abs=0.2)  # half-way through the release
    assert env[4 * SR + int(0.301 * SR)] == pytest.approx(1.0, abs=1e-6)
    assert np.all(np.abs(np.diff(20 * np.log10(env))) < 0.01)  # smooth (< 0.01 dB per sample)



def test_dialogue_fade_in_and_out(tmp_path):
    """A crowd / commentary piece with fade frames swells in and dies away instead of switching on and off."""
    speech = _write(tmp_path / "crowd.wav", _tone(1000, 4.0, 0.2))
    mix = AudioMix(dialogue=[DialoguePiece(path=str(speech), src_start=0.5, src_end=3.5, at_frame=30, duck_db=0,
                                           fade_in_frames=15, fade_out_frames=30)])
    y, _ = mixer.mix_to_array(mix, fps=FPS, duration_frames=150, cache_dir=tmp_path / "cache")
    full = _amp_at(y, 1000, int(2.2 * SR), int(2.8 * SR))
    assert _amp_at(y, 1000, int(1.0 * SR), int(1.1 * SR)) < 0.2 * full  # first 0.1 s of a 0.5 s fade-in
    assert _amp_at(y, 1000, int(1.6 * SR), int(2.0 * SR)) == pytest.approx(full, rel=0.05)
    assert _amp_at(y, 1000, int(3.9 * SR), int(4.0 * SR)) < 0.2 * full  # last 0.1 s of a 1 s fade-out
    assert 0.3 * full < _amp_at(y, 1000, int(3.4 * SR), int(3.6 * SR)) < 0.8 * full


# -- treatment ---------------------------------------------------------------------------------------------

def test_slowed_treatment_maps_time_and_pitch(tmp_path):
    x = _tone(440, 3.0, 0.2)
    x[SR: SR + 48] += 0.9  # marker at 1.0 s
    src = _write(tmp_path / "song.wav", x)
    out = mixer.treated_path(src, "slowed", tmp_path / "cache")
    assert out == mixer.treated_path(src, "slowed", tmp_path / "cache")  # cached
    assert mixer.treated_path(src, "normal", tmp_path / "cache") == src
    y, sr = sf.read(out, always_2d=True)
    assert sr == SR
    assert len(y) >= 3.0 / mixer.SLOWED_SPEED * SR - 2
    dry = np.abs(np.diff(y[:, 0]))
    marker = int(np.argmax(dry[: int(2 * SR)]))
    assert abs(marker / SR - mixer.to_treated_time(1.0, "slowed")) < 0.003
    seg = y[int(1.5 * SR): int(2.5 * SR), 0]
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    f = np.fft.rfftfreq(len(seg), 1 / SR)[np.argmax(spec)]
    assert abs(f - 440 * mixer.SLOWED_SPEED) < 3
    assert mixer.from_treated_time(mixer.to_treated_time(7.3, "slowed"), "slowed") == pytest.approx(7.3)


# -- loudness ----------------------------------------------------------------------------------------------

def _ebur128(path: Path) -> tuple[float, float]:
    proc = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true",
                           "-f", "null", "-"], capture_output=True, text=True)
    tail = proc.stderr[proc.stderr.rfind("Summary:"):]
    i = float(tail.split("I:")[1].split("LUFS")[0])
    tp = float(tail.split("Peak:")[1].split("dBFS")[0])
    return i, tp


def test_full_mix_hits_target_loudness(tmp_path):
    rng = np.random.default_rng(0)
    beat = np.zeros(int(10 * SR), np.float32)
    for k in range(20):  # loud kick-ish hits every 0.5 s over a bed
        s = int(k * 0.5 * SR)
        beat[s: s + 4800] += np.sin(2 * np.pi * 60 * np.arange(4800) / SR) * np.exp(-np.arange(4800) / 900)
    beat += 0.05 * rng.standard_normal(len(beat)).astype(np.float32)
    music = _write(tmp_path / "beat.wav", beat * 0.5)
    speech = _write(tmp_path / "talk.wav", _tone(300, 3.0, 0.05) * (0.5 + 0.5 * np.sin(np.arange(3 * SR) / SR * 25)))
    mix = AudioMix(
        music=[MusicPiece(path=str(music), src_start=0, src_end=4.0, at_frame=0, fade_out_frames=4),
               MusicPiece(path=str(music), src_start=4.0, src_end=9.0, at_frame=150)],
        dialogue=[DialoguePiece(path=str(speech), src_start=0.2, src_end=2.6, at_frame=20)],
        sfx=[SfxCue(kind="riser", at_frame=150, duration_frames=40), SfxCue(kind="impact", at_frame=150),
             SfxCue(kind="whoosh", at_frame=100), SfxCue(kind="subDrop", at_frame=150)],
        target_lufs=-14.0,
    )
    frames = 270
    out = tmp_path / "mix.wav"
    mixer.render_mix(mix, fps=FPS, duration_frames=frames, out_wav=out, cache_dir=tmp_path / "cache")
    assert sf.info(str(out)).frames == frames * SPF
    i, tp = _ebur128(out)
    assert abs(i - (-14.0)) < 1.0
    assert tp <= -0.5
    info = json.loads((tmp_path / "mix.mix.json").read_text())
    assert info["master"]["output_lufs"] == pytest.approx(-14.0, abs=0.5)
    assert [s["kind"] for s in info["sfx"]] == ["riser", "impact", "whoosh", "subDrop"]


def test_integrated_lufs_matches_ffmpeg(tmp_path):
    x = _tone(1000, 5.0, 0.1)
    path = _write(tmp_path / "t.wav", x)
    ours = mixer.integrated_lufs(np.stack([x, x], axis=1))
    theirs, _ = _ebur128(path)
    assert abs(ours - theirs) < 0.3


def test_prep_audio_renders_mix(tmp_path):
    from edit_engine.prep import prep_audio

    class _P:  # minimal stand-in for EditPlan: prep_audio only reads these fields
        fps = FPS
        duration_frames = 60
        audio = AudioTrack(src="audio.wav", source_path="unused", start=0, end=2,
                           mix=AudioMix(sfx=[SfxCue(kind="impact", at_frame=10)]))

    out = prep_audio(_P(), tmp_path / "public", mix_cache_dir=tmp_path / "cache")
    assert out == tmp_path / "public" / "audio.wav"
    assert sf.info(str(out)).frames == 60 * SPF


def test_automation_lowpass_and_dropout():
    """A low-pass span darkens the bed (less high-frequency energy), a gain span drops it out, and outside the
    spans the bus is untouched."""
    from edit_engine.edl import MusicAutomation
    from edit_engine.mixer import SR, apply_automation

    rng = np.random.default_rng(0)
    bus = (0.1 * rng.standard_normal((SR * 3, 2))).astype(np.float32)  # white noise, 3 s
    spans = [MusicAutomation(from_frame=0, to_frame=30, lowpass_from_hz=400, lowpass_to_hz=800),
             MusicAutomation(from_frame=30, to_frame=45, gain_db=-30)]
    out = apply_automation(bus, spans, 30)
    hi = lambda x: np.abs(np.diff(x[:, 0])).mean()  # noqa: E731 - crude high-frequency measure
    assert hi(out[SR // 10: SR * 9 // 10]) < 0.2 * hi(bus[SR // 10: SR * 9 // 10])
    drop = out[int(SR * 1.05): int(SR * 1.45)]
    assert np.sqrt((drop ** 2).mean()) < 0.05 * np.sqrt((bus[: SR] ** 2).mean())
    assert np.array_equal(out[int(SR * 1.6):], bus[int(SR * 1.6):])


def test_low_shelf_boosts_bass_only():
    """The bass shelf lifts a 50 Hz tone by about its gain and leaves a 2 kHz tone alone; 0 dB is a no-op."""
    from edit_engine.mixer import low_shelf

    def gain(freq: float, db: float) -> float:
        x = mixer.stereo(_tone(freq, 1.0))
        y = low_shelf(x, db)
        core = slice(SR // 4, 3 * SR // 4)  # skip the filter's settling
        return 20 * np.log10(np.sqrt((y[core] ** 2).mean()) / np.sqrt((x[core] ** 2).mean()))

    assert 5.0 < gain(50, 6.0) < 6.5
    assert abs(gain(2000, 6.0)) < 0.3
    x = mixer.stereo(_tone(50, 0.2))
    assert low_shelf(x, 0.0) is x


def test_clean_edges_crossfade_to_the_isolated_voice(tmp_path, monkeypatch):
    """introflow.clean_handovers: the source's room recedes to the isolated voice over the piece's last frames
    (and comes in over its first): untouched in the middle, all voice at the very edges."""
    import edit_engine.voice as voice

    room = _write(tmp_path / "d.wav", _tone(1000, 4.0, 0.2) + _tone(150, 4.0, 0.2))

    def fake(path, start, duration, cache_dir, *, sr, info=None):
        if info is not None:
            info["voice"] = "isolated"
        n = int(round(duration * sr))
        return _tone(1000, n / sr + 0.01, 0.2, sr)[:n].astype(np.float32)  # the voice alone: no 150 Hz room

    monkeypatch.setattr(voice, "isolated_voice", fake)
    d = DialoguePiece(path=str(room), src_start=0.5, src_end=3.5, at_frame=0, duck_db=0.0,
                      clean_out_frames=30, clean_in_frames=9)
    y, _ = mixer.mix_to_array(AudioMix(dialogue=[d]), fps=FPS, duration_frames=90, cache_dir=tmp_path / "c")
    mid = _amp_at(y, 150, int(1.2 * SR), int(1.8 * SR))
    tail = _amp_at(y, 150, int(2.92 * SR), int(3.0 * SR))
    head = _amp_at(y, 150, 0, int(0.06 * SR))
    assert mid > 0.02 and tail < mid * 0.2 and head < mid * 0.5
    assert _amp_at(y, 1000, int(2.92 * SR), int(3.0 * SR)) > 0.5 * _amp_at(y, 1000, int(1.2 * SR), int(1.8 * SR))

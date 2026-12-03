import numpy as np
import pytest

from edit_engine.audio import AudioAnalysis, select_window


def test_tempo_matches_ground_truth(kit, music_analysis):
    assert music_analysis.tempo == pytest.approx(kit["audio_truth"]["bpm"], rel=0.005)


def test_beats_land_on_true_beats(kit, music_analysis):
    gt = np.array(kit["audio_truth"]["beats"])
    detected = np.array(music_analysis.beats)
    # Every detected beat is within 20 ms of a true beat (well under one 33 ms video frame).
    errs = np.array([np.min(np.abs(gt - b)) for b in detected])
    assert errs.max() < 0.020, errs
    # And nearly every true beat was found (allow the very first one to be missed).
    found = sum(np.min(np.abs(detected - g)) < 0.020 for g in gt)
    assert found >= len(gt) - 2


def test_beats_survive_quiet_intro_to_loud_drop(kit, music_analysis):
    """Regression: librosa's trim used to drop every beat after a sparse intro."""
    drop = kit["audio_truth"]["drop_time"]
    after = [b for b in music_analysis.beats if b > drop]
    assert len(after) >= 30


def test_no_phantom_beats_in_trailing_silence(kit, music_analysis):
    last_true = kit["audio_truth"]["beats"][-1]
    assert max(music_analysis.beats) <= last_true + 0.03


def test_onsets_and_energy(kit, music_analysis):
    assert len(music_analysis.onsets) > 50
    drop = kit["audio_truth"]["drop_time"]
    assert music_analysis.mean_energy(drop + 1, drop + 5) > music_analysis.mean_energy(1, 5)


def test_window_is_beat_aligned_and_in_range(music_analysis):
    w = select_window(music_analysis, target=18, min_len=15, max_len=20)
    assert 15 <= w.duration <= 20
    beats = np.array(music_analysis.beats)
    assert np.min(np.abs(beats - w.start)) < 1e-6
    assert np.min(np.abs(beats - w.end)) < 1e-6


def test_window_prefers_the_loud_section(kit, music_analysis):
    """The excerpt leads into the drop (a short lead-in as the hook) and is otherwise the loud part."""
    w = select_window(music_analysis, target=18, min_len=15, max_len=20)
    drop = kit["audio_truth"]["drop_time"]
    assert 0.0 <= drop - w.start <= 7.0
    assert music_analysis.mean_energy(w.start, w.end) > music_analysis.mean_energy(0, drop)


def test_window_short_track_uses_everything():
    a = AudioAnalysis(
        path="x", duration=10.0, tempo=120, beats=[0.5 * i for i in range(20)], beat_strength=[1] * 20,
        downbeats=[], onsets=[], onset_strength=[], energy_times=[0, 10], energy=[1, 1],
    )
    w = select_window(a, target=18, min_len=15, max_len=20)
    assert w.start == 0.0 and w.end == 10.0


@pytest.fixture(scope="module")
def tempo_cases(tmp_path_factory):
    import soundfile as sf

    from edit_engine.synth import make_audio

    d = tmp_path_factory.mktemp("tempo")
    ramp = make_audio(d / "ramp.wav", bpm=90, bpm_end=145, bars=16, intro_bars=2)
    a = make_audio(d / "a.wav", bpm=100, bars=8, intro_bars=0)
    b = make_audio(d / "b.wav", bpm=140, bars=8, intro_bars=0, first_beat=0.0)
    y1, sr = sf.read(d / "a.wav")
    y2, _ = sf.read(d / "b.wav")
    cut = int((a.beats[-1] + 0.6) * sr)
    sf.write(d / "jump.wav", np.concatenate([y1[:cut], y2]), sr)
    return {"ramp": (d / "ramp.wav", ramp.beats), "jump": (d / "jump.wav", a.beats + [cut / sr + t for t in b.beats])}


@pytest.mark.parametrize("case,min_recall", [("ramp", 0.9), ("jump", 0.95)])
def test_tracks_changing_tempo(tempo_cases, case, min_recall):
    from edit_engine.audio import analyze_audio

    path, truth = tempo_cases[case]
    a = analyze_audio(path)
    gt, det = np.array(truth), np.array(a.beats)
    assert a.tempo_varies
    recall = np.mean([np.min(np.abs(det - g)) < 0.03 for g in gt])
    false = sum(np.min(np.abs(gt - x)) >= 0.03 for x in det)
    assert recall >= min_recall and false <= 2


def test_steady_track_is_flagged_steady(music_analysis):
    assert not music_analysis.tempo_varies and music_analysis.tempo_spread < 0.03


def _pulses(sr: int, seconds: float, hits: list[tuple[float, float]]) -> np.ndarray:
    """An onset envelope at the analysis hop with a decaying spike per (time, strength)."""
    from edit_engine.audio import HOP

    env = np.zeros(int(seconds * sr / HOP))
    for t, a in hits:
        i = int(round(t * sr / HOP))
        if i < len(env):
            env[i : i + 4] += a * np.array([1.0, 0.5, 0.25, 0.1])[: len(env) - i]
    return env


def test_ternary_tempo_error_is_corrected_from_the_high_band():
    """Real case: a 140 BPM club track whose kick falls on every dotted quarter measured 93.3 BPM. The high
    band (claps on 2 and 4, off-beat hats) has a clear binary metre at 140, so 93.3 is corrected."""
    from edit_engine.audio import ANALYSIS_SR, _fix_ternary

    sr, beat, secs = ANALYSIS_SR, 60 / 140, 60.0
    hits = []
    for k in range(int(secs / beat)):
        t = k * beat
        hits.append((t + beat / 2, 0.3))  # soft off-beat hats
        if k % 2:
            hits.append((t, 1.0))  # clap on 2 and 4
        if (2 * k) % 3 == 0:  # some kick bleed on the dotted grid
            hits.append((t, 0.2))
    hi = _pulses(sr, secs, hits)
    assert abs(_fix_ternary(93.33, hi, sr) - 140.0) < 0.5
    assert abs(_fix_ternary(140.0, hi, sr) - 140.0) < 1e-6  # a correct tempo is left alone

    four = _pulses(sr, secs, [(k * 60 / 128, 1.0) for k in range(int(secs * 128 / 60))])
    for t in (128.0, 82.0):
        assert _fix_ternary(t, four if t == 128.0 else _pulses(sr, secs, [(k * 60 / 82, 1.0) for k in range(82)]), sr) == t


def test_fast_steady_track_gets_a_half_time_grid(tmp_path):
    """A steady 160 BPM track is cut in half-time (80): every grid beat sits on a real beat, one in two."""
    from edit_engine.audio import analyze_audio
    from edit_engine.synth import make_audio

    truth = make_audio(tmp_path / "fast.wav", bpm=160, bars=12, intro_bars=0)
    a = analyze_audio(tmp_path / "fast.wav")
    assert not a.tempo_varies and abs(a.tempo - 80) < 1.0
    gt = np.array(truth.beats)
    on_beat = [np.min(np.abs(gt - b)) < 0.03 for b in a.beats]
    assert np.mean(on_beat) > 0.95
    assert abs(np.median(np.diff(a.beats)) - 2 * 60 / 160) < 0.02


def test_time_scaled_analysis_stretches_every_time(music_analysis):
    from edit_engine.audio import time_scaled

    f = 1 / 0.85
    b = time_scaled(music_analysis, f, "slowed.flac")
    assert b.path == "slowed.flac" and abs(b.tempo - music_analysis.tempo * 0.85) < 1e-9
    assert np.allclose(b.beats, np.array(music_analysis.beats) * f, atol=1e-3)
    assert np.allclose(b.downbeats, np.array(music_analysis.downbeats) * f, atol=1e-3)
    assert [s.label for s in b.music.sections] == [s.label for s in music_analysis.music.sections]
    assert np.allclose(b.music.drops, np.array(music_analysis.music.drops) * f, atol=1e-3)
    assert abs(b.energy_at(10 * f) - music_analysis.energy_at(10)) < 1e-3


def test_time_scaled_restores_the_full_grid_when_slowed_below_half_time(music_analysis):
    """A half-time grid chosen for a fast original (> HALF_TIME_ABOVE) is wrong once slowed below it:
    bad_love read 147.7 -> half-time 73.8 -> slowed 62.8 BPM, while its slowed pulse is 125.5."""
    import dataclasses

    from edit_engine.audio import HALF_TIME_ABOVE, time_scaled

    a = dataclasses.replace(music_analysis, tempo=80.0, half_time=True)  # 160 BPM original, cut at 80
    b = time_scaled(a, 1 / 0.85, "slowed.flac")
    n = len(a.beats)
    assert abs(b.tempo - 160 * 0.85) < 1e-6 and b.tempo <= HALF_TIME_ABOVE and not b.half_time
    assert len(b.beats) == 2 * n - 1 and len(b.beat_strength) == len(b.beats)
    assert np.allclose(b.beats[::2], np.array(a.beats) / 0.85, atol=1e-3)
    mids = (np.array(a.beats[:-1]) + np.array(a.beats[1:])) / 2 / 0.85
    assert np.allclose(b.beats[1::2], mids, atol=1e-3)
    phase = b.music.beat_in_bar
    assert len(phase) == len(b.beats) and set(b.downbeats) <= set(b.beats)
    assert b.downbeats == [x for x, p in zip(b.beats, phase, strict=False) if p == 0]
    # still above the threshold after slowing: the half-time grid stays
    c = time_scaled(dataclasses.replace(music_analysis, tempo=95.0, half_time=True), 1 / 0.85, "s.flac")
    assert c.half_time and len(c.beats) == n


def test_syncopated_steady_hits_keep_the_steady_grid():
    """Syncopation (strong off-beat stabs) widens the local-tempo spread but is no tempo change: the
    variable grid must not win unless the steady one loses the strong hits in many windows."""
    from edit_engine.audio import ANALYSIS_SR, HOP, steady_grid_fails

    sr, beat, secs = ANALYSIS_SR, 60 / 101, 72.0
    hits = []
    for k in range(int(secs / beat)):
        hits.append((k * beat, 1.0))
        if k % 4 == 1:
            hits.append((k * beat + 0.75 * beat, 0.9))  # an off-beat stab every bar
    env = _pulses(sr, secs, hits)
    steady = np.array([int(round(k * beat * sr / HOP)) for k in range(int(secs / beat))])
    wander = steady + np.round(np.sin(np.arange(len(steady)) / 3.0) * 4).astype(int)  # a drifting grid
    assert not steady_grid_fails(env, sr, steady, wander)
    assert steady_grid_fails(env, sr, wander, steady)


def test_beats_at_tempo_fixes_a_ternary_misread(tmp_path):
    """Immigrant Song: a galloping riff accented on every third beat read as 75 BPM (3:2) with jittery beats.
    beats_at_tempo re-tracks it at the real 112.5 and lands on the true beats."""
    import soundfile as sf

    from edit_engine.audio import beats_at_tempo

    sr, beat, secs = 22050, 60 / 112.5, 30.0
    y = np.zeros(int(secs * sr), dtype=np.float32)
    click = np.exp(-np.arange(int(0.05 * sr)) / (0.008 * sr)).astype(np.float32)
    rng = np.random.default_rng(0)
    truth = [0.5 + k * beat for k in range(int((secs - 1) / beat))]
    for k, t in enumerate(truth):
        i = int(t * sr)
        amp = 1.0 if k % 3 == 0 else 0.35  # the gallop's accent every third beat pulls the tracker to 75
        y[i : i + len(click)] += amp * click * rng.uniform(0.5, 1.0, len(click)).astype(np.float32)
    path = tmp_path / "gallop.wav"
    sf.write(path, y, sr)
    beats = np.array(beats_at_tempo(path, 112.5))
    assert abs(np.median(np.diff(beats)) - beat) < 0.01
    inner = [t for t in truth if beats[0] <= t <= beats[-1]]
    assert all(np.abs(beats - t).min() < 0.03 for t in inner)


def test_story_song_takes_a_bpm_override():
    from edit_engine.story import Song

    assert Song(path="music/x.flac").bpm is None
    assert Song(path="music/x.flac", drop=0.3, bpm=112.5).bpm == 112.5


def test_anchor_beats_takes_its_phase_from_the_drop():
    from edit_engine.audio import anchor_beats

    grid = [10.96, 11.575, 12.21, 12.84]  # tracker at 94 BPM, a little late; the hit is at 11.52
    out = anchor_beats(grid, 11.52)
    assert out[1] == 11.52 and abs((out[2] - out[1]) - (grid[2] - grid[1])) < 1e-9
    half = anchor_beats([11.30, 11.94, 12.56], 11.62)  # half a beat off: the beat nearest the drop moves onto it
    assert 11.62 in half and anchor_beats([], 3.0) == []


def test_strict_beats_is_a_fixed_grid_through_the_drop():
    from edit_engine.audio import strict_beats
    from edit_engine.story import Song

    g = strict_beats(16.005, 117.04, 60.0)  # Arcane (slowed): the kick on the drop, a steady 117.04 BPM
    bt = 60 / 117.04
    assert 16.005 in g and 0 <= g[0] < bt and g[-1] <= 60.0 < g[-1] + bt
    k = g.index(16.005)
    assert abs(g[k + 32] - (16.005 + 32 * bt)) < 1e-3  # no drift through a fill: beat 32 is exactly 32 beats on
    assert max(abs((b - a) - bt) for a, b in zip(g, g[1:])) < 2e-4
    assert Song(path="music/x.flac").grid == "tracked"
    assert Song(path="music/x.flac", drop=16.005, bpm=117.04, grid="strict").grid == "strict"

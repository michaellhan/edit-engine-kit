"""Music analysis: tempo, beats, onsets, bar phase, energy, and edit-window selection.

All timing decisions downstream are made from these measurements — never guessed by an LLM.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import librosa
import numpy as np

from .structure import MusicStructure, analyze_structure

log = logging.getLogger(__name__)

ANALYSIS_SR = 22050
HOP = 256  # ~11.6 ms resolution at 22.05 kHz


@dataclass
class AudioAnalysis:
    path: str
    duration: float
    tempo: float
    beats: list[float]
    beat_strength: list[float]  # onset strength at each beat, normalized 0..1
    downbeats: list[float]
    onsets: list[float]
    onset_strength: list[float]  # normalized 0..1
    energy_times: list[float] = field(repr=False)
    energy: list[float] = field(repr=False)  # RMS normalized to 0..1 over the whole track
    tempo_spread: float = 0.0  # (p90 - p10) / median of the local tempo curve; ~0 for steady music
    tempo_varies: bool = False
    structure: dict = field(default_factory=dict, repr=False)  # MusicStructure.to_dict()
    half_time: bool = False  # the grid is the half-time one (tempo above HALF_TIME_ABOVE was halved)

    @property
    def music(self) -> MusicStructure:
        return MusicStructure.from_dict(self.structure) if self.structure else MusicStructure()

    def energy_at(self, t: float) -> float:
        return float(np.interp(t, self.energy_times, self.energy))

    def mean_energy(self, start: float, end: float) -> float:
        times = np.asarray(self.energy_times)
        mask = (times >= start) & (times < end)
        if not mask.any():
            return self.energy_at((start + end) / 2)
        return float(np.mean(np.asarray(self.energy)[mask]))

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def _refine_to_peaks(frames: np.ndarray, env: np.ndarray, radius: int) -> np.ndarray:
    """Snap each frame index to the strongest onset-envelope peak within +/- radius frames."""
    out = frames.copy()
    for i, f in enumerate(frames):
        lo, hi = max(0, f - radius), min(len(env), f + radius + 1)
        out[i] = lo + int(np.argmax(env[lo:hi]))
    return out


def _attack_times(y: np.ndarray, sr: int, times: np.ndarray, before: float = 0.045, after: float = 0.015):
    """Refine approximate onset times to the steepest rise of a fine (~1.5 ms) energy envelope.

    Spectral-flux envelopes peak a few tens of ms after the true attack (analysis-window smear). For
    frame-accurate cuts we want the attack itself.
    """
    hop, win = 32, 256
    pad = np.pad(y.astype(np.float64) ** 2, (win // 2, win // 2))
    csum = np.concatenate([[0.0], np.cumsum(pad)])
    idx = np.arange(0, len(y), hop)
    energy = np.log1p(1e4 * (csum[idx + win] - csum[idx]) / win)
    rise = np.diff(energy, prepend=energy[0])
    out = np.empty_like(times)
    for i, t in enumerate(times):
        lo = max(0, int((t - before) * sr / hop))
        hi = min(len(rise), int((t + after) * sr / hop) + 1)
        out[i] = (lo + int(np.argmax(rise[lo:hi]))) * hop / sr if hi > lo else t
    return out


def _refine_tempo(env: np.ndarray, sr: int, tempo: float) -> float:
    """Sub-bin tempo estimate from envelope autocorrelation at multi-beat lags.

    librosa's tempogram quantizes tempo (e.g. 128 BPM reads as 129.2). A 1 BPM error drifts the beat grid by
    ~0.2 s over 50 beats, enough to flip the tracker onto the off-beat. Measuring the period at 1, 2, 4 and
    8 beats with parabolic peak interpolation gives sub-0.1 BPM precision on steady music.
    """
    fps = sr / HOP
    e = env - env.mean()
    n = len(e)
    acf = np.correlate(e, e, mode="full")[n - 1 :]
    period = 60.0 / tempo * fps
    best = period
    for k in (1, 2, 4, 8):
        center = k * best
        lo, hi = int(center * 0.97), int(np.ceil(center * 1.03)) + 1
        if hi + 1 >= n // 2:
            break
        i = lo + int(np.argmax(acf[lo:hi]))
        if i <= 0 or i + 1 >= len(acf):
            break
        a, b, c = acf[i - 1], acf[i], acf[i + 1]
        denom = a - 2 * b + c
        frac = 0.5 * (a - c) / denom if denom != 0 else 0.0
        best = (i + frac) / k
    return 60.0 * fps / best


def _metric_score(env: np.ndarray, sr: int, bpm: float) -> float:
    """How well `bpm` explains `env` as a binary metre: mean normalized autocorrelation at 1, 2, 4 and 8
    beats (beat, half bar, bar, two bars)."""
    e = env - env.mean()
    n = len(e)
    acf = np.correlate(e, e, mode="full")[n - 1 :]
    acf = acf / (acf[0] or 1.0)
    period = 60.0 / bpm * sr / HOP
    out = []
    for k in (1, 2, 4, 8):
        c = k * period
        lo, hi = int(c * 0.98), int(np.ceil(c * 1.02)) + 1
        if hi >= n:
            break
        out.append(float(acf[lo:hi].max()))
    return float(np.mean(out)) if out else 0.0


TERNARY_MARGIN = 1.15


def _fix_ternary(tempo: float, hi_env: np.ndarray, sr: int) -> float:
    """Correct a 3:2 tempo error. A kick on every dotted quarter (a common syncopated club pattern) makes
    the kick-weighted envelope pulse at 2/3 of the tempo: a real 140 BPM track measured 93.3. Hats and
    snares keep the true beat, so the high band's binary-metre fit decides between T, 1.5T and T/1.5;
    an alternative must fit clearly better (TERNARY_MARGIN) to win. On the other real tracks and the
    synthetic ones the alternatives score near zero."""
    base = _metric_score(hi_env, sr, tempo)
    best, best_score = tempo, base * TERNARY_MARGIN
    for alt in (tempo * 1.5, tempo / 1.5):
        if 60.0 <= alt <= 200.0:
            sc = _metric_score(hi_env, sr, alt)
            if sc > best_score:
                best, best_score = alt, sc
    if best != tempo:
        log.info("tempo %.1f -> %.1f (3:2 correction from the high band)", tempo, best)
    return best


TEMPO_VARIATION_THRESHOLD = 0.06
STEADY_TIGHTNESS = 400  # beats stick to the grid through intros without a clear kick (librosa default 100)
# A variable-tempo grid is used only where a steady one demonstrably fails: in VARIABLE_MIN_SHARE of the
# 12 s windows the variable grid catches > VARIABLE_GAP more of the strong hits. Calibrated on 27 real edit
# songs (max share 0.15: steady hip-hop, trap, pop, phonk, scores) vs the synthetic ramp/jump (0.33). The
# spread test alone flagged 70% of the real songs "varying", and the varying tracker then wandered
# between 97 and 141 BPM on a steady 101 BPM "Not Like Us" (user: cuts not on the beat).
VARIABLE_WINDOW_S = 12.0
VARIABLE_GAP = 0.2
VARIABLE_MIN_SHARE = 0.25
# Edit grid octave: steady tempos above this are cut in half-time (trap/phonk at 152 is felt, and cut, at 76;
# a 1-beat cut at 152 is a 0.39 s strobe). Matches the reference playbooks ("142-172 BPM felt in half-time").
HALF_TIME_ABOVE = 145.0


def _strong_hit_recall(env: np.ndarray, sr: int, frames: np.ndarray, tol: int = 3) -> np.ndarray:
    """Per VARIABLE_WINDOW_S window: share of the strong onsets (top 10% of the envelope, local peaks) that
    fall within `tol` hops of a beat. Windows with fewer than 6 strong onsets are skipped (NaN)."""
    from scipy.signal import find_peaks

    pk, _ = find_peaks(env, height=float(np.percentile(env, 90)), distance=6)
    n = max(1, int(VARIABLE_WINDOW_S * sr / HOP))
    frames = np.asarray(frames)
    out = []
    for s0 in range(0, len(env), n):
        sp = pk[(pk >= s0) & (pk < s0 + n)]
        if len(sp) < 6 or not len(frames):
            out.append(np.nan)
            continue
        out.append(float(np.mean(np.min(np.abs(sp[:, None] - frames[None, :]), axis=1) <= tol)))
    return np.array(out)


def steady_grid_fails(env: np.ndarray, sr: int, steady: np.ndarray, variable: np.ndarray) -> bool:
    """True when the variable grid explains clearly more strong hits than the steady one in enough windows."""
    rs, rv = _strong_hit_recall(env, sr, steady), _strong_hit_recall(env, sr, variable)
    ok = ~(np.isnan(rs) | np.isnan(rv))
    if ok.sum() < 2:
        return False
    return float(np.mean((rv[ok] - rs[ok]) > VARIABLE_GAP)) >= VARIABLE_MIN_SHARE


def _tempo_curve(env: np.ndarray, sr: int, global_tempo: float) -> np.ndarray:
    """Per-frame local tempo (4 s autocorrelation windows), octave-folded toward the global tempo and
    median-smoothed over ~3 s."""
    from scipy.signal import medfilt

    tc = librosa.feature.tempo(
        onset_envelope=env, sr=sr, hop_length=HOP, aggregate=None, ac_size=4.0, start_bpm=global_tempo
    ).astype(float)
    tc = np.where(tc > global_tempo * 1.45, tc / 2, tc)
    tc = np.where(tc < global_tempo / 1.45, tc * 2, tc)
    k = int(3.0 * sr / HOP) | 1
    return medfilt(tc, k) if len(tc) > k else tc


def _regularize_weak_beats(times: np.ndarray, strength: np.ndarray, tol: float = 0.02) -> np.ndarray:
    """Steady-tempo tracks only: beats with weak local evidence (breakdowns without kicks, where the attack
    search latches onto pads or hats) are moved onto the grid implied by their strong neighbours."""
    if len(times) < 9:
        return times
    out = times.copy()
    period = float(np.median(np.diff(times)))
    med = float(np.median(strength))
    strong = strength >= 0.6 * med
    for i in range(len(times)):
        if strong[i]:
            continue
        preds = [times[j] + (i - j) * period for j in range(max(0, i - 6), min(len(times), i + 7))
                 if j != i and strong[j]]
        if len(preds) >= 2:
            pred = float(np.median(preds))
            if abs(pred - times[i]) > tol:
                out[i] = pred
    return out


def analyze_audio(path: Path | str) -> AudioAnalysis:
    path = Path(path)
    y, sr = librosa.load(path, sr=ANALYSIS_SR, mono=True)
    duration = len(y) / sr

    # Broadband transients (snares, hats, stabs) — good for "impact" onsets.
    oenv = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, aggregate=np.median)
    # Low band (kick / bass): in short-form edit music the pulse almost always lives here, and a
    # median-aggregated envelope alone happily locks onto off-beat stabs.
    mel = librosa.feature.melspectrogram(y=y, sr=sr, hop_length=HOP, n_mels=64, fmax=8000)
    # Bands below ~230 Hz: kick drums; excludes most bass-stab harmonics, which tend to sit off-beat.
    low_env = librosa.onset.onset_strength(S=librosa.power_to_db(mel[:6]), sr=sr, hop_length=HOP)
    mean_env = librosa.onset.onset_strength(S=librosa.power_to_db(mel), sr=sr, hop_length=HOP)

    def _norm(e: np.ndarray) -> np.ndarray:
        return e / (float(np.percentile(e, 99)) or 1.0)

    beat_env = _norm(low_env) + 0.35 * _norm(mean_env)
    hi_env = librosa.onset.onset_strength(S=librosa.power_to_db(mel[36:]), sr=sr, hop_length=HOP)
    coarse = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=beat_env, sr=sr, hop_length=HOP))[0])
    coarse = _fix_ternary(coarse, hi_env, sr)
    curve = _tempo_curve(beat_env, sr, coarse)
    # Judge tempo stability only where the pulse is clear: breakdowns and beatless passages give noisy local
    # tempo estimates that would otherwise make a steady 6-minute EDM track look "rubato".
    tg = librosa.feature.tempogram(onset_envelope=beat_env, sr=sr, hop_length=HOP, win_length=384)
    clarity = tg[1:].max(axis=0) / (tg[0] + 1e-9)
    clarity = clarity[: len(curve)]
    strong = clarity > float(np.percentile(clarity, 40))
    c = curve[: len(clarity)][strong] if strong.sum() > 20 else curve
    spread = float((np.percentile(c, 90) - np.percentile(c, 10)) / (np.median(c) or 1.0))
    varies = spread > TEMPO_VARIATION_THRESHOLD
    # trim=False: librosa's trim compares against a global RMS, so a sparse intro (lone kick = huge flux)
    # makes it discard every beat of a busier drop. We trim only beats in near-silence ourselves.
    tempo = float(_refine_tempo(beat_env, sr, coarse))
    _, beat_frames = librosa.beat.beat_track(
        onset_envelope=beat_env, sr=sr, hop_length=HOP, bpm=tempo, units="frames", trim=False, tightness=STEADY_TIGHTNESS
    )
    if varies:
        # Live recordings, DJ transitions, rubato: follow a time-varying tempo instead of one global BPM --
        # but only where the steady grid really loses the pulse (most "varying" spreads are syncopation).
        _, var_frames = librosa.beat.beat_track(
            onset_envelope=beat_env, sr=sr, hop_length=HOP, bpm=curve, units="frames", trim=False
        )
        if steady_grid_fails(beat_env, sr, np.asarray(beat_frames), np.asarray(var_frames)):
            tempo, beat_frames = float(np.median(c)), var_frames
        else:
            log.info("tempo spread %.2f but the steady %.1f BPM grid holds; steady", spread, tempo)
            varies = False
    half = not varies and tempo > HALF_TIME_ABOVE
    if half:
        log.info("tempo %.1f -> %.1f (half-time edit grid)", tempo, tempo / 2)
        tempo /= 2
        _, beat_frames = librosa.beat.beat_track(
            onset_envelope=beat_env, sr=sr, hop_length=HOP, bpm=tempo, units="frames", trim=False, tightness=STEADY_TIGHTNESS
        )
    beat_frames = np.unique(_refine_to_peaks(np.asarray(beat_frames, dtype=int), beat_env, radius=2))
    if len(beat_frames):
        strength = beat_env[beat_frames]
        keep = np.flatnonzero(strength >= 0.2 * float(np.median(strength)))
        beat_frames = beat_frames[keep[0] : keep[-1] + 1] if len(keep) else beat_frames
    beat_times = _attack_times(y, sr, librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP))
    if not varies and len(beat_frames):
        beat_times = _regularize_weak_beats(beat_times, low_env[beat_frames])

    onset_frames = librosa.onset.onset_detect(onset_envelope=oenv, sr=sr, hop_length=HOP, units="frames")
    onset_times = _attack_times(y, sr, librosa.frames_to_time(onset_frames, sr=sr, hop_length=HOP))
    omax = float(oenv.max()) or 1.0
    bmax = float(beat_env.max()) or 1.0

    # Bar phase, phrases, sections, drops, builds, per-beat energy/subdivision (see structure.py).
    structure = analyze_structure(y, sr, HOP, beat_times, low_env, oenv, hi_env)
    downbeats = [float(t) for t, p in zip(beat_times, structure.beat_in_bar, strict=False) if p == 0]

    rms = librosa.feature.rms(y=y, hop_length=HOP * 2)[0]
    rms_t = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=HOP * 2)
    # Smooth over ~0.5 s so "energy" means section loudness, not individual hits.
    k = max(1, int(0.5 * sr / (HOP * 2)))
    rms_s = np.convolve(rms, np.ones(k) / k, mode="same")
    rms_n = rms_s / (float(rms_s.max()) or 1.0)

    return AudioAnalysis(
        path=str(path),
        duration=float(duration),
        tempo=tempo,
        beats=beat_times.round(4).tolist(),
        beat_strength=(beat_env[beat_frames] / bmax).round(4).tolist(),
        downbeats=[round(float(d), 4) for d in downbeats],
        onsets=onset_times.round(4).tolist(),
        onset_strength=(oenv[onset_frames] / omax).round(4).tolist(),
        energy_times=rms_t.round(4).tolist(),
        energy=rms_n.round(4).tolist(),
        tempo_spread=round(spread, 4),
        tempo_varies=varies,
        structure=structure.to_dict(),
        half_time=half,
    )


def time_scaled(a: AudioAnalysis, factor: float, path: str, duration: float | None = None) -> AudioAnalysis:
    """The analysis of a pure time-scaled copy of the track (resampled: every time x factor, tempo / factor).

    The slowed treatment is a resample, so its beats are exactly the original's stretched. Re-detecting them
    on the reverb-smeared copy disagreed with the original in 9 of 27 songs (wrong octave or a 3:2 slip:
    slowed "Not Like Us" read 172 BPM against 103), so the slowed grid is derived instead."""
    from .structure import MusicStructure

    def ts(xs):
        return [round(float(x) * factor, 4) for x in xs]

    mus = a.music
    beats, strength = ts(a.beats), list(a.beat_strength)
    energy, sub, phase = list(mus.beat_energy), list(mus.beat_subdivision), list(mus.beat_in_bar)
    tempo, half = a.tempo / factor, a.half_time
    if half and tempo * 2 <= HALF_TIME_ABOVE and len(beats) > 1:
        # The half-time octave was chosen for the original's tempo; stretched below the threshold, the felt
        # pulse is the full one again (bad_love 147.7 -> slowed 125.5, not 62.8). Each half-time beat is two
        # real beats: the midpoints come back, and a half-time bar (8 real beats) becomes two bars.
        def dbl(xs, mid):
            out = []
            for i, x in enumerate(xs):
                out.append(x)
                if i + 1 < len(xs):
                    out.append(mid(x, xs[i + 1]))
            return out

        n = len(beats)
        beats = dbl(beats, lambda x, y: round((x + y) / 2, 4))
        strength = dbl(strength[:n], lambda x, y: round(min(x, y) * 0.5, 4))
        energy = dbl(energy[:n], lambda x, y: (x + y) / 2) if len(energy) >= n else energy
        sub = [max(1, v // 2) for v in dbl(sub[:n], lambda x, y: x)] if len(sub) >= n else sub
        phase = [q for i, p in enumerate(phase[:n]) for q in ((2 * p) % 4, (2 * p + 1) % 4)][: len(beats)] \
            if len(phase) >= n else phase
        tempo, half = tempo * 2, False
    downbeats = [b for b, p in zip(beats, phase, strict=False) if p == 0] if not half and a.half_time \
        else ts(a.downbeats)
    st = MusicStructure(
        beat_energy=energy, beat_subdivision=sub,
        beat_in_bar=phase, downbeat_confidence=mus.downbeat_confidence, phrases=ts(mus.phrases),
        sections=[type(s)(**{**s.to_dict(), "start": round(s.start * factor, 4), "end": round(s.end * factor, 4)})
                  for s in mus.sections],
        drops=ts(mus.drops), builds=[(round(b0 * factor, 4), round(b1 * factor, 4)) for b0, b1 in mus.builds])
    return AudioAnalysis(
        path=str(path), duration=float(duration if duration is not None else a.duration * factor),
        tempo=tempo, beats=beats, beat_strength=strength, downbeats=downbeats,
        onsets=ts(a.onsets), onset_strength=list(a.onset_strength), energy_times=ts(a.energy_times),
        energy=list(a.energy), tempo_spread=a.tempo_spread, tempo_varies=a.tempo_varies, structure=st.to_dict(),
        half_time=half)


@dataclass(frozen=True)
class Window:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def _drop_bonus(pos: float, length: float) -> float:
    """Reward for a drop `pos` seconds into a window: best when a short lead-in (the end of the build) gives
    way to the drop within the first few seconds, still good up to mid-window, small when the edit opens
    right on the drop."""
    if pos < 0 or pos > length - 2.0:
        return 0.0
    if pos < 1.0:
        return 0.2
    if pos <= 7.0:
        return 0.35
    return max(0.08, 0.35 - 0.27 * (pos - 7.0) / max(1.0, 0.55 * length - 7.0))


def select_window(
    a: AudioAnalysis,
    target: float = 18.0,
    min_len: float = 15.0,
    max_len: float = 20.0,
    forced_start: float | None = None,
    avoid: list[Window] | None = None,
    max_overlap: float = 0.5,
) -> Window:
    """Pick the excerpt of the track the edit is cut to.

    Starts on a bar line (phrase starts preferred) and ends on a beat (phrase/section ends preferred), with
    length in [min_len, max_len]. Scored by mean energy, a drop landing early in the window (hook -> drop),
    phrase alignment, and closeness to `target`. `avoid` (other variants' windows): candidates overlapping
    any of them by more than `max_overlap` of the shorter window are skipped, unless nothing else fits.
    """
    beats = a.beats
    if a.duration <= min_len or len(beats) < 4:
        start = beats[0] if beats and beats[0] < 1.0 else 0.0
        return Window(start, a.duration)

    m = a.music
    bars = {round(d, 3) for d in a.downbeats}
    phrases = {round(p, 3) for p in m.phrases}
    sec_bounds = {round(s.start, 3) for s in m.sections} | {round(s.end, 3) for s in m.sections}
    use_bars = len(a.downbeats) >= 4 and m.downbeat_confidence >= 0.2
    if forced_start is not None:
        candidates = [b for b in beats if abs(b - forced_start) < 0.6] or beats[:1]
    else:
        candidates = [b for b in beats if round(b, 3) in bars] if use_bars else list(beats)
        candidates = candidates or list(beats)

    def overlaps(s: float, e: float) -> bool:
        return any(min(e, w.end) - max(s, w.start) > max_overlap * min(e - s, w.duration) for w in avoid or [])

    best: tuple[float, Window] | None = None
    fallback: tuple[float, Window] | None = None
    for s in candidates:
        for e in beats:
            length = e - s
            if length < min_len or length > max_len:
                continue
            score = 0.6 * a.mean_energy(s, e) - 0.15 * abs(length - target) / target
            score += max((_drop_bonus(d - s, length) for d in m.drops), default=0.0)
            rs, re = round(s, 3), round(e, 3)
            if rs in phrases or rs in sec_bounds:
                score += 0.06
            elif rs in bars:
                score += 0.03
            if re in phrases or re in sec_bounds:
                score += 0.05
            elif re in bars:
                score += 0.02
            if overlaps(s, e):
                if fallback is None or score > fallback[0]:
                    fallback = (score, Window(s, e))
                continue
            if best is None or score > best[0]:
                best = (score, Window(s, e))
    best = best or fallback
    if best is None:
        # Track shorter than min_len after the first beat: use everything from the first beat.
        return Window(beats[0], min(a.duration, beats[0] + max_len))
    return best[1]


def beats_at_tempo(path: Path | str, bpm: float) -> list[float]:
    """Beats re-tracked at a known tempo, for a song the tracker misreads (story `song.bpm`). Immigrant Song's
    galloping riff read as 75 BPM, a 3:2 error with beats 0.68-0.93 s apart; it is really 112.5, and a montage cut
    on the 75 grid lands between beats. The tracker starts at `bpm` and holds it tightly, so the beats follow the
    playing (a band drifts a little) without falling back to the wrong metre."""
    path = Path(path)
    tmp = None
    if path.suffix.lower() not in {".wav", ".flac", ".ogg", ".mp3"}:  # libsndfile can't read m4a/aac/opus
        import subprocess
        import tempfile

        tmp = Path(tempfile.mkstemp(suffix=".wav")[1])
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", str(ANALYSIS_SR),
                        str(tmp)], check=True)
    try:
        y, sr = librosa.load(tmp or path, sr=ANALYSIS_SR, mono=True)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
    oenv = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP)
    _, frames = librosa.beat.beat_track(onset_envelope=oenv, sr=sr, hop_length=HOP, start_bpm=float(bpm),
                                        tightness=400)
    return [round(float(t), 4) for t in librosa.frames_to_time(frames, sr=sr, hop_length=HOP)]


def anchor_beats(beats: list[float], at: float) -> list[float]:
    """Shift a beat grid so its beat nearest `at` (a measured drop) lands on it exactly. A tracker held at a known
    tempo can still sit half a beat off, or a few hundredths late, in a syncopated riff (Battle Without Honor or
    Humanity: the default grid put beats on the off-beats, 11.30 / 11.94, the hit is at 11.52); the drop is measured
    by hand on the hit, so the grid takes its phase from it and keeps the tracker's spacing."""
    if not beats:
        return beats
    near = min(beats, key=lambda b: abs(b - at))
    return [round(b + (at - near), 4) for b in beats]


def strict_beats(drop: float, bpm: float, duration: float) -> list[float]:
    """A fixed grid, drop + k * 60 / bpm over the whole song (story `song.grid: "strict"`), for a steady song the
    tracker slips on. Arcane (slowed), 117.04 BPM: held at its tempo and anchored on the 16.005 kick, the tracker
    squeezed six beats of a fill (29.4-32.0) to 0.46 s and every beat after it sat half a beat off the kicks, while
    the strict grid stays within 15 ms of them over 16-72 s (2026-12-03). Measure bpm and drop on the kicks."""
    bt = 60.0 / bpm
    first = drop - int(drop / bt) * bt
    return [round(first + k * bt, 4) for k in range(int((duration - first) / bt) + 1)]

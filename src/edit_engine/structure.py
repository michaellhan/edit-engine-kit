"""Music structure: bar phase, phrases, sections (intro/groove/build/drop/breakdown/outro), drops, builds,
per-beat energy and rhythmic subdivision.

Everything is measured from the audio and expressed on the detected beat grid, so the planner can make
musical decisions ("hold for the bar in the breakdown", "accelerate through the build", "hero shot on the
drop", "always cut on a phrase boundary") without any model guessing timestamps.

Method (heuristic, no trained models):
- Beat-synchronous features: low-band accent, chroma (harmony), bass chroma, RMS, spectral centroid,
  broadband onset density.
- Bar phase = the beat phase (mod 4) where harmonic change, bass change, low-band accent and energy change
  co-occur most (a weighted vote of z-scored cues), computed in sliding windows so a dropped or inserted
  beat only shifts the phase locally.
- Phrase / section boundaries = peaks of a bar-level novelty curve (checkerboard kernel on a feature
  self-similarity matrix + direct level changes), on a 4-bar grid whose offset maximizes total novelty.
- Section labels from level (energy, kick/bass presence), trend (rising density/brightness/energy) and
  context (what comes before/after).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import librosa
import numpy as np

SUBDIV_DELTA = 0.03  # onset_detect normalizes the envelope to 0..1
LABELS = ("intro", "groove", "build", "drop", "breakdown", "outro")


@dataclass
class Section:
    label: str
    start: float
    end: float
    start_beat: int  # index into AudioAnalysis.beats
    end_beat: int  # exclusive
    energy: float  # mean beat energy, 0..1
    trend: float  # rising (>0) / falling (<0) intensity across the section, roughly -1..1

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MusicStructure:
    beat_energy: list[float] = field(default_factory=list)  # 0..1 per beat
    beat_subdivision: list[int] = field(default_factory=list)  # 1, 2 or 4 active pulses per beat
    beat_in_bar: list[int] = field(default_factory=list)  # 0 = downbeat
    downbeat_confidence: float = 0.0  # margin of the winning phase vote, 0..1
    phrases: list[float] = field(default_factory=list)  # phrase start times (4-bar grid)
    sections: list[Section] = field(default_factory=list)
    drops: list[float] = field(default_factory=list)
    builds: list[tuple[float, float]] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["builds"] = [list(b) for b in self.builds]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> MusicStructure:
        d = dict(d)
        d["sections"] = [Section(**s) for s in d.get("sections", [])]
        d["builds"] = [tuple(b) for b in d.get("builds", [])]
        return cls(**d)

    def section_at(self, t: float) -> Section | None:
        for s in self.sections:
            if s.start - 1e-3 <= t < s.end - 1e-3:
                return s
        return self.sections[-1] if self.sections and t >= self.sections[-1].start else None


def _z(x: np.ndarray) -> np.ndarray:
    sd = float(np.std(x))
    return (x - float(np.mean(x))) / sd if sd > 1e-9 else np.zeros_like(x)


def _sync(feature: np.ndarray, frames: np.ndarray, n_frames: int) -> np.ndarray:
    """Mean of a (d, T) feature over each beat interval -> (d, n_beats)."""
    bounds = np.append(frames, n_frames)
    out = np.empty((feature.shape[0], len(frames)))
    for i in range(len(frames)):
        lo, hi = int(bounds[i]), max(int(bounds[i]) + 1, int(bounds[i + 1]))
        out[:, i] = feature[:, lo:hi].mean(axis=1)
    return out


def _cos_change(m: np.ndarray) -> np.ndarray:
    """1 - cosine similarity between consecutive columns (first column: 0)."""
    n = np.linalg.norm(m, axis=0) + 1e-9
    u = m / n
    sim = np.sum(u[:, 1:] * u[:, :-1], axis=0)
    return np.concatenate([[0.0], 1.0 - sim])


def _phase_votes(cue: np.ndarray, lo: int, hi: int) -> np.ndarray:
    return np.array([float(np.mean(cue[lo:hi][(np.arange(lo, hi) - p) % 4 == 0])) if hi - lo >= 8 else 0.0
                     for p in range(4)])


def bar_phase(cue: np.ndarray, window: int = 32) -> tuple[np.ndarray, float]:
    """Per-beat position in bar (0 = downbeat) from a combined downbeat cue, plus global confidence.

    The global winner is used unless a local 32-beat window disagrees by a clear margin (beat tracker
    skipped or doubled a beat there)."""
    n = len(cue)
    glob = _phase_votes(cue, 0, n)
    order = np.sort(glob)[::-1]
    conf = float(np.clip((order[0] - order[1]) / (abs(order[0]) + abs(order[1]) + 1e-9), 0, 1))
    best = int(np.argmax(glob))
    phase = np.full(n, best)
    if n > 2 * window:
        for c in range(0, n, window // 2):
            lo, hi = max(0, c - window // 2), min(n, c + window // 2)
            v = _phase_votes(cue, lo, hi)
            p = int(np.argmax(v))
            if p != best and v[p] - v[best] > 0.6 * (np.std(cue) + 1e-9):
                phase[c : c + window // 2] = p
    return (np.arange(n) - phase) % 4, conf


def _checkerboard_novelty(feats: np.ndarray, half: int = 2) -> np.ndarray:
    """Foote novelty on a bar-level self-similarity matrix. feats: (d, n_bars) -> novelty at each bar start."""
    n = feats.shape[1]
    u = feats / (np.linalg.norm(feats, axis=0) + 1e-9)
    ssm = u.T @ u
    k = np.ones((2 * half, 2 * half))
    k[:half, half:] = -1
    k[half:, :half] = -1
    pad = np.pad(ssm, half, mode="edge")
    nov = np.zeros(n)
    for i in range(n):
        nov[i] = float(np.sum(pad[i : i + 2 * half, i : i + 2 * half] * k))
    nov[0] = 0.0
    return np.maximum(nov, 0)


def _slope(x: np.ndarray) -> float:
    if len(x) < 3:
        return 0.0
    t = np.linspace(-1, 1, len(x))
    return float(np.polyfit(t, x, 1)[0])


def analyze_structure(
    y: np.ndarray,
    sr: int,
    hop: int,
    beat_times: np.ndarray,
    low_env: np.ndarray,
    onset_env: np.ndarray,
    hi_env: np.ndarray | None = None,
) -> MusicStructure:
    n_beats = len(beat_times)
    if n_beats < 16:
        return MusicStructure(
            beat_energy=[0.5] * n_beats, beat_subdivision=[1] * n_beats,
            beat_in_bar=[i % 4 for i in range(n_beats)],
        )
    n_frames = len(onset_env)
    frames = np.clip(librosa.time_to_frames(beat_times, sr=sr, hop_length=hop), 0, n_frames - 1)

    # --- beat-synchronous features
    rms = librosa.feature.rms(y=y, hop_length=hop)[0][:n_frames]
    rms = np.pad(rms, (0, max(0, n_frames - len(rms))), mode="edge")
    loud = librosa.amplitude_to_db(rms, ref=float(np.max(rms)) or 1.0)
    chroma = librosa.feature.chroma_stft(y=y, sr=sr, hop_length=hop, tuning=0.0)[:, :n_frames]
    s = np.abs(librosa.stft(y, hop_length=hop))[:, :n_frames]
    freqs = librosa.fft_frequencies(sr=sr)
    bass = s[(freqs > 30) & (freqs < 160)]
    bass_chroma = librosa.feature.chroma_stft(S=np.pad(bass, ((0, s.shape[0] - bass.shape[0]), (0, 0))) ** 2,
                                              sr=sr, tuning=0.0)[:, :n_frames]
    centroid = librosa.feature.spectral_centroid(S=s, sr=sr)[0][:n_frames]
    low_band = (s[freqs < 150] ** 2).sum(axis=0)
    high_band = (s[freqs > 200] ** 2).sum(axis=0)

    b_loud = _sync(loud[None], frames, n_frames)[0]
    b_chroma = _sync(chroma, frames, n_frames)
    b_bass = _sync(bass_chroma, frames, n_frames)
    b_cent = _sync(np.log1p(centroid)[None], frames, n_frames)[0]
    b_low = _sync(np.log1p(low_band)[None], frames, n_frames)[0]
    b_high_db = _sync(10 * np.log10(high_band + 1e-10)[None], frames, n_frames)[0]
    b_dens = _sync(onset_env[None], frames, n_frames)[0]
    accent = low_env[frames]
    accent_bb = onset_env[frames]

    # Energy per beat ("intensity"): loudness, low-end weight (kick/bass) and onset density, each scaled
    # robustly to 0..1 over the track. A loud riser without kick/bass reads lower than the drop it leads to.
    def _unit(x: np.ndarray) -> np.ndarray:
        lo, hi = np.percentile(x, 5), np.percentile(x, 97)
        return np.clip((x - lo) / (hi - lo), 0, 1) if hi > lo else np.full_like(x, 0.5)

    beat_energy = 0.5 * _unit(b_loud) + 0.3 * _unit(b_low) + 0.2 * _unit(b_dens)

    # --- subdivision: is there onset activity half-way / quarter-way between beats?
    period = float(np.median(np.diff(beat_times)))
    fr_per_beat = period * sr / hop
    # Subdivision: peak-picked high-band onsets (hats, snares, shakers carry the 8th/16th pulse) counted per
    # beat interval, smoothed over a bar so single fills do not flip it.
    he = hi_env[:n_frames] if hi_env is not None else onset_env
    on = librosa.onset.onset_detect(onset_envelope=he, sr=sr, hop_length=hop, units="frames",
                                    delta=SUBDIV_DELTA, wait=2)
    # Grid occupancy: which of the 16th positions inside each beat carry an onset (+-8% of a beat).
    on = np.asarray(on, dtype=float)
    tol = 0.08 * fr_per_beat
    raw_sub = np.ones(len(frames), dtype=int)
    for i, f in enumerate(frames):
        occ = {q for q in (0.25, 0.5, 0.75) if on.size and np.min(np.abs(on - (f + q * fr_per_beat))) <= tol}
        raw_sub[i] = 4 if occ & {0.25, 0.75} and 0.5 in occ else 2 if 0.5 in occ else 1
    from scipy.ndimage import median_filter

    subdiv = median_filter(raw_sub, size=5, mode="nearest").astype(int).tolist()

    # --- bar phase (downbeats)
    harm = _cos_change(b_chroma)
    bass_ch = _cos_change(b_bass)
    loud_up = np.concatenate([[0.0], np.diff(b_loud)])
    cue = 1.0 * _z(harm) + 1.0 * _z(bass_ch) + 0.6 * _z(accent) + 0.4 * _z(accent_bb) + 0.5 * _z(loud_up)
    beat_in_bar, conf = bar_phase(cue)
    downbeat_idx = np.flatnonzero(beat_in_bar == 0)

    # --- bars and bar-level features
    if len(downbeat_idx) < 6:
        return MusicStructure(beat_energy.round(4).tolist(), subdiv, beat_in_bar.tolist(), round(conf, 3))
    # Ignore a trailing partial or silent bar (reverb tail after the last full bar).
    while len(downbeat_idx) > 1 and (n_beats - downbeat_idx[-1] < 3 or
                                     float(np.mean(beat_energy[downbeat_idx[-1]:])) < 0.03):
        n_beats_used = int(downbeat_idx[-1])
        downbeat_idx = downbeat_idx[:-1]
        if n_beats - n_beats_used >= 3:
            break
    last = int(downbeat_idx[-1]) + 4 if len(downbeat_idx) else n_beats
    bar_bounds = np.append(downbeat_idx, min(n_beats, last))
    n_bars = len(downbeat_idx)

    def bar_mean(x: np.ndarray) -> np.ndarray:
        return np.array([x[..., bar_bounds[i] : bar_bounds[i + 1]].mean(axis=-1) for i in range(n_bars)]).T

    bar_feats = np.vstack(
        [bar_mean(b_chroma), 0.7 * bar_mean(b_bass), bar_mean(_z(b_loud))[None] * 1.5,
         bar_mean(_z(b_low))[None] * 1.5, bar_mean(_z(b_cent))[None], bar_mean(_z(b_dens))[None]]
    )
    level = np.vstack([bar_mean(_z(b_loud)), bar_mean(_z(b_low)), bar_mean(_z(b_dens))])
    nov = _checkerboard_novelty(bar_feats - bar_feats.min(axis=1, keepdims=True) + 1e-3, half=2)
    jump = np.zeros(n_bars)
    for i in range(1, n_bars):
        before = level[:, max(0, i - 2) : i].mean(axis=1)
        after = level[:, i : min(n_bars, i + 2)].mean(axis=1)
        jump[i] = float(np.abs(after - before).sum())
    novelty = _z(nov) + _z(jump)

    # 4-bar phrase grid offset that maximizes novelty on its lines.
    offset = int(np.argmax([novelty[o::4].sum() for o in range(4)]))
    phrase_bars = list(range(offset, n_bars, 4))
    if offset > 0:
        phrase_bars.insert(0, 0)
    phrases = [float(beat_times[downbeat_idx[b]]) for b in phrase_bars]

    # Section boundaries: compare consecutive phrases (4-bar means remove the chord progression's own
    # bar-to-bar change). A boundary is a phrase line where the level/texture/harmony jumps; any bar can be
    # a boundary if its bar-level novelty is exceptional (sections that do not respect the 4-bar grid).
    pf = np.vstack([level * np.array([[1.0], [1.5], [1.0]]), bar_mean(_z(b_cent))[None],
                    0.6 * _z(bar_mean(b_chroma))])
    ph_bounds = phrase_bars + [n_bars]
    ph = np.array([pf[:, a : b].mean(axis=1) for a, b in zip(ph_bounds[:-1], ph_bounds[1:], strict=True)]).T
    dist = np.concatenate([[0.0], np.linalg.norm(np.diff(ph, axis=1), axis=0)]) / np.sqrt(pf.shape[0])
    thresh = max(0.25, 0.45 * float(np.percentile(dist[1:], 90))) if len(dist) > 1 else 1e9
    cuts = {0} | {phrase_bars[k] for k in range(1, len(phrase_bars)) if dist[k] > thresh}
    exceptional = float(np.mean(novelty) + 3.0 * np.std(novelty))
    for b in range(2, n_bars - 1):
        if novelty[b] > exceptional and all(abs(b - c) >= 2 for c in cuts):
            cuts.add(b)
    bounds = sorted(cuts) + [n_bars]

    def tension(i0: int, i1: int) -> float:
        # Tension trend: high-band loudness (dB), brightness and onset density rising across the span. The
        # low band is left out on purpose (builds often remove the kick while everything else climbs) and
        # so is the final beat (builds often end in a pre-drop gap).
        j1 = max(i0 + 3, i1 - 1)
        return (0.5 * float(np.clip(_slope(b_high_db[i0:j1]) / 6.0, -1, 1))
                + 0.25 * float(np.clip(_slope(_z(b_cent)[i0:j1]), -1, 1))
                + 0.25 * float(np.clip(_slope(_z(b_dens)[i0:j1]), -1, 1)))

    # --- section descriptors
    raw = []
    for a, b in zip(bounds[:-1], bounds[1:], strict=True):
        i0, i1 = int(bar_bounds[a]), int(bar_bounds[b])
        e = float(np.mean(beat_energy[i0:i1]))
        low = float(np.mean(_z(b_low)[i0:i1]))
        trend = tension(i0, i1)
        raw.append({"a": a, "b": b, "i0": i0, "i1": i1, "energy": e, "low": low, "trend": float(trend)})

    energies = np.array([r["energy"] for r in raw])
    lows = np.array([r["low"] for r in raw])
    hi_e = float(energies.max()) - 0.15  # drops sit near the track's peak intensity
    labels = [""] * len(raw)
    for k, r in enumerate(raw):
        if k == 0:
            continue
        is_peak = r["energy"] >= hi_e - 1e-6 and r["low"] > 0.0
        rise = r["energy"] - raw[k - 1]["energy"]
        # A drop needs an arrival: a clear rise, or a build/breakdown before it. High sections that merely
        # continue a drop belong to it; a uniformly loud track has no drop at all.
        if is_peak and (rise > 0.12 or labels[k - 1] == "drop"):
            labels[k] = "drop"
    for k, r in enumerate(raw):
        if labels[k]:
            continue
        nxt = labels[k + 1] if k + 1 < len(raw) else ""
        no_low = r["low"] < float(np.median(lows)) - 0.3 and r["energy"] < float(np.median(energies))
        if nxt == "drop" and (r["trend"] > 0.12 or (not no_low and r["energy"] < raw[k + 1]["energy"] - 0.1)):
            labels[k] = "build"
        elif k == 0:
            labels[k] = "intro"
        elif k == len(raw) - 1 and (r["trend"] < 0 or r["energy"] < float(np.median(energies))):
            labels[k] = "outro"
        elif no_low:
            labels[k] = "breakdown"
        elif r["energy"] >= hi_e - 1e-6:
            labels[k] = "drop"
        else:
            labels[k] = "groove"

    for k in range(1, len(raw)):
        if labels[k] in ("groove",) and raw[k]["energy"] >= hi_e - 1e-6 and raw[k]["low"] > 0.0 \
                and labels[k - 1] in ("build", "breakdown"):
            labels[k] = "drop"

    # A build often starts a phrase or two before the boundary we found (its first bars are subtle): grow it
    # backwards while the preceding phrase is itself rising and not louder than the build.
    for k in range(1, len(raw)):
        if labels[k] != "build" or labels[k - 1] in ("drop", "build"):
            continue
        r, prev = raw[k], raw[k - 1]
        while r["a"] - prev["a"] >= 8:
            pa = r["a"] - 4
            i0 = int(bar_bounds[pa])
            if tension(i0, r["i0"]) <= 0.12 or float(np.mean(beat_energy[i0 : r["i0"]])) > r["energy"] + 0.05:
                break
            r["a"], r["i0"] = pa, i0
            prev["b"], prev["i1"] = pa, i0
        r["trend"] = tension(r["i0"], r["i1"])
        r["energy"] = float(np.mean(beat_energy[r["i0"] : r["i1"]]))
        prev["trend"] = tension(prev["i0"], prev["i1"])
        prev["energy"] = float(np.mean(beat_energy[prev["i0"] : prev["i1"]]))

    def t_of(i: int) -> float:
        return float(beat_times[i]) if i < n_beats else float(beat_times[-1] + period)

    sections = [
        Section(label=lab, start=round(t_of(r["i0"]), 4), end=round(t_of(r["i1"]), 4), start_beat=r["i0"],
                end_beat=r["i1"], energy=round(r["energy"], 4), trend=round(r["trend"], 4))
        for lab, r in zip(labels, raw, strict=True)
    ]
    # Merge consecutive sections with the same label (keeps phrase list for finer grid).
    merged: list[Section] = []
    for sec in sections:
        if merged and merged[-1].label == sec.label:
            m = merged[-1]
            n_m, n_s = m.end_beat - m.start_beat, sec.end_beat - sec.start_beat
            m.end, m.end_beat = sec.end, sec.end_beat
            m.energy = round((m.energy * n_m + sec.energy * n_s) / (n_m + n_s), 4)
        else:
            merged.append(sec)
    # The drop is the arrival of the low end. If the bar phase is uncertain (syncopated kick patterns), the
    # phrase line can be a beat or two off, so move each drop to the beat with the sharpest low-band rise
    # within +-4 beats and shift the section boundary with it.
    for k, sec in enumerate(merged):
        if sec.label != "drop" or k == 0:
            continue
        best, best_i = -1e9, sec.start_beat
        for i in range(max(2, sec.start_beat - 4), min(n_beats - 2, sec.start_beat + 5)):
            rise = float(np.mean(b_low[i : i + 2]) - np.mean(b_low[i - 2 : i]))
            if rise > best:
                best, best_i = rise, i
        if best_i != sec.start_beat and merged[k - 1].start_beat < best_i < sec.end_beat:
            sec.start_beat, sec.start = best_i, round(float(beat_times[best_i]), 4)
            merged[k - 1].end_beat, merged[k - 1].end = best_i, sec.start
    drops = [s.start for k, s in enumerate(merged) if s.label == "drop" and (k == 0 or merged[k - 1].label != "drop")]
    builds = [(s.start, s.end) for s in merged if s.label == "build"]
    return MusicStructure(
        beat_energy=beat_energy.round(4).tolist(),
        beat_subdivision=subdiv,
        beat_in_bar=beat_in_bar.tolist(),
        downbeat_confidence=round(conf, 3),
        phrases=[round(p, 4) for p in phrases],
        sections=merged,
        drops=[round(d, 4) for d in drops],
        builds=builds,
    )

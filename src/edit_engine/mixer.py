"""Audio timeline -> one mixed wav (`AudioMix` from the EditPlan).

    music pieces   cut from the (treated) music file, sample-exact, faded, gain-staged by whole-file loudness
    dialogue       soundbites: mono, 80 Hz high-pass, gentle compression, levelled per piece, optional reverb
    ducking        music gain envelope under every dialogue piece: raised-cosine attack (60 ms, finished when
                   the speech starts) and release (300 ms after it ends), depth = the piece's duck_db
    SFX            `sfx.sfx_audio` sounds at their hit frame (risers/reverses end there, others start there),
                   levelled per kind by their loudest 400 ms
    master         two-pass loudness: ffmpeg `loudnorm` measures, a linear gain moves the mix to target_lufs,
                   a look-ahead true-peak limiter holds TRUE_PEAK_DB, then a second measurement corrects the gain.
                   (loudnorm's own single-pass "dynamic" mode is avoided: it pumps and is not sample-exact.)

The output is 48 kHz stereo 16-bit PCM of exactly duration_frames / fps seconds. Frame f maps to sample
round(f * 48000 / fps) (exact for 24/25/30/60 fps).

Treatments (`treated_path`): "slowed" = the classic slowed + reverb: resampled to SLOWED_SPEED x speed (pitch
drops with it, 0.85x = -2.8 semitones), then a dark plate-ish reverb. Times in the treated file are
t_treated = t_original / SLOWED_SPEED (see `to_treated_time`); MusicPiece.src_start/src_end are treated times.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import ndimage, signal

from .media import MediaError, require_binary
from .sfx import END_ALIGNED, db2lin, reverb_ir, sfx_audio, stereo, taper

log = logging.getLogger(__name__)

SR = 48000
ANTI_CLICK_S = 0.004  # every edit point gets at least this raised-cosine fade
DUCK_ATTACK_S = 0.06
DUCK_RELEASE_S = 0.30
TRUE_PEAK_DB = -1.0
MUSIC_REF_LUFS = -15.0  # whole-file loudness every music file is brought to before gain_db
DIALOGUE_REF_LUFS = -16.0  # per-piece loudness of a soundbite before gain_db
# Loudest-400 ms level per SFX kind before gain_db (music peaks around -12 momentary at its reference, so an
# impact lands ~4-6 dB over the drop and a whoosh about level with the music).
SFX_REF_LUFS = {"whoosh": -18.0, "riser": -14.0, "impact": -10.0, "subDrop": -12.0, "glitch": -18.0,
                "reverse": -15.0, "click": -23.0, "boom": -9.0}
SLOWED_SPEED = 0.85
SLOWED_UP, SLOWED_DOWN = 20, 17  # resample ratio = 1 / SLOWED_SPEED exactly
SLOWED_REVERB_WET = 0.30
TREAT_VERSION = 1
FULL_DECODE_MAX_S = 20 * 60  # music files shorter than this are decoded whole (sample-exact slicing)


# -- decoding ----------------------------------------------------------------------------------------------

def decode(path: Path | str, *, start: float = 0.0, duration: float | None = None, sr: int = SR,
           channels: int = 2) -> np.ndarray:
    """Decode any audio/video file's first audio stream to float32 (n, channels) at `sr` via ffmpeg."""
    cmd = [require_binary("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.6f}"]
    cmd += ["-i", str(path)]
    if duration is not None:
        cmd += ["-t", f"{max(0.0, duration):.6f}"]
    cmd += ["-vn", "-sn", "-dn", "-ac", str(channels), "-ar", str(sr), "-f", "f32le", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise MediaError(f"ffmpeg decode failed for {path}: {proc.stderr.decode(errors='replace')[-800:]}")
    return np.frombuffer(proc.stdout, dtype=np.float32).reshape(-1, channels).copy()


def _identity(p: Path) -> str:
    st = Path(p).stat()
    return f"{Path(p).resolve()}|{st.st_size}|{int(st.st_mtime)}"


# -- loudness (ITU-R BS.1770) ------------------------------------------------------------------------------

def _k_weight(x: np.ndarray, sr: int) -> np.ndarray:
    # High shelf (+4 dB above ~1.7 kHz) then RLB high-pass (~38 Hz); coefficients for any sample rate.
    k = np.tan(np.pi * 1681.974450955533 / sr)
    vh = 10 ** (3.999843853973347 / 20)
    vb = vh**0.4996667741545416
    q = 0.7071752369554196
    a0 = 1 + k / q + k * k
    b1 = [(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0]
    a1 = [1, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
    k = np.tan(np.pi * 38.13547087602444 / sr)
    q = 0.5003270373238773
    d = 1 + k / q + k * k
    a2 = [1, 2 * (k * k - 1) / d, (1 - k / q + k * k) / d]
    y = signal.lfilter(b1, a1, x, axis=0)
    return signal.lfilter([1, -2, 1], a2, y, axis=0)


def _block_power(x: np.ndarray, sr: int, block: float = 0.4, step: float = 0.1) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    y = _k_weight(x, sr)
    n, bl, st = len(y), int(block * sr), int(step * sr)
    if n < bl:
        y = np.concatenate([y, np.zeros((bl - n, y.shape[1]))])
        n = bl
    c = np.concatenate([np.zeros((1, y.shape[1])), np.cumsum(y**2, axis=0)])
    starts = np.arange(0, n - bl + 1, st)
    ms = (c[starts + bl] - c[starts]) / bl
    return np.sum(ms, axis=1)  # channel weights 1 (L, R)


def integrated_lufs(x: np.ndarray, sr: int = SR) -> float:
    """Gated integrated loudness (absolute -70 LUFS, relative -10 LU). -inf for silence."""
    p = _block_power(x, sr)
    lk = -0.691 + 10 * np.log10(p + 1e-20)
    p = p[lk > -70]
    if not len(p):
        return float("-inf")
    rel = -0.691 + 10 * np.log10(np.mean(p)) - 10
    p = p[-0.691 + 10 * np.log10(p) > rel]
    return float(-0.691 + 10 * np.log10(np.mean(p)))


def max_momentary_lufs(x: np.ndarray, sr: int = SR) -> float:
    p = _block_power(x, sr)
    return float(-0.691 + 10 * np.log10(np.max(p) + 1e-20))


def true_peak_db(x: np.ndarray) -> float:
    os4 = signal.resample_poly(np.asarray(x, dtype=np.float64), 4, 1, axis=0)
    return float(20 * np.log10(np.max(np.abs(os4)) + 1e-12))


def ffmpeg_loudness(path: Path) -> dict:
    """EBU R128 measurement by ffmpeg loudnorm (pass 1): input_i, input_tp, input_lra, input_thresh."""
    proc = subprocess.run(
        [require_binary("ffmpeg"), "-nostdin", "-hide_banner", "-nostats", "-i", str(path),
         "-af", "loudnorm=print_format=json", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    m = re.findall(r"\{[^{}]*\}", proc.stderr)
    if proc.returncode != 0 or not m:
        raise MediaError(f"loudnorm measurement failed: {proc.stderr[-500:]}")
    data = json.loads(m[-1])
    out = {}
    for k in ("input_i", "input_tp", "input_lra", "input_thresh"):
        try:
            out[k] = float(data[k])
        except (KeyError, ValueError):
            out[k] = float("-inf")
    return out


# -- dynamics ----------------------------------------------------------------------------------------------

def limit(x: np.ndarray, ceiling_db: float = TRUE_PEAK_DB, hold: float = 0.02) -> np.ndarray:
    """Look-ahead true-peak limiter. Gain reduction is computed on 4x-oversampled peaks, spread over +-hold s
    (a minimum filter, so the gain is already down when the peak arrives) and smoothed; zero-phase."""
    x = np.asarray(x, dtype=np.float32)
    ceil = db2lin(ceiling_db)
    os4 = signal.resample_poly(x.astype(np.float64), 4, 1, axis=0)
    peak = np.max(np.abs(os4), axis=1)[: len(x) * 4].reshape(len(x), 4).max(axis=1)
    g_req = np.minimum(1.0, ceil / np.maximum(peak, 1e-12))
    if np.all(g_req >= 1.0):
        return x
    h = max(1, int(hold * SR))
    g = ndimage.minimum_filter1d(g_req, size=2 * h + 1, mode="nearest")
    g = ndimage.uniform_filter1d(g, size=h, mode="nearest")
    y = x * g[:, None].astype(np.float32)
    return np.clip(y, -ceil, ceil)


def _one_pole_zero_phase(x: np.ndarray, tau: float) -> np.ndarray:
    a = np.exp(-1.0 / (tau * SR))
    return signal.filtfilt([1 - a], [1, -a], x, axis=0)


def _compress_speech(mono: np.ndarray, ratio: float = 3.0) -> np.ndarray:
    """Gentle leveller for interview audio: 3:1 above the speech's typical level + 2 dB."""
    if len(mono) < int(0.05 * SR):
        return mono
    p = np.maximum(_one_pole_zero_phase(mono.astype(np.float64) ** 2, 0.015), 1e-12)
    env = 10 * np.log10(p)
    active = env > env.max() - 35
    thr = float(np.percentile(env[active], 60)) + 2.0 if active.any() else env.max()
    gr = -np.maximum(0.0, env - thr) * (1 - 1 / ratio)
    gr = _one_pole_zero_phase(gr, 0.025)
    return (mono * 10 ** (gr / 20)).astype(np.float32)


# -- treatments --------------------------------------------------------------------------------------------

def to_treated_time(t: float, treatment: str) -> float:
    """Original-file seconds -> seconds in the treated file."""
    return t / SLOWED_SPEED if treatment == "slowed" else t


def from_treated_time(t: float, treatment: str) -> float:
    return t * SLOWED_SPEED if treatment == "slowed" else t


def slowed_reverb(y: np.ndarray, seed: int = 7) -> np.ndarray:
    """Slowed + reverb of a (n, 2) 48 kHz array: 0.85x speed and pitch, dark reverb, tail kept."""
    slow = signal.resample_poly(y.astype(np.float64), SLOWED_UP, SLOWED_DOWN, axis=0)
    ir = reverb_ir(2.6, seed=seed, predelay=0.03, damping=0.75)
    wet = signal.oaconvolve(slow, ir, axes=0)
    wet = signal.sosfilt(signal.butter(2, 5500, "low", fs=SR, output="sos"), wet, axis=0)
    wet = signal.sosfilt(signal.butter(1, 180, "high", fs=SR, output="sos"), wet, axis=0)
    dry = np.concatenate([slow, np.zeros((len(wet) - len(slow), slow.shape[1]))])
    out = 0.85 * dry + SLOWED_REVERB_WET * wet
    # Trim the tail once it has decayed 60 dB below the peak.
    env = np.max(np.abs(out), axis=1)
    above = np.flatnonzero(env > env.max() * 1e-3)
    out = out[: max(len(slow), (above[-1] + 1) if len(above) else len(slow))]
    m = np.max(np.abs(out))
    if m > db2lin(-1.0):
        out *= db2lin(-1.0) / m
    return taper(out.astype(np.float32), 0, int(0.05 * SR))


def treated_path(path: Path | str, treatment: str, cache_dir: Path) -> Path:
    """The music file with `treatment` applied ("normal" returns `path` unchanged). Cached as 24-bit FLAC
    under cache_dir/treated/, keyed by the source identity and the treatment parameters."""
    path = Path(path)
    if treatment == "normal":
        return path
    if treatment != "slowed":
        raise ValueError(f"unknown treatment {treatment!r}")
    key = f"{_identity(path)}|slowed|{SLOWED_UP}/{SLOWED_DOWN}|{SLOWED_REVERB_WET}|{TREAT_VERSION}"
    out = Path(cache_dir) / "treated" / f"{path.stem}-{hashlib.sha1(key.encode()).hexdigest()[:12]}-slowed.flac"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    y = slowed_reverb(decode(path))
    tmp = out.with_name(out.stem + f".{os.getpid()}.tmp.flac")
    sf.write(tmp, y, SR, subtype="PCM_24", format="FLAC")
    tmp.replace(out)
    return out


# -- mixing ------------------------------------------------------------------------------------------------

def frame_to_sample(frame: int | float, fps: int | float) -> int:
    return int(round(frame * SR / fps))


class _Sources:
    """Per-render decode cache + whole-file music loudness cache (json under cache_dir)."""

    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)
        self.full: dict[str, np.ndarray] = {}
        self._lfile = self.cache_dir / "loudness.json"
        try:
            self.loud = json.loads(self._lfile.read_text())
        except (OSError, ValueError):
            self.loud = {}

    def music(self, path: Path) -> np.ndarray | None:
        k = str(path)
        if k not in self.full:
            dur = sf.info(str(path)).duration if path.suffix.lower() in (".wav", ".flac") else None
            if dur is None:
                from .media import probe_audio

                dur = probe_audio(path).duration
            self.full[k] = decode(path) if dur <= FULL_DECODE_MAX_S else None
        return self.full[k]

    def file_lufs(self, path: Path) -> float:
        ident = _identity(path)
        if ident not in self.loud:
            full = self.music(path)
            self.loud[ident] = integrated_lufs(full if full is not None else decode(path, duration=600))
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = self._lfile.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(self.loud))
            tmp.replace(self._lfile)
        return self.loud[ident]


def _slice(full: np.ndarray | None, path: Path, start: float, n: int) -> np.ndarray:
    if full is not None:
        s0 = int(round(start * SR))
        seg = full[max(0, s0): max(0, s0) + n]
    else:
        seg = stereo(decode(path, start=max(0.0, start), duration=n / SR + 0.05))[:n]
    if len(seg) < n:
        seg = np.concatenate([seg, np.zeros((n - len(seg), 2), np.float32)])
    return seg


def _add(bus: np.ndarray, x: np.ndarray, at: int) -> tuple[int, int]:
    """Add x into bus at sample `at`, clipping to the bus. Returns the placed [start, end)."""
    n = len(bus)
    s, e = at, at + len(x)
    xs = max(0, -s)
    s, e = max(0, s), min(n, e)
    if e > s:
        bus[s:e] += x[xs: xs + (e - s)]
    return s, e


def _duck_envelope(n: int, spans: list[tuple[int, int, float]]) -> np.ndarray:
    """Music gain (linear) from dialogue spans [(start, end, duck_db)]; overlapping ducks take the deepest."""
    db = np.zeros(n)
    a, r = int(DUCK_ATTACK_S * SR), int(DUCK_RELEASE_S * SR)
    for s, e, depth in spans:
        if depth >= 0 or e <= s:
            continue
        lo, hi = max(0, s - a), min(n, e + r)
        if hi <= lo:
            continue
        idx = np.arange(lo, hi)
        shape = np.ones(len(idx))
        att = idx < s
        shape[att] = 0.5 - 0.5 * np.cos(np.pi * (idx[att] - (s - a)) / a)
        rel = idx >= e
        shape[rel] = 0.5 + 0.5 * np.cos(np.pi * (idx[rel] - e) / r)
        db[lo:hi] = np.minimum(db[lo:hi], depth * shape)
    return 10 ** (db / 20)


AUTOMATION_EDGE_S = 0.010
SWEEP_BLOCK = 256  # samples per filter-coefficient update (5 ms): smooth enough for a slow glide


def _lowpass_sweep(x: np.ndarray, f0: float, f1: float) -> np.ndarray:
    """(n, 2) through a 2nd-order Butterworth low-pass whose cutoff glides log-linearly f0 -> f1, updated
    every SWEEP_BLOCK samples with the filter state carried over (no restart clicks)."""
    n = len(x)
    if n == 0:
        return x
    out = np.empty_like(x, dtype=np.float64)
    zi = np.zeros((1, 2, x.shape[1]))
    nb = max(1, int(np.ceil(n / SWEEP_BLOCK)))
    for b in range(nb):
        s, e = b * SWEEP_BLOCK, min(n, (b + 1) * SWEEP_BLOCK)
        u = (b + 0.5) / nb
        fc = float(np.exp(np.log(f0) + (np.log(f1) - np.log(f0)) * u))
        sos = signal.butter(2, min(fc, 0.45 * SR), "low", fs=SR, output="sos")
        out[s:e], zi = signal.sosfilt(sos, x[s:e].astype(np.float64), axis=0, zi=zi)
    return out.astype(np.float32)


BASS_SHELF_HZ = 100.0


def low_shelf(x: np.ndarray, gain_db: float, f0: float = BASS_SHELF_HZ, slope: float = 0.8) -> np.ndarray:
    """(n, 2) through an RBJ-cookbook low-shelf biquad: +gain_db below ~f0, flat above (the 'bass boosted'
    edit-audio sound). Zero gain returns the input unchanged."""
    if abs(gain_db) < 1e-6 or len(x) == 0:
        return x
    a_ = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * f0 / SR
    cw, sw = np.cos(w0), np.sin(w0)
    alpha = sw / 2 * np.sqrt((a_ + 1 / a_) * (1 / slope - 1) + 2)
    k = 2 * np.sqrt(a_) * alpha
    b = np.array([a_ * ((a_ + 1) - (a_ - 1) * cw + k), 2 * a_ * ((a_ - 1) - (a_ + 1) * cw),
                  a_ * ((a_ + 1) - (a_ - 1) * cw - k)])
    a = np.array([(a_ + 1) + (a_ - 1) * cw + k, -2 * ((a_ - 1) + (a_ + 1) * cw), (a_ + 1) + (a_ - 1) * cw - k])
    return signal.lfilter(b / a[0], a / a[0], x.astype(np.float64), axis=0).astype(np.float32)


def apply_automation(bus: np.ndarray, spans, fps: int) -> np.ndarray:
    """Music-bus automation (`edl.MusicAutomation`): each span low-passes (cutoff glide) and/or re-gains its
    range, crossfading in and out over AUTOMATION_EDGE_S so the bus never jumps. Overlapping spans compose (a bed
    lift under a lead-in low-pass: introflow.bed_lift), each working on the bus as the spans before it left it."""
    n = len(bus)
    edge = max(1, int(AUTOMATION_EDGE_S * SR))
    out = bus.copy()
    for sp in spans:
        s, e = frame_to_sample(sp.from_frame, fps), frame_to_sample(sp.to_frame, fps)
        s, e = max(0, s), min(n, e)
        if e - s < 2:
            continue
        lo, hi = max(0, s - edge), min(n, e + edge)
        seg = out[lo:hi].copy()
        if sp.lowpass_from_hz > 0 or sp.lowpass_to_hz > 0:
            f0 = sp.lowpass_from_hz or sp.lowpass_to_hz
            f1 = sp.lowpass_to_hz or sp.lowpass_from_hz
            seg = _lowpass_sweep(seg, f0, f1)
        seg = seg * db2lin(sp.gain_db)
        # weight 1 inside [s, e), raised-cosine ramps over the edges
        w = np.ones(hi - lo)
        a = s - lo
        if a > 0:
            w[:a] = 0.5 - 0.5 * np.cos(np.pi * np.arange(a) / a)
        r = hi - e
        if r > 0:
            w[hi - lo - r:] = 0.5 + 0.5 * np.cos(np.pi * np.arange(r) / r)
        out[lo:hi] = out[lo:hi] * (1 - w[:, None]) + seg * w[:, None]
    return out.astype(np.float32)


def _clean_edges(mono: np.ndarray, d, n_in: int, n_out: int, cache_dir: Path, info: dict) -> np.ndarray:
    """A talking piece whose source room / crowd / music bed recedes at its edges: over its last `n_out` samples
    (first `n_in`) the source audio crossfades (equal gain, raised cosine) to its own isolated voice, so the words
    stay level while the ambience fades and the cut lands on clean speech with only the song carrying across it
    (the user, 2026-11-30: "again need better transition from intro clip to rest for all edits"; the intros they
    liked ended on an isolated voice, the ones they flagged had the crowd chopped by the drop). Only the edge
    stretches are separated (cached by voice.isolated_voice); a source whose bed is already inaudible keeps its
    original audio there, so the crossfade changes nothing."""
    from .voice import isolated_voice

    length = len(mono)
    out = mono.copy()
    for edge, n in (("in", min(n_in, length // 2)), ("out", min(n_out, length // 2))):
        if n < 2:
            continue
        a = 0 if edge == "in" else length - n
        rec: dict = {}
        iso = isolated_voice(d.path, d.src_start + a / SR, n / SR, cache_dir, sr=SR, info=rec)[:n]
        if len(iso) < n:
            iso = np.concatenate([iso, np.zeros(n - len(iso), np.float32)])
        ramp = 0.5 - 0.5 * np.cos(np.pi * (np.arange(n) + 1) / n)  # 0 -> 1: toward the isolated voice
        w = ramp if edge == "out" else ramp[::-1]
        out[a:a + n] = (mono[a:a + n] * (1 - w) + iso * w).astype(np.float32)
        info[f"clean_{edge}"] = rec.get("voice", "isolated")
    return out


def mix_to_array(mix, *, fps: int, duration_frames: int, cache_dir: Path) -> tuple[np.ndarray, dict]:
    """Un-mastered mix (n, 2) float32 of exactly duration_frames/fps s, plus placement info."""
    n = frame_to_sample(duration_frames, fps)
    music_bus = np.zeros((n, 2), np.float32)
    dlg_bus = np.zeros((n, 2), np.float32)
    sfx_bus = np.zeros((n, 2), np.float32)
    src = _Sources(cache_dir)
    ac = int(ANTI_CLICK_S * SR)
    info: dict = {"music": [], "dialogue": [], "sfx": []}

    for p in mix.music:
        path = treated_path(p.path, p.treatment, cache_dir)
        length = int(round((p.src_end - p.src_start) * SR))
        if length <= 0:
            continue
        seg = _slice(src.music(path), path, p.src_start, length)
        gain = MUSIC_REF_LUFS - src.file_lufs(path) + p.gain_db
        fi = max(ac, frame_to_sample(p.fade_in_frames, fps))
        fo = max(ac, frame_to_sample(p.fade_out_frames, fps))
        seg = taper(seg * db2lin(gain), fi, fo)
        s, e = _add(music_bus, seg, frame_to_sample(p.at_frame, fps))
        info["music"].append({"path": str(path), "start": s, "end": e, "gain_db": round(gain, 2)})

    spans = []
    for d in mix.dialogue:
        length = int(round((d.src_end - d.src_start) * SR))
        if length <= 0:
            continue
        vinfo: dict = {}
        if getattr(d, "voice_only", False):
            from .voice import isolated_voice

            mono = isolated_voice(d.path, d.src_start, length / SR, cache_dir, sr=SR, info=vinfo)[:length]
        else:
            mono = decode(d.path, start=d.src_start, duration=length / SR + 0.05, channels=1)[:length, 0]
        if len(mono) < length:
            mono = np.concatenate([mono, np.zeros(length - len(mono), np.float32)])
        if not getattr(d, "voice_only", False) and (getattr(d, "clean_out_frames", 0) or getattr(d, "clean_in_frames", 0)):
            mono = _clean_edges(mono, d, frame_to_sample(d.clean_in_frames, fps),
                                frame_to_sample(d.clean_out_frames, fps), cache_dir, vinfo)
        mono = signal.sosfilt(signal.butter(2, 80, "high", fs=SR, output="sos"), mono).astype(np.float32)
        mono = _compress_speech(mono)
        lufs = integrated_lufs(mono)
        gain = (DIALOGUE_REF_LUFS - lufs if np.isfinite(lufs) else 0.0) + d.gain_db
        seg = taper(stereo(mono * db2lin(gain)),
                    max(int(0.008 * SR), frame_to_sample(d.fade_in_frames, fps)),
                    max(int(0.012 * SR), frame_to_sample(d.fade_out_frames, fps)))
        if d.reverb > 0:
            ir = reverb_ir(1.8, seed=11, predelay=0.02, damping=0.6)
            wet = signal.oaconvolve(seg, ir, axes=0).astype(np.float32)
            dry = np.concatenate([seg, np.zeros((len(wet) - len(seg), 2), np.float32)])
            seg = dry * (1 - 0.35 * d.reverb) + wet * (0.6 * d.reverb)
        at = frame_to_sample(d.at_frame, fps)
        s, e = _add(dlg_bus, seg, at)
        spans.append((at, at + length, d.duck_db))
        info["dialogue"].append({"path": d.path, "start": at, "end": at + length, "gain_db": round(gain, 2), **vinfo})

    counts: dict[str, int] = {}
    for c in mix.sfx:
        variant = counts.get(c.kind, 0)
        counts[c.kind] = variant + 1
        dur = c.duration_frames / fps if c.duration_frames > 0 else None
        x, _ = sfx_audio(c.kind, duration_s=dur, variant=variant)
        gain = SFX_REF_LUFS[c.kind] - max_momentary_lufs(x) + c.gain_db
        x = x * db2lin(gain)
        hit = frame_to_sample(c.at_frame, fps)
        at = hit - len(x) if c.kind in END_ALIGNED else hit
        s, e = _add(sfx_bus, x, at)
        info["sfx"].append({"kind": c.kind, "hit": hit, "start": at, "end": at + len(x), "gain_db": round(gain, 2)})

    if getattr(mix, "automation", None):
        music_bus = apply_automation(music_bus, mix.automation, fps)
        info["automation"] = [a.model_dump() for a in mix.automation]
    if getattr(mix, "bass_db", 0.0):
        music_bus = low_shelf(music_bus, mix.bass_db)
        info["bass_db"] = mix.bass_db
    duck = _duck_envelope(n, spans)
    y = music_bus * duck[:, None].astype(np.float32) + dlg_bus + sfx_bus
    y = taper(y, 0, int(0.01 * SR))  # no click at the very end of the video
    info["n_samples"] = n
    return y, info


def _measure(y: np.ndarray, tmp_dir: Path) -> float:
    tmp = tmp_dir / f".mixmeasure-{os.getpid()}-{id(y)}.wav"
    try:
        sf.write(tmp, y, SR, subtype="FLOAT")
        return ffmpeg_loudness(tmp)["input_i"]
    except MediaError as exc:  # fall back to our own BS.1770 implementation
        log.warning("ffmpeg loudness failed (%s); using numpy measurement", exc)
        return integrated_lufs(y)
    finally:
        tmp.unlink(missing_ok=True)


def master(y: np.ndarray, target_lufs: float, tmp_dir: Path) -> tuple[np.ndarray, dict]:
    """Two-pass loudness normalisation + true-peak limiting (see module doc)."""
    i0 = _measure(y, tmp_dir)
    if not np.isfinite(i0) or i0 < -65:
        return y, {"input_lufs": i0, "gain_db": 0.0, "output_lufs": i0}
    gain = target_lufs - i0
    out, i1 = y, i0
    for _ in range(4):
        out = limit(y * db2lin(gain), TRUE_PEAK_DB)
        i1 = _measure(out, tmp_dir)
        if abs(i1 - target_lufs) <= 0.2:
            break
        gain += target_lufs - i1
    return out, {"input_lufs": round(i0, 2), "gain_db": round(gain, 2), "output_lufs": round(i1, 2),
                 "true_peak_db": round(true_peak_db(out), 2)}


def render_mix(mix, *, fps: int, duration_frames: int, out_wav: Path, cache_dir: Path) -> Path:
    """Render an AudioMix to a 48 kHz stereo wav of exactly duration_frames/fps s, normalised to
    mix.target_lufs. Writes `<out_wav stem>.mix.json` beside it with placements and loudness figures."""
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    y, info = mix_to_array(mix, fps=fps, duration_frames=duration_frames, cache_dir=cache_dir)
    y, info["master"] = master(y, mix.target_lufs, out_wav.parent)
    assert len(y) == frame_to_sample(duration_frames, fps)
    sf.write(out_wav, y, SR, subtype="PCM_16")
    out_wav.with_name(out_wav.stem + ".mix.json").write_text(json.dumps(info, indent=1))
    log.info("mix: %s", info["master"])
    return out_wav

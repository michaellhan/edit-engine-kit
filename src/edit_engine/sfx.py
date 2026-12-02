"""Sound-effect library: `sfx_path(kind, ...)` returns a ready 48 kHz stereo wav for an `SfxCue` kind.

First choice is the curated CC0 library in `assets/sfx/<kind>/*.wav` (provenance in `assets/sfx/SOURCES.md`,
imported with `import_sound`); any kind without library files, or a riser/reverse longer than every library
file, is synthesised deterministically in numpy (seeded by kind + variant).

Alignment convention (the mixer relies on it): onset kinds (whoosh, impact, subDrop, glitch, click, boom) have
their attack at sample 0 (leading silence trimmed); end-aligned kinds (riser, reverse) END at their hit, i.e.
the last sample is the peak. Every file is peak-normalised to PEAK_DBFS; the mixer sets loudness per kind.
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

from .config import get_settings

log = logging.getLogger(__name__)

SR = 48000
KINDS = ("whoosh", "riser", "impact", "subDrop", "glitch", "reverse", "click", "boom")
END_ALIGNED = frozenset({"riser", "reverse"})
PEAK_DBFS = -1.0
# Natural length (s) of a synthesised sound when the cue does not ask for one.
NATURAL_S = {"whoosh": 0.9, "riser": 3.0, "impact": 2.5, "subDrop": 2.0, "glitch": 0.45, "reverse": 2.0,
             "click": 0.06, "boom": 5.0}
SFX_VERSION = 1  # bump when synthesis or fitting changes (invalidates cached renders)


# -- small DSP helpers (shared with mixer.py) --------------------------------------------------------------

def db2lin(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def peak_normalize(x: np.ndarray, peak_dbfs: float = PEAK_DBFS) -> np.ndarray:
    m = float(np.max(np.abs(x))) if x.size else 0.0
    return x if m <= 1e-12 else (x * (db2lin(peak_dbfs) / m)).astype(np.float32)


def taper(x: np.ndarray, fade_in: int = 0, fade_out: int = 0) -> np.ndarray:
    """Raised-cosine fade in/out over the given sample counts, in place on a float copy (n,) or (n, ch)."""
    x = np.array(x, dtype=np.float32, copy=True)
    n = len(x)
    for count, rev in ((min(fade_in, n), False), (min(fade_out, n), True)):
        if count <= 0:
            continue
        ramp = (0.5 - 0.5 * np.cos(np.pi * (np.arange(count) + 0.5) / count)).astype(np.float32)
        if rev:
            ramp = ramp[::-1]
            seg = slice(n - count, n)
        else:
            seg = slice(0, count)
        x[seg] *= ramp if x.ndim == 1 else ramp[:, None]
    return x


def stereo(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 1:
        return np.stack([x, x], axis=1)
    if x.shape[1] == 1:
        return np.repeat(x, 2, axis=1)
    return x[:, :2]


def reverb_ir(rt60: float, *, sr: int = SR, seed: int = 0, predelay: float = 0.02, damping: float = 0.5,
              length: float | None = None) -> np.ndarray:
    """Stereo impulse response: decorrelated exponentially decaying noise, highs decaying faster (`damping`
    0..1), after `predelay` s. Unit energy per channel, so wet ~ as loud as dry."""
    rng = np.random.default_rng(seed)
    n = int((length or rt60 * 1.1) * sr)
    t = np.arange(n) / sr
    noise = rng.standard_normal((n, 2))
    lo = signal.sosfilt(signal.butter(2, 2500, "low", fs=sr, output="sos"), noise, axis=0)
    hi = noise - lo
    rt_hi = rt60 * (1.0 - 0.75 * damping)
    ir = lo * np.exp(-6.91 * t / rt60)[:, None] + hi * np.exp(-6.91 * t / max(0.05, rt_hi))[:, None]
    ir = taper(ir, fade_in=int(0.003 * sr), fade_out=int(0.05 * sr))
    ir = np.concatenate([np.zeros((int(predelay * sr), 2), np.float32), ir])
    ir /= np.sqrt(np.sum(ir**2, axis=0, keepdims=True)) + 1e-12
    return ir.astype(np.float32)


# -- synthesis ---------------------------------------------------------------------------------------------

def _rng(kind: str, variant: int) -> np.random.Generator:
    h = int(hashlib.sha1(f"{kind}:{variant}".encode()).hexdigest()[:12], 16)
    return np.random.default_rng(h)


def _band_noise(n: int, fc: np.ndarray, bw_oct: float, rng: np.random.Generator, sr: int = SR,
                channels: int = 2, width: float = 0.6) -> np.ndarray:
    """Noise through a band-pass whose centre follows `fc` (Hz per sample), via STFT masking (gaussian band in
    log-frequency, FWHM `bw_oct` octaves). `width` 0..1 mixes decorrelated noise per channel."""
    nfft, hop = 1024, 256
    common = rng.standard_normal(n + nfft)
    out = np.zeros((n + nfft, channels))
    win = np.hanning(nfft)
    freqs = np.fft.rfftfreq(nfft, 1 / sr)
    logf = np.log2(np.maximum(freqs, 1.0))
    sigma = bw_oct / 2.355
    starts = np.arange(0, n, hop)
    centres = np.log2(np.maximum(fc[np.minimum(starts + nfft // 2, n - 1)], 20.0))
    masks = np.exp(-0.5 * ((logf[None, :] - centres[:, None]) / sigma) ** 2)
    for ch in range(channels):
        own = rng.standard_normal(n + nfft)
        src = np.sqrt(1 - width) * common + np.sqrt(width) * own
        acc = np.zeros(n + nfft)
        norm = np.zeros(n + nfft)
        for i, s in enumerate(starts):
            spec = np.fft.rfft(src[s:s + nfft] * win) * masks[i]
            acc[s:s + nfft] += np.fft.irfft(spec, nfft) * win
            norm[s:s + nfft] += win**2
        out[:, ch] = acc / np.maximum(norm, 1e-3)
    out = out[:n]
    return out / (np.max(np.abs(out)) + 1e-12)


def _osc(freq: np.ndarray, sr: int = SR, harmonics: int = 1, phase0: float = 0.0) -> np.ndarray:
    """Oscillator following a frequency curve; harmonics > 1 = band-limited-ish saw (1/k partials)."""
    phase = 2 * np.pi * np.cumsum(freq) / sr + phase0
    out = np.zeros_like(phase)
    for k in range(1, harmonics + 1):
        ok = (freq * k) < sr * 0.45
        out += np.where(ok, np.sin(k * phase) / k, 0.0)
    return out


def _lowpass(x: np.ndarray, hz: float, order: int = 2) -> np.ndarray:
    return signal.sosfilt(signal.butter(order, hz, "low", fs=SR, output="sos"), x, axis=0)


def _highpass(x: np.ndarray, hz: float, order: int = 2) -> np.ndarray:
    return signal.sosfilt(signal.butter(order, hz, "high", fs=SR, output="sos"), x, axis=0)


def _sat(x: np.ndarray, drive: float) -> np.ndarray:
    return np.tanh(drive * x) / np.tanh(drive)


def _pan(mono: np.ndarray, pos: np.ndarray | float) -> np.ndarray:
    """Equal-power pan, pos -1 (left) .. 1 (right)."""
    a = (np.asarray(pos) + 1) * np.pi / 4
    return np.stack([mono * np.cos(a), mono * np.sin(a)], axis=1)


def _synth_whoosh(d: float, rng: np.random.Generator) -> np.ndarray:
    n = int(d * SR)
    u = np.arange(n) / n
    p = 0.5 + 0.15 * rng.random()  # where the pass-by peaks
    k = np.log(0.5) / np.log(p)
    env = np.sin(np.pi * u**k) ** 2
    f_lo, f_hi = 250 + 150 * rng.random(), 2400 + 1600 * rng.random()
    fc = f_lo * (f_hi / f_lo) ** env  # brighter as it passes (doppler-ish)
    air = _band_noise(n, fc, 1.3, rng)
    body = _band_noise(n, fc / 3.5, 1.0, rng, width=0.3)
    x = air * env[:, None] + 0.55 * body * (env**1.6)[:, None]
    direction = 1 if rng.random() < 0.5 else -1
    pos = direction * (np.clip(u, 0, 1) * 1.2 - 0.6)
    a = (pos + 1) * np.pi / 4
    x = x * np.stack([np.cos(a), np.sin(a)], axis=1) * np.sqrt(2)
    return taper(x, int(0.004 * SR), int(0.01 * SR))


def _synth_riser(d: float, rng: np.random.Generator) -> np.ndarray:
    n = int(d * SR)
    t = np.arange(n) / SR
    u = t / d
    gain = 10 ** ((-34 + 34 * u**1.4) / 20)
    fc = 350 * (9000 / 350) ** (u**1.3)
    noise = _band_noise(n, fc, 1.6, rng, width=0.8)
    base = (98 + 20 * rng.random()) * 2 ** (2 * u**1.15)  # two octaves up
    tones = np.zeros(n)
    for ratio, amp in ((1.0, 1.0), (1.5, 0.5), (2.0, 0.6), (3.0, 0.25)):
        for det in (-0.004, 0.004):
            tones += amp * _osc(base * ratio * (1 + det), harmonics=6, phase0=rng.random() * 6.28)
    tones /= np.max(np.abs(tones)) + 1e-12
    rate = 3 + 22 * u**2  # accelerating tremolo
    trem_phase = 2 * np.pi * np.cumsum(rate) / SR
    depth = 0.25 + 0.6 * u
    trem = 1 - depth * (0.5 + 0.5 * np.sin(trem_phase))
    sub = _osc(52 + 18 * u) * (u**3)
    tone_env = gain * (0.35 + 0.65 * u)
    x = (0.75 * noise * gain[:, None]
         + 0.5 * stereo(tones * trem * tone_env)
         + 0.35 * stereo(sub))
    x = _sat(x / (np.max(np.abs(x)) + 1e-12), 1.4)
    return taper(x, int(0.05 * SR), int(0.0015 * SR))  # hard stop at the hit (1.5 ms anti-click)


def _hit_layers(n: int, rng: np.random.Generator, sub_from: float, sub_to: float, sub_decay: float,
                body_hz: float, body_decay: float, bright: float) -> np.ndarray:
    t = np.arange(n) / SR
    att = 1 - np.exp(-t / 0.0008)
    f = sub_to + (sub_from - sub_to) * np.exp(-t / 0.045)
    sub = _osc(f) * np.exp(-t / sub_decay) * att
    tr_noise = _highpass(rng.standard_normal(n), 1500) * np.exp(-t / 0.007)
    click = np.sin(2 * np.pi * 1300 * t) * np.exp(-t / 0.003)
    body = _lowpass(rng.standard_normal(n), body_hz) * np.exp(-t / body_decay)
    body /= np.max(np.abs(body)) + 1e-12
    mono = 1.0 * sub + bright * (0.5 * tr_noise / (np.max(np.abs(tr_noise)) + 1e-12) + 0.35 * click) + 0.6 * body
    return mono


def _synth_impact(d: float, rng: np.random.Generator) -> np.ndarray:
    n = int(d * SR)
    t = np.arange(n) / SR
    mono = _hit_layers(n, rng, 130 + 30 * rng.random(), 44, 0.33, 900, 0.11, 1.0)
    dry = stereo(mono)
    tail = signal.oaconvolve(dry, reverb_ir(1.4, seed=int(rng.integers(1 << 30)), damping=0.7), axes=0)[:n]
    tail = _lowpass(tail, 3000)
    x = dry + 0.35 * tail / (np.max(np.abs(tail)) + 1e-12) * np.max(np.abs(dry))
    x = _sat(x / (np.max(np.abs(x)) + 1e-12), 1.8)
    return taper(x * np.exp(-np.maximum(0, t - d * 0.7) / (d * 0.1))[:, None], 0, int(0.05 * SR))


def _synth_boom(d: float, rng: np.random.Generator) -> np.ndarray:
    n = int(d * SR)
    t = np.arange(n) / SR
    mono = _hit_layers(n, rng, 95 + 20 * rng.random(), 29, 1.1, 260, 0.3, 0.55)
    dry = stereo(mono)
    tail = signal.oaconvolve(dry, reverb_ir(3.8, seed=int(rng.integers(1 << 30)), damping=0.8,
                                            predelay=0.03), axes=0)[:n]
    tail = _lowpass(tail, 1800)
    x = dry + 0.6 * tail / (np.max(np.abs(tail)) + 1e-12) * np.max(np.abs(dry))
    x = _sat(x / (np.max(np.abs(x)) + 1e-12), 2.2)
    return taper(x * np.exp(-np.maximum(0, t - d * 0.75) / (d * 0.08))[:, None], 0, int(0.1 * SR))


def _synth_subdrop(d: float, rng: np.random.Generator) -> np.ndarray:
    n = int(d * SR)
    t = np.arange(n) / SR
    f_end = 28 + 5 * rng.random()
    f = f_end + (75 + 12 * rng.random() - f_end) * np.exp(-t / (d * (0.25 + 0.1 * rng.random())))  # ~80 -> 30 Hz
    amp = (1 - np.exp(-t / 0.004)) * np.exp(-t / (d * 0.42))
    x = _osc(f) + 0.18 * _osc(2 * f, phase0=0.3)
    x = _sat(x * amp, 2.6)  # harmonics so phone speakers hear it
    return taper(stereo(x), 0, int(0.1 * d * SR))


def _crush(x: np.ndarray, bits: int, hold: int) -> np.ndarray:
    q = 2 ** (bits - 1)
    held = np.repeat(x[::hold], hold)[: len(x)]
    return np.round(held * q) / q


def _synth_glitch(d: float, rng: np.random.Generator) -> np.ndarray:
    n = int(d * SR)
    out = np.zeros((n, 2))
    pos, prev = 0, None
    while pos < n:
        ln = min(n - pos, int(SR * rng.uniform(0.012, 0.055)))
        mode = rng.choice(["crush", "tone", "stutter", "gap", "crush"], p=[0.3, 0.25, 0.25, 0.1, 0.1])
        mode = "crush" if pos == 0 else mode  # the attack lands on the cue frame
        tt = np.arange(ln) / SR
        if mode == "stutter" and prev is not None:
            g = prev[: max(1, ln // int(rng.integers(2, 5)))]
            seg = np.resize(g, ln)
        elif mode == "tone":
            f = rng.uniform(180, 3200)
            seg = np.sign(np.sin(2 * np.pi * f * tt)) * 0.6
        elif mode == "gap":
            seg = np.zeros(ln)
        else:
            src = rng.standard_normal(ln) * 0.5 + 0.5 * np.sin(2 * np.pi * rng.uniform(60, 900) * tt)
            seg = _crush(np.clip(src, -1, 1), int(rng.integers(3, 6)), int(rng.integers(4, 24)))
        seg = taper(seg, 24, 24)
        out[pos:pos + ln] = _pan(seg * rng.uniform(0.5, 1.0), rng.uniform(-0.7, 0.7)) * np.sqrt(2)
        if mode != "gap":
            prev = seg
        pos += ln
    return taper(out, 0, int(0.004 * SR))


def _synth_reverse(d: float, rng: np.random.Generator) -> np.ndarray:
    n = int(d * SR)
    t = np.arange(n) / SR
    cym = _highpass(rng.standard_normal((n, 2)), 3500)
    metal = np.zeros(n)
    for f in rng.uniform(3000, 9500, 10):
        metal += np.sin(2 * np.pi * f * t + rng.random() * 6.28)
    cym = cym / (np.max(np.abs(cym)) + 1e-12) + 0.25 * stereo(metal / 10) * (0.5 + 0.5 * rng.standard_normal((n, 1)))
    fwd = cym * np.exp(-t / (d * 0.28))[:, None]
    fwd += 0.6 * stereo(_hit_layers(n, rng, 110, 40, 0.5, 700, 0.25, 0.3)) * np.exp(-t / (d * 0.3))[:, None]
    fwd = signal.oaconvolve(fwd, reverb_ir(1.2, seed=int(rng.integers(1 << 30))), axes=0)[:n] * 0.5 + fwd
    x = fwd[::-1]
    return taper(x, int(0.05 * SR), int(0.0015 * SR))


def _synth_click(d: float, rng: np.random.Generator) -> np.ndarray:
    n = max(int(d * SR), 64)
    t = np.arange(n) / SR
    f = 2200 + 900 * rng.random()
    x = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.0035) + 0.4 * np.sin(2 * np.pi * 2.4 * f * t) * np.exp(-t / 0.0015)
    tick = np.zeros(n)
    tick[:20] = rng.standard_normal(20) * np.linspace(1, 0, 20)
    return taper(stereo(x + 0.6 * tick), 0, int(0.01 * SR))


_SYNTH = {"whoosh": _synth_whoosh, "riser": _synth_riser, "impact": _synth_impact, "subDrop": _synth_subdrop,
          "glitch": _synth_glitch, "reverse": _synth_reverse, "click": _synth_click, "boom": _synth_boom}


def synthesize(kind: str, duration_s: float | None = None, variant: int = 0) -> np.ndarray:
    """Deterministic synthetic sound, (n, 2) float32 at SR, peak-normalised."""
    if kind not in _SYNTH:
        raise ValueError(f"unknown sfx kind {kind!r}")
    d = float(duration_s or NATURAL_S[kind])
    x = _SYNTH[kind](max(0.03, d), _rng(kind, variant))
    return peak_normalize(np.asarray(x, dtype=np.float32))


# -- library -----------------------------------------------------------------------------------------------

def library_dir() -> Path:
    return get_settings().assets_dir / "sfx"


def library_files(kind: str) -> list[Path]:
    d = library_dir() / kind
    return sorted(d.glob("*.wav")) if d.is_dir() else []


def _decode(path: Path) -> np.ndarray:
    from .mixer import decode  # local import: mixer imports this module

    return decode(path)


def _envelope_db(x: np.ndarray, win: int) -> np.ndarray:
    m = np.mean(stereo(x) ** 2, axis=1)
    k = np.ones(win) / win
    return 10 * np.log10(np.convolve(m, k, mode="same") + 1e-12)


def prepare(x: np.ndarray, kind: str) -> np.ndarray:
    """Align a raw sound to the library convention: onset kinds start at their attack (0.5 ms pre-roll),
    end-aligned kinds are cut at their loudest point (the hit); trailing silence trimmed; peak-normalised."""
    x = stereo(x)
    peak = float(np.max(np.abs(x))) + 1e-12
    loud = np.flatnonzero(np.max(np.abs(x), axis=1) > peak * db2lin(-40))
    if not len(loud):
        return x
    if kind in END_ALIGNED:
        env = _envelope_db(x, int(0.02 * SR))
        hit = int(np.argmax(env)) + int(0.01 * SR)
        x = x[max(0, loud[0] - int(0.002 * SR)): min(len(x), hit)]
        x = taper(x, int(0.01 * SR), int(0.0015 * SR))
    else:
        x = x[max(0, loud[0] - int(0.0005 * SR)):]
        quiet_tail = np.flatnonzero(np.max(np.abs(x), axis=1) > peak * db2lin(-60))
        x = x[: quiet_tail[-1] + 1] if len(quiet_tail) else x
        x = taper(x, 0, min(len(x) // 4, int(0.02 * SR)))
    return peak_normalize(x)


def import_sound(src: Path, kind: str, name: str, dest_dir: Path | None = None) -> Path:
    """Decode any audio file, align it (see `prepare`) and store it as library wav `<kind>/<name>.wav`."""
    if kind not in KINDS:
        raise ValueError(f"unknown sfx kind {kind!r}")
    dest = (dest_dir or library_dir()) / kind / f"{name}.wav"
    dest.parent.mkdir(parents=True, exist_ok=True)
    sf.write(dest, prepare(_decode(Path(src)), kind), SR, subtype="PCM_24")
    return dest


def fit_duration(x: np.ndarray, kind: str, duration_s: float | None) -> np.ndarray | None:
    """Fit a library sound to a requested length. End-aligned: keep the last `duration_s` (fade in); None if the
    sound is shorter than asked (caller synthesises instead). Onset kinds: truncate with a fade-out; a request
    longer than the sound keeps its natural length."""
    if not duration_s:
        return x
    n = int(round(duration_s * SR))
    if kind in END_ALIGNED:
        if len(x) < n * 0.97:
            return None
        return taper(x[len(x) - n:], fade_in=min(n // 3, int(0.25 * SR)))
    if len(x) <= n:
        return x
    return taper(x[:n], fade_out=min(n // 3, int(0.15 * SR)))


def _identity(p: Path) -> str:
    st = p.stat()
    return f"{p.resolve()}|{st.st_size}|{int(st.st_mtime)}"


def sfx_audio(kind: str, *, duration_s: float | None = None, variant: int = 0) -> tuple[np.ndarray, str]:
    """The sound as an (n, 2) float32 array and a cache key describing it."""
    if kind not in KINDS:
        raise ValueError(f"unknown sfx kind {kind!r}")
    files = library_files(kind)
    if files:
        src = files[variant % len(files)]
        rnd = variant // len(files)
        x = sf.read(src, dtype="float32", always_2d=True)[0]
        if rnd:  # repeated use of the same file: small pitch/speed variation so repeats don't sound pasted
            rate = (1.035, 0.965, 1.07)[(rnd - 1) % 3]
            idx = np.arange(0, len(x) - 1, rate)
            x = np.stack([np.interp(idx, np.arange(len(x)), x[:, c]) for c in range(2)], axis=1).astype(np.float32)
        fitted = fit_duration(x, kind, duration_s)
        if fitted is not None:
            return peak_normalize(fitted), f"lib|{_identity(src)}|{rnd}|{duration_s}|{SFX_VERSION}"
        log.info("sfx %s: library files shorter than %.2fs, synthesising", kind, duration_s)
    return synthesize(kind, duration_s, variant), f"syn|{kind}|{variant}|{duration_s}|{SFX_VERSION}"


def sfx_path(kind: str, *, duration_s: float | None = None, variant: int = 0, cache_dir: Path) -> Path:
    """Cached 48 kHz stereo wav for `kind` (see module doc for alignment). `variant` picks a different library
    file / synthesis seed so repeated cues differ; `duration_s` None = natural length."""
    x, key = sfx_audio(kind, duration_s=duration_s, variant=variant)
    digest = hashlib.sha1(key.encode()).hexdigest()[:16]
    out = Path(cache_dir) / "sfx" / f"{kind}-{digest}.wav"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{os.getpid()}.tmp.wav")
        sf.write(tmp, x, SR, subtype="FLOAT")
        tmp.replace(out)
    return out


def peak_time(kind: str, *, duration_s: float | None = None, variant: int = 0) -> float:
    """Seconds from the start of the sound to its loudest 20 ms (e.g. to centre a whoosh on a cut)."""
    x, _ = sfx_audio(kind, duration_s=duration_s, variant=variant)
    return float(np.argmax(_envelope_db(x, int(0.02 * SR))) / SR)

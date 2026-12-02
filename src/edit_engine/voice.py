"""Speech without its source's own music bed (user rule, 2026-11-28: an intro clip's background score must never
run into the edit's song).

`isolated_voice()` separates a dialogue span with demucs (htdemucs, vocals stem) and returns mono speech at the
mixer's sample rate. A span whose bed is already quiet (accompaniment more than BED_QUIET_DB under the voice)
keeps its original audio, which has no separation artefacts. Results are cached as .npy under
`cache_dir/voice/`, keyed by source identity + span + model + VERSION. The model weights (~80 MB) download on
first use into torch's hub cache. Separation of a few seconds takes a few CPU seconds; renders already run under
`heavy`.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import numpy as np
from scipy import signal

log = logging.getLogger(__name__)

MODEL = "htdemucs"
VERSION = 1
PAD_S = 1.0  # context either side of the span: the separator needs a little run-up
BED_QUIET_DB = 24.0  # bed this far under the voice is inaudible under a song: keep the original audio
THREADS = 4  # half the cores or less (shared Mac)

_model = None


def _get_model():
    global _model
    if _model is None:
        import torch
        from demucs.pretrained import get_model

        torch.set_num_threads(THREADS)
        _model = get_model(MODEL)
        _model.eval()
    return _model


def _rms_db(x: np.ndarray) -> float:
    return float(10 * np.log10(np.mean(np.square(x, dtype=np.float64)) + 1e-12))


def _key(path: Path, start: float, duration: float, sr: int) -> str:
    st = path.stat()
    ident = f"{path.resolve()}|{st.st_size}|{int(st.st_mtime)}|{start:.4f}|{duration:.4f}|{sr}|{MODEL}|{VERSION}"
    return hashlib.sha1(ident.encode()).hexdigest()[:20]


def separate(stereo: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """(vocals, accompaniment) of a (n, 2) float32 signal at `sr`, both (n, 2) at `sr`."""
    import torch
    from demucs.apply import apply_model

    model = _get_model()
    msr = model.samplerate
    x = stereo if sr == msr else signal.resample_poly(stereo, msr, sr, axis=0).astype(np.float32)
    wav = torch.from_numpy(np.ascontiguousarray(x.T))
    ref = wav.mean(0)
    mu, sd = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        out = apply_model(model, ((wav - mu) / sd)[None], split=True, overlap=0.25, progress=False,
                          device="cpu")[0]
    out = out * sd + mu
    stems = {name: out[i].numpy().T for i, name in enumerate(model.sources)}
    vocals = stems["vocals"]
    acc = sum(v for k, v in stems.items() if k != "vocals")
    if sr != msr:
        vocals = signal.resample_poly(vocals, sr, msr, axis=0)
        acc = signal.resample_poly(acc, sr, msr, axis=0)
    n = len(stereo)

    def fit(a: np.ndarray) -> np.ndarray:
        a = a[:n].astype(np.float32)
        return a if len(a) == n else np.concatenate([a, np.zeros((n - len(a), 2), np.float32)])

    return fit(vocals), fit(acc)


def isolated_voice(path: Path | str, start: float, duration: float, cache_dir: Path, *, sr: int,
                   info: dict | None = None) -> np.ndarray:
    """Mono float32 speech of [start, start + duration) in `path` at `sr` (exactly round(duration * sr)
    samples), with the source's music bed removed when there is one. `info` (optional) receives
    {"voice": "isolated"|"original", "bed_db": accompaniment level relative to the voice}."""
    from .mixer import decode

    path = Path(path)
    n = int(round(duration * sr))
    out = cache_dir / "voice" / f"{_key(path, start, duration, sr)}.npy"
    meta = out.with_suffix(".json")
    if out.exists() and meta.exists():
        if info is not None:
            info.update(json.loads(meta.read_text()))
        return np.load(out)
    a = max(0.0, start - PAD_S)
    lead = int(round((start - a) * sr))
    stereo = decode(path, start=a, duration=(start - a) + duration + PAD_S, sr=sr, channels=2)
    if len(stereo) < lead + n:
        stereo = np.concatenate([stereo, np.zeros((lead + n - len(stereo), 2), np.float32)])
    orig = stereo[lead:lead + n].mean(axis=1).astype(np.float32)
    try:
        vocals, acc = separate(stereo, sr)
    except Exception as exc:  # noqa: BLE001 - separation must never block a render
        log.warning("voice isolation failed for %s (%s); original audio kept", path.name, exc)
        return orig
    v, b = vocals[lead:lead + n], acc[lead:lead + n]
    bed = _rms_db(b) - _rms_db(v)
    keep = bed < -BED_QUIET_DB
    mono = orig if keep else v.mean(axis=1).astype(np.float32)
    rec = {"voice": "original" if keep else "isolated", "bed_db": round(bed, 1)}
    out.parent.mkdir(parents=True, exist_ok=True)
    np.save(out, mono)
    meta.write_text(json.dumps(rec))
    if info is not None:
        info.update(rec)
    log.info("voice %s: %s %.2f-%.2f (bed %+.1f dB vs voice)", rec["voice"], path.name, start, start + duration, bed)
    return mono

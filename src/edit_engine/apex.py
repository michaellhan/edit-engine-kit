"""Where the action peaks inside a shot, so the compiler can land that instant on the beat.

Editors cut so a shot's motion apex lands on the music: the punch connecting, the explosion's burst, the jet
passing closest. The compiler used to start every clip at its segment's first frame, so the peak fell
wherever it happened to fall. This measures it deterministically: the mean absolute difference between
consecutive frames of a small grayscale decode at APEX_FPS, lightly smoothed. A peak only counts when it
stands out from the shot's own motion level (PROMINENCE x the median): a steady pan or a static shot has
no apex and keeps its old in-point. Results are cached per segment (source identity + time span).
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .media import require_binary
from .scenes import Segment

log = logging.getLogger(__name__)

APEX_VERSION = 1
APEX_FPS = 15
APEX_W, APEX_H = 96, 64  # aspect is irrelevant to frame-difference energy
PROMINENCE = 1.6  # the peak must be this many times the shot's median motion
MIN_PEAK = 1.5  # mean |diff| in 8-bit levels: below this the "peak" is compression noise


def motion_curve(src: str, t0: float, t1: float) -> tuple[np.ndarray, np.ndarray]:
    """(times, motion): frame-difference energy between consecutive frames of [t0, t1] at APEX_FPS."""
    dur = max(0.0, t1 - t0)
    cmd = [require_binary("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t0):.3f}", "-t", f"{dur:.3f}", "-i", src,
           "-vf", f"fps={APEX_FPS},scale={APEX_W}:{APEX_H}:flags=area,format=gray", "-f", "rawvideo", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=120, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return np.zeros(0), np.zeros(0)
    n_px = APEX_W * APEX_H
    if len(raw) < 2 * n_px:
        return np.zeros(0), np.zeros(0)
    frames = np.frombuffer(raw[:len(raw) // n_px * n_px], np.uint8).reshape(-1, n_px).astype(np.float32)
    motion = np.abs(np.diff(frames, axis=0)).mean(axis=1)
    times = t0 + (np.arange(len(motion)) + 1.0) / APEX_FPS  # diff i is the change arriving at frame i + 1
    return times, motion


def find_apex(times: np.ndarray, motion: np.ndarray) -> float | None:
    """The time of the prominent motion peak, or None for a shot with no single peak."""
    if len(motion) < 4:
        return None
    sm = np.convolve(motion, np.array([0.25, 0.5, 0.25]), mode="same")
    i = int(np.argmax(sm))
    med = float(np.median(sm))
    if sm[i] < MIN_PEAK or sm[i] < PROMINENCE * max(med, 1e-6):
        return None
    return float(times[i])


def _key(seg: Segment) -> str:
    st = Path(seg.source).stat()
    k = f"{APEX_VERSION}|{Path(seg.source).resolve()}|{st.st_size}|{st.st_mtime_ns}|{seg.start:.3f}|{seg.end:.3f}"
    return hashlib.sha1(k.encode()).hexdigest()[:24]


def segment_apex(seg: Segment, cache: Path) -> float | None:
    """The segment's motion apex (source seconds), cached."""
    f = cache / f"{_key(seg)}.json"
    if f.exists():
        try:
            return json.loads(f.read_text())["apex"]
        except (OSError, ValueError, KeyError):
            pass
    apex = find_apex(*motion_curve(seg.source, seg.start, seg.end))
    cache.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"apex": apex}))
    return apex


def motion_apexes(segments: list[Segment], cache: Path, workers: int = 3) -> dict[str, float]:
    """Segment id -> apex time for the segments that have a clear one."""
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda s: segment_apex(s, cache), segments))
    return {s.id: a for s, a in zip(segments, res, strict=True) if a is not None}

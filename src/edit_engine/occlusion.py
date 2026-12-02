"""Where something blocks the lens inside a held shot, so the compiler can end the hold before it.

A crowd shot is clean for three seconds, then a passer-by's out-of-focus jacket fills the frame: the AI edit
held jensen_cnbc_better-ceo to its tail and closed on 1.8 s of orange cloth. Scene detection does not cut
there (the cover slides in over ~0.5 s), and nothing else looked at the frames after the in-point. An
occluder near the lens is out of focus, a different colour from the scene, and one object: inside the 9:16
window the edit shows, a frame counts as covered when, against the frames REF_S before it, its sharpness
(mean |Laplacian|) falls below SOFT x theirs, its colour histogram moves more than SHIFT from theirs and
its colours bunch up (the top three hue/saturation bins gain CONC), for at least MIN_RUN_S. The span starts
LEAD_S before the first covered frame (the shoulder entering) and lasts while the frame stays partly
covered. A pan, a slow change of content, or a jet whose pass motion-blurs the background (its colours
spread rather than bunch) does not qualify; a fade or a dissolve the scene detector missed does, and a hold
should stop before those too. Results are cached per camera shot (source identity + time span + window).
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

OCCL_VERSION = 3
OCCL_FPS = 10
OCCL_W, OCCL_H = 256, 144
SOFT, SHIFT = 0.55, 0.35  # covered: sharpness < SOFT x the frames before AND histogram distance > SHIFT
SOFT_EDGE, SHIFT_EDGE = 0.85, 0.2  # partly covered (the span lasts through these frames)
CONC = 0.08  # the share of the top three hue/saturation bins grows by this much: one object fills the frame
LEAD_S = 0.8  # the cover slides in over the second before it fills the frame
MAX_COVER_S = 4.0  # a longer 'cover' is a change of picture (a fade or dissolve), not a passer-by
MIN_RUN_S = 0.5
REF_S = (0.5, 1.5)  # a frame is judged against the frames 0.5-1.5 s before it
MIN_LEVEL = 3.0  # mean |Laplacian| below this is a flat picture (black, a plain card): nothing to lose


def frame_stats(src: str, t0: float, t1: float, cx: float, portrait: bool) -> tuple[np.ndarray, np.ndarray,
                                                                                   np.ndarray]:
    """(times, sharpness, hue/saturation histograms) of [t0, t1] at OCCL_FPS inside the 9:16 window centred
    on `cx` (the whole frame of a portrait source)."""
    import cv2

    dur = max(0.0, t1 - t0)
    cmd = [require_binary("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t0):.3f}", "-t", f"{dur:.3f}", "-i", src,
           "-vf", f"fps={OCCL_FPS},scale={OCCL_W}:{OCCL_H}:flags=area", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=120, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return np.zeros(0), np.zeros(0), np.zeros((0, 144))
    n_px = OCCL_W * OCCL_H * 3
    frames = np.frombuffer(raw[:len(raw) // n_px * n_px], np.uint8).reshape(-1, OCCL_H, OCCL_W, 3)
    if not portrait:
        cw = round(OCCL_H * 9 / 16)
        x0 = int(np.clip(cx * OCCL_W - cw / 2, 0, OCCL_W - cw))
        frames = frames[:, :, x0:x0 + cw]
    sharp, hists = [], []
    for f in frames:
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        sharp.append(float(np.abs(cv2.Laplacian(g, cv2.CV_32F)).mean()))
        h = cv2.calcHist([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)], [0, 1], None, [18, 8], [0, 180, 0, 256]).ravel()
        hists.append(h / max(1.0, float(h.sum())))
    times = t0 + np.arange(len(sharp)) / OCCL_FPS
    return times, np.array(sharp), np.array(hists).reshape(-1, 144)


def covered_spans(times: np.ndarray, sharp: np.ndarray, hists: np.ndarray) -> list[tuple[float, float]]:
    """Source spans where something blocks the lens (see the module docstring)."""
    n = len(sharp)
    run, r0, r1 = round(MIN_RUN_S * OCCL_FPS), round(REF_S[0] * OCCL_FPS), round(REF_S[1] * OCCL_FPS)
    conc = np.sort(hists, axis=1)[:, ::-1][:, :3].sum(axis=1) if n else np.zeros(0)
    spans: list[tuple[float, float]] = []
    i = r1
    while i + run <= n:
        ref = slice(i - r1, i - r0 + 1)
        level, hist, conc0 = float(np.median(sharp[ref])), hists[ref].mean(axis=0), float(np.median(conc[ref]))
        if level < MIN_LEVEL:
            i += 1
            continue
        dist = 0.5 * np.abs(hists - hist).sum(axis=1)
        core = (sharp < SOFT * level) & (dist > SHIFT) & (conc > conc0 + CONC)
        if not core[i:i + run].all():
            i += 1
            continue
        b = i + run
        while b < n and sharp[b] < SOFT_EDGE * level and dist[b] > SHIFT_EDGE:
            b += 1
        t_end = float(times[b]) if b < n else float(times[-1]) + 1 / OCCL_FPS
        spans.append((round(max(float(times[0]), float(times[i]) - LEAD_S), 3), round(t_end, 3)))
        i = b + r1  # judge what follows against frames after the cover
    return spans


def _key(src: str, t0: float, t1: float, cx: float) -> str:
    st = Path(src).stat()
    k = f"{OCCL_VERSION}|{Path(src).resolve()}|{st.st_size}|{st.st_mtime_ns}|{t0:.3f}|{t1:.3f}|{cx:.2f}"
    return hashlib.sha1(k.encode()).hexdigest()[:24]


def shot_covered(shot: list[Segment], cache: Path) -> list[tuple[float, float]]:
    """Covered spans of one camera shot (its segments), cached."""
    src = shot[0].source
    t0, t1 = min(s.start for s in shot), max(s.end for s in shot)
    cx = round(float(np.median([s.subject_x for s in shot])), 2)
    portrait = bool(shot[0].src_width and shot[0].src_height and shot[0].src_height >= shot[0].src_width)
    f = cache / f"{_key(src, t0, t1, cx)}.json"
    if f.exists():
        try:
            return [tuple(s) for s in json.loads(f.read_text())["covered"]]
        except (OSError, ValueError, KeyError):
            pass
    spans = covered_spans(*frame_stats(src, t0, t1, cx, portrait))
    cache.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"covered": spans}))
    return spans


def occlusions(segments: list[Segment], all_segments: list[Segment], cache: Path,
               workers: int = 3) -> dict[str, list[list[float]]]:
    """Source path -> covered spans, measured over the whole camera shot of each of `segments`."""
    shots: dict[tuple[str, int], list[Segment]] = {}
    want = {(s.source, s.shot_index) for s in segments}
    for s in all_segments:
        if (s.source, s.shot_index) in want:
            shots.setdefault((s.source, s.shot_index), []).append(s)
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda sh: shot_covered(sh, cache), shots.values()))
    out: dict[str, list[list[float]]] = {}
    for (src, _), spans in zip(shots, res, strict=True):
        if spans:
            out.setdefault(src, []).extend([list(s) for s in spans])
            log.info("occlusion: %s covered at %s", Path(src).name, ", ".join(f"{a:.1f}-{b:.1f}s" for a, b in spans))
    return {k: sorted(v) for k, v in out.items()}

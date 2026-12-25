"""Subject tracking for vertical reframing: where should a 9:16 window sit in a landscape shot, over time?

* Faces come from OpenCV's YuNet detector (`cv2.FaceDetectorYN`; the ONNX model is downloaded once into
  `work/models/`). The primary subject is the most persistent, largest face track.
* Without a face the target is a saliency (spectral residual) + motion centroid, or the segment's static
  subject point.
* The raw target is turned into a camera path the way an operator would frame it: a dead zone (no move while
  the subject stays near the centre), eased catch-up when it leaves, no jitter, no overshoot. Talking heads
  get a zoom that frames the face at a pleasing size with the eyes near the upper third.

A track is a list of samples `[t_source_s, cx, cy, zoom]`: (cx, cy) is the normalised point the renderer puts
at the CENTRE of the 9:16 crop (clamped to the frame), zoom >= 1 tightens the crop (1 = the largest 9:16
window of the source). This is exactly `ClipSource.track`; `cliprender.py` interpolates it (PCHIP).

`crop_check` flags crops that would look broken (cut faces, tiny faces, too much upscaling, cut text/UI).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import threading
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d, median_filter

from .config import get_settings
from .media import probe_video, require_binary

log = logging.getLogger(__name__)

TRACK_VERSION = 11  # 3: face 0.28 of the crop; 4: semantic subject box steers non-face crops; 6-9: anchored star face;
# 10: wider crops, faces centred (user rule 2026-11-29: "just feels overzoomed", "faces not fully centered")
# 11: face 0.18 of the crop (2026-11-30, five notes: "too zoomed in on his face not enough on what's around")
YUNET_FILE = "face_detection_yunet_2023mar.onnx"
YUNET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
             "face_detection_yunet_2023mar.onnx")
DETECT_WIDTH = 960  # detection runs on frames scaled to this width (faces down to ~15 px at 1080p wide shots)
# talking heads: face width / crop width. A medium close-up (shoulders, hands) so a push-in can tighten;
# 0.38 opened on a tight face (user: "zoomed in on karp's face from the start clip for some reason")
FACE_FRAC_TARGET = 0.18  # face width / crop width: a whole face with its shoulders and surroundings, never just a face
MAX_UPSCALE = 2.0  # never zoom so far that output px / source px exceeds this
MAX_UPSCALE_FACE = 2.2  # talking heads may zoom a little further than a generic crop, never into a tight close-up
DEAD_ZONE_X = 0.07  # dead-zone half width, fraction of the crop width (small: faces stay centred)
DEAD_ZONE_Y = 0.08  # ... and of the crop height
SMOOTH_S = 0.35  # gaussian smoothing of the camera path (seconds)

# A detector maps a BGR frame to an (N, 15) array in YuNet's layout: x, y, w, h (px), 5 landmarks
# (right eye, left eye, nose, right mouth corner, left mouth corner; x, y each), score.
Detector = Callable[[np.ndarray], np.ndarray]


# ----------------------------------------------------------------------------------------------- geometry


def base_crop(src_w: int, src_h: int, out_w: int, out_h: int) -> tuple[int, int]:
    """Largest out_w:out_h window of the source (even px) -- the crop at zoom 1 (same as prep.crop_box)."""
    target = out_w / out_h
    if src_w / src_h > target:
        ch = src_h - src_h % 2
        return int(round(ch * target / 2)) * 2, ch
    cw = src_w - src_w % 2
    return cw, min(int(round(cw / target / 2)) * 2, src_h - src_h % 2)


MAX_BUG_ZOOM = 1.21  # (was 1.3; just clears a standard bottom scorebug band at 0.83) most a crop zooms in to keep a scorebug / bottom banner out of frame


def crop_rect(src_w: int, src_h: int, out_w: int, out_h: int, cx, cy, zoom, bottom: float | None = None):
    """9:16 crop (x, y, w, h) in source px (floats; arrays broadcast) centred on normalised (cx, cy) at
    `zoom` (clamped to >= 1), shifted to stay inside the frame. `bottom` (0-1): the crop's lower edge stays
    above this line (a scorebug band), zooming in as far as MAX_BUG_ZOOM to make room."""
    cw0, ch0 = base_crop(src_w, src_h, out_w, out_h)
    z = np.maximum(np.asarray(zoom, dtype=float), 1.0)
    floor_y = float(src_h)
    if bottom is not None and 0.0 < bottom < 1.0:
        floor_y = bottom * src_h
        z = np.maximum(z, min(MAX_BUG_ZOOM, ch0 / floor_y))
    w, h = cw0 / z, ch0 / z
    x = np.clip(np.asarray(cx, dtype=float) * src_w - w / 2, 0, src_w - w)
    y = np.clip(np.asarray(cy, dtype=float) * src_h - h / 2, 0, np.maximum(0.0, np.minimum(src_h, floor_y) - h))
    return x, y, w, h


def interp_track(track: Sequence[Sequence[float]], t) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(cx, cy, zoom) of a track at source times `t` (PCHIP: smooth, never overshoots the samples; held
    beyond the first/last sample)."""
    arr = np.asarray(track, dtype=float).reshape(-1, 4)
    arr = arr[np.argsort(arr[:, 0], kind="stable")]
    _, keep = np.unique(arr[:, 0], return_index=True)
    arr = arr[keep]
    t = np.atleast_1d(np.asarray(t, dtype=float))
    if len(arr) == 1:
        return tuple(np.full_like(t, arr[0, i]) for i in (1, 2, 3))  # type: ignore[return-value]
    tc = np.clip(t, arr[0, 0], arr[-1, 0])
    if len(arr) == 2:
        return tuple(np.interp(tc, arr[:, 0], arr[:, i]) for i in (1, 2, 3))  # type: ignore[return-value]
    return tuple(PchipInterpolator(arr[:, 0], arr[:, i])(tc) for i in (1, 2, 3))  # type: ignore[return-value]


def max_zoom(src_w: int, src_h: int, out_w: int, out_h: int, max_upscale: float = MAX_UPSCALE) -> float:
    """Tightest zoom that keeps output px / source px <= max_upscale (>= 1: zoom 1 is always allowed)."""
    _, ch0 = base_crop(src_w, src_h, out_w, out_h)
    return max(1.0, max_upscale * ch0 / out_h)


# ----------------------------------------------------------------------------------------------- detection

_yunet_lock = threading.Lock()
_yunet_path_ok: Path | None = None


def yunet_model_path(download: bool = True) -> Path | None:
    """Path of the YuNet ONNX model in work/models/, downloading it on first use. None if unavailable."""
    global _yunet_path_ok
    if _yunet_path_ok is not None:
        return _yunet_path_ok
    path = get_settings().work_dir / "models" / YUNET_FILE
    with _yunet_lock:
        if not path.exists() and download:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".part")
                with urllib.request.urlopen(YUNET_URL, timeout=30) as r:  # noqa: S310 (fixed https URL)
                    tmp.write_bytes(r.read())
                tmp.replace(path)
                log.info("downloaded YuNet face model to %s", path)
            except Exception as exc:  # offline: tracking falls back to saliency
                log.warning("could not download the YuNet face model (%s)", exc)
                return None
        if not path.exists() or path.stat().st_size < 100_000:
            return None
        _yunet_path_ok = path
    return path


class YuNet:
    """Thread-local-free wrapper: create one per thread (cv2 detectors are not thread safe)."""

    def __init__(self, model: Path, score: float = 0.7):
        self.det = cv2.FaceDetectorYN.create(str(model), "", (320, 320), score, 0.3, 50)
        self.size: tuple[int, int] | None = None

    def __call__(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        if self.size != (w, h):
            self.det.setInputSize((w, h))
            self.size = (w, h)
        _, faces = self.det.detect(frame)
        return np.zeros((0, 15), np.float32) if faces is None else faces


def yunet_detector() -> Detector | None:
    model = yunet_model_path()
    if model is None:
        return None
    try:
        return YuNet(model)
    except cv2.error as exc:
        log.warning("YuNet failed to load (%s)", exc)
        return None


def read_frames(path: str | Path, start: float, end: float, fps: float, width: int) -> tuple[np.ndarray, list]:
    """Frames of [start, end] sampled at `fps`, scaled to `width` (BGR uint8). Returns (times, frames)."""
    info = probe_video(Path(path))
    w = min(width, info.width) // 2 * 2
    h = int(round(info.height * w / info.width / 2)) * 2
    dur = max(1.0 / fps, end - start)
    cmd = [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-threads", "2",
           "-ss", f"{max(0.0, start):.4f}", "-i", str(path), "-t", f"{dur + 0.5 / fps:.4f}", "-an", "-sn",
           "-vf", f"fps={fps},scale={w}:{h}:flags=area,format=bgr24", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=False).stdout
    n = len(raw) // (w * h * 3)
    n = min(n, int(np.floor(dur * fps + 1e-6)) + 1)
    frames = [np.frombuffer(raw, np.uint8, w * h * 3, i * w * h * 3).reshape(h, w, 3) for i in range(n)]
    return np.array([start + i / fps for i in range(n)]), frames


def _anchored_face(tracks: list[dict[int, np.ndarray]], times: Sequence[float], box: Sequence[float], t: float,
                   fw: int, fh: int, near: int = 2) -> dict[int, np.ndarray] | None:
    """The face track whose face, at the sample nearest `t`, sits where the head of the person in `box` is (top
    centre of the box), or None if no face is there: a teammate's face lower in a loose box is not the star."""
    i0 = int(np.argmin(np.abs(np.asarray(times, dtype=float) - t)))
    x0, y0, x1, y1 = (float(v) for v in box)
    bw, bh = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
    hx, hy = (x0 + x1) / 2, y0 + 0.15 * bh
    best, best_d = None, 1e9
    for tr in tracks:
        ks = [k for k in tr if abs(k - i0) <= near]
        if not ks:
            continue
        f = tr[min(ks, key=lambda k: abs(k - i0))]
        cx, cy = (f[0] + f[2] / 2) / fw, (f[1] + f[3] / 2) / fh
        if abs(cx - hx) > 0.2 * bw or not (y0 - 0.05 <= cy <= y0 + 0.4 * bh) or f[3] / fh < 0.06 * bh:
            continue  # not the head of that person: another face in a loose box (the star's own face may be
            # turned away), or a crowd face far too small for a person this tall
        d = abs(cx - hx) / bw + abs(cy - hy) / bh
        if d < best_d:
            best, best_d = tr, d
    return best


def _link_faces(dets: list[np.ndarray]) -> list[dict[int, np.ndarray]]:
    """Greedy frame-to-frame linking of face detections into tracks ({sample index: detection row})."""
    tracks: list[dict[int, np.ndarray]] = []
    for i, faces in enumerate(dets):
        used: set[int] = set()
        for f in sorted(faces, key=lambda r: -r[14]):
            best, best_d = None, 1e9
            cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
            for k, tr in enumerate(tracks):
                if k in used:
                    continue
                last_i = max(tr)
                if i - last_i > 6:  # lost for > ~1 s at 5 fps
                    continue
                g = tr[last_i]
                d = np.hypot(cx - (g[0] + g[2] / 2), cy - (g[1] + g[3] / 2)) / max(g[2], 1.0)
                if d < 0.8 and abs(np.log(max(f[2], 1) / max(g[2], 1))) < 0.5 and d < best_d:
                    best, best_d = k, d
            if best is None:
                tracks.append({i: f})
                used.add(len(tracks) - 1)
            else:
                tracks[best][i] = f
                used.add(best)
    return tracks


# ----------------------------------------------------------------------------------------------- saliency


def _spectral_saliency(gray: np.ndarray) -> np.ndarray:
    """Spectral-residual saliency (Hou & Zhang 2007) on a small grey image, normalised to [0, 1]."""
    img = gray.astype(np.float32)
    f = np.fft.fft2(img)
    amp = np.log(np.abs(f) + 1e-6)
    resid = amp - cv2.blur(amp, (3, 3))
    sal = np.abs(np.fft.ifft2(np.exp(resid + 1j * np.angle(f)))) ** 2
    sal = cv2.GaussianBlur(sal.astype(np.float32), (0, 0), 2.5)
    return sal / max(float(sal.max()), 1e-9)


def _salient_points(frames: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Per frame (cx, cy) normalised centroid of saliency + motion, and a confidence in [0, 1]."""
    pts = np.full((len(frames), 2), 0.5)
    conf = np.zeros(len(frames))
    prev = None
    for i, fr in enumerate(frames):
        h, w = fr.shape[:2]
        sw = 96
        sh = max(8, int(round(h * sw / w)))
        g = cv2.resize(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), (sw, sh), interpolation=cv2.INTER_AREA)
        m = _spectral_saliency(g)
        if prev is not None:
            mot = cv2.GaussianBlur(np.abs(g.astype(np.float32) - prev), (0, 0), 2.0)
            if mot.max() > 6.0:  # real motion (not codec noise)
                m = m + 2.0 * mot / mot.max()
        prev = g.astype(np.float32)
        thr = np.quantile(m, 0.92)
        wgt = np.where(m >= thr, m - thr, 0.0) ** 2
        tot = wgt.sum()
        if tot <= 0:
            continue
        ys, xs = np.mgrid[0:sh, 0:sw]
        pts[i] = ((xs * wgt).sum() / tot + 0.5) / sw, ((ys * wgt).sum() / tot + 0.5) / sh
        # Confidence: how compact the salient mass is (spread relative to the frame).
        spread = np.sqrt((((xs + 0.5) / sw - pts[i, 0]) ** 2 * wgt).sum() / tot
                         + (((ys + 0.5) / sh - pts[i, 1]) ** 2 * wgt).sum() / tot)
        conf[i] = float(np.clip(1.0 - spread / 0.3, 0.0, 1.0))
    return pts, conf


# ----------------------------------------------------------------------------------------------- camera path


def _follow(x: np.ndarray, dz: float, init: float) -> np.ndarray:
    out = np.empty_like(x)
    c = init
    for i, v in enumerate(x):
        if v - c > dz:
            c = v - dz
        elif c - v > dz:
            c = v + dz
        out[i] = c
    return out


def camera_path(target: np.ndarray, dead_zone: float, rate: float, lo: float, hi: float,
                smooth_s: float = SMOOTH_S) -> np.ndarray:
    """Operator-style camera path for one axis (normalised). The camera holds still while the target stays
    within +-dead_zone of it, follows when it leaves (forward and backward dead-zone followers averaged, so
    there is no lag and the target never leaves the zone), then a zero-phase gaussian eases starts and stops.
    Both steps are variation-diminishing: no jitter inside the zone and no overshoot."""
    x = np.asarray(target, dtype=float)
    if len(x) == 0:
        return x
    if lo > hi:
        lo = hi = 0.5 * (lo + hi)
    if len(x) >= 3:
        x = median_filter(x, size=3, mode="nearest")
    # Start each follower in its steady state: mirror the other direction's offset at that end, so a subject
    # already moving at the clip start/end is centred instead of trailing by the dead zone.
    # A subject that stays inside a dead zone around its median over the first/last second starts/ends on
    # that median (a still camera).
    k = max(1, min(len(x), int(round(rate))))
    f0 = _follow(x, dead_zone, float(x[0]))
    b0 = _follow(x[::-1], dead_zone, float(x[-1]))[::-1]
    init_f = float(np.clip(2 * x[0] - b0[0], x[0] - dead_zone, x[0] + dead_zone))
    init_b = float(np.clip(2 * x[-1] - f0[-1], x[-1] - dead_zone, x[-1] + dead_zone))
    med_f, med_b = float(np.median(x[:k])), float(np.median(x[-k:]))
    if np.abs(x[:k] - med_f).max() <= dead_zone:
        init_f = med_f
    if np.abs(x[-k:] - med_b).max() <= dead_zone:
        init_b = med_b
    cam = 0.5 * (_follow(x, dead_zone, init_f) + _follow(x[::-1], dead_zone, init_b)[::-1])
    cam = np.clip(cam, lo, hi)
    if len(cam) >= 3 and smooth_s > 0:
        # Point-reflect at both ends (keeps a moving subject's trend instead of bending the path back
        # toward the interior, as a plain 'nearest' boundary would); holds stay exactly constant.
        sig = smooth_s * rate
        p = min(len(cam) - 1, int(np.ceil(3 * sig)))
        ext = np.concatenate([2 * cam[0] - cam[p:0:-1], cam, 2 * cam[-1] - cam[-2:-p - 2:-1]])
        cam = gaussian_filter1d(ext, sig, mode="nearest")[p:p + len(cam)]
    return np.clip(cam, lo, hi)


# ----------------------------------------------------------------------------------------------- track


@dataclass
class SubjectTrack:
    samples: list[list[float]]  # [t_source_s, cx, cy, zoom] -> ClipSource.track
    faces: list[list[float]] = field(default_factory=list)  # [t, x0, y0, x1, y1] primary face, normalised
    kind: str = "default"  # face | salient | default
    quality: dict = field(default_factory=dict)
    src_w: int = 0
    src_h: int = 0
    start: float = 0.0
    end: float = 0.0

    @property
    def track(self) -> list[list[float]]:
        return [list(s) for s in self.samples]

    @property
    def zoom(self) -> float:
        return float(self.samples[0][3]) if self.samples else 1.0

    @property
    def flags(self) -> list[str]:
        return list(self.quality.get("flags", []))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> SubjectTrack:
        return cls(**d)


_flight_guard = threading.Lock()
_flights: dict[str, threading.Lock] = {}


def _single_flight(key: str) -> threading.Lock:
    """The lock of one cache entry: threads asking for the same entry wait for the first to compute it, then read
    it from the cache (create frames shots in parallel, and every quote of an interview shares its letterbox area)."""
    with _flight_guard:
        return _flights.setdefault(key, threading.Lock())


def _write_atomic(path: Path, text: str) -> None:
    """A cache entry another thread may be reading (create frames shots in parallel): never half-written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def _track_key(path: Path, start: float, end: float, fps_sample: float, out_w: int, out_h: int,
               default_xy: tuple[float, float], prefer: list | None, prefer_t: float | None = None) -> str:
    st = path.stat()
    parts = [TRACK_VERSION, str(path.resolve()), st.st_size, st.st_mtime_ns, round(start, 3),
             round(end, 3), fps_sample, out_w, out_h, [round(v, 4) for v in default_xy], prefer]
    if prefer_t is not None:  # appended only when set: tracks cached without it keep their keys
        parts.append(round(prefer_t, 3))
    raw = json.dumps(parts)
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def subject_track(
    path: str | Path,
    start: float,
    end: float,
    *,
    fps_sample: float = 5,
    cache_dir: Path | None = None,
    out_w: int = 1080,
    out_h: int = 1920,
    default_xy: tuple[float, float] = (0.5, 0.5),
    detector: Detector | None = None,
    prefer_box: Sequence[float] | None = None,
    prefer_t: float | None = None,
) -> SubjectTrack:
    """Track the primary subject of source [start, end] and return an operator-smoothed 9:16 camera path.

    `default_xy` (e.g. the segment's subject_x/subject_y) is used when there is neither a face nor a clear
    salient region. `prefer_box` ([x0, y0, x1, y1] normalised, e.g. a Gemini subject box) makes the face
    track that sits in it the primary subject (two-shots: pick the speaker you want). `prefer_t` (source time
    the box was seen at) marks it as a person box: the face nearest its head at that moment is the subject,
    even when a bigger face shares the box (NBA: Wembanyama's box also held a Timberwolf's face, and the
    ending followed the Timberwolf for 2 s). `detector` overrides
    YuNet (tests). Results are cached in `cache_dir` per source identity (path, size, mtime) + span +
    settings."""
    kw = dict(fps_sample=fps_sample, cache_dir=cache_dir, out_w=out_w, out_h=out_h, default_xy=default_xy,
              detector=detector, prefer_box=prefer_box, prefer_t=prefer_t)
    if cache_dir is None or detector is not None:
        return _subject_track(path, start, end, **kw)
    key = _track_key(Path(path), start, end, fps_sample, out_w, out_h, default_xy,
                     [round(float(v), 4) for v in prefer_box] if prefer_box is not None else None, prefer_t)
    with _single_flight(key):  # the same track asked for twice at once is computed once
        return _subject_track(path, start, end, **kw)


def _subject_track(
    path: str | Path,
    start: float,
    end: float,
    *,
    fps_sample: float = 5,
    cache_dir: Path | None = None,
    out_w: int = 1080,
    out_h: int = 1920,
    default_xy: tuple[float, float] = (0.5, 0.5),
    detector: Detector | None = None,
    prefer_box: Sequence[float] | None = None,
    prefer_t: float | None = None,
) -> SubjectTrack:
    """subject_track without the single-flight lock."""
    path = Path(path)
    cache = None
    if cache_dir is not None and detector is None:
        key = _track_key(path, start, end, fps_sample, out_w, out_h, default_xy,
                         [round(float(v), 4) for v in prefer_box] if prefer_box is not None else None, prefer_t)
        cache = Path(cache_dir) / f"track-{key}.json"
        if cache.exists():
            try:
                return SubjectTrack.from_dict(json.loads(cache.read_text()))
            except (ValueError, TypeError):
                pass
    info = probe_video(path)
    W, H = info.width, info.height
    times, frames = read_frames(path, start, end, fps_sample, DETECT_WIDTH)
    if not frames:
        tr = SubjectTrack([[start, default_xy[0], default_xy[1], 1.0]], kind="default", src_w=W, src_h=H,
                          start=start, end=end, quality={"samples": 0, "flags": []})
        return tr
    fh, fw = frames[0].shape[:2]
    det = detector if detector is not None else yunet_detector()
    dets = [det(f) if det is not None else np.zeros((0, 15), np.float32) for f in frames]
    n = len(frames)
    cw0, ch0 = base_crop(W, H, out_w, out_h)
    zmax = max_zoom(W, H, out_w, out_h)
    max_faces = max((len(d) for d in dets), default=0)

    tracks = _link_faces(dets)
    primary, anchored = None, False
    if tracks:
        def score(tr: dict[int, np.ndarray]) -> float:
            sizes = [np.sqrt(f[2] * f[3]) / fw for f in tr.values()]
            cent = np.mean([1.0 - abs((f[0] + f[2] / 2) / fw - 0.5) for f in tr.values()])
            sc = len(tr) * float(np.mean(sizes)) * float(np.mean([f[14] for f in tr.values()])) * (0.7 + 0.3 * cent)
            if prefer_box is not None:
                px0, py0, px1, py1 = prefer_box
                inside = np.mean([px0 <= (f[0] + f[2] / 2) / fw <= px1 and py0 <= (f[1] + f[3] / 2) / fh <= py1
                                  for f in tr.values()])
                sc *= 1.0 + 20.0 * float(inside)
            return sc

        primary = _anchored_face(tracks, times, prefer_box, prefer_t, fw, fh) if prefer_t is not None \
            and prefer_box is not None else None
        anchored = primary is not None
        if primary is None:
            primary = max(tracks, key=score)
    face_ratio = len(primary) / n if primary else 0.0
    # the star's close-up face, seen where Gemini saw the star, is followed even if it is in only part of the
    # span (a missed camera cut: a wide play then the close-up celebration); elsewhere its nearest position
    # holds. A small, sparsely detected face (mid-dunk, a fast pan) is not: zooming on it loses the action.
    close = anchored and len(primary) >= 3 and float(np.median([f[3] for f in primary.values()])) / fh >= 0.12
    min_ratio = 0.1 if close else 0.3

    faces: list[list[float]] = []
    quality: dict = {"samples": n, "max_faces": int(max_faces), "face_ratio": round(face_ratio, 3)}
    if primary is not None and face_ratio >= min_ratio and len(primary) >= min(2, n):
        kind = "face"
        idx = np.array(sorted(primary))
        rows = np.array([primary[i] for i in idx])
        fx = (rows[:, 0] + rows[:, 2] / 2) / fw
        fwid = rows[:, 2] / fw
        eyes_y = (rows[:, 5] + rows[:, 7]) / 2 / fh
        fx_all = np.interp(np.arange(n), idx, fx)
        eyes_all = np.interp(np.arange(n), idx, eyes_y)
        face_w_n = float(np.median(fwid))  # normalised to source width
        zmax = max(zmax, max_zoom(W, H, out_w, out_h, MAX_UPSCALE_FACE))
        zoom = float(np.clip(FACE_FRAC_TARGET * cw0 / max(face_w_n * W, 1.0), 1.0, zmax))
        zoom = float(np.floor(zoom * 50) / 50)
        cw_n, ch_n = cw0 / zoom / W, ch0 / zoom / H
        tx, ty = fx_all, eyes_all + ch_n / 6  # eyes on the upper third of the crop
        dzx = min(DEAD_ZONE_X * cw_n, max(0.0, 0.5 * (cw_n - face_w_n) * 0.6))
        for i, r in zip(idx, rows, strict=True):
            faces.append([round(float(times[i]), 4), round(float(r[0] / fw), 4), round(float(r[1] / fh), 4),
                          round(float((r[0] + r[2]) / fw), 4), round(float((r[1] + r[3]) / fh), 4)])
        quality["face_w"] = round(face_w_n, 4)
        quality["face_frac"] = round(face_w_n * W / (cw0 / zoom), 3)
    else:
        pts, conf = _salient_points(frames)
        c = float(np.mean(conf))
        zoom = 1.0
        cw_n, ch_n = cw0 / W, ch0 / H
        dzx = DEAD_ZONE_X * cw_n * 1.5  # looser for saliency: it is noisier than faces
        if prefer_box is not None:  # a semantic subject box (Gemini): saliency inside it counts fully
            bx0, by0, bx1, by1 = (float(v) for v in prefer_box)
            m = 0.05
            inside = ((pts[:, 0] >= bx0 - m) & (pts[:, 0] <= bx1 + m) & (pts[:, 1] >= by0 - m) & (pts[:, 1] <= by1 + m))
            # The box is one sampled moment: a jet flying in is outside it at first. A compact salient region
            # outside still counts at 3/4 weight (followed), diffuse clutter outside falls to the default.
            conf = np.where(inside, conf, 0.75 * conf)
            c = max(c, 0.35)  # the box itself is a confident subject location
            quality["subject_box"] = [round(v, 3) for v in (bx0, by0, bx1, by1)]
        if c >= 0.35:
            kind = "salient"
            a = np.clip((conf - 0.15) / 0.3, 0.0, 1.0)[:, None]  # trust compact salient regions fully
            sure = a[:, 0] >= 0.5
            if sure.sum() >= max(2, n // 2):  # a weak frame holds the subject's nearest sure position
                fill = np.column_stack([np.interp(np.arange(n), np.flatnonzero(sure), pts[sure, k]) for k in (0, 1)])
            else:
                fill = np.broadcast_to(np.array(default_xy, dtype=float), (n, 2))
            blend = a * pts + (1 - a) * fill
            tx, ty = blend[:, 0], blend[:, 1]
        else:
            kind = "default"
            tx, ty = np.full(n, default_xy[0]), np.full(n, default_xy[1])
        quality["saliency_conf"] = round(c, 3)
    dzy = DEAD_ZONE_Y * ch_n
    cam_x = camera_path(tx, dzx, fps_sample, cw_n / 2, 1 - cw_n / 2)
    cam_y = camera_path(ty, dzy, fps_sample, ch_n / 2, 1 - ch_n / 2)
    samples = [[round(float(t), 4), round(float(x), 5), round(float(y), 5), round(zoom, 3)]
               for t, x, y in zip(times, cam_x, cam_y, strict=True)]
    quality.update(zoom=round(zoom, 3), zmax=round(zmax, 3), upscale=round(out_h / (ch0 / zoom), 3),
                   motion=round(float(np.abs(np.diff(cam_x)).sum() * W / cw0), 3) if n > 1 else 0.0)
    tr = SubjectTrack(samples, faces, kind, quality, W, H, start, end)
    tr.quality["flags"] = crop_check(tr, faces, src_w=W, src_h=H, out_w=out_w, out_h=out_h,
                                     max_upscale=MAX_UPSCALE_FACE if kind == "face" else MAX_UPSCALE)
    if cache is not None:
        _write_atomic(cache, json.dumps(tr.to_dict()))
    return tr


# ----------------------------------------------------------------------------------------------- action

MAX_UPSCALE_ACTION = 1.9  # sports (user rule 2026-11-29: "awful zooming"): the player and the play stay whole
ACTION_MARGIN_X, ACTION_MARGIN_Y = 1.5, 1.35  # crop size / action box size at the fitted zoom


def action_track(boxes: Sequence[tuple[float, Sequence[float]]], start: float, end: float, *, src_w: int,
                 src_h: int, out_w: int = 1080, out_h: int = 1920, fps_sample: float = 5) -> SubjectTrack:
    """Camera path that keeps a located ACTION box (Gemini, at a few source times inside the span a clip really
    plays) in a 9:16 crop: the centre follows the box between its sample times (held before the first and
    after the last), one zoom per clip frames the box with a margin (median over samples, so the crop never
    pumps), capped by MAX_UPSCALE_ACTION. Operator smoothing as for faces (dead zone, eased).

    NBA (user: "the clip zoom is weird not focused on the action at all"): saliency followed crowds and LED
    boards and the star box was one frame at the segment's midpoint, often seconds away from the moment used."""
    pts = sorted((float(t), [float(v) for v in b]) for t, b in boxes)
    cw0, ch0 = base_crop(src_w, src_h, out_w, out_h)
    zmax = max_zoom(src_w, src_h, out_w, out_h, MAX_UPSCALE_ACTION)
    fits = [min(cw0 / max((b[2] - b[0]) * src_w * ACTION_MARGIN_X, 1.0),
                ch0 / max((b[3] - b[1]) * src_h * ACTION_MARGIN_Y, 1.0)) for _, b in pts]
    zoom = float(np.floor(float(np.clip(np.median(fits), 1.0, zmax)) * 50) / 50)
    n = max(2, int(np.ceil((end - start) * fps_sample)) + 1)
    times = np.linspace(start, end, n)
    bt = np.array([t for t, _ in pts])
    cx = np.array([(b[0] + b[2]) / 2 for _, b in pts])
    cy = np.array([(b[1] + b[3]) / 2 for _, b in pts])
    # a tall (person) box: keep the head in -- the centre may not sit lower than the box top + half the crop
    cw_n, ch_n = cw0 / zoom / src_w, ch0 / zoom / src_h
    tops = np.array([b[1] for _, b in pts])
    cy = np.minimum(cy, tops + ch_n / 2 - 0.02)
    tx, ty = np.interp(times, bt, cx), np.interp(times, bt, cy)
    cam_x = camera_path(tx, DEAD_ZONE_X * cw_n, fps_sample, cw_n / 2, 1 - cw_n / 2)
    cam_y = camera_path(ty, DEAD_ZONE_Y * ch_n, fps_sample, ch_n / 2, 1 - ch_n / 2)
    samples = [[round(float(t), 4), round(float(x), 5), round(float(y), 5), round(zoom, 3)]
               for t, x, y in zip(times, cam_x, cam_y, strict=True)]
    quality = {"samples": len(pts), "zoom": round(zoom, 3), "zmax": round(zmax, 3),
               "upscale": round(out_h / (ch0 / zoom), 3), "action_boxes": [[round(t, 3), *b] for t, b in pts]}
    tr = SubjectTrack(samples, [], "action", quality, src_w, src_h, start, end)
    tr.quality["flags"] = crop_check(tr, src_w=src_w, src_h=src_h, out_w=out_w, out_h=out_h,
                                     max_upscale=MAX_UPSCALE_ACTION)
    return tr


def face_in_action(tr: SubjectTrack, boxes: Sequence[tuple[float, Sequence[float]]], margin: float = 0.04) -> bool:
    """A face track is kept over the action track only when its face sits inside the located action (a
    celebration close-up of the right person), not a fan, a teammate's hair or a blurry foreground head."""
    if tr.kind != "face" or not tr.faces or not boxes:
        return False
    hits = []
    for t, b in boxes:
        f = min(tr.faces, key=lambda r: abs(r[0] - t))
        fx, fy = (f[1] + f[3]) / 2, (f[2] + f[4]) / 2
        hits.append(b[0] - margin <= fx <= b[2] + margin and b[1] - margin <= fy <= b[3] + margin)
    return float(np.mean(hits)) >= 0.5


# ----------------------------------------------------------------------------------------------- crop check


def crop_check(
    crop,
    faces: Sequence[Sequence[float]] = (),
    *,
    src_w: int,
    src_h: int,
    out_w: int = 1080,
    out_h: int = 1920,
    text_boxes: Sequence[Sequence[float]] = (),
    max_upscale: float = MAX_UPSCALE,
    min_face_frac: float = 0.12,
    tolerance: float = 0.08,
) -> list[str]:
    """Problems with a 9:16 crop. `crop` is a SubjectTrack, a track (list of [t, cx, cy, zoom]) or a static
    crop (w, h, x, y) in source px (prep.crop_box). `faces` are [t, x0, y0, x1, y1] or [x0, y0, x1, y1]
    normalised boxes (a static crop ignores t); `text_boxes` are [x0, y0, x1, y1] normalised text/UI regions.

    Flags: `face_cut` (some face box sticks out of the crop by more than `tolerance` of its size),
    `face_tiny` (median face narrower than `min_face_frac` of the crop width), `upscale_too_high` (output
    px per source px above `max_upscale` at the tightest zoom), `text_cut` (a text/UI box partly, not wholly,
    inside the crop: readable text would be chopped -- prefer layout fitBlur)."""
    if isinstance(crop, SubjectTrack):
        crop = crop.samples
    static = (isinstance(crop, tuple | list) and len(crop) == 4
              and not isinstance(crop[0], list | tuple | np.ndarray))
    flags: list[str] = []

    def rect_at(t: float | None):
        if static:
            w, h, x, y = crop
            return float(x), float(y), float(w), float(h)
        cx, cy, z = interp_track(crop, t if t is not None else 0.0)
        x, y, w, h = crop_rect(src_w, src_h, out_w, out_h, cx[0], cy[0], z[0])
        return float(x), float(y), float(w), float(h)

    if static:
        min_h = float(crop[1])
    else:
        zs = np.asarray(crop, dtype=float).reshape(-1, 4)[:, 3]
        _, ch0 = base_crop(src_w, src_h, out_w, out_h)
        min_h = ch0 / max(1.0, float(zs.max()))
    if out_h / max(min_h, 1.0) > max_upscale + 1e-6:
        flags.append("upscale_too_high")

    cut = False
    fracs = []
    for f in faces:
        t, box = (f[0], f[1:5]) if len(f) >= 5 else (None, f[:4])
        x, y, w, h = rect_at(t)
        bx0, by0, bx1, by1 = box[0] * src_w, box[1] * src_h, box[2] * src_w, box[3] * src_h
        fw_, fh_ = max(bx1 - bx0, 1.0), max(by1 - by0, 1.0)
        over_x = max(0.0, x - bx0) + max(0.0, bx1 - (x + w))
        over_y = max(0.0, y - by0) + max(0.0, by1 - (y + h))
        if over_x > tolerance * fw_ or over_y > tolerance * fh_:
            cut = True
        fracs.append(fw_ / w)
    if cut:
        flags.append("face_cut")
    if fracs and float(np.median(fracs)) < min_face_frac:
        flags.append("face_tiny")

    if text_boxes:
        times = [None] if static else list(np.asarray(crop, dtype=float).reshape(-1, 4)[:, 0])
        hit = False
        for t in times:
            x, y, w, h = rect_at(t)
            for b in text_boxes:
                bx0, by0, bx1, by1 = b[0] * src_w, b[1] * src_h, b[2] * src_w, b[3] * src_h
                area = max(bx1 - bx0, 1.0) * max(by1 - by0, 1.0)
                ix = max(0.0, min(bx1, x + w) - max(bx0, x))
                iy = max(0.0, min(by1, y + h) - max(by0, y))
                hit = hit or 0.15 < ix * iy / area < 0.9
        if hit:
            flags.append("text_cut")
    return flags


CLOSEUP_FRAC = 0.5  # median face width / 9:16 crop width above this reads as "just a face" in the vertical frame
HEAD_EDGE = 0.012  # a face box this close to the picture's top edge: the source itself cuts the head off


def framing_problems(faces: Sequence[Sequence[float]], track: Sequence[Sequence[float]], *, src_w: int, src_h: int,
                     out_w: int = 1080, out_h: int = 1920, area: Sequence[int] | None = None) -> list[str]:
    """What the user calls over-zoomed in a 9:16 edit, even with no zoom at all (2026-11-30, steve-jobs: "some
    clips overzoomed like on macintosh text or not on full face"; muhammad-ali: "cant really see his face or too
    zoomed for all edits dont want just face mostly"; tommy: "too zoomed in on his face not enough on what's
    around"). A 16:9 close-up keeps only its middle 56% in 9:16 (a 2.39:1 film filled to the frame: 24%), so a
    face that fit the source fills or overflows the vertical frame, and a source camera that already framed
    chin-to-forehead shows a mouth. `faces`: [t, x0, y0, x1, y1] normalised (SubjectTrack.faces); `track`: the
    final [t, cx, cy, zoom] window (after any bar fit; empty = zoom 1); `area`: the picture [x, y, w, h] px inside
    baked-in bars. Returns plain-words problems, [] when the framing is fine or nothing was detected."""
    if not faces or not src_w or not src_h:
        return []
    cw0, _ = base_crop(src_w, src_h, out_w, out_h)
    top = (area[1] / src_h) if area else 0.0
    fracs, cut_top = [], 0
    for f in faces:
        t, box = (f[0], f[1:5]) if len(f) >= 5 else (None, f[:4])
        z = 1.0
        if track and t is not None:
            z = float(interp_track(track, t)[2][0])
        fracs.append((box[2] - box[0]) * src_w / (cw0 / max(1.0, z)))
        cut_top += box[1] <= top + HEAD_EDGE
    out = []
    m = float(np.median(fracs))
    if m > CLOSEUP_FRAC:
        out.append(f"close-up: the face fills {m:.0%} of the 9:16 width")
    if cut_top * 2 >= len(faces):
        out.append("the source frames the face cut off at the top (chin-to-forehead)")
    return out


STATIC_CUT_SHARE = 0.25  # a static 9:16 window that cuts the face in more than this share of samples follows it
STATIC_EDGE = 0.02  # a face within this fraction of the window width of its side edge counts as cut


def static_cut_share(faces: Sequence[Sequence[float]], *, src_w: int, src_h: int, cx: float, cy: float,
                     zoom: float = 1.0, out_w: int = 1080, out_h: int = 1920) -> float:
    """Share of face samples ([t, x0, y0, x1, y1] normalised) that a fixed 9:16 window centred on (cx, cy) at
    `zoom` cuts: the face crosses its left or right edge (or comes within STATIC_EDGE of it), or its top edge when
    the window starts below the picture's top. A static crop on a handheld close-up or a fighter who moves loses
    the face (2026-11-30: conor "zoom weird on some clips even start", the opening line's face half out of frame;
    usain-bolt "clip zoom awful at start", a centre crop of an interview where he sat at the right: his knees)."""
    if not faces or not src_w or not src_h:
        return 0.0
    x, y, w, _ = (float(v) for v in crop_rect(src_w, src_h, out_w, out_h, cx, cy, zoom))
    left, right, top, m = x / src_w, (x + w) / src_w, y / src_h, STATIC_EDGE * w / src_w
    cut = 0
    for f in faces:
        x0, y0, x1, _ = f[1:5] if len(f) >= 5 else f[:4]
        cut += x0 < left + m or x1 > right - m or (top > 1e-3 and y0 < top)
    return cut / len(faces)


def static_point(st: SubjectTrack) -> tuple[float, float] | None:
    """Where a fixed 9:16 window should sit for this shot: the median point of the tracked camera (which frames the
    face, or the salient subject, with its headroom); None when the tracker found nothing (keep the spec's x, y)."""
    if st.kind != "default" and st.samples:
        return (round(float(np.median([s[1] for s in st.samples])), 4),
                round(float(np.median([s[2] for s in st.samples])), 4))
    return None


# ------------------------------------------------------------------------------------- baked-in letterbox

def active_area(path: Path, start: float, end: float, *, cache_dir: Path | None = None, fps: float = 3.0
                ) -> tuple[int, int, int, int] | None:
    """(x, y, w, h) of the picture inside baked-in letterbox/pillarbox bars over [start, end], or None when the
    whole frame is picture. ffmpeg cropdetect per sampled frame, merged as a UNION, so dark frames (which
    cropdetect shrinks) cannot shrink the area; areas under half the frame are distrusted (a dark shot). A short
    span is sampled at >= 4 frames, and a span with only dark frames is judged on +-4 s of its file (bars are a
    property of the file): before this, every montage shot under ~0.67 s or in the dark kept its 2.39:1 bars in
    a 16:9 edit (cropdetect skips its first 2 frames by default; john-wick-thinking-im-back-switch-up)."""
    import hashlib
    import json

    st = path.stat()
    key = hashlib.sha1(f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}|{start:.3f}|{end:.3f}|v6".encode()).hexdigest()
    cf = cache_dir / f"active-{key[:20]}.json" if cache_dir else None
    if cf is None:
        return _active_area(path, start, end, fps)
    with _single_flight(str(cf)):
        if cf.exists():
            v = json.loads(cf.read_text())
            return tuple(v) if v else None  # type: ignore[return-value]
        res = _active_area(path, start, end, fps)
        _write_atomic(cf, json.dumps(list(res) if res else None))
        return res


def area_past_picture(path: Path, start: float, end: float, area: tuple[int, int, int, int], *,
                      cache_dir: Path | None = None) -> str | None:
    """Why a hand-set picture area (x, y, w, h) reaches into the baked-in bars over [start, end], or None. An area
    written as corners (x0, y0, x1, y1) instead of a size runs into the bottom bar and puts a black band in the
    frame: thor-ragnarok's arena shots ([0,138,1920,942] for the picture 138-942: a 138 px band and the clip's
    title in it) and rush-hour's consulate fight ([0,148,1720,932]: a 168 px band on eight shots) were rendered
    that way, and nothing said so."""
    det = active_area(path, start, end, cache_dir=cache_dir)
    if det is None:  # the whole frame is picture
        return None
    ax, ay, aw, ah = area
    dx, dy, dw, dh = det
    over_x = max(dx - ax, (ax + aw) - (dx + dw))
    over_y = max(dy - ay, (ay + ah) - (dy + dh))
    tol = 0.015 * min(dw + 2 * dx, dh + 2 * dy)  # bar edges wobble a few px between frames
    if max(over_x, over_y) <= tol:
        return None
    return (f"area {list(area)} reaches {max(over_x, over_y)} px past the picture {list(det)}: a black band in "
            f"the frame (area is [x, y, w, h], not corners)")


def _active_area(path: Path, start: float, end: float, fps: float) -> tuple[int, int, int, int] | None:
    res, dark = _area_in_span(path, start, end, fps)
    if res is None and dark:  # only dark frames in the shot: the bars of the footage around it decide
        res, _ = _area_in_span(path, max(0.0, start - 4.0), end + 4.0, fps)
    return res


def _area_in_span(path: Path, start: float, end: float, fps: float
                  ) -> tuple[tuple[int, int, int, int] | None, bool]:
    """(area, dark): dark = cropdetect saw only frames too dark to trust (areas under half the frame)."""
    import re

    dur = max(0.2, end - start)
    rate = max(fps, 4.0 / dur)  # >= 4 samples however short the shot
    out = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{start:.3f}", "-i", str(path), "-t", f"{dur:.3f}",
                          "-vf", f"fps={rate:.3f},cropdetect=limit=24:round=2:reset=1:skip=0", "-f", "null", "-"],
                         capture_output=True, text=True, check=False).stderr
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=False).stdout.strip()
    res: tuple[int, int, int, int] | None = None
    boxes = [tuple(map(int, m)) for m in re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", out)]
    if boxes and probe:
        sw, sh = map(int, probe.split(",")[:2])
        x0 = min(b[2] for b in boxes)
        y0 = min(b[3] for b in boxes)
        x1 = max(b[2] + b[0] for b in boxes)
        y1 = max(b[3] + b[1] for b in boxes)
        w, h = x1 - x0, y1 - y0
        lit = w > 0.5 * sw and h > 0.5 * sh
        # Real bars are symmetric; a dark sky or one dark side is picture, not letterbox. Each axis is judged on
        # its own: a dark left side drops only the side crop and keeps real top/bottom bars (arcane-venom-every-
        # beat: a staircase shot, its left in shadow, kept its 2.39:1 bars and the NETFLIX bug in a 16:9 edit).
        vbars = (sh - h) > 0.04 * sh and abs(y0 - (sh - y1)) <= 0.03 * sh + 4
        hbars = (sw - w) > 0.04 * sw and abs(x0 - (sw - x1)) <= 0.03 * sw + 4
        # Bars of different heights (endgame's i-am-iron-man clip: 56 px over the picture, 138 under it) keep the
        # same edges in every sampled frame; a dark sky's edge moves with the picture.
        if lit and len(boxes) >= 4 and len(set(boxes)) == 1:
            vbars = vbars or (min(y0, sh - y1) > 0.02 * sh and (sh - h) > 0.04 * sh)
            hbars = hbars or (min(x0, sw - x1) > 0.02 * sw and (sw - w) > 0.04 * sw)
        if lit and (vbars or hbars):
            res = (x0 if hbars else 0, y0 if vbars else 0, w if hbars else sw, h if vbars else sh)
        return res, not lit
    return res, not boxes


def fit_track_to_area(samples: Sequence[Sequence[float]], area: tuple[int, int, int, int], src_w: int, src_h: int,
                      out_w: int = 1080, out_h: int = 1920) -> tuple[list[list[float]], float]:
    """Keep every crop window inside the picture area (zoom in just enough, re-centre). Returns the adjusted
    track and the worst upscale (output px per source px) it needs."""
    ax, ay, aw, ah = area
    cw0, ch0 = base_crop(src_w, src_h, out_w, out_h)
    need = max(ch0 / ah, cw0 / aw, 1.0)
    out: list[list[float]] = []
    worst = 0.0
    for t, cx, cy, z in samples:
        z = max(float(z), need)
        w, h = cw0 / z, ch0 / z
        x = min(max(cx * src_w - w / 2, ax), ax + aw - w)
        y = min(max(cy * src_h - h / 2, ay), ay + ah - h)
        out.append([float(t), round((x + w / 2) / src_w, 5), round((y + h / 2) / src_h, 5), round(z, 4)])
        worst = max(worst, out_w / w)
    return out, worst


def frame_text_boxes(samples: Sequence[Sequence[float]], boxes: Sequence[Sequence[float]],
                     faces: Sequence[Sequence[float]], src_w: int, src_h: int, out_w: int = 1080, out_h: int = 1920,
                     min_box_w: float = 0.08) -> list[list[float]]:
    """Never slice text in half. Boxes (normalised x0, y0, x1, y1) in the upper 45% of the frame are signage or a
    logo wall: zoom out just enough and shift to keep them whole, if the face stays fully in the crop. Boxes in
    the lower part are chyrons / burned-in subtitles: shift the crop up to leave them out where possible."""
    cw0, ch0 = base_crop(src_w, src_h, out_w, out_h)
    big = [b for b in boxes if (b[2] - b[0]) >= min_box_w]
    if not big:
        return [list(x) for x in samples]
    farr = np.asarray(faces, dtype=float).reshape(-1, 5) if len(faces) else None
    out: list[list[float]] = []
    for t, cx, cy, z in samples:
        face = None
        if farr is not None:
            face = farr[int(np.argmin(np.abs(farr[:, 0] - t)))][1:]
        nz, ncx, ncy = float(z), float(cx), float(cy)
        for b in big:
            x0, y0, x1, y1 = (b[0] * src_w, b[1] * src_h, b[2] * src_w, b[3] * src_h)
            w, h = cw0 / nz, ch0 / nz
            left, top = ncx * src_w - w / 2, ncy * src_h - h / 2
            inside = x0 >= left and x1 <= left + w and y0 >= top and y1 <= top + h
            outside = x1 <= left or x0 >= left + w or y1 <= top or y0 >= top + h
            if inside or outside:
                continue
            if b[1] < 0.45:  # keep it whole
                tz = max(1.0, min(nz, cw0 / max(x1 - x0, 1.0) * 0.98, ch0 / max(y1 - y0, 1.0)))
                tw, th = cw0 / tz, ch0 / tz
                tl = min(max(ncx * src_w - tw / 2, x1 - tw), x0)
                tt = min(max(ncy * src_h - th / 2, y1 - th), y0)
                tl, tt = min(max(tl, 0.0), src_w - tw), min(max(tt, 0.0), src_h - th)
                ok = True
                if face is not None:
                    fx0, fy0, fx1, fy1 = face[0] * src_w, face[1] * src_h, face[2] * src_w, face[3] * src_h
                    ok = fx0 >= tl and fx1 <= tl + tw and fy0 >= tt and fy1 <= tt + th
                if ok:
                    nz, ncx, ncy = tz, (tl + tw / 2) / src_w, (tt + th / 2) / src_h
            else:  # leave it out: move the crop's bottom above the box
                nt = max(0.0, y0 - h)
                if face is None or face[1] * src_h >= nt:
                    ncy = (nt + h / 2) / src_h
        out.append([float(t), round(ncx, 5), round(ncy, 5), round(nz, 4)])
    return out

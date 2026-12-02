"""Per-clip frame renderer (EditPlan v3): retiming, reframing and layout of one clip into a CFR proxy.

For every proxy frame the renderer knows the exact source time (`time_map`), so speed ramps, slow motion and
motion blur are frame-deterministic. One ffmpeg process decodes the needed source range (rawvideo pipe), each
output frame is composed in numpy/OpenCV, one ffmpeg process encodes (H.264 yuv420p, same quality as prep.py).

Per output frame:
  retime  speed < FLOW_STEP_MAX source frames per output frame -> optical-flow in-betweens (DIS flow, both
          neighbours warped to the fractional time, consistency-checked; plain blend if flow is unreliable);
          speed > 1 with motion_blur > 0 -> average of the source frames inside the shutter interval
          (motion_blur * source frames advanced per output frame, centred on the frame time); else nearest.
  frame   fill      9:16 crop along the PCHIP-interpolated track (cx, cy = crop centre, zoom >= 1 tightens),
                    or prep.crop_box (subject point + logo avoidance) without a track; sub-pixel accurate.
          fitBlur   whole frame fitted to the width, slightly above centre, over a blurred, darkened,
                    cover-scaled copy of itself.  fitBlack: the same over black.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .edl import Clip, EditPlan
from .media import MediaError, ffprobe_json, require_binary
from .tracking import base_crop, crop_rect, interp_track

log = logging.getLogger(__name__)

CLIPRENDER_VERSION = 4  # bump when output pixels change (invalidates cached proxies)
FLOW_STEP_MAX = 0.75  # below this many source frames per output frame, synthesise in-betweens with flow
FLOW_MAX_SIDE = 480  # optical flow is computed on images scaled to this longest side
BLUR_MAX_SAMPLES = 12  # motion-blur shutter samples per output frame (flow in-betweens between decoded frames)
SCENE_DIFF = 40.0  # mean abs grey difference above which two neighbours are not interpolated (a cut)
MAX_DECODE_FPS = 120.0
FIT_Y = 0.42  # fitted frame top = (out_h - fit_h) * FIT_Y: slightly above centre
BG_DARKEN = 0.45
BG_DOWN = 8  # fitBlur background is blurred at 1/8 output size
BG_SIGMA = 6.0  # gaussian sigma at that size (~48 px at full size)


def encode_args(crf: int) -> list[str]:
    """Proxy encoder args; crf from prep.proxy_crf (near-lossless for finals, smaller for previews)."""
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p", "-g", "15",
            "-threads", "2"]


# ----------------------------------------------------------------------------------------------- time map


def ease(name: str, x):
    """Easing curves (0 -> 0, 1 -> 1). 'hold' = 0 until the end of the segment (a step at the key)."""
    x = np.clip(np.asarray(x, dtype=float), 0.0, 1.0)
    if name == "linear":
        return x
    if name == "easeIn":
        return x**3
    if name == "easeOut":
        return 1.0 - (1.0 - x) ** 3
    if name == "easeInOut":
        return np.where(x < 0.5, 4.0 * x**3, 1.0 - (-2.0 * x + 2.0) ** 3 / 2.0)
    if name == "easeInExpo":
        return (np.power(2.0, 10.0 * x) - 1.0) / 1023.0
    if name == "easeOutExpo":
        return (1.0 - np.power(2.0, -10.0 * x)) / (1.0 - 2.0**-10)
    if name == "hold":
        return np.zeros_like(x)
    raise ValueError(f"unknown easing {name!r}")


def _keys(clip: Clip):
    keys = sorted(clip.source.speed_keys, key=lambda k: k.frame)
    if not keys:
        return None
    dedup: dict[int, tuple[float, str]] = {}
    for k in keys:
        dedup[int(k.frame)] = (float(k.value), k.easing)  # same frame: the last one wins
    kf = np.array(sorted(dedup), dtype=float)
    kv = np.array([dedup[int(f)][0] for f in kf])
    ke = [dedup[int(f)][1] for f in kf]
    return kf, kv, ke


def _eval_speed(keys, u: np.ndarray, seg: np.ndarray) -> np.ndarray:
    """Speed at local frames `u`, where `seg` (same shape) is the segment index: 0 = before the first key,
    len(keys) = after the last, i = the segment ending at key i."""
    kf, kv, ke = keys
    nk = len(kf)
    out = np.empty_like(u)
    out[seg <= 0] = kv[0]
    out[seg >= nk] = kv[-1]
    mid = (seg > 0) & (seg < nk)
    if mid.any():
        i = seg[mid]
        x = (u[mid] - kf[i - 1]) / (kf[i] - kf[i - 1])
        e = np.empty_like(x)
        names = np.array(ke)[i]
        for name in set(names.tolist()):
            m = names == name
            e[m] = ease(name, x[m])
        out[mid] = kv[i - 1] + (kv[i] - kv[i - 1]) * e
    return out


def speed_at(clip: Clip, frames) -> np.ndarray:
    """Playback speed at local output frames (local frame 0 = clip.from_frame). Constant `clip.speed`
    without speed keys; with keys the curve holds the first/last key's value before/after them."""
    u = np.atleast_1d(np.asarray(frames, dtype=float))
    keys = _keys(clip)
    if keys is None:
        return np.full_like(u, float(clip.speed))
    seg = np.searchsorted(keys[0], u, side="right")
    return _eval_speed(keys, u, seg)


def time_map(clip: Clip, fps: int) -> np.ndarray:
    """Source time (s) of every proxy frame: length pre_roll + duration_frames + post_roll. Proxy frame
    `pre_roll` is local frame 0 (= clip.from_frame) and shows source.start; later frames advance by the
    integral of the speed curve (speed_at) / fps, pre-roll frames go backwards from source.start. Beyond the
    keys the curve is constant, so pre/post-roll run at the first/last key's speed."""
    pre, d, post = int(clip.pre_roll), int(clip.duration_frames), int(clip.post_roll)
    n = pre + d + post
    start = float(clip.source.start)
    if n <= 0:
        return np.zeros(0)
    local = np.arange(n, dtype=float) - pre
    keys = _keys(clip)
    if keys is None or len(keys[0]) == 1 or np.all(keys[1] == keys[1][0]):
        s = float(clip.speed) if keys is None else float(keys[1][0])
        return start + local * s / fps
    # Composite Simpson per frame interval (exact for the cubic easings, ~1e-9 for expo); the segment of an
    # interval is decided by its midpoint, so 'hold' steps land exactly on integer key frames.
    m = 8
    g = local[:-1]
    j = np.arange(2 * m + 1) / (2 * m)
    u = g[:, None] + j[None, :]
    seg = np.repeat(np.searchsorted(keys[0], g + 0.5, side="right")[:, None], 2 * m + 1, axis=1)
    s = _eval_speed(keys, u, seg)
    w = np.ones(2 * m + 1)
    w[1:-1:2], w[2:-1:2] = 4.0, 2.0
    area = (s * w).sum(axis=1) / (6.0 * m)
    cum = np.concatenate([[0.0], np.cumsum(area)])
    return start + (cum - cum[pre]) / fps


def _shutter_half(t: np.ndarray, clip: Clip, fps: int, src_fps: float) -> tuple[np.ndarray, np.ndarray]:
    """(seconds advanced per output frame, half shutter interval in seconds) per proxy frame."""
    if len(t) > 1:
        dt = np.abs(np.gradient(t))
    else:
        dt = np.abs(speed_at(clip, [0.0])) / fps
    mb = float(np.clip(clip.source.motion_blur, 0.0, 1.0))
    step = dt * src_fps
    half = np.where((step > 1.0) & (mb > 0), mb * dt / 2.0, 0.0)
    return dt, half


def source_span(clip: Clip, fps: int, src_fps: float | None = None) -> tuple[float, float]:
    """(t0, t1): the source range in seconds the renderer reads for this clip (pre/post-roll and the motion
    blur shutter included; `src_fps` defaults to the plan fps). The planner must keep it inside the shot and
    the file; the renderer holds the first/last frame where it is not."""
    t = time_map(clip, fps)
    if len(t) == 0:
        return float(clip.source.start), float(clip.source.start)
    _, half = _shutter_half(t, clip, fps, src_fps or fps)
    return float((t - half).min()), float((t + half).max())


# ----------------------------------------------------------------------------------------------- render


@dataclass(frozen=True)
class _Src:
    path: str
    w: int
    h: int
    fps: float
    duration: float
    matrix: str


@lru_cache(maxsize=256)
def _probe_cached(path: str, size: int, mtime_ns: int) -> _Src:
    data = ffprobe_json(Path(path))
    v = next((s for s in data["streams"] if s.get("codec_type") == "video"), None)
    if v is None:
        raise MediaError(f"No video stream in {path}")
    from fractions import Fraction

    fps = 30.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        rate = v.get(key)
        if rate and rate != "0/0":
            fps = float(Fraction(rate))
            break
    if not 1.0 <= fps <= 1000.0:
        fps = 30.0
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = abs(int(sd["rotation"])) % 360
    if rot in (90, 270):
        w, h = h, w
    cs = (v.get("color_space") or "").lower()
    matrix = ("bt709" if cs == "bt709" else "bt601" if cs in ("smpte170m", "bt470bg", "bt601") else
              "bt2020" if cs.startswith("bt2020") else "bt709" if h >= 720 else "bt601")
    duration = float(v.get("duration") or data["format"].get("duration") or 0.0)
    return _Src(path, w, h, fps, duration, matrix)


def _probe(path: str) -> _Src:
    st = os.stat(path)
    return _probe_cached(str(path), st.st_size, st.st_mtime_ns)


def _even(v: float) -> int:
    return max(2, int(round(v / 2)) * 2)


def band_of(plan: EditPlan) -> float:
    """Visible picture height share between the style's letterbox bars (1 = full frame). Fill clips are cropped
    to the band's aspect and drawn inside it, so a letterboxed style shows a widescreen window of the source
    (the Honnold interview edit) instead of a 9:16 crop with its top and bottom masked."""
    return band_for(float(getattr(plan.look.grade, "letterbox", 0.0) or 0.0))


def band_for(letterbox: float) -> float:
    return 1.0 if letterbox < 0.01 else max(0.2, 1.0 - 2.0 * min(letterbox, 0.4))


def _trim_key(src) -> list[str]:
    """A fitted clip's watermark trim, in the key only when it cuts something."""
    if src.layout == "fill":
        return []
    top, bottom = fit_trim(src.avoid_boxes, src.crop_bottom)
    if top <= 0 and bottom >= (1.0 if src.crop_bottom is None else src.crop_bottom):
        return []
    return [f"fittrim{top:.4f}-{bottom:.4f}"]


def render_key(clip: Clip, plan: EditPlan, ow: int, oh: int, crf: int = 16) -> str:
    """Content key of a rendered proxy: source identity + every clip field that affects pixels + size."""
    src = clip.source
    st = os.stat(src.path)
    keys = [[k.frame, round(k.value, 5), k.easing] for k in src.speed_keys]
    raw = json.dumps([
        CLIPRENDER_VERSION, str(Path(src.path).resolve()), st.st_size, st.st_mtime_ns, round(src.start, 5),
        clip.duration_frames, clip.pre_roll, clip.post_roll, round(clip.speed, 5) if not keys else None, keys,
        round(src.motion_blur, 4), src.layout, [[round(v, 5) for v in s] for s in src.track],
        round(src.subject_x, 4), round(src.subject_y, 4), src.avoid_boxes, plan.fps, plan.width, plan.height,
        ow, oh, _overlay_key(src.overlay), *([src.crop_bottom] if src.crop_bottom is not None else []),
        *([f"band{band_of(plan):.4f}"] if band_of(plan) < 1.0 and src.layout in ("fill", "fitBlack") else []),
        *([f"bandblur{src.band_blur:.4f}"] if src.band_blur > 0 and src.layout == "fill" else []),
        *_trim_key(src),
        *([f"crf{crf}"] if crf != 16 else []),
    ])  # crop_bottom / band / trim only when set: existing renders stay cached
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def hard_boxes(boxes) -> list[list[float]]:
    """The declared watermarks among a clip's avoid boxes: [x0, y0, x1, y1, 1.0] (a 5th element >= 1), from
    `assets/<project>/watermarks.json`. Every fill crop keeps them out of frame wherever the frame allows."""
    return [list(b[:4]) for b in (boxes or []) if len(b) > 4 and b[4] >= 1.0]


def fit_trim(boxes, crop_bottom: float | None = None, max_cut: float = 0.25) -> tuple[float, float]:
    """(top, bottom) fractions of the frame a fitted clip (the whole frame shown in a band) cuts off so no hard
    watermark box that touches the top or bottom edge stays in the picture; a box deeper than `max_cut` stays
    (cutting it out would lose the shot). `crop_bottom` (a scorebug cut) is the bottom limit already."""
    top, bottom = 0.0, 1.0 if crop_bottom is None else float(crop_bottom)
    for x0, y0, x1, y1 in hard_boxes(boxes):
        if y0 <= 0.02 and y1 <= max_cut:
            top = max(top, y1)
        elif y1 >= bottom - 0.02 and y0 >= bottom - max_cut:
            bottom = min(bottom, y0)
    return top, bottom


def avoid_hard(x, y, w, h, W: int, H: int, boxes) -> np.ndarray:
    """Per-frame crop x (source px) moved, as little as possible, so the window covers none of the hard
    watermark boxes (or the least area of them when the frame is too narrow to miss them all)."""
    hard = hard_boxes(boxes)
    n = max(np.size(x), np.size(y), np.size(w), np.size(h))
    x = np.broadcast_to(np.asarray(x, float), (n,)).copy()
    if not hard:
        return x
    y, w, h = (np.broadcast_to(np.asarray(v, float), (n,)) for v in (y, w, h))
    px = [(b[0] * W, b[1] * H, b[2] * W, b[3] * H) for b in hard]
    for i in range(n):
        xi, yi, wi, hi = x[i], y[i], w[i], h[i]
        rows = [b for b in px if min(yi + hi, b[3]) > max(yi, b[1])]  # boxes this crop's rows reach
        if not rows:
            continue

        def cover(xo: float) -> float:
            return sum(max(0.0, min(xo + wi, b[2]) - max(xo, b[0])) * (b[3] - b[1]) for b in rows)

        if cover(xi) <= 0:
            continue
        cands = {xi, *(b[2] for b in rows), *(b[0] - wi for b in rows)}
        cands = [min(max(c, 0.0), W - wi) for c in cands]
        x[i] = min(cands, key=lambda c: (round(cover(c)), abs(c - xi)))
    return x


def fill_rects(clip: Clip, W: int, H: int, plan_w: int, plan_h: int, tc: np.ndarray):
    """A fill clip's crop (x, y, w, h arrays, source px) at source times `tc` of a W x H source: along its
    track, under its scorebug line, or the static subject crop. plan_w x plan_h is the picture's aspect (the
    letterbox band's for a letterboxed style)."""
    from .prep import crop_box  # local import: prep imports this module

    n = len(tc)
    boxes = clip.source.avoid_boxes
    if clip.source.track:
        cx, cy, z = interp_track(clip.source.track, tc)
        x, y, w, h = crop_rect(W, H, plan_w, plan_h, cx, cy, z, clip.source.crop_bottom)
        return avoid_hard(x, y, w, h, W, H, boxes), y, w, h
    if clip.source.crop_bottom is not None:
        x, y, w, h = crop_rect(W, H, plan_w, plan_h, np.full(n, clip.source.subject_x),
                               np.full(n, clip.source.subject_y), np.ones(n), clip.source.crop_bottom)
        return avoid_hard(x, y, w, h, W, H, boxes), y, w, h
    cw, ch, x0, y0 = crop_box(W, H, plan_w, plan_h, clip.source.subject_x, clip.source.subject_y, boxes)
    x, y, w, h = np.full(n, float(x0)), np.full(n, float(y0)), np.full(n, float(cw)), np.full(n, float(ch))
    return avoid_hard(x, y, w, h, W, H, boxes), y, w, h


class _Renderer:
    def __init__(self, clip: Clip, fps: int, plan_w: int, plan_h: int, ow: int, oh: int, src: _Src,
                 band: float = 1.0):
        self.clip, self.fps, self.ow, self.oh, self.src = clip, fps, ow, oh, src
        self.layout = clip.source.layout
        self.full_oh = oh
        self.bg_blur = False
        bb = float(getattr(clip.source, "band_blur", 0.0) or 0.0)
        if self.layout == "fill" and 0.05 < bb < 1.0:  # band over a blurred copy of itself
            band, self.bg_blur = min(band, bb), True
        if self.layout == "fill" and band < 1.0:  # letterboxed style: crop to the band, draw into it
            plan_h = max(2, int(round(plan_h * band)))
            oh = self.oh = _even(oh * band)
        # letterboxed fitBlack: centred, so the black around the picture lines up with the bars
        self.fit_y = 0.5 if self.layout == "fitBlack" and band < 1.0 else FIT_Y
        t = time_map(clip, fps)
        self.n = len(t)
        R = min(src.fps, MAX_DECODE_FPS)
        self.R = R
        dt, half = _shutter_half(t, clip, fps, R)
        self.step = dt * R
        mb = float(np.clip(clip.source.motion_blur, 0.0, 1.0))
        self.blur_w = np.where((self.step > 1.0) & (mb > 0), mb * self.step, 0.0)
        W, H = src.w, src.h
        if src.duration > 0 and (t.max() + half.max() > src.duration + 1.0 / R or t.min() - half.max() < -1e-3):
            log.warning("%s: clip %s reads %.2f-%.2fs of a %.2fs source; holding the edge frames",
                        Path(src.path).name, clip.id, t.min(), t.max(), src.duration)
        tc = np.clip(t, 0.0, max(0.0, src.duration - 0.5 / R) if src.duration > 0 else np.inf)

        # Geometry: decode scale s, per-frame crop rect in decoded px.
        if self.layout == "fill":
            x, y, w, h = fill_rects(clip, W, H, plan_w, plan_h, tc)
            ch0 = base_crop(W, H, plan_w, plan_h)[1]
            zoomed = bool(clip.source.track) or clip.source.crop_bottom is not None
            s = min(1.0, 1.1 * oh * (float(np.max(ch0 / h)) if zoomed else 1.0) / ch0)
        else:
            # a scorebug band is cut off the bottom before fitting (the fitted picture shows the whole frame),
            # and so is a declared watermark on the top or bottom edge (fit_trim)
            top, bottom = fit_trim(clip.source.avoid_boxes, clip.source.crop_bottom)
            Y0 = _even(H * top) if top > 0 else 0
            Hf = max(2, _even(H * bottom) - Y0) if (top > 0 or bottom < 1.0) else H
            fs = min(ow / W, oh / Hf)
            s = min(1.0, fs)
            self.fit_w, self.fit_h = _even(W * fs), _even(Hf * fs)
            x = np.zeros(self.n)
            y = np.full(self.n, float(Y0))
            w, h = np.full(self.n, float(W)), np.full(self.n, float(Hf))
        # Decode only the union of all crop windows (ffmpeg crop before scale): a static 9:16 crop of a 4K
        # source moves ~1/3 of the pixels through the pipe.
        if self.layout == "fill":
            ux0 = max(0, int(math.floor(float(np.min(x)))) - 4) // 2 * 2
            uy0 = max(0, int(math.floor(float(np.min(y)))) - 4) // 2 * 2
            ux1 = min(W, int(math.ceil(float(np.max(x + w)))) + 4)
            uy1 = min(H, int(math.ceil(float(np.max(y + h)))) + 4)
            ux1 = ux0 + max(2, (ux1 - ux0) // 2 * 2)
            uy1 = uy0 + max(2, (uy1 - uy0) // 2 * 2)
            ux1, uy1 = min(ux1, W - W % 2), min(uy1, H - H % 2)
        else:
            uy0 = int(y[0])
            ux0, ux1, uy1 = 0, W - W % 2, uy0 + int(h[0]) - int(h[0]) % 2
        self.crop = (ux1 - ux0, uy1 - uy0, ux0, uy0)
        self.dW, self.dH = _even((ux1 - ux0) * s), _even((uy1 - uy0) * s)
        sx, sy = self.dW / (ux1 - ux0), self.dH / (uy1 - uy0)
        self.rx, self.ry, self.rw, self.rh = (x - ux0) * sx, (y - uy0) * sy, w * sx, h * sy
        self.decode_scale = s

        # Source frame positions (decoded stream index) and the frames each output frame needs.
        lo_t = float((tc - half).min())
        hi_t = float((tc + half).max())
        self.i0 = max(0, int(math.floor(lo_t * R + 1e-6)) - 1)
        self.pos = tc * R - self.i0
        self.flow = (self.step < FLOW_STEP_MAX) & (self.blur_w < 0.5)
        lo = np.where(self.flow, np.floor(self.pos), np.round(self.pos))
        hi = np.where(self.flow, np.floor(self.pos) + 1, np.round(self.pos))
        bw = self.blur_w >= 0.5
        lo = np.where(bw, np.floor(self.pos - self.blur_w / 2 + 0.5), lo)
        hi = np.where(bw, np.floor(self.pos + self.blur_w / 2 + 0.5), hi)
        self.lo = np.maximum(lo, 0).astype(int)
        self.hi = np.maximum(hi, 0).astype(int)
        self.keep_from = np.minimum.accumulate(self.lo[::-1])[::-1]  # frames below this are never needed again
        self.n_decode = int(self.hi.max()) + 2
        self.ss = max(0.0, (self.i0 - 0.25) / R)
        self.hi_t = hi_t
        self.dis = None
        self._flow_cache: dict[int, tuple] = {}  # source pair (i, i+1) -> flow fields over the decoded frame
        self._grid: tuple[np.ndarray, np.ndarray] | None = None

    # -- frame access ------------------------------------------------------------------------------------

    def _roi(self, k: int) -> tuple[int, int, int, int]:
        if self.layout != "fill":
            return 0, 0, self.dW, self.dH
        x0 = max(0, int(math.floor(self.rx[k])) - 2)
        y0 = max(0, int(math.floor(self.ry[k])) - 2)
        x1 = min(self.dW, int(math.ceil(self.rx[k] + self.rw[k])) + 2)
        y1 = min(self.dH, int(math.ceil(self.ry[k] + self.rh[k])) + 2)
        return x0, y0, x1, y1

    def _get(self, i: int) -> np.ndarray:
        while self.nread <= i and not self.eof:
            raw = self.dec.stdout.read(self.fsize)
            if len(raw) < self.fsize:
                self.eof = True
                break
            self.buf[self.nread] = np.frombuffer(raw, np.uint8).reshape(self.dH, self.dW, 3)
            self.nread += 1
        if self.nread == 0:
            raise MediaError(f"could not decode {self.src.path} at {self.ss:.2f}s")
        i = min(max(i, 0), self.nread - 1)
        return self.buf[i] if i in self.buf else self.buf[min(self.buf)]

    # -- retime ------------------------------------------------------------------------------------------

    def _at(self, q: float, roi: tuple[int, int, int, int]) -> np.ndarray:
        """The picture at fractional source frame q: a decoded frame, or a flow-synthesised in-between."""
        x0, y0, x1, y1 = roi
        i = int(math.floor(q))
        a = q - i
        if a < 0.04:
            return self._get(i)[y0:y1, x0:x1]
        if a > 0.96:
            return self._get(i + 1)[y0:y1, x0:x1]
        return self._interp(i, a, roi)

    def _virtual(self, k: int, roi: tuple[int, int, int, int]) -> np.ndarray:
        x0, y0, x1, y1 = roi
        p = float(self.pos[k])
        w = float(self.blur_w[k])
        if w >= 0.5:
            # Motion blur: a box shutter of w source frames centred on p, sampled every <= 1/3 frame. Samples
            # between decoded frames are flow in-betweens, so fast motion smears instead of strobing copies.
            ns = int(min(BLUR_MAX_SAMPLES, max(2, math.ceil(w * 3))))
            acc = np.zeros((y1 - y0, x1 - x0, 3), np.float32)
            for j in range(ns):
                acc += self._at(p - w / 2 + (j + 0.5) * w / ns, roi)
            return acc / ns
        if self.flow[k]:
            return self._at(p, roi)
        return self._get(int(round(p)))[y0:y1, x0:x1]

    def _flows(self, i: int):
        if i in self._flow_cache:
            return self._flow_cache[i]
        A, B = self._get(i), self._get(i + 1)
        h, w = A.shape[:2]
        fs = min(1.0, FLOW_MAX_SIDE / max(h, w))
        sw, sh = max(16, int(round(w * fs))), max(16, int(round(h * fs)))
        ga = cv2.resize(cv2.cvtColor(A, cv2.COLOR_BGR2GRAY), (sw, sh), interpolation=cv2.INTER_AREA)
        gb = cv2.resize(cv2.cvtColor(B, cv2.COLOR_BGR2GRAY), (sw, sh), interpolation=cv2.INTER_AREA)
        diff = float(np.mean(cv2.absdiff(ga, gb)))
        res: tuple
        if diff > SCENE_DIFF:
            res = ("cut",)
        elif diff < 0.3:  # identical frames (duplicated source frame / frozen picture)
            res = ("same",)
        else:
            if self.dis is None:
                self.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
            fab = self.dis.calc(ga, gb, None)
            fba = self.dis.calc(gb, ga, None)
            gy, gx = np.mgrid[0:sh, 0:sw].astype(np.float32)
            back = cv2.remap(fba, gx + fab[..., 0], gy + fab[..., 1], cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_REPLICATE)
            err = np.linalg.norm(fab + back, axis=2)
            bad = (err > 1.0 + 0.15 * np.linalg.norm(fab, axis=2)).astype(np.float32)
            if bad.mean() > 0.5:
                res = ("blend",)
            else:
                k = 1.0 / fs
                fab_f = cv2.resize(fab, (w, h), interpolation=cv2.INTER_LINEAR) * k
                fba_f = cv2.resize(fba, (w, h), interpolation=cv2.INTER_LINEAR) * k
                mask = cv2.resize(cv2.GaussianBlur(bad, (0, 0), 1.5), (w, h), interpolation=cv2.INTER_LINEAR)
                res = ("flow", fab_f, fba_f, np.clip(mask, 0, 1)[..., None])
        self._flow_cache[i] = res
        return res

    def _interp(self, i: int, a: float, roi: tuple[int, int, int, int]) -> np.ndarray:
        """Flow in-between of source frames i and i+1 at fraction a, for the roi only: both neighbours are
        warped to time a (backward warps using each direction's flow), blended, and where the two flows
        disagree (occlusions) the nearer frame's warp is used instead of a ghost."""
        x0, y0, x1, y1 = roi
        res = self._flows(i)
        A, B = self._get(i), self._get(i + 1)
        if res[0] in ("cut", "same"):
            return (A if a < 0.5 else B)[y0:y1, x0:x1]
        if res[0] == "blend":
            return cv2.addWeighted(A[y0:y1, x0:x1], 1.0 - a, B[y0:y1, x0:x1], a, 0.0)
        _, fab, fba, mask = res
        if self._grid is None:
            Y, X = np.mgrid[0:self.dH, 0:self.dW].astype(np.float32)
            self._grid = (X, Y)
        X, Y = self._grid[0][y0:y1, x0:x1], self._grid[1][y0:y1, x0:x1]
        fab, fba, mask = fab[y0:y1, x0:x1], fba[y0:y1, x0:x1], mask[y0:y1, x0:x1]
        aw = cv2.remap(A, X - a * fab[..., 0], Y - a * fab[..., 1], cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_REPLICATE)
        bw = cv2.remap(B, X - (1 - a) * fba[..., 0], Y - (1 - a) * fba[..., 1], cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_REPLICATE)
        out = cv2.addWeighted(aw, 1.0 - a, bw, a, 0.0).astype(np.float32)
        near = (aw if a < 0.5 else bw).astype(np.float32)
        return out + (near - out) * mask

    # -- framing -----------------------------------------------------------------------------------------

    def _fill(self, k: int, V: np.ndarray, roi: tuple[int, int, int, int]) -> np.ndarray:
        ox, oy = self.rx[k] - roi[0], self.ry[k] - roi[1]
        w, h = float(self.rw[k]), float(self.rh[k])
        s = self.ow / w
        if s < 0.75:  # big downscale: area-filter first so the warp below does not alias
            vh, vw = V.shape[:2]
            nw, nh = max(2, int(round(vw * s * 1.05))), max(2, int(round(vh * s * 1.05)))
            fx, fy = nw / vw, nh / vh
            V = cv2.resize(V, (nw, nh), interpolation=cv2.INTER_AREA)
            ox, oy, w, h = ox * fx, oy * fy, w * fx, h * fy
        sx, sy = self.ow / w, self.oh / h
        M = np.array([[sx, 0.0, -ox * sx + 0.5 * (sx - 1)], [0.0, sy, -oy * sy + 0.5 * (sy - 1)]], np.float64)
        interp = cv2.INTER_CUBIC if sx > 1.05 else cv2.INTER_LINEAR
        out = cv2.warpAffine(V, M, (self.ow, self.oh), flags=interp, borderMode=cv2.BORDER_REPLICATE)
        return out if out.dtype == np.uint8 else np.clip(out + 0.5, 0, 255).astype(np.uint8)

    def _fit(self, V: np.ndarray) -> np.ndarray:
        if V.dtype != np.uint8:
            V = np.clip(V + 0.5, 0, 255).astype(np.uint8)
        fw, fh = self.fit_w, self.fit_h
        vh, vw = V.shape[:2]
        fg = V if (vw, vh) == (fw, fh) else cv2.resize(
            V, (fw, fh), interpolation=cv2.INTER_CUBIC if fw > vw else cv2.INTER_AREA)
        ow, oh = self.ow, self.oh
        if self.layout == "fitBlur":
            asp = ow / oh
            if vw / vh > asp:
                cw = vh * asp
                x0 = int(round((vw - cw) / 2))
                reg = V[:, x0:x0 + max(2, int(round(cw)))]
            else:
                ch = vw / asp
                y0 = int(round((vh - ch) / 2))
                reg = V[y0:y0 + max(2, int(round(ch))), :]
            bw_, bh_ = max(4, ow // BG_DOWN), max(4, oh // BG_DOWN)
            small = cv2.resize(reg, (bw_, bh_), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (0, 0), BG_SIGMA * bw_ / 135.0, borderType=cv2.BORDER_REFLECT)
            small = cv2.convertScaleAbs(small, alpha=BG_DARKEN)
            out = cv2.resize(small, (ow, oh), interpolation=cv2.INTER_LINEAR)
        else:
            out = np.zeros((oh, ow, 3), np.uint8)
        x = max(0, (ow - fw) // 2)
        y = max(0, int(round((oh - fh) * self.fit_y)) // 2 * 2)
        out[y:y + min(fh, oh - y), x:x + min(fw, ow - x)] = fg[: min(fh, oh - y), : min(fw, ow - x)]
        return out

    def frame(self, k: int) -> np.ndarray:
        roi = self._roi(k)
        V = self._virtual(k, roi)
        if self.layout != "fill":
            return self._fit(V)
        out = self._fill(k, V, roi)
        if self.oh == self.full_oh:
            return out
        if self.bg_blur:
            bw_, bh_ = max(4, self.ow // BG_DOWN), max(4, self.full_oh // BG_DOWN)
            small = cv2.resize(out, (bw_, bh_), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (0, 0), BG_SIGMA * bw_ / 135.0, borderType=cv2.BORDER_REFLECT)
            small = cv2.convertScaleAbs(small, alpha=BG_DARKEN * 0.8)
            full = cv2.resize(small, (self.ow, self.full_oh), interpolation=cv2.INTER_LINEAR)
        else:
            full = np.zeros((self.full_oh, self.ow, 3), np.uint8)
        y = (self.full_oh - self.oh) // 2
        full[y:y + self.oh] = out
        return full

    # -- run ---------------------------------------------------------------------------------------------

    def run(self, out: Path, crf: int = 16) -> dict:
        import time

        ff = require_binary("ffmpeg")
        flags = "lanczos" if self.decode_scale < 0.999 else "bicubic"
        cw, ch, cx, cy = self.crop
        crop = f"crop={cw}:{ch}:{cx}:{cy}," if (cw, ch) != (self.src.w, self.src.h) else ""
        vf = (f"{crop}fps={self.R:.6f},scale={self.dW}:{self.dH}:flags={flags}:"
              f"in_color_matrix={self.src.matrix},format=bgr24")
        dec_cmd = [ff, "-hide_banner", "-loglevel", "error", "-threads", "2", "-ss", f"{self.ss:.6f}",
                   "-i", self.src.path, "-an", "-sn", "-dn", "-vf", vf, "-frames:v", str(self.n_decode),
                   "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        enc_cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                   "-s", f"{self.ow}x{self.full_oh}", "-r", str(self.fps), "-i", "-", "-an",
                   "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                   "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
                   "-color_trc", "bt709", *encode_args(crf), str(out)]
        self.fsize = self.dW * self.dH * 3
        self.buf: dict[int, np.ndarray] = {}
        self.nread = 0
        self.eof = False
        t0 = time.perf_counter()
        with tempfile.TemporaryFile() as derr, tempfile.TemporaryFile() as eerr:
            self.dec = subprocess.Popen(dec_cmd, stdout=subprocess.PIPE, stderr=derr, bufsize=self.fsize * 2)
            enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=eerr)
            try:
                for k in range(self.n):
                    keep = int(self.keep_from[k])
                    for j in [j for j in self.buf if j < keep and j != self.nread - 1]:
                        del self.buf[j]
                    for j in [j for j in self._flow_cache if j < keep]:
                        del self._flow_cache[j]
                    img = np.ascontiguousarray(self.frame(k))
                    enc.stdin.write(img.data)
                enc.stdin.close()
                enc.wait()
            except BaseException:
                enc.kill()
                raise
            finally:
                self.dec.kill()
                self.dec.wait()
            if enc.returncode != 0:
                eerr.seek(0)
                derr.seek(0)
                raise MediaError(f"clip encode failed for {self.clip.id}: "
                                 f"{eerr.read()[-1500:].decode(errors='replace')} "
                                 f"{derr.read()[-500:].decode(errors='replace')}")
        dt = time.perf_counter() - t0
        return {"frames": self.n, "seconds": round(dt, 3), "ms_per_frame": round(1000 * dt / max(self.n, 1), 2),
                "decoded": self.nread, "decode_size": [self.dW, self.dH]}


def _overlay_key(ov) -> list | None:
    if ov is None:
        return None
    st = os.stat(ov.path)
    return [str(Path(ov.path).resolve()), st.st_size, st.st_mtime_ns, round(ov.start, 5), ov.mode,
            round(ov.opacity, 3), ov.box, ov.y]


SCREEN_W = 0.86    # a screen-blended mark spans this much of the frame width
INSET_W = 0.72     # inset card width as a fraction of the frame
INSET_Y = 0.42     # vertical placement of the card's centre band (0 = top, 1 = bottom of the free space)
INSET_BORDER = 0.012  # white card border, fraction of frame width


def overlay_filter(mode: str, ow: int, oh: int, n: int, fps: int, opacity: float,
                   box: list[float] | None = None, y_frac: float | None = None) -> str:
    """FFmpeg filter_complex compositing input 1 (the overlay footage) onto input 0 (the rendered clip),
    exactly `n` frames out. screen: the card fitted to the frame and screen-blended (black disappears,
    bright marks glow through);
    inset: a white-bordered card of the overlay over the clip, which is darkened slightly to seat it."""
    o = max(0.0, min(1.0, opacity))
    pre = ""
    if box is not None:  # crop the overlay frame to its mark first
        x0, y0, x1, y1 = box
        pre = f"crop=iw*{x1 - x0:.4f}:ih*{y1 - y0:.4f}:iw*{x0:.4f}:ih*{y0:.4f},"
    hold = f"tpad=stop_mode=clone:stop_duration={n / fps + 1:.3f}"
    if mode == "difference":
        # a full-frame 9:16 layer (already composed in output space): stretched to the frame, never fitted
        return (f"[1:v]{pre}fps={fps},scale={ow}:{oh},setsar=1,{hold},trim=end_frame={n},setpts=PTS-STARTPTS,format=gbrp[o];"
                f"[0:v]setsar=1,format=gbrp[b];[b][o]blend=all_mode=difference:all_opacity={o:.3f},"
                f"trim=end_frame={n},format=yuv420p[v]")
    if mode == "replace":
        # a full-frame composite made from this clip's own proxy (window.py): it is the picture
        return f"[1:v]{pre}fps={fps},scale={ow}:{oh},setsar=1,{hold},trim=end_frame={n},setpts=PTS-STARTPTS,format=yuv420p[v]"
    if mode == "screen":
        # fitted, not cropped: a 16:9 wordmark stays whole across the 9:16 frame (black pad adds nothing)
        return (f"[1:v]{pre}fps={fps},scale={_even(ow * SCREEN_W)}:{oh}:force_original_aspect_ratio=decrease,"
                f"pad={ow}:{oh}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,{hold},trim=end_frame={n},setpts=PTS-STARTPTS,format=gbrp[o];"
                f"[0:v]setsar=1,format=gbrp[b];[b][o]blend=all_mode=screen:all_opacity={o:.3f},"
                f"trim=end_frame={n},format=yuv420p[v]")
    iw = _even(ow * INSET_W)
    ih = _even(iw * 9 / 16)
    bd = max(2, _even(ow * INSET_BORDER))
    y = int((oh - ih - 2 * bd) * (INSET_Y if y_frac is None else max(0.0, min(1.0, y_frac))))
    return (f"[1:v]{pre}fps={fps},scale={iw}:{ih}:force_original_aspect_ratio=increase,crop={iw}:{ih},setsar=1,"
            f"pad={iw + 2 * bd}:{ih + 2 * bd}:{bd}:{bd}:white,format=yuva420p,"
            f"colorchannelmixer=aa={o:.3f},{hold},trim=end_frame={n},setpts=PTS-STARTPTS[o];"
            f"[0:v]setsar=1,eq=brightness=-0.08:saturation=0.85[b];"
            f"[b][o]overlay=x=(W-w)/2:y={y}:eof_action=repeat,trim=end_frame={n},format=yuv420p[v]")


def composite_overlay(clip: Clip, plan: EditPlan, base: Path, out: Path, ow: int, oh: int, crf: int = 16) -> None:
    """Composite clip.source.overlay onto the rendered proxy `base`, writing exactly the same frame count.
    The overlay is read from (overlay.start - pre_roll/fps) so its first visible frame lines up with the cut."""
    ov = clip.source.overlay
    n = clip.pre_roll + clip.duration_frames + clip.post_roll
    ss = max(0.0, ov.start - clip.pre_roll / plan.fps)
    ff = require_binary("ffmpeg")
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(base), "-ss", f"{ss:.6f}", "-i", ov.path,
           "-filter_complex", overlay_filter(ov.mode, ow, oh, n, plan.fps, ov.opacity, ov.box, ov.y), "-map", "[v]", "-an",
           "-frames:v", str(n), "-r", str(plan.fps), "-color_range", "tv", "-colorspace", "bt709",
           "-color_primaries", "bt709", "-color_trc", "bt709", *encode_args(crf), str(out)]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise MediaError(f"overlay composite failed for {clip.id}: {r.stderr[-1500:].decode(errors='replace')}")


def render_clip(clip: Clip, plan: EditPlan, out_path: Path, *, scale: float = 1.0,
                cache_dir: Path | None = None) -> Path:
    """Render one clip's proxy: exactly pre_roll + duration_frames + post_roll frames at plan.fps, size
    plan.width/height * scale (even). `cache_dir` reuses identical renders (content-keyed hard links)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ow, oh = _even(plan.width * scale), _even(plan.height * scale)
    from .prep import proxy_crf

    crf = proxy_crf(scale)
    cached = Path(cache_dir) / f"r{render_key(clip, plan, ow, oh, crf)}.mp4" if cache_dir else None
    if cached is not None and cached.exists():
        out_path.unlink(missing_ok=True)
        os.link(cached, out_path)
        return out_path
    src = _probe(clip.source.path)
    tmp = out_path.with_name(out_path.stem + ".part.mp4")
    stats = _Renderer(clip, plan.fps, plan.width, plan.height, ow, oh, src, band_of(plan)).run(tmp, crf)
    if clip.source.overlay is not None:
        comp = out_path.with_name(out_path.stem + ".ov.mp4")
        try:
            composite_overlay(clip, plan, tmp, comp, ow, oh, crf)
            comp.replace(tmp)
        except MediaError as e:  # an overlay must never block a render: keep the plain clip
            log.warning("%s", e)
            comp.unlink(missing_ok=True)
    tmp.replace(out_path)
    log.debug("cliprender %s: %s", clip.id, stats)
    if cached is not None:
        cached.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(out_path, cached)
        except FileExistsError:
            pass
    return out_path


def render_stats(clip: Clip, plan: EditPlan, out_path: Path, *, scale: float = 1.0) -> dict:
    """render_clip without the cache, returning timing stats (frames, ms_per_frame, decode size)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ow, oh = _even(plan.width * scale), _even(plan.height * scale)
    return _Renderer(clip, plan.fps, plan.width, plan.height, ow, oh, _probe(clip.source.path),
                     band_of(plan)).run(out_path)

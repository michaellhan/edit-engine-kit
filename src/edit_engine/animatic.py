"""Animatic: a rough cut of an EditPlan in seconds, FFmpeg only (no clip prep, no Remotion).

Good enough to judge shot choice, order, cut timing against the music and the drop; not the look.

    python -m edit_engine.animatic work/jobs/<job> [--frames 300-420] [--width 270 | --scale 0.25]

Picture   every clip is cut straight from its SOURCE file by one ffmpeg (WORKERS at a time, THREADS threads
          each, decoding on VideoToolbox on macOS): input-seeked to source.start, one crop (fill: the 9:16
          window at the track's median zoom, panning along the track's centre (piecewise linear, <= 12 knots)
          when it moves, the geometry of tracking.crop_rect / prep.crop_box, hard watermark boxes avoided;
          fitBlur / fitBlack: the whole frame fitted to the width at cliprender's height; band_blur and
          letterbox bands as cliprender draws them), constant `speed` by setpts (nearest frame, no optical
          flow; a speed ramp plays at its average speed), exactly the visible frame count (fps + trim, the
          last frame held if the source runs out). Gaps are black; where clips overlap, the later one in the
          plan is on top (Remotion's layering). Segments are cached by content in work/cache/animatic/seg, so
          a re-run after changing a few shots only re-cuts those.
Assembly  one ffmpeg: concat demuxer -> frame-exact timestamps (setpts=N) -> contrast/saturation grade,
          flash frames exactly as remotion/src/effects.ts computes them (impactState + flashLook), a dark
          translucent band where each text sits, letterbox bars, a white bar along the bottom on every beat
          (2 frames) -> H.264 (FINAL_PRESET) + AAC.
Audio     the real mixer's un-mastered mix (mixer.mix_to_array: music edit, fades, dialogue levelled and
          ducked, SFX, automation, bass shelf), one gain to target_lufs and ffmpeg's alimiter instead of the
          two-pass master. voice_only pieces use the isolated voice the real render cached, else the
          original audio (demucs never runs here). Plans without audio.mix: source_path start..end. Cached
          by content in work/cache/animatic/audio.
Texts     cannot be drawn (this ffmpeg has no freetype): <out>.txt lists every text with its frames and words,
          every clip's frames + source + in-point, impacts, audio pieces, beats, and what the animatic leaves out.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .edl import Clip, EditPlan

log = logging.getLogger(__name__)

ANIMATIC_VERSION = 2  # bump when segment or audio output changes (invalidates the caches)
WORKERS = 3  # ffmpeg processes at once (shared 10-core Mac: 3 x 2 threads, like prep.py)
THREADS = 2
DEFAULT_WIDTH = 270
SR = 48000
# Mirrors of the real renderer's constants (importing cliprender / tracking costs seconds of scipy + cv2).
FIT_Y = 0.42  # cliprender.FIT_Y: fitted frame top = (out_h - fit_h) * FIT_Y
BG_DARKEN = 0.45  # cliprender.BG_DARKEN
BG_DOWN = 8  # cliprender.BG_DOWN
BG_SIGMA = 6.0  # cliprender.BG_SIGMA (at 1/8 size, per 135 px of width)
MAX_BUG_ZOOM = 1.3  # tracking.MAX_BUG_ZOOM
INVERT_AT, BLOWOUT_AT = 0.3, 0.75  # remotion/src/effects.ts flashLook
TEXT_Y = {"upper": 0.24, "center": 0.5, "lower": 0.69}  # remotion/src/text.ts textBox
# Decode on the Mac's media engine (VideoToolbox): measured on real jobs, the same wall time or better at half
# the CPU (VP9 / H.264 story clips) to a quarter (1080p60 AV1, which dav1d decodes slowly), which matters on a
# shared machine. EDIT_ENGINE_ANIMATIC_HWACCEL=off forces software; a failed hardware cut is retried in software.
PAN_MIN = 0.02  # a track whose crop moves more than this share of the frame pans in the animatic too
PAN_KNOTS_MAX = 12  # knots of the piecewise-linear pan (one per ~0.25 s)
CACHE_MAX_AGE_S = 3 * 86400  # cached segments / mixes unused this long are deleted
# The assembly encode: at 270x480 "superfast" costs ~1/3 of "fast"'s CPU for the same look (measured on a
# 28 s plan: 1.4 s vs 3.8 s of CPU), and this pass is all that runs when every segment is cached.
FINAL_PRESET = "superfast"
# Every segment leaves with the same colour metadata (bt709, limited range): sources differ, and a parameter
# change between concatenated segments would reset the assembly's filtergraph (and its frame counter).
CM = "out_color_matrix=bt709:out_range=tv"
SETPARAMS = "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
SEG_ENCODE = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
              "-threads", str(THREADS)]


# ----------------------------------------------------------------------------------------------- helpers


def _ffmpeg() -> str:
    from .media import require_binary

    return require_binary("ffmpeg")


def _identity(path: str | Path) -> str | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return f"{Path(path).resolve()}|{st.st_size}|{st.st_mtime_ns}"


def _sha(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:20]


def _atomic_write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    if isinstance(data, str):
        tmp.write_text(data)
    else:
        tmp.write_bytes(data)
    tmp.replace(path)


def _tmp_beside(path: Path) -> Path:
    return path.with_name(f".{path.stem}.{os.getpid()}.{threading.get_ident()}.tmp{path.suffix}")


def _prune(directory: Path, max_age_s: float = CACHE_MAX_AGE_S) -> None:
    """Delete cache files not used (mtime: reuse touches them) for max_age_s."""
    if not directory.is_dir():
        return
    cutoff = time.time() - max_age_s
    for e in os.scandir(directory):
        try:
            if e.is_file() and e.stat().st_mtime < cutoff:
                os.unlink(e.path)
        except OSError:
            pass


def _even(v: float) -> int:
    return max(2, int(round(v / 2)) * 2)


def _even_floor(v: float) -> int:
    return max(0, int(v) // 2 * 2)


def _enable(frames) -> str:
    """ffmpeg timeline expression true on exactly these output frame indices (runs -> between())."""
    runs: list[list[int]] = []
    for f in sorted(set(int(x) for x in frames)):
        if runs and f == runs[-1][1] + 1:
            runs[-1][1] = f
        else:
            runs.append([f, f])
    return "+".join(f"between(n,{a},{b})" if b > a else f"eq(n,{a})" for a, b in runs)


def _color(c: str, default: str = "white") -> str:
    c = (c or "").strip()
    if c.startswith("#"):
        h = c[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        if len(h) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in h):
            return "0x" + h.lower()
    return default


def parse_frames(spec: str, duration: int) -> tuple[int, int]:
    """'300-420' -> (300, 420): timeline frames [A, B), B exclusive; '300-' = to the end. Clamped to the plan."""
    s = spec.replace(":", "-").strip()
    a_s, _, b_s = s.partition("-")
    a = int(a_s) if a_s.strip() else 0
    b = int(b_s) if b_s.strip() else duration
    a, b = max(0, min(a, duration)), max(0, min(b, duration))
    if b <= a:
        raise ValueError(f"empty frame range {spec!r} (plan has {duration} frames)")
    return a, b


# ----------------------------------------------------------------------------------------------- probing


@dataclass(frozen=True)
class SrcInfo:
    w: int  # display size (rotation applied, as ffmpeg's autorotate decodes it)
    h: int
    fps: float
    duration: float
    codec: str = ""


def _probe_one(path: str) -> SrcInfo:
    from fractions import Fraction

    from .media import MediaError, _rotation, ffprobe_json

    data = ffprobe_json(Path(path))
    v = next((x for x in data.get("streams", []) if x.get("codec_type") == "video"), None)
    if v is None:
        raise MediaError(f"no video stream in {path}")
    fps = 30.0
    for k in ("avg_frame_rate", "r_frame_rate"):
        rate = v.get(k)
        if rate and rate != "0/0":
            fps = float(Fraction(rate))
            break
    if not 1.0 <= fps <= 1000.0:
        fps = 30.0
    w, h = int(v["width"]), int(v["height"])
    if _rotation(v) in (90, 270):
        w, h = h, w
    duration = float(v.get("duration") or data.get("format", {}).get("duration") or 0.0)
    return SrcInfo(w, h, fps, duration, str(v.get("codec_name") or ""))


def probe_sources(paths, cache_dir: Path) -> dict[str, SrcInfo | None]:
    """Size / fps / duration / codec per source (None = missing or unreadable), cached by file identity."""
    cache_file = cache_dir / "probe.json"
    try:
        cache = json.loads(cache_file.read_text())
    except (OSError, ValueError):
        cache = {}
    out: dict[str, SrcInfo | None] = {}
    todo = []
    for p in dict.fromkeys(paths):
        ident = _identity(p)
        if ident is None:
            out[p] = None
        elif len(cache.get(ident) or []) == 5:
            out[p] = SrcInfo(*cache[ident])
        else:
            todo.append((p, ident))

    def one(item):
        p, ident = item
        try:
            return p, ident, _probe_one(p)
        except Exception as exc:  # noqa: BLE001 - an unreadable source becomes a black segment
            log.warning("animatic: cannot probe %s (%s)", p, exc)
            return p, ident, None

    if todo:
        with ThreadPoolExecutor(max_workers=min(4, len(todo))) as pool:
            for p, ident, info in pool.map(one, todo):
                out[p] = info
                if info is not None:
                    cache[ident] = [info.w, info.h, info.fps, info.duration, info.codec]
        try:
            _atomic_write(cache_file, json.dumps(cache))
        except OSError:
            pass
    return out


# ----------------------------------------------------------------------------------------------- geometry


def band_for(letterbox: float) -> float:
    """cliprender.band_for: visible picture height share between letterbox bars."""
    return 1.0 if letterbox < 0.01 else max(0.2, 1.0 - 2.0 * min(letterbox, 0.4))


def _base_crop(W: int, H: int, ow: int, oh: int) -> tuple[int, int]:
    """tracking.base_crop: the largest ow:oh window of the source (even px)."""
    target = ow / oh
    if W / H > target:
        ch = H - H % 2
        return int(round(ch * target / 2)) * 2, ch
    cw = W - W % 2
    return cw, min(int(round(cw / target / 2)) * 2, H - H % 2)


def _crop_rect(W, H, ow, oh, cx, cy, zoom, bottom=None) -> tuple[float, float, float, float]:
    """tracking.crop_rect for one (cx, cy, zoom)."""
    cw0, ch0 = _base_crop(W, H, ow, oh)
    z = max(float(zoom), 1.0)
    floor_y = float(H)
    if bottom is not None and 0.0 < bottom < 1.0:
        floor_y = bottom * H
        z = max(z, min(MAX_BUG_ZOOM, ch0 / floor_y))
    w, h = cw0 / z, ch0 / z
    x = min(max(cx * W - w / 2, 0.0), W - w)
    y = min(max(cy * H - h / 2, 0.0), max(0.0, min(H, floor_y) - h))
    return x, y, w, h


def _hard_boxes(boxes) -> list[list[float]]:
    return [list(b[:4]) for b in (boxes or []) if len(b) > 4 and b[4] >= 1.0]


def _avoid_hard(x: float, y: float, w: float, h: float, W: int, H: int, boxes) -> float:
    """cliprender.avoid_hard for one crop: x moved as little as possible off the declared watermarks."""
    px = [(b[0] * W, b[1] * H, b[2] * W, b[3] * H) for b in _hard_boxes(boxes)]
    rows = [b for b in px if min(y + h, b[3]) > max(y, b[1])]
    if not rows:
        return x

    def cover(xo: float) -> float:
        return sum(max(0.0, min(xo + w, b[2]) - max(xo, b[0])) * (b[3] - b[1]) for b in rows)

    if cover(x) <= 0:
        return x
    cands = [min(max(c, 0.0), W - w) for c in {x, *(b[2] for b in rows), *(b[0] - w for b in rows)}]
    return min(cands, key=lambda c: (round(cover(c)), abs(c - x)))


def _fit_trim(boxes, crop_bottom=None, max_cut: float = 0.25) -> tuple[float, float]:
    """cliprender.fit_trim: (top, bottom) fractions a fitted clip cuts off (edge watermarks, scorebug)."""
    top, bottom = 0.0, 1.0 if crop_bottom is None else float(crop_bottom)
    for _x0, y0, _x1, y1 in _hard_boxes(boxes):
        if y0 <= 0.02 and y1 <= max_cut:
            top = max(top, y1)
        elif y1 >= bottom - 0.02 and y0 >= bottom - max_cut:
            bottom = min(bottom, y0)
    return top, bottom


def _track_arr(track) -> np.ndarray:
    arr = np.asarray(track, dtype=float).reshape(-1, 4)
    arr = arr[np.argsort(arr[:, 0], kind="stable")]
    _, keep = np.unique(arr[:, 0], return_index=True)
    return arr[keep]


def track_median(track, t0: float, t1: float) -> tuple[float, float, float]:
    """Median (cx, cy, zoom) of a [t, cx, cy, zoom] track over source times [t0, t1] (linear interpolation,
    held beyond the first / last sample, like tracking.interp_track)."""
    arr = _track_arr(track)
    if len(arr) == 1:
        return float(arr[0, 1]), float(arr[0, 2]), float(arr[0, 3])
    ts = np.linspace(t0, t1, 41) if t1 > t0 else np.array([t0])
    return tuple(float(np.median(np.interp(ts, arr[:, 0], arr[:, i]))) for i in (1, 2, 3))  # type: ignore[return-value]


def _pan_expr(taus, vals) -> str:
    """ffmpeg expression of `t` (seconds since the segment's first frame): piecewise linear through
    (taus[i], vals[i]), held before the first and after the last knot."""
    v = [round(float(x), 1) for x in vals]
    expr = f"{v[-1]}"
    for i in range(len(taus) - 2, -1, -1):
        t0, t1 = float(taus[i]), float(taus[i + 1])
        slope = (v[i + 1] - v[i]) / max(t1 - t0, 1e-6)
        expr = f"if(lt(t,{t1:.4f}),{v[i]}+({slope:.3f})*(t-{t0:.4f}),{expr})"
    return f"if(lt(t,{float(taus[0]):.4f}),{v[0]},{expr})"


def fill_crop(clip: Clip, W: int, H: int, pw: int, ph: int, t0: float, t1: float) -> tuple[int, int, str, str]:
    """(w, h, x, y) of a fill clip's crop at aspect pw:ph over source times [t0, t1], in source px: w, h even
    ints at the track's median zoom; x, y numbers, or (a track that pans more than PAN_MIN of the width)
    ffmpeg expressions of `t` that follow the track's centre through PAN_KNOTS_MAX knots."""
    src = clip.source

    def even_box(x: float, y: float, w: float, h: float) -> tuple[int, int, int, int]:
        w_i, h_i = min(_even(w), W - W % 2), min(_even(h), H - H % 2)
        return w_i, h_i, max(0, min(_even_floor(x), W - w_i)), max(0, min(_even_floor(y), H - h_i))

    if src.track:
        cx, cy, z = track_median(src.track, t0, t1)
        x, y, w, h = _crop_rect(W, H, pw, ph, cx, cy, z, src.crop_bottom)
        w_i, h_i, x_i, y_i = even_box(_avoid_hard(x, y, w, h, W, H, src.avoid_boxes), y, w, h)
        arr = _track_arr(src.track)
        if len(arr) > 1 and t1 > t0:
            k = int(min(PAN_KNOTS_MAX, max(2, round((t1 - t0) / 0.25) + 1)))
            ts = np.linspace(t0, t1, k)
            cxs, cys = np.interp(ts, arr[:, 0], arr[:, 1]), np.interp(ts, arr[:, 0], arr[:, 2])
            xs, ys = [], []
            for cxi, cyi in zip(cxs, cys, strict=True):
                xi, yi, _, _ = _crop_rect(W, H, pw, ph, cxi, cyi, z, src.crop_bottom)
                xi = _avoid_hard(xi, yi, w, h, W, H, src.avoid_boxes)
                xs.append(min(max(xi, 0.0), W - w_i))
                ys.append(min(max(yi, 0.0), H - h_i))
            if max(np.ptp(xs) / W, np.ptp(ys) / H) > PAN_MIN:
                return w_i, h_i, f"'{_pan_expr(ts - t0, xs)}'", f"'{_pan_expr(ts - t0, ys)}'"
        return w_i, h_i, str(x_i), str(y_i)
    if src.crop_bottom is not None:
        x, y, w, h = _crop_rect(W, H, pw, ph, src.subject_x, src.subject_y, 1.0, src.crop_bottom)
    else:
        from .prep import crop_box  # light: prep imports only edl + media

        cw, ch, x0, y0 = crop_box(W, H, pw, ph, src.subject_x, src.subject_y, src.avoid_boxes)
        x, y, w, h = float(x0), float(y0), float(cw), float(ch)
    w_i, h_i, x_i, y_i = even_box(_avoid_hard(x, y, w, h, W, H, src.avoid_boxes), y, w, h)
    return w_i, h_i, str(x_i), str(y_i)


def _darken(k: float) -> str:
    return f"lutyuv=y=16+(val-16)*{k:.3f}:u=128+(val-128)*{k:.3f}:v=128+(val-128)*{k:.3f}"


def picture_filter(clip: Clip, info: SrcInfo, plan: EditPlan, ow: int, oh: int, t0: float, t1: float) -> str:
    """Filtergraph (one input, one output) from a decoded source frame to the ow x oh yuv420p picture."""
    src = clip.source
    W, H = info.w, info.h
    band = band_for(float(getattr(plan.look.grade, "letterbox", 0.0) or 0.0))
    sw, sh = max(4, ow // BG_DOWN), max(4, oh // BG_DOWN)
    sigma = BG_SIGMA * sw / 135.0
    if src.layout == "fill":
        blur_bg = False
        bb = float(getattr(src, "band_blur", 0.0) or 0.0)
        if 0.05 < bb < 1.0:  # band over a blurred copy of itself
            band, blur_bg = min(band, bb), True
        ph = max(2, int(round(plan.height * band))) if band < 1.0 else plan.height
        bh = _even(oh * band) if band < 1.0 else oh
        w, h, x, y = fill_crop(clip, W, H, plan.width, ph, t0, t1)
        g = f"crop=w={w}:h={h}:x={x}:y={y},scale={ow}:{bh}:flags=bilinear:{CM},format=yuv420p"
        if bh < oh:
            top = (oh - bh) // 2
            if blur_bg:
                g += (f",split[p][q];[q]scale={sw}:{sh}:flags=area:{CM},gblur=sigma={sigma:.2f},"
                      f"{_darken(BG_DARKEN * 0.8)},scale={ow}:{oh}:flags=bilinear[bg];[bg][p]overlay=0:{top}")
            else:
                g += f",pad={ow}:{oh}:0:{top}:black"
        return g
    # fitBlur / fitBlack: the whole frame (minus edge watermarks / a scorebug) fitted to the width
    top, bottom = _fit_trim(src.avoid_boxes, src.crop_bottom)
    trimmed = top > 0 or bottom < 1.0
    y0 = _even(H * top) if top > 0 else 0
    hf = max(2, _even(H * bottom) - y0) if trimmed else H
    wc = W - W % 2
    pre = f"crop={wc}:{hf}:0:{y0}," if trimmed else ""
    fs = min(ow / W, oh / hf)
    fw, fh = min(ow, _even(W * fs)), min(oh, _even(hf * fs))
    fit_y = 0.5 if src.layout == "fitBlack" and band < 1.0 else FIT_Y
    X = _even_floor(max(0, (ow - fw) // 2))
    Y = max(0, int(round((oh - fh) * fit_y)) // 2 * 2)
    if src.layout == "fitBlur":
        asp = ow / oh
        if wc / hf > asp:
            cw = min(wc, _even(hf * asp))
            bgcrop = f"crop={cw}:{hf}:{_even_floor((wc - cw) / 2)}:0"
        else:
            ch = min(hf, _even(wc / asp))
            bgcrop = f"crop={wc}:{ch}:0:{_even_floor((hf - ch) / 2)}"
        return (f"{pre}split[f][b];[b]{bgcrop},scale={sw}:{sh}:flags=area:{CM},format=yuv420p,gblur=sigma={sigma:.2f},"
                f"{_darken(BG_DARKEN)},scale={ow}:{oh}:flags=bilinear[bg];"
                f"[f]scale={fw}:{fh}:flags=bilinear:{CM},format=yuv420p[fg];[bg][fg]overlay={X}:{Y}")
    return f"{pre}scale={fw}:{fh}:flags=bilinear:{CM},format=yuv420p,pad={ow}:{oh}:{X}:{Y}:black"


# ----------------------------------------------------------------------------------------------- segments


def avg_speed(clip: Clip) -> float:
    """Constant speed, or a speed ramp's mean over the clip (easing ignored): the in- and out-points stay
    close to the real render's; motion inside the clip is uniform."""
    keys = sorted(clip.source.speed_keys, key=lambda k: k.frame)
    if not keys:
        return max(1e-3, float(clip.speed))
    kf = np.array([k.frame for k in keys], dtype=float)
    kv = np.array([k.value for k in keys], dtype=float)
    u = np.arange(max(1, clip.duration_frames)) + 0.5
    return max(1e-3, float(np.interp(u, kf, kv).mean()))


@dataclass
class Seg:
    t0: int  # first timeline frame
    n: int  # frames
    idx: int = -1  # clip index in plan.clips, -1 = black
    src: str = ""
    start: float = 0.0  # source seconds of the first frame
    speed: float = 1.0
    vf: str = ""
    key: str = ""
    path: Path | None = None
    note: str = ""
    cached: bool = False
    hw: bool = False  # decode with VideoToolbox (not part of the cache key: same picture)


def owners(plan: EditPlan) -> np.ndarray:
    """Clip index shown on every timeline frame (-1 = nothing): clips painted in plan order, later on top."""
    own = np.full(plan.duration_frames, -1, dtype=np.int64)
    for i, c in enumerate(plan.clips):
        a, b = max(0, c.from_frame), min(plan.duration_frames, c.from_frame + c.duration_frames)
        if b > a:
            own[a:b] = i
    return own


def plan_segments(plan: EditPlan, a: int, b: int, ow: int, oh: int, infos: dict[str, SrcInfo | None],
                  seg_dir: Path) -> list[Seg]:
    fps = plan.fps
    own = owners(plan)[a:b]
    segs: list[Seg] = []
    i = 0
    while i < len(own):
        j = i
        while j < len(own) and own[j] == own[i]:
            j += 1
        t0, n, idx = a + i, j - i, int(own[i])
        i = j
        if idx < 0:
            segs.append(Seg(t0, n))
            continue
        c = plan.clips[idx]
        info = infos.get(c.source.path)
        notes = []
        if t0 > c.from_frame or t0 + n < c.from_frame + c.duration_frames:
            notes.append(f"shows {t0}-{t0 + n} of {c.from_frame}-{c.from_frame + c.duration_frames}")
        if info is None:
            segs.append(Seg(t0, n, idx, note="; ".join(notes + ["source missing or unreadable: black"])))
            continue
        speed = avg_speed(c)
        start = float(c.source.start) + (t0 - c.from_frame) * speed / fps
        span = n * speed / fps
        if info.duration > 0 and start > info.duration - 1.0 / max(info.fps, 1.0):
            notes.append(f"in-point {start:.2f}s past the source end {info.duration:.2f}s: last frame held")
            start = max(0.0, info.duration - 0.5)
        vf = picture_filter(c, info, plan, ow, oh, start, start + span)
        segs.append(Seg(t0, n, idx, c.source.path, start, speed, vf, note="; ".join(notes),
                        hw=_use_hw()))
    for s in segs:
        if s.idx < 0 or not s.vf:
            s.key = _sha(["black", ANIMATIC_VERSION, s.n, ow, oh, fps])
        else:
            s.key = _sha([ANIMATIC_VERSION, _identity(s.src), round(s.start, 4), s.n, round(s.speed, 5), s.vf, fps])
        s.path = seg_dir / f"{s.key}.mp4"
    return segs


def _use_hw() -> bool:
    return sys.platform == "darwin" and os.environ.get("EDIT_ENGINE_ANIMATIC_HWACCEL", "on").strip().lower() != "off"


def _black_cmd(ff: str, n: int, ow: int, oh: int, fps: int, out: Path) -> list[str]:
    return [ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
            f"color=c=black:s={ow}x{oh}:r={fps}", "-vf", f"format=yuv420p,setsar=1,{SETPARAMS}", "-frames:v", str(n),
            *SEG_ENCODE, str(out)]


def render_segment(seg: Seg, ow: int, oh: int, fps: int) -> Seg:
    """Cut one segment into its cache file (exactly seg.n frames); a failed cut becomes black."""
    assert seg.path is not None
    if seg.path.exists():
        try:
            os.utime(seg.path)
        except OSError:
            pass
        seg.cached = True
        return seg
    seg.path.parent.mkdir(parents=True, exist_ok=True)
    ff = _ffmpeg()
    tmp = _tmp_beside(seg.path)
    if seg.idx < 0 or not seg.vf:
        cmd = _black_cmd(ff, seg.n, ow, oh, fps, tmp)
    else:
        span = seg.n * seg.speed / fps + 0.25
        vf = (f"{seg.vf},setsar=1,{SETPARAMS},setpts=(PTS-STARTPTS)/{seg.speed:.6f},fps={fps},"
              f"tpad=stop=-1:stop_mode=clone,trim=end_frame={seg.n},setpts=PTS-STARTPTS")
        cmd = [ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-filter_threads", "1",
               "-threads", str(THREADS), *(["-hwaccel", "videotoolbox"] if seg.hw else []),
               "-ss", f"{seg.start:.4f}", "-t", f"{span:.4f}", "-i", seg.src,
               "-an", "-sn", "-dn", "-vf", vf, "-frames:v", str(seg.n), "-fps_mode", "passthrough",
               *SEG_ENCODE, str(tmp)]
    proc = subprocess.run(cmd, capture_output=True)
    if (proc.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0) and seg.hw:
        tmp.unlink(missing_ok=True)
        seg.hw = False  # hardware decode refused this stream: software
        return render_segment(seg, ow, oh, fps)
    if proc.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        err = proc.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no output"]
        log.warning("animatic: segment at frame %d failed (%s); black instead", seg.t0, err[0])
        seg.note = "; ".join(x for x in (seg.note, f"cut failed ({err[0][:120]}): black") if x)
        tmp.unlink(missing_ok=True)
        seg.key = _sha(["black", ANIMATIC_VERSION, seg.n, ow, oh, fps])
        seg.path = seg.path.with_name(f"{seg.key}.mp4")
        seg.vf = ""
        return render_segment(seg, ow, oh, fps)
    tmp.replace(seg.path)
    return seg


# ----------------------------------------------------------------------------------------------- audio


def _voice_cache_file(path: str, start: float, duration: float, audio_cache: Path) -> Path | None:
    """The isolated-voice cache file voice.isolated_voice would read (a mirror of voice._key, used only for
    the animatic's own cache key: the mix itself asks voice._key)."""
    try:
        st = Path(path).stat()
    except OSError:
        return None
    ident = f"{Path(path).resolve()}|{st.st_size}|{int(st.st_mtime)}|{start:.4f}|{duration:.4f}|{SR}|htdemucs|1"
    return audio_cache / "voice" / f"{hashlib.sha1(ident.encode()).hexdigest()[:20]}.npy"


def _silence(ff: str, dur: float, out: Path) -> None:
    subprocess.run([ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"anullsrc=r={SR}:cl=stereo", "-t", f"{dur:.6f}", "-c:a", "pcm_f32le", str(out)], check=True)


def _legacy_audio(plan: EditPlan, out: Path) -> list[str]:
    ff = _ffmpeg()
    dur = plan.duration_frames / plan.fps
    au = plan.audio
    if not au.source_path or _identity(au.source_path) is None:
        _silence(ff, dur, out)
        return [f"music file missing ({au.source_path}): silent"]
    fade = au.fade_out_frames / plan.fps
    vol = f",volume={au.volume:.4f}" if abs(au.volume - 1.0) > 1e-6 else ""
    proc = subprocess.run(
        [ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{au.start:.6f}", "-i", au.source_path,
         "-t", f"{dur:.6f}", "-vn", "-af", f"afade=t=out:st={max(0.0, dur - fade):.4f}:d={fade:.4f}{vol},apad",
         "-ar", str(SR), "-ac", "2", "-c:a", "pcm_f32le", str(out)], capture_output=True)
    if proc.returncode != 0:
        _silence(ff, dur, out)
        return [f"music decode failed ({proc.stderr.decode(errors='replace')[-200:]}): silent"]
    return [f"music {Path(au.source_path).name} {au.start:.3f}-{au.end:.3f}s (no audio.mix: plain cut, as prep_audio)"]


def _mix_audio(plan: EditPlan, out: Path, audio_cache: Path) -> list[str]:
    """The real mixer's un-mastered mix, one gain to target_lufs (the limiter runs in the final pass)."""
    import soundfile as sf

    from . import mixer
    from .voice import _key as voice_key

    mix = plan.audio.mix.model_copy(deep=True)
    notes = []
    for d in mix.dialogue:
        if not d.voice_only:
            continue
        length = int(round((d.src_end - d.src_start) * mixer.SR))
        try:
            f = audio_cache / "voice" / f"{voice_key(Path(d.path), d.src_start, length / mixer.SR, mixer.SR)}.npy"
            ok = f.exists() and f.with_suffix(".json").exists()
        except OSError:
            ok = False
        if not ok:
            d.voice_only = False  # never run demucs for an animatic
            notes.append(f"dialogue {Path(d.path).name} {d.src_start:.2f}s: voice_only but no cached isolated "
                         f"voice yet: original audio (bed included)")
    y, info = mixer.mix_to_array(mix, fps=plan.fps, duration_frames=plan.duration_frames, cache_dir=audio_cache)
    lufs = mixer.integrated_lufs(y)
    if np.isfinite(lufs):
        y = y * mixer.db2lin(mix.target_lufs - lufs)
    tmp = _tmp_beside(out)
    sf.write(tmp, y.astype(np.float32), mixer.SR, subtype="FLOAT", format="WAV")
    tmp.replace(out)
    played = [d for d in mix.dialogue if int(round((d.src_end - d.src_start) * mixer.SR)) > 0]
    for d, rec in zip(played, info.get("dialogue", []), strict=False):
        if "voice" in rec:
            notes.append(f"dialogue {Path(d.path).name} {d.src_start:.2f}s: {rec['voice']} voice "
                         f"(bed {rec.get('bed_db', 0):+.1f} dB vs voice)")
    return notes


def build_audio(plan: EditPlan, audio_dir: Path, audio_cache: Path) -> tuple[Path, list[str], bool]:
    """(wav of the whole plan, notes, cached?) - the mix cached by content (plan audio + file identities)."""
    au = plan.audio
    files: list[str] = [au.source_path] if au.mix is None else []
    voice: list[str | None] = []
    if au.mix is not None:
        files += [p.path for p in au.mix.music] + [d.path for d in au.mix.dialogue]
        for d in au.mix.dialogue:
            if d.voice_only:
                length = int(round((d.src_end - d.src_start) * SR))
                f = _voice_cache_file(d.path, d.src_start, length / SR, audio_cache)
                voice.append(str(f.exists()) if f is not None else None)
    key = _sha([ANIMATIC_VERSION, au.model_dump(mode="json"), plan.fps, plan.duration_frames,
                [_identity(f) for f in files], voice])
    out = audio_dir / f"{key}.wav"
    meta = out.with_suffix(".json")
    if out.exists() and meta.exists():
        try:
            os.utime(out)
            os.utime(meta)
            return out, json.loads(meta.read_text()), True
        except (OSError, ValueError):
            pass
    audio_dir.mkdir(parents=True, exist_ok=True)
    notes: list[str]
    if au.mix is None:
        notes = _legacy_audio(plan, out)
    else:
        try:
            notes = _mix_audio(plan, out, audio_cache)
        except Exception as exc:  # noqa: BLE001 - the animatic must not fail on the mix
            log.warning("animatic: mix failed (%s); plain music cut instead", exc)
            notes = [f"mix failed ({exc}); plain music cut"] + _legacy_audio(plan, out)
    _atomic_write(meta, json.dumps(notes))
    return out, notes, False


# ----------------------------------------------------------------------------------------------- assembly


def flash_frames(plan: EditPlan, a: int, b: int) -> tuple[dict[float, list[int]], list[int]]:
    """({overlay alpha: output frames}, inverted output frames) in [a, b): effects.ts impactState's flash level
    through flashLook (color / invert / mixed)."""
    look = plan.look
    level: dict[int, float] = {}
    for imp in plan.impacts:
        if imp.kind != "flash" or imp.duration_frames <= 0:
            continue
        for age in range(imp.duration_frames):
            f = imp.frame + age
            if a <= f < b:
                v = look.flash_opacity * imp.intensity * (1 - age / imp.duration_frames) ** 2
                level[f] = max(level.get(f, 0.0), v)
    over: dict[float, list[int]] = {}
    inv: list[int] = []
    mode = getattr(look, "flash_mode", "color")
    for f, v in sorted(level.items()):
        v = min(1.0, max(0.0, v))
        if v <= 0.004:
            continue
        if mode == "invert":
            if v >= INVERT_AT:
                inv.append(f - a)
        elif mode == "mixed":
            if v >= BLOWOUT_AT:
                over.setdefault(1.0, []).append(f - a)
            elif v >= INVERT_AT:
                inv.append(f - a)
        else:
            over.setdefault(round(v, 2), []).append(f - a)
    return over, inv


def overlay_chain(plan: EditPlan, a: int, b: int, ow: int, oh: int) -> str:
    """Video filters of the assembly pass (output frame n = timeline frame a + n)."""
    fps = plan.fps
    f = [f"settb=1/{fps}", "setpts=N"]
    g = plan.look.grade
    c, s, br = (float(getattr(g, k, 1.0)) for k in ("contrast", "saturate", "brightness"))
    if abs(c - 1) > 0.01 or abs(s - 1) > 0.01 or abs(br - 1) > 0.01:
        f.append(f"eq=contrast={c:.3f}:saturation={s:.3f}:brightness={(br - 1) * 0.5:.3f}")
    # where each text sits (it cannot be drawn: no freetype)
    th = max(8, int(round(oh * 0.07)))
    for t in plan.texts:
        s0, s1 = max(t.from_frame, a) - a, min(t.from_frame + t.duration_frames, b) - a - 1
        if s1 < s0:
            continue
        yc = min(0.8, max(0.12, t.y)) if t.y > 0 else (
            0.74 if (t.position == "lower" and t.preset == "subtitle") else TEXT_Y.get(t.position, 0.5))
        y = int(round(oh * yc - th / 2))
        f.append(f"drawbox=x=0:y={y}:w=iw:h={th}:color=black@0.35:t=fill:enable='{_enable(range(s0, s1 + 1))}'")
    over, inv = flash_frames(plan, a, b)
    if inv:
        f.append(f"negate=enable='{_enable(inv)}'")
    col = _color(plan.look.flash_color)
    for alpha, frames in sorted(over.items()):
        f.append(f"drawbox=x=0:y=0:w=iw:h=ih:color={col}@{alpha:.2f}:t=fill:enable='{_enable(frames)}'")
    lb = float(getattr(g, "letterbox", 0.0) or 0.0)
    if lb >= 0.01:
        bar = int(round(oh * min(lb, 0.4)))
        f.append(f"drawbox=x=0:y=0:w=iw:h={bar}:color=black:t=fill")
        f.append(f"drawbox=x=0:y=ih-{bar}:w=iw:h={bar}:color=black:t=fill")
    ticks = [x - a + k for x in plan.beat_frames for k in (0, 1) if a <= x + k < b]
    if ticks:
        bh = max(3, oh // 80)
        f.append(f"drawbox=x=0:y=ih-{bh}:w=iw:h={bh}:color=white@0.9:t=fill:enable='{_enable(ticks)}'")
    return ",".join(f)


def _concat_line(p: Path) -> str:
    return "file '" + str(p).replace("'", "'\\''") + "'\n"


def assemble(plan: EditPlan, segs: list[Seg], wav: Path, a: int, b: int, ow: int, oh: int, out: Path) -> None:
    fps = plan.fps
    n = b - a
    lst = _tmp_beside(out.with_suffix(".ffconcat"))
    lst.write_text("ffconcat version 1.0\n" + "".join(_concat_line(s.path) for s in segs))
    tmp = _tmp_beside(out)
    try:
        cmd = [_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-filter_threads", str(THREADS),
               "-reinit_filter", "0", "-f", "concat", "-safe", "0", "-i", str(lst),
               "-ss", f"{a / fps:.6f}", "-t", f"{n / fps:.6f}", "-i", str(wav),
               "-filter_complex",
               f"[0:v]{overlay_chain(plan, a, b, ow, oh)}[v];"
               f"[1:a]alimiter=limit=0.944:level=false:latency=true,apad[a]",
               "-map", "[v]", "-map", "[a]", "-frames:v", str(n), "-t", f"{n / fps:.6f}",
               "-c:v", "libx264", "-preset", FINAL_PRESET, "-crf", "23", "-pix_fmt", "yuv420p", "-threads", str(THREADS),
               "-r", str(fps), "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), "-movflags", "+faststart", str(tmp)]
        proc = subprocess.run(cmd, capture_output=True)
        if proc.returncode != 0:
            raise RuntimeError(f"animatic assembly failed: {proc.stderr.decode(errors='replace')[-1500:]}")
        tmp.replace(out)
    finally:
        lst.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)


# ----------------------------------------------------------------------------------------------- listing


def _fmt_s(frames: int, fps: int) -> str:
    return f"{frames / fps:6.2f}"


LEFT_OUT = ("transitions (straight cuts; kinds listed per clip), clip zoom_from/zoom_to, keyframed tracks, avant fx "
            "events, shake and punch impacts, text rendering (bands mark where texts sit), vignette / tint / "
            "grain / sepia, zoom changes along a track (median zoom; pans are followed), speed-ramp curves (average speed), "
            "optical-flow slow motion and motion blur (nearest frame), clip overlays, HDR tone mapping, the "
            "two-pass loudness master (one gain + limiter)")


def write_listing(plan: EditPlan, plan_path: Path, txt: Path, segs: list[Seg], audio_notes: list[str],
                  a: int, b: int) -> None:
    fps = plan.fps
    m = plan.meta
    L = [f"animatic of {plan_path}",
         f"style {m.style}  topic {m.topic or '-'}  {plan.duration_frames} frames = {plan.duration_frames / fps:.2f} s "
         f"@ {fps} fps  tempo {m.tempo:.1f}",
         f"rendered frames {a}-{b} (B exclusive)" if (a, b) != (0, plan.duration_frames) else "rendered: whole plan",
         "", "CLIPS  timeline [from, to)  seconds  source @ in-out (s)  speed  layout  transition"]
    seg_notes: dict[int, list[str]] = {}
    for s in segs:
        if s.idx >= 0 and s.note:
            seg_notes.setdefault(s.idx, []).append(s.note)
    for i, c in enumerate(plan.clips):
        sp = avg_speed(c)
        e = c.from_frame + c.duration_frames
        src_end = c.source.start + c.duration_frames * sp / fps
        ramp = f" (ramp, avg {sp:.2f}x)" if c.source.speed_keys else ""
        tr = c.transition_in.kind + (f" {c.transition_in.frames}f" if c.transition_in.frames else "")
        line = (f"  {c.id:<6} {c.from_frame:5d}-{e:<5d} {_fmt_s(c.from_frame, fps)}-{_fmt_s(e, fps).strip():<6}  "
                f"{Path(c.source.path).name} @ {c.source.start:.3f}-{src_end:.3f}  {c.speed:.2f}x{ramp}  "
                f"{c.source.layout}  {tr}")
        if c.role or c.section:
            line += f"  [{'/'.join(x for x in (c.section, c.role) if x)}]"
        if c.zoom_from != 1.0 or c.zoom_to != 1.0:
            line += f"  zoom {c.zoom_from:.2f}->{c.zoom_to:.2f}"
        if c.source.overlay is not None:
            line += f"  overlay {c.source.overlay.mode} (not shown)"
        L.append(line)
        for note in seg_notes.get(i, []):
            L.append(f"         ! {note}")
    gaps = [s for s in segs if s.idx < 0]
    if gaps:
        L.append("  black: " + ", ".join(f"{s.t0}-{s.t0 + s.n}" for s in gaps))
    L += ["", "TEXTS  timeline [from, to)  preset/position  text"]
    for t in plan.texts:
        e = t.from_frame + t.duration_frames
        pos = f"y={t.y:.2f}" if t.y > 0 else t.position
        L.append(f"  {t.from_frame:5d}-{e:<5d} {_fmt_s(t.from_frame, fps)}s  {t.preset}/{pos}  {t.text!r}")
        if t.words:
            L.append("         words: " + " ".join(f"{w.text}{'*' if w.emph else ''}@{w.frame}" for w in t.words))
    if not plan.texts:
        L.append("  (none)")
    L += ["", "IMPACTS  frame  kind  intensity  frames"]
    L += [f"  {i.frame:5d}  {i.kind:<5} {i.intensity:.2f}  {i.duration_frames}" for i in plan.impacts] or ["  (none)"]
    L += ["", "AUDIO"]
    au = plan.audio
    if au.mix is not None:
        for p in au.mix.music:
            L.append(f"  music     {Path(p.path).name} {p.src_start:.3f}-{p.src_end:.3f}s at {p.at_frame} "
                     f"gain {p.gain_db:+.1f} dB fades {p.fade_in_frames}/{p.fade_out_frames}f {p.treatment}")
        for d in au.mix.dialogue:
            at_end = d.at_frame + int(round((d.src_end - d.src_start) * fps))
            L.append(f"  dialogue  {Path(d.path).name} {d.src_start:.3f}-{d.src_end:.3f}s at {d.at_frame}-{at_end} "
                     f"gain {d.gain_db:+.1f} dB duck {d.duck_db:+.1f} dB" + ("  voice_only" if d.voice_only else "")
                     + (f"  reverb {d.reverb:.2f}" if d.reverb else ""))
        for x in au.mix.sfx:
            L.append(f"  sfx       {x.kind} at {x.at_frame} gain {x.gain_db:+.1f} dB")
        for x in au.mix.automation:
            L.append(f"  automation {x.from_frame}-{x.to_frame} lowpass {x.lowpass_from_hz:.0f}->{x.lowpass_to_hz:.0f} Hz "
                     f"gain {x.gain_db:+.1f} dB")
        L.append(f"  bass {au.mix.bass_db:+.1f} dB  target {au.mix.target_lufs:.1f} LUFS")
    L += [f"  note: {n}" for n in audio_notes]
    L += ["", f"BEATS ({len(plan.beat_frames)}): " + " ".join(str(x) for x in plan.beat_frames)]
    cuts = plan.cut_frames()
    beats = set(plan.beat_frames)
    if cuts:
        on = sum(1 for x in cuts if x in beats or x - 1 in beats or x + 1 in beats)
        L.append(f"CUTS ({len(cuts)}, {on} within 1 frame of a beat): " + " ".join(str(x) for x in cuts))
    extra = []
    if plan.tracks:
        extra.append(f"{len(plan.tracks)} keyframed tracks")
    if plan.fx:
        extra.append(f"{len(plan.fx)} fx events (" + ", ".join(sorted({e.kind for e in plan.fx})) + ")")
    L += ["", "NOT IN THE ANIMATIC: " + LEFT_OUT + (f". This plan has {', '.join(extra)}." if extra else ".")]
    _atomic_write(txt, "\n".join(L) + "\n")


# ----------------------------------------------------------------------------------------------- driver


@dataclass
class AnimaticResult:
    path: Path
    txt: Path
    frames: tuple[int, int]
    wall: float
    stats: dict = field(default_factory=dict)


def resolve_plan(target: str | Path) -> tuple[Path, Path]:
    """(plan.json, job dir) from a job directory or a plan.json path."""
    p = Path(target)
    if p.is_dir():
        plan = p / "plan.json"
        if not plan.exists():
            raise FileNotFoundError(f"no plan.json in {p}")
        return plan, p
    if not p.exists():
        raise FileNotFoundError(p)
    return p, p.parent


def output_size(plan: EditPlan, width: int | None = None, scale: float | None = None) -> tuple[int, int]:
    if scale:
        ow = _even(plan.width * scale)
    else:
        ow = _even(width or DEFAULT_WIDTH)
    return ow, _even(ow * plan.height / plan.width)


def render_animatic(target: str | Path, *, frames: tuple[int, int] | str | None = None, width: int | None = None,
                    scale: float | None = None, out: Path | None = None, cache_dir: Path | None = None,
                    audio_cache_dir: Path | None = None) -> AnimaticResult:
    """Render the animatic of a job dir / plan.json. `frames` = (A, B) timeline frames, B exclusive."""
    t_start = time.perf_counter()
    plan_path, job = resolve_plan(target)
    plan = EditPlan.model_validate_json(plan_path.read_text())
    fps = plan.fps
    if isinstance(frames, str):
        a, b = parse_frames(frames, plan.duration_frames)
    elif frames is not None:
        a, b = parse_frames(f"{frames[0]}-{frames[1]}", plan.duration_frames)
    else:
        a, b = 0, plan.duration_frames
    ow, oh = output_size(plan, width, scale)
    if cache_dir is None or audio_cache_dir is None:
        from .config import get_settings

        work = get_settings().work_dir
        cache_dir = cache_dir or work / "cache" / "animatic"
        audio_cache_dir = audio_cache_dir or work / "cache" / "audio"
    cache_dir, audio_cache_dir = Path(cache_dir).resolve(), Path(audio_cache_dir).resolve()
    seg_dir, audio_dir = cache_dir / "seg", cache_dir / "audio"  # absolute: the concat list resolves paths
    for d in (seg_dir, audio_dir):
        _prune(d)
    if out is None:
        name = "animatic.mp4" if (a, b) == (0, plan.duration_frames) else f"animatic-f{a}-{b}.mp4"
        out = job / name
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    txt = job / "animatic.txt" if out.parent == job else out.with_suffix(".txt")

    infos = probe_sources([c.source.path for c in plan.clips], cache_dir)
    t_probe = time.perf_counter()
    segs = plan_segments(plan, a, b, ow, oh, infos, seg_dir)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        # the audio takes one worker slot (numpy; ~1-2 s uncached), the segments the rest
        audio_f = pool.submit(build_audio, plan, audio_dir, audio_cache_dir)
        done = list(pool.map(lambda s: render_segment(s, ow, oh, fps), segs))
        wav, audio_notes, audio_cached = audio_f.result()
    t_cut = time.perf_counter()
    assemble(plan, done, wav, a, b, ow, oh, out)
    t_end = time.perf_counter()
    write_listing(plan, plan_path, txt, done, audio_notes, a, b)
    stats = {"segments": len(done), "cut": sum(1 for s in done if not s.cached),
             "cached": sum(1 for s in done if s.cached), "audio_cached": audio_cached,
             "probe_s": round(t_probe - t_start, 2), "cut_s": round(t_cut - t_probe, 2),
             "assemble_s": round(t_end - t_cut, 2), "size": (ow, oh), "fps": fps}
    return AnimaticResult(out, txt, (a, b), time.perf_counter() - t_start, stats)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.animatic",
                                 description="Rough cut of an EditPlan in seconds (FFmpeg only, no prep, no Remotion).")
    ap.add_argument("target", help="job directory (with plan.json) or a plan.json path")
    ap.add_argument("--frames", help="only timeline frames A-B (B exclusive), e.g. 300-420; 'A-' = to the end")
    size = ap.add_mutually_exclusive_group()
    size.add_argument("--width", type=int, help=f"output width in px (default {DEFAULT_WIDTH}; height keeps 9:16)")
    size.add_argument("--scale", type=float, help="output size as a fraction of the plan's (0.25 = 270x480)")
    ap.add_argument("-o", "--out", type=Path, help="output mp4 (default <job>/animatic.mp4)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    t0 = time.perf_counter()
    try:
        r = render_animatic(args.target, frames=args.frames, width=args.width, scale=args.scale, out=args.out)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"animatic: {exc}", file=sys.stderr)
        return 1
    a, b = r.frames
    s = r.stats
    print(f"{r.path}  ({b - a} frames = {(b - a) / s['fps']:.2f} s, {s['size'][0]}x{s['size'][1]})")
    print(f"{r.txt}  (clips, texts, impacts, audio, beats)")
    print(f"wall {time.perf_counter() - t0:.2f} s (render {r.wall:.2f} s: probe {s['probe_s']} s, "
          f"segments {s['cut_s']} s [{s['cut']} cut, {s['cached']} cached], audio "
          f"{'cached' if s['audio_cached'] else 'mixed'}, assemble {s['assemble_s']} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Pre-render check of what each clip will really show: its own frames, in-point to out-point, along its crop and
composed as the viewer sees them (fill crop, fitted picture, letterbox band), at contact-sheet size.

Segment QC judges segments, but a clip plays a span of source that is not its segment: in-points move to motion
apexes, holds run on into the next window, the crop follows a face. What segment QC passed can still reach the
edit, and until now only someone watching the render caught it (the AI edit's star-tunnel shot opened on 1.3 s
of black leader; two Blackwell shots carried a "CoWoS Process | SPIL" lower third). `compile_with_tracks` feeds
the findings back: a black stretch becomes a covered span the clip plays clear of, and a label plate flags the
window it is on, so the compiler swaps the shot or slides off it. What survives a recompile goes into the plan
notes. Measured on the source frames (no prep, no render); cached per clip by its pixel key.
"""

from __future__ import annotations

import json
import logging
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np

from .ai.board import TILE_H, TILE_W, plate_boxes
from .cliprender import FIT_Y, _probe, band_of, fill_rects, render_key, time_map
from .edl import Clip, EditPlan
from .media import require_binary
from .scenes import Segment

log = logging.getLogger(__name__)

PREFLIGHT_VERSION = 2
STEP = 3  # output frames between samples (10 a second)
DECODE_H = 720  # source frames are decoded at most this tall (a 2.8x face punch-in still reads)
BLACK_LUMA = 0.06  # qc.BLANK_BRIGHTNESS: a shown picture darker than this on average is a black frame
WHITE_LUMA, WHITE_FLAT = 0.94, 0.02  # ... and one this bright and flat is a white flash frame
BLACK_RUN_F = 9  # 0.3 s of blank picture is a gap the viewer sees; a shorter dip is a flash frame or a dissolve
BLANK_PAD_S = 0.15  # a blank stretch is covered this much wider either side (between samples, a fade's dim edge)
PLATE_MIN = 2  # samples that show a label plate (one can be a sign passing the lens)
ROUNDS = 2  # recompiles at most
BAND_TOP = 0.77  # compiler.bottom_banner: a band lower than this crops off (within MAX_BUG_ZOOM)


@dataclass
class Finding:
    kind: str  # "blank" | "plate"
    clip: str
    segment: str  # the window the trouble is on
    source: str
    t0: float  # source seconds
    t1: float
    frames: int  # output frames it shows for
    top: float = 0.0  # a plate: the highest plate's top and the lowest one's bottom (0-1 of the source height)
    bottom: float = 0.0

    def note(self) -> str:
        what = "blank picture (black or a white flash)" if self.kind == "blank" else "a lower-third label plate"
        return (f"preflight: {self.clip} shows {what} for {self.frames / 30:.1f}s ({Path(self.source).stem} "
                f"{self.t0:.2f}-{self.t1:.2f}s, {self.segment})")


def _compose(img: np.ndarray, clip: Clip, band: float, rect: tuple[float, float, float, float]) -> tuple[
        np.ndarray, np.ndarray, np.ndarray, tuple[float, float]]:
    """(the 180x320 tile the viewer sees, the picture inside it, what the plate test looks at, where that sits in
    the source: (top, height) as shares of its height) for one decoded source frame. The plate test sees the
    picture without the black around it (a lower third is low in the picture, not in the letterbox), a fitted one
    at the tile's height."""
    tile = np.zeros((TILE_H, TILE_W, 3), np.uint8)
    H, W = img.shape[:2]
    if clip.source.layout == "fill":
        x, y, w, h = rect
        x0, y0 = int(max(0, x)), int(max(0, y))
        crop = img[y0:max(y0 + 1, int(round(y + h))), x0:max(x0 + 1, int(round(x + w)))]
        bh = max(2, round(TILE_H * band))
        pic = cv2.resize(crop, (TILE_W, bh), interpolation=cv2.INTER_AREA)
        top = (TILE_H - bh) // 2
    else:
        hf = H if clip.source.crop_bottom is None else max(2, int(H * clip.source.crop_bottom))
        s = min(TILE_W / W, TILE_H / hf)
        pw, ph = max(2, round(W * s)), max(2, round(hf * s))
        pic = cv2.resize(img[:hf], (pw, ph), interpolation=cv2.INTER_AREA)
        fit_y = 0.5 if clip.source.layout == "fitBlack" and band < 1.0 else FIT_Y
        top = int((TILE_H - ph) * fit_y)
        x0 = (TILE_W - pw) // 2
        tile[top:top + ph, x0:x0 + pw] = pic
        look = cv2.resize(img[:hf], (max(2, round(W * TILE_H / hf)), TILE_H), interpolation=cv2.INTER_AREA)
        return tile, pic, look, (0.0, hf / H)
    tile[top:top + pic.shape[0]] = pic
    return tile, pic, pic, (y0 / H, crop.shape[0] / H)


def _blank(pic: np.ndarray) -> bool:
    g = cv2.cvtColor(pic, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    m = float(g.mean())
    return m < BLACK_LUMA or (m > WHITE_LUMA and float(g.std()) < WHITE_FLAT)


def _frames(path: str, times: np.ndarray, fps: float, height: int):
    """Decoded frames (BGR, `height` tall) nearest each of the ascending source `times`."""
    lo, hi = float(times[0]), float(times[-1])
    start = max(0.0, lo - 0.5 / fps)
    first = int(np.ceil(start * fps - 1e-6))  # the first decoded frame (accurate seek: pts >= start)
    src = _probe(path)
    w = int(round(src.w * height / src.h / 2) * 2)  # ffmpeg's scale=-2: even width
    cmd = [require_binary("ffmpeg"), "-v", "error", "-ss", f"{start:.4f}", "-i", path,
           "-t", f"{hi - start + 2.0 / fps:.4f}", "-vf", f"scale={w}:{height}:flags=area", "-f", "rawvideo",
           "-pix_fmt", "bgr24", "-threads", "2", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        k, cur = first - 1, None
        for t in times:
            while k < int(round(t * fps)):
                raw = p.stdout.read(w * height * 3)
                if len(raw) < w * height * 3:
                    break
                cur, k = np.frombuffer(raw, np.uint8).reshape(height, w, 3), k + 1
            if cur is not None:
                yield cur
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def check_clip(clip: Clip, plan: EditPlan, cache: Path | None = None) -> list[Finding]:
    """Blank stretches (>= BLACK_RUN_F output frames) and label plates (>= PLATE_MIN samples) in the frames a
    clip shows."""
    key = f"v{PREFLIGHT_VERSION}-{render_key(clip, plan, TILE_W, TILE_H)}"
    hit = cache / f"{key}.json" if cache else None
    if hit is not None and hit.exists():
        return [Finding(**f) for f in json.loads(hit.read_text())]
    src = _probe(clip.source.path)
    t = time_map(clip, plan.fps)[clip.pre_roll: clip.pre_roll + clip.duration_frames]
    local = np.unique(np.r_[np.arange(0, len(t), STEP), len(t) - 1])
    ts = np.clip(t[local], 0.0, max(0.0, src.duration - 0.5 / src.fps) if src.duration > 0 else np.inf)
    order = np.argsort(ts, kind="stable")
    height = min(DECODE_H, src.h - src.h % 2)
    scale = height / src.h
    band = band_of(plan)
    rects = None
    if clip.source.layout == "fill":
        ph = max(2, int(round(plan.height * band))) if band < 1.0 else plan.height
        x, y, w, h = fill_rects(clip, src.w, src.h, plan.width, ph, ts)
        rects = np.stack([np.broadcast_to(v, ts.shape) for v in (x, y, w, h)], axis=1) * scale
    blank = np.zeros(len(ts), bool)
    plate = np.zeros(len(ts), bool)
    spans: list[tuple[float, float]] = []  # each plate's top and bottom in the source
    for j, img in zip(order, _frames(clip.source.path, ts[order], src.fps, height), strict=False):
        _, pic, look, (y0, yh) = _compose(img, clip, band, tuple(rects[j]) if rects is not None else (0, 0, 0, 0))
        blank[j] = _blank(pic)
        boxes = [] if blank[j] else plate_boxes(look)
        plate[j] = bool(boxes)
        spans += [(y0 + b[1] * yh, y0 + b[3] * yh) for b in boxes]
    out: list[Finding] = []
    j = 0
    while j < len(local):  # runs of blank samples
        if not blank[j]:
            j += 1
            continue
        e = j
        while e + 1 < len(local) and blank[e + 1]:
            e += 1
        n = min(int(local[e]) + STEP, len(t)) - int(local[j])
        if n >= BLACK_RUN_F:
            out.append(Finding("blank", clip.id, clip.source.segment_id, clip.source.path,
                               round(float(min(ts[j], ts[e])), 3), round(float(max(ts[j], ts[e])), 3), n))
        j = e + 1
    if int(plate.sum()) >= min(PLATE_MIN, len(local)):
        idx = np.flatnonzero(plate)
        out.append(Finding("plate", clip.id, clip.source.segment_id, clip.source.path,
                           round(float(ts[idx].min()), 3), round(float(ts[idx].max()), 3),
                           min(len(t), len(idx) * STEP), round(min(a for a, _ in spans), 3),
                           round(max(b for _, b in spans), 3)))
    if hit is not None:
        hit.parent.mkdir(parents=True, exist_ok=True)
        hit.write_text(json.dumps([asdict(f) for f in out]))
    return out


def checkable(clip: Clip, segments: dict[str, Segment], skip: set[str]) -> bool:
    """Footage clips only: not black shots, curated stills and screen punch-ins (text is the point), or the
    user's own intro clip."""
    from .qc import curated_still

    g = segments.get(clip.source.segment_id)
    return (g is not None and clip.source.path not in skip and not curated_still(g)
            and not (g.tags or {}).get("focus") and Path(clip.source.path).exists())


def check(plan: EditPlan, segments: list[Segment], cache: Path | None = None, skip: set[str] | None = None,
          workers: int = 3) -> list[Finding]:
    by_id = {g.id: g for g in segments}
    clips = [c for c in plan.clips if checkable(c, by_id, skip or set())]

    def one(c: Clip) -> list[Finding]:
        try:
            return check_clip(c, plan, cache)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            log.warning("preflight: %s not checked (%s)", c.id, e)
            return []

    with ThreadPoolExecutor(workers) as ex:
        return [f for fs in ex.map(one, clips) for f in fs]


def window_at(segments: list[Segment], source: str, t: float, fallback: str) -> Segment | None:
    """The segment of `source` showing time t (the clip's own segment where windows overlap)."""
    on = [g for g in segments if g.source == source and g.start - 1e-3 <= t < g.end + 1e-3]
    return next((g for g in on if g.id == fallback), on[0] if on else None)


def apply(found: list[Finding], segments: list[Segment], covered: dict[str, list[list[float]]]) -> bool:
    """Feed findings back into the next compile; True if anything changed.
    - A blank stretch joins `covered` (source -> spans the compiler plays clear of, like an occlusion).
    - A plate along the bottom of a landscape shot (a scorebug, "Foxconn for Microsoft" under a rack) becomes a
      bottom band on its camera shot's windows: the compiler crops above it (compiler.bottom_banner) and keeps
      the shot. A plate higher up, or one still showing after the crop (a quote's picture keeps its band: it may
      be its subtitles), flags `plate` + `text` on the window it is on (as ai/board.mark_plates does), and the
      compiler swaps the shot or slides off it."""
    from .qc import SOFT_FLAGS

    changed = False
    for f in found:
        if f.kind == "blank":
            spans = covered.setdefault(f.source, [])
            span = [round(f.t0 - BLANK_PAD_S, 3), round(f.t1 + BLANK_PAD_S, 3)]  # the dim edge of the fade too
            if not any(a <= span[0] + 1e-3 and span[1] <= b + 1e-3 for a, b in spans):
                spans.append(span)
                changed = True
            continue
        g = window_at(segments, f.source, (f.t0 + f.t1) / 2, f.segment)
        if g is None or "plate" in g.flags:
            continue
        landscape = g.src_width > g.src_height if g.src_width and g.src_height else True
        shot = [s for s in segments if s.source == g.source and s.shot_index == g.shot_index]
        banded = any(b[1] <= f.top + 0.005 and b[1] >= BAND_TOP and b[2] - b[0] >= 0.99 for b in g.overlay_boxes)
        if f.top >= BAND_TOP and landscape and not banded:
            for s in shot:
                s.overlay_boxes = [*s.overlay_boxes, [0.0, f.top, 1.0, min(1.0, max(f.bottom, f.top + 0.01))]]
        else:
            if "text" not in g.flags:
                g.quality = round(g.quality * SOFT_FLAGS["text"], 3)
            g.flags = sorted({*g.flags, "text", "plate"})
        changed = True
    return changed

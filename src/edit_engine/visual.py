"""OpenCV visual analysis: motion, brightness, sharpness, subject position and QC signals per segment.

The source is decoded once at low resolution / low frame rate through an FFmpeg pipe (fast, accurate
timestamps, constant memory). Per-frame statistics feed both the planner features (motion, subject) and
footage QC (qc.py): blank frames, blur, contrast, perceptual hashes for near-duplicates, text lines,
persistent overlays (logos/watermarks), subject spread and hidden transitions.
"""

from __future__ import annotations

import functools
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .media import probe_video, require_binary
from .qc import iou as _iou
from .scenes import Segment

ANALYSIS_W = 320
ANALYSIS_FPS = 6.0
TEXT_EVERY = 2  # run the text-line detector on every Nth analysed frame (3 fps)


@dataclass
class FrameStats:
    t: float
    brightness: float
    sharpness: float
    motion: float
    motion_cx: float  # NaN when there is no meaningful motion
    motion_cy: float
    motion_mass: float
    edge_cx: float
    edge_cy: float
    contrast: float = 0.0
    detail: float = 0.0  # fine/coarse Laplacian energy ratio (low = blurred), NaN if textureless
    dhash: int = 0
    motion_sx: float = 0.0  # weighted std of motion x (subject spread), 0 when no motion
    crop_capture: float = float("nan")  # share of motion inside the best 9:16 window (NaN: no motion)
    text_boxes: list[tuple[float, float, float, float]] | None = None  # None = frame not checked for text


@dataclass
class SourceVisuals:
    """Per-source analysis products that are not per frame."""

    width: int
    height: int
    signatures: np.ndarray  # (n_frames, d) layout signatures for transition checks
    overlay_boxes: list[tuple[float, float, float, float]]  # persistent logos / watermarks (normalized)


def _frames(path: str, width: int, height: int):
    cmd = [
        require_binary("ffmpeg"), "-v", "error", "-i", path,
        "-vf", f"fps={ANALYSIS_FPS},scale={width}:{height}:flags=area",
        "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    frame_bytes = width * height
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        assert proc.stdout is not None
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            yield np.frombuffer(buf, dtype=np.uint8).reshape(height, width)


def dhash(g: np.ndarray) -> int:
    small = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)
    bits = (small[:, 1:] > small[:, :-1]).ravel()
    return int(sum(1 << i for i, b in enumerate(bits) if b))


def layout_signature(g: np.ndarray) -> np.ndarray:
    """Lighting-invariant layout descriptor (same idea as scenes._structure, at 64x36)."""
    s = cv2.resize(g, (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)
    mean = cv2.GaussianBlur(s, (0, 0), 4)
    sd = np.sqrt(cv2.GaussianBlur((s - mean) ** 2, (0, 0), 4)) + 4.0
    n = (s - mean) / sd
    mag = cv2.GaussianBlur(cv2.magnitude(cv2.Sobel(n, cv2.CV_32F, 1, 0), cv2.Sobel(n, cv2.CV_32F, 0, 1)), (0, 0), 1)
    v = mag.ravel() - mag.mean()
    return (v / (np.linalg.norm(v) + 1e-6)).astype(np.float32)


def edge_map(g: np.ndarray) -> np.ndarray:
    return cv2.morphologyEx(g, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))


def text_boxes(g: np.ndarray, grad: np.ndarray | None = None) -> list[tuple[float, float, float, float]]:
    """Heuristic text-line detector (captions, subtitles, lower thirds, title cards).

    Text = a horizontal run of dense, high-contrast vertical strokes of near-uniform height. Detected as
    morphological-gradient blobs joined horizontally, then filtered by size, aspect, fill and stroke
    density. Cheap and model-free; Gemini (M4) gives the semantic answer when available."""
    h, w = g.shape
    if grad is None:
        grad = edge_map(g)
    _, bw = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    if bw.mean() > 0.35 * 255:  # busy texture everywhere: text cannot be told apart
        return []
    joined = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (max(5, w // 40), 2)))
    contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in contours:
        x, y, bw_, bh = cv2.boundingRect(c)
        if not (0.022 * h <= bh <= 0.13 * h) or bw_ < 0.1 * w or bw_ / bh < 3.5:
            continue
        roi = bw[y : y + bh, x : x + bw_] > 0
        fill = float(roi.mean())
        if not 0.2 <= fill <= 0.8:
            continue
        rows = roi[bh // 4 : max(bh // 4 + 1, 3 * bh // 4)]
        transitions = float(np.mean(np.count_nonzero(rows[:, 1:] != rows[:, :-1], axis=1))) / bw_
        if transitions < 0.12:
            continue
        out.append((x / w, y / h, (x + bw_) / w, (y + bh) / h))
    return out


def persistent_overlays(persist: np.ndarray, n: int) -> list[tuple[float, float, float, float]]:
    """Logos / watermarks / station bugs: compact regions whose edges are present in almost every frame
    while the area around them changes. A static scene fails the ring test (its surroundings persist too)."""
    if n < 12:
        return []
    p = persist.astype(np.float32) / n
    h, w = p.shape
    mask = (p > 0.6).astype(np.uint8)
    # Join the strokes of stylised / fragmented logo lettering into one blob.
    mask = cv2.dilate(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 11), np.uint8)), np.ones((3, 3), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    boxes = []
    for i in range(1, count):
        x, y, bw, bh, area = stats[i]
        if not (0.0004 * w * h <= area <= 0.05 * w * h) or bw < 6 or bh < 4:
            continue
        cx = (x + bw / 2) / w
        if 0.3 < cx < 0.7:  # bugs / watermarks sit at the sides; centred bands are captions or tickers
            continue
        if x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1:  # burned-in logos sit inset from the border
            continue
        pad = max(4, int(0.5 * max(bw, bh)))
        x0, y0, x1, y1 = max(0, x - pad), max(0, y - pad), min(w, x + bw + pad), min(h, y + bh + pad)
        ring = p[y0:y1, x0:x1].copy()
        ring[y - y0 : y - y0 + bh, x - x0 : x - x0 + bw] = np.nan
        inner = float(np.percentile(p[y : y + bh, x : x + bw], 90))
        outer = float(np.nanpercentile(ring, 90)) if np.isfinite(ring).any() else 1.0
        if inner > 0.65 and outer < 0.4:
            boxes.append((round(x / w, 4), round(y / h, 4), round((x + bw) / w, 4), round((y + bh) / h, 4)))
    return boxes


def frame_stats(path: str) -> tuple[list[FrameStats], SourceVisuals]:
    info = probe_video(Path(path))
    w = ANALYSIS_W
    h = max(2, int(round(w * info.height / info.width / 2)) * 2)
    crop_frac = min(1.0, (9 / 16) * info.height / info.width) if info.width else 1.0
    win = max(1, int(round(crop_frac * w)))
    xs = (np.arange(w) + 0.5) / w
    ys = (np.arange(h) + 0.5) / h
    stats: list[FrameStats] = []
    sigs: list[np.ndarray] = []
    persist = np.zeros((h, w), dtype=np.uint16)
    prev: np.ndarray | None = None
    recent_edges: list[np.ndarray] = []
    for i, big in enumerate(_frames(path, 2 * w, 2 * h)):
        f = cv2.resize(big, (w, h), interpolation=cv2.INTER_AREA)
        g = cv2.GaussianBlur(f, (3, 3), 0).astype(np.float32)
        brightness = float(g.mean() / 255.0)
        contrast = float(g.std() / 255.0)
        lap = cv2.Laplacian(g, cv2.CV_32F)
        sharpness = float(lap.var())
        coarse = float(cv2.Laplacian(cv2.pyrDown(g), cv2.CV_32F).var())
        detail = sharpness / coarse if coarse > 4.0 else float("nan")
        gx = cv2.Sobel(g, cv2.CV_32F, 1, 0)
        gy = cv2.Sobel(g, cv2.CV_32F, 0, 1)
        mag = np.sqrt(gx * gx + gy * gy)
        msum = float(mag.sum()) or 1.0
        edge_cx = float((mag.sum(axis=0) * xs).sum() / msum)
        edge_cy = float((mag.sum(axis=1) * ys).sum() / msum)
        persist += cv2.Canny(f, 60, 150) > 0
        motion, mcx, mcy, mass, msx, capture = 0.0, float("nan"), float("nan"), 0.0, 0.0, float("nan")
        if prev is not None:
            diff = np.abs(g - prev)
            motion = float(diff.mean() / 255.0)
            wts = np.where(diff > 18.0, diff, 0.0)
            mass = float(wts.sum())
            if mass > 0.002 * 255 * w * h:
                col = wts.sum(axis=0)
                mcx = float((col * xs).sum() / mass)
                mcy = float((wts.sum(axis=1) * ys).sum() / mass)
                msx = float(np.sqrt(max(0.0, (col * (xs - mcx) ** 2).sum() / mass)))
                # Share of motion the best 9:16 window can hold (1 = one subject; ~crop width = uniform motion
                # such as a camera move; in between = several subjects spread wider than the crop).
                # Camera moves / zooms change most of the frame: no subject layout to judge.
                if np.count_nonzero(wts) < 0.35 * w * h:
                    capture = float(np.convolve(col, np.ones(win), mode="valid").max() / mass) if win < w else 1.0
        # Burned-in captions hold still while the picture moves: look for text in the edges that persist over
        # the last three samples (0.33 s), which strips moving crowds / foliage behind the caption.
        recent_edges = [*recent_edges[-2:], edge_map(big)]
        tb = None
        if i % TEXT_EVERY == 0:
            tb = text_boxes(big, np.minimum.reduce(recent_edges)) if contrast > 0.04 else []
        stats.append(FrameStats(i / ANALYSIS_FPS, brightness, sharpness, motion, mcx, mcy, mass, edge_cx, edge_cy,
                                contrast=contrast, detail=detail, dhash=dhash(f), motion_sx=msx, text_boxes=tb,
                                crop_capture=capture))
        sigs.append(layout_signature(f))
        prev = g
    overlays = persistent_overlays(persist, len(stats))
    if overlays:  # a persistent logo is not "text in this shot"
        for st in stats:
            if st.text_boxes:
                st.text_boxes = [b for b in st.text_boxes if not any(_iou(b, o) > 0.2 for o in overlays)]
    sv = SourceVisuals(info.width, info.height, np.array(sigs) if sigs else np.zeros((0, 64 * 36)), overlays)
    return stats, sv


def _weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    order = np.argsort(values)
    v, wt = values[order], weights[order]
    c = np.cumsum(wt)
    return float(v[np.searchsorted(c, c[-1] / 2)])


def _fill_features(seg: Segment, fs: list[FrameStats]) -> None:
    # First frame of a segment has motion vs. the previous segment; ignore it.
    moving = fs[1:] if len(fs) > 1 else fs
    seg.motion = round(float(np.mean([f.motion for f in moving])), 5)
    seg.brightness = round(float(np.mean([f.brightness for f in fs])), 4)
    seg.sharpness = round(float(np.mean([f.sharpness for f in fs])), 2)
    mc = [(f.motion_cx, f.motion_cy, f.motion_mass) for f in moving if not np.isnan(f.motion_cx)]
    if len(mc) >= max(2, len(moving) // 3):
        arr = np.array(mc)
        seg.subject_x = round(_weighted_median(arr[:, 0], arr[:, 2]), 4)
        seg.subject_y = round(_weighted_median(arr[:, 1], arr[:, 2]), 4)
    else:
        # Static shot: fall back to edge-density centroid, pulled toward the centre.
        seg.subject_x = round(0.5 + 0.7 * (float(np.mean([f.edge_cx for f in fs])) - 0.5), 4)
        seg.subject_y = round(0.5 + 0.7 * (float(np.mean([f.edge_cy for f in fs])) - 0.5), 4)


def annotate_segments(segments: list[Segment], qc: bool = True) -> list[Segment]:
    """Fill visual features (one decode per source file) and, with `qc`, run footage QC: segments may be
    split at hidden transitions, and get quality flags / scores (see qc.py). Returns the new list."""
    from . import qc as qcmod

    by_source: dict[str, list[Segment]] = {}
    for s in segments:
        by_source.setdefault(s.source, []).append(s)
    out: list[Segment] = []
    for source, segs in by_source.items():
        stats, sv = frame_stats(source)
        if not stats:
            out.extend(segs)
            continue
        t = np.array([s.t for s in stats])
        if qc:
            segs = qcmod.split_at_transitions(segs, t, sv.signatures)
        for seg in segs:
            mask = (t >= seg.start) & (t < seg.end)
            if mask.sum() < 2:
                mask = np.abs(t - (seg.start + seg.end) / 2) <= 1.0 / ANALYSIS_FPS + 1e-6
            fs = [stats[i] for i in np.flatnonzero(mask)]
            seg.src_width, seg.src_height = sv.width, sv.height
            if not fs:
                continue
            _fill_features(seg, fs)
            if qc:
                qcmod.assess_segment(seg, fs, sv)
        out.extend(segs)
    if qc:
        qcmod.mark_duplicates(out)
    return out


@functools.lru_cache(maxsize=256)
def background_peak(path: str, t: float) -> float:
    """Median over pixels of max(R, G, B) in the frame at `t` (0..1): how far a card's background is from
    black. A screen blend keeps only what is brighter than black, so a black mark on a crimson card turns the
    whole frame red (luma 0.19 looked dark; its red channel is ~0.6). 1.0 when the frame can't be read."""
    import cv2

    cap = cv2.VideoCapture(path)
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000.0)
        ok, frame = cap.read()
    finally:
        cap.release()
    if not ok or frame is None:
        return 1.0
    small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
    return float(np.median(small.max(axis=2))) / 255.0


EMPTY_CROP_SHARE = 0.45  # a fill crop this empty shows a screen, not a subject
EMPTY_CROP_ZOOM = 1.2  # checked only where the face tracker zoomed in this far (a small face in a big frame)


@functools.lru_cache(maxsize=512)
def empty_crop_share(path: str, t: float, aspect: float, subject_x: float, subject_y: float,
                     avoid: tuple[tuple[float, ...], ...] = (),
                     track_point: tuple[float, float, float] | None = None) -> float:
    """Share of the fill crop window (aspect = out_w / out_h, placed over the subject like prep.crop_box) that
    is flat, dark, empty screen. A recorded Zoom talk is a small webcam tile beside a screen share: a 9:16
    window centred on the face showed the tile and then black below it for two thirds of the frame (the
    Alpoge IAS talk, pushed there by the screen share's avoid box). The window is the one cliprender.fill_rects
    draws for a static fill clip. 0.0 when the frame can't be read."""
    from .cliprender import avoid_hard, crop_rect
    from .prep import crop_box
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
    ok, img = cap.read()
    cap.release()
    if not ok or img is None:
        return 0.0
    h, w = img.shape[:2]
    boxes = [list(b) for b in avoid]
    pw, ph = 1000, max(1, round(1000 / aspect))
    if track_point is not None:
        cx, cy, z = (np.array([float(v)]) for v in track_point)
        xa, ya, wa, ha = crop_rect(w, h, pw, ph, cx, cy, z, None)
    else:
        cw0, ch0, x0, y0 = crop_box(w, h, pw, ph, subject_x, subject_y, boxes)
        xa, ya, wa, ha = (np.array([float(v)]) for v in (x0, y0, cw0, ch0))
    xa = avoid_hard(xa, ya, wa, ha, w, h, boxes)
    x, y, cw, ch = (int(round(float(np.asarray(v).ravel()[0]))) for v in (xa, ya, wa, ha))
    x, y = max(0, min(x, w - 1)), max(0, min(y, h - 1))
    cw, ch = max(1, min(cw, w - x)), max(1, min(ch, h - y))
    g = cv2.cvtColor(img[y:y + ch, x:x + cw], cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, (max(8, cw * 240 // max(cw, ch)), max(8, ch * 240 // max(cw, ch))),
                   interpolation=cv2.INTER_AREA).astype(np.float32)
    mean = cv2.blur(g, (9, 9))
    std = np.sqrt(np.maximum(cv2.blur(g * g, (9, 9)) - mean * mean, 0))
    return round(float(((mean < 32) & (std < 4)).mean()), 4)

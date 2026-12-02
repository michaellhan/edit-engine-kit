"""Shot detection (PySceneDetect) and segmentation of source footage into usable sub-clips."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
from scenedetect import AdaptiveDetector, ContentDetector, detect

from .media import probe_video


@dataclass
class Shot:
    source: str
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Segment:
    """A contiguous, cut-free piece of a source video that the planner can place on the timeline."""

    id: str
    source: str
    start: float
    end: float
    shot_index: int
    # Filled by visual analysis
    motion: float = 0.0
    brightness: float = 0.0
    sharpness: float = 0.0
    subject_x: float = 0.5
    subject_y: float = 0.5
    src_width: int = 0
    src_height: int = 0
    # Filled by footage QC (qc.py)
    contrast: float = 0.0
    detail: float = 1.0  # fine/coarse detail ratio (blur measure)
    subject_spread: float = 0.0  # weighted std of motion x (fraction of width)
    crop_capture: float = 1.0  # share of motion a 9:16 crop can hold
    text_ratio: float = 0.0  # fraction of sampled frames with detected text lines
    text_boxes: list[list[float]] = field(default_factory=list)  # union boxes of detected text (normalized)
    overlay_boxes: list[list[float]] = field(default_factory=list)  # persistent logos / watermarks
    hashes: list[int] = field(default_factory=list)  # dHash of sampled frames (near-duplicate detection)
    flags: list[str] = field(default_factory=list)  # QC findings, see qc.HARD_FLAGS / SOFT_FLAGS
    quality: float = 1.0  # 0..1 multiplier from QC (1 = no issues)
    duplicate_of: str | None = None
    tags: dict = field(default_factory=dict)  # semantic tags (ai/footage.py): Gemini or heuristic

    @property
    def duration(self) -> float:
        return self.end - self.start

    @property
    def usable(self) -> bool:
        from .qc import HARD_FLAGS

        return not any(f in HARD_FLAGS for f in self.flags)

    def to_dict(self) -> dict:
        return asdict(self)


CUT_THRESHOLD = 2.1
SAME_SHOT_CORR = 0.55


def _structure(frame) -> np.ndarray:
    """Lighting-invariant layout signature: gradient magnitude of a locally contrast-normalized,
    downscaled grayscale frame, zero-mean / unit-norm."""
    g = cv2.cvtColor(cv2.resize(frame, (128, 72), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    mean = cv2.GaussianBlur(g, (0, 0), 6)
    sd = np.sqrt(cv2.GaussianBlur((g - mean) ** 2, (0, 0), 6)) + 4.0
    n = (g - mean) / sd
    mag = cv2.magnitude(cv2.Sobel(n, cv2.CV_32F, 1, 0), cv2.Sobel(n, cv2.CV_32F, 0, 1))
    mag = cv2.GaussianBlur(mag, (0, 0), 1.5)  # tolerate small camera shake
    v = mag.ravel() - mag.mean()
    return v / (np.linalg.norm(v) + 1e-6)


def _same_shot_score(cap, t: float, gap: float = 0.25) -> float:
    """Correlation of layout signatures `gap` s before and after t (1 = same framing)."""
    sigs = []
    for tt in (max(0.0, t - gap), t + gap):
        cap.set(cv2.CAP_PROP_POS_MSEC, tt * 1000.0)
        ok, frame = cap.read()
        if not ok:
            return 0.0
        sigs.append(_structure(frame))
    return float(np.dot(sigs[0], sigs[1]))


def verify_cuts(path: Path, cut_times: list[float]) -> list[float]:
    """Drop candidate cuts where the framing before and after is the same (stage lighting changes,
    flashes, exposure pumping). Real cuts change the layout of edges; light changes do not."""
    if not cut_times:
        return []
    cap = cv2.VideoCapture(str(path))
    try:
        return [t for t in cut_times if _same_shot_score(cap, t) < SAME_SHOT_CORR]
    finally:
        cap.release()


def detect_shots(
    path: Path, threshold: float | None = None, min_scene_s: float = 0.4, method: str = "adaptive",
    verify: bool = True,
) -> list[Shot]:
    """Shot boundaries.

    `adaptive` (default) scores luma + edge change (hue/saturation ignored, so coloured stage lights do not
    count) against a rolling average, so pans and handheld shake are not mistaken for cuts. Candidates are
    then verified: if the edge layout before and after is unchanged, it was a lighting change, not a cut.
    `content` is PySceneDetect's fixed-threshold HSV detector (no verification), kept for comparison."""
    info = probe_video(path)
    min_len = max(2, int(round(min_scene_s * info.fps)))
    if method == "content":
        detector = ContentDetector(threshold=threshold or 27.0, min_scene_len=min_len)
        verify = False
    else:
        detector = AdaptiveDetector(
            adaptive_threshold=threshold or CUT_THRESHOLD, window_width=3, min_content_val=15.0,
            weights=ContentDetector.Components(0.0, 0.0, 1.0, 1.0), min_scene_len=min_len,
        )
    scenes = detect(str(path), detector)
    starts = [float(sc[0].seconds) for sc in scenes[1:]]
    if verify:
        starts = verify_cuts(path, starts)
    bounds = [0.0, *starts, info.duration]
    return [Shot(str(path), a, b) for a, b in zip(bounds[:-1], bounds[1:], strict=True) if b - a > 1e-3]


def segment_shots(
    shots: list[Shot],
    *,
    max_len: float = 3.0,
    min_len: float = 0.5,
    edge_trim: float = 0.07,
) -> list[Segment]:
    """Split shots into segments of at most `max_len` seconds.

    `edge_trim` shaves a couple of frames off each shot boundary so a segment never contains a cut,
    flash frame or dissolve tail from the neighbouring shot.
    """
    out: list[Segment] = []
    for si, shot in enumerate(shots):
        start, end = shot.start + edge_trim, shot.end - edge_trim
        length = end - start
        if length < min_len:
            continue
        n = max(1, int(-(-length // max_len)))  # ceil
        step = length / n
        for k in range(n):
            s = start + k * step
            out.append(
                Segment(
                    id=f"{Path(shot.source).stem}#{si}.{k}",
                    source=shot.source,
                    start=round(s, 4),
                    end=round(s + step, 4),
                    shot_index=si,
                )
            )
    return out

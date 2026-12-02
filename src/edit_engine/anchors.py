"""Anchors: the one point of a shot the viewer's eye is on (an iris, a lens, a radar dish, a planet), measured in
the source so an edit can lock it to the same place on screen across cuts.

Editors call it eye-trace continuity: when the thing you are looking at stays where your eye already is, a cut
reads as a transformation instead of a jump, and a fast montage feels smooth instead of tiring. Taken to its
limit it becomes a graphic match cut (the bone that becomes a satellite). `treatment.py` uses the anchors here to
compute each shot's static crop (centre + zoom) so its anchor lands at one screen point with one screen size.

- `circle_at`  the strongest circle in a frame (Hough circles scored by how much of the rim carries a radial
               edge and how much the inside differs from the outside), optionally the one nearest a hint.
- `eye_at`     the right eye of the largest face (YuNet landmarks), radius from the eye distance.
- `crop_for`   (cx, cy, zoom) of the 9:16 crop that puts a source anchor at a screen point and size, plus where it
               really lands after the crop is kept inside the frame.
- `scan`       every source of a project sampled every few seconds -> the circles worth a look, drawn on a
               contact sheet (find the shots a shape-led concept needs).
"""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

DECODE_H = 480


@dataclass
class AnchorPt:
    x: float  # fraction of source width
    y: float  # fraction of source height
    r: float  # radius, fraction of source height
    score: float = 1.0
    kind: str = "manual"


def frame_at(src: str | Path, t: float, height: int = DECODE_H) -> np.ndarray | None:
    """BGR frame at source second t, scaled to `height` (accurate seek)."""
    proc = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                           "-of", "csv=p=0", str(src)], capture_output=True, text=True)
    try:
        w, h = (int(v) for v in proc.stdout.strip().split(",")[:2])
    except ValueError:
        return None
    ow = int(round(w * height / h / 2)) * 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-ss", f"{max(0.0, t):.3f}", "-i", str(src),
                          "-frames:v", "1", "-vf", f"scale={ow}:{height}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True).stdout
    if len(raw) != ow * height * 3:
        return None
    return np.frombuffer(raw, np.uint8).reshape(height, ow, 3).copy()


def _rim_support(gray: np.ndarray, gx: np.ndarray, gy: np.ndarray, x: float, y: float, r: float) -> tuple[float, float]:
    """(fraction of the rim with a strong radial edge, |mean inside - mean ring outside| / 255)."""
    h, w = gray.shape
    ang = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    px, py = x + r * np.cos(ang), y + r * np.sin(ang)
    ok = (px >= 1) & (px < w - 1) & (py >= 1) & (py < h - 1)
    if ok.mean() < 0.6:
        return 0.0, 0.0
    ix, iy = px[ok].astype(int), py[ok].astype(int)
    radial = np.abs(gx[iy, ix] * np.cos(ang[ok]) + gy[iy, ix] * np.sin(ang[ok]))
    mag = np.hypot(gx, gy)
    thr = max(20.0, float(np.percentile(mag, 85)))
    support = float(np.mean(radial > thr)) * ok.mean()
    yy, xx = np.ogrid[:h, :w]
    d2 = (xx - x) ** 2 + (yy - y) ** 2
    inside = gray[d2 <= (0.8 * r) ** 2]
    ring = gray[(d2 >= (1.15 * r) ** 2) & (d2 <= (1.5 * r) ** 2)]
    contrast = abs(float(inside.mean()) - float(ring.mean())) / 255 if inside.size and ring.size else 0.0
    return support, contrast


def circles(frame: np.ndarray, *, min_r: float = 0.04, max_r: float = 0.45, top: int = 5) -> list[AnchorPt]:
    """Candidate circles in a BGR frame, best first. Radii are fractions of the frame height."""
    h, w = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    blur = cv2.medianBlur(gray, 5)
    found = cv2.HoughCircles(blur, cv2.HOUGH_GRADIENT, dp=1.5, minDist=h * 0.08, param1=120, param2=38,
                             minRadius=int(h * min_r), maxRadius=int(h * max_r))
    if found is None:
        return []
    g = gray.astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    out = []
    for x, y, r in found[0][:40]:
        support, contrast = _rim_support(gray, gx, gy, float(x), float(y), float(r))
        score = support * (0.5 + contrast * 3)
        if support >= 0.35:
            out.append(AnchorPt(float(x) / w, float(y) / h, float(r) / h, round(score, 4), "circle"))
    return sorted(out, key=lambda a: -a.score)[:top]


def circle_at(src: str | Path, t: float, hint: tuple[float, float] | None = None) -> AnchorPt | None:
    frame = frame_at(src, t)
    if frame is None:
        return None
    cands = circles(frame)
    if not cands:
        return None
    if hint is not None:
        aspect = frame.shape[1] / frame.shape[0]
        return min(cands, key=lambda a: ((a.x - hint[0]) * aspect) ** 2 + (a.y - hint[1]) ** 2 - 0.05 * a.score)
    return cands[0]


def eye_at(src: str | Path, t: float, which: str = "right") -> AnchorPt | None:
    """The eye of the largest face: YuNet landmarks 0/1 are the (viewer's left / right) eyes."""
    from .tracking import yunet_detector

    frame = frame_at(src, t, height=720)
    det = yunet_detector()
    if frame is None or det is None:
        return None
    faces = det(frame)
    if len(faces) == 0:
        return None
    f = max(faces, key=lambda r: r[2] * r[3])
    h, w = frame.shape[:2]
    re, le = (f[4], f[5]), (f[6], f[7])
    ex, ey = (re if which == "right" else le)
    dist = float(np.hypot(le[0] - re[0], le[1] - re[1]))
    return AnchorPt(float(ex) / w, float(ey) / h, 0.22 * dist / h, float(f[14]), "eye")


def crop_for(a: AnchorPt, src_w: int, src_h: int, screen_x: float, screen_y: float, screen_r: float,
             out_w: int = 1080, out_h: int = 1920) -> tuple[float, float, float, tuple[float, float, float]]:
    """(cx, cy, zoom) of the 9:16 crop that puts anchor `a` at screen (screen_x, screen_y) (fractions of the output)
    with radius screen_r (fraction of the output height); and (x, y, r) where it really lands once the crop is
    clamped to zoom >= 1 and to the frame."""
    from .tracking import base_crop, crop_rect

    cw0, ch0 = base_crop(src_w, src_h, out_w, out_h)
    z = screen_r * ch0 / max(1e-6, a.r * src_h)
    z = max(1.0, z)
    w, h = cw0 / z, ch0 / z
    ax, ay = a.x * src_w, a.y * src_h
    cx = (ax - screen_x * w + w / 2) / src_w
    cy = (ay - screen_y * h + h / 2) / src_h
    x, y, w2, h2 = (float(v) for v in crop_rect(src_w, src_h, out_w, out_h, cx, cy, z))
    land = ((ax - x) / w2, (ay - y) / h2, a.r * src_h / h2)
    return round(cx, 4), round(cy, 4), round(z, 4), tuple(round(v, 4) for v in land)


# --- scan a library for a shape ---------------------------------------------------------------------------------

def _sample(src: Path, every: float, height: int = 360) -> list[tuple[float, np.ndarray]]:
    """Keyframes only (no full decode: cheap enough to sweep a whole library), at most one per `every` seconds."""
    proc = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                           "-of", "csv=p=0", str(src)], capture_output=True, text=True)
    try:
        w, h = (int(v) for v in proc.stdout.strip().split(",")[:2])
    except ValueError:
        return []
    pk = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags",
                         "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.split()
    times = sorted(float(t) for t, _, fl in (line.partition(",") for line in pk) if "K" in fl and t not in ("", "N/A"))
    ow = int(round(w * height / h / 2)) * 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-discard:v", "nokey", "-i", str(src),
                          "-fps_mode", "passthrough", "-vf", f"scale={ow}:{height}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True).stdout
    n = min(len(raw) // (ow * height * 3), len(times))
    arr = np.frombuffer(raw[: n * ow * height * 3], np.uint8).reshape(n, height, ow, 3)
    out, last = [], -1e9
    for i in range(n):
        t = times[i]
        if t - last >= every:
            out.append((t, arr[i]))
            last = t
    return out


def scan(paths: list[Path], out: Path, every: float = 2.0, per_source: int = 4, min_score: float = 0.5) -> list[dict]:
    """Circles across sources -> `out`/circles.json + circles.jpg (numbered tiles with the circle drawn)."""
    out.mkdir(parents=True, exist_ok=True)
    hits: list[dict] = []
    tiles: list[np.ndarray] = []
    for src in paths:
        found = []
        for t, fr in _sample(src, every):
            for c in circles(fr, top=2):
                if c.score >= min_score:
                    found.append((c.score, t, c, fr))
        found.sort(key=lambda f: -f[0])
        taken: list[float] = []
        for _score, t, c, fr in found:
            if any(abs(t - u) < 4 * every for u in taken):
                continue
            taken.append(t)
            hits.append({"i": len(hits), "src": str(src), "t": round(t, 2), **asdict(c)})
            tile = fr.copy()
            h, w = tile.shape[:2]
            cv2.circle(tile, (int(c.x * w), int(c.y * h)), int(c.r * h), (0, 255, 255), 2)
            cv2.putText(tile, str(len(hits) - 1), (8, 34), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 255), 3)
            tiles.append(cv2.resize(tile, (320, 180)))
            if len(taken) >= per_source:
                break
    (out / "circles.json").write_text(json.dumps(hits, indent=1))
    if tiles:
        cols = 6
        rows = [np.hstack(tiles[i:i + cols] + [np.zeros_like(tiles[0])] * (cols - len(tiles[i:i + cols])))
                for i in range(0, len(tiles), cols)]
        cv2.imwrite(str(out / "circles.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 82])
    return hits


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python -m edit_engine.anchors")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="circles across a project's footage -> contact sheet")
    s.add_argument("project", type=Path)
    s.add_argument("--out", type=Path, default=None)
    s.add_argument("--every", type=float, default=2.0)
    s.add_argument("--match", default="", help="only sources whose name contains this")
    a = sub.add_parser("at", help="circle and eye anchors of one frame")
    a.add_argument("src", type=Path)
    a.add_argument("t", type=float)
    args = ap.parse_args(argv)
    if args.cmd == "scan":
        paths = sorted(p for p in (args.project / "footage").glob("*.mp4") if args.match in p.name)
        out = args.out or Path("work/anchors") / args.project.name
        hits = scan(paths, out, every=args.every)
        print(f"{len(hits)} circles in {len(paths)} sources -> {out}/circles.jpg")
    else:
        print("circle:", circle_at(args.src, args.t))
        print("eye:", eye_at(args.src, args.t))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

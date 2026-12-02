"""Pencil sketch of a frame (the homa_dsp bridge: the hook's subject redrawn in pencil, popped in over the clip
before the card montage). Deterministic: a colour-dodge pencil pass, a little directional hatching in the darks,
the edges fading into white paper. Cached by source identity + time + parameters.

    python -m edit_engine.sketch SRC T [--x 0.5 --y 0.5 --zoom 1 --aspect 0.75] OUT.png
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np

OUT_W = 1000  # px width of the sketch still (a card ~0.86 of a 1080 frame)


def _frame(src: Path, t: float) -> np.ndarray:
    import cv2

    cap = cv2.VideoCapture(str(src))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000.0)
        ok, img = cap.read()
    finally:
        cap.release()
    if not ok or img is None:
        raise ValueError(f"no frame at {t:.2f}s in {src}")
    return img


def crop_box(w: int, h: int, cx: float, cy: float, zoom: float, aspect: float) -> tuple[int, int, int, int]:
    """x, y, cw, ch of an `aspect` (w/h) window around (cx, cy) fractions; zoom 1 = as tall as it can be."""
    ch = h / max(1.0, zoom)
    cw = ch * aspect
    if cw > w:
        cw = w
        ch = cw / aspect
    x = min(max(0.0, cx * w - cw / 2), w - cw)
    y = min(max(0.0, cy * h - ch / 2), h - ch)
    return int(round(x)), int(round(y)), int(round(cw)), int(round(ch))


def pencil(img: np.ndarray, *, seed: int = 7, strength: float = 1.0) -> np.ndarray:
    """BGR image -> grey pencil drawing (uint8, white paper)."""
    import cv2

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gray = cv2.bilateralFilter(gray, 7, 30, 7)  # flatten texture so strokes follow shapes, not noise
    sigma = max(2.0, img.shape[1] / 110.0)
    blur = cv2.GaussianBlur(255.0 - gray, (0, 0), sigma)
    dodge = np.clip(gray * 255.0 / np.maximum(1.0, 255.0 - blur), 0, 255) / 255.0
    lines = dodge ** (2.2 * strength)  # darker, more confident strokes
    # hatching: motion-blurred noise at 45 degrees, only where the picture is dark
    rng = np.random.default_rng(seed)
    noise = rng.random(gray.shape, dtype=np.float32)
    k = max(5, int(img.shape[1] / 70)) | 1
    kern = np.eye(k, dtype=np.float32)[::-1] / k
    hatch = cv2.filter2D(noise, -1, kern)
    hatch = (hatch - hatch.mean()) / (hatch.std() + 1e-6)
    tone = cv2.GaussianBlur(gray / 255.0, (0, 0), sigma * 2)
    dark = np.clip(0.62 - tone, 0, 0.62) / 0.62
    shade = 1.0 - 0.38 * dark * np.clip(0.5 + 0.35 * hatch, 0, 1)
    out = lines * shade
    lo = float(np.percentile(out, 1.5))  # levels: the darkest strokes go to graphite black
    out = np.clip((out - lo) / max(1e-3, 0.97 - lo), 0, 1)
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def paper_fade(g: np.ndarray, margin: float = 0.07) -> np.ndarray:
    """Fade the drawing into white towards the edges (a sketch on paper, not a filtered photo)."""
    import cv2

    h, w = g.shape
    m = np.zeros((h, w), np.float32)
    mx, my = int(w * margin), int(h * margin)
    m[my:h - my, mx:w - mx] = 1.0
    m = cv2.GaussianBlur(m, (0, 0), max(w, h) * margin * 0.6)
    return np.clip(255.0 - (255.0 - g.astype(np.float32)) * m, 0, 255).astype(np.uint8)


def sketch_still(src: Path, t: float, out_dir: Path, *, cx: float = 0.5, cy: float = 0.5, zoom: float = 1.0,
                 aspect: float = 0.75, strength: float = 1.0) -> Path:
    """Pencil sketch PNG of `src` at `t` (cropped to `aspect` around cx, cy), cached in out_dir."""
    import cv2

    src = Path(src)
    st = src.stat()
    key = hashlib.sha1(f"{src.resolve()}|{st.st_size}|{st.st_mtime_ns}|{t:.3f}|{cx:.3f}|{cy:.3f}|{zoom:.3f}|"
                       f"{aspect:.3f}|{strength:.3f}|v2".encode()).hexdigest()[:16]
    out = Path(out_dir) / f"sketch_{src.stem[:40]}_{key}.png"
    if out.exists():
        return out
    img = _frame(src, t)
    h, w = img.shape[:2]
    x, y, cw, ch = crop_box(w, h, cx, cy, zoom, aspect)
    img = img[y:y + ch, x:x + cw]
    img = cv2.resize(img, (OUT_W, int(round(OUT_W / aspect))), interpolation=cv2.INTER_CUBIC)
    g = paper_fade(pencil(img, strength=strength))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.png")
    cv2.imwrite(str(tmp), g)
    tmp.replace(out)
    return out


def main(argv: list[str]) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python -m edit_engine.sketch")
    ap.add_argument("src", type=Path)
    ap.add_argument("t", type=float)
    ap.add_argument("out", type=Path)
    ap.add_argument("--x", type=float, default=0.5)
    ap.add_argument("--y", type=float, default=0.5)
    ap.add_argument("--zoom", type=float, default=1.0)
    ap.add_argument("--aspect", type=float, default=0.75)
    ap.add_argument("--strength", type=float, default=1.0)
    a = ap.parse_args(argv)
    p = sketch_still(a.src, a.t, a.out.parent / ".sketch_cache", cx=a.x, cy=a.y, zoom=a.zoom, aspect=a.aspect,
                     strength=a.strength)
    a.out.write_bytes(p.read_bytes())
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

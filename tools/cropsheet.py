"""Crop sheet of a plan: each clip's 9:16 (or canvas) window at its start / middle / end, with the plan's card
kinds and texts written under it. Check this before the one render (memory: night-3 lessons).

    .venv/bin/python tools/cropsheet.py work/jobs/<job>/plan.json [out.jpg] [--assets assets/<project>]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from edit_engine.tracking import crop_rect  # noqa: E402

TILE_H = 420


def resolve(path: str, seg: str, assets: list[Path]) -> Path | None:
    p = Path(path)
    if p.exists():
        return p
    stem = seg.split("@")[0]
    for a in assets:
        for q in a.rglob(f"{stem}.*"):
            if q.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm", ".m4v"):
                return q
    return None


def frame_at(path: Path, t: float) -> np.ndarray | None:
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
    ok, img = cap.read()
    cap.release()
    return img if ok else None


def window(img: np.ndarray, W: int, H: int, cx: float, cy: float, z: float) -> np.ndarray:
    h, w = img.shape[:2]
    x, y, cw, ch = (int(round(v)) for v in crop_rect(w, h, W, H, cx, cy, max(1.0, z)))
    out = img[max(0, y):y + ch, max(0, x):x + cw]
    return cv2.resize(out, (int(TILE_H * W / H), TILE_H))


def at_track(track: list, t: float, sx: float, sy: float) -> tuple[float, float, float]:
    if not track:
        return sx, sy, 1.0
    prev = track[0]
    for r in track:
        if r[0] >= t:
            if r is prev or r[0] == prev[0]:
                return r[1], r[2], r[3]
            k = (t - prev[0]) / (r[0] - prev[0])
            return tuple(prev[i] + (r[i] - prev[i]) * k for i in (1, 2, 3))  # type: ignore[return-value]
        prev = r
    return prev[1], prev[2], prev[3]


def camel(o):
    """plan.json is snake_case, props.json camelCase: read both as camelCase."""
    if isinstance(o, dict):
        return {re.sub(r"_([a-z])", lambda m: m.group(1).upper(), k): camel(v) for k, v in o.items()}
    if isinstance(o, list):
        return [camel(v) for v in o]
    return o


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    assets = [ROOT / argv[argv.index("--assets") + 1]] if "--assets" in argv else [ROOT / "assets"]
    if "--assets" in argv:
        args.remove(argv[argv.index("--assets") + 1])
    plan = camel(json.loads(Path(args[0]).read_text()))
    out = Path(args[1]) if len(args) > 1 else Path(args[0]).with_name("cropsheet.jpg")
    W, H, fps = plan["width"], plan["height"], plan["fps"]
    rows = []
    for c in plan["clips"]:
        s = c["source"]
        seg = s["segmentId"]
        tiles = []
        p = resolve(s["path"], seg, assets)
        for k in (0.05, 0.5, 0.95):
            t = s["start"] + s["duration"] * k
            img = frame_at(p, t) if p else None
            tile = (window(img, W, H, *at_track(s["track"], t, s["subjectX"], s["subjectY"]))
                    if img is not None else np.zeros((TILE_H, int(TILE_H * W / H), 3), np.uint8))
            tiles.append(tile)
        f0, f1 = c["fromFrame"], c["fromFrame"] + c["durationFrames"]
        cards = [cd["kind"] + (f":{cd['text'][:14]}" if cd.get("text") else "") for cd in plan.get("cards", [])
                 if cd["fromFrame"] < f1 and cd["fromFrame"] + cd["durationFrames"] > f0]
        texts = [tx["text"][:24] for tx in plan.get("texts", []) if tx["fromFrame"] < f1 and
                 tx["fromFrame"] + tx["durationFrames"] > f0]
        row = np.hstack(tiles)
        bar = np.zeros((70, row.shape[1], 3), np.uint8)
        label = f"{c['id']} {f0 / fps:.2f}s {seg} x{s['subjectX']:.2f}" + (" trk" if s["track"] else "")
        cv2.putText(bar, label[:60], (6, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        cv2.putText(bar, (" ".join(cards) + " | " + " / ".join(texts))[:70], (6, 56), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, (120, 220, 255), 1)
        rows.append(np.vstack([row, bar]))
    per = 4
    grid = []
    for i in range(0, len(rows), per):
        chunk = rows[i:i + per]
        while len(chunk) < per:
            chunk.append(np.zeros_like(rows[0]))
        grid.append(np.hstack([np.pad(r, ((0, 0), (0, 8), (0, 0))) for r in chunk]))
    sheet = np.vstack(grid)
    cv2.imwrite(str(out), sheet, [cv2.IMWRITE_JPEG_QUALITY, 82])
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Contact sheets of the director's footage list, so the director chooses shots by looking at them.

A human editor scrubs the footage and keeps the shots that look striking. Text tags ("jet, impact 0.8")
can't tell a breathtaking dusk flyover from a flat stock shot, so the director gets the pictures too.
Each tile is the segment's middle frame cropped to 9:16 around its subject (roughly what the viewer will
see), labelled with a large tile number; the sheet's text label maps each number to its segment id (long
ids don't fit legibly on a 180 px tile, and the model reads a big number reliably). One fast-seek ffmpeg call per tile; tiles are cached on
disk by source identity and time, so a rerun is instant.
"""

from __future__ import annotations

import hashlib
import logging
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from ..media import require_binary
from ..prep import crop_box
from ..scenes import Segment
from .gemini import Image

log = logging.getLogger(__name__)

TILE_W, TILE_H = 180, 320  # 9:16
COLS, ROWS = 6, 3  # 18 tiles per sheet: big enough to judge a shot, small enough to keep the prompt cheap
LABEL_H = 30
BOARD_VERSION = "board-v1"  # tile cache
PLATE_AT = (0.5, 0.2, 0.8)  # where in a segment mark_plates looks for a label plate
SHEET_VERSION = "sheet-v2"  # numbered tiles: part of the Gemini cache key of calls that attach sheets


def _frame(src: str, t: float, height: int = 360) -> np.ndarray | None:
    """One frame at time t (fast keyframe seek, then decode to t), scaled to `height`."""
    cmd = [require_binary("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", src, "-frames:v", "1",
           "-vf", f"scale=-2:{height}:flags=area", "-f", "image2pipe", "-vcodec", "png", "-"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=60, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    img = cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR) if out else None
    return img


def _tile_path(seg: Segment, cache: Path, at: float = 0.5) -> Path:
    st = Path(seg.source).stat()
    key = f"{BOARD_VERSION}|{Path(seg.source).resolve()}|{st.st_size}|{st.st_mtime_ns}|{seg.start:.3f}|{seg.end:.3f}" \
          f"|{seg.subject_x:.3f}|{seg.subject_y:.3f}" + ("" if at == 0.5 else f"|at{at:.2f}")
    return cache / f"{hashlib.sha1(key.encode()).hexdigest()[:20]}.jpg"


def tile(seg: Segment, cache: Path, box: list[float] | None = None, at: float = 0.5) -> np.ndarray:
    """The segment's middle frame (or the frame `at` that fraction of it) as the viewer would roughly see it (9:16
    crop on its subject), unlabelled. `box`: a located subject or star box [x0, y0, x1, y1] (fractions) that
    should steer the crop."""
    p = _tile_path(seg, cache, at)
    if box is None and p.exists():
        img = cv2.imread(str(p))
        if img is not None:
            return img
    fr = _frame(seg.source, seg.start + (seg.end - seg.start) * at)
    if fr is None:
        return np.zeros((TILE_H, TILE_W, 3), np.uint8)
    h, w = fr.shape[:2]
    sx, sy = seg.subject_x, seg.subject_y
    if box and len(box) == 4:
        sx, sy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    cw, ch, x, y = crop_box(w, h, 9, 16, sx, sy, [list(b) for b in (*seg.overlay_boxes, *seg.text_boxes)])
    img = cv2.resize(fr[y:y + ch, x:x + cw], (TILE_W, TILE_H), interpolation=cv2.INTER_AREA)
    if box is None:
        cache.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return img


PLATE_TRIM_MIN_H = 0.03  # a band of a joined component is at least this share of the tile tall (a lower third)
CORE_FILL = 0.75  # ... its rows this full against the fullest row, its columns this full down the band
CORE_EDGE, CORE_EDGE_ROWS = 0.5, 2  # ... and the 2 rows either side of it under half as full
CORE_MIN_Y = 0.55  # ... in the lower part of the picture: a band higher up is a sign on the set (FIDE backdrops)


def _trim_rows(m: np.ndarray, y: int) -> tuple[int, int, int]:
    """(y, height, area) of a component box less its sparse top and bottom rows (under half filled)."""
    full = np.flatnonzero(m.mean(axis=1) >= 0.5)
    if full.size == 0:
        return y, m.shape[0], int(m.sum())
    a, b = int(full[0]), int(full[-1]) + 1
    return y + a, b - a, int(m[a:b].sum())


def _cores(m: np.ndarray, x: int, y: int, min_h: float, h_img: int) -> list[tuple[int, int, int, int, int]]:
    """(x, y, width, height, area) of each band of a component: a run of at least `min_h` rows each nearly as
    full as its fullest row (CORE_FILL), across the columns mostly filled in that run. The plate's green rule or a strip of
    the bright machine below it joins the plate for a row or two ("CoWoS Process | SPIL": fill 0.77 with them, 0.9
    without), and where the edit's crop framed it over the bonder, a white bar beside it ran on down into the
    machine and the machine's own white band sat below it. Only bands with crisp edges in the lower part of the
    picture count: that is where a lower third sits, and a band of a bright backdrop or sky is neither."""
    rows = m.sum(axis=1)
    full = rows >= CORE_FILL * rows.max()  # against the widest row: the plate needn't span the whole component
    edges = np.flatnonzero(np.diff(np.r_[0, full.astype(np.int8), 0]))
    out = []
    for a, b in zip(edges[::2], edges[1::2], strict=True):
        if b - a < min_h:
            continue  # never down to a thin sliver (a clock face, a name card on a table)
        cols = np.flatnonzero(m[a:b].mean(axis=0) >= CORE_FILL)
        if not cols.size:
            continue
        c0, c1 = int(cols[0]), int(cols[-1]) + 1
        # a plate's edges are crisp: just above and below it, across its width, the picture isn't as bright (sky
        # between branches, a lit backboard or a jersey runs on past any band of it)
        edge = [m[max(0, a - CORE_EDGE_ROWS):a, c0:c1], m[b:b + CORE_EDGE_ROWS, c0:c1]]
        if all(e.size == 0 or float(e.mean()) < CORE_EDGE for e in edge) and y + a >= CORE_MIN_Y * h_img:
            out.append((x + c0, y + int(a), c1 - c0, int(b - a), int(m[a:b, c0:c1].sum())))
    return out


def _is_plate(g: np.ndarray, bright: bool, x: int, y: int, bw: int, bh: int, area: int) -> bool:
    h, w = g.shape
    if not (0.015 * h <= bh <= 0.12 * h) or not (0.06 * w <= bw <= 0.95 * w) or bw / bh < 2.5:
        return False
    side = x <= 1 or x + bw >= w - 1
    if (side and bh > 0.07 * h) or y <= 1 or y + bh >= h - 1 or area / (bw * bh) < 0.85:
        return False  # a plate is a solid rectangle inset from the top and bottom (a thin one may run off a side)
    inner = g[y + bh // 6: y + bh - bh // 6, x + 2: x + bw - 2]
    ink = (inner < 120) if bright else (inner > 150)
    if inner.size == 0 or not 0.04 <= float(ink.mean()) <= 0.5:
        return False
    rows = ink[ink.shape[0] // 4: max(ink.shape[0] // 4 + 1, 3 * ink.shape[0] // 4)]
    return float(np.mean(np.count_nonzero(rows[:, 1:] != rows[:, :-1], axis=1))) / bw >= 0.08  # letter strokes


def plate_boxes(img: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Lower-third label plates in a frame: a solid near-white (or near-black) rectangle with text strokes inside
    ("Blackwell Die Wafer | TSMC" on an NVIDIA promo, a news chyron, a scorebug). The text-line detector misses
    them: inside a plate the strokes are too fine at analysis size, and next to busy machinery they merge with it.
    A pure-white pass (> 248) splits a plate from the off-white robot or wall it touches ("NEURA Robotics"), a
    plate joined to what it touches is tested band by band (_cores), and a thin plate may run off the tile's side,
    where the 9:16 crop cut it."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = g.shape
    k = max(3, int(round(h * 0.035)))
    out: list[tuple[float, float, float, float]] = []
    for bright, cut in ((True, 232), (True, 248), (False, 24)):
        m = ((g > cut) if bright else (g < cut)).astype(np.uint8)  # strict: a light-grey rack must not join the plate
        # letters close sideways only: a subtitle line or underline just below must not join the plate
        closed = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 3)))
        n, lab, stats, _ = cv2.connectedComponentsWithStats(closed)
        for i in range(1, n):
            x, y, bw, bh, area = (int(v) for v in stats[i])
            boxes = [(x, y, bw, bh, area)]
            if bh >= PLATE_TRIM_MIN_H * h and bw >= 0.06 * w:
                sub = lab[y:y + bh, x:x + bw] == i
                ty, tbh, tarea = _trim_rows(sub, y)
                boxes += [(x, ty, bw, tbh, tarea)] * (tbh >= PLATE_TRIM_MIN_H * h) \
                    + _cores(sub, x, y, PLATE_TRIM_MIN_H * h, h)
            for x, y, bw, bh, area in boxes:
                if not _is_plate(g, bright, x, y, bw, bh, area):
                    continue
                box = (x / w, y / h, (x + bw) / w, (y + bh) / h)
                if not any(abs(box[1] - b[1]) < 0.02 and box[0] < b[2] and b[0] < box[2] for b in out):
                    out.append(box)
                break
    return out


def mark_plates(segments: list[Segment], cache: Path, banners: dict[str, float] | None = None,
                workers: int = 3) -> list[str]:
    """Flag `plate` (and `text`) on segments whose 9:16 tiles show a label plate; returns their ids. Three frames
    per segment (PLATE_AT): a label on the opening shot of a segment with a hidden dissolve is still caught.
    Tiles are cached. `banners` ({source: band top}, the compiler's scorebug bands): a plate inside the band
    is cropped off in the edit, so it doesn't count."""
    from ..qc import SOFT_FLAGS, curated_still

    banners = banners or {}
    todo = [s for s in segments if "plate" not in s.flags and not curated_still(s)]

    def shows(s: Segment) -> bool:
        band = banners.get(s.source, 1.0)
        return any(b[1] < band - 0.02 for at in PLATE_AT for b in plate_boxes(tile(s, cache, at=at)))

    with ThreadPoolExecutor(workers) as ex:
        found = list(ex.map(shows, todo))
    hit = []
    for s, f in zip(todo, found, strict=True):
        if f:
            if "text" not in s.flags:
                s.quality = round(s.quality * SOFT_FLAGS["text"], 3)
            s.flags = sorted({*s.flags, "text", "plate"})
            hit.append(s.id)
    return hit


def _label(img: np.ndarray, n: int) -> np.ndarray:
    out = np.zeros((TILE_H + LABEL_H, TILE_W, 3), np.uint8)
    out[LABEL_H:] = img
    cv2.putText(out, str(n), (4, LABEL_H - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
    return out


def sheets(segments: list[Segment], cache: Path, boxes: dict[str, list[float]] | None = None,
           workers: int = 3) -> list[Image]:
    """Contact sheets (JPEG Images, in the given order), COLS x ROWS tiles each, numbered 1..N in that order."""
    boxes = boxes or {}
    with ThreadPoolExecutor(workers) as ex:
        tiles = list(ex.map(lambda s: tile(s, cache, boxes.get(s.id) or None), segments))
    tiles = [_label(t, i + 1) for i, t in enumerate(tiles)]
    out: list[Image] = []
    per = COLS * ROWS
    for i in range(0, len(tiles), per):
        group = tiles[i:i + per]
        ids = [f"{i + j + 1}={s.id}" for j, s in enumerate(segments[i:i + per])]
        while len(group) % COLS:
            group.append(np.zeros_like(group[0]))
        rows = [np.hstack(group[r:r + COLS]) for r in range(0, len(group), COLS)]
        ok, jpg = cv2.imencode(".jpg", np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            out.append(Image(data=jpg.tobytes(), label=f"Contact sheet {len(out) + 1} (tile number=segment id, left "
                                                       f"to right, top to bottom): {', '.join(ids)}"))
    return out


def sheets_key(segments: list[Segment]) -> str:
    """Identifies the sheets' content without decoding a frame (for GeminiClient.generate's lazy images)."""
    h = hashlib.sha1(SHEET_VERSION.encode())
    for s in segments:
        st = Path(s.source).stat()
        h.update(f"|{s.id}|{st.st_size}|{st.st_mtime_ns}|{s.start:.3f}|{s.end:.3f}|{s.subject_x:.3f}|{s.subject_y:.3f}"
                 .encode())
    return f"{SHEET_VERSION}:{len(segments)}:{h.hexdigest()[:20]}"

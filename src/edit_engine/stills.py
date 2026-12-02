"""Stills -> footage: photos, screenshots (tweets, papers) and diagrams become short vertical clips.

Topic edits about a person or an event live on images as much as on video (portraits, archive photos, tweet
screenshots, the paper itself). The rest of the pipeline only knows video, so each image becomes a
1080x1920 CFR clip with a slow eased push-in. That gives every shot motion, so QC never sees a frozen
frame, and the compiler can cut it like any other shot.

Framing per kind (from the file name, else from the picture):
* photo: a full-bleed 9:16 crop centred on the faces (YuNet) with the eyes near the upper third, else on
  the saliency centroid. A low-resolution source (needing more than MAX_UPSCALE) is fitted over a blurred,
  darkened copy of itself instead of being blown up.
* card (tweet_*, screenshot*, remark*, doc*, or a mostly flat picture): cropped to its own content (its
  padding, a tweet's footer: timestamp, likes, replies, and the X logo when a short post stops well short of
  it), the words fitted to CARD_FILL of the frame width (room for the edit's own push-in), pushing in slightly
  towards the upper middle where the words are. A card with a flat border fills the frame with its own paper
  colour (a page of the paper, a full-screen dark tweet); only a card without one sits on black. A wide card
  fitted on black read as "tiny tweets in black voids". A strip of a page (wider than STRIP_ASPECT: two lines
  across 1700 px) is re-set at its word gaps into short balanced lines (reflow).
* art (math_*, diagram*, illustration*): fitted over a blurred fill (no faces to find, nothing may be cut).

Deterministic: same image + same parameters -> same frames.
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .media import require_binary

log = logging.getLogger(__name__)

W, H, FPS = 1080, 1920, 30
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
CARD_MARGIN = 0.84  # card width share on black: the edit's own push-in (up to ~1.12) must not cut the text
CARD_FILL = 0.88  # the content of a card on its own paper colour: the words, not a box, fill the width
CARD_MAX_H = 0.86  # ... unless that makes it taller than this share of the frame
CARD_INK = 60  # summed |BGR - paper| above this is ink (text, avatar, rule)
CARD_FLAT = 14.0  # 90th-percentile |BGR - paper| of the border band under this: a flat paper colour
CARD_CORNER = 0.04  # corner squares ignored when finding content (the page outside a rounded card)
CARD_PUSH = 1.04
STRIP_ASPECT = 3.0  # a card on flat paper wider than this (a line or two cut from a page) is reflowed
REFLOW_PITCH = 0.05  # ... into lines this share of the frame height apart
REFLOW_MAX_UPSCALE = 2.5
REFLOW_DARK = 300  # summed |BGR - paper| of the letters (a highlight behind them is lighter than this)
REFLOW_WORD_GAP = 0.22  # a blank column run this share of the line's ink height splits words
MAX_UPSCALE = 3.2  # beyond this a full-bleed crop looks smeared; fit over a blurred fill instead
FIT_PHOTO_HEIGHT = 0.6  # a fitted photo fills at least this much of the frame height (sides cropped)
CARD_PREFIXES = ("tweet", "screenshot", "remark", "doc", "post", "headline")
ART_PREFIXES = ("math", "diagram", "illustration", "art", "chart")


@dataclass
class StillClip:
    image: Path
    out: Path
    kind: str
    mode: str  # crop | fit
    faces: int


def _kind(path: Path, img: np.ndarray) -> str:
    name = path.stem.lower()
    if name.startswith(CARD_PREFIXES):
        return "card"
    if name.startswith(ART_PREFIXES):
        return "art"
    return "photo"


def _faces(img: np.ndarray) -> np.ndarray:
    """Face boxes (x, y, w, h) in image pixels, largest first; empty without the YuNet model."""
    from .tracking import yunet_detector

    det = yunet_detector()
    if det is None:
        return np.zeros((0, 4))
    h, w = img.shape[:2]
    s = min(1.0, 1280 / max(h, w))
    small = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else img
    f = det(small)
    if len(f) == 0:
        return np.zeros((0, 4))
    boxes = f[:, :4] / s
    boxes = boxes[np.argsort(-(boxes[:, 2] * boxes[:, 3]))]
    # drop faces far smaller than the main one (posters, photos on the wall behind the subject)
    return boxes[boxes[:, 2] >= 0.45 * boxes[0, 2]]


def _saliency_center(img: np.ndarray) -> tuple[float, float]:
    g = cv2.cvtColor(cv2.resize(img, (128, 128), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    g = np.float32(g)
    f = np.fft.fft2(g)
    la = np.log(np.abs(f) + 1e-6)
    sr = la - cv2.blur(la, (3, 3))
    sal = np.abs(np.fft.ifft2(np.exp(sr + 1j * np.angle(f)))) ** 2
    sal = cv2.GaussianBlur(sal, (0, 0), 8)
    ys, xs = np.mgrid[0:128, 0:128]
    t = sal.sum() + 1e-9
    h, w = img.shape[:2]
    return float((sal * xs).sum() / t / 128 * w), float((sal * ys).sum() / t / 128 * h)


def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


def _blur_fill(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    s = max(W / w, H / h)
    bg = cv2.resize(img, (int(np.ceil(w * s)), int(np.ceil(h * s))), interpolation=cv2.INTER_AREA)
    y0, x0 = (bg.shape[0] - H) // 2, (bg.shape[1] - W) // 2
    bg = bg[y0:y0 + H, x0:x0 + W]
    bg = cv2.GaussianBlur(bg, (0, 0), 40)
    return (bg.astype(np.float32) * 0.35).astype(np.uint8)


def card_layout(img: np.ndarray, tweet: bool = False) -> tuple[tuple[int, int, int, int], tuple[int, int, int] | None]:
    """((x0, y0, x1, y1) of the card's content plus a little paper, its paper colour or None when the border is
    not one flat colour). The band 1-2.2% in from the edges gives the paper (past rounded corners and a 1 px
    frame). A tweet loses its footer: from the timestamp line above its thin full-width rule down (likes,
    replies, 'Read N replies'); without such a rule nothing is cut."""
    h, w = img.shape[:2]
    a, b = max(1, round(0.01 * min(h, w))), max(2, round(0.022 * min(h, w)))
    band = np.concatenate([img[a:b, a:w - a].reshape(-1, 3), img[h - b:h - a, a:w - a].reshape(-1, 3),
                           img[a:h - a, a:b].reshape(-1, 3), img[a:h - a, w - b:w - a].reshape(-1, 3)])
    paper = np.median(band, axis=0)
    flat = float(np.percentile(np.abs(band.astype(np.float32) - paper).sum(axis=1), 90)) < CARD_FLAT
    colour = tuple(int(v) for v in paper) if flat else None
    ink = np.abs(img.astype(np.int16) - paper.astype(np.int16)).sum(axis=2) > CARD_INK
    ink[:a], ink[h - a:], ink[:, :a], ink[:, w - a:] = False, False, False, False
    c = round(CARD_CORNER * min(h, w))  # the page outside a rounded corner is not content
    ink[:c, :c], ink[:c, w - c:], ink[h - c:, :c], ink[h - c:, w - c:] = False, False, False, False
    rows, cols = np.flatnonzero(ink.sum(axis=1) >= 2), np.flatnonzero(ink.sum(axis=0) >= 2)
    if len(rows) == 0 or len(cols) == 0:
        return (0, 0, w, h), colour
    y0, y1, x0, x1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    cut, right = None, w  # first row of a cut tweet footer (timestamp line and below); a dropped logo's left edge
    if tweet:
        gap = max(4, round(0.008 * h))
        end = y1
        if (r := _footer_rule(ink[:, x0:x1], y0, y1)) is not None:
            inked = ink[:, x0:x1].sum(axis=1) > 0
            k = r - 1
            while k > y0 and not inked[k]:  # the blank above the rule
                k -= 1
            while k > y0 and inked[max(y0, k - gap + 1):k + 1].any():  # the timestamp line
                k -= 1
            if k > y0 + 0.2 * (y1 - y0):  # rows k+1.. are the timestamp; the words end above the blank at k
                cut, end = k + 1, k
                while end > y0 and not inked[end - 1]:
                    end -= 1
        x1, right = _drop_corner_logo(ink, y0, end, x0, x1, gap)
        cols = np.flatnonzero(ink[y0:end, :x1].sum(axis=0) >= 2)
        x0, x1, y1 = int(cols[0]), int(cols[-1]) + 1, end
    pad = round(0.04 * (x1 - x0))
    bottom = min(h - a, y1 + pad, cut if cut is not None else h)  # the pad must not bring the timestamp back
    # nor reach the card's own frame (a 1 px border, the page outside rounded corners)
    return (max(a, x0 - pad), max(a, y0 - pad), min(w - a, x1 + pad, right - pad // 2), bottom), colour


def _drop_corner_logo(ink: np.ndarray, y0: int, y1: int, x0: int, x1: int, gap: int) -> tuple[int, int]:
    """(right edge, left edge of the logo) of a tweet without the X logo in its top-right corner when the words
    stop short of it: a short post ('I'm cooked') is then sized by its words, not by a logo at the far edge of
    the card. The logo's edge bounds the padding. (x1, width) when nothing is dropped."""
    keep = x1, ink.shape[1]
    rows = ink[y0:y1, x0:x1].any(axis=1)
    hb = 0
    while hb < len(rows) and rows[hb:hb + gap].any():  # the header block: avatar, name, handle, logo
        hb += 1
    if hb >= len(rows):
        return keep
    head = np.flatnonzero(ink[y0:y0 + hb, x0:x1].any(axis=0))
    body = np.flatnonzero(ink[y0 + hb:y1, x0:x1].any(axis=0))
    if len(head) < 2 or len(body) == 0:
        return keep
    jumps = np.flatnonzero(np.diff(head) > 0.1 * (x1 - x0))
    if len(jumps) == 0:
        return keep
    logo0 = int(head[jumps[-1] + 1])  # the last cluster of the header, alone at the right
    if body[-1] >= logo0 - gap:
        return keep  # the words reach under the logo: keep the whole card
    return x0 + max(int(head[jumps[-1]]), int(body[-1])) + 1, x0 + logo0


def _footer_rule(ink: np.ndarray, y0: int, y1: int) -> int | None:
    """First row of a thin (<= 0.5% of the height) standalone rule spanning 80% of the content width, below its
    top 30%: the line between a tweet's timestamp and its likes / replies. Not an embedded white card (not
    thin), nor the top or bottom edge of a quoted post's frame or the 'Read N replies' button (its ends run on
    into the frame's sides)."""
    full = ink.sum(axis=1) >= 0.8 * ink.shape[1]
    thin, reach = max(3, round(0.005 * ink.shape[0])), max(6, round(0.008 * ink.shape[0]))
    r = int(y0 + 0.3 * (y1 - y0))
    while r < y1:
        if full[r]:
            e = r
            while e < y1 and full[e]:
                e += 1
            xs = np.flatnonzero(ink[r:e].any(axis=0))
            sides = any(ink[max(0, r - reach):r, max(0, x - 2):x + 3].any() or ink[e:e + reach, max(0, x - 2):x + 3].any()
                        for x in (int(xs[0]), int(xs[-1])))
            if e - r <= thin and not sides:
                return r
            r = e
        r += 1
    return None


def _runs(on: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) of each run of True."""
    d = np.diff(np.concatenate([[0], on.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist(), strict=True))


def reflow(img: np.ndarray, paper: tuple[int, int, int]) -> np.ndarray | None:
    """A strip of text cut from a page (two lines across 1700 px read as a hairline at 9:16) re-set at its word
    gaps into short lines REFLOW_PITCH of the frame apart. Words are copied as pixels, so the font, the ink and
    a highlight stay the page's own (a highlight runs on through the spaces). A first or last line under 3/4 of
    the tallest line's height was sliced by the cut and is dropped. None when there are no full lines."""
    h, w = img.shape[:2]
    dark = np.abs(img.astype(np.int16) - np.array(paper, np.int16)).sum(axis=2) > REFLOW_DARK
    runs = _runs(dark.any(axis=1))
    if not runs:
        return None
    tall = max(b - a for a, b in runs)
    lines = []  # (ink top, ink bottom, band top, band bottom)
    for i, (a, b) in enumerate(runs):
        end = i in (0, len(runs) - 1)  # a page cut into a strip slices through its first and last lines
        if (b - a) < (0.75 if end else 0.4) * tall or a <= 1 or b >= h - 1:
            continue
        top = (runs[i - 1][1] + a) // 2 if i else max(0, a - tall // 3)
        bot = (b + runs[i + 1][0] + 1) // 2 if i + 1 < len(runs) else min(h, b + tall // 3)
        lines.append((a, b, top, bot))
    if not lines:
        return None
    up, down = min(a - t for a, _, t, _ in lines), min(bt - a for a, _, _, bt in lines)
    pitch = int(np.median(np.diff([ln[0] for ln in lines]))) if len(lines) > 1 else round(1.3 * tall)
    pitch = max(pitch, up + down)
    thr = max(3, round(REFLOW_WORD_GAP * tall))
    words, gaps = [], []  # (line, x0, x1); the source gaps between neighbouring words
    for li, (a, b, _, _) in enumerate(lines):
        merged: list[list[int]] = []
        for xa, xb in _runs(dark[a:b].any(axis=0)):
            if merged and xa - merged[-1][1] < thr:
                merged[-1][1] = xb
            else:
                merged.append([xa, xb])
        gaps += [n[0] - m[1] for m, n in zip(merged, merged[1:], strict=False)]
        words += [(li, xa, xb) for xa, xb in merged]
    space = max(thr, int(np.percentile(gaps, 25))) if gaps else thr
    # source width of a line: its pitch lands at REFLOW_PITCH x H once fitted to CARD_FILL x W (never upscaled
    # past REFLOW_MAX_UPSCALE)
    width = max(CARD_FILL * W * pitch / (REFLOW_PITCH * H), CARD_FILL * W / REFLOW_MAX_UPSCALE)
    rows = _balance([xb - xa for _, xa, xb in words], space, width)
    band = up + down
    out_w = max(sum(words[k][2] - words[k][1] for k in r) + space * (len(r) - 1) for r in rows)
    out = np.empty(((len(rows) - 1) * pitch + band, out_w, 3), np.uint8)
    out[:] = paper
    for ri, r in enumerate(rows):
        y, x = ri * pitch, 0
        for j, k in enumerate(r):
            li, xa, xb = words[k]
            a = lines[li][0]
            if j:  # the space before it, from the page: the source gap, or the space after the previous word
                pl, _, pb = words[k - 1]
                g0, g1 = (pb, xa) if pl == li else (pb, min(w, pb + space))
                pa = lines[pl][0]
                if g1 > g0:
                    out[y:y + band, x:x + space] = cv2.resize(img[pa - up:pa + down, g0:g1], (space, band),
                                                              interpolation=cv2.INTER_AREA)
                x += space
            out[y:y + band, x:x + xb - xa] = img[a - up:a + down, xa:xb]
            x += xb - xa
    return out


def _balance(widths: list[int], space: int, width: float) -> list[list[int]]:
    """Word indices per line: as many lines as greedy filling to `width` needs, broken so the widest line is as
    narrow as possible (even lines, no orphan word on the last one)."""
    lines, run = 1, 0
    for i, wd in enumerate(widths):
        if i and run + space + wd > width:
            lines, run = lines + 1, wd
        else:
            run += (space if i else 0) + wd
    n = len(widths)
    pre = np.concatenate([[0], np.cumsum(widths)])
    best = np.full((lines + 1, n + 1), np.inf)
    cut = np.zeros((lines + 1, n + 1), int)
    best[0, 0] = 0
    for r in range(1, lines + 1):
        for j in range(r, n + 1):
            for i in range(r - 1, j):
                v = max(best[r - 1, i], pre[j] - pre[i] + space * (j - i - 1))
                if v < best[r, j]:
                    best[r, j], cut[r, j] = v, i
    out, j = [], n
    for r in range(lines, 0, -1):
        out.insert(0, list(range(cut[r, j], j)))
        j = cut[r, j]
    return out


def _plan(img: np.ndarray, kind: str) -> tuple[str, np.ndarray | None, tuple[float, float, float], int]:
    """(mode, background, (cx, cy, crop_h) of the crop window in image px, faces)."""
    h, w = img.shape[:2]
    if kind == "photo":
        faces = _faces(img)
        if len(faces):
            x0, y0 = faces[:, 0].min(), faces[:, 1].min()
            x1, y1 = (faces[:, 0] + faces[:, 2]).max(), (faces[:, 1] + faces[:, 3]).max()
            cx, fy, fh = (x0 + x1) / 2, (y0 + y1) / 2, faces[0, 3]
            # a medium close-up: the crop is ~4.5 face heights tall (head and shoulders, room to push in),
            # but never taller than the picture, and wide enough for every detected face
            ch = min(h, max(4.5 * fh, (x1 - x0) * 1.25 * H / W))
            cy = fy + ch * (0.5 - 0.36)  # eyes on the upper third
        else:
            cx, cy = _saliency_center(img)
            ch = h
        ch = min(ch, h, w * H / W)
        if H / ch <= MAX_UPSCALE:
            return "crop", None, (cx, cy, ch), len(faces)
        fx = float(cx) if len(faces) else w / 2
        return "fit", _blur_fill(img), (fx, h / 2, h), len(faces)
    return "fit", (np.zeros((H, W, 3), np.uint8) if kind == "card" else _blur_fill(img)), (w / 2, h / 2, h), 0


def _frame(img: np.ndarray, mode: str, bg: np.ndarray | None, win: tuple[float, float, float], zoom: float,
           focus: tuple[float, float], kind: str) -> np.ndarray:
    h, w = img.shape[:2]
    if mode == "crop":
        cx, cy, ch = win
        ch = ch / zoom
        cw = ch * W / H
        # push towards the focus point, then keep the window inside the picture
        cx = cx + (focus[0] - cx) * (1 - 1 / zoom)
        cy = cy + (focus[1] - cy) * (1 - 1 / zoom)
        cx = min(max(cx, cw / 2), w - cw / 2)
        cy = min(max(cy, ch / 2), h - ch / 2)
        s = H / ch
        m = np.float32([[s, 0, W / 2 - cx * s], [0, s, H / 2 - cy * s]])
        return cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    if kind == "paper":  # a card on its own paper colour: the words fill the width
        s = min(W * CARD_FILL / w, H * CARD_MAX_H / h)
    else:
        margin = CARD_MARGIN if kind == "card" else 1.0
        s = min(W * margin / w, H * margin / h)
    if kind == "photo":  # fill more of the frame: crop the sides around the subject rather than show bars
        s = max(s, FIT_PHOTO_HEIGHT * H / h)
    s *= zoom
    fx, fy = focus
    # fitted picture centred, drifting so the focus point moves towards the frame centre as it grows
    tx = W / 2 - (w / 2) * s + (w / 2 - fx) * s * (1 - 1 / zoom)
    if kind == "photo" and w * s > W:  # wider than the frame: centre the subject, never show an edge
        tx = min(0.0, max(W - w * s, W / 2 - win[0] * s))
    ty = H / 2 - (h / 2) * s + (h / 2 - fy) * s * (1 - 1 / zoom)
    m = np.float32([[s, 0, tx], [0, s, ty]])
    out = bg.copy()
    # on its own paper the edge pixels run on (a black border would ring the card with a dark hairline)
    border = cv2.BORDER_REPLICATE if kind == "paper" else cv2.BORDER_CONSTANT
    fg = cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=border, borderValue=(0, 0, 0))
    mask = cv2.warpAffine(np.full((h, w), 255, np.uint8), m, (W, H), flags=cv2.INTER_LINEAR)
    a = (mask.astype(np.float32) / 255)[..., None]
    return (fg * a + out * (1 - a)).astype(np.uint8)


_BAND_Y: dict[tuple[str, float, int], float | None] = {}


def band_subject_y(clip_path: str, band: float) -> float | None:
    """subject_y for a still clip drawn into a letterbox band (band = visible height share, e.g. 0.5625 for a
    1:1 band), or None without a face. A photo still is composed 9:16 with the eyes on its upper third; the
    band's crop is centred on subject_y, so the clip's own subject point (~0.5, the body) cut off the top of
    the head (rage_mono 1:1: Riemann's portrait cropped at the nose). This puts the faces' eye line on the
    band's upper third. crop_box centres the window at 0.5 * subject_y + 0.25, so subject_y = 2 * centre - 0.5."""
    p = Path(clip_path)
    key = (str(p), round(band, 4), int(p.stat().st_mtime) if p.exists() else 0)
    if key in _BAND_Y:
        return _BAND_Y[key]
    out = None
    cap = cv2.VideoCapture(str(p))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, n // 2))
    ok, img = cap.read()
    cap.release()
    if ok and img is not None:
        faces = _faces(img)
        if len(faces):
            h = img.shape[0]
            eye = float(np.mean(faces[:, 1] + 0.4 * faces[:, 3])) / h  # eye line ~40% down a YuNet face box
            top = float(faces[:, 1].min()) / h
            centre = eye + band / 6  # eyes a third of the way down the band window
            centre = min(centre, top - 0.04 + band / 2)  # never above the top of the highest head
            # a fitted photo sits on a blurred fill darkened to 0.35 (_blur_fill): keep the window below the
            # picture's top edge, a sharp row with a brightness step under dark rows
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
            lap = np.abs(cv2.Laplacian(g, cv2.CV_32F)).mean(axis=1)
            mean = g.mean(axis=1)
            med = float(np.median(lap[h // 4: 3 * h // 4]))
            pic_top, pic_bot = 0.0, 1.0
            for y in range(8, int(0.45 * h)):
                if lap[y] > 2.0 * med and abs(mean[y + 4] - mean[y - 4]) > 30 and mean[:y - 4].mean() < 100:
                    pic_top = (y + 2) / h
                    break
            for y in range(h - 9, int(0.55 * h), -1):
                if lap[y] > 2.0 * med and abs(mean[y + 4] - mean[y - 4]) > 30 and mean[y + 4:].mean() < 100:
                    pic_bot = (y - 2) / h
                    break
            if pic_bot - pic_top <= band:
                centre = (pic_top + pic_bot) / 2  # the picture is shorter than the band: show all of it
            else:
                centre = min(max(centre, pic_top + band / 2), pic_bot - band / 2)
            out = round(float(np.clip(2 * centre - 0.5, 0.0, 1.0)), 4)
    _BAND_Y[key] = out
    return out


def load_image(image: Path) -> np.ndarray:
    """BGR pixels; a transparent PNG (rendered PDF pages, logos) is flattened onto white."""
    img = cv2.imread(str(image), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError(f"unreadable image: {image}")
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4:
        a = img[..., 3:4].astype(np.float32) / 255
        return (img[..., :3].astype(np.float32) * a + 255 * (1 - a)).astype(np.uint8)
    return img


def still_to_clip(image: Path, out: Path, *, seconds: float = 3.0, push: float = 1.10,
                  kind: str | None = None) -> StillClip:
    img = load_image(image)
    kind = kind or _kind(image, img)
    paper = None
    if kind == "card":
        tweet = image.stem.lower().startswith("tweet")
        (x0, y0, x1, y1), paper = card_layout(img, tweet=tweet)
        img = np.ascontiguousarray(img[y0:y1, x0:x1])
        if paper is not None and not tweet and img.shape[1] > STRIP_ASPECT * img.shape[0]:
            img = r if (r := reflow(img, paper)) is not None else img
    mode, bg, win, nfaces = _plan(img, kind)
    fkind = kind
    if paper is not None:
        bg, fkind = np.empty((H, W, 3), np.uint8), "paper"
        bg[:] = paper
    h, w = img.shape[:2]
    if kind == "card":
        focus, push = (w / 2, h * 0.4), min(push, CARD_PUSH)
    elif mode == "crop":
        focus = (win[0], win[1] - win[2] * 0.08)
    else:
        focus = (win[0], h / 2)
    n = int(round(seconds * FPS))
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
           "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264",
           "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-threads", "2", "-movflags", "+faststart",
           str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert p.stdin is not None
    for i in range(n):
        z = 1 + (push - 1) * _ease(i / max(1, n - 1))
        p.stdin.write(_frame(img, mode, bg, win, z, focus, fkind).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError(f"ffmpeg failed encoding {out}")
    return StillClip(image, out, kind, mode, nfaces)


def convert_dir(src: Path, dst: Path, *, seconds: float = 3.0, force: bool = False) -> list[StillClip]:
    """Every image in `src` -> `dst/still_<stem>.mp4` (skips clips newer than their image)."""
    done = []
    for img in sorted(p for p in src.iterdir() if p.suffix.lower() in IMAGE_EXT):
        out = dst / f"still_{img.stem}.mp4"
        if not force and out.exists() and out.stat().st_mtime >= img.stat().st_mtime:
            continue
        try:
            c = still_to_clip(img, out, seconds=seconds)
        except Exception as exc:  # one bad image never stops the rest
            log.warning("still %s skipped: %s", img.name, exc)
            continue
        log.info("still %s -> %s (%s, %s, %d faces)", img.name, out.name, c.kind, c.mode, c.faces)
        done.append(c)
    return done

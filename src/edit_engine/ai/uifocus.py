"""UI punch-in: make product screen recordings read at phone size.

A full screen of software (a dashboard, a lineage graph, an AI chat) is dense: in a 9:16 crop it is a slice of
small text, so readability scores it `busy`, Gemini rates its impact ~0.2 and the director never sees it. The
fix is the editor's: punch in on ONE element that reads on its own (a single chart, a map, a graph cluster, the
chat answer, a big number).

Two Gemini looks per candidate, both cached:
1. on the full frame: the box of the one element that reads alone (or none);
2. on the cropped view, at the size a phone shows it, with the ordinary footage-tagging prompt: the crop's own
   description, shot type and visual impact.
A crop that reads (not `busy`, impact >= MIN_IMPACT) replaces the segment's tags, so readability, the
director's footage list and every compiler decision see the punched-in view; `tags["focus"]` keeps the crop
(centre and zoom in the same units as a subject track) for the framing step. Pure geometry lives in `window`.
"""

from __future__ import annotations

import logging
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field

from .. import qc
from ..media import probe_video, require_binary
from ..scenes import Segment
from .footage import PROMPT as TAG_PROMPT
from .footage import TagBatch, _clean
from .gemini import GeminiClient, GeminiUnavailable, Image

log = logging.getLogger(__name__)

UI_WORDS = ("interface", "dashboard", "screen", "software", "graph", "chart", "diagram", "terminal", "chat",
            "panel", "pipeline", "ontology", "data", "map", "ui ", "table", "prompt")
MAX_CANDIDATES = 64  # tagged candidates per library
EXTRA_PER_SOURCE = 12  # untagged segments sampled from each screen-recording source ...
SCREEN_SHARE = 0.6  # ... a source whose Gemini-tagged segments are at least this share screens
BATCH = 8
MAX_UI_ZOOM = 1.8  # crop zoom over the 9:16 fill crop (1920x1080: ~3.2 output px per source px)
MAX_UI_UPSCALE = 3.4  # flat UI graphics stay legible this far; camera footage stops at tracking.MAX_UPSCALE
MIN_BOX_H = 0.18  # an element under this share of the frame height is too small to fill a phone screen
MIN_IMPACT = 0.45
MIN_FILL = 0.45  # the element must fill this share of the vertical frame's height
PAN_FILL = 0.8  # a pan zooms until the element fills this share of the height ...
MAX_PAN = 2.4  # ... travelling at most this many crop widths across it
FOCUS_VERSION = "focus-v2"
CROP_W, CROP_H = 270, 480  # each crop frame as Gemini sees it: about what a phone shows of it, scaled down
PICK_W = 960
TEXT_WORDS = ("sign", "text", "letter", "headline", "title", "logo", "slate", "word", "reading", "typograph",
              "caption", "banner")
CROP_CLEARS = {"text", "wide_subject"}  # whole-frame findings the punch-in answers

PICK_PROMPT = """These are frames of software screen recordings (product demos) for a vertical TikTok edit.
At phone size a whole screen is unreadable. For EACH frame, find the ONE element that would read on its own
when the vertical frame punches in on it: a single chart, a map with tracks, one cluster of a graph, the AI
chat answer, a big number or headline metric, a single card. It must be big and simple: few words, large
shapes, high contrast; at least a fifth of the frame tall and at most about twice as wide as it is tall (the
vertical frame pans across a wide one, so a wide element must make sense seen a part at a time, like a map or
a graph, not a sentence or a table). Return its box as
[x0, y0, x1, y1] fractions of the frame (0..1, origin top-left), a few words naming it, or box null when
nothing on screen reads alone (rows of small text, a code editor, a cursor on an empty canvas)."""


class FocusPick(BaseModel):
    segment_id: str
    box: list[float] | None = Field(default=None, description="[x0, y0, x1, y1] fractions, or null")
    element: str = Field(default="", description="What the box shows, a few words")


class FocusBatch(BaseModel):
    picks: list[FocusPick] = Field(default_factory=list)


def is_ui(seg: Segment) -> bool:
    t = seg.tags or {}
    words = " ".join([*(t.get("subjects") or []), t.get("description", "")]).lower() + " "
    return any(w in words for w in UI_WORDS)


def candidates(segments: list[Segment], limit: int = MAX_CANDIDATES) -> list[Segment]:
    """Gemini-tagged, usable, lit screen recordings that read badly as they are (busy or low impact), plus a
    spaced sample of the untagged segments of sources that are mostly screen recordings (the tagging budget
    reaches ~7 segments of each source; a product demo's one readable chart is rarely among them)."""
    def lit(s: Segment) -> bool:
        return (s.usable and not (s.tags or {}).get("focus") and "dark" not in s.flags
                and s.brightness >= qc.DIM_BRIGHTNESS and s.duration >= 0.6)

    out, by_src = [], {}
    for s in segments:
        by_src.setdefault(s.source, []).append(s)
        t = s.tags or {}
        if not lit(s) or t.get("source") != "gemini" or not is_ui(s):
            continue
        if qc.read_class(qc.readability(s)) == "busy" or float(t.get("visual_impact", 0.5)) < MIN_IMPACT:
            out.append(s)
    out.sort(key=lambda s: (-s.quality, s.source, s.start))
    out = out[:limit]
    for _src, segs in sorted(by_src.items()):
        tagged = [s for s in segs if (s.tags or {}).get("source") == "gemini"]
        if len(tagged) < 3 or sum(map(is_ui, tagged)) < SCREEN_SHARE * len(tagged):
            continue
        rest = sorted((s for s in segs if lit(s) and (s.tags or {}).get("source") != "gemini"),
                      key=lambda s: s.start)
        step = max(1, len(rest) // EXTRA_PER_SOURCE)
        out += rest[::step][:EXTRA_PER_SOURCE]
    return sorted(out, key=lambda s: (s.source, s.start))


def window(box: list[float], src_w: int, src_h: int, out_w: int = 1080, out_h: int = 1920) -> dict | None:
    """The 9:16 view of `box` (fractions): {"x0", "x1", "y", "zoom", "box"}: the crop centre at the start and
    end of the clip (equal for a static punch-in, left to right for a pan), centre y and zoom over the zoom-1
    fill crop (the units of a subject track sample), and the union of the windows. Static when the element fits
    the vertical frame filling at least MIN_FILL of its height; else a pan across it, zoomed until it fills
    PAN_FILL of the height (no further than MAX_PAN crop widths of travel). None when the element is too small,
    too wide even to pan across, or would need a blow-up past the cap to fill the frame."""
    from ..tracking import base_crop

    if len(box) != 4:
        return None
    x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in box)
    if x1 <= x0 or y1 <= y0 or y1 - y0 < MIN_BOX_H:
        return None
    cw0, ch0 = base_crop(src_w, src_h, out_w, out_h)
    cap = max(1.0, min(MAX_UI_ZOOM, MAX_UI_UPSCALE * ch0 / out_h))  # a 720p source can't punch in as far
    bw, bh = (x1 - x0) * src_w * 1.12, (y1 - y0) * src_h * 1.12
    zoom = min(cap, max(1.0, cw0 / max(bw, bh * out_w / out_h)))  # static: the whole element in the frame
    if bw <= cw0 / zoom * 1.15 and bh * zoom / ch0 >= MIN_FILL:
        if max(cw0 / bw, ch0 / bh) > cap * 1.6:
            return None  # a speck: filling the phone would blow it up into mush
        pan = False
    else:
        zoom = min(cap, max(1.0, PAN_FILL * ch0 / bh))
        if bw > MAX_PAN * cw0 / zoom:  # too much travel: zoom out to keep the pan slow
            zoom = max(1.0, MAX_PAN * cw0 / bw)
        if bw > MAX_PAN * 1.08 * cw0 / zoom or bh * zoom / ch0 < MIN_FILL:
            return None
        pan = True
    w, h = cw0 / zoom / src_w, ch0 / zoom / src_h
    cy = min(1 - h / 2, max(h / 2, (y0 + y1) / 2))
    if pan:  # from the element's left edge to its right edge (with the margin), inside the frame
        m = (bw / src_w - (x1 - x0)) / 2
        cx0 = min(1 - w / 2, max(w / 2, x0 - m + w / 2))
        cx1 = min(1 - w / 2, max(w / 2, x1 + m - w / 2))
    else:
        cx0 = cx1 = min(1 - w / 2, max(w / 2, (x0 + x1) / 2))
    win = [round(cx0 - w / 2, 4), round(cy - h / 2, 4), round(cx1 + w / 2, 4), round(cy + h / 2, 4)]
    return {"x0": round(cx0, 4), "x1": round(cx1, 4), "y": round(cy, 4), "zoom": round(zoom, 3), "box": win,
            "w": round(w, 4)}


def view_at(v: dict, q: float) -> list[float]:
    """The crop window (fractions) a quarter `q` (0..1) of the way through the clip."""
    cx = v["x0"] + (v["x1"] - v["x0"]) * q
    return [cx - v["w"] / 2, v["box"][1], cx + v["w"] / 2, v["box"][3]]


def _frame(src: str, t: float, width: int) -> np.ndarray | None:
    info = probe_video(Path(src))
    h = max(2, int(round(info.height * width / info.width / 2)) * 2)
    out = subprocess.run(
        [require_binary("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", src, "-frames:v", "1",
         "-vf", f"scale={width}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        capture_output=True, check=False).stdout
    return np.frombuffer(out, np.uint8).reshape(h, width, 3) if len(out) == width * h * 3 else None


def _jpg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return buf.tobytes() if ok else b""


def _key(batch: list[Segment], extra: str = "") -> str:
    """Cache identity: every source file (path, size, mtime) and segment span in the batch."""
    files = []
    for src in dict.fromkeys(s.source for s in batch):
        st = Path(src).stat()
        files.append(f"{Path(src).resolve()}|{st.st_size}|{st.st_mtime_ns}")
    spans = ";".join(f"{s.id}:{s.start:.3f}-{s.end:.3f}" for s in batch)
    return f"{FOCUS_VERSION}|{'|'.join(files)}|{spans}|{extra}"


def _crop_strip(seg: Segment, view: dict) -> bytes:
    """Three crop frames (25/50/75% through the clip, along a pan) side by side, each scaled to about what a
    phone shows."""
    tiles = []
    for q in (0.25, 0.5, 0.75):
        f = _frame(seg.source, seg.start + q * seg.duration, 1920)
        if f is None:
            return b""
        win = view_at(view, q)
        h, w = f.shape[:2]
        x0, y0, x1, y1 = int(win[0] * w), int(win[1] * h), int(win[2] * w), int(win[3] * h)
        tiles.append(cv2.resize(f[y0:y1, x0:x1], (CROP_W, CROP_H), interpolation=cv2.INTER_AREA))
    return _jpg(np.hstack(tiles))


def focus_ui(segments: list[Segment], client: GeminiClient | None) -> list[str]:
    """Punch in on screen recordings that read badly; returns the ids whose tags now describe the crop."""
    if client is None or not client.available:
        return []
    cands = candidates(segments)
    if not cands:
        return []
    batches = [cands[i:i + BATCH] for i in range(0, len(cands), BATCH)]  # labelled by segment: sources can mix

    def pick(batch: list[Segment]) -> dict[str, tuple[list[float], str]]:
        def images() -> list[Image]:
            out = []
            for s in batch:
                f = _frame(s.source, s.start + s.duration / 2, PICK_W)
                if f is not None:
                    out.append(Image(data=_jpg(f), label=f"segment {s.id}:"))
            return out
        try:
            resp = client.generate("analysis", PICK_PROMPT, FocusBatch, images=images, temperature=0.1,
                                   images_key=_key(batch, "pick"))
        except GeminiUnavailable as exc:
            log.warning("UI focus pick failed (%s)", exc)
            return {}
        return {p.segment_id: (p.box, p.element) for p in resp.picks if p.box}

    def retag(batch: list[tuple[Segment, tuple]]) -> dict[str, dict]:
        strips = {s.id: _crop_strip(s, w) for s, w in batch}

        def images() -> list[Image]:
            return [Image(data=strips[s.id], label=f"segment {s.id} ({s.duration:.1f} s):") for s, _ in batch
                    if strips[s.id]]
        try:
            resp = client.generate("analysis", TAG_PROMPT, TagBatch, images=images, temperature=0.2,
                                   images_key=_key([s for s, _ in batch], ",".join(str(sorted(w.items())) for _, w in batch)))
        except GeminiUnavailable as exc:
            log.warning("UI focus re-tag failed (%s)", exc)
            return {}
        return {t.segment_id: _clean(t).model_dump() for t in resp.segments}

    with ThreadPoolExecutor(max_workers=3) as pool:
        picks: dict[str, tuple[list[float], str]] = {}
        for res in pool.map(pick, batches):
            picks.update(res)
    wins: dict[str, tuple] = {}
    for s in cands:
        if s.id in picks:
            w = window(picks[s.id][0], s.src_width or 1920, s.src_height or 1080)
            log.debug("focus pick %s: %s %s -> %s", s.id, picks[s.id][1], picks[s.id][0], w)
            if w is not None:
                wins[s.id] = w
        else:
            log.debug("focus pick %s: nothing reads alone", s.id)
    todo = [(s, wins[s.id]) for s in cands if s.id in wins]
    rbatches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    done: list[str] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for batch, tags in zip(rbatches, pool.map(retag, rbatches), strict=True):
            for s, w in batch:
                t = tags.get(s.id)
                if not t:
                    continue
                t = {**t, "source": "gemini", "subject_box": None}
                # the whole screen's text and width were the problem; the crop's own issues say what is left
                flags = [f for f in s.flags if f not in CROP_CLEARS]
                probe = Segment(**{**s.to_dict(), "tags": t, "flags": flags, "text_ratio": 0.0})
                log.debug("focus crop %s: %s impact %s | %s", s.id, qc.read_class(qc.readability(probe)),
                          t.get("visual_impact"), t.get("description", "")[:100])
                if qc.read_class(qc.readability(probe)) == "busy" or float(t.get("visual_impact", 0)) < MIN_IMPACT:
                    continue
                said = f"{picks[s.id][1]} {t.get('description', '')}".lower()
                if w["x0"] != w["x1"] and any(x in said for x in TEXT_WORDS):
                    continue  # a pan across lettering shows word fragments ("ntir / eum of"), never the words
                t["focus"] = {**w, "element": picks[s.id][1], "full": (s.tags or {}).get("description", "")}
                move = "Pan across" if w["x0"] != w["x1"] else "Punch-in on"
                t["description"] = f"{move} {picks[s.id][1]}: {t.get('description', '')}".strip()
                for f in set(s.flags) & CROP_CLEARS:
                    s.quality = round(min(1.0, s.quality / qc.SOFT_FLAGS.get(f, 0.8)), 3)
                s.tags, s.flags, s.text_ratio = t, flags, 0.0
                done.append(s.id)
    log.info("UI punch-in: %d of %d screen segments now read (%d had a readable element)", len(done),
             len(cands), len(wins))
    return done

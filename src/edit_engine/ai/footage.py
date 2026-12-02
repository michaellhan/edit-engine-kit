"""Semantic footage tags per segment: subjects, actions, emotion, composition, shot type, camera motion,
cinematic quality, visual impact, the edit moments a shot suits, and a main-subject box.

Gemini sees a strip of three frames (25/50/75% of the segment) per segment, many segments per call, at low
media resolution. The cache key is the source file identity plus segment spans, so a cached run decodes
nothing; on a miss each batch is one ffmpeg decode of the span it covers. Tags are topic-independent, so the response cache is reused across topics, styles and
variants. Without a key, past the call budget, or on any failure, `heuristic_tags` derives the same fields
from the deterministic measurements, so downstream code never has to care which one ran.

The main-subject box is the one tag that feeds geometry: it re-centres the 9:16 crop and flags shots whose
subject is wider than the crop (`wide_subject`), which motion alone could not tell (see qc.py).
"""

from __future__ import annotations

import logging
import re
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field

from ..media import probe_video, require_binary
from ..qc import SOFT_FLAGS, crop_fraction, curated_still
from ..scenes import Segment
from .gemini import GeminiClient, GeminiUnavailable, Image

log = logging.getLogger(__name__)

MOMENTS = ("hook", "build", "drop", "hero", "breakdown", "outro", "transition", "filler")
SHOT_TYPES = ("extreme_close", "close", "medium", "wide", "extreme_wide", "aerial", "insert", "graphic")
CAMERA = ("static", "pan", "tilt", "zoom", "handheld", "tracking", "drone", "timelapse")
BATCH = 16
MAX_TAGGED = 96  # per job; the rest get heuristic tags (keeps footage analysis to <= 6 calls)
STRIP_H = 216
WORKERS = 3  # concurrent tagging calls (network-bound; the budget and usage counters are lock-protected)
LOGO_WORDS = ("logo", "watermark", "brand", "bug", "channel")
# A Gemini description that names a graphic card means the segment is text, not footage, even when the model
# lists no issue (real case: "Graphic title card displaying red distressed text ..." landed on a drop).
CARD_WORDS = ("title card", "end screen", "end card", "closing card", "title screen", "intro card",
              "graphic card", "info card", "text card")
# Gemini issues that name burned-in text: the deterministic line detector misses small multi-line labels over a
# busy frame (a news lower third "Alex KARP / PALANTIR TECHNOLOGIES / CEO" merged with a car door's edges, and
# that shot reached two candidates; Gemini had listed "captions" for it).
TEXT_ISSUE = re.compile(r"\b(captions?|subtitles?|lower[- ]?thirds?|chyrons?|tickers?|on-screen text|burned-in text|"
                        r"text overlays?|name (?:tag|label|caption)s?)\b", re.I)


class SegmentTags(BaseModel):
    segment_id: str
    description: str = Field(default="", description="One factual sentence: who/what, doing what, where")
    subjects: list[str] = Field(default_factory=list, description="Main visible subjects, most prominent first")
    actions: list[str] = Field(default_factory=list)
    emotion: str = Field(default="", description="Mood the shot conveys (e.g. awe, tension, joy, menace, calm)")
    composition: str = Field(default="", description="Framing in a few words (e.g. centred symmetric close-up)")
    shot_type: str = Field(default="medium", description="|".join(SHOT_TYPES))
    camera_motion: str = Field(default="static", description="|".join(CAMERA))
    movement: float = Field(default=0.5, description="Subject/camera motion intensity 0-1")
    cinematic_quality: float = Field(default=0.5, description="0-1: lighting, focus, framing, production value")
    visual_impact: float = Field(default=0.5, description="0-1: how arresting the shot is in a fast vertical edit")
    suitable_for: list[str] = Field(default_factory=list, description="Edit moments: " + "|".join(MOMENTS))
    subject_box: list[float] | None = Field(
        default=None, description="Main subject in the middle frame as [x0,y0,x1,y1], fractions of width/height"
    )
    issues: list[str] = Field(default_factory=list, description="e.g. captions, logo, blur, bad crop, shaky")
    source: str = "heuristic"  # "gemini" | "heuristic" (set by code, not the model)


class TagBatch(BaseModel):
    segments: list[SegmentTags]


PROMPT = """You are tagging raw footage for an automated short-form (TikTok) video editor.
Each segment above is shown as three frames side by side (at 25%, 50% and 75% of the segment).
Return one entry per segment, using exactly the segment ids shown. Judge only what is visible.
- movement: motion of subject and camera across the three frames (0 still, 1 frantic).
- cinematic_quality: lighting, focus, framing, production value (0 amateur/poor, 1 film-grade).
- visual_impact: how arresting it would be as a 0.5-2 s shot in a fast vertical edit.
- suitable_for: edit moments it suits: hook (opening shot that stops the scroll), build (rising tension),
  drop (high-energy hit), hero (the single best shot, held on a climax), breakdown (calm), outro, transition,
  filler.
- subject_box: the main subject's bounding box in the MIDDLE frame as fractions [x0, y0, x1, y1]; null if
  there is no clear subject (landscape, crowd, graphic).
- issues: burned-in captions, logos/watermarks, blur, bad exposure, awkward crop, shaky.
Do not invent timestamps."""


STRIP_FPS = 10
STRIP_VERSION = "strip-v2"


def _strips(batch: list[Segment]) -> dict[str, bytes]:
    """JPEG strips (frames at 25/50/75% of each segment, side by side) for segments of ONE source, from a
    single ffmpeg decode of the span they cover (OpenCV seeking in VP9/webm can take seconds per frame)."""
    src = batch[0].source
    info = probe_video(Path(src))
    w = max(2, int(round(info.width * STRIP_H / info.height / 2)) * 2)
    want = {s.id: [s.start + q * s.duration for q in (0.25, 0.5, 0.75)] for s in batch}
    t0 = max(0.0, min(t for ts in want.values() for t in ts) - 0.2)
    t1 = max(t for ts in want.values() for t in ts) + 0.2
    need = {int(round((t - t0) * STRIP_FPS)) for ts in want.values() for t in ts}
    proc = subprocess.Popen(
        [require_binary("ffmpeg"), "-v", "error", "-ss", f"{t0:.3f}", "-i", src, "-t", f"{t1 - t0:.3f}",
         "-vf", f"fps={STRIP_FPS},scale={w}:{STRIP_H}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        stdout=subprocess.PIPE)
    frames: dict[int, np.ndarray] = {}
    assert proc.stdout is not None
    k, size = 0, w * STRIP_H * 3
    while True:
        buf = proc.stdout.read(size)
        if len(buf) < size:
            break
        if k in need:
            frames[k] = np.frombuffer(buf, np.uint8).reshape(STRIP_H, w, 3)
        k += 1
    proc.wait()
    out: dict[str, bytes] = {}
    for sid, ts in want.items():
        idx = [min(frames, key=lambda j, t=t: abs(j - (t - t0) * STRIP_FPS)) for t in ts] if frames else []
        if len(idx) == 3:
            ok, jpg = cv2.imencode(".jpg", np.hstack([frames[j] for j in idx]), [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                out[sid] = jpg.tobytes()
    return out


def _batch_key(batch: list[Segment]) -> str:
    """Identifies a batch's images without decoding them: source file identity + segment spans."""
    st = Path(batch[0].source).stat()
    spans = ";".join(f"{s.id}:{s.start:.3f}-{s.end:.3f}" for s in batch)
    return f"{STRIP_VERSION}|{Path(batch[0].source).resolve()}|{st.st_size}|{st.st_mtime_ns}|{spans}"


def _rank(values: list[float]) -> list[float]:
    if len(values) <= 1:
        return [0.5] * len(values)
    order = np.argsort(np.argsort(values, kind="stable"), kind="stable")
    return (order / (len(values) - 1)).tolist()


def heuristic_tags(segments: list[Segment]) -> dict[str, SegmentTags]:
    """Deterministic stand-in for Gemini tags, from motion / contrast / detail / QC quality."""
    if not segments:
        return {}
    mv = _rank([s.motion for s in segments])
    ct = _rank([s.contrast for s in segments])
    dt = _rank([min(s.detail, 1.5) for s in segments])
    out: dict[str, SegmentTags] = {}
    for s, m, c, d in zip(segments, mv, ct, dt, strict=True):
        quality = s.quality * (0.6 + 0.4 * d)
        impact = s.quality * (0.45 * c + 0.35 * m + 0.2 * d)
        moments = []
        if impact >= 0.6:
            moments.append("hook")
        if quality >= 0.75 and impact >= 0.5:
            moments.append("hero")
        if m >= 0.6:
            moments += ["drop", "build"]
        elif m <= 0.35:
            moments += ["breakdown", "outro"]
        moments.append("filler")
        issues = [f for f in s.flags if f in ("blurry", "low_contrast", "text", "watermark")]
        out[s.id] = SegmentTags(
            segment_id=s.id,
            movement=round(m, 3),
            cinematic_quality=round(quality, 3),
            visual_impact=round(impact, 3),
            camera_motion="static" if m < 0.2 else "handheld",
            suitable_for=moments,
            issues=issues,
            source="heuristic",
        )
    return out


def _clean(t: SegmentTags) -> SegmentTags:
    def clamp(x: float) -> float:
        return round(min(1.0, max(0.0, float(x))), 3)

    box = t.subject_box
    if box is not None:
        if len(box) != 4:
            box = None
        else:
            x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in box)
            box = [x0, y0, x1, y1] if x1 - x0 > 0.02 and y1 - y0 > 0.02 else None
    return t.model_copy(update={
        "movement": clamp(t.movement),
        "cinematic_quality": clamp(t.cinematic_quality),
        "visual_impact": clamp(t.visual_impact),
        "suitable_for": [m for m in dict.fromkeys(x.strip().lower() for x in t.suitable_for) if m in MOMENTS],
        "shot_type": t.shot_type if t.shot_type in SHOT_TYPES else "medium",
        "camera_motion": t.camera_motion if t.camera_motion in CAMERA else "static",
        "subject_box": box,
        "source": "gemini",
    })


def _choose_for_tagging(segments: list[Segment], limit: int) -> list[Segment]:
    """Best segments first, round-robin across sources so one long file cannot use the whole allowance."""
    by_src: dict[str, list[Segment]] = defaultdict(list)
    for s in sorted(segments, key=lambda s: (-s.quality, s.source, s.start)):
        by_src[s.source].append(s)
    queues = [by_src[k] for k in sorted(by_src)]
    chosen: list[Segment] = []
    while len(chosen) < limit and any(queues):
        for q in queues:
            if q and len(chosen) < limit:
                chosen.append(q.pop(0))
    # Stable batch composition per source keeps the response cache valid when inputs are added.
    return sorted(chosen, key=lambda s: (s.source, s.start))


def tag_segments(segments: list[Segment], client: GeminiClient | None, limit: int = MAX_TAGGED) -> dict[str, SegmentTags]:
    """Tags for every segment (Gemini where possible, heuristic otherwise), keyed by segment id."""
    tags = heuristic_tags(segments)
    if client is None or not client.available or not segments:
        return tags
    chosen = _choose_for_tagging(segments, limit)
    by_src: dict[str, list[Segment]] = defaultdict(list)
    for s in chosen:
        by_src[s.source].append(s)
    batches = [grp[i : i + BATCH] for grp in by_src.values() for i in range(0, len(grp), BATCH)]

    def run(batch: list[Segment]) -> tuple[list[str], TagBatch | None]:
        def images() -> list[Image]:
            strips = _strips(batch)
            return [Image(data=strips[s.id], label=f"segment {s.id} ({s.duration:.1f} s):") for s in batch
                    if s.id in strips]

        ids = [s.id for s in batch]
        try:
            return ids, client.generate("analysis", PROMPT, TagBatch, images=images, temperature=0.2,
                                        images_key=_batch_key(batch))
        except GeminiUnavailable as exc:
            log.warning("footage tagging batch failed (%s); its segments keep heuristic tags", exc)
            return ids, None

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for ids, resp in pool.map(run, batches):
            for t in resp.segments if resp else []:
                if t.segment_id in ids:
                    tags[t.segment_id] = _clean(t)
    return tags


def apply_tags(segments: list[Segment], tags: dict[str, SegmentTags]) -> None:
    """Store tags on segments. A Gemini subject box re-centres the crop and may flag `wide_subject`; a Gemini
    look that finds no logo vetoes the deterministic `watermark` flag, one that finds a logo adds it (static scenery in locked-off shots,
    such as a building in a timelapse, passes the persistence test too; see docs/VALIDATION.md)."""
    for s in segments:
        t = tags.get(s.id)
        if t is None:
            continue
        s.tags = t.model_dump()
        if (t.source == "gemini" and "watermark" in s.flags
                and not any(w in issue.lower() for issue in t.issues for w in LOGO_WORDS)):
            s.flags = [f for f in s.flags if f != "watermark"]
            s.overlay_boxes = []
            s.quality = round(min(1.0, s.quality / SOFT_FLAGS["watermark"]), 3)
        elif (t.source == "gemini" and "watermark" not in s.flags
              and any(w in issue.lower() for issue in t.issues for w in LOGO_WORDS)):
            # ...and a logo it does see confirms one the persistence test missed (a distributor bug shown only
            # in a clip's first seconds: Crunchyroll's corner logo). No box, so the crop can't steer off it.
            s.flags = sorted({*s.flags, "watermark"})
            s.quality = round(s.quality * SOFT_FLAGS["watermark"], 3)
        caption = t.source == "gemini" and not curated_still(s) and any(TEXT_ISSUE.search(i) for i in t.issues)
        if (t.source == "gemini" and "text" not in s.flags and not curated_still(s)
                and (caption or any(w in t.description.lower() for w in CARD_WORDS))):
            s.flags = sorted({*s.flags, "text"})
            s.quality = round(s.quality * SOFT_FLAGS["text"], 3)
        if caption:  # burned-in captions / a lower third: kept out of montages (qc.burned_caption)
            s.flags = sorted({*s.flags, "caption"})
        if t.subject_box is not None:
            x0, y0, x1, y1 = t.subject_box
            s.subject_x, s.subject_y = round((x0 + x1) / 2, 4), round((y0 + y1) / 2, 4)
            if x1 - x0 > 1.15 * crop_fraction(s.src_width, s.src_height) and "wide_subject" not in s.flags:
                s.flags = sorted({*s.flags, "wide_subject"})
                s.quality = round(s.quality * 0.8, 3)

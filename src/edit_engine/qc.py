"""Footage QC: decide which segments are usable and how good they are, from deterministic measurements.

Hard flags exclude a segment from the edit (unless nothing else is left); soft flags lower its quality
score so the planner prefers cleaner shots. Every flag is recorded on the segment (and in analysis.json),
so a human can see why a shot was skipped.

  blank        near-black / flat frames (fades, black leader, white flash frames, solid title cards)
  duplicate    near-identical to a better segment (same shot re-used, repeated b-roll, static split)
  blurry       fine detail far below coarse structure (defocus, heavy motion blur, upscaled SD)
  low_contrast washed-out / foggy / underexposed but not black
  text         burned-in captions / subtitles / lower thirds / title cards in a meaningful share of frames
  watermark    persistent logo or station bug (the 9:16 crop is steered away from it where possible)
  short        too short to be useful after splitting at hidden transitions
  wide_subject the main subject (Gemini subject box, ai/footage.py) is wider than the 9:16 crop
  caption      burned-in captions / a lower-third label Gemini named (marker, no extra penalty beyond `text`):
               kept out of montages (burned_caption), except on a broadcast whose scorebug band the crop removes
  plate        a lower-third label plate measured in the 9:16 tile (ai/board.mark_plates; above any cropped band)

Thresholds are calibrated on synthetic cases (tests/test_qc.py) and spot-checked on the real CC corpus
(docs/VALIDATION.md). Gemini footage analysis (M4) adds semantic judgements on top; it never overrides a
hard flag here.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .scenes import Segment

HARD_FLAGS = {"blank", "duplicate", "short"}
SOFT_FLAGS = {"blurry": 0.45, "low_contrast": 0.7, "text": 0.55, "watermark": 0.85, "dark": 0.6}

BLANK_BRIGHTNESS = 0.06
BLANK_CONTRAST = 0.02
DARK_BRIGHTNESS = 0.14  # mean luma below this reads as a black frame once graded (crushed) on a phone
LOW_CONTRAST = 0.085
BLUR_DETAIL = 0.18  # fine/coarse Laplacian energy; sharp footage ~0.3-1.5
TEXT_RATIO = 0.35
DUP_HAMMING = 6
TARGET_ASPECT = 9 / 16
MIN_SEGMENT_S = 0.5


def iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def split_at_transitions(segs: list[Segment], t: np.ndarray, sigs: np.ndarray, gap: int = 3) -> list[Segment]:
    """Split segments at cuts / dissolves the shot detector missed.

    Compares layout signatures `gap` samples (0.5 s) apart: a transition is where before-vs-after
    similarity collapses while each side is internally stable (a pan or a dancer changes gradually and
    keeps neighbouring samples similar; a dissolve or a low-contrast cut does not)."""
    if len(sigs) < 2 * gap + 2:
        return segs
    n = len(sigs)
    across = np.ones(n)
    stable = np.zeros(n)
    for i in range(gap, n - gap):
        across[i] = float(np.dot(sigs[i - gap], sigs[i + gap]))
        # Each side must hold still over its whole half-window: handheld / dance footage drifts a lot in
        # 0.5 s and would otherwise look like a slow transition.
        stable[i] = min(float(np.dot(sigs[i - gap], sigs[i - 1])), float(np.dot(sigs[i + 1], sigs[i + gap])))
    cand = [i for i in range(gap, n - gap)
            if across[i] < 0.3 and stable[i] > 0.6 and across[i] <= across[max(0, i - 2) : i + 3].min() + 1e-9]
    if not cand:
        return segs
    cuts = [float(t[i]) for i in cand]
    out: list[Segment] = []
    for seg in segs:
        inner = [c for c in cuts if seg.start + 0.15 < c < seg.end - 0.15]
        if not inner:
            out.append(seg)
            continue
        bounds = [seg.start, *inner, seg.end]
        for k, (a, b) in enumerate(zip(bounds[:-1], bounds[1:], strict=True)):
            a2 = a if k == 0 else a + 0.25  # skip the dissolve itself
            b2 = b if k == len(bounds) - 2 else b - 0.25
            if b2 - a2 < 0.1:
                continue
            piece = Segment(**{**seg.to_dict(), "id": f"{seg.id}/{k}", "start": round(a2, 4), "end": round(b2, 4)})
            if piece.duration < MIN_SEGMENT_S:
                piece.flags = [*piece.flags, "short"]
            piece.flags = [*piece.flags, "split"]
            out.append(piece)
    return out


def _union(boxes: list[tuple[float, float, float, float]]) -> list[list[float]]:
    if not boxes:
        return []
    arr = np.array(boxes)
    return [[round(float(arr[:, 0].min()), 4), round(float(arr[:, 1].min()), 4),
             round(float(arr[:, 2].max()), 4), round(float(arr[:, 3].max()), 4)]]


def crop_fraction(src_w: int, src_h: int) -> float:
    """Width of a 9:16 crop as a fraction of the source width (1.0 for portrait sources)."""
    if not src_w or not src_h:
        return 1.0
    return min(1.0, TARGET_ASPECT * src_h / src_w)


def assess_segment(seg: Segment, fs: list, sv) -> None:
    flags = [f for f in seg.flags if f in ("split", "short")]
    br = np.array([f.brightness for f in fs])
    ct = np.array([f.contrast for f in fs])
    seg.contrast = round(float(np.mean(ct)), 4)
    det = [f.detail for f in fs if not math.isnan(f.detail)]
    seg.detail = round(float(np.median(det)), 4) if det else 1.0
    moving = [f for f in fs[1:] if f.motion_sx > 0]
    seg.subject_spread = round(float(np.median([f.motion_sx for f in moving])), 4) if len(moving) >= 2 else 0.0
    sampled = [f for f in fs if f.text_boxes is not None]
    # Captions stay put for a while; texture that merely looks like a text line (foliage, limbs, railings)
    # flickers between samples. Keep boxes that reappear in a neighbouring sample.
    kept: list[list] = []
    for k, f in enumerate(sampled):
        nbrs = [b for j in (k - 1, k + 1) if 0 <= j < len(sampled) for b in (sampled[j].text_boxes or [])]
        kept.append([b for b in (f.text_boxes or []) if any(iou(b, o) > 0.3 for o in nbrs)])
    with_text = [(f, kb) for f, kb in zip(sampled, kept, strict=True) if kb]
    seg.text_ratio = round(len(with_text) / len(sampled), 3) if sampled else 0.0
    seg.text_boxes = _union([b for _, kb in with_text for b in kb])
    seg.overlay_boxes = [list(b) for b in sv.overlay_boxes]
    n = len(fs)
    seg.hashes = [fs[min(n - 1, int(q * n))].dhash for q in (0.25, 0.5, 0.75)]

    blank = (br < BLANK_BRIGHTNESS) | (ct < BLANK_CONTRAST)
    if blank.mean() > 0.5:
        flags.append("blank")
    elif seg.contrast < LOW_CONTRAST:
        flags.append("low_contrast")
    if det and seg.detail < BLUR_DETAIL and "blank" not in flags:
        flags.append("blurry")
    if seg.text_ratio >= TEXT_RATIO:
        flags.append("text")
    if seg.overlay_boxes:
        flags.append("watermark")
    caps = [f.crop_capture for f in fs[1:] if not math.isnan(f.crop_capture)]
    seg.crop_capture = round(float(np.median(caps)), 3) if len(caps) >= 2 else 1.0
    # crop_capture is recorded, not flagged: from motion alone two subjects far apart look like a zoom or
    # scattered background motion (measured on synthetic cases). Subject boxes from Gemini (M4) decide that.
    seg.flags = sorted(set(flags))
    q = 1.0
    for f in seg.flags:
        q *= SOFT_FLAGS.get(f, 1.0)
    seg.quality = round(q, 3)


STILL_PREFIX = "still_"  # `edit-engine stills` output: hand-picked images already framed for 9:16
STILL_READ = 0.5  # a held still with a slow push reads at least "clear", whatever its pixels look like
STILL_EXEMPT = ("blank", "dark", "duplicate", "text", "low_contrast")


def curated_still(seg: Segment) -> bool:
    return Path(seg.source).stem.startswith(STILL_PREFIX)


def mark_stills(segments: list[Segment]) -> None:
    """Clips made from images the user picked (photos, tweet / paper screenshots) are intended content: a
    dark-mode tweet on black is not a blank frame, such cards hash alike without being duplicates, and a
    screenshot's text is the point. Drop those flags so the director can use them. Applied on top of cached
    analysis (after mark_dark / mark_duplicates); idempotent."""
    for s in segments:
        if not curated_still(s):
            continue
        s.flags = [f for f in s.flags if f not in STILL_EXEMPT]
        s.duplicate_of = None
        q = 1.0
        for f in s.flags:
            q *= SOFT_FLAGS.get(f, 1.0)
        s.quality = round(q, 3)


def mark_dark(segments: list[Segment]) -> None:
    """Flag (penalise, not exclude) near-black segments: after a contrast grade they read as black frames.
    Applied on top of cached analysis, so no re-analysis is needed. Idempotent."""
    for s in segments:
        if "dark" in s.flags or "blank" in s.flags or not s.brightness:
            continue
        if s.brightness < DARK_BRIGHTNESS:
            s.flags = sorted({*s.flags, "dark"})
            s.quality = round(s.quality * SOFT_FLAGS["dark"], 3)


# How long a shot must stay on screen to be understood (user: "you can do 1 cut per beat if the shots are easy
# to understand"; fast cuts on busy shots made candidate 1 "hard to tell what's going on").
READ_CLASSES = ("instant", "clear", "busy")
READ_MIN = {"instant": (0.5, 0.25), "clear": (1.0, 0.45), "busy": (2.0, 0.9)}  # (beats, seconds): both floors;
# instant = half-beat hits into a drop (a logo, a jet: recognised in a quarter second)
_SHOT_READ = {"extreme_close": 0.2, "close": 0.2, "insert": 0.1, "medium": 0.1, "wide": -0.1,
              "extreme_wide": -0.15, "aerial": -0.05, "graphic": -0.05}
DIM_BRIGHTNESS = 0.22
VERY_DIM = 0.18  # mean luma under this: murky on a phone whatever it shows (the judge: "muddy, unreadable")
ABSTRACT_UI = ("hud", "wireframe", "schematic", "telemetry", "thermal", "interface", "dashboard", "abstract",
               "night vision", "night-vision", "lens flare", "glare", "silhouette", "crossfade")
SOFT_SHARPNESS = 20.0  # Laplacian variance at analysis size: smeared pans / soft night footage read as a blur
_FLAG_READ = {"dark": -0.3, "low_contrast": -0.2, "blurry": -0.2, "text": -0.1, "wide_subject": -0.1}


def readability(seg: Segment, *, fit_blur: bool = False) -> float:
    """0..1: how fast a viewer gets what the shot shows on a phone. One big, bright, sharp subject reads in a
    beat; a wide, dark, cluttered or fast-panning frame (or UI full of small text) needs longer. Measured
    features + semantic tags only (no extra model call), so it is deterministic and cheap."""
    t = seg.tags or {}
    r = 0.5 + _SHOT_READ.get(t.get("shot_type", ""), 0.0)
    subjects = t.get("subjects") or []
    if subjects:
        r += 0.1 if len(subjects) == 1 else (-0.1 if len(subjects) >= 4 else 0.0)  # 3 is often subject+setting
    r += sum(_FLAG_READ.get(f, 0.0) for f in seg.flags)
    issues = " ".join(t.get("issues") or []).lower()
    if "blur" in issues and "blurry" not in seg.flags:
        r -= 0.1
    if seg.text_ratio > 0.5 and "text" not in seg.flags:
        r -= 0.1
    if t.get("camera_motion") in ("pan", "handheld", "drone") and float(t.get("movement", seg.motion)) > 0.6:
        r -= 0.1
    r += 0.4 * (float(t.get("visual_impact", 0.5)) - 0.5)  # an explosion or a jet reads even when wide
    box = t.get("subject_box")
    if box and len(box) == 4:
        area = max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])
        r += 0.1 if area >= 0.15 else (-0.15 if area < 0.03 else 0.0)
    elif t.get("shot_type") in ("aerial", "wide", "extreme_wide"):
        r -= 0.05  # no clear subject located in a wide frame
    if seg.sharpness and seg.sharpness < SOFT_SHARPNESS and "blurry" not in seg.flags:
        r -= 0.4  # a smear reads as nothing, whatever the tags say it shows
    if seg.brightness and seg.brightness < DIM_BRIGHTNESS and "dark" not in seg.flags:
        r = min(r - 0.1, 0.6)  # a dim frame (a green streak in the dark) is never instant
    words = " ".join([*subjects, t.get("description", "")]).lower()
    if any(w in words for w in ABSTRACT_UI):
        r -= 0.1  # HUDs, wireframes, schematics: abstract, they take a moment to decode
    if fit_blur:
        r -= 0.1  # fitted over blur: the picture is a band a third of the screen tall
    if t.get("source") != "gemini":
        r = min(r, 0.6)  # heuristic tags only: nobody has looked at it, never call it instant
    if curated_still(seg):
        r = max(r, STILL_READ)
    return round(float(np.clip(r, 0.0, 1.0)), 3)


def read_class(score: float) -> str:
    return "instant" if score >= 0.65 else ("clear" if score >= 0.45 else "busy")


MURKY_BRIGHTNESS = 0.27  # mean luma under this ...
BACKLIT_CONTRAST = 0.2  # ... with luma spread under this: dim AND flat (a warship at dusk, a grey hangar)


def murky(seg: Segment) -> bool:
    """Dim and flat: reads as mud on a phone (Deterrence's drop opened on a dusk warship silhouette, luma 0.22,
    spread 0.16). A backlit silhouette against a bright sky has a wide luma spread and still reads, so it
    passes; curated stills are exempt."""
    return (not curated_still(seg) and 0 < seg.brightness < MURKY_BRIGHTNESS
            and 0 < seg.contrast < BACKLIT_CONTRAST)


NIGHT_SENSOR = ("thermal", "night vision", "night-vision", "infrared", "flir")


def hard_to_read(seg: Segment) -> bool:
    """Footage the viewer can't decode on a phone in a beat: busy (wide, dark, cluttered, smeared), very dim, or a
    thermal / night-vision sensor picture (green or grey blobs: "a few I just don't get"). Hidden from the
    director and never swapped in by the compiler."""
    if curated_still(seg):
        return False  # picked by hand: a dark tweet card or a page of text is meant to be shown
    t = seg.tags or {}
    words = " ".join([*(t.get("subjects") or []), t.get("description", ""), *(t.get("issues") or [])]).lower()
    return (read_class(readability(seg)) == "busy" or any(w in words for w in NIGHT_SENSOR)
            or (0 < seg.brightness < VERY_DIM))


LOGO_SUBJECT = ("logo", "wordmark", "emblem", "sign")


def stray_logo(seg: Segment) -> bool:
    """A burned-in logo we can't crop around: flagged as a watermark with no located box to steer off (Gemini saw
    it, the persistence test didn't), and not a shot OF a logo (a wordmark card or a sign is the subject)."""
    if curated_still(seg) or "watermark" not in seg.flags or seg.overlay_boxes:
        return False
    return not any(w in (seg.tags or {}).get("description", "").lower() for w in LOGO_SUBJECT)


def burned_caption(seg: Segment, banner: bool = False) -> bool:
    """Burned-in captions, a lower-third label or a chyron in the picture: flag `plate` (a label plate measured
    in the 9:16 tile, ai/board.mark_plates) or `caption` (Gemini named it; on a broadcast whose scorebug band
    the compiler crops off, `banner`, that is the band). The crop can't remove a centred lower third, so such a
    shot stays out of montages (main build, AI edit: "Blackwell Die Wafer | TSMC", "Foxconn for Microsoft"
    under six of 26 shots). A curated still or a product-screen punch-in (text is the point) never counts."""
    if curated_still(seg) or (seg.tags or {}).get("focus"):
        return False
    return "plate" in seg.flags or ("caption" in seg.flags and not banner)


def captions_run_on(segments: list[Segment], skip: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """A burned caption doesn't stop at a segment boundary. Gemini named "World Champion Gukesh D arrives for
    Game 3" on the first two windows of an arrival clip but not the third, where it stays up for its first
    second (text detector: a third of the samples, under TEXT_RATIO), and a star swap brought that window into a
    chess edit with a drop word over the caption. A segment next to a captioned one in the same camera shot
    whose text detector found a line in the same place (IoU > 0.4) gets `caption` (and `text`) too, repeatedly
    along the shot. Sources in `skip` (broadcasts whose scorebug band is cropped off) are left alone. Returns
    the ids flagged."""
    from itertools import pairwise

    shots: dict[tuple[str, int], list[Segment]] = {}
    for g in segments:
        if g.source not in skip:
            shots.setdefault((g.source, g.shot_index), []).append(g)
    hit: list[str] = []
    for shot in shots.values():
        shot.sort(key=lambda g: g.start)
        changed = True
        while changed:
            changed = False
            for a, b in pairwise(shot):
                for src, dst in ((a, b), (b, a)):
                    if ("caption" not in src.flags or "caption" in dst.flags or curated_still(dst)
                            or dst.text_ratio <= 0 or b.start - a.end > 0.1
                            or not any(iou(x, y) > 0.4 for x in src.text_boxes for y in dst.text_boxes)):
                        continue
                    if "text" not in dst.flags:
                        dst.quality = round(dst.quality * SOFT_FLAGS["text"], 3)
                    dst.flags = sorted({*dst.flags, "text", "caption"})
                    hit.append(dst.id)
                    changed = True
    return hit


def night_sensor(seg: Segment) -> bool:
    t = seg.tags or {}
    return any(w in " ".join([t.get("description", ""), *(t.get("issues") or [])]).lower() for w in NIGHT_SENSOR)


def night_sources(segments: list[Segment]) -> set[str]:
    """Sources shot mostly through night vision / thermal: every window of them is a sensor picture, even
    one whose description forgot to say so."""
    from collections import Counter
    tagged = [s for s in segments if (s.tags or {}).get("description")]
    n, night = Counter(s.source for s in tagged), Counter(s.source for s in tagged if night_sensor(s))
    return {src for src in n if night[src] >= max(2, 0.5 * n[src])}


BEAT_JITTER = 0.8  # measured beat gaps vary +-10-15%: a one-beat cut must not be judged against a long beat


def min_read_seconds(cls: str, beat_s: float, *, jitter: float = 1.0) -> float:
    beats, secs = READ_MIN[cls]
    return max(beats * beat_s * jitter, secs)


def mark_duplicates(segments: list[Segment]) -> None:
    """Cluster near-identical segments (25/50/75% frames within DUP_HAMMING bits) and keep the best of each
    cluster: highest quality, then most detail, then longest. Idempotent: earlier duplicate marks are
    recomputed, so it can run again across sources after per-file (cached) analysis."""
    for s in segments:
        s.duplicate_of = None
        s.flags = [f for f in s.flags if f != "duplicate"]
    n = len(segments)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def eligible(s: Segment) -> bool:
        return len(s.hashes) == 3 and not ({"blank", "short"} & set(s.flags))

    for i in range(n):
        if not eligible(segments[i]):
            continue
        for j in range(i + 1, n):
            if not eligible(segments[j]):
                continue
            # Pieces of one continuous shot are continuity, not re-use.
            if segments[i].source == segments[j].source and segments[i].shot_index == segments[j].shot_index:
                continue
            # Same content = the 25/50/75% frames match position by position (median of the three), so a
            # single similar frame (a fade, a shared backdrop) does not chain unrelated shots together.
            d = sorted(_hamming(x, y) for x, y in zip(segments[i].hashes, segments[j].hashes, strict=True))
            if d[1] <= DUP_HAMMING:
                parent[find(j)] = find(i)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    for members in groups.values():
        if len(members) < 2:
            continue
        best = max(members, key=lambda k: (segments[k].quality, segments[k].detail, segments[k].duration))
        for k in members:
            if k != best:
                segments[k].duplicate_of = segments[best].id
                if "duplicate" not in segments[k].flags:
                    segments[k].flags = sorted({*segments[k].flags, "duplicate"})


def usable_segments(segments: list[Segment], min_count: int = 6) -> list[Segment]:
    """Segments without hard flags; if that leaves too few, re-admit the best duplicates/short ones
    (never blank) so an edit can still be made, ranked by quality."""
    good = [s for s in segments if s.usable]
    if len(good) >= min_count:
        return good
    rest = sorted((s for s in segments if not s.usable and "blank" not in s.flags), key=lambda s: -s.quality)
    return good + rest[: max(0, min_count - len(good))]

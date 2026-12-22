"""Caption designer: timed words -> designed caption cards that are part of the edit ("franz captions").

The user's name (2026-11-30) for the kinetic typography of four reference edits (assets/references/inbox-1129;
style data in caption_styles/franz.json, measured by captionstudy.py): "the captions should be part of the
edit ... get really good at this knowing what to emphasize font style color weight etc". Captions here are
not a subtitle strip. Every card is designed from the words, the music and the frame under it:

WHAT TO EMPHASISE (three sizes do it, `tier`)
  punch    the word a viewer must catch, giant and stretched tall across the frame for a few frames (lyrics), or
           set big off the face (speech). Candidates are each line's punch phrase (ai/emphasis.heuristic: the
           name, the number, the loaded verb + object, both sides of a contrast); they score higher on a beat,
           on the drop, held long, or long ("INDESTRUCTIBLE" reads better giant than "RED"), and are rationed:
           at most `punch.max_share` of the words, `punch.min_gap_s` apart (both words of a two-word phrase may
           flash back to back: "RED" / "RIOT").
  normal   a short line that carries meaning, big, in a face of its own; the rest of its punch phrase is
           emphasised inside the card (emph face, colour, scale).
  whisper  filler and long chatty lines: small, thin, italic, centred (Kirishima's "THIS IS MY QUIRK").
FONT, WEIGHT, CASE   each tier's faces come from the style; normal cards rotate faces so consecutive cards differ
           (Demon Slayer sets every phrase differently), whisper keeps one face, punch is mostly ultra-condensed.
COLOUR     from the frame under the card: its strongest saturated hue (the eyes' pink, the red set) when one
           covers enough of the frame and contrasts with the patch the text sits on (>= `colour.min_contrast`,
           so never yellow on white), otherwise white on dark / near-black on light.
PLACE      the candidate spot with no face or mouth under it, the best contrast and the least clutter, nearest
           the eye line; a giant word that must cross a face is difference-blended so the face shows through.
TIME       words hard-cut on at their own frames (never before they are sung or said); a card ends at the next
           card, its last word + a short tail, a cut just after it, or `cards.max_hold_s`; a punch word snaps to a
           beat within `punch.snap_beat_frames`. Nothing over the outro.

All of it is deterministic: same words, beats, frames and style -> the same cards. Every choice is written to
`notes` (tier, face, colour, place, why) so a render can be checked against what was intended.

Use:
  cards, notes = design_cards(words, fps=30, total_frames=N, beats=[...], cuts=[...], views=views, mode="lyrics")
  plan, notes = apply_to_plan(plan, style="franz", lyrics=True)       # restyle a plan's captions (+ add lyrics)
  python -m edit_engine.captiondesign work/jobs/<job>/plan.json [--lyrics] [--out new_plan.json] [--sheet x.jpg]
"""

from __future__ import annotations

import argparse
import colorsys
import hashlib
import json
import logging
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Sequence

import numpy as np
from pydantic import BaseModel, Field

from .ai.emphasis import STOP, _strong, heuristic, norm
from .edl import EditPlan, TextOverlay, Word

log = logging.getLogger(__name__)

STYLE_DIR = Path(__file__).parent / "caption_styles"
VIEW_VERSION = 1  # bump when frame analysis output changes (cache key)
VIEW_W, VIEW_H = 216, 384  # analysis size of a 9:16 frame (a 16:9 plan analyses at 384 x 216: view_size)
Tier = Literal["whisper", "normal", "punch"]
Mode = Literal["lyrics", "speech"]


# ------------------------------------------------------------------------------------------------- style data


class FontChoice(BaseModel):
    family: str
    weight: int = 700
    italic: bool = False
    case: Literal["upper", "lower", "as_is"] = "upper"
    tracking: float = 0.0
    em: float = 0.6  # average advance of a glyph in em, for placement estimates (the renderer measures exactly)
    scale: float = 1.0  # size multiplier for this face (condensed faces set bigger)


class TierSpec(BaseModel):
    fonts: list[FontChoice]
    size_w: float = 0.1  # font size as a fraction of the width
    shadow: str = "lift"
    color: Literal["base", "accent", "accent_or_base"] = "base"
    accent_every: int = 1  # normal: every Nth card may take the accent (variety)
    width: float = 0.86
    emph_scale: float = 1.0
    fill: float = 0.0
    blend_over_face: str = ""
    hold_min: int = 5
    hold_max: int = 16
    speech_size_w: float = 0.2
    line_chars: int = 0  # whisper: break lines past this many characters (0 = 26)
    # normal: a card with an emphasised word keeps the base colour and gives the accent to that word only (ajm's
    # white "I HAVE" over a lime "NO"); False = the whole card may take the accent (franz)
    accent_on_emph: bool = False


class CardRules(BaseModel):
    max_words: int = 4
    max_line_chars: int = 13
    gap_break_s: float = 0.32
    min_frames: int = 6
    tail_frames: int = 5
    max_hold_s: float = 2.0
    end_on_cut_frames: int = 8
    snap_cut_frames: int = 0  # a card starts on a cut this close (refs: 33% start on a cut, chance 14%)


class PunchRules(BaseModel):
    max_share: float = 0.2
    min_gap_s: float = 1.4  # speech (the talking intro): a giant word every 1-2 s
    lyrics_min_gap_s: float = 3.0  # the montage: one every 3-6 s, on the song's hits
    snap_beat_frames: int = 3
    min_chars: int = 3
    hold_beats: list[float] = Field(default_factory=lambda: [1.0, 4.0])  # a giant word lasts 1-4 beats
    strobe: bool = True  # ... flickering with the beat: half a beat on, half off, from the landing


class ColourRules(BaseModel):
    base_on_dark: str = "#ffffff"
    base_on_light: str = "#0c0c0c"
    light_luma: float = 0.62
    accent_min_sat: float = 0.42
    accent_min_val: float = 0.35
    accent_min_share: float = 0.015
    min_contrast: float = 3.0


class PlacementRules(BaseModel):
    ys: list[float] = Field(default_factory=lambda: [0.5, 0.42, 0.6, 0.33, 0.7, 0.26, 0.78])
    side_xs: list[float] = Field(default_factory=lambda: [0.3, 0.7])
    face_margin: float = 0.035
    outro_free: bool = True


class CaptionStyle(BaseModel):
    name: str
    label: str = ""
    about: str = ""
    refs: list[str] = Field(default_factory=list)
    cards: CardRules = Field(default_factory=CardRules)
    tiers: dict[str, TierSpec]
    punch: PunchRules = Field(default_factory=PunchRules)
    colour: ColourRules = Field(default_factory=ColourRules)
    placement: PlacementRules = Field(default_factory=PlacementRules)
    measured: dict = Field(default_factory=dict)  # captionstudy numbers the style was set from (provenance only)
    behind: dict = Field(default_factory=dict)  # giant words behind the subject: behind.BehindRules


def caption_styles() -> list[str]:
    return sorted(p.stem for p in STYLE_DIR.glob("*.json"))


def load_caption_style(name: str = "franz") -> CaptionStyle:
    """A caption style by name ("franz", or its label "franz captions") or a path to a style JSON."""
    key = name.strip().lower().removesuffix(" captions").replace(" ", "_")
    path = Path(name) if name.endswith(".json") else STYLE_DIR / f"{key}.json"
    if not path.exists():
        raise ValueError(f"unknown caption style {name!r} (have: {', '.join(caption_styles())})")
    return CaptionStyle.model_validate_json(path.read_text())


# ------------------------------------------------------------------------------------------------- inputs


@dataclass
class TimedWord:
    text: str
    frame: int  # timeline frame the word starts (sung / said)
    end: int  # timeline frame it ends
    emph: bool = False  # already marked as part of its line's punch phrase
    voice: str = ""  # who says it (the plan caption's colour); "" = one voice
    aside: bool = False  # the questioner / narrator (a "Reporter-" label): never a punch word, always small
    voice_color: str = ""  # the colour the plan gave this voice ("" = choose from the frame)


@dataclass
class View:
    """What is on screen at one timeline frame, in output (9:16) space, from a small analysis frame."""

    frame: int
    faces: list[list[float]] = field(default_factory=list)  # [x0, y0, x1, y1] fractions
    mouths: list[list[float]] = field(default_factory=list)
    luma: list[list[float]] = field(default_factory=list)  # 16 rows x 9 cols of mean luma 0-1
    edges: list[list[float]] = field(default_factory=list)  # same grid: edge density 0-1
    accent: str = ""  # strongest saturated colour, "" if none
    accent_share: float = 0.0
    mean_rgb: list[list[list[float]]] = field(default_factory=list)  # 16x9 grid of mean RGB 0-1


@dataclass
class Card:
    words: list[TimedWord]
    tier: Tier = "normal"
    start: int = 0
    end: int = 0
    lines: list[int] = field(default_factory=list)
    why: str = ""


# ------------------------------------------------------------------------------------------------- colour


def hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def rgb_hex(rgb: Sequence[float]) -> str:
    return "#" + "".join(f"{int(round(max(0.0, min(1.0, c)) * 255)):02x}" for c in rgb)


def rel_luminance(rgb: Sequence[float]) -> float:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: Sequence[float], b: Sequence[float]) -> float:
    """WCAG contrast ratio of two RGB colours (1 = same, 21 = black on white)."""
    la, lb = rel_luminance(a), rel_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def accent_of(rgb_small: np.ndarray, rules: ColourRules) -> tuple[str, float]:
    """The frame's strongest saturated colour as a vivid text colour, and the share of pixels it covers.
    `rgb_small` is HxWx3 float 0-1. Hues are binned (18 bins), weighted by saturation x value."""
    import cv2

    hsv = cv2.cvtColor((rgb_small * 255).astype(np.uint8), cv2.COLOR_RGB2HSV).reshape(-1, 3).astype(float)
    h, s, v = hsv[:, 0] * 2.0, hsv[:, 1] / 255.0, hsv[:, 2] / 255.0  # OpenCV hue is 0-179
    ok = (s >= rules.accent_min_sat) & (v >= rules.accent_min_val)
    if ok.mean() < rules.accent_min_share:
        return "", float(ok.mean())
    bins = (h[ok] // 20).astype(int) % 18
    weight = s[ok] * v[ok]
    hist = np.bincount(bins, weights=weight, minlength=18)
    hist = hist + 0.5 * (np.roll(hist, 1) + np.roll(hist, -1))  # neighbouring bins count half (hue wraps)
    b = int(np.argmax(hist))
    sel = np.abs(((h[ok] - (b * 20 + 10) + 180) % 360) - 180) <= 20
    share = float(sel.sum()) / len(h)
    if share < rules.accent_min_share:
        return "", share
    hue = float(np.average(h[ok][sel], weights=weight[sel])) / 360.0
    sat = max(0.72, float(np.median(s[ok][sel])))
    r, g, bl = colorsys.hsv_to_rgb(hue, min(1.0, sat), 1.0)
    return rgb_hex((r, g, bl)), share


# ------------------------------------------------------------------------------------------------- frames


def view_size(width: int, height: int) -> tuple[int, int]:
    """Analysis size of the output frame: the short side 216 px, the plan's aspect kept (9:16 -> 216 x 384,
    16:9 -> 384 x 216)."""
    short = 216
    if width <= height:
        return short, max(short, int(round(short * height / max(1, width))))
    return max(short, int(round(short * width / max(1, height)))), short


def grab_frame(src: str, t: float, width: int = 640) -> np.ndarray | None:
    from .media import probe_video, require_binary

    try:
        info = probe_video(Path(src))
    except Exception:  # noqa: BLE001
        return None
    w = min(width, info.width) // 2 * 2
    h = int(round(info.height * w / max(1, info.width) / 2)) * 2
    cmd = [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(src),
           "-frames:v", "1", "-an", "-sn", "-vf", f"scale={w}:{h}:flags=area,format=bgr24", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=False).stdout
    if len(raw) < w * h * 3:
        return None
    return np.frombuffer(raw, np.uint8, w * h * 3).reshape(h, w, 3).copy()


def _out_crop(frame: np.ndarray, clip: dict, src_t: float, out_w: int, out_h: int,
              to: tuple[int, int] | None = None) -> np.ndarray:
    """The window the edit shows of a source frame (fill layout along the clip's track; fitted layouts are
    shown whole, letterboxed into the frame), at the analysis size or `to` = (w, h)."""
    import cv2

    from .tracking import crop_rect, interp_track

    src = clip.get("source") or {}
    fh, fw = frame.shape[:2]
    vw, vh = to or view_size(out_w, out_h)
    layout = src.get("layout", "fill")
    if layout != "fill":
        canvas = np.zeros((vh, vw, 3), np.uint8)
        sc = min(vw / fw, vh / fh)
        nw, nh = max(2, int(round(fw * sc))), max(2, int(round(fh * sc)))
        small = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
        y0, x0 = max(0, (vh - nh) // 2), max(0, (vw - nw) // 2)
        canvas[y0:y0 + nh, x0:x0 + nw] = small[:vh - y0, :vw - x0]
        return canvas
    track = src.get("track") or []
    if track:
        cx, cy, z = (float(a[0]) for a in interp_track(track, [src_t]))
    else:
        cx, cy, z = float(src.get("subject_x", 0.5)), float(src.get("subject_y", 0.5)), 1.0
    z *= float(clip.get("zoom_from", 1.0) or 1.0)
    x, y, w, h = (float(np.asarray(v).ravel()[0]) for v in crop_rect(fw, fh, out_w, out_h, cx, cy, z, src.get("crop_bottom")))
    x0, y0 = int(max(0, round(x))), int(max(0, round(y)))
    x1, y1 = int(min(fw, round(x + w))), int(min(fh, round(y + h)))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return cv2.resize(frame, (vw, vh), interpolation=cv2.INTER_AREA)
    return cv2.resize(frame[y0:y1, x0:x1], (vw, vh), interpolation=cv2.INTER_AREA)


def analyse_view(img_bgr: np.ndarray, frame: int, rules: ColourRules, detector=None) -> View:
    """Faces, mouths, luma / edge grids and the accent colour of one analysis frame of the output (any aspect:
    the grid is 16 rows x 9 columns on a vertical frame, 9 x 16 on a landscape one)."""
    import cv2

    img = img_bgr
    VH, VW = img.shape[:2]
    if min(VH, VW) != 216:
        VW, VH = view_size(VW, VH)
        img = cv2.resize(img_bgr, (VW, VH), interpolation=cv2.INTER_AREA)
    rgb = img[:, :, ::-1].astype(np.float32) / 255.0
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 60, 160).astype(np.float32) / 255.0
    gy, gx = (16, 9) if VH >= VW else (9, 16)
    ch, cw = VH // gy, VW // gx
    luma = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2])
    lg = luma[:gy * ch, :gx * cw].reshape(gy, ch, gx, cw).mean(axis=(1, 3))
    eg = edges[:gy * ch, :gx * cw].reshape(gy, ch, gx, cw).mean(axis=(1, 3))
    mg = rgb[:gy * ch, :gx * cw].reshape(gy, ch, gx, cw, 3).mean(axis=(1, 3))
    faces, mouths = [], []
    if detector is not None:
        big = cv2.resize(img, (VW * 2, VH * 2), interpolation=cv2.INTER_LINEAR)
        try:
            dets = detector(big)
        except Exception:  # noqa: BLE001
            dets = []
        for d in dets:
            x, y, w, h = (float(v) for v in d[:4])
            W2, H2 = VW * 2, VH * 2
            faces.append([x / W2, y / H2, (x + w) / W2, (y + h) / H2])
            if len(d) >= 14:
                mx = [float(d[10]), float(d[12])]
                my = [float(d[11]), float(d[13])]
                pad_x, pad_y = 0.25 * w, 0.18 * h
                mouths.append([(min(mx) - pad_x) / W2, (min(my) - pad_y) / H2, (max(mx) + pad_x) / W2,
                               (max(my) + pad_y) / H2])
    acc, share = accent_of(rgb, rules)
    return View(frame=frame, faces=faces, mouths=mouths, luma=lg.round(4).tolist(), edges=eg.round(4).tolist(),
                accent=acc, accent_share=round(share, 4), mean_rgb=mg.round(4).tolist())


def plan_views(plan: EditPlan, frames: Sequence[int], cache_dir: Path | None = None) -> dict[int, View]:
    """A View for each timeline frame in `frames`, from the plan's clips (source frame at that moment, cropped
    the way the edit shows it). Cached per (source, time, crop)."""
    from .tracking import yunet_detector

    style = load_caption_style("franz")  # colour thresholds are shared by every style for now
    det = yunet_detector()
    clips = [c.model_dump() if hasattr(c, "model_dump") else c for c in plan.clips]
    out: dict[int, View] = {}
    cache = Path(cache_dir) if cache_dir else None
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    for f in sorted(set(int(x) for x in frames)):
        clip = next((c for c in clips if c["from_frame"] <= f < c["from_frame"] + c["duration_frames"]), None)
        if clip is None or not (clip.get("source") or {}).get("path"):
            out[f] = View(frame=f)
            continue
        src = clip["source"]
        local = (f - clip["from_frame"]) / plan.fps
        src_t = float(src["start"]) + local * float(clip.get("speed", 1.0) or 1.0)
        key = None
        if cache:
            p = Path(src["path"])
            st = p.stat() if p.exists() else None
            ident = f"{p}|{st.st_size if st else 0}|{st.st_mtime if st else 0}|{src_t:.3f}|{json.dumps(src.get('track'))}|" \
                    f"{src.get('layout')}|{clip.get('zoom_from')}|{plan.width}x{plan.height}|v{VIEW_VERSION}"
            key = cache / (hashlib.sha1(ident.encode()).hexdigest()[:20] + ".json")
            if key.exists():
                try:
                    d = json.loads(key.read_text())
                    d["frame"] = f
                    out[f] = View(**d)
                    continue
                except (ValueError, TypeError):
                    pass
        img = grab_frame(src["path"], src_t)
        if img is None:
            out[f] = View(frame=f)
            continue
        view = analyse_view(_out_crop(img, clip, src_t, plan.width, plan.height), f, style.colour, det)
        out[f] = view
        if key:
            key.write_text(json.dumps(view.__dict__))
    return out


# ------------------------------------------------------------------------------------------------- emphasis


def _clean(w: str) -> str:
    return w.strip(".,!?;:\"'()[]…—-")


def _lines(words: Sequence[TimedWord], fps: float, gap_s: float = 0.5) -> list[list[int]]:
    """Word indices grouped into lines: a pause of `gap_s` or a sentence end starts a new one."""
    out: list[list[int]] = []
    cur: list[int] = []
    for i, w in enumerate(words):
        if cur and (w.frame - words[cur[-1]].end > gap_s * fps or words[cur[-1]].text.rstrip("\"')").endswith((".", "!", "?"))):
            out.append(cur)
            cur = []
        cur.append(i)
    if cur:
        out.append(cur)
    return out


def _near(frame: int, marks: Sequence[int], tol: int) -> int | None:
    """The mark nearest `frame` within `tol` frames, or None."""
    if not marks:
        return None
    arr = np.asarray(marks)
    i = int(np.argmin(np.abs(arr - frame)))
    return int(arr[i]) if abs(int(arr[i]) - frame) <= tol else None


# words that name a quality or a rank read best giant (INDESTRUCTIBLE, UNBREAKABLE, EGOTISTICAL, THE STRONGEST)
QUALITY_SUFFIXES = ("able", "ible", "est", "ical", "ous", "less", "ful", "ive", "ant", "ent", "ary")
REVEAL_VERBS = {"appeared", "arrived", "awakened", "awoke", "returned", "rose", "unleashed", "born", "came", "begins",
                "began", "ended", "won", "lost", "fell", "broke", "changed", "became", "revealed"}
SWEARS = {"fuck", "fucking", "shit", "bitch", "damn", "hell", "ass", "motherfucker", "goddamn"}


def choose_emphasis(words: Sequence[TimedWord], *, fps: float, style: CaptionStyle, beats: Sequence[int] = (),
                    drops: Sequence[int] = (), stars: Sequence[str] = (), mode: Mode = "lyrics"
                    ) -> tuple[set[int], set[int], dict[int, str]]:
    """(punch word indices, emphasised word indices, why per punch word). Each line's punch phrase
    (emphasis.heuristic, or words already marked emph) gives candidates; the strongest are rationed into punch
    words, the rest of each phrase stays emphasised inside its card."""
    lines = _lines(words, fps)
    emph: set[int] = set()
    for ln in lines:
        marked = [i for i in ln if words[i].emph]
        if marked:
            emph.update(marked)
            continue
        picks = {norm(p) for p in heuristic(" ".join(words[i].text for i in ln), list(stars))}
        emph.update(i for i in ln if norm(words[i].text) in picks or norm(words[i].text) in SWEARS)
    scored: list[tuple[float, int, str]] = []
    for i in emph:
        w = words[i]
        n = norm(w.text)
        if w.aside:
            continue
        if len(n) < style.punch.min_chars and not re.search(r"\d", n):
            continue
        score, why = 1.0, ["punch phrase"]
        if _near(w.frame, beats, 2) is not None:
            score += 0.6
            why.append("on a beat")
        if _near(w.frame, drops, 4) is not None:
            score += 1.2
            why.append("on the drop")
        held = (w.end - w.frame) / fps
        if held >= 0.45:
            score += 0.5
            why.append(f"held {held:.1f} s")
        if len(n) >= 7:
            score += min(0.6, 0.12 * (len(n) - 6))
            why.append("long word")
        if re.search(r"\d", n) or (_clean(w.text)[:1].isupper() and i > 0 and n not in STOP):
            score += 0.4
            why.append("name / number")
        if len(n) >= 5 and n.endswith(QUALITY_SUFFIXES):
            score += 0.5
            why.append("names a quality")
        if n in REVEAL_VERBS:
            score += 0.5
            why.append("the reveal")
        if n in SWEARS:
            score += 0.6
            why.append("the swear")
        scored.append((score, i, ", ".join(why)))
    scored.sort(key=lambda s: (-s[0], s[1]))
    budget = max(1, int(round(style.punch.max_share * len(words)))) if words else 0
    gap = (style.punch.lyrics_min_gap_s if mode == "lyrics" else style.punch.min_gap_s) * fps
    punch: set[int] = set()
    why: dict[int, str] = {}
    for score, i, reason in scored:
        if len(punch) >= budget:
            break
        neighbours = {i - 1, i + 1} & punch
        clear = all(abs(words[i].frame - words[j].frame) >= gap for j in punch if j not in neighbours)
        if clear:
            punch.add(i)
            why[i] = f"{reason} (score {score:.1f})"
    return punch, emph - punch, why


# ------------------------------------------------------------------------------------------------- cards


def build_cards(words: Sequence[TimedWord], punch: set[int], *, fps: float, style: CaptionStyle,
                cuts: Sequence[int] = ()) -> list[Card]:
    """Words -> cards: a punch word alone; otherwise up to `cards.max_words`, broken at pauses, sentence ends
    and (once a card has two words) at a cut."""
    r = style.cards
    cards: list[Card] = []
    cur: list[TimedWord] = []

    def flush() -> None:
        nonlocal cur
        if cur:
            cards.append(Card(words=cur))
            cur = []

    for i, w in enumerate(words):
        if i in punch:
            flush()
            cards.append(Card(words=[w], tier="punch"))
            continue
        if cur:
            prev = cur[-1]
            gap = w.frame - prev.end
            cut_between = any(prev.frame < c <= w.frame for c in cuts)
            if (len(cur) >= r.max_words or gap > r.gap_break_s * fps
                    or prev.text.rstrip("\"')").endswith((".", "!", "?", ",", ";", ":"))
                    or (cut_between and len(cur) >= 2) or w.voice != prev.voice):
                flush()
        cur.append(w)
    flush()
    merged: list[Card] = []
    for c in cards:
        prev = merged[-1] if merged else None
        if (prev is not None and prev.tier != "punch" and c.tier != "punch" and len(prev.words) == 1
                and not _strong(norm(prev.words[0].text)) and prev.words[0].voice == c.words[0].voice
                and c.words[0].frame - prev.words[0].end <= 1.2 * fps
                and len(prev.words) + len(c.words) <= r.max_words):
            prev.words = prev.words + c.words  # "I'M" alone for a second reads as a glitch
            continue
        merged.append(c)
    return merged


def _split_lines(texts: list[str], max_chars: int) -> list[int]:
    """Words per line so no line runs past `max_chars` where it can be helped; [] = one line. Lines are balanced
    (the fewest lines, then the shortest longest line): never one word left alone under three ("YOU / GUYS")."""
    n = len(texts)
    total = sum(len(t) for t in texts) + n - 1
    if total <= max_chars or n < 2:
        return []
    widths = [len(t) for t in texts]

    def span(a: int, b: int) -> int:
        return sum(widths[a:b]) + (b - a - 1)

    best: tuple[int, list[int]] | None = None
    for k in range(2, n + 1):  # k lines
        # dynamic programme over break points: minimise the longest line
        INF = 10 ** 9
        dp = [[INF] * (n + 1) for _ in range(k + 1)]
        cut = [[0] * (n + 1) for _ in range(k + 1)]
        dp[0][0] = 0
        for j in range(1, k + 1):
            for b in range(j, n + 1):
                for a in range(j - 1, b):
                    v = max(dp[j - 1][a], span(a, b))
                    if v < dp[j][b]:
                        dp[j][b], cut[j][b] = v, a
        if dp[k][n] >= INF:
            continue
        counts, b = [], n
        for j in range(k, 0, -1):
            a = cut[j][b]
            counts.append(b - a)
            b = a
        counts.reverse()
        if best is None or dp[k][n] < best[0]:
            best = (dp[k][n], counts)
        if dp[k][n] <= max_chars:
            return counts
    return best[1] if best else []


def _box(x: float, y: float, w: float, h: float) -> list[float]:
    return [x - w / 2, y - h / 2, x + w / 2, y + h / 2]


def _overlap(a: Sequence[float], b: Sequence[float]) -> float:
    """Area of a ∩ b as a share of b."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
    return ix * iy / area


def _grid_mean(grid: list[list], box: Sequence[float]) -> np.ndarray | None:
    if not grid:
        return None
    g = np.asarray(grid, dtype=float)
    rows, cols = g.shape[0], g.shape[1]
    r0, r1 = int(np.clip(box[1] * rows, 0, rows - 1)), int(np.clip(np.ceil(box[3] * rows), 1, rows))
    c0, c1 = int(np.clip(box[0] * cols, 0, cols - 1)), int(np.clip(np.ceil(box[2] * cols), 1, cols))
    return g[r0:max(r1, r0 + 1), c0:max(c1, c0 + 1)].reshape(-1, *g.shape[2:]).mean(axis=0)


def _place(view: View | None, bw: float, bh: float, style: CaptionStyle, tier: Tier, aspect: float,
           avoid: tuple[float, float] | None = None) -> tuple[float, float, float, str]:
    """(x, y, score, why) of the best spot for a block bw x bh (fractions of W, H). `avoid` = the previous
    normal card's spot: the next one moves when another spot is nearly as good (phrases travel round the frame)."""
    pr = style.placement
    cands = [(0.5, y) for y in pr.ys]
    if tier == "normal" and bw <= 0.56:
        cands += [(x, y) for x in pr.side_xs for y in (0.42, 0.5, 0.6)]
    best = (0.5, pr.ys[0], -1e9, "")
    m = pr.face_margin
    for k, (x, y) in enumerate(cands):
        b = _box(x, y, bw, bh)
        if b[1] < 0.06 or b[3] > (0.86 if aspect < 1 else 0.94):  # status bar / TikTok's caption band
            continue
        score = -0.9 * abs(y - 0.5) - 0.15 * abs(x - 0.5) - 0.01 * k
        if avoid is not None and abs(x - avoid[0]) < 1e-6 and abs(y - avoid[1]) < 1e-6:
            score -= 0.3
        why = []
        if view is not None:
            for f in view.faces:
                fb = [f[0] - m, f[1] - m * aspect, f[2] + m, f[3] + m * aspect]
                ov = _overlap(b, fb)
                if ov > 0:
                    score -= 6.0 * ov + 1.0
                    why.append("face")
            for mo in view.mouths:
                if _overlap(b, mo) > 0:
                    score -= 4.0
                    why.append("mouth")
            ed = _grid_mean(view.edges, b)
            if ed is not None:
                score -= 1.2 * float(ed)
        if score > best[2]:
            best = (x, y, score, "+".join(why) or "clear")
    return best


def _colour_for(view: View | None, box: Sequence[float], style: CaptionStyle, want_accent: bool,
                prefer: str = "", prefer_relax: float = 1.0) -> tuple[str, str]:
    """(text colour, why). `prefer` (the speaker's colour in the plan) when readable on the patch; else the
    shot's accent when wanted, present and readable; else white on dark / near-black on light."""
    c = style.colour
    patch = _grid_mean(view.mean_rgb, box) if view is not None and view.mean_rgb else None
    patch_rgb = tuple(float(v) for v in patch) if patch is not None else (0.1, 0.1, 0.1)
    base = c.base_on_light if rel_luminance(patch_rgb) ** (1 / 2.2) >= c.light_luma else c.base_on_dark
    if prefer and contrast(hex_rgb(prefer), patch_rgb) >= c.min_contrast * prefer_relax:
        return prefer, f"the speaker's colour {prefer}"
    if want_accent and view is not None and view.accent and contrast(hex_rgb(view.accent), patch_rgb) >= c.min_contrast:
        return view.accent, f"shot accent {view.accent} ({view.accent_share:.0%} of the frame)"
    if want_accent and view is not None and view.accent:
        return base, f"accent {view.accent} too weak on this patch (contrast {contrast(hex_rgb(view.accent), patch_rgb):.1f})"
    return base, "base on " + ("light" if base == c.base_on_light else "dark")


def design_cards(words: Sequence[TimedWord], *, fps: float, width: int, height: int, total_frames: int,
                 style: CaptionStyle | str = "franz", beats: Sequence[int] = (), drops: Sequence[int] = (),
                 cuts: Sequence[int] = (), views: dict[int, View] | None = None, view_at=None,
                 mode: Mode = "lyrics", stars: Sequence[str] = (), outro_from: int | None = None,
                 seed: int = 0) -> tuple[list[TextOverlay], list[str]]:
    """Timed words -> franz TextOverlays + one note per card. `views` (or `view_at(frame) -> View`) gives the
    frame under each card; without either, cards are placed and coloured blind (centre, base colours)."""
    st = load_caption_style(style) if isinstance(style, str) else style
    words = [w for w in words if _clean(w.text)]
    if outro_from is not None and st.placement.outro_free:
        words = [w for w in words if w.frame < outro_from]
    if not words:
        return [], []
    punch, emph, why_punch = choose_emphasis(words, fps=fps, style=st, beats=beats, drops=drops, stars=stars, mode=mode)
    index = {id(w): i for i, w in enumerate(words)}
    cards = build_cards(words, punch, fps=fps, style=st, cuts=cuts)
    r = st.cards
    beats_l = sorted(int(b) for b in beats)
    cuts_l = sorted(int(c) for c in cuts)
    # timing: starts, then ends (each card ends before the next one starts)
    prev_word = -1
    for c in cards:
        c.start = c.words[0].frame
        if c.tier == "punch" and mode == "lyrics":
            snap = _near(c.start, beats_l, st.punch.snap_beat_frames)
            if snap is not None and snap >= 0:
                c.start = snap
        elif r.snap_cut_frames:
            cut = _near(c.start, cuts_l, r.snap_cut_frames)
            if cut is not None and cut > prev_word:
                c.start = cut  # the words land with the picture change
        prev_word = c.words[-1].frame
    for k, c in enumerate(cards):
        nxt = cards[k + 1].start if k + 1 < len(cards) else total_frames
        last = c.words[-1]
        if c.tier == "punch" and mode == "lyrics":
            beat = _beat_len(beats_l, c.start, fps)
            lo, hi = st.punch.hold_beats
            unit = beat / 2  # in half beats: the refs' giant words last 2-33 frames (median 10)
            held = max(last.end - last.frame, lo * beat)
            end = c.start + int(round(min(hi * beat, max(lo * beat, round(held / unit) * unit))))
            end = max(end, c.start + st.tiers["punch"].hold_min)
        else:
            end = min(last.end + r.tail_frames, c.start + int(r.max_hold_s * fps))
            cut = next((x for x in cuts_l if last.frame < x <= end + r.end_on_cut_frames), None)
            if cut is not None and cut - c.start >= r.min_frames:
                end = cut  # the text dies with the cut
            end = max(end, c.start + r.min_frames)
        if outro_from is not None and st.placement.outro_free:
            end = min(end, outro_from)
        c.end = max(c.start + 1, min(end, nxt, total_frames))
    # tiers for the non-punch cards: short meaningful lines are set big, long or empty ones small
    for c in cards:
        if c.tier == "punch":
            continue
        # a word the spec marked (emph) counts even when short: ajm's "I HAVE NO intention" sets NO big
        strong = [w for w in c.words if _strong(norm(w.text)) or index[id(w)] in emph]
        chars = sum(len(w.text) for w in c.words)
        if any(w.aside for w in c.words):
            c.tier, c.why = "whisper", "the question (a labelled voice) stays small"
        elif not strong:
            c.tier, c.why = "whisper", "no strong word"
        elif mode == "speech" and (len(c.words) >= 4 or chars > 18):
            c.tier, c.why = "whisper", "a long spoken line stays small"
        elif len(c.words) <= 3 or any(index[id(w)] in emph for w in c.words):
            c.tier, c.why = "normal", "short line with meaning" if len(c.words) <= 3 else "carries the punch phrase"
        else:
            c.tier, c.why = "whisper", "long line"
    out: list[TextOverlay] = []
    notes: list[str] = []
    normal_k = 0
    punch_k = 0
    last_normal: tuple[float, float] | None = None
    aspect = width / height
    for k, c in enumerate(cards):
        spec = st.tiers[c.tier]
        if c.tier == "normal":
            font = spec.fonts[(seed + normal_k) % len(spec.fonts)]
            normal_k += 1
        elif c.tier == "punch":
            font = spec.fonts[(seed + punch_k) % len(spec.fonts)]
            punch_k += 1
        else:
            font = spec.fonts[0]
        texts = [_clean(w.text) if c.tier == "punch" else w.text for w in c.words]
        shown = [t.upper() if font.case == "upper" else t.lower() if font.case == "lower" else t for t in texts]
        giant = c.tier == "punch" and mode == "lyrics"
        if giant:
            size_px = 0.0
            lines: list[int] = []
            bw, bh = spec.width, spec.fill + 0.04
        else:
            sw = spec.speech_size_w if (c.tier == "punch") else spec.size_w
            size_px = round(sw * font.scale * min(width, height), 1)
            lines = _split_lines(shown, r.max_line_chars if c.tier != "whisper" else (spec.line_chars or 26))
            nlines = max(1, len(lines))
            longest = max((sum(len(t) for t in shown[a:a + n]) + n - 1 for a, n in _line_spans(lines, len(shown))),
                          default=len(" ".join(shown)))
            est_w = min(spec.width, longest * (font.em + font.tracking) * size_px / width)
            bw = est_w
            bh = nlines * size_px * 1.05 / height
            if est_w >= spec.width - 1e-6:  # the renderer will shrink it to fit: so the height shrinks too
                bh *= spec.width / max(1e-6, longest * (font.em + font.tracking) * size_px / width)
        mid = (c.start + c.end) // 2
        view = (view_at(mid) if view_at else None) if views is None else views.get(mid)
        if giant:
            x, y, score, where = 0.5, 0.5, 0.0, "full frame"
        else:
            x, y, score, where = _place(view, bw, bh, st, c.tier, aspect, last_normal if c.tier == "normal" else None)
            if c.tier == "normal":
                last_normal = (x, y)
        box = _box(x, y, bw, bh)
        want_accent = spec.color == "accent" or (spec.color == "accent_or_base" and
                                                 (c.tier == "punch" or (normal_k - 1) % max(1, spec.accent_every) == 0))
        voice_color = c.words[0].voice_color
        prefer = voice_color if (want_accent or c.words[0].aside) else ""
        colour, cwhy = _colour_for(view, box, st, want_accent, prefer, 0.6 if c.words[0].aside else 1.0)
        blend = ""
        if giant and view is not None and view.faces and spec.blend_over_face:
            blend = spec.blend_over_face
            colour = "#ffffff"  # difference needs white to show the face through, inverted
            cwhy = "white, difference-blended over the face"
        emph_font, emph_scale, emph_color = "", 0.0, ""
        cw = [Word(text=t, frame=int(max(c.start, w.frame)), emph=index[id(w)] in emph) for t, w in zip(texts, c.words)]
        if c.tier == "normal" and any(w.emph for w in cw) and len(cw) > 1:
            alt = [f for f in spec.fonts if f.family != font.family and f.italic != font.italic] or \
                  [f for f in spec.fonts if f.family != font.family]
            if alt:
                emph_font = alt[(seed + k) % len(alt)].family
            emph_scale = spec.emph_scale
            if view is not None and view.accent and colour != view.accent and \
                    contrast(hex_rgb(view.accent), tuple(_grid_mean(view.mean_rgb, box) if view.mean_rgb else (0.1,) * 3)) >= st.colour.min_contrast:
                emph_color = view.accent
            if spec.accent_on_emph and view is not None and view.accent and colour == view.accent:
                colour, cwhy = _colour_for(view, box, st, False, "", 1.0)
                emph_color = view.accent
                cwhy += f"; the accent {view.accent} on the emphasised word only"
        elif c.tier == "whisper":
            cw = [w.model_copy(update={"emph": False}) for w in cw]
        card = TextOverlay(
            text=" ".join(shown), from_frame=c.start, duration_frames=max(1, c.end - c.start), preset="franz",
            words=cw, font_family=font.family, size=size_px, color=colour, weight=font.weight, italic=font.italic,
            case=font.case, tracking=font.tracking, shadow=spec.shadow if not blend else "none",  # type: ignore[arg-type]
            y=round(y, 3), x=0.0 if abs(x - 0.5) < 1e-6 else round(x, 3), width=spec.width,
            fill=spec.fill if giant else 0.0, lines=lines, blend=blend,  # type: ignore[arg-type]
            emph_font=emph_font, emph_scale=emph_scale if emph_font or emph_scale > 1 else 0.0, emph_color=emph_color,
        )
        pieces = _strobe(card, _beat_len(beats_l, c.start, fps)) if giant and st.punch.strobe else [card]
        out += pieces
        tag = c.why or why_punch.get(index[id(c.words[0])], "")
        notes.append(f"franz {c.start}-{c.end} {c.tier} '{' '.join(shown)}': {font.family} {font.weight}"
                     f"{' italic' if font.italic else ''} {font.case}, {colour} ({cwhy}), at x {x:.2f} y {y:.2f} "
                     f"({where}){' blend ' + blend if blend else ''}{f', strobed x{len(pieces)}' if len(pieces) > 1 else ''}; {tag}")
    return out, notes


def _beat_len(beats: Sequence[int], frame: int, fps: float) -> float:
    """Frames per beat around `frame` (median of the nearby beat gaps; 0.5 s without beats)."""
    if len(beats) < 2:
        return 0.5 * fps
    arr = np.asarray(beats, dtype=float)
    i = int(np.searchsorted(arr, frame))
    gaps = np.diff(arr[max(0, i - 4):i + 4])
    gaps = gaps[gaps > 0]
    return float(np.median(gaps)) if len(gaps) else 0.5 * fps


def _strobe(card: TextOverlay, beat: float) -> list[TextOverlay]:
    """A giant word flickering with the music: on for half a beat, off for half, from its landing; the first
    beat holds solid so the word reads. One overlay per on-segment (each cuts on integer frames)."""
    n = card.duration_frames
    half = max(2, int(round(beat / 2)))
    if n <= int(round(beat)) + half:
        return [card]
    out = []
    first = int(round(beat))
    out.append(card.model_copy(update={"duration_frames": first}))
    f = first + half
    while f < n:
        d = min(half, n - f)
        if d >= 2:
            out.append(card.model_copy(update={"from_frame": card.from_frame + f, "duration_frames": d,
                                               "words": [w.model_copy(update={"frame": card.from_frame + f}) for w in card.words]}))
        f += 2 * half
    return out


def _line_spans(lines: list[int], n: int) -> list[tuple[int, int]]:
    if not lines:
        return [(0, n)]
    out, a = [], 0
    for k in lines:
        out.append((a, k))
        a += k
    return out


# ------------------------------------------------------------------------------------------------- plans


SPEAKER_LABEL = re.compile(r"^[A-Z][A-Za-z.]{0,14}[-:]$")  # "Reporter-", "Q:", "Interviewer:"
PLAIN = {"", "#fff", "#ffffff", "white"}


def words_from_texts(plan: EditPlan) -> tuple[list[TimedWord], list[int]]:
    """Spoken words of a plan's caption overlays (their timeline frames; each word ends where the next starts,
    at most 0.6 s later) and the indices of the overlays they came from. The overlay's colour names the voice
    (story specs colour the reporter and the star apart); a voice whose caption opens with a speaker label
    ("Reporter-") is an aside: the label is dropped and its words are never punch words."""
    caps = [(k, t) for k, t in enumerate(plan.texts) if t.preset in ("caption", "franz") and t.words]
    asides = {(t.color or "").lower() for _, t in caps if SPEAKER_LABEL.match(t.words[0].text)}
    words: list[TimedWord] = []
    used: list[int] = []
    for k, t in caps:
        used.append(k)
        voice = (t.color or "").lower()
        aside = voice in asides
        vcol = "" if voice in PLAIN else t.color
        end_all = t.from_frame + t.duration_frames
        for i, w in enumerate(t.words):
            if i == 0 and SPEAKER_LABEL.match(w.text) and len(t.words) > 1:
                continue
            nxt = t.words[i + 1].frame if i + 1 < len(t.words) else end_all
            words.append(TimedWord(text=w.text, frame=w.frame, end=min(nxt, w.frame + int(0.6 * plan.fps)), emph=w.emph,
                                   voice=voice, aside=aside, voice_color=vcol))
    words.sort(key=lambda w: w.frame)
    return words, used


def lyric_words(plan: EditPlan, cache_dir: Path, *, avoid: Sequence[tuple[int, int]] = ()) -> list[TimedWord]:
    """The song's words on the timeline, from a cached Whisper transcript of each music piece (original-file
    seconds mapped through the piece's in-point and treatment), skipping `avoid` spans (talking pieces)."""
    from .transcribe import transcribe
    from .vocals import HALLUCINATIONS

    mix = plan.audio.mix if plan.audio and getattr(plan.audio, "mix", None) else None
    pieces = list(mix.music) if mix else []
    out: list[TimedWord] = []
    for p in pieces:
        try:
            tr = transcribe(p.path, cache_dir=Path(cache_dir) / "transcripts")
        except Exception as exc:  # noqa: BLE001 - lyrics never block a plan
            log.warning("lyrics unavailable for %s: %s", Path(p.path).name, exc)
            continue
        factor = 1.0
        if p.treatment == "slowed":
            factor = float(getattr(p, "factor", 0.0) or 0.0) or 1.0 / 0.8
        for w in tr.words:
            if w.text.strip().lower() in HALLUCINATIONS:
                continue
            t0, t1 = w.start * factor, w.end * factor
            if t0 < p.src_start or t1 > p.src_end:
                continue
            f0 = p.at_frame + int(round((t0 - p.src_start) * plan.fps))
            f1 = p.at_frame + int(round((t1 - p.src_start) * plan.fps))
            if any(a <= f0 < b for a, b in avoid):
                continue
            out.append(TimedWord(text=w.text.strip(), frame=f0, end=max(f0 + 1, f1)))
    out.sort(key=lambda w: w.frame)
    return out


def apply_to_plan(plan: EditPlan, *, style: str = "franz", lyrics: bool = False, speech: bool = True,
                  cache_dir: Path | None = None, outro_s: float = 1.5, stars: Sequence[str] = ()
                  ) -> tuple[EditPlan, list[str]]:
    """Restyle a plan's spoken captions as franz cards (speech mode) and, with `lyrics`, add the song's words
    as franz cards between them (lyrics mode). Other texts (titles, name cards) are kept."""
    from .config import get_settings

    cache = Path(cache_dir) if cache_dir else get_settings().work_dir / "cache"
    fps = plan.fps
    beats = list(plan.beat_frames or [])
    cuts = sorted({c.from_frame for c in plan.clips if c.from_frame > 0})
    total = plan.duration_frames
    outro_from = max(0, total - int(outro_s * fps)) if outro_s > 0 else None
    drops = sorted({c.from_frame for c in plan.clips if c.section == "drop"})[:1]
    spoken, used = words_from_texts(plan) if speech else ([], [])
    talk_spans = [(t.from_frame, t.from_frame + t.duration_frames) for k, t in enumerate(plan.texts) if k in used]
    sung = lyric_words(plan, cache, avoid=talk_spans) if lyrics else []
    groups = [(spoken, "speech"), (sung, "lyrics")]
    texts: list[TextOverlay] = []
    notes: list[str] = []
    probe: list[TextOverlay] = []
    # first pass blind to find each card's middle frame, then analyse exactly those frames
    for ws, mode in groups:
        if ws:
            cards, _ = design_cards(ws, fps=fps, width=plan.width, height=plan.height, total_frames=total, beats=beats,
                                    drops=drops, cuts=cuts, mode=mode, stars=stars, outro_from=outro_from, style=style)  # type: ignore[arg-type]
            probe += cards
    mids = [(t.from_frame + t.from_frame + t.duration_frames) // 2 for t in probe]
    views = plan_views(plan, mids, cache / "captiondesign")
    for ws, mode in groups:
        if ws:
            cards, ns = design_cards(ws, fps=fps, width=plan.width, height=plan.height, total_frames=total, beats=beats,
                                     drops=drops, cuts=cuts, views=views, mode=mode, stars=stars, outro_from=outro_from, style=style)  # type: ignore[arg-type]
            texts += cards
            notes += ns
    kept = [t for k, t in enumerate(plan.texts) if k not in used]
    # a lyric card never sits on a kept title / name card
    kept_spans = [(t.from_frame, t.from_frame + t.duration_frames) for t in kept]
    texts = [t for t in texts if not any(a < t.from_frame + t.duration_frames and t.from_frame < b for a, b in kept_spans)]
    final = sorted(kept + texts, key=lambda t: t.from_frame)
    meta = plan.meta.model_copy(update={"notes": [*plan.meta.notes, f"captions: {style} ({len(notes)} cards)"]})
    out = plan.model_copy(update={"texts": final, "meta": meta})
    st = load_caption_style(style)
    if st.behind.get("enabled"):  # giant words behind the subject where it covers part of them (behind.py)
        from .behind import apply_behind

        try:
            out, bnotes = apply_behind(out, style=st, cache_dir=cache)
            notes += bnotes
        except Exception as exc:  # noqa: BLE001 - never at the cost of the captions
            log.warning("words behind the subject failed (%s); giant words stay in front", exc)
            notes.append(f"behind: failed ({exc}); giant words stay in front")
    return out, notes


# ------------------------------------------------------------------------------------------------- legibility

LEGIBLE_SAMPLES = 4  # frames looked at under each text
LEGIBLE_PCT = 25  # the worse quarter of the patch decides: a word over a bright cheek is lost even if the rest is dark
MIN_TEXT_SHARE = 0.05  # no text over the picture is set smaller than this share of the frame's short side (54 px)
LEGIBLE_SKIP = {"impact", "typewriter"}  # presets that carry their own plate or treatment
LEGIBLE_GAP = 15  # frames: copies of one text this close are one run (one decision for all of them)


def _text_box(t: TextOverlay, width: int, height: int) -> list[float]:
    """Roughly where a text sits, as an output-frame box (x0, y0, x1, y1 fractions)."""
    short = min(width, height)
    if t.preset == "caption":  # <= 3 words at a time, centred on its y
        px = t.size if t.size > 0 else 0.075 * short
        shown = " ".join(t.text.split()[:3])
    else:
        px = t.size if t.size > 0 else 0.08 * short
        shown = t.text
    if t.fill > 0:
        h = t.fill
    elif t.size <= 0 and t.width > 0:  # a word fitted to its width: its height follows from its length
        h = min(0.4, t.width * width / max(1, len(shown)) / 0.5 / height)
    else:
        rows = max(1, len(t.lines))
        h = rows * 1.2 * px / height
    w = t.width if t.width > 0 else min(0.94, 0.56 * px * len(shown) / max(1, len(t.lines)) / width)
    cx = t.x if t.x > 0 else 0.5
    cy = t.y if t.y > 0 else (0.62 if t.preset == "caption" else 0.5)
    return [max(0.0, cx - w / 2), max(0.0, cy - h / 2), min(1.0, cx + w / 2), min(1.0, cy + h / 2)]


def _cells(view: View, box: Sequence[float]) -> list[np.ndarray]:
    if not view.mean_rgb:
        return []
    g = np.asarray(view.mean_rgb, dtype=float)
    rows, cols = g.shape[0], g.shape[1]
    r0, r1 = int(np.clip(box[1] * rows, 0, rows - 1)), int(np.clip(np.ceil(box[3] * rows), 1, rows))
    c0, c1 = int(np.clip(box[0] * cols, 0, cols - 1)), int(np.clip(np.ceil(box[2] * cols), 1, cols))
    return list(g[r0:max(r1, r0 + 1), c0:max(c1, c0 + 1)].reshape(-1, 3))


def _worst_contrast(colour: str, cells: Sequence[np.ndarray]) -> float:
    rgb = hex_rgb(colour)
    return float(np.percentile([contrast(rgb, c) for c in cells], LEGIBLE_PCT))


def legible_captions(plan: EditPlan, *, views: dict[int, View] | None = None, cache_dir: Path | None = None,
                     rules: ColourRules | None = None) -> tuple[EditPlan, list[str]]:
    """Every text over the picture (captions, franz cards, titles, labels) made easy to read (user rule
    caption-colour-legible, 2026-11-30: white / yellow captions over pale skin, small white lines over a bright
    track, a difference-blended giant word gone grey; "emphasis on caption visibility, colour, placement, sizing").
    In order, each text:
      - smaller than MIN_TEXT_SHARE of the short side grows to it;
      - measured on LEGIBLE_SAMPLES frames under its box; when its colour (or emphasis colour) reads under
        `min_contrast` on the worse quarter of the patch:
          a blended word (difference / overlay ...) turns solid, if that reads;
          a franz card flips to the base colour that reads there (black on light, white on dark);
          anything else keeps its colours inside a heavy black outline.
    Texts on their own plate (`box`) and preset treatments in LEGIBLE_SKIP are left alone."""
    rules = rules or load_caption_style("franz").colour
    need = rules.min_contrast
    min_px = round(MIN_TEXT_SHARE * min(plan.width, plan.height))
    texts = list(plan.texts)
    notes: list[str] = []
    todo = sorted((k for k, t in enumerate(texts)
                   if t.duration_frames > 0 and not t.box and t.preset not in LEGIBLE_SKIP and t.text.strip()),
                  key=lambda k: texts[k].from_frame)
    # one decision per run of the same text (a line repeated over each shot, the pieces of a strobed word), so a
    # line never changes look from one shot to the next
    def run_key(u: TextOverlay) -> tuple:
        return u.text, u.preset, u.color, u.x, u.y, u.size, u.blend, u.fill

    groups: list[list[int]] = []
    for k in todo:
        t = texts[k]
        g = next((g for g in reversed(groups) if run_key(texts[g[-1]]) == run_key(t)
                  and t.from_frame - (texts[g[-1]].from_frame + texts[g[-1]].duration_frames) <= LEGIBLE_GAP), None)
        if g is None:
            groups.append([k])
        else:
            g.append(k)
    if not groups:
        return plan, []

    def frames_of(t: TextOverlay) -> list[int]:
        n = t.duration_frames
        return sorted({t.from_frame + int(n * (i + 0.5) / LEGIBLE_SAMPLES) for i in range(LEGIBLE_SAMPLES)})

    if views is None:
        from .config import get_settings

        cache = Path(cache_dir) if cache_dir else get_settings().work_dir / "cache"
        views = plan_views(plan, [f for k in todo for f in frames_of(texts[k])], cache / "captiondesign")
    for g in groups:
        t = texts[g[0]]
        label = f"text {t.from_frame / plan.fps:.2f}s '{t.text[:28]}'" + (f" (x{len(g)})" if len(g) > 1 else "")
        upd: dict = {}
        if 0 < t.size < min_px:
            upd["size"] = float(min_px)
            notes.append(f"{label}: size {t.size:.0f} px raised to {min_px} px (caption-colour-legible)")
        t = t.model_copy(update=upd)
        box = _text_box(t, plan.width, plan.height)
        per = [cs for cs in ([c for f in frames_of(texts[k]) if f in views for c in _cells(views[f], box)] for k in g)
               if cs]  # each copy's own patch: the run is fixed when any one shot fails

        def worst(col: str) -> float:
            return min(_worst_contrast(col, cs) for cs in per)

        cells = bool(per)
        colour = t.color or "#ffffff"
        emph = bool(t.emph_color) and any(w.emph for k in g for w in (texts[k].words or []))
        c_text = worst(colour) if cells else need
        c_emph = worst(t.emph_color) if cells and emph else need
        if cells and (c_text < need or c_emph < need or t.blend):
            if t.blend and c_text >= need and c_emph >= need:  # a blended word reads only where the picture differs
                upd["blend"] = ""
                notes.append(f"{label}: {t.blend} blend dropped, solid {colour} reads at contrast {c_text:.1f} "
                             f"(caption-colour-legible)")
            else:
                if t.blend:
                    upd["blend"] = ""
                base = next((b for b in (rules.base_on_light, rules.base_on_dark)
                             if t.preset == "franz" and b != colour and worst(b) >= need), None)
                if base:
                    upd["color"] = base
                    notes.append(f"{label}: {colour} reads at contrast {c_text:.1f} on this shot; {base} instead "
                                 f"(caption-colour-legible)")
                else:
                    # a dark fill inside a black outline is still dark on a mid-tone picture: it gets a halo, a dark
                    # cloud behind the word (contrast vs black < 9 = relative luminance under ~0.4: red, navy)
                    dark = contrast(hex_rgb(colour), (0.0, 0.0, 0.0)) < 9.0
                    upd["shadow"] = "halo" if dark else "outline"
                    notes.append(f"{label}: {colour}{' / ' + t.emph_color if emph else ''} reads at contrast "
                                 f"{min(c_text, c_emph):.1f} on this shot; black {'halo' if dark else 'outline'} added "
                                 f"(caption-colour-legible)")
        if upd:
            for k in g:
                texts[k] = texts[k].model_copy(update=upd)
    if not notes:
        return plan, []
    meta = plan.meta.model_copy(update={"notes": [*plan.meta.notes, *notes]})
    return plan.model_copy(update={"texts": texts, "meta": meta}), notes


def make_legible(plan: EditPlan, cache_dir: Path | None = None) -> EditPlan:
    """legible_captions for a job, never at the cost of a render: on any failure the plan stays as it was."""
    try:
        return legible_captions(plan, cache_dir=cache_dir)[0]
    except Exception as exc:  # noqa: BLE001
        log.warning("caption legibility check failed (%s); captions kept as planned", exc)
        return plan


# ------------------------------------------------------------------------------------------------- board


def _card_groups(texts: Sequence[TextOverlay], fps: float) -> list[list[TextOverlay]]:
    """franz overlays grouped into cards (a strobed giant word is several overlays of one text)."""
    groups: list[list[TextOverlay]] = []
    for t in sorted((t for t in texts if t.preset == "franz"), key=lambda t: t.from_frame):
        last = groups[-1][-1] if groups else None
        if last is not None and t.text == last.text and t.from_frame - (last.from_frame + last.duration_frames) <= fps:
            groups[-1].append(t)
        else:
            groups.append([t])
    return groups


def caption_board(plan: EditPlan, out: Path, *, pad: int = 8, max_cards: int = 24, scale: float = 0.5,
                  style: str = "franz") -> tuple[Path, Path]:
    """A test render of the designed captions, not of the edit: each card plays its own timing (reveal, strobe)
    in Remotion over a frozen frame of its shot (the edit's crop and grade), back to back with `pad` frames
    around it. Seconds of video instead of the whole edit, so faces, colours, sizes and placement can be judged
    as rendered. Writes `out` (mp4) and `out`.jpg (one still per card, once all its words are on)."""
    import cv2

    from .config import get_settings
    from .edl import AudioTrack, Clip, ClipSource
    from .media import require_binary
    from .render import render_plan

    fps = plan.fps
    groups = _card_groups(plan.texts, fps)[:max_cards]
    if not groups:
        raise ValueError("no franz captions in this plan")
    job = get_settings().work_dir / "captionboard" / f"{Path(out).stem}"
    pub = job / "public"
    (pub / "clips").mkdir(parents=True, exist_ok=True)
    clips = [c.model_dump() for c in plan.clips]
    ff = require_binary("ffmpeg")
    texts: list[TextOverlay] = []
    slots: list[tuple[int, int]] = []  # (slot start, still frame)
    lst = []
    at = 0
    for k, g in enumerate(groups):
        s0, e0 = g[0].from_frame, g[-1].from_frame + g[-1].duration_frames
        n = e0 - s0 + 2 * pad
        shift = at + pad - s0
        texts += [t.model_copy(update={"from_frame": t.from_frame + shift,
                                       "words": [w.model_copy(update={"frame": w.frame + shift}) for w in t.words]})
                  for t in g]
        last_word = max((w.frame for w in g[0].words), default=s0)
        still = min(last_word + 2, g[0].from_frame + g[0].duration_frames - 1) + shift
        slots.append((at, still))
        mid = (s0 + min(e0, g[0].from_frame + g[0].duration_frames)) // 2
        img = np.zeros((plan.height, plan.width, 3), np.uint8)
        clip = next((c for c in clips if c["from_frame"] <= mid < c["from_frame"] + c["duration_frames"]), None)
        if clip and (clip.get("source") or {}).get("path"):
            src = clip["source"]
            src_t = float(src["start"]) + (mid - clip["from_frame"]) / fps * float(clip.get("speed", 1.0) or 1.0)
            raw = grab_frame(src["path"], src_t, width=3840)
            if raw is not None:
                img = _out_crop(raw, clip, src_t, plan.width, plan.height, to=(plan.width, plan.height))
        bg = job / f"bg_{k:02d}.png"
        cv2.imwrite(str(bg), img)
        lst.append(f"file '{bg}'\nduration {n / fps:.6f}")
        at += n
    total = at
    lst.append(f"file '{job / f'bg_{len(groups) - 1:02d}.png'}'")
    (job / "bg.txt").write_text("\n".join(lst) + "\n")
    video = pub / "clips" / "board.mp4"
    subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(job / "bg.txt"),
                    "-vf", f"fps={fps},format=yuv420p", "-frames:v", str(total), "-c:v", "libx264", "-crf", "20",
                    "-g", str(int(fps)), str(video)], check=True)  # frozen frames: a few MB, cheap to send to the mini
    subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                    "-t", f"{total / fps:.3f}", str(pub / "audio.wav")], check=True)
    if any(t.matte for t in texts):  # words behind the subject: masks from the board's own frozen frames
        from .behind import board_masks, rules_of

        texts = board_masks(texts, video, pub, fps, plan.width, plan.height, rules_of(style),
                            get_settings().work_dir / "cache")
    board = plan.model_copy(update={
        "duration_frames": total, "texts": texts, "impacts": [], "tracks": [], "fx": [], "beat_frames": [],
        "audio": AudioTrack(src="audio.wav", source_path="", start=0.0, end=total / fps, volume=0.0),
        "clips": [Clip(id="board", src="clips/board.mp4", from_frame=0, duration_frames=total,
                       source=ClipSource(path=str(video), start=0.0, duration=total / fps, segment_id="board"))],
    })
    out = Path(out)
    render_plan(board, job, out, scale=scale)
    return out, _board_stills(out, [f for _, f in slots], plan.width, plan.height, scale)


def _board_stills(out: Path, frames: Sequence[int], width: int, height: int, scale: float) -> Path:
    """One still per card from a board render, tiled into `out`.jpg."""
    import cv2

    from .media import require_binary

    ff = require_binary("ffmpeg")
    slots = [(0, f) for f in frames]
    # one still per card
    sw, sh = int(width * scale) // 2 * 2, int(height * scale) // 2 * 2
    sel = "+".join(f"eq(n\\,{f})" for _, f in slots)  # the comma escaped for the filtergraph
    raw = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", str(out), "-vf",
                          f"select={sel},scale={sw}:{sh},format=bgr24", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8)[: (len(raw) // (sw * sh * 3)) * sw * sh * 3].reshape(-1, sh, sw, 3)
    per = 6 if height > width else 4
    tiles = list(frames) + [np.zeros((sh, sw, 3), np.uint8)] * ((-len(frames)) % per)
    sheet = np.vstack([np.hstack(tiles[i:i + per]) for i in range(0, len(tiles), per)])
    jpg = out.with_suffix(".jpg")
    cv2.imwrite(str(jpg), sheet, [cv2.IMWRITE_JPEG_QUALITY, 84])
    return jpg


# ------------------------------------------------------------------------------------------------- CLI


def _sheet(plan: EditPlan, texts: list[TextOverlay], out: Path, cache: Path) -> None:
    """A contact sheet: each card's middle frame (the edit's 9:16 window) with its box and its spec printed
    under it, so placement and colour can be checked without a render."""
    import cv2

    tiles = []
    views_needed = [(t.from_frame + t.from_frame + t.duration_frames) // 2 for t in texts]
    clips = [c.model_dump() for c in plan.clips]
    for t, mid in zip(texts, views_needed):
        clip = next((c for c in clips if c["from_frame"] <= mid < c["from_frame"] + c["duration_frames"]), None)
        vw, vh = view_size(plan.width, plan.height)
        img = np.zeros((vh, vw, 3), np.uint8)
        if clip and (clip.get("source") or {}).get("path"):
            src = clip["source"]
            src_t = float(src["start"]) + (mid - clip["from_frame"]) / plan.fps * float(clip.get("speed", 1.0) or 1.0)
            raw = grab_frame(src["path"], src_t)
            if raw is not None:
                img = _out_crop(raw, clip, src_t, plan.width, plan.height)
        img = cv2.resize(img, (vw * 2, vh * 2))
        col = tuple(int(c * 255) for c in hex_rgb(t.color or "#ffffff"))[::-1]
        y = (t.y or 0.5) * img.shape[0]
        x = (t.x or 0.5) * img.shape[1]
        if t.fill:
            h = t.fill * img.shape[0]
            cv2.rectangle(img, (int(img.shape[1] * 0.03), int(y - h / 2)), (int(img.shape[1] * 0.97), int(y + h / 2)), col, 2)
        else:
            s = t.size / plan.width * img.shape[1]
            cv2.putText(img, t.text[:22], (int(max(4, x - len(t.text[:22]) * s * 0.28)), int(y + s * 0.35)),
                        cv2.FONT_HERSHEY_DUPLEX, max(0.3, s / 30), col, 1, cv2.LINE_AA)
        band = np.full((70, img.shape[1], 3), 20, np.uint8)
        lines = [f"{t.from_frame}-{t.from_frame + t.duration_frames} {t.font_family} {t.weight}",
                 f"{t.color} {t.blend or ''} fill {t.fill:.2f}" if t.fill else f"{t.color} size {t.size:.0f}px",
                 t.text[:30]]
        for i, ln in enumerate(lines):
            cv2.putText(band, ln, (6, 20 + i * 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (230, 230, 230), 1, cv2.LINE_AA)
        tiles.append(np.vstack([img, band]))
    if not tiles:
        return
    per = 8
    rows = []
    for i in range(0, len(tiles), per):
        row = tiles[i:i + per]
        row += [np.zeros_like(tiles[0])] * (per - len(row))
        rows.append(np.hstack(row))
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 82])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.captiondesign", description=__doc__.split("\n")[0])
    ap.add_argument("plan", help="a plan.json (work/jobs/<job>/plan.json)")
    ap.add_argument("--style", default="franz")
    ap.add_argument("--lyrics", action="store_true", help="also caption the song's words (cached Whisper transcript)")
    ap.add_argument("--no-speech", action="store_true", help="leave the spoken captions as they are")
    ap.add_argument("--out", help="write the restyled plan here (default: print notes only)")
    ap.add_argument("--sheet", help="write a quick contact sheet of the cards (jpg, boxes drawn, no fonts)")
    ap.add_argument("--board", help="render the cards in Remotion over frozen frames of their shots (mp4 + .jpg "
                                    "stills; a few seconds of video, not the edit)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    from .config import get_settings

    plan = EditPlan.model_validate_json(Path(args.plan).read_text())
    new, notes = apply_to_plan(plan, style=args.style, lyrics=args.lyrics, speech=not args.no_speech)
    for n in notes:
        print(n)
    if args.out:
        Path(args.out).write_text(new.model_dump_json(indent=1))
        print(f"wrote {args.out}")
    if args.sheet:
        franz = [t for t in new.texts if t.preset == "franz"]
        _sheet(new, franz, Path(args.sheet), get_settings().work_dir / "cache")
        print(f"wrote {args.sheet}")
    if args.board:
        video, stills = caption_board(new, Path(args.board), style=args.style)
        print(f"wrote {video}\nwrote {stills}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

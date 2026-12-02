"""Reference edits -> reusable style presets.

A reference is a finished short-form edit (with its music) whose *aesthetic* we want to learn: how fast it
cuts and how that changes over the song, how tightly cuts sit on the beat, how often it flashes / shakes /
slows down, its grade, letterboxing, vignette, and where text sits. These are measured deterministically
(statistics only: no frames, shots or audio from the reference are ever reused) and turned into a preset with
the same schema as `styles/*.json`, so the planner uses it like any built-in style. With Gemini available,
a few keyframes plus the measurements produce semantic notes (narrative, typography, composition) and
plain-language creative instructions for the storyboard director.

Several references are aggregated (medians), so a preset describes a style rather than one video.
Presets are written to EDIT_ENGINE_PRESETS_DIR (default work/presets, git-ignored: derived from the user's
own reference files).
"""

from __future__ import annotations

import json
import logging
import math
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field

from .audio import analyze_audio
from .media import ffmpeg, probe_video, require_binary
from .scenes import detect_shots
from .styles import Grade, SectionPacing, Style, TextStyle, load_style
from .visual import text_boxes

log = logging.getLogger(__name__)

# Neutral footage, measured on the raw CC corpus (16 clips x 10 frames, docs/VALIDATION.md): a reference's
# grade is expressed relative to these, so "contrast 1.3" means 30% more luma spread than typical footage.
BASE_LUMA = 0.40
BASE_LUMA_STD = 0.19
BASE_SAT = 0.09  # colourfulness(): Lab chroma spread around the mean colour, /100
TRACE_W = 160
SHIFT_CONFIDENCE = 0.2  # phase-correlation peak response below this = no reliable global motion
SHAKE_SHIFT = 0.015
BEAT_TOL = 0.05  # s: a cut within 50 ms of a beat counts as on the beat (1.5 frames at 30 fps)
LENGTHS = (0.5, 1.0, 2.0, 4.0, 8.0)


@dataclass
class ReferenceMetrics:
    path: str
    duration: float
    width: int
    height: int
    cuts: list[float] = field(default_factory=list)
    cuts_per_second: float = 0.0
    median_shot_s: float = 0.0
    p10_shot_s: float = 0.0
    p90_shot_s: float = 0.0
    tempo: float = 0.0
    beats_per_cut: float = 0.0  # median shot length in beats
    on_beat: float = 0.0  # share of cuts within BEAT_TOL of a beat
    on_downbeat: float = 0.0
    on_offbeat: float = 0.0  # share on the 8th note between beats
    section_beats_per_cut: dict[str, float] = field(default_factory=dict)
    drop_hold_beats: float | None = None  # length of the first shot after the first drop, if notably long
    flash_times: list[float] = field(default_factory=list)
    flash_rate: float = 0.0  # per second
    flash_on_beat: float = 0.0
    shake_times: list[float] = field(default_factory=list)
    shake_rate: float = 0.0
    slowmo_share: float = 0.0  # share of frames inside shots that repeat/blend (slow-motion signature)
    luma: float = 0.0
    luma_std: float = 0.0
    saturation: float = 0.0
    lab_a: float = 0.0
    lab_b: float = 0.0
    vignette: float = 0.0
    letterbox: float = 0.0
    text_share: float = 0.0
    text_band: str = ""  # top | middle | bottom | ""
    title_at_start: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _luma_trace(path: Path, fps: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per frame (native rate): mean luma, mean abs frame difference, and the global shift (dx, dy as
    fractions of the width) with its phase-correlation confidence; shift is 0 where confidence is low."""
    info = probe_video(path)
    w = TRACE_W
    h = max(2, int(round(w * info.height / info.width / 2)) * 2)
    proc = subprocess.Popen(
        [require_binary("ffmpeg"), "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}:flags=area,format=gray",
         "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    luma, diff, shift = [], [], []
    prev = None
    win = cv2.createHanningWindow((w, h), cv2.CV_32F)
    assert proc.stdout is not None
    while True:
        buf = proc.stdout.read(w * h)
        if len(buf) < w * h:
            break
        g = np.frombuffer(buf, np.uint8).reshape(h, w).astype(np.float32) / 255.0
        luma.append(float(g.mean()))
        if prev is None:
            diff.append(0.0)
            shift.append((0.0, 0.0))
        else:
            diff.append(float(np.abs(g - prev).mean()))
            (dx, dy), resp = cv2.phaseCorrelate(prev, g, win)
            shift.append((dx / w, dy / w) if resp > SHIFT_CONFIDENCE else (0.0, 0.0))
        prev = g
    proc.wait()
    return np.array(luma), np.array(diff), np.array(shift).reshape(-1, 2)


def _flashes(luma: np.ndarray, fps: float) -> list[float]:
    """Flash frames: luma jumps well above BOTH what came before and what comes 3+ frames later (a flash
    lasts at most 3 frames; a bright shot stays bright)."""
    out: list[float] = []
    n = len(luma)
    k = 1
    while k < n - 1:
        before = luma[max(0, k - 4) : k]
        after = luma[k + 3 : k + 7]
        if len(after) and luma[k] > 0.5 and luma[k] - max(float(np.median(before)), float(np.median(after))) > 0.2:
            out.append(round(k / fps, 3))
            k += 4
            continue
        k += 1
    return out


def _shakes(shift: np.ndarray, cut_frames: set[int], fps: float) -> list[float]:
    """Camera-shake bursts: confident global shifts of > 1.5% of the width that reverse direction within a
    few frames (a pan or a zoom keeps its direction), away from cuts (phase correlation is meaningless
    across a cut). Returns burst start times."""
    mag = np.hypot(shift[:, 0], shift[:, 1])
    big = [k for k in range(1, len(shift)) if mag[k] > SHAKE_SHIFT and not any(abs(k - c) <= 1 for c in cut_frames)]
    reversals = [k for i, k in enumerate(big) for j in big[i + 1 : i + 4]
                 if j - k <= 3 and float(np.dot(shift[k], shift[j])) < 0]
    events: list[float] = []
    last = -999
    for k in sorted(set(reversals)):
        if k - last > int(0.5 * fps):
            events.append(round(k / fps, 3))
        last = k
    return events


def _slowmo_share(diff: np.ndarray, cut_frames: set[int]) -> float:
    """Share of the edit's frames that are frame-repeat slow motion: a near-zero difference sandwiched
    between real motion (a static shot has near-zero differences everywhere and does not count). Blended
    or optical-flow slow motion leaves no repeats and is not detected."""
    n = len(diff)
    reps = 0
    for k in range(1, n - 1):
        if any(abs(k - c) <= 1 for c in cut_frames):
            continue
        nb = min(diff[k - 1], diff[k + 1])
        if nb > 0.004 and diff[k] < 0.2 * nb:
            reps += 1
    # each repeated frame implies one original beside it: 2x slow motion = half the frames repeated
    return round(min(1.0, 2.0 * reps / max(1, n)), 3)


def colourfulness(lab: np.ndarray) -> float:
    """Mean Lab chroma around the frame's own mean colour (/100). A global colour cast moves the mean, not the
    spread, so cast (tint) and saturation are measured independently, unlike HSV saturation."""
    a = lab[..., 1] - float(lab[..., 1].mean())
    b = lab[..., 2] - float(lab[..., 2].mean())
    return float(np.sqrt(a * a + b * b).mean() / 100.0)


def _color(path: Path, duration: float) -> dict:
    cap = cv2.VideoCapture(str(path))
    stats = {"L": [], "std": [], "sat": [], "a": [], "b": [], "vig": [], "dark_rows_top": [], "dark_rows_bot": [],
             "text": [], "text_y": []}
    n = max(8, min(60, int(duration * 2)))
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_MSEC, (0.02 + 0.96 * k / max(1, n - 1)) * duration * 1000)
        ok, f = cap.read()
        if not ok:
            continue
        f = cv2.resize(f, (320, max(2, int(320 * f.shape[0] / f.shape[1]))), interpolation=cv2.INTER_AREA)
        h, w = f.shape[:2]
        rowmax = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).max(axis=1)
        top = int(np.argmax(rowmax > 24)) if (rowmax > 24).any() else 0
        bot = int(np.argmax(rowmax[::-1] > 24)) if (rowmax > 24).any() else 0
        stats["dark_rows_top"].append(top / h)
        stats["dark_rows_bot"].append(bot / h)
        inner = f[top : h - bot] if h - bot - top > h // 3 else f
        ff = inner.astype(np.float32) / 255.0
        lab = cv2.cvtColor(ff, cv2.COLOR_BGR2Lab)
        L = lab[..., 0] / 100.0
        stats["L"].append(float(L.mean()))
        stats["std"].append(float(L.std()))
        stats["sat"].append(colourfulness(lab))
        stats["a"].append(float(lab[..., 1].mean()))
        stats["b"].append(float(lab[..., 2].mean()))
        ih, iw = L.shape
        cy, cx = ih // 2, iw // 2
        center = float(L[cy - ih // 6 : cy + ih // 6, cx - iw // 6 : cx + iw // 6].mean())
        corners = float(np.mean([L[: ih // 8, : iw // 8].mean(), L[: ih // 8, -iw // 8 :].mean(),
                                 L[-ih // 8 :, : iw // 8].mean(), L[-ih // 8 :, -iw // 8 :].mean()]))
        if center > 0.08:
            stats["vig"].append(max(0.0, 1.0 - corners / center))
        g2 = cv2.cvtColor(cv2.resize(f, (640, 2 * h)), cv2.COLOR_BGR2GRAY)
        boxes = text_boxes(g2)
        stats["text"].append(bool(boxes))
        stats["text_y"] += [(b[1] + b[3]) / 2 for b in boxes]
    cap.release()
    med = {k: float(np.median(v)) if v else 0.0 for k, v in stats.items() if k not in ("text", "text_y")}
    lb = min(med["dark_rows_top"], med["dark_rows_bot"])
    ty = float(np.median(stats["text_y"])) if stats["text_y"] else None
    first = stats["text"][: max(1, int(len(stats["text"]) * 2.0 / max(duration, 1e-6)) + 1)]
    return {
        "luma": med["L"], "luma_std": med["std"], "saturation": med["sat"], "lab_a": med["a"], "lab_b": med["b"],
        "vignette": med["vig"], "letterbox": lb if lb > 0.03 else 0.0,
        "text_share": float(np.mean(stats["text"])) if stats["text"] else 0.0,
        "text_band": "" if ty is None else "top" if ty < 0.33 else "middle" if ty < 0.66 else "bottom",
        "title_at_start": bool(any(first)),
    }


def analyze_reference(path: Path) -> ReferenceMetrics:
    path = Path(path)
    info = probe_video(path)
    fps = info.fps or 30.0
    m = ReferenceMetrics(path=str(path), duration=info.duration, width=info.width, height=info.height)
    shots = detect_shots(path)
    m.cuts = [round(s.start, 3) for s in shots[1:]]
    lengths = np.array([s.end - s.start for s in shots]) if shots else np.array([info.duration])
    m.cuts_per_second = round(len(m.cuts) / max(info.duration, 1e-6), 3)
    m.median_shot_s = round(float(np.median(lengths)), 3)
    m.p10_shot_s, m.p90_shot_s = (round(float(np.percentile(lengths, q)), 3) for q in (10, 90))

    luma, diff, shift = _luma_trace(path, fps)
    m.flash_times = _flashes(luma, fps)
    m.flash_rate = round(len(m.flash_times) / max(info.duration, 1e-6), 3)
    cut_frames = {int(round(c * fps)) for c in m.cuts}
    m.shake_times = _shakes(shift, cut_frames, fps)
    m.shake_rate = round(len(m.shake_times) / max(info.duration, 1e-6), 3)
    m.slowmo_share = _slowmo_share(diff, cut_frames)

    for k, v in _color(path, info.duration).items():
        setattr(m, k, v)

    if info.has_audio:
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "ref.wav"
            try:
                ffmpeg(["-i", str(path), "-vn", "-ac", "1", "-ar", "22050", str(wav)])
                _music_metrics(m, analyze_audio(wav))
            except Exception as exc:  # silent / unreadable audio: rhythm metrics stay 0
                log.warning("reference audio analysis failed for %s: %s", path.name, exc)
    return m


def _music_metrics(m: ReferenceMetrics, a) -> None:
    m.tempo = round(a.tempo, 2)
    spb = 60.0 / max(a.tempo, 1e-6)
    m.beats_per_cut = round(m.median_shot_s / spb, 2)
    beats = np.array(a.beats)
    downs = np.array(a.downbeats) if a.downbeats else np.array([])
    if len(m.cuts) and len(beats):

        def near(arr: np.ndarray, t: float) -> float:
            return float(np.min(np.abs(arr - t))) if len(arr) else 9.0

        m.on_beat = round(float(np.mean([near(beats, c) <= BEAT_TOL for c in m.cuts])), 3)
        m.on_downbeat = round(float(np.mean([near(downs, c) <= BEAT_TOL for c in m.cuts])), 3) if len(downs) else 0.0
        halves = (beats[:-1] + beats[1:]) / 2
        m.on_offbeat = round(float(np.mean([near(halves, c) <= BEAT_TOL for c in m.cuts])), 3)
    if m.flash_times and len(beats):
        m.flash_on_beat = round(float(np.mean([np.min(np.abs(beats - t)) <= BEAT_TOL + 0.02 for t in m.flash_times])), 3)
    music = a.music
    bounds = [0.0, *m.cuts, m.duration]
    for sec in music.sections:
        inside = [c for c in m.cuts if sec.start <= c < sec.end]
        n_beats = (sec.end - sec.start) / spb
        if n_beats >= 4:
            m.section_beats_per_cut[sec.label] = round(n_beats / max(1, len(inside)), 2)
    if music.drops:
        d = music.drops[0]
        after = [(a_, b_) for a_, b_ in zip(bounds[:-1], bounds[1:], strict=True) if a_ >= d - BEAT_TOL]
        if after and (after[0][1] - after[0][0]) >= 1.8 * max(m.median_shot_s, 1e-3):
            m.drop_hold_beats = round((after[0][1] - after[0][0]) / spb, 1)


# -- aggregation and preset ---------------------------------------------------------------------------


def aggregate(metrics: list[ReferenceMetrics]) -> dict:
    """Median of every numeric metric across references; section pacing per label; flags by majority."""
    if not metrics:
        raise ValueError("no references")
    out: dict = {"references": [Path(m.path).name for m in metrics]}
    num = [k for k, v in metrics[0].to_dict().items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    for k in num:
        vals = [getattr(m, k) for m in metrics if getattr(m, k) is not None]
        out[k] = round(float(np.median(vals)), 3) if vals else 0.0
    labels = sorted({lab for m in metrics for lab in m.section_beats_per_cut})
    out["section_beats_per_cut"] = {lab: round(float(np.median([m.section_beats_per_cut[lab] for m in metrics
                                                                 if lab in m.section_beats_per_cut])), 2)
                                    for lab in labels}
    boxed = [m.letterbox for m in metrics if m.letterbox > 0]  # a look, not a quantity: majority decides
    out["letterbox"] = round(float(np.median(boxed)), 3) if len(boxed) * 2 > len(metrics) else 0.0
    holds = [m.drop_hold_beats for m in metrics if m.drop_hold_beats]
    out["drop_hold_beats"] = round(float(np.median(holds)), 1) if len(holds) * 2 >= len(metrics) else None
    out["title_at_start"] = sum(m.title_at_start for m in metrics) * 2 > len(metrics)
    bands = [m.text_band for m in metrics if m.text_band]
    out["text_band"] = max(set(bands), key=bands.count) if bands else ""
    return out


def _snap(beats: float) -> float:
    return min(LENGTHS, key=lambda x: abs(math.log2(max(beats, 0.25)) - math.log2(x)))


def _tint(lab_a: float, lab_b: float) -> tuple[str, float]:
    chroma = math.hypot(lab_a, lab_b)
    if chroma < 2.5:
        return "#000000", 0.0
    lab = np.array([[[55.0, lab_a / chroma * 40.0, lab_b / chroma * 40.0]]], dtype=np.float32)
    b, g, r = (np.clip(cv2.cvtColor(lab, cv2.COLOR_Lab2BGR)[0, 0], 0, 1) * 255).astype(int)
    return f"#{r:02x}{g:02x}{b:02x}", round(min(0.4, chroma / 40.0), 3)


class ReferenceInsight(BaseModel):
    aesthetic: str = Field(description="2-3 sentences: the overall look and feel")
    narrative: str = Field(description="How the edit is structured as a story / arc")
    typography: str = Field(description="Text style: font family feel, weight, case, size, placement, animation")
    composition: str = Field(description="Framing habits: subject placement, shot sizes, symmetry")
    effects: list[str] = Field(default_factory=list, description="Effects actually used (flashes, zooms, shakes...)")
    grade: str = Field(description="Colour grade in words")
    uppercase_text: bool = True
    font_family: str = Field(default="", description="A CSS font-family stack that matches the text style")
    instructions: list[str] = Field(default_factory=list, description="Imperative creative instructions for an "
                                    "editor imitating the style (not the content)")


INSIGHT_PROMPT = """These frames come from {n} reference short-form edit(s) the user wants to learn a STYLE from
(not to copy). Measured statistics (deterministic, trust these numbers over impressions):
{metrics}
Describe the style so another editor could produce new, different edits in the same aesthetic with other
footage. Focus on transferable choices: pacing feel, narrative arc, typography, composition, grade, effects.
Give 4-8 short imperative instructions (e.g. "open on a slow push-in on a single figure"). Do not describe
the specific people, places or content of these videos, and output no timestamps."""


def _keyframes(paths: list[Path], per_ref: int = 6) -> list:
    from .ai.gemini import Image

    imgs = []
    for p in paths:
        cap = cv2.VideoCapture(str(p))
        dur = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or 30)
        frames = []
        for k in range(per_ref):
            cap.set(cv2.CAP_PROP_POS_MSEC, (0.05 + 0.9 * k / max(1, per_ref - 1)) * dur * 1000)
            ok, f = cap.read()
            if ok:
                frames.append(cv2.resize(f, (max(2, int(f.shape[1] * 360 / f.shape[0])), 360), interpolation=cv2.INTER_AREA))
        cap.release()
        if frames:
            ok, buf = cv2.imencode(".jpg", np.hstack(frames), [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                imgs.append(Image(buf.tobytes(), label=f"reference {p.name}:"))
    return imgs


def reference_insight(client, paths: list[Path], agg: dict) -> ReferenceInsight | None:
    from .ai.gemini import GeminiUnavailable

    if client is None or not client.available:
        return None
    keep = {k: v for k, v in agg.items() if k not in ("references",)}
    try:
        return client.generate("director", INSIGHT_PROMPT.format(n=len(paths), metrics=json.dumps(keep, indent=0)),
                               ReferenceInsight, images=_keyframes(paths), temperature=0.3, rules=False)
    except GeminiUnavailable as exc:
        log.warning("reference insight unavailable (%s); preset uses measurements only", exc)
        return None


def preset_from_aggregate(name: str, agg: dict, base: str = "corporate_dystopia",
                          insight: ReferenceInsight | None = None) -> Style:
    """Translate measurements into a Style. Unmeasured choices keep the base style's values."""
    st = load_style(base).model_copy(deep=True)
    st.name = name
    bpc = _snap(agg.get("beats_per_cut") or 2.0)
    sec = agg.get("section_beats_per_cut", {})
    downbeat_feel = agg.get("on_downbeat", 0) >= 0.5 and bpc >= 2
    pacing: dict[str, SectionPacing] = {}
    for label in ("intro", "groove", "build", "drop", "breakdown", "outro"):
        measured = sec.get(label)
        if label in ("intro", "breakdown", "outro"):
            b = _snap(measured) if measured else max(2.0, _snap(bpc * 2))
            pacing[label] = SectionPacing(beats_per_cut=b, snap="downbeat" if b >= 4 or downbeat_feel else "beat")
        elif label == "build":
            b = _snap(measured) if measured else bpc
            pacing[label] = SectionPacing(beats_per_cut=b, accelerate_to=max(0.5, b / 2))
        elif label == "drop":
            b = _snap(measured) if measured else max(0.5, bpc / 2) if bpc > 1 else bpc
            hold = agg.get("drop_hold_beats")
            pacing[label] = SectionPacing(beats_per_cut=b, hold_first=_snap(hold) if hold else None)
        else:
            pacing[label] = SectionPacing(beats_per_cut=_snap(measured) if measured else bpc)
    st.cut.pacing = pacing
    # Measured shot lengths only widen the base limits: references rarely contain every section (a short
    # reference may have no breakdown), so the pacing above must stay reachable.
    if agg.get("p10_shot_s"):
        st.cut.min_clip_s = round(float(np.clip(min(st.cut.min_clip_s, agg["p10_shot_s"] * 0.8), 0.2, 1.0)), 2)
    if agg.get("p90_shot_s"):
        st.cut.max_clip_s = round(float(np.clip(max(st.cut.max_clip_s, agg["p90_shot_s"] * 1.2), 1.0, 6.0)), 2)

    spb = 60.0 / agg["tempo"] if agg.get("tempo") else 0.5
    fr = agg.get("flash_rate", 0.0)
    st.impacts.flash_every_bars = int(max(1, round((1.0 / fr) / (4 * spb)))) if fr > 0.02 else 0
    st.impacts.shake_sections = ["drop"] if agg.get("shake_rate", 0) > 0.05 else []
    st.impacts.max_per_second = round(float(np.clip(fr + agg.get("shake_rate", 0) + 0.2, 0.2, 2.0)), 2)
    st.motion.slowmo = 0.5 if agg.get("slowmo_share", 0) > 0.15 else None

    tint, opacity = _tint(agg.get("lab_a", 0.0), agg.get("lab_b", 0.0))
    st.grade = Grade(
        contrast=round(float(np.clip(agg.get("luma_std", BASE_LUMA_STD) / BASE_LUMA_STD, 0.7, 1.6)), 2),
        saturate=round(float(np.clip(agg.get("saturation", BASE_SAT) / BASE_SAT, 0.1, 1.8)), 2),
        brightness=round(float(np.clip(agg.get("luma", BASE_LUMA) / BASE_LUMA, 0.6, 1.3)), 2),
        tint=tint, tintOpacity=opacity, tintBlend="soft-light",
        vignette=round(float(np.clip(agg.get("vignette", 0.0) * 0.9, 0.0, 0.8)), 2),  # round trip: style 0.45 -> 0.50
        letterbox=round(float(np.clip(agg.get("letterbox", 0.0), 0.0, 0.15)), 3),
    )
    st.text = TextStyle(
        show_title=bool(agg.get("title_at_start")),
        uppercase=insight.uppercase_text if insight else st.text.uppercase,
        color=st.text.color, letterSpacing=st.text.letterSpacing, weight=st.text.weight,
        fontFamily=(insight.font_family or st.text.fontFamily) if insight else st.text.fontFamily,
    )
    st.description = (insight.aesthetic if insight else
                      f"Learned from {len(agg.get('references', []))} reference edit(s): "
                      f"{agg.get('cuts_per_second', 0):.2f} cuts/s, {agg.get('on_beat', 0):.0%} on the beat.")
    st.keywords = []
    st.instructions = " ".join(insight.instructions) if insight else ""
    st.reference = {k: v for k, v in agg.items()}
    if insight:
        st.reference["insight"] = insight.model_dump()
    return st


def build_preset(name: str, references: list[Path], out_dir: Path, base: str = "corporate_dystopia",
                 client=None) -> Path:
    metrics = [analyze_reference(Path(p)) for p in references]
    agg = aggregate(metrics)
    insight = reference_insight(client, [Path(p) for p in references], agg)
    st = preset_from_aggregate(name, agg, base=base, insight=insight)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{name}.json"
    out.write_text(st.model_dump_json(indent=2, exclude_none=False))
    return out

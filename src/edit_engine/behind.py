"""Words behind the subject (franz captions): a giant word set behind the person or character, who stays in front.

The franz references now and then put a giant word BEHIND the subject: the letters run behind the figure's head
and shoulders, so the word belongs to the picture instead of floating on it. Here a giant word goes behind when
the subject covers part of it: enough to be seen in front, not so much that the word is lost (`behind.min_cover`
to `max_cover` of the word's box, from caption_styles/<style>.json). Otherwise the card stays as designed (in
front, difference-blended over a face).

How it stays frame-exact (nothing about the picture changes):
1. the clip's proxy is rendered exactly as the plan shows it (cliprender.render_clip, the function prep uses, so
   proxy frame k is the frame the edit shows at clip.from_frame - clip.pre_roll + k);
2. Apple Vision mattes that proxy (matte.py): the person matte, else (drawn footage: anime, game art; or no person)
   the subject lift;
3. for every frame the word is on, a mask PNG (white, alpha = where the word may show = 1 - the silhouette, spread
   a little so no letter edge shows on the subject, then feathered) is written to work/cache/behind/<key>/
   f<frame>.png; prep_all stages the folder as public/mattes/<key>/ (stage_masks);
4. the card gets `matte` (that public folder) and `behind` (the clip id). Remotion (Texts.tsx BehindSubject) masks
   the word with that frame's PNG inside the same transforms the clip is drawn with (the picture's punch / shake /
   track and the clip's zoom / track / transition), so the silhouette stays on the subject while the picture moves.
The picture is never redrawn: grade, tint and vignette are exactly what they were.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel

from .edl import Clip, EditPlan, TextOverlay

log = logging.getLogger(__name__)

BEHIND_VERSION = 1  # bump when the masks for the same inputs change
PUBLIC_DIR = "mattes"  # where prep stages the mask folders inside a job's public dir
# average glyph advance (em) of the giant faces, for the word's box (the renderer measures exactly)
GIANT_EM = {"League Gothic": 0.36, "Anton": 0.5, "Oswald": 0.5, "Tinos": 0.66}
MAX_FONT_H = 0.32  # text.ts franzFit: a giant word's font size is at most 0.32 of the height


class BehindRules(BaseModel):
    enabled: bool = False
    min_cover: float = 0.06  # share of the word's box the subject covers: less = nothing to go behind
    max_cover: float = 0.42  # more = the word would be lost behind the subject: it stays in front
    peak_cover: float = 0.6  # ... nor may any single frame hide more than this (a subject walking into the word)
    target_cover: float = 0.22  # among the heights that work, the one nearest this share (head and shoulders in front)
    ys: list[float] = [0.5, 0.42, 0.34, 0.58]  # heights the word may move to (centre, fractions of the height)
    matte: Literal["auto", "person", "subject"] = "auto"  # auto: the person matte when it clearly finds one
    person_min: float = 0.05  # auto: the person matte wins outright from this share of the frame; below it (anime,
    # where Vision's person request flickers between 0% and a stray blob) the larger of person / subject lift wins
    spread: float = 0.003  # grow the silhouette by this share of the height (no letter edge on the subject)
    feather: float = 0.002  # gaussian sigma of the mask edge, share of the height
    max_side: int = 960  # matte resolution (long side)
    scale: float = 0.5  # mask PNG size (and the proxy matted) relative to the plan size
    max_gap: int = 24  # strobe pieces of one giant word are at most this many frames apart


def rules_of(style) -> BehindRules:
    """The style's `behind` block (a CaptionStyle, a style name, or a dict)."""
    if isinstance(style, BehindRules):
        return style
    if isinstance(style, dict):
        return BehindRules.model_validate(style)
    if isinstance(style, str):
        from .captiondesign import load_caption_style

        style = load_caption_style(style)
    return BehindRules.model_validate(getattr(style, "behind", None) or {})


def mask_root() -> Path:
    from .config import get_settings

    return get_settings().work_dir / "cache" / "behind"


# ------------------------------------------------------------------------------------------------- geometry


def giant_groups(texts: Sequence[TextOverlay], max_gap: int = 24) -> list[list[int]]:
    """Indices of the giant franz words, one list per word: its strobe pieces (same text, a few frames apart)."""
    groups: list[list[int]] = []
    last: TextOverlay | None = None
    for k in sorted((k for k, t in enumerate(texts) if t.preset == "franz" and (t.fill or 0) > 0),
                    key=lambda k: texts[k].from_frame):
        t = texts[k]
        if last is not None and groups and t.text == last.text and \
                t.from_frame - (last.from_frame + last.duration_frames) <= max_gap:
            groups[-1].append(k)
        else:
            groups.append([k])
        last = t
    return groups


def word_box(t: TextOverlay, width: int, height: int) -> list[float]:
    """Where a giant word sits, [x0, y0, x1, y1] as fractions of the frame (text.ts franzFit / franzLeft): the font
    fits the word to the card width up to 0.32 of the height, then stretches it to `fill` of the height."""
    n = max(1, len(t.text))
    em = GIANT_EM.get(t.font_family, 0.55) + (t.tracking or 0.0)
    max_w = min(0.98, t.width) if t.width and t.width > 0 else 0.86
    w = min(max_w, n * em * MAX_FONT_H * height / width)
    cx = t.x if t.x and t.x > 0 else 0.5
    cx = min(1 - 0.03 - w / 2, max(0.03 + w / 2, cx))
    cy = min(0.9, max(0.08, t.y)) if t.y and t.y > 0 else 0.5
    h = t.fill or 0.5
    return [cx - w / 2, max(0.0, cy - h / 2), cx + w / 2, min(1.0, cy + h / 2)]


def cover_in(m: np.ndarray, box: Sequence[float]) -> float:
    """Share of `box` (fractions) the matte frame `m` (uint8, 255 = subject) covers."""
    h, w = m.shape[:2]
    x0, x1 = int(round(box[0] * w)), max(int(round(box[0] * w)) + 1, int(round(box[2] * w)))
    y0, y1 = int(round(box[1] * h)), max(int(round(box[1] * h)) + 1, int(round(box[3] * h)))
    patch = np.asarray(m)[max(0, y0):min(h, y1), max(0, x0):min(w, x1)]
    return float(patch.mean() / 255.0) if patch.size else 0.0


def proxy_frame(clip: Clip, frame: int) -> int:
    """The proxy frame the edit shows at timeline `frame` (Edit.tsx ClipLayer: trim = preRoll - (from - start))."""
    return frame - clip.from_frame + (clip.pre_roll or 0)


def clip_at(plan: EditPlan, a: int, b: int) -> Clip | None:
    """The one clip on screen over timeline frames [a, b) (None if a cut falls inside)."""
    for c in plan.clips:
        if c.from_frame <= a and b <= c.from_frame + c.duration_frames:
            return c
    return None


# ------------------------------------------------------------------------------------------------- mattes


MatteFn = Callable[[Path, int, int, BehindRules, Path], tuple[np.ndarray, str]]
ProxyFn = Callable[[Clip, EditPlan, Path, float, Path], Path]


def mean_cover(m: np.ndarray) -> float:
    """Average share of the frame a matte stack covers (8 sampled frames)."""
    return float(np.mean([f.mean() for f in m[:: max(1, len(m) // 8)]])) / 255.0 if len(m) else 0.0


def pick_matte(person: np.ndarray | None, subject_fn: Callable[[], np.ndarray], rules: BehindRules) -> tuple[np.ndarray, str]:
    """The matte to use: the person matte when it clearly finds a person (live action, crowds: the subject lift would
    take props too), else the larger of it and the subject lift (drawn footage: the person request barely fires)."""
    if rules.matte == "person" and person is not None:
        return person, "person"
    if rules.matte == "auto" and person is not None and mean_cover(person) >= rules.person_min:
        return person, "person"
    subject = subject_fn()
    if person is not None and rules.matte == "auto" and mean_cover(person) > mean_cover(subject):
        return person, "person"
    return subject, "subject"


def vision_matte(proxy: Path, n: int, fps: int, rules: BehindRules, cache: Path) -> tuple[np.ndarray, str]:
    """(frames, H, W) uint8 matte of the whole proxy (frame k = proxy frame k) and which kind it is."""
    from .matte import person_matte, subject_matte

    kw = dict(max_side=rules.max_side, smooth="median", cache_dir=cache / "matte")
    person = person_matte(proxy, 0.0, n / fps, fps, "balanced", **kw) if rules.matte != "subject" else None
    return pick_matte(person, lambda: subject_matte(proxy, 0.0, n / fps, fps, **kw), rules)


def render_proxy(clip: Clip, plan: EditPlan, out: Path, scale: float, cache: Path) -> Path:
    from .cliprender import render_clip

    return render_clip(clip, plan, out, scale=scale, cache_dir=cache / "proxies")


def mask_png(m: np.ndarray, size: tuple[int, int], rules: BehindRules) -> np.ndarray:
    """One BGRA mask: white everywhere, alpha 255 where the word shows and 0 on the (spread, feathered) subject."""
    from .matte import fit_matte, refine_matte

    w, h = size
    s = fit_matte(np.asarray(m), size)
    s = refine_matte(s, choke=-int(round(rules.spread * h)), feather=rules.feather * h)
    out = np.full((h, w, 4), 255, np.uint8)
    out[..., 3] = 255 - s
    return out


def write_masks(matte: np.ndarray, frames: dict[int, int], size: tuple[int, int], rules: BehindRules,
                out_dir: Path) -> None:
    """f<frame>.png for each timeline frame -> proxy frame in `frames` (written to a temp folder, then moved)."""
    import cv2

    tmp = out_dir.with_name(out_dir.name + f".part{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for f, k in frames.items():
        img = mask_png(matte[min(max(0, k), len(matte) - 1)], size, rules)
        cv2.imwrite(str(tmp / f"f{f:05d}.png"), img, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    shutil.rmtree(out_dir, ignore_errors=True)
    tmp.rename(out_dir)


def _bg_colour(proxy: Path, k: int, m: np.ndarray, box: Sequence[float], style) -> tuple[str, str] | None:
    """A colour for a word set behind the subject, read from the background around it (subject left out): the
    shot's accent when it reads there, else white on dark / near-black on light. None if the frame can't be read."""
    import cv2

    from .captiondesign import accent_of, contrast, hex_rgb, rel_luminance

    cap = cv2.VideoCapture(str(proxy))
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, k))
        ok, img = cap.read()
    finally:
        cap.release()
    if not ok or img is None:
        return None
    h, w = img.shape[:2]
    rgb = img[..., ::-1].astype(np.float32) / 255.0
    sub = cv2.resize(np.asarray(m), (w, h)) > 127
    y0, y1 = int(box[1] * h), max(int(box[1] * h) + 1, int(box[3] * h))
    x0, x1 = int(box[0] * w), max(int(box[0] * w) + 1, int(box[2] * w))
    region = rgb[y0:y1, x0:x1][~sub[y0:y1, x0:x1]]
    if region.size == 0:
        return None
    patch = tuple(float(v) for v in region.mean(axis=0))
    c = style.colour
    base = c.base_on_light if rel_luminance(patch) ** (1 / 2.2) >= c.light_luma else c.base_on_dark
    acc, share = accent_of(cv2.resize(rgb, (54, 96) if h > w else (96, 54), interpolation=cv2.INTER_AREA), c)
    if acc and contrast(hex_rgb(acc), patch) >= c.min_contrast:
        return acc, f"shot accent {acc} ({share:.0%} of the frame) on the background"
    return base, "base on the " + ("light" if base == c.base_on_light else "dark") + " background"


# ------------------------------------------------------------------------------------------------- plans


def apply_behind(plan: EditPlan, *, style="franz", cache_dir: Path | None = None, matte_fn: MatteFn | None = None,
                 proxy_fn: ProxyFn | None = None, out_root: Path | None = None) -> tuple[EditPlan, list[str]]:
    """Set the plan's giant franz words behind the subject where the subject covers min_cover-max_cover of the
    word (every strobe piece of a word goes the same way). Returns the plan and one note per giant word."""
    from .captiondesign import load_caption_style
    from .cliprender import _even, render_key
    from .config import get_settings
    from .prep import proxy_crf

    st = load_caption_style(style) if isinstance(style, str) else style
    rules = rules_of(st)
    if not rules.enabled:
        return plan, []
    cache = Path(cache_dir) if cache_dir else get_settings().work_dir / "cache"
    root = Path(out_root) if out_root else mask_root()
    matte_fn = matte_fn or vision_matte
    proxy_fn = proxy_fn or render_proxy
    fps = plan.fps
    size = (_even(plan.width * rules.scale), _even(plan.height * rules.scale))
    crf = proxy_crf(rules.scale)
    texts = list(plan.texts)
    notes: list[str] = []
    mattes: dict[str, tuple[Path, np.ndarray, str]] = {}  # per clip id: proxy, matte, kind
    for group in giant_groups(texts, rules.max_gap):
        first, last = texts[group[0]], texts[group[-1]]
        a, b = first.from_frame, last.from_frame + last.duration_frames
        label = f"behind '{first.text}' {a}-{b}"
        if first.matte:
            continue
        clip = clip_at(plan, a, b)
        if clip is None:
            notes.append(f"{label}: a cut falls inside the word, kept in front")
            continue
        try:
            if clip.id not in mattes:
                rkey = render_key(clip, plan, *size, crf)
                proxy = proxy_fn(clip, plan, cache / "behind" / "proxy" / f"{rkey}.mp4", rules.scale, cache)
                n = (clip.pre_roll or 0) + clip.duration_frames + (clip.post_roll or 0)
                m, kind = matte_fn(proxy, n, fps, rules, cache)
                mattes[clip.id] = (proxy, m, kind)
            proxy, m, kind = mattes[clip.id]
        except Exception as exc:  # noqa: BLE001 - a matte must never block captions
            notes.append(f"{label}: no matte ({exc}), kept in front")
            continue
        frames = {f: proxy_frame(clip, f) for k in group for f in range(texts[k].from_frame,
                                                                         texts[k].from_frame + texts[k].duration_frames)}
        y0 = first.y if first.y and first.y > 0 else 0.5
        tried = []  # (works, score, y, box, mean, peak) for the designed height and each candidate
        for y in dict.fromkeys([y0, *rules.ys]):
            box = word_box(first.model_copy(update={"y": y}), plan.width, plan.height)
            covers = [cover_in(m[min(max(0, kf), len(m) - 1)], box) for kf in frames.values()]
            mean, peak = float(np.mean(covers)), float(np.max(covers))
            works = rules.min_cover <= mean <= rules.max_cover and peak <= rules.peak_cover
            tried.append((works, -abs(mean - rules.target_cover) - 0.1 * abs(y - y0), y, box, mean, peak))
        works, _, y, box, mean, peak = max(tried, key=lambda c: (c[0], c[1]))
        why = f"the {kind} covers {mean:.0%} of the word (peak {peak:.0%})"
        if not works:
            _, _, _, _, mean, peak = tried[0]  # report the designed height
            why = f"the {kind} covers {mean:.0%} of the word (peak {peak:.0%}) at every height tried"
            if mean < rules.min_cover:
                notes.append(f"{label}: {why.replace(' at every height tried', '')}, nothing to go behind")
            else:
                notes.append(f"{label}: {why}, the word would be lost; kept in front")
            continue
        key = hashlib.sha1(json.dumps([BEHIND_VERSION, render_key(clip, plan, *size, crf),
                                       sorted(frames.items()), kind, rules.model_dump(mode="json"), list(size)]
                                      ).encode()).hexdigest()[:16]
        out_dir = root / f"b{key}"
        if not out_dir.exists():
            write_masks(m, frames, size, rules, out_dir)
        upd: dict = {"matte": f"{PUBLIC_DIR}/b{key}", "behind": clip.id, "blend": ""}
        if abs(y - y0) > 1e-6:
            upd["y"] = y
            why += f", moved to y {y:.2f}"
        cwhy = ""
        if first.blend:  # the word was white for a difference blend over the face: give it a colour of its own
            mid = sorted(frames.values())[len(frames) // 2]
            got = _bg_colour(proxy, mid, m[min(mid, len(m) - 1)], box, st)
            colour, cwhy = got if got else ("#ffffff", "white")
            upd["color"] = colour
        for k in group:
            texts[k] = texts[k].model_copy(update=upd)
        notes.append(f"{label}: behind the subject in {clip.id}, {why}" + (f"; {cwhy}" if cwhy else ""))
    if not any(t.matte for t in texts):
        return plan.model_copy(update={"texts": texts}), notes
    n_behind = len({t.matte for t in texts if t.matte})
    meta = plan.meta.model_copy(update={"notes": [*plan.meta.notes, f"captions: {n_behind} giant words behind the subject"]})
    return plan.model_copy(update={"texts": texts, "meta": meta}), notes


def stage_masks(plan: EditPlan, public_dir: Path, root: Path | None = None) -> list[str]:
    """Copy (hard-link) every behind word's mask folder into the job's public dir. A word whose masks are missing
    goes back in front (the render never waits on a mask that isn't there). Returns warnings."""
    root = Path(root) if root else mask_root()
    warn: list[str] = []
    done: set[str] = set()
    for t in plan.texts:
        if not t.matte:
            continue
        src = root / Path(t.matte).name
        need = [f"f{f:05d}.png" for f in range(t.from_frame, t.from_frame + t.duration_frames)]
        if not all((src / n).exists() for n in need):
            warn.append(f"behind '{t.text}' {t.from_frame}: masks missing in {src}, the word goes in front")
            t.matte, t.behind = "", ""
            continue
        if t.matte in done:
            continue
        dst = Path(public_dir) / t.matte
        dst.mkdir(parents=True, exist_ok=True)
        for p in src.glob("f*.png"):
            q = dst / p.name
            if q.exists():
                continue
            try:
                os.link(p, q)
            except OSError:
                shutil.copy2(p, q)
        done.add(t.matte)
    for w in warn:
        log.warning("%s", w)
    return warn


def board_masks(texts: list[TextOverlay], video: Path, public_dir: Path, fps: int, width: int, height: int,
                rules: BehindRules, cache: Path, matte_fn: MatteFn | None = None) -> list[TextOverlay]:
    """The caption board's behind words (caption_board: frozen frames back to back, one clip "board"): their masks
    come from the board video itself, one matte frame per card (the frame is frozen)."""
    from .cliprender import _even

    size = (_even(width * rules.scale), _even(height * rules.scale))
    out = list(texts)
    groups: dict[str, list[int]] = {}
    for k, t in enumerate(out):
        if t.matte:
            groups.setdefault(t.matte, []).append(k)
    for name, ks in groups.items():
        a = min(out[k].from_frame for k in ks)
        b = max(out[k].from_frame + out[k].duration_frames for k in ks)
        try:
            from .matte import person_matte, subject_matte

            kw = dict(max_side=rules.max_side, smooth=None, cache_dir=cache / "matte")
            if matte_fn:
                m, _ = matte_fn(video, b, fps, rules, cache)
                m = m[a:a + 1]
            else:
                person = person_matte(video, a / fps, (a + 1) / fps, fps, "balanced", **kw) \
                    if rules.matte != "subject" else None
                m, _ = pick_matte(person, lambda: subject_matte(video, a / fps, (a + 1) / fps, fps, **kw), rules)
            frames = {f: 0 for k in ks for f in range(out[k].from_frame, out[k].from_frame + out[k].duration_frames)}
            write_masks(m, frames, size, rules, Path(public_dir) / PUBLIC_DIR / Path(name).name)
            for k in ks:
                out[k] = out[k].model_copy(update={"behind": "board"})
        except Exception as exc:  # noqa: BLE001
            log.warning("board mask for %s failed (%s); shown in front", name, exc)
            for k in ks:
                out[k] = out[k].model_copy(update={"matte": "", "behind": ""})
    return out

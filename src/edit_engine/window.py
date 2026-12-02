"""Silhouette window: the subject's outline becomes a window onto a second source (docs/PLAN.md S1).

A treatment's `window` entries each name a beat (relative to the drop) inside the shot that becomes the window
and a `layer` (another source, its own 9:16 crop) seen through the person's silhouette. For that clip:

1. its proxy is rendered exactly as the plan shows it (crop, speed, pre/post roll) at `scale` of the plan size;
2. Apple Vision's person matte is computed on that proxy (matte.py: frame k of the matte = proxy frame k),
   median-smoothed in time, choked and feathered;
3. the layer is rendered as a twin of the clip (same frame count and pre-roll, its own source, crop and speed);
   `into: "next"` makes the layer the NEXT shot's own footage, ending exactly where that shot begins (same
   source, crop and speed): the subject sees it first, and on the cut it fills the screen in continuous motion;
4. matte.double_exposure composites them frame by frame: inside the silhouette the layer, blended by `mode`
   (luma keeps the face legible by shading the layer with the subject's own tones); outside, the background is
   dimmed, a flat colour, the layer darkened, or kept; `ramp` fades the whole effect in from the plain shot;
5. the composite (one libx264 file per window, cached by every input) is attached to the clip as a
   ClipOverlay(mode="replace"): cliprender shows it instead of the clip, the grade and zooms still apply.

Frames stream one at a time (base, layer, matte), so memory stays at a few frames plus the matte at max_side.
All timing comes from the plan: the composite has exactly the proxy's frame count.
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, model_validator

from .edl import ClipOverlay, EditPlan
from .media import require_binary

log = logging.getLogger(__name__)

WINDOW_VERSION = 1  # bump when the composite for the same inputs changes


class WindowLayer(BaseModel):
    """What is seen through the silhouette: a source span with its own static 9:16 crop."""

    src: str  # path relative to the project dir
    start: float  # source seconds shown on the window shot's first frame
    x: float = 0.5
    y: float = 0.5
    speed: float = 1.0
    zoom: float = 1.0  # > 1 tightens the 9:16 crop around (x, y): frame past a source's UI labels


class Window(BaseModel):
    at: float  # a beat (relative to the drop) inside the shot whose subject becomes the window
    layer: WindowLayer | None = None
    into: Literal["", "next"] = ""  # "next": the layer is the next shot's footage, leading into its first frame
    mode: Literal["luma", "screen", "lighten", "multiply", "replace"] = "luma"
    shade: float = 0.35  # luma: how much of the layer survives on the subject's darkest tones
    ramp: tuple[float, float] = (1.0, 1.0)  # window opacity at the shot's first and last visible frame
    bg: Literal["dim", "color", "layer", "keep"] = "dim"
    bg_amount: float = 0.7  # dim / layer: how much darker the outside is
    bg_color: str = "#000000"
    choke: float = 0.004  # erode the silhouette by this share of the frame height (Vision's edge halo)
    feather: float = 0.004  # gaussian sigma, share of the frame height
    quality: Literal["fast", "balanced", "accurate"] = "accurate"
    max_side: int = 960  # matte resolution (long side); fitted to the frame per frame
    scale: float = 1.0  # composite size relative to the plan size (1.0 = full-size render quality)

    @model_validator(mode="after")
    def _one_layer(self):
        if (self.layer is None) == (self.into != "next"):
            raise ValueError("a window has a layer or into='next', exactly one")
        return self


def _hex_bgr(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return b, g, r


def lead_in(clip, nxt, fps: int) -> WindowLayer:
    """The next shot's footage over this clip's frames, so its last frame runs straight into the next shot."""
    s = nxt.source
    return WindowLayer(src=s.path, start=s.start - clip.duration_frames / fps * nxt.speed, x=s.subject_x,
                       y=s.subject_y, speed=nxt.speed)


def layer_clip(clip, layer: WindowLayer, project: Path):
    """The clip's twin on the layer source: same frames and pre/post roll, its own path, start, crop, speed."""
    src = clip.source.model_copy(update={
        "path": str((project / layer.src).resolve()), "start": layer.start, "subject_x": layer.x,
        "subject_y": layer.y, "avoid_boxes": [], "crop_bottom": None, "layout": "fill",
        "track": [[layer.start, layer.x, layer.y, layer.zoom]] if layer.zoom != 1.0 else [],
        "speed_keys": [], "overlay": None, "band_blur": 0.0, "segment_id": f"window-layer:{Path(layer.src).name}",
    })
    return clip.model_copy(update={"source": src, "speed": layer.speed})


def ramp_at(k: int, pre: int, dur: int, ramp: tuple[float, float]) -> float:
    """Window opacity on proxy frame k: ramp[0] at the first visible frame (k = pre), ramp[1] at the last."""
    if dur <= 1:
        return float(ramp[1])
    u = min(1.0, max(0.0, (k - pre) / (dur - 1)))
    u = u * u * (3 - 2 * u)  # smoothstep: the window eases open
    return float(ramp[0] + (ramp[1] - ramp[0]) * u)


def composite_frame(base: np.ndarray, layer: np.ndarray, matte: np.ndarray, w: Window, amount: float) -> np.ndarray:
    """One BGR frame: the layer inside the silhouette (double exposure), the outside per w.bg; `amount` mixes
    the whole effect over the plain shot (0 = the shot untouched, 1 = the full window)."""
    from .matte import double_exposure

    full = double_exposure(base, layer, matte, mode=w.mode, opacity=1.0, shade=w.shade, bg=w.bg,
                           bg_amount=w.bg_amount, bg_color=_hex_bgr(w.bg_color))
    if amount >= 1.0:
        return full
    b = base.astype(np.float32)
    return np.clip(b + (full.astype(np.float32) - b) * max(0.0, amount) + 0.5, 0, 255).astype(np.uint8)


def prepare_matte(m: np.ndarray, size: tuple[int, int], w: Window) -> np.ndarray:
    """A raw Vision matte frame fitted to size=(w, h), choked and feathered (shares of the frame height)."""
    from .matte import fit_matte, refine_matte

    h = size[1]
    out = fit_matte(np.asarray(m), size)
    return refine_matte(out, choke=int(round(w.choke * h)), feather=w.feather * h)


def _frames(path: Path, n: int):
    import cv2

    cap = cv2.VideoCapture(str(path))
    last = None
    try:
        for _ in range(n):
            ok, img = cap.read()
            if ok:
                last = img
            elif last is None:
                raise RuntimeError(f"cannot read {path}")
            yield last
    finally:
        cap.release()


def write_composite(base: Path, layer: Path, matte: np.ndarray, n: int, pre: int, dur: int, w: Window,
                    out: Path, fps: int, size: tuple[int, int]) -> Path:
    """Stream base | layer | matte into the composite file (exactly n frames)."""
    ow, oh = size
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    cmd = [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{ow}x{oh}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12",
           "-pix_fmt", "yuv420p", "-g", "15", "-movflags", "+faststart", str(tmp)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for k, (b, lay) in enumerate(zip(_frames(base, n), _frames(layer, n), strict=True)):
            m = prepare_matte(matte[min(k, len(matte) - 1)], (ow, oh), w)
            p.stdin.write(composite_frame(b, lay, m, w, ramp_at(k, pre, dur, w.ramp)).tobytes())
    finally:
        p.stdin.close()
    err = p.stderr.read()
    if p.wait() != 0:
        raise RuntimeError(f"window composite encode failed: {err[-800:].decode(errors='replace')}")
    tmp.replace(out)
    return out


MatteFn = Callable[[Path, float, float, Window], np.ndarray]


def vision_matte(proxy: Path, start: float, end: float, w: Window, cache: Path) -> np.ndarray:
    from .matte import person_matte

    return person_matte(proxy, start, end, quality=w.quality, max_side=w.max_side, smooth="median",
                        cache_dir=cache / "matte")


def apply(plan: EditPlan, windows: list[Window], frame_of: Callable[[float], int], project: Path, cache: Path,
          matte_fn: MatteFn | None = None) -> list[str]:
    """Composite every window and attach it to its clip as a replace overlay. Returns plan notes."""
    from .afterimage import clip_at
    from .cliprender import _even, render_clip, render_key

    notes: list[str] = []
    fps = plan.fps
    for w in windows:
        t = frame_of(w.at)
        clip = clip_at(plan, t)
        if clip.source.overlay is not None:
            notes.append(f"window: {clip.id} already has an overlay, window at beat {w.at:+g} skipped")
            continue
        size = (_even(plan.width * w.scale), _even(plan.height * w.scale))
        layer = w.layer
        if w.into == "next":
            after = [c for c in plan.clips if c.from_frame >= clip.from_frame + clip.duration_frames]
            if not after:
                notes.append(f"window: beat {w.at:+g} is in the last shot, nothing to lead into; skipped")
                continue
            layer = lead_in(clip, min(after, key=lambda c: c.from_frame), fps)
        twin = layer_clip(clip, layer, project)
        n = clip.pre_roll + clip.duration_frames + clip.post_roll
        key = hashlib.sha256(json.dumps([WINDOW_VERSION, render_key(clip, plan, *size), render_key(twin, plan, *size),
                                         w.model_dump(mode="json")]).encode()).hexdigest()[:16]
        out = cache / "window" / f"{key}.mp4"
        if not out.exists():
            base = render_clip(clip, plan, cache / "window" / "base" / f"{key}.mp4", scale=w.scale,
                               cache_dir=cache / "proxies")
            lay = render_clip(twin, plan, cache / "window" / "layer" / f"{key}.mp4", scale=w.scale,
                              cache_dir=cache / "proxies")
            m = (matte_fn or (lambda p, a, b, ww: vision_matte(p, a, b, ww, cache)))(base, 0.0, n / fps, w)
            write_composite(base, lay, m, n, clip.pre_roll, clip.duration_frames, w, out, fps, size)
            cover = float(np.mean([np.asarray(m[i]).mean() / 255.0 for i in range(0, len(m), max(1, len(m) // 8))]))
            notes.append(f"window: matte covers {cover:.0%} of {clip.id} on average")
        clip.source.overlay = ClipOverlay(path=str(out), start=clip.pre_roll / fps,
                                          segment_id=f"window:{clip.source.segment_id}", mode="replace", opacity=1.0)
        notes.append(f"window: beat {w.at:+g} (frame {t}, {Path(clip.source.path).name}) shows "
                     f"{Path(layer.src).name}@{layer.start:.3f} through the silhouette ({w.mode}, bg {w.bg}"
                     + (", leading into the next shot)" if w.into else ")"))
    return notes

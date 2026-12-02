"""Afterimage: a bright frame burns into the screen like a retinal afterimage (docs/PLAN.md S1, treatment.py).

On a burn beat, the bright region of the frame on screen becomes a soft mask. From the next cut (the moment the eye
"looks away") the mask stays fixed on screen in the complementary colour of what burnt it, difference-blended into
every later clip: over black it glows in that colour, over a bright picture it prints as a negative, as a real
afterimage does. It halves every `half_life` beats and swells on the beat; a `clear` beat wipes the older burns.
With `loop` the burns still glowing on the last frame continue on the first, so the ending flows into the opening.

Timing is integer timeline frames resolved from the song's beat grid by the caller (treatment.py); masks come from
the planned clip proxies (cliprender, cached), and each affected clip gets a layer video composited by cliprender's
ClipOverlay mode "difference". Same plan + same spec => the same layers.
"""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from .edl import ClipOverlay, EditPlan
from .media import require_binary

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
VISIBLE = 1 / 255  # a burn below this intensity adds nothing to a frame


class Burn(BaseModel):
    beat: float  # where it burns, in beats relative to the song's drop (negative = before it)
    strength: float = 0.85  # peak intensity of the ghost (0-1)
    threshold: float | None = None  # luma 0-1 that counts as "too bright to look at" (None = Afterimage.threshold)


class Afterimage(BaseModel):
    burns: list[Burn] = Field(default_factory=list)
    half_life: float = 4.0  # beats for a ghost to fade to half
    flare: float = 0.45  # extra brightness on each swell (the ghost throbs with the kick)
    flare_every: float = 1.0  # beats between swells
    flare_frames: float = 5.0  # time constant of a swell's decay, frames
    threshold: float = 0.72
    soft: float = 0.08  # luma ramp either side of the threshold
    max_area: float = 0.3  # a mask covers at most this share of the frame (a white sky is not a burn)
    blur: float = 0.02  # gaussian sigma as a share of the frame width
    tint: str = "#8fb4ff"  # the ghost of a white source (nothing to complement)
    clear: float | None = None  # beat (relative to the drop) from which earlier burns fade out fast
    clear_half_life: float = 0.5  # beats
    loop: bool = True
    scale: float = 0.25  # layer size vs the plan: masks are soft, a quarter is plenty


@dataclass(frozen=True)
class Burnt:
    frame: int  # timeline frame it burnt on
    appear: int  # first frame it shows (the next cut)
    mask: np.ndarray  # float32 HxW, 0-1
    color: np.ndarray  # float32 RGB 0-1
    strength: float
    clear: int | None = None  # timeline frame from which it fades fast


# ------------------------------------------------------------------------------------------- pure math ----


def burn_mask(rgb: np.ndarray, threshold: float, soft: float = 0.08, max_area: float = 0.3,
              blur: float = 0.02) -> np.ndarray:
    """Soft mask (peak 1) of the frame's too-bright region. The threshold rises to the frame's own top `max_area`
    quantile so a bright sky never becomes a full-screen burn; a frame blown out everywhere leaves a faint wash."""
    import cv2

    luma = (rgb.astype(np.float32) / 255.0) @ LUMA
    thr = max(threshold, float(np.quantile(luma, 1.0 - max_area)))
    m = np.clip((luma - (thr - soft)) / (2 * soft), 0.0, 1.0)
    m = m * m * (3 - 2 * m)
    sigma = blur * luma.shape[1]
    if sigma > 0.3:
        m = cv2.GaussianBlur(m, (0, 0), sigma)
    peak = float(m.max())
    if peak < 1e-3:
        return np.zeros_like(m)
    m = m / peak
    area = float(m.mean())
    if area > max_area:  # ties at clipped white: keep the shape, cap its weight
        m *= max_area / area
    return m.astype(np.float32)


def _hex(c: str) -> np.ndarray:
    c = c.lstrip("#")
    return np.array([int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)], dtype=np.float32)


def complement(rgb: np.ndarray, mask: np.ndarray, tint: str = "#8fb4ff", lift: float = 0.2) -> np.ndarray:
    """The afterimage colour of the masked region: the hue opposite its mean colour, saturated, lifted toward white
    a little (an orange fireball leaves a pale azure ghost). A source with no hue (white) takes `tint`."""
    w = float(mask.sum())
    if w < 1e-6:
        return _hex(tint)
    mean = (rgb.astype(np.float32) / 255.0 * mask[..., None]).sum(axis=(0, 1)) / w
    c = 1.0 - mean
    if float(c.max() - c.min()) < 0.12:
        return _hex(tint)
    c = (c - c.min()) / (c.max() - c.min())
    return (lift + (1 - lift) * c).astype(np.float32)


def intensity(b: Burnt, t: np.ndarray, half_life: float, beat_frames: np.ndarray, flare: float = 0.0,
              flare_frames: float = 5.0, clear_half_life: float = 2.0) -> np.ndarray:
    """Ghost intensity at timeline frames t: nothing before it appears, a 2-frame rise, halving every `half_life`
    frames, a swell after each beat frame since it appeared, and a fast fade from its clear frame."""
    t = np.asarray(t, dtype=np.float64)
    dt = t - b.appear
    out = np.where(dt >= 0, b.strength * 0.5 ** (np.maximum(dt, 0) / half_life), 0.0)
    out *= np.clip((dt + 1) / 2, 0.0, 1.0)
    if flare and len(beat_frames):
        bf = np.asarray(beat_frames, dtype=np.float64)
        idx = np.searchsorted(bf, t, side="right") - 1
        last = np.where(idx >= 0, bf[np.maximum(idx, 0)], -1e12)
        last = np.where(last >= b.appear, last, -1e12)
        out *= 1.0 + flare * np.exp(-(t - last) / flare_frames)
    if b.clear is not None:
        dc = t - b.clear
        out *= np.where(dc > 0, 0.5 ** (np.maximum(dc, 0) / clear_half_life), 1.0)
    return out


def looped(burns: list[Burnt], duration: int, half_life: float, clear_half_life: float) -> list[Burnt]:
    """Copies of the burns shifted one edit length earlier, kept if still visible on frame 0: the glow left on the
    last frame carries into the first, so a loop has no seam."""
    out = []
    for b in burns:
        c = replace(b, frame=b.frame - duration, appear=b.appear - duration,
                    clear=None if b.clear is None else b.clear - duration)
        if intensity(c, np.array([0]), half_life, np.array([]), clear_half_life=clear_half_life)[0] >= VISIBLE:
            out.append(c)
    return out


def layer(burns: list[Burnt], level: np.ndarray, k: int) -> np.ndarray:
    """Frame k of a layer: the burns' masks in their colours at their intensities `level[:, k]`, uint8 RGB."""
    acc = np.zeros((*burns[0].mask.shape, 3), dtype=np.float32)
    for b, a in zip(burns, level[:, k], strict=True):
        if a >= VISIBLE / 2:
            acc += float(a) * b.mask[..., None] * b.color
    return (np.clip(acc, 0.0, 1.0) * 255 + 0.5).astype(np.uint8)


# ----------------------------------------------------------------------------------------------- media ----


def clip_at(plan: EditPlan, frame: int):
    for c in plan.clips:
        if c.from_frame <= frame < c.from_frame + c.duration_frames:
            return c
    raise ValueError(f"no clip on screen at frame {frame}")


def proxy_frame(clip, plan: EditPlan, frame: int, scale: float, cache: Path) -> np.ndarray:
    """RGB of timeline `frame` exactly as the planned proxy shows it (crop, zoom, speed), at `scale`."""
    import cv2

    from .cliprender import render_clip

    out = cache / "afterimage" / "probe" / f"{clip.id}.mp4"
    render_clip(clip, plan, out, scale=scale, cache_dir=cache / "proxies")
    idx = clip.pre_roll + frame - clip.from_frame
    cap = cv2.VideoCapture(str(out))
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, idx - 2))
        pos, img = max(0, idx - 2), None
        while pos <= idx:
            ok, img = cap.read()
            if not ok:
                raise RuntimeError(f"cannot read frame {idx} of {out}")
            pos += 1
    finally:
        cap.release()
    return img[:, :, ::-1].copy()


def write_layer(burns: list[Burnt], level: np.ndarray, out: Path, fps: int) -> Path:
    h, w = burns[0].mask.shape
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    cmd = [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "10",
           "-pix_fmt", "yuv444p", "-movflags", "+faststart", str(tmp)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    for k in range(level.shape[1]):
        p.stdin.write(layer(burns, level, k).tobytes())
    p.stdin.close()
    err = p.stderr.read()
    if p.wait() != 0:
        raise RuntimeError(f"afterimage layer encode failed: {err[-800:].decode(errors='replace')}")
    tmp.replace(out)
    return out


def apply(plan: EditPlan, ai: Afterimage, frame_of: Callable[[float], int], beat_frames: list[int],
          cache: Path) -> list[str]:
    """Burn, then attach a difference layer to every clip a ghost is visible in. `frame_of(beat)` maps a beat
    (relative to the drop) to its timeline frame; `beat_frames` are the timeline frames of the swells."""
    notes: list[str] = []
    if not ai.burns:
        return notes
    fps = plan.fps
    beat = float(np.median(np.diff(beat_frames))) if len(beat_frames) > 1 else fps / 2
    hl, chl = ai.half_life * beat, ai.clear_half_life * beat
    cuts = sorted({c.from_frame for c in plan.clips})
    clear_at = frame_of(ai.clear) if ai.clear is not None else None
    burns: list[Burnt] = []
    for spec in ai.burns:
        t = frame_of(spec.beat)
        clip = clip_at(plan, t)
        rgb = proxy_frame(clip, plan, t, ai.scale, cache)
        mask = burn_mask(rgb, spec.threshold if spec.threshold is not None else ai.threshold, ai.soft, ai.max_area,
                         ai.blur)
        color = complement(rgb, mask, ai.tint)
        appear = next((c for c in cuts if c > t), min(t + 2, plan.duration_frames - 1))
        clear = clear_at if clear_at is not None and appear < clear_at else None
        burns.append(Burnt(t, appear, mask, color, spec.strength, clear))
        hexc = "#" + "".join(f"{round(float(v) * 255):02x}" for v in color)
        notes.append(f"afterimage: burn at beat {spec.beat:+g} (frame {t}, {Path(clip.source.path).name}) shows from "
                     f"frame {appear}, covers {mask.mean():.0%} of the frame, ghost {hexc}"
                     + (f", cleared at frame {clear}" if clear is not None else ""))
    if ai.loop:
        wrap = looped(burns, plan.duration_frames, hl, chl)
        if wrap:
            notes.append(f"afterimage: {len(wrap)} burn(s) still glow on the last frame and open the loop")
        burns += wrap
    swells = np.asarray(beat_frames[::max(1, round(ai.flare_every))] if ai.flare_every >= 1 else beat_frames, float)
    digest = hashlib.sha256()
    for b in burns:
        digest.update(b.mask.tobytes())
        digest.update(b.color.tobytes())
    base = digest.hexdigest()[:10]
    layered = 0
    for clip in plan.clips:
        t = np.arange(clip.from_frame - clip.pre_roll, clip.from_frame + clip.duration_frames + clip.post_roll)
        level = np.stack([intensity(b, t, hl, swells, ai.flare, ai.flare_frames, chl) for b in burns])
        if float(level.max()) < VISIBLE:
            continue
        if clip.source.overlay is not None:
            notes.append(f"afterimage: {clip.id} already has an overlay, ghost skipped there")
            continue
        key = hashlib.sha256(base.encode() + np.round(level, 4).tobytes()).hexdigest()[:16]
        path = cache / "afterimage" / f"{key}.mp4"
        if not path.exists():
            write_layer(burns, level, path, fps)
        clip.source.overlay = ClipOverlay(path=str(path), start=clip.pre_roll / fps, segment_id=f"afterimage-{clip.id}",
                                          mode="difference", opacity=1.0)
        layered += 1
    notes.append(f"afterimage: {len(ai.burns)} burns, ghost layers on {layered} clips")
    return notes


# ---------------------------------------------------------------------------------------------- preview ----


def preview(job: Path, frames: list[int], out: Path, scale: float = 0.25, per_row: int = 6) -> Path:
    """Contact sheet of timeline `frames` exactly as the proxies will show them, ghost layers composited (the
    animatic draws no overlays). Seconds, not a render: 0.25-scale proxies, cached."""
    import cv2

    from .cliprender import render_clip
    from .config import get_settings

    plan = EditPlan.model_validate_json((Path(job) / "plan.json").read_text())
    cache = get_settings().work_dir / "cache"
    tiles = []
    for t in frames:
        clip = clip_at(plan, t)
        path = cache / "afterimage" / "probe" / f"ov-{clip.id}.mp4"
        render_clip(clip, plan, path, scale=scale, cache_dir=cache / "proxies")
        cap = cv2.VideoCapture(str(path))
        img = None
        try:
            for _ in range(clip.pre_roll + t - clip.from_frame + 1):
                ok, img = cap.read()
                if not ok:
                    raise RuntimeError(f"cannot read frame {t} from {path}")
        finally:
            cap.release()
        tiles.append(img)
    blank = np.zeros_like(tiles[0])
    tiles += [blank] * (-len(tiles) % per_row)
    rows = [np.concatenate(tiles[i:i + per_row], axis=1) for i in range(0, len(tiles), per_row)]
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), np.concatenate(rows, axis=0))
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(prog="python -m edit_engine.afterimage", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    pv = sub.add_parser("preview", help="contact sheet of chosen timeline frames with the ghost layers composited")
    pv.add_argument("job", type=Path)
    pv.add_argument("--frames", required=True, help="comma-separated timeline frames")
    pv.add_argument("-o", "--out", type=Path, default=None)
    a = p.parse_args(argv)
    frames = [int(f) for f in a.frames.split(",")]
    print(preview(a.job, frames, a.out or a.job / "ghosts.jpg"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

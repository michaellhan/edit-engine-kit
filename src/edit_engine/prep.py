"""FFmpeg pre-processing: cut each planned clip into a frame-exact, vertical, constant-frame-rate proxy,
and trim the music to the edit window.

Remotion then only composites ready-made 1080x1920 CFR clips, which keeps rendering fast and avoids
codec/VFR/seek surprises from arbitrary source files.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .edl import Clip, EditPlan
from .media import ffmpeg, probe_video

log = logging.getLogger(__name__)

PREP_VERSION = 1  # bump when proxy encoding changes (invalidates cached preview proxies)
# Proxies are an intermediate generation (decoded again by Remotion): full-size ones for finals are near-lossless,
# preview ones stay small. Measured 2026-11-29 on 4K and 1080p sources: CRF 10 proxies keep +0.2-0.45 dB of the final.
FINAL_PROXY_CRF, PREVIEW_PROXY_CRF = 10, 16


def proxy_crf(scale: float) -> int:
    return FINAL_PROXY_CRF if scale >= 0.999 else PREVIEW_PROXY_CRF
PREP_WORKERS = 3  # each ffmpeg gets 2 threads -> ~6 cores max, leaves headroom on a shared 10-core Mac


def _steer(pos: int, size: int, total: int, spans: list[tuple[float, float]]) -> int:
    """Move a crop window [pos, pos+size) along one axis so it covers as little of `spans` (pixel
    intervals of logos / captions) as possible, staying as close to `pos` as it can. A span the window
    cannot avoid anyway (wider than the room left) is ignored rather than dragging the crop off-subject."""
    if not spans or size >= total:
        return pos

    def covered(p: int) -> float:
        return sum(max(0.0, min(p + size, b) - max(p, a)) for a, b in spans)

    base = covered(pos)
    if base <= 0:
        return pos
    step = max(1, total // 200)
    # Stay within a third of the crop width of the subject framing; move only if that halves the overlap.
    near = [p for p in range(0, total - size + 1, step) if abs(p - pos) <= size / 3]
    best = min(near, key=lambda p: (round(covered(p)), abs(p - pos)), default=pos)
    return best if covered(best) <= 0.5 * base else pos


def crop_box(src_w: int, src_h: int, out_w: int, out_h: int, subject_x: float, subject_y: float,
             avoid: list[list[float]] | None = None):
    """Largest out_w:out_h crop of the source, positioned over the subject and nudged off burned-in logos /
    captions (`avoid`, fractional [x0,y0,x1,y1]) when a small move can drop them. Returns (w, h, x, y)."""
    target = out_w / out_h
    avoid = avoid or []
    if src_w / src_h > target:
        ch = src_h - src_h % 2
        cw = int(round(ch * target / 2)) * 2
        cx = 0.8 * subject_x + 0.2 * 0.5  # mostly follow the subject, keep a little centre bias
        x = int(round(min(max(cx * src_w - cw / 2, 0), src_w - cw)))
        x = _steer(x, cw, src_w, [(b[0] * src_w, b[2] * src_w) for b in avoid])
        return cw, ch, x - x % 2, 0
    cw = src_w - src_w % 2
    ch = int(round(cw / target / 2)) * 2
    ch = min(ch, src_h - src_h % 2)
    cy = 0.5 * subject_y + 0.5 * 0.5
    y = int(round(min(max(cy * src_h - ch / 2, 0), src_h - ch)))
    y = _steer(y, ch, src_h, [(b[1] * src_h, b[3] * src_h) for b in avoid])
    return cw, ch, 0, y - y % 2


def _proxy_key(clip: Clip, plan: EditPlan, w: int, h: int, crf: int = PREVIEW_PROXY_CRF) -> str:
    src = clip.source
    raw = json.dumps([src.path, round(src.start, 4), clip.duration_frames, round(src.subject_x, 4),
                      round(src.subject_y, 4), src.avoid_boxes, round(clip.speed, 4), w, h, plan.fps, PREP_VERSION,
                      *([f"crf{crf}"] if crf != PREVIEW_PROXY_CRF else [])])  # preview proxies keep their keys
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def prep_clip(clip: Clip, plan: EditPlan, public_dir: Path, src_dims: dict[str, tuple[int, int]],
              scale: float = 1.0, cache_dir: Path | None = None) -> Path:
    """Frame-exact CFR proxy for one clip. `scale` < 1 makes preview proxies (Remotion upscales them);
    `cache_dir` reuses identical proxies across versions of an edit (content-keyed hard links)."""
    out = public_dir / clip.src
    out.parent.mkdir(parents=True, exist_ok=True)
    ow = max(2, int(round(plan.width * scale / 2)) * 2)
    oh = max(2, int(round(plan.height * scale / 2)) * 2)
    crf = proxy_crf(scale)
    cached = cache_dir / f"{_proxy_key(clip, plan, ow, oh, crf)}.mp4" if cache_dir else None
    if cached is not None and cached.exists():
        out.unlink(missing_ok=True)
        os.link(cached, out)
        return out
    sw, sh = src_dims[clip.source.path]
    cw, ch, x, y = crop_box(sw, sh, plan.width, plan.height, clip.source.subject_x, clip.source.subject_y,
                              clip.source.avoid_boxes)
    # Slow motion: stretch timestamps, then blend neighbouring frames up to the output rate (cheap, no
    # motion estimation; smooth enough for the 0.5-0.7x "aura" holds the styles use).
    retime = (
        f"setpts=(PTS-STARTPTS)/{clip.speed:.4f},minterpolate=fps={plan.fps}:mi_mode=blend,"
        if clip.speed < 0.999 else ""
    )
    vf = (
        f"crop={cw}:{ch}:{x}:{y},scale={ow}:{oh}:flags=lanczos,setsar=1,"
        f"{retime}fps={plan.fps},tpad=stop_mode=clone:stop_duration=2"
    )
    ffmpeg(
        [
            "-ss", f"{clip.source.start:.4f}",
            "-i", clip.source.path,
            "-vf", vf,
            "-frames:v", str(clip.duration_frames + 3),  # a few spare frames; Remotion trims exactly
            "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-g", "15", "-threads", "2",
            str(out),
        ]
    )
    if cached is not None:
        cached.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(out, cached)
        except FileExistsError:
            pass
    return out


def prep_audio(plan: EditPlan, public_dir: Path, mix_cache_dir: Path | None = None) -> Path:
    out = public_dir / plan.audio.src
    out.parent.mkdir(parents=True, exist_ok=True)
    if plan.audio.mix is not None:  # v3 audio timeline: music edit + dialogue + SFX, mastered (mixer.py)
        from .config import get_settings
        from .mixer import render_mix

        return render_mix(plan.audio.mix, fps=plan.fps, duration_frames=plan.duration_frames, out_wav=out,
                          cache_dir=mix_cache_dir or get_settings().work_dir / "cache" / "audio")
    dur = plan.duration_frames / plan.fps
    fade = plan.audio.fade_out_frames / plan.fps
    ffmpeg(
        [
            "-ss", f"{plan.audio.start:.4f}",
            "-i", plan.audio.source_path,
            "-t", f"{dur:.4f}",
            "-af", f"afade=t=out:st={max(0.0, dur - fade):.4f}:d={fade:.4f}",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            str(out),
        ]
    )
    return out


def stage_card_images(plan: EditPlan, public_dir: Path) -> None:
    """Copy every image card's source file (a sketch still) to its path in the job's public dir. A card whose
    file is missing is dropped (the render never waits on an image that isn't there)."""
    import shutil

    keep = []
    for c in plan.cards:
        if c.kind == "image" or c.path:
            src = Path(c.path) if c.path else None
            if not c.src or src is None or not src.exists():
                log.warning("image card at %d: %s missing, card dropped", c.from_frame, c.path or "(no path)")
                continue
            dst = Path(public_dir) / c.src
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                shutil.copy2(src, dst)
        keep.append(c)
    plan.cards = keep


def prep_all(plan: EditPlan, public_dir: Path, scale: float = 1.0, cache_dir: Path | None = None) -> None:
    public_dir.mkdir(parents=True, exist_ok=True)
    if any(t.matte for t in plan.texts):  # words behind the subject: their per-frame masks (behind.py)
        from .behind import stage_masks

        stage_masks(plan, public_dir)
    stage_card_images(plan, public_dir)
    if plan.version >= 3:
        _prep_all_v3(plan, public_dir, scale, cache_dir)
        return
    dims = {}
    for c in plan.clips:
        if c.source.path not in dims:
            info = probe_video(Path(c.source.path))
            dims[c.source.path] = (info.width, info.height)
    with ThreadPoolExecutor(max_workers=PREP_WORKERS) as pool:
        futures = [pool.submit(prep_clip, c, plan, public_dir, dims, scale, cache_dir) for c in plan.clips]
        futures.append(pool.submit(prep_audio, plan, public_dir))
        for f in futures:
            f.result()


def _prep_all_v3(plan: EditPlan, public_dir: Path, scale: float, cache_dir: Path | None) -> None:
    """v3 plans: every clip through the per-frame renderer (tracking crops, layouts, speed ramps, motion
    blur, optical-flow slow motion). At most PREP_WORKERS clips at once, each encoder with 2 threads, and
    OpenCV's own thread pool capped at 2 for the duration (shared 10-core Mac)."""
    import cv2

    from .cliprender import render_clip

    prev = cv2.getNumThreads()
    cv2.setNumThreads(2)
    try:
        with ThreadPoolExecutor(max_workers=PREP_WORKERS) as pool:
            futures = [pool.submit(render_clip, c, plan, public_dir / c.src, scale=scale, cache_dir=cache_dir)
                       for c in plan.clips]
            futures.append(pool.submit(prep_audio, plan, public_dir))
            for f in futures:
                f.result()
    finally:
        cv2.setNumThreads(prev)

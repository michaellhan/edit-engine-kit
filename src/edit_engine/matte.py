"""Person matte: per-frame foreground-person segmentation from Apple Vision, for compositing.

`person_matte(src, start, end)` returns a (frames, H, W) uint8 matte (255 = person) sampled like a clip proxy
(`-ss start -i src -vf fps=30`, frame k at start + k/fps), so matte k lines up with proxy frame k. It runs
`tools/vision_matte/main.swift` (VNGeneratePersonSegmentationRequest on the Neural Engine; no model download,
no torch), compiled on demand with `swiftc -O` into work/bin/vision_matte-macos14 (deployment target macOS 14, so
the one binary also runs on the Mac mini, which is on an older macOS than this Mac and gets work/bin synced up). Raw Vision output is cached in
work/cache/matte/ per source identity (path, size, mtime) + span + fps + quality + max side; smoothing is applied
after the cache, so changing it never re-runs Vision.

Quality levels (per segmented source frame, 1424x1072 source, quiet machine; 2-3x slower when the Mac is busy):
  fast      256x192 native, BINARY (0/255 only, stair-stepped edges, fingers merge): ~5 ms, feather before use
  balanced  512x384 native, soft alpha edges, ~13-15 ms (default; 10 s at 30 fps in ~3.5 s)
  accurate  2016x1512 native, cleanest edges and the closest fit, ~50 ms (10 s in ~13 s)
The tool itself peaks at 60-130 MB and uses ~1-4 s of CPU per 10 s span (the work runs on the Neural Engine).
Vision's mask has its own fixed 4:3 aspect; the Swift tool resamples it to the source's aspect, long side =
min(native long side, source long side, max_side).

What it gets wrong (seen on real footage): it segments every person as one mask, with no instances (a referee in
front of Ali takes the matte); it misses small figures (Honnold on El Cap, ~1% of the frame: nothing); unusual
poses (lying on a chair, the upside-down ceiling dance) drop out for runs of frames, not single frames; a raised
arm can go missing; fast hands and patterned clothes go soft or grey; a held prop (the hat rack pole) is
correctly left out.

Helpers for treatments (pure numpy/OpenCV, frames are uint8 BGR as cv2/ffmpeg give them):
  smooth_matte      temporal median-of-3 (kills one-frame flicker, keeps motion edges) and/or zero-phase EMA
  refine_matte      choke/spread (erode/dilate) + gaussian feather
  fit_matte         resize to a frame size (linear up, area down)
  mix_by_matte      a where the person is, b elsewhere: effects only on the subject or only on the background
  behind_subject    an RGBA overlay (titles) composited behind the person
  double_exposure   a second layer inside the silhouette (screen / multiply / luma / replace), background dimmed

Subject matte (`subject_matte`, the tool's `--mode subject`): Vision's subject lift
(VNGenerateForegroundInstanceMaskRequest, macOS 14), every foreground instance in one soft mask. The person request
only knows photographed people: on anime it returned 0-1.5% coverage where a character filled the shot (Demon
Slayer frames, 2026-11-29), while the subject lift cut the characters out cleanly (~15 ms a frame). Use it for drawn
footage (anime, manga, game art) and for words behind any subject; it has no quality levels and also takes
props and animals, so on live action with crowds prefer the person matte.

CLI preview: `python -m edit_engine.matte VIDEO --start S --end E [--out preview.mp4] [--layer OTHER.mp4]`
writes frame | matte | cut-out over black (or the double exposure with --layer) side by side.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from .config import REPO_ROOT, get_settings

log = logging.getLogger(__name__)

MATTE_VERSION = 1  # bump when the Swift tool's output for the same inputs changes
QUALITIES = ("fast", "balanced", "accurate")
MODES = ("person", "subject")
SWIFT_SRC = REPO_ROOT / "tools" / "vision_matte" / "main.swift"
# Built for the oldest macOS we run on, not the build machine's: work/bin goes up to the Mac mini (remotejob.UP_WORK),
# and a binary built on macOS 27 died there (26.7) with "Symbol not found ... built for macOS 27.2". Vision's person
# segmentation needs macOS 12. The target is in the file name, so a binary built for another target is never reused.
MIN_MACOS = "14.0"


class MatteError(RuntimeError):
    pass


# ---------------------------------------------------------------- the Swift tool

_build_lock = threading.Lock()


def binary_path() -> Path:
    return get_settings().work_dir / "bin" / f"vision_matte-macos{MIN_MACOS.split('.')[0]}"


def available() -> bool:
    """True when the matte can be computed here (macOS with swiftc, or an already built tool)."""
    return sys.platform == "darwin" and (binary_path().exists() or shutil.which("swiftc") is not None)


def ensure_binary(src: Path = SWIFT_SRC, out: Path | None = None) -> Path:
    """The compiled tool, (re)built with `swiftc -O` when missing or older than its source."""
    out = out or binary_path()
    with _build_lock:
        if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
            return out
        if sys.platform != "darwin":
            raise MatteError("the person matte needs macOS (Apple Vision)")
        swiftc = shutil.which("swiftc")
        if not swiftc:
            raise MatteError("swiftc not found: install the Xcode command line tools (xcode-select --install)")
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp")
        target = f"{platform.machine()}-apple-macos{MIN_MACOS}"
        proc = subprocess.run([swiftc, "-O", "-suppress-warnings", "-target", target, "-o", str(tmp), str(src)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            tmp.unlink(missing_ok=True)
            raise MatteError(f"swiftc failed:\n{proc.stderr[-3000:]}")
        os.replace(tmp, out)  # atomic: a parallel build or run never sees half a binary
        log.info("built %s", out)
        return out


# ---------------------------------------------------------------- cache + run

def cache_key(src: Path, start: float, end: float, fps: float, quality: str, max_side: int | None,
              mode: str = "person") -> str:
    st = Path(src).stat()
    parts = [MATTE_VERSION, str(Path(src).resolve()), st.st_size, st.st_mtime_ns, round(float(start), 3),
             round(float(end), 3), round(float(fps), 4), quality, int(max_side or 0)]  # floats: 10 and 10.0 match
    if mode != "person":  # person keys stay what they were, so the existing cache stays valid
        parts.append(mode)
    return hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:20]


def default_cache_dir() -> Path:
    return get_settings().work_dir / "cache" / "matte"


def run_vision(src: Path, start: float, end: float, out: Path, *, fps: float = 30, quality: str = "balanced",
               max_side: int | None = None, timeout: float = 3600, mode: str = "person") -> dict:
    """Run the Swift tool once: writes `out` (.npy, uint8 frames x H x W) and returns its JSON summary."""
    if quality not in QUALITIES:
        raise ValueError(f"quality must be one of {QUALITIES}")
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    exe = ensure_binary()
    cmd = [str(exe), str(src), "--start", f"{start:.4f}", "--end", f"{end:.4f}", "--fps", str(fps),
           "--quality", quality, "--out", str(out)]
    if mode != "person":
        cmd += ["--mode", mode]
    if max_side:
        cmd += ["--max-side", str(int(max_side))]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise MatteError(f"vision_matte failed on {src} [{start:.2f}-{end:.2f}]: {proc.stderr.strip()[-2000:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def person_matte(src: str | Path, start: float, end: float, fps: int = 30, quality: str = "balanced", *,
                 max_side: int | None = None, size: tuple[int, int] | None = None, smooth: str | None = "median",
                 cache_dir: Path | None = None, mmap: bool = False, mode: str = "person") -> np.ndarray:
    """(frames, H, W) uint8 person matte of source [start, end) at `fps` (255 = person, 0 = background).

    Frame k is source time start + k/fps (a clip proxy's frame k). The matte covers the whole (upright) source
    frame at its aspect, long side = min(Vision's native side, the source's, `max_side`); `size=(w, h)` resizes
    it (before smoothing, so a big source never sits in memory at full size). Cached raw in `cache_dir`
    (default work/cache/matte; ~1.5 MB per frame for accurate on 1424x1072, so prefer short spans or max_side);
    `smooth` ("median", "ema", "median+ema" or None, see smooth_matte) is applied after the cache. The cache is
    read as a memory map, so the result is the only full copy; `mmap=True` with no size/smooth returns the
    read-only map itself. `mode="subject"` is subject_matte."""
    src = Path(src)
    cache_dir = Path(cache_dir) if cache_dir is not None else default_cache_dir()
    key = cache_key(src, start, end, fps, quality, max_side, mode)
    f = cache_dir / f"matte-{key}.npy"
    if not f.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f".{f.stem}.{os.getpid()}.{threading.get_ident()}.npy")
        try:
            info = run_vision(src, start, end, tmp, fps=fps, quality=quality, max_side=max_side, mode=mode)
            os.replace(tmp, f)
        finally:
            tmp.unlink(missing_ok=True)
        f.with_suffix(".json").write_text(json.dumps({"source": str(src), **info}, indent=1))
        log.info("matte %s [%.2f-%.2f] %s: %d frames %dx%d in %.1fs", src.name, start, end, quality,
                 info["frames"], info["width"], info["height"], info["elapsed"])
    m = np.load(f, mmap_mode="r")
    if size is not None:
        m = fit_matte(m, size)
    if smooth:
        return smooth_matte(m, smooth)
    return m if mmap or size is not None else np.array(m)


def subject_matte(src: str | Path, start: float, end: float, fps: int = 30, *, max_side: int | None = None,
                  size: tuple[int, int] | None = None, smooth: str | None = "median", cache_dir: Path | None = None,
                  mmap: bool = False) -> np.ndarray:
    """Like person_matte (same shape, frame alignment, cache and smoothing), but from Vision's subject lift:
    every foreground subject, drawn characters included (the person matte finds nothing on anime). Frames with
    no subject are all 0."""
    return person_matte(src, start, end, fps, "balanced", max_side=max_side, size=size, smooth=smooth,
                        cache_dir=cache_dir, mmap=mmap, mode="subject")


# ---------------------------------------------------------------- matte helpers
# Everything works frame by frame into one preallocated output, so a stack (or a read-only memmap of the cache)
# never gets float32 copies of itself: whole-stack float math on 300 HD frames peaked at 9 GB.

def _as_float(m: np.ndarray) -> np.ndarray:
    return m.astype(np.float32) / 255.0 if m.dtype == np.uint8 else m.astype(np.float32)


def _like(x: np.ndarray, dtype) -> np.ndarray:
    if dtype == np.uint8:
        return np.clip(x * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return x.astype(dtype)


def median3(m: np.ndarray) -> np.ndarray:
    """Temporal median of each frame with its neighbours (ends use themselves): a mask edge that pops for a
    single frame is removed, while a real move (present in two of three frames) is kept without lag."""
    n = len(m)
    out = np.empty(m.shape, m.dtype)
    for i in range(n):
        a, b, c = m[max(i - 1, 0)], m[i], m[min(i + 1, n - 1)]
        out[i] = np.maximum(np.minimum(a, b), np.minimum(np.maximum(a, b), c))
    return out


def ema(m: np.ndarray, alpha: float = 0.5) -> np.ndarray:
    """Zero-phase exponential smoothing over time (forward then backward pass): calmer edges, no net lag, but
    a fast move gets a soft half-step either side. alpha = weight of the current frame."""
    fwd = np.empty(m.shape, np.float16 if m.dtype == np.uint8 else np.float32)
    acc = _as_float(m[0])
    for i in range(len(m)):
        acc = alpha * _as_float(m[i]) + (1 - alpha) * acc
        fwd[i] = acc
    out = np.empty(m.shape, m.dtype)
    acc = fwd[-1].astype(np.float32)
    for i in range(len(m) - 1, -1, -1):
        acc = alpha * fwd[i].astype(np.float32) + (1 - alpha) * acc
        out[i] = _like(acc, m.dtype)
    return out


def smooth_matte(m: np.ndarray, mode: str | None = "median", alpha: float = 0.5) -> np.ndarray:
    """Temporal smoothing against edge flicker: "median" (median3), "ema", or "median+ema"."""
    if mode in (None, "", "none"):
        return m
    if mode == "median":
        return median3(m)
    if mode == "ema":
        return ema(m, alpha)
    if mode == "median+ema":
        return ema(median3(m), alpha)
    raise ValueError(f"unknown smoothing {mode!r}")


def refine_matte(m: np.ndarray, *, choke: int = 0, feather: float = 0.0) -> np.ndarray:
    """Per frame: choke (>0 erodes the silhouette by that many px, <0 spreads it) then a gaussian feather
    (sigma in px). Works on (H, W) or (N, H, W), uint8 or float; returns the same dtype."""
    if m.ndim == 3:
        out = np.empty(m.shape, m.dtype)
        for i in range(len(m)):
            out[i] = refine_matte(m[i], choke=choke, feather=feather)
        return out
    out = np.asarray(m)
    if choke:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * abs(choke) + 1, 2 * abs(choke) + 1))
        out = cv2.erode(out, k) if choke > 0 else cv2.dilate(out, k)
    if feather > 0:
        out = cv2.GaussianBlur(out, (0, 0), feather)
    return out


def fit_matte(m: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Matte (H, W) or (N, H, W) resized to size=(width, height), same dtype (linear up, area down).

    A guided filter (edges snapped to the frame) was tried here and dropped: against the accurate mask it made
    balanced/fast edges worse (patterned shirts and wallpaper bleed into the matte). For crisper edges ask
    Vision for quality="accurate" instead."""
    w, h = size
    if m.ndim == 3:
        out = np.empty((len(m), h, w), m.dtype)
        for i in range(len(m)):
            out[i] = fit_matte(m[i], size)
        return out
    interp = cv2.INTER_AREA if m.shape[1] > w else cv2.INTER_LINEAR
    return cv2.resize(np.asarray(m), (w, h), interpolation=interp)


def _per_frame(kernel, frames: np.ndarray, *others: tuple[np.ndarray, int]) -> np.ndarray:
    """kernel(frame, *extras) over (H, W, C) or (N, H, W, C) frames into one uint8 output. `others` are
    (array, ndim of one frame's version): an array with one more dimension is per frame, otherwise shared
    (mattes (H, W) or (N, H, W); layers and overlays (H, W, C) or (N, H, W, C))."""
    arrs = [(np.asarray(o), o.ndim == nd + 1) for o, nd in others]
    if frames.ndim == 3:
        if any(per for _, per in arrs):
            raise ValueError("per-frame inputs given for a single frame")
        return kernel(frames, *[o for o, _ in arrs])
    for o, per in arrs:
        if per and len(o) != len(frames):
            raise ValueError(f"{len(o)} per-frame inputs for {len(frames)} frames")
    out = np.empty(frames.shape, np.uint8)
    for i in range(len(frames)):
        out[i] = kernel(frames[i], *[o[i] if per else o for o, per in arrs])
    return out


def _alpha(matte: np.ndarray, frame: np.ndarray) -> np.ndarray:
    if matte.shape != frame.shape[:2]:
        raise ValueError(f"matte {matte.shape} does not match frame {frame.shape}; fit_matte it first")
    return _as_float(matte)[..., None]


def _mix1(a: np.ndarray, b: np.ndarray, matte: np.ndarray) -> np.ndarray:
    al = _alpha(matte, a)
    return np.clip(b + (a.astype(np.float32) - b) * al + 0.5, 0, 255).astype(np.uint8)


def mix_by_matte(a: np.ndarray, b: np.ndarray, matte: np.ndarray) -> np.ndarray:
    """`a` where the person is, `b` elsewhere (uint8 frames, same shape; (H, W, 3) or (N, H, W, 3), `b` and the
    matte shared or per frame). Effect only on the subject: mix_by_matte(effect(f), f, m); only on the
    background: mix_by_matte(f, effect(f), m)."""
    return _per_frame(_mix1, a, (b, 3), (matte, 2))


def _behind1(base: np.ndarray, overlay: np.ndarray, matte: np.ndarray) -> np.ndarray:
    oa = overlay[..., 3:4].astype(np.float32) / 255.0
    over = base * (1.0 - oa) + overlay[..., :3] * oa
    return _mix1(base, over, matte)


def behind_subject(base: np.ndarray, overlay_rgba: np.ndarray, matte: np.ndarray) -> np.ndarray:
    """An RGBA overlay (BGRA order, e.g. a title) composited over `base` but behind the person: the text sits
    behind the head. Frames (H, W, 3) or (N, H, W, 3); overlay and matte shared or per frame."""
    return _per_frame(_behind1, base, (overlay_rgba, 3), (matte, 2))


def _blend(b: np.ndarray, lay: np.ndarray, mode: str, shade: float) -> np.ndarray:
    if mode == "screen":
        return 1.0 - (1.0 - b) * (1.0 - lay)
    if mode == "multiply":
        return b * lay
    if mode == "lighten":
        return np.maximum(b, lay)
    if mode == "replace":
        return lay
    if mode == "luma":  # the layer, shaded by the person's own tones (face stays legible, layer dominates)
        y = b @ np.array([0.114, 0.587, 0.299], np.float32)  # BGR luma
        return lay * (shade + (1.0 - shade) * y[..., None])
    raise ValueError(f"unknown blend {mode!r}")


BG_MODES = ("dim", "color", "layer", "keep")


def double_exposure(base: np.ndarray, layer: np.ndarray, matte: np.ndarray, *, mode: str = "screen",
                    opacity: float = 1.0, shade: float = 0.45, bg: str = "dim", bg_amount: float = 0.6,
                    bg_color: tuple[int, int, int] = (0, 0, 0)) -> np.ndarray:
    """Double exposure: `layer` (memories) seen inside the person's silhouette in `base`.

    Inside: blend(base, layer) by `mode` (screen | multiply | lighten | luma | replace), mixed in at `opacity`.
    Outside: bg = "dim" (base darkened by bg_amount), "color" (bg_color, BGR), "layer" (the layer, darkened by
    bg_amount, so it continues past the edge), or "keep". uint8 BGR frames, (H, W, 3) or (N, H, W, 3); layer and
    matte shared or per frame; the matte fitted to the frames (fit_matte) and ideally feathered (refine_matte)."""
    _blend(np.zeros((1, 3), np.float32), np.zeros((1, 3), np.float32), mode, shade)  # reject a bad mode up front
    if bg not in BG_MODES:
        raise ValueError(f"unknown bg {bg!r}")
    color = np.array(bg_color, np.float32) / 255.0

    def one(base1, layer1, matte1):
        al = _alpha(matte1, base1)
        b = base1.astype(np.float32) / 255.0
        lay = layer1.astype(np.float32) / 255.0
        inside = b + opacity * (_blend(b, lay, mode, shade) - b)
        outside = {"dim": lambda: b * (1.0 - bg_amount), "color": lambda: color,
                   "layer": lambda: lay * (1.0 - bg_amount), "keep": lambda: b}[bg]()
        return np.clip((outside + (inside - outside) * al) * 255.0 + 0.5, 0, 255).astype(np.uint8)

    return _per_frame(one, base, (layer, 3), (matte, 2))


# ---------------------------------------------------------------- preview CLI

def iter_frames(path: Path, start: float, n: int, fps: float, size: tuple[int, int]):
    """Yield exactly n BGR frames of `path` from `start` at `fps`, scaled to size, sampled like a proxy (and like
    the matte); a source that ends early repeats its last frame (black if it had none)."""
    w, h = size
    nbytes = w * h * 3
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-threads", "2", "-ss", f"{max(0.0, start):.4f}",
           "-i", str(path), "-frames:v", str(n), "-an", "-sn",
           "-vf", f"fps={fps},scale={w}:{h}:flags=area,format=bgr24", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    last = np.zeros((h, w, 3), np.uint8)
    k = 0
    try:
        while k < n:
            buf = proc.stdout.read(nbytes)
            if len(buf) < nbytes:
                break
            last = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            k += 1
            yield last
    finally:
        proc.stdout.close()
        proc.wait()
    for _ in range(n - k):
        yield last


def write_preview(video: Path, start: float, end: float, out: Path, *, fps: int = 30, quality: str = "balanced",
                  height: int = 480, layer: Path | None = None, layer_start: float = 0.0,
                  mode: str = "screen", smooth: str | None = "median", matte_mode: str = "person") -> dict:
    """frame | matte | cut-out over black (or | double exposure with `layer`) side by side, as an H.264 mp4.
    Streams frame by frame; the matte is fitted to the preview size before smoothing (small in memory)."""
    t0 = time.time()
    raw = person_matte(video, start, end, fps, quality, smooth=None, mmap=True, mode=matte_mode)
    t_matte = time.time() - t0
    n, mh, mw = raw.shape
    h = height // 2 * 2
    w = int(round(h * mw / mh / 2)) * 2
    mm = refine_matte(smooth_matte(fit_matte(raw, (w, h)), smooth), feather=1.0)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{3 * w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    layers = iter_frames(layer, layer_start, n, fps, (w, h)) if layer is not None else None
    black = np.zeros((h, w, 3), np.uint8)
    try:
        for i, frame in enumerate(iter_frames(video, start, n, fps, (w, h))):
            if layers is not None:
                right = double_exposure(frame, next(layers), mm[i], mode=mode, bg="dim", bg_amount=0.75)
            else:
                right = mix_by_matte(frame, black, mm[i])
            enc.stdin.write(np.hstack([frame, np.repeat(mm[i][..., None], 3, axis=-1), right]).tobytes())
    finally:
        enc.stdin.close()
        enc.wait()
    if enc.returncode != 0:
        raise MatteError(f"ffmpeg failed writing {out}")
    return {"out": str(out), "frames": n, "matte_size": [mw, mh], "matte_seconds": round(t_matte, 2),
            "total_seconds": round(time.time() - t0, 2)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.matte", description=__doc__.split("\n")[0])
    ap.add_argument("video", type=Path)
    ap.add_argument("--start", type=float, required=True)
    ap.add_argument("--end", type=float, required=True)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--quality", choices=QUALITIES, default="balanced")
    ap.add_argument("--smooth", default="median", help="median | ema | median+ema | none")
    ap.add_argument("--subject", action="store_true", help="subject lift instead of the person matte (anime)")
    ap.add_argument("--out", type=Path, help="preview mp4 (default output/matte/<video>-<start>.mp4)")
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--layer", type=Path, help="a second video to show inside the silhouette (double exposure)")
    ap.add_argument("--layer-start", type=float, default=0.0)
    ap.add_argument("--mode", default="screen", help="double exposure blend: screen | multiply | lighten | luma | replace")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out = a.out or get_settings().output_dir / "matte" / f"{a.video.stem}-{a.start:g}-{a.quality}.mp4"
    res = write_preview(a.video, a.start, a.end, out, fps=a.fps, quality=a.quality, height=a.height,
                        layer=a.layer, layer_start=a.layer_start, mode=a.mode,
                        smooth=None if a.smooth == "none" else a.smooth,
                        matte_mode="subject" if a.subject else "person")
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

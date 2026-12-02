"""Per-proxy pixel treatments for the avant techniques.

Each treatment streams one proxy (frame-exact CFR mp4 in the job's public dir) through a processor and writes
a new proxy with exactly the same frame count. Every per-frame decision (envelopes, stamp frames, scroll
steps) is computed by the compiler from the beat grid and handed in; processors only execute. Outputs are
encoded with a short GOP so Remotion's <Freeze> lookups (time remaps, panels) seek cheaply.

Processors are deterministic for the same input file and treatment.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections import deque
from collections.abc import Iterable, Iterator
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field

from ..media import MediaError, probe_video, require_binary

TREAT_VERSION = 1
KIND_VERSIONS = {"glyphs": 4, "blueprint": 3}  # bump a processor's entry when its output changes (re-runs only that kind)
GOP = 6  # keyframe every 6 frames: random access for <Freeze> costs at most 5 decoded frames


class Treatment(BaseModel):
    """One processor run: `src` -> `out` (paths relative to the public dir)."""

    kind: str
    src: str
    out: str
    params: dict[str, float | str] = Field(default_factory=dict)
    env: list[float] = Field(default_factory=list)  # per proxy frame, 0..1 (meaning depends on kind)
    aux: list[float] = Field(default_factory=list)  # a second per-frame curve (ghost: gain multiplier)
    marks: list[int] = Field(default_factory=list)  # proxy frames (trails: stamps; glyphs: scroll steps)
    text: str = ""  # glyphs: the character stream

    def key(self, src_path: Path) -> str:
        st = src_path.stat()
        ver = [KIND_VERSIONS[self.kind]] if self.kind in KIND_VERSIONS else []
        payload = json.dumps([TREAT_VERSION, self.model_dump(exclude={"out"}), st.st_size, st.st_mtime_ns, *ver],
                             sort_keys=True)
        return hashlib.sha1(payload.encode()).hexdigest()[:16]


# --- streamed IO ---------------------------------------------------------------------------------------------

def read_frames(path: Path, w: int, h: int) -> Iterator[np.ndarray]:
    cmd = [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-i", str(path),
           "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    size = w * h * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=size * 2)
    assert proc.stdout is not None
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:  # a reader abandoned early (datamosh's source, a looping fill) stops ffmpeg quietly
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.wait()


class Writer:
    def __init__(self, path: Path, w: int, h: int, fps: int, crf: int = 16):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.tmp = path, path.with_name(path.stem + ".part.mp4")
        cmd = [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
               "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
               "-preset", "veryfast", "-crf", str(crf), "-g", str(GOP), "-bf", "0", "-pix_fmt", "yuv420p",
               "-threads", "2", "-an", str(self.tmp)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        self.n = 0

    def write(self, frame: np.ndarray) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(np.ascontiguousarray(frame, dtype=np.uint8).tobytes())
        self.n += 1

    def close(self) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        if self.proc.wait() != 0:
            raise MediaError(f"ffmpeg failed writing {self.tmp}")
        self.tmp.replace(self.path)


def frame_count(path: Path) -> int:
    out = subprocess.run([require_binary("ffprobe"), "-v", "error", "-count_frames", "-select_streams", "v:0",
                          "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return int(out.split(",")[0])


def regop(src: Path, out: Path, fps: int) -> None:
    """Re-encode a proxy with a short GOP (same frames) for cheap random access."""
    info = probe_video(src)
    wr = Writer(out, info.width, info.height, fps, crf=15)
    for f in read_frames(src, info.width, info.height):
        wr.write(f)
    wr.close()


# --- helpers ---------------------------------------------------------------------------------------------

def hex_bgr(s: str) -> np.ndarray:
    s = s.lstrip("#")
    r, g, b = (int(s[i:i + 2], 16) for i in (0, 2, 4))
    return np.array([b, g, r], np.float32)


def _at(curve: list[float], i: int, dflt: float) -> float:
    if not curve:
        return dflt
    return float(curve[min(max(i, 0), len(curve) - 1)])


def _p(t: Treatment, key: str, dflt):
    v = t.params.get(key, dflt)
    return type(dflt)(v) if not isinstance(dflt, str) else str(v)


# --- processors ------------------------------------------------------------------------------------------
# Signature: (frames, w, h, n, treatment, public_dir) -> iterator of n output frames.

def ghost(frames: Iterable[np.ndarray], w, h, n, t: Treatment, public: Path) -> Iterator[np.ndarray]:
    """Only motion exists: |frame - frame[i - delay]| as cold phosphor with persistence and bloom.
    env = real-image mix (0 pure ghost .. 1 untouched); aux = gain multiplier (the swell before a drop)."""
    delay = max(1, _p(t, "delay", 2))
    thr = _p(t, "threshold", 9.0)
    gain = _p(t, "gain", 3.2)
    decay = _p(t, "decay", 0.82)
    bloom = _p(t, "bloom", 0.7)
    ambient = _p(t, "ambient", 0.05)
    core = _p(t, "core", 0.7)
    tint = hex_bgr(_p(t, "tint", "#9fe8ff")) / 255.0
    sigma = max(1.0, w * 0.012)
    hist: deque[np.ndarray] = deque(maxlen=delay + 1)
    acc = np.zeros((h, w), np.float32)
    for i, fr in enumerate(frames):
        f = fr.astype(np.float32)
        hist.append(f)
        past = hist[0]
        diff = np.abs(f - past).max(axis=2)
        g = gain * _at(t.aux, i, 1.0)
        m = np.clip((diff - thr) * (g / 255.0), 0.0, 1.0)
        np.maximum(m, acc * decay, out=acc)
        lum = acc + bloom * cv2.GaussianBlur(acc, (0, 0), sigma)
        hot = np.clip((lum - core) / max(1e-3, 1 - core), 0, 1)[..., None]
        col = np.clip(lum, 0, 1.4)[..., None] * tint[None, None, :] * 255.0
        out = col + hot * (255.0 - col) + ambient * f
        r = _at(t.env, i, 0.0)
        if r > 0:
            out = out * (1 - r) + f * r
        yield np.clip(out, 0, 255).astype(np.uint8)


def trails(frames, w, h, n, t: Treatment, public: Path):
    """Chronophotography: frames captured at `marks` (beat-quantised) are composited onto every later frame
    (lighten for dark scenes, darken for bright ones), older stamps weaker."""
    keep = max(1, _p(t, "keep", 5))
    decay = _p(t, "decay", 0.72)
    strength = _p(t, "strength", 1.0)
    mode = _p(t, "mode", "auto")
    marks = set(t.marks)
    stamps: deque[np.ndarray] = deque(maxlen=keep)
    for i, fr in enumerate(frames):
        if mode == "auto":
            mode = "darken" if float(fr.mean()) > 150 else "lighten"
        out = fr.astype(np.float32)
        for age, s in enumerate(reversed(stamps)):
            wgt = strength * decay ** age
            blend = np.maximum(out, s) if mode == "lighten" else np.minimum(out, s)
            out += wgt * (blend - out)
        if i in marks:
            stamps.append(fr.astype(np.float32))
        yield np.clip(out, 0, 255).astype(np.uint8)


def _slit_shape(name: str, u: np.ndarray, i: int, cycles: float, speed: float) -> np.ndarray:
    if name == "up":
        return 1 - u
    if name == "center":
        return np.abs(2 * u - 1)
    if name == "edges":
        return 1 - np.abs(2 * u - 1)
    if name == "wave":
        return 0.5 + 0.5 * np.sin(2 * np.pi * (cycles * u - speed * i))
    return u  # "down": bottom rows are oldest


def slitscan(frames, w, h, n, t: Treatment, public: Path):
    """Time displacement: each row (axis y) or column (axis x) shows the frame from d frames ago, d = maxDelay
    x env[i] x shape(position). env is planner-computed (bass envelope), so kicks bend time."""
    D = max(1, _p(t, "maxDelay", 24))
    shape = _p(t, "shape", "down")
    axis = _p(t, "axis", "y")
    cycles = _p(t, "cycles", 1.5)
    speed = _p(t, "speed", 0.03)
    ring = np.zeros((D + 1, h, w, 3), np.uint8)
    rows = np.arange(h)
    cols = np.arange(w)
    for i, fr in enumerate(frames):
        ring[i % (D + 1)] = fr
        L = h if axis == "y" else w
        u = (np.arange(L) + 0.5) / L
        d = np.rint(D * _at(t.env, i, 1.0) * _slit_shape(shape, u, i, cycles, speed)).astype(np.int64)
        d = np.clip(d, 0, min(i, D))
        idx = (i - d) % (D + 1)
        if axis == "y":
            yield ring[idx, rows]
        else:
            yield ring[idx[None, :], rows[:, None], cols[None, :]]


def _gray_small(fr: np.ndarray, k: float) -> np.ndarray:
    g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (0, 0), fx=k, fy=k, interpolation=cv2.INTER_AREA)


def datamosh(frames, w, h, n, t: Treatment, public: Path):
    """Synthetic datamosh: from proxy frame `start` for `frames` frames, the previous shot's last frame is
    carried along the incoming shot's optical flow (amplified), so the new motion drags the old pixels; the
    true image bleeds back in on an eased curve."""
    start = int(_p(t, "start", 0))
    N = max(2, int(_p(t, "frames", 18)))
    amp = _p(t, "amplify", 1.8)
    power = _p(t, "power", 2.2)
    leak = _p(t, "leak", 0.015)
    k = _p(t, "flowScale", 0.25)
    src = _p(t, "fromSrc", "")
    first: np.ndarray | None = None
    if src:
        info = probe_video(public / src)
        want = int(_p(t, "fromFrame", -1))
        last = None
        for j, f in enumerate(read_frames(public / src, info.width, info.height)):
            last = f
            if j == want:
                break
        if last is not None:
            first = cv2.resize(last, (w, h)) if last.shape[:2] != (h, w) else last.copy()
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    cur: np.ndarray | None = None
    prev_small: np.ndarray | None = None
    for i, fr in enumerate(frames):
        small = _gray_small(fr, k)
        if i < start or i >= start + N:
            out = fr
        elif i == start or cur is None:
            cur = (first if first is not None else fr).astype(np.float32)
            out = cur
        else:
            assert prev_small is not None
            flow = cv2.calcOpticalFlowFarneback(small, prev_small, None, 0.5, 3, 15, 3, 5, 1.2, 0)
            fl = cv2.resize(flow, (w, h), interpolation=cv2.INTER_LINEAR) * (amp / k)
            cur = cv2.remap(cur, gx + fl[..., 0], gy + fl[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            b = min(1.0, leak + ((i - start) / (N - 1)) ** power)
            cur = cur * (1 - b) + fr.astype(np.float32) * b
            out = cur
        prev_small = small
        yield np.clip(out, 0, 255).astype(np.uint8)


_BAYER8 = (np.array([
    [0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26], [12, 44, 4, 36, 14, 46, 6, 38],
    [60, 28, 52, 20, 62, 30, 54, 22], [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21]], np.float32) + 0.5) / 64.0


def dither(frames, w, h, n, t: Treatment, public: Path):
    """Propaganda print: ordered (Bayer) dither in two inks; env = development 0..1: tone levels climb from
    levelsMin to levelsMax and above `photo` the continuous-tone colour image fades in."""
    cell = max(1, int(_p(t, "cell", 4)))
    ink = hex_bgr(_p(t, "ink", "#151311"))
    paper = hex_bgr(_p(t, "paper", "#ebe3d1"))
    lmin = _p(t, "levelsMin", 2.0)
    lmax = _p(t, "levelsMax", 7.0)
    contrast = _p(t, "contrast", 1.35)
    photo = _p(t, "photo", 0.88)
    sw, sh = -(-w // cell), -(-h // cell)
    bayer = np.tile(_BAYER8, (-(-sh // 8), -(-sw // 8)))[:sh, :sw]
    for i, fr in enumerate(frames):
        e = _at(t.env, i, 0.0)
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        g = np.clip((g - 0.5) * contrast + 0.5, 0, 1)
        small = cv2.resize(g, (sw, sh), interpolation=cv2.INTER_AREA)
        L = max(2, int(round(lmin + (lmax - lmin) * min(1.0, e / max(photo, 1e-3)))))
        q = np.clip(np.floor(small * (L - 1) + bayer) / (L - 1), 0, 1)
        up = np.repeat(np.repeat(q, cell, axis=0), cell, axis=1)[:h, :w]
        out = ink[None, None, :] + (paper - ink)[None, None, :] * up[..., None]
        m = float(np.clip((e - photo) / max(1e-3, 1 - photo), 0, 1))
        if m > 0:
            out = out * (1 - m) + fr.astype(np.float32) * m
        yield np.clip(out, 0, 255).astype(np.uint8)


def _sort_kernel():
    from numba import njit

    @njit(cache=True)
    def sort_cols(img, luma, thr, up):  # pragma: no cover - compiled
        h, w = luma.shape
        out = img.copy()
        for x in range(w):
            y = 0
            while y < h:
                if luma[y, x] >= thr:
                    y0 = y
                    while y < h and luma[y, x] >= thr:
                        y += 1
                    m = y - y0
                    if m > 1:
                        idx = np.argsort(luma[y0:y, x])
                        for k in range(m):
                            src = idx[m - 1 - k] if up else idx[k]
                            for c in range(3):
                                out[y0 + k, x, c] = img[y0 + src, x, c]
                else:
                    y += 1
        return out

    return sort_cols


_SORT = None


def pixelsort(frames, w, h, n, t: Treatment, public: Path):
    """Pixel rapture: in every column, spans brighter than a threshold are sorted by brightness (brightest
    up), so light streams upward. env 0..1 lowers the threshold from `hi` to `lo`."""
    global _SORT
    if _SORT is None:
        _SORT = _sort_kernel()
    lo = _p(t, "lo", 0.28)
    hi = _p(t, "hi", 0.9)
    up = _p(t, "direction", "up") == "up"
    for i, fr in enumerate(frames):
        e = _at(t.env, i, 1.0)
        if e <= 0:
            yield fr
            continue
        luma = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        thr = hi - (hi - lo) * e
        yield _SORT(np.ascontiguousarray(fr), luma, np.float32(thr), up)


_FONTS = {"duplex": cv2.FONT_HERSHEY_DUPLEX, "simplex": cv2.FONT_HERSHEY_SIMPLEX,
          "plain": cv2.FONT_HERSHEY_PLAIN, "complex": cv2.FONT_HERSHEY_COMPLEX, "triplex": cv2.FONT_HERSHEY_TRIPLEX}


def glyph_atlas(chars: str, cw: int, ch: int, font: str = "duplex") -> dict[str, np.ndarray]:
    """Each character rendered white-on-black at 4x and area-downsampled into a cw x ch float tile (0..1)."""
    face = _FONTS.get(font, cv2.FONT_HERSHEY_DUPLEX)
    S = 4
    out = {}
    for c in sorted(set(chars)):
        big = np.zeros((ch * S, cw * S), np.uint8)
        scale = cv2.getFontScaleFromHeight(face, int(ch * S * 0.62), 2)
        (tw, th), base = cv2.getTextSize(c, face, scale, 2)
        x = (cw * S - tw) // 2
        y = (ch * S + th) // 2
        cv2.putText(big, c, (x, y), face, scale, 255, max(2, S), cv2.LINE_AA)
        out[c] = cv2.resize(big, (cw, ch), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    return out


def glyphs(frames, w, h, n, t: Treatment, public: Path):
    """Words become the face: the picture rebuilt from the characters of `text`, in reading order, each glyph
    coloured and lit by its cell of the image. The stream scrolls one character at each mark (beat); env
    mixes back to the photograph. Cell luma is locally equalised (`eq` = CLAHE clip) so a light face on a light
    wall still separates, and `spot` lights the wall from the largest face (YuNet, when the model is present):
    the words fall into darkness away from the head, so the face is what emerges from the text."""
    cw = int(_p(t, "cellW", 16))
    ch = int(_p(t, "cellH", 26))
    gain = _p(t, "gain", 3.0)
    ground = _p(t, "ground", 0.16)  # each cell's colour behind its glyph, so the figure reads at a glance
    mono = _p(t, "color", "image")
    text = "".join(c for c in (t.text or "SIGNAL").upper() if c.isprintable()) or "SIGNAL"
    atlas = glyph_atlas(text, cw, ch, _p(t, "font", "duplex"))
    order = sorted(atlas)
    lut = {c: k for k, c in enumerate(order)}
    tiles = np.stack([atlas[c] for c in order])  # (K, ch, cw)
    stream = np.array([lut[c] for c in text], np.int64)
    C, R = -(-w // cw), -(-h // ch)
    base = np.arange(R * C)
    marks = sorted(t.marks)
    tint = None if mono == "image" else hex_bgr(mono)
    eq = _p(t, "eq", 3.0)
    clahe = cv2.createCLAHE(eq, (4, 4)) if eq > 0 else None
    spot = _p(t, "spot", 0.0)
    det = None
    if spot > 0:
        from ..tracking import yunet_detector

        det = yunet_detector()
    yn, xn = ((np.mgrid[0:R, 0:C] + 0.5) / np.array([R, C])[:, None, None]).astype(np.float32)
    face = None  # smoothed (cx, cy, fw, fh), normalised
    for i, fr in enumerate(frames):
        scroll = sum(1 for m in marks if m <= i)
        idx = stream[(base + scroll) % len(stream)].reshape(R, C)
        small = cv2.resize(fr, (C, R), interpolation=cv2.INTER_AREA).astype(np.float32)
        if clahe is not None:
            le = cv2.resize(clahe.apply(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)), (C, R), interpolation=cv2.INTER_AREA)
            lo, hi = float(np.percentile(le, 2)), float(np.percentile(le, 98))
            raw = small.mean(axis=2) / 255.0
            k = min(1.0, (hi - lo) / 64.0)  # a flat frame has nothing to stretch: keep its own luma
            le = k * np.clip((le.astype(np.float32) - lo) / max(hi - lo, 1.0), 0, 1) + (1 - k) * raw
            small = small / np.maximum(raw[..., None] * 255.0, 1.0) * (le[..., None] * 255.0)
        if det is not None and i % 4 == 0:
            sc = 540 / w
            f = det(cv2.resize(fr, (540, int(round(h * sc)))))
            if len(f):
                x, y, fw, fh = (f[int(np.argmax(f[:, 2] * f[:, 3])), :4] / sc).tolist()
                new = np.array([(x + fw / 2) / w, (y + fh / 2) / h, fw / w, fh / h], np.float32)
                face = new if face is None else face + 0.5 * (new - face)
        if face is not None:  # head and shoulders lit, the rest of the wall dims to 1 - spot
            cx, cy, fw, fh = face.tolist()
            d2 = ((xn - cx) / (0.85 * fw)) ** 2 + ((yn - cy - 0.25 * fh) / (1.1 * fh)) ** 2
            small = small * ((1 - spot) + spot * np.exp(-0.5 * d2))[..., None]
        if tint is not None:
            lum = small.mean(axis=2, keepdims=True) / 255.0
            small = lum * tint[None, None, :]
        g = tiles[idx]  # (R, C, ch, cw)
        img = (g[..., None] * gain + ground) * small[:, :, None, None, :]  # (R, C, ch, cw, 3)
        img = img.transpose(0, 2, 1, 3, 4).reshape(R * ch, C * cw, 3)[:h, :w]
        m = _at(t.env, i, 0.0)
        if m > 0:
            img = img * (1 - m) + fr.astype(np.float32) * m
        yield np.clip(img, 0, 255).astype(np.uint8)


def blueprint(frames, w, h, n, t: Treatment, public: Path):
    """Everything is a schematic: Canny edges as glowing linework on blueprint blue over a drafting grid.
    env = colour return (0 drawing .. 1 photograph)."""
    paper = hex_bgr(_p(t, "paper", "#0d3a8a"))
    ink = hex_bgr(_p(t, "ink", "#eef5ff"))
    lo, hi = _p(t, "lo", 30.0), _p(t, "hi", 90.0)
    grid = int(_p(t, "grid", 54))
    glow = _p(t, "glow", 0.55)
    tone = _p(t, "tone", 0.12)  # a whisper of the image's tone so masses read
    k = max(1, int(round(w / 540)))  # line weight scales with resolution
    clahe = _p(t, "clahe", 2.5)  # local contrast first, so soft faces draw (eyes, glasses, mouth), not just the coat
    eq = cv2.createCLAHE(clahe, (8, 8)) if clahe > 0 else None
    density = _p(t, "density", 0.035)  # most of the frame that may be line; busy texture (terrain, foliage) raises
    gain = None                      # the thresholds, set once from the clip's first frame so lines never flicker
    gl = np.zeros((h, w), np.float32)
    if grid > 0:
        gl[::grid, :] = 0.13
        gl[:, ::grid] = 0.13
        gl[::grid * 5, :] = 0.26
        gl[:, ::grid * 5] = 0.26
    for i, fr in enumerate(frames):
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        src = cv2.GaussianBlur(eq.apply(g) if eq else g, (0, 0), 1.1 * k)
        if gain is None:
            gain = 1.0
            for _ in range(4):
                d = np.count_nonzero(cv2.Canny(src, lo * gain, hi * gain)) / src.size
                if density <= 0 or d <= density:
                    break
                gain = min(4.0, gain * max(1.15, (d / density) ** 0.6))
        e = cv2.Canny(src, lo * gain, hi * gain)
        g = cv2.GaussianBlur(g, (0, 0), 1.1 * k)
        if k > 1:
            e = cv2.dilate(e, np.ones((k, k), np.uint8))
        ef = e.astype(np.float32) / 255.0
        line = np.maximum(ef, glow * cv2.GaussianBlur(ef, (0, 0), 3.0 * k))
        a = np.clip(np.maximum(line, gl) + tone * (g.astype(np.float32) / 255.0), 0, 1)[..., None]
        out = paper[None, None, :] * (1 - a) + ink[None, None, :] * a
        m = _at(t.env, i, 0.0)
        if m > 0:
            out = out * (1 - m) + fr.astype(np.float32) * m
        yield np.clip(out, 0, 255).astype(np.uint8)


def palimpsest(frames, w, h, n, t: Treatment, public: Path):
    """Double exposure: the subject's luma is pushed high-key (a light ground goes white, the figure stays
    dark) and screen-blended with fill footage, so the silhouette becomes a window onto other shots. The fill
    switches to the next of `fills` at each mark (beat-quantised); env = the fill's exposure (the voice)."""
    fills = [f for f in _p(t, "fills", "").split(",") if f]
    lo, hi = _p(t, "lo", 0.22), _p(t, "hi", 0.62)
    floor = _p(t, "floor", 0.45)
    figure = _p(t, "figure", 0.35)  # how much of the subject's own image stays in the silhouette (lower = clearer fill)
    paper = hex_bgr(_p(t, "paper", "#f4f1ea"))
    marks = sorted(t.marks)
    cur_k, it = -1, None

    def open_fill(k: int):
        info = probe_video(public / fills[k])
        return read_frames(public / fills[k], info.width, info.height)

    for i, fr in enumerate(frames):
        f = fr.astype(np.float32)
        lum = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        a = np.clip((lum - lo) / max(1e-3, hi - lo), 0, 1)[..., None]  # 1 = ground, 0 = figure
        subj = a * paper[None, None, :] + (1 - a) * f * figure
        if not fills:
            yield np.clip(subj, 0, 255).astype(np.uint8)
            continue
        k = sum(1 for m in marks if m <= i) % len(fills)
        if k != cur_k:
            cur_k, it = k, open_fill(k)
        ff = next(it, None)
        if ff is None:
            it = open_fill(k)
            ff = next(it)
        if ff.shape[:2] != (h, w):
            ff = cv2.resize(ff, (w, h), interpolation=cv2.INTER_AREA)
        e = floor + (1 - floor) * _at(t.env, i, 1.0)
        fill = ff.astype(np.float32) * e
        out = 255.0 - (255.0 - subj) * (255.0 - fill) / 255.0  # screen
        yield np.clip(out, 0, 255).astype(np.uint8)


PROCESSORS = {"ghost": ghost, "trails": trails, "slitscan": slitscan, "datamosh": datamosh, "dither": dither,
              "pixelsort": pixelsort, "glyphs": glyphs, "blueprint": blueprint, "palimpsest": palimpsest}


def run_treatment(t: Treatment, public: Path, fps: int) -> Path:
    """Execute one treatment (cached by input identity + treatment); returns the output path."""
    src, out = public / t.src, public / t.out
    key = t.key(src)
    stamp = out.with_suffix(".key")
    if out.exists() and stamp.exists() and stamp.read_text() == key:
        return out
    info = probe_video(src)
    w, h = info.width, info.height
    n = frame_count(src)
    wr = Writer(out, w, h, fps)
    try:
        for f in PROCESSORS[t.kind](read_frames(src, w, h), w, h, n, t, public):
            wr.write(f)
    finally:
        wr.close()
    if wr.n != n:
        raise MediaError(f"{t.kind} on {t.src}: wrote {wr.n} frames, expected {n}")
    stamp.write_text(key)
    return out

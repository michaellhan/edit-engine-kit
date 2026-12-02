"""Compile an avant concept (a JSON recipe) onto a finished EditPlan.

Code owns timing: every frame this module emits (stamps, steps, syncs, scan lines, inserts, envelopes) is
derived from the plan's beat grid, its cut points and the measured energy of the job's audio. A recipe only
says *which* technique goes *where* ("the last 3 bars before the drop", "every cut after the drop") with
what parameters. Same plan + recipe + seed -> the same events and treatments.

Recipe:
    {"name": ..., "title": ..., "logline": ..., "look": {<Look overrides>},
     "rules": [{"technique": "ghost", "where": {"range": "pre_drop"}, "params": {...}}, ...]}

`where` keys: range (all | pre_drop | post_drop), bars_before_drop, bars_after_drop, first_bars, last_bars,
from_bar / to_bar (bar offsets from the drop), and clip filters: sections, roles, every, first, last,
skip_first, min_frames, on_bars.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

import numpy as np

from ..edl import (
    Clip,
    EditPlan,
    FxBox,
    FxCell,
    FxEvent,
    FxLayer,
    FxStep,
    Impact,
    MusicAutomation,
    SfxCue,
    TextOverlay,
    Word,
)
from .treatments import Treatment

CONCEPT_PKG = "edit_engine.avant.concepts"


# --- music context ---------------------------------------------------------------------------------------

def music_features(wav: Path, n: int, fps: int) -> dict[str, np.ndarray]:
    """Per-timeline-frame curves of the job's audio, each 0..1: energy (RMS), bass (low band with a fast
    attack / exponential release, so kicks read as pulses) and onset strength."""
    import librosa

    zeros = {k: np.zeros(n, np.float32) for k in ("energy", "bass", "onset")}
    if not wav.exists():
        return zeros
    y, sr = librosa.load(str(wav), sr=22050, mono=True)
    if y.size == 0:
        return zeros
    hop = int(round(sr / fps))
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=hop)[0]
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    low = S[freqs < 150].sum(axis=0)
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)

    def fit(a: np.ndarray) -> np.ndarray:
        a = np.asarray(a, np.float32)[:n]
        if a.size < n:
            a = np.pad(a, (0, n - a.size), mode="edge" if a.size else "constant")
        p = float(np.percentile(a, 97)) if a.size else 0.0
        return np.clip(a / p, 0, 1) if p > 1e-9 else np.zeros(n, np.float32)

    bass = fit(low)
    env = np.zeros(n, np.float32)
    for i in range(n):
        env[i] = max(bass[i], (env[i - 1] * 0.8) if i else 0.0)
    return {"energy": fit(rms), "bass": env, "onset": fit(onset)}


@dataclass
class Ctx:
    plan: EditPlan
    seed: int
    feats: dict[str, np.ndarray]
    treatments: list[Treatment] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    mutes: list[tuple[int, int]] = field(default_factory=list)  # timeline frame ranges the music goes silent
    public: Path | None = None  # the job's public dir, for techniques that look at pixels (mirror apex)
    catalogue_no: int = 0  # last catalogue number shown, so a later catalogue rule carries on counting
    remix: bool = False  # the plan's audio.mix was changed (automation / SFX): run_avant re-renders the mix

    def __post_init__(self) -> None:
        p = self.plan
        self.fps, self.n = p.fps, p.duration_frames
        self.rng = np.random.default_rng(self.seed)
        beats = np.array(sorted(set(int(b) for b in p.beat_frames if 0 <= b < self.n)), np.int64)
        if beats.size < 2:  # no grid: assume 120 BPM from frame 0
            beats = np.arange(0, self.n, self.fps / 2).round().astype(np.int64)
        self.period = float(np.median(np.diff(beats)))
        # extend the grid past both ends so bar arithmetic works at the edges
        head = np.arange(beats[0] - self.period, -4 * self.period - 1, -self.period)[::-1]
        tail = np.arange(beats[-1] + self.period, self.n + 8 * self.period, self.period)
        self.grid_beats = np.concatenate([head, beats, tail]).round().astype(np.int64)
        self.beats = beats
        self.quote = quote_text(p)  # before any technique hides the captions
        self.drop = self._find_drop()
        di = int(np.argmin(np.abs(self.grid_beats - self.drop)))
        self.bars = self.grid_beats[(np.arange(self.grid_beats.size) - di) % 4 == 0]
        self.bar_len = 4 * self.period

    # grid -------------------------------------------------------------------------------------------
    def _find_drop(self) -> int:
        for c in self.plan.clips:
            if c.section == "drop" or c.role == "drop":
                return c.from_frame
        e = np.convolve(self.feats["energy"], np.ones(15) / 15, mode="same")
        lo, hi = int(self.n * 0.2), int(self.n * 0.8)
        if hi - lo < 3:
            return self.n // 2
        d = np.diff(e[lo:hi])
        f = lo + int(np.argmax(d))
        return int(self.beats[np.argmin(np.abs(self.beats - f))])

    def grid(self, div: float) -> list[int]:
        """Beat subdivision frames inside [0, n): div 1 = beats, 2 = 8ths, 4 = 16ths, 0.25 = bars."""
        if div <= 0.26:
            return [int(b) for b in self.bars if 0 <= b < self.n]
        out = []
        gb = self.grid_beats
        for k in range(gb.size - 1):
            a, b = gb[k], gb[k + 1]
            for j in range(int(div)):
                f = int(round(a + j * (b - a) / div))
                if 0 <= f < self.n:
                    out.append(f)
        return sorted(set(out))

    def bar_offset(self, k: int) -> int:
        """Frame of the bar line k bars from the drop (negative = before)."""
        i = int(np.argmin(np.abs(self.bars - self.drop)))
        j = i + k
        if 0 <= j < self.bars.size:
            return int(self.bars[j])
        return int(round(self.drop + k * self.bar_len))

    def beats_in(self, a: int, b: int) -> list[int]:
        return [int(x) for x in self.grid_beats if a <= x < b]

    def bars_in(self, a: int, b: int) -> list[int]:
        return [int(x) for x in self.bars if a <= x < b]

    def bar_index(self, f: int) -> int:
        """Bar number relative to the drop's bar (0 = the drop bar)."""
        return int(math.floor((f - self.drop) / self.bar_len + 1e-6))

    # clips ------------------------------------------------------------------------------------------
    @staticmethod
    def plen(c: Clip) -> int:
        return c.pre_roll + c.duration_frames + c.post_roll

    def pframe(self, c: Clip, t: int) -> int:
        """Proxy frame of clip c that plays at timeline frame t (clamped to the proxy)."""
        return int(min(max(c.pre_roll + t - c.from_frame, 0), self.plen(c) - 1))

    def live(self, c: Clip, a: int, b: int) -> list[int]:
        return [self.pframe(c, t) for t in range(a, b)]

    def curve(self, c: Clip, arr: np.ndarray) -> list[float]:
        """A timeline curve resampled onto c's proxy frames."""
        t0 = c.from_frame - c.pre_roll
        idx = np.clip(np.arange(self.plen(c)) + t0, 0, self.n - 1)
        return [round(float(v), 4) for v in arr[idx]]

    def clip_at(self, f: int) -> Clip:
        for c in self.plan.clips:
            if c.from_frame <= f < c.from_frame + c.duration_frames:
                return c
        return self.plan.clips[-1]

    def index(self, c: Clip) -> int:
        return next(i for i, x in enumerate(self.plan.clips) if x.id == c.id)

    def treat(self, c: Clip, kind: str, params: dict, *, env=None, aux=None, marks=None, text: str = "",
              replace: bool = True) -> Treatment:
        k = sum(1 for t in self.treatments if t.out.startswith(f"clips/{c.id}."))
        t = Treatment(kind=kind, src=c.src, out=f"clips/{c.id}.{k}{kind}.mp4",
                      params={k2: v for k2, v in params.items() if isinstance(v, (int, float, str))},
                      env=env or [], aux=aux or [], marks=marks or [], text=text)
        self.treatments.append(t)
        if replace:
            c.src = t.out
        return t


# --- where -----------------------------------------------------------------------------------------------

def resolve(ctx: Ctx, where: dict) -> tuple[int, int, list[Clip]]:
    a, b = 0, ctx.n
    rng = where.get("range", "all")
    if rng == "pre_drop":
        a, b = 0, ctx.drop
    elif rng == "post_drop":
        a, b = ctx.drop, ctx.n
    if "bars_before_drop" in where:
        a, b = ctx.bar_offset(-int(where["bars_before_drop"])), ctx.drop
    if "bars_after_drop" in where:
        a, b = ctx.drop, ctx.bar_offset(int(where["bars_after_drop"]))
    if "from_bar" in where:
        a = ctx.bar_offset(int(where["from_bar"]))
    if "to_bar" in where:
        b = ctx.bar_offset(int(where["to_bar"]))
    if "trim_end_bars" in where:
        b = int(round(b - float(where["trim_end_bars"]) * ctx.bar_len))
        bl = ctx.beats_in(b - int(ctx.period), b + int(ctx.period))
        if bl:
            b = min(bl, key=lambda x: abs(x - b))
    if "first_bars" in where:
        b = min(b, int(round(a + int(where["first_bars"]) * ctx.bar_len)))
    if "last_bars" in where:
        a = max(a, int(round(b - float(where["last_bars"]) * ctx.bar_len)))
        bl = ctx.beats_in(a - int(ctx.period), a + int(ctx.period))
        if bl:
            a = min(bl, key=lambda x: abs(x - a))
    a, b = max(0, a), min(ctx.n, b)
    clips = [c for c in ctx.plan.clips if a <= c.from_frame < b]
    if where.get("overlapping"):
        clips = [c for c in ctx.plan.clips if c.from_frame < b and c.from_frame + c.duration_frames > a]
    if "sections" in where:
        clips = [c for c in clips if c.section in where["sections"]]
    if "roles" in where:
        clips = [c for c in clips if c.role in where["roles"]]
    if "min_frames" in where:
        clips = [c for c in clips if c.duration_frames >= int(where["min_frames"])]
    if where.get("on_bars"):
        tol = max(2, int(ctx.period * 0.15))
        clips = [c for c in clips if any(abs(c.from_frame - x) <= tol for x in ctx.bars)]
    if where.get("skip_first"):
        clips = [c for c in clips if ctx.index(c) > 0]
    if "offset" in where:
        clips = clips[int(where["offset"]):]
    if "every" in where:
        clips = clips[:: max(1, int(where["every"]))]
    if "first" in where:
        clips = clips[: int(where["first"])]
    if "last" in where:
        clips = clips[-int(where["last"]):]
    return a, b, clips


# --- techniques: treatments ------------------------------------------------------------------------------

def t_ghost(ctx: Ctx, a: int, b: int, clips: list[Clip], p: dict) -> None:
    real = float(p.pop("real", 0.0))
    flicker = int(p.pop("flickerEvery", 0))
    swell = float(p.pop("swellBars", 0))
    for c in clips:
        t0 = c.from_frame - c.pre_roll
        L = ctx.plen(c)
        env = np.full(L, real, np.float32)
        if flicker:
            env[:] = 1.0
            for bar in ctx.bars:
                j = ctx.bar_index(int(bar))
                if (j + 1) % flicker == 0:
                    end = int(round(bar + ctx.bar_len))
                    lo, hi = end - int(round(ctx.period)) - t0, end - t0
                    env[max(0, lo):max(0, min(L, hi))] = 0.0
        aux = np.ones(L, np.float32)
        if swell > 0:
            s0 = ctx.drop - swell * ctx.bar_len
            for k in range(L):
                t = t0 + k
                if s0 <= t < ctx.drop:
                    aux[k] = 1.0 + 1.8 * (t - s0) / (ctx.drop - s0)
        ctx.treat(c, "ghost", p, env=[round(float(v), 3) for v in env], aux=[round(float(v), 3) for v in aux])


def t_trails(ctx: Ctx, a, b, clips, p) -> None:
    div = float(p.pop("div", 1))
    grid = ctx.grid(div)
    for c in clips:
        lo, hi = c.from_frame - c.pre_roll, c.from_frame + c.duration_frames + c.post_roll
        marks = [ctx.pframe(c, g) for g in grid if lo <= g < hi]
        ctx.treat(c, "trails", p, marks=marks)


def _source_curve(ctx: Ctx, p: dict) -> np.ndarray:
    src = str(p.pop("source", "bass"))
    floor = float(p.pop("floor", 0.25))
    base = ctx.feats.get(src, np.ones(ctx.n)) if src != "const" else np.ones(ctx.n, np.float32)
    return floor + (1 - floor) * base


def t_slitscan(ctx: Ctx, a, b, clips, p) -> None:
    curve = _source_curve(ctx, p)
    for c in clips:
        ctx.treat(c, "slitscan", p, env=ctx.curve(c, curve))


def t_datamosh(ctx: Ctx, a, b, clips, p) -> None:
    N = int(p.pop("frames", 18))
    for c in clips:
        i = ctx.index(c)
        if i == 0:
            continue
        prev = ctx.plan.clips[i - 1]
        q = dict(p, fromSrc=prev.src, fromFrame=prev.pre_roll + prev.duration_frames - 1, start=c.pre_roll,
                 frames=min(N, c.duration_frames))
        ctx.treat(c, "datamosh", q)
        ctx.notes.append(f"datamosh {prev.id}->{c.id} at frame {c.from_frame} ({q['frames']} f)")


def t_dither(ctx: Ctx, a, b, clips, p) -> None:
    base = float(p.pop("base", 0.15))
    gain = float(p.pop("gain", 0.6))
    src = str(p.pop("source", "bass"))
    photo_end = int(p.pop("photoEndBeats", 0))
    curve = np.clip(base + gain * ctx.feats.get(src, np.zeros(ctx.n)), 0, 1)
    if photo_end:
        s = int(round(ctx.n - photo_end * ctx.period))
        curve[s:] = np.maximum(curve[s:], np.linspace(0.5, 1.0, ctx.n - s))
    for c in clips:
        ctx.treat(c, "dither", p, env=ctx.curve(c, curve))


def _ramp(ctx: Ctx, a: int, b: int, mode: str) -> np.ndarray:
    out = np.zeros(ctx.n, np.float32)
    if mode == "const":
        out[a:b] = 1.0
    elif mode == "bass":
        out[a:b] = ctx.feats["bass"][a:b]
    else:  # ramp over the range, eased in
        L = max(1, b - a)
        out[a:b] = (np.arange(L) / L) ** 1.5
        out[b:] = 1.0
    return out


def t_pixelsort(ctx: Ctx, a, b, clips, p) -> None:
    curve = _ramp(ctx, a, b, str(p.pop("mode", "ramp")))
    for c in clips:
        ctx.treat(c, "pixelsort", p, env=ctx.curve(c, curve))


def quote_text(plan: EditPlan) -> str:
    caps = [t for t in plan.texts if t.preset == "caption"]
    words = [w.text for t in caps for w in t.words] or [t.text for t in caps]
    return " ".join(words)


def key_words(text: str, min_len: int = 6) -> list[str]:
    """The quote's longer words, once each, in order (the ones worth a full screen)."""
    out: list[str] = []
    for w in text.split():
        w = "".join(ch for ch in w if ch.isalnum() or ch in "'-").strip("'-")
        if len(w) >= min_len and w.upper() not in (x.upper() for x in out):
            out.append(w)
    return out


def noun(c: Clip) -> str:
    """The last word of a clip's source file name ("broll_anduril-barracuda.mp4" -> "BARRACUDA"): a label
    for callouts and catalogue entries that needs no model."""
    stem = Path(c.source.path).stem if c.source.path else c.id
    parts = [x for x in stem.replace("-", "_").split("_") if x and not x.isdigit()]
    return (parts[-1] if parts else c.id).upper()


def t_blueprint(ctx: Ctx, a, b, clips, p) -> None:
    ret = str(p.pop("returnAt", "none"))  # none | drop: colour floods back on the drop
    curve = np.zeros(ctx.n, np.float32)
    if ret == "drop":
        curve[ctx.drop:] = 1.0
    for c in clips:
        ctx.treat(c, "blueprint", p, env=ctx.curve(c, curve))


def t_palimpsest(ctx: Ctx, a, b, clips, p) -> None:
    every = max(1, int(p.pop("everyBeats", 2)))
    src = str(p.pop("fillsFrom", "post_drop"))
    pool = [c for c in ctx.plan.clips if (c.from_frame >= ctx.drop if src == "post_drop" else c.from_frame < ctx.drop)]
    pool = [c for c in pool if c not in clips] or [c for c in ctx.plan.clips if c not in clips]
    fills = ",".join(dict.fromkeys(c.src for c in pool))
    e = np.convolve(ctx.feats["energy"], np.ones(5) / 5, mode="same")
    seg = e[a:b]
    lo, hi = (float(np.percentile(seg, 10)), float(np.percentile(seg, 95))) if seg.size else (0.0, 1.0)
    curve = np.clip((e - lo) / max(1e-6, hi - lo), 0, 1)
    beats = ctx.beats_in(a, b)[::every]
    for c in clips:
        lo_f, hi_f = c.from_frame - c.pre_roll, c.from_frame + c.duration_frames + c.post_roll
        marks = [ctx.pframe(c, g) for g in beats if lo_f <= g < hi_f]
        ctx.treat(c, "palimpsest", {**p, "fills": fills}, env=ctx.curve(c, curve), marks=marks)


def t_glyphs(ctx: Ctx, a, b, clips, p) -> None:
    text = str(p.pop("text", "")) or ctx.quote or (ctx.plan.meta.topic or "SIGNAL")
    stream = "/".join(w for w in text.upper().split() if w) + "/"
    resolve_beats = float(p.pop("resolveBeats", 2))
    beats = ctx.grid(float(p.pop("scrollDiv", 1)))
    for c in clips:
        end = c.from_frame + c.duration_frames
        r0 = int(round(end - resolve_beats * ctx.period))
        curve = np.zeros(ctx.n, np.float32)
        if resolve_beats > 0:
            curve[r0:end] = np.linspace(0, 1, max(1, end - r0)) ** 2
            curve[end:] = 1
        lo, hi = c.from_frame - c.pre_roll, end + c.post_roll
        marks = [ctx.pframe(c, g) for g in beats if lo <= g < hi]
        ctx.treat(c, "glyphs", p, env=ctx.curve(c, curve), marks=marks, text=stream)


# --- techniques: fx events -------------------------------------------------------------------------------

def remap_pattern(pattern: str, dur: int, s16: float) -> list[int]:
    """Local source frame (0 = the clip's first frame) for each of `dur` frames, in grid units."""
    s16 = max(2.0, s16)
    seg = max(2, int(round(s16)))
    s8 = 2 * s16
    beat = 4 * s16
    out = []
    for j in range(dur):
        if pattern == "stutter":  # juggle the first 16th three times, then play on
            reps = 3
            u = j % seg if j < seg * reps else j - seg * (reps - 1)
        elif pattern == "rewind":  # play to the middle, then run back
            m = dur // 2
            u = j if j <= m else max(0, 2 * m - j)
        elif pattern == "scratch":  # baby scratch: forward / back over each 8th, drifting forward
            ph = (j % (2 * s8)) / (2 * s8)
            tri = 2 * ph if ph < 0.5 else 2 - 2 * ph
            u = int(round(dur * 0.25 + s8 * tri + 0.25 * j))
        elif pattern == "freeze":  # hits play, the last beat holds dead still
            u = min(j, max(0, int(round(dur - beat))))
        elif pattern == "reverse":
            u = dur - 1 - j
        elif pattern == "strobe":  # every other 16th repeats the previous 16th (a stepped, stop-motion feel)
            k = int(j // s16)
            u = int(round((k - (k % 2)) * s16 + (j % s16)))
        else:
            u = j
        out.append(int(u))
    return out


def f_remap(ctx: Ctx, a, b, clips, p) -> None:
    patterns = str(p.get("patterns", "stutter,scratch,rewind,freeze")).split(",")
    for k, c in enumerate(clips):
        pat = patterns[k % len(patterns)].strip()
        local = remap_pattern(pat, c.duration_frames, ctx.period / 4)
        frames = [int(min(max(c.pre_roll + u, 0), ctx.plen(c) - 1)) for u in local]
        ctx.plan.fx.append(FxEvent(kind="remap", from_frame=c.from_frame, duration_frames=c.duration_frames,
                                   layers=[FxLayer(src=c.src, frames=frames)], params={"pattern": pat}))
        ctx.notes.append(f"remap {pat} on {c.id} @{c.from_frame}")


def f_panels(ctx: Ctx, a, b, clips, p) -> None:
    ladder = [int(x) for x in str(p.get("ladder", "2,3,4")).split(",")]
    sync = int(p.get("sync", 1))
    labels = int(p.get("labels", 1))
    bars = ctx.bars_in(a, b) or [a]
    starts = [bars[0]] + [x for x in bars[1:]]
    beat = int(round(ctx.period))
    sync_at = (b - beat) if sync and b - beat > starts[-1] else None
    pool = [c for c in ctx.plan.clips]
    order = list(ctx.rng.permutation(len(pool)))
    steps: list[FxStep] = []
    edges = starts + ([sync_at] if sync_at else []) + [b]
    cam = 0
    for k, s in enumerate(starts):
        e = edges[k + 1]
        g = ladder[min(k, len(ladder) - 1)]
        cur = ctx.clip_at(s)
        cells = []
        for r in range(g):
            for col in range(g):
                idx = r * g + col
                if idx == 0:
                    layer = FxLayer(src=cur.src, frames=ctx.live(cur, s, e))
                else:
                    c = pool[int(order[(cam + idx) % len(order)])]
                    if c.id == cur.id:
                        c = pool[int(order[(cam + idx + 1) % len(order)])]
                    L = ctx.plen(c)
                    off = int(ctx.rng.integers(0, L))
                    layer = FxLayer(src=c.src, frames=[(off + j) % L for j in range(e - s)])
                cells.append(FxCell(x=col / g, y=r / g, w=1 / g, h=1 / g, layer=layer,
                                    label=f"CAM {(cam + idx) % 97 + 1:02d}" if labels else ""))
        cam += g * g
        steps.append(FxStep(frame=s, cells=cells))
    if sync_at is not None:
        g = ladder[min(len(starts), len(ladder) - 1)] if int(p.get("syncGrow", 1)) else ladder[min(len(starts) - 1, len(ladder) - 1)]
        tgt = ctx.clip_at(b) if b < ctx.n else ctx.plan.clips[-1]
        held = ctx.pframe(tgt, b)
        cells = [FxCell(x=col / g, y=r / g, w=1 / g, h=1 / g, layer=FxLayer(src=tgt.src, frames=[held]),
                        label=f"CAM {(cam + r * g + col) % 97 + 1:02d}" if labels else "")
                 for r in range(g) for col in range(g)]
        steps.append(FxStep(frame=sync_at, cells=cells))
        ctx.notes.append(f"panels sync at {sync_at}: {g * g} cells on {tgt.id}")
    params = {k: v for k, v in p.items() if k in ("gutter", "gutterColor", "flash")}
    ctx.plan.fx.append(FxEvent(kind="panels", from_frame=a, duration_frames=b - a, steps=steps, params=params))


def mirror_apex(img: np.ndarray, segments: float, lim: float = 0.18, W: int = 1080, H: int = 1920) -> tuple[float, float]:
    """Normalised (x, y) for a kaleidoscope's apex, kept within 0.5 +- lim. The mirror repeats one source
    sector: the one pointing down from the apex (angles 90..90+360/n deg, radius halfDiag / scale; see
    fxmath.wedges / mirrorScale, and the apex zoom in Avant.tsx). Each candidate is scored by the texture
    inside exactly that sector, damped where it is near black or blown out, so the mandala is made of
    detail, not the black hull under a bright edge."""
    import cv2

    g = cv2.cvtColor(cv2.resize(img, (90, 160), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    mag = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    h, w = g.shape
    n = max(4, int(round(segments / 2)) * 2)
    th = 2 * math.pi / n
    half_diag = math.hypot(W, H) / 2
    ms = 1.02 * max(half_diag / (H / 2), half_diag * math.sin(th) / (W / 2), 1)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    xs, ys = (xs + 0.5) / w * W, (ys + 0.5) / h * H
    best, out = -1.0, (0.5, 0.5)
    for cy in np.linspace(0.5 - lim, 0.5 + lim, 9):
        for cx in np.linspace(0.5 - lim, 0.5 + lim, 9):
            r = half_diag / (ms * (1 + 2 * max(abs(0.5 - cx), abs(0.5 - cy))))
            X, Y = xs - cx * W, ys - cy * H
            ang = np.mod(np.arctan2(Y, X), 2 * math.pi)
            m = (np.hypot(X, Y) <= r) & (ang >= math.pi / 2) & (ang <= math.pi / 2 + th)
            if m.sum() < 12:
                continue
            lum = float(g[m].mean())
            score = float(mag[m].mean()) * min(1.0, lum / 60) * min(1.0, (255 - lum) / 40)
            if score > best:
                best, out = score, (round(float(cx), 4), round(float(cy), 4))
    return out


def read_frame(path: Path, frame: int) -> np.ndarray | None:
    import cv2

    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
    ok, fr = cap.read()
    cap.release()
    return fr if ok else None


def f_mirror(ctx: Ctx, a, b, clips, p) -> None:
    ladder = [int(x) for x in str(p.get("ladder", "4,6,8,12")).split(",")]
    for c in clips:
        end = c.from_frame + c.duration_frames
        j = max(0, ctx.bar_index(c.from_frame))
        seg = ladder[j % len(ladder)]
        snaps = [x for x in ctx.beats_in(c.from_frame + 1, end)]
        params = {"segments": seg, **{k: v for k, v in p.items() if k in ("zoom", "spin", "snapEase", "snapDeg")}}
        if ctx.public is not None and int(p.get("apex", 1)) and (ctx.public / c.src).exists():
            img = read_frame(ctx.public / c.src, c.pre_roll + c.duration_frames // 2)
            if img is not None:
                params["cx"], params["cy"] = mirror_apex(img, seg)
        ctx.plan.fx.append(FxEvent(kind="mirror", from_frame=c.from_frame, duration_frames=c.duration_frames,
                                   layers=[FxLayer(src=c.src, frames=ctx.live(c, c.from_frame, end))],
                                   frames=snaps, params=params))


def f_portal(ctx: Ctx, a, b, clips, p) -> None:
    F = int(p.get("frames", 10))
    s0 = float(p.get("s0", 0.08))
    for c in clips:
        i = ctx.index(c)
        if i == 0:
            continue
        prev = ctx.plan.clips[i - 1]
        f = min(F, c.duration_frames)
        held = prev.pre_roll + prev.duration_frames - 1
        px = float(np.clip(0.5 + ctx.rng.normal(0, 0.12), 0.2, 0.8))
        py = float(np.clip(0.44 + ctx.rng.normal(0, 0.1), 0.25, 0.7))
        ctx.plan.fx.append(FxEvent(kind="portal", from_frame=c.from_frame, duration_frames=f,
                                   layers=[FxLayer(src=prev.src, frames=[held] * f),
                                           FxLayer(src=c.src, frames=ctx.live(c, c.from_frame, c.from_frame + f))],
                                   params={"px": round(px, 3), "py": round(py, 3), "s0": s0}))


def f_scan(ctx: Ctx, a, b, clips, p) -> None:
    beats = float(p.get("beats", 1))
    old = str(p.get("old", "prev"))
    dirs = str(p.get("directions", "down")).split(",")
    params = {k: v for k, v in p.items() if k in ("color", "band", "negative")}
    for k, c in enumerate(clips):
        f = max(2, min(int(round(beats * ctx.period)), c.duration_frames))
        if old == "prev":
            i = ctx.index(c)
            if i == 0:
                continue
            prev = ctx.plan.clips[i - 1]
            layer = FxLayer(src=prev.src, frames=[prev.pre_roll + prev.duration_frames - 1] * f)
        else:  # a treated variant of this very clip, playing live (e.g. ghost -> real)
            var = ctx.treat(c, old, dict(p.get("variant", {}) or {}), replace=False)
            layer = FxLayer(src=var.out, frames=ctx.live(c, c.from_frame, c.from_frame + f))
        ctx.plan.fx.append(FxEvent(kind="scan", from_frame=c.from_frame, duration_frames=f, layers=[layer],
                                   params={**params, "direction": dirs[k % len(dirs)].strip()}))


def f_typemask(ctx: Ctx, a, b, clips, p) -> None:
    mode = str(p.pop("mode", "captions"))
    style = {k: v for k, v in p.items() if k in ("paper", "paperOpacity", "font", "weight", "fit", "stretch",
                                               "maxHeight", "uppercase", "dive", "diveZoom")}
    if mode == "downbeats":
        words = str(p.get("words", "")).split() or key_words(ctx.quote)
        every = int(p.get("everyBars", 2))
        hold = int(p.get("hold", round(ctx.period)))
        bars = [x for x in ctx.bars_in(a, b) if (ctx.bar_index(x)) % every == 0]
        style.pop("dive", None)
        for k, bar in enumerate(bars):
            if not words:
                break
            w = words[k % len(words)]
            ctx.plan.fx.append(FxEvent(kind="typeMask", from_frame=bar, duration_frames=min(hold, ctx.n - bar),
                                       words=[Word(text=w, frame=bar)], params=style))
        return
    words: list[Word] = []
    for t in ctx.plan.texts:
        if t.preset == "caption":
            words += [w for w in t.words if a <= w.frame < b]
        elif t.preset == "impact" and a <= t.from_frame < b and not t.words and int(p.get("impactWords", 1)):
            parts = t.text.split()
            span = 0.6 * t.duration_frames
            words += [Word(text=w, frame=int(round(t.from_frame + k * span / max(1, len(parts)))))
                      for k, w in enumerate(parts)]
    words.sort(key=lambda w: w.frame)
    if not words:
        txt = str(p.get("text", ctx.plan.meta.topic or "")).split()
        beats = ctx.beats_in(a, b)
        words = [Word(text=w, frame=beats[k]) for k, w in enumerate(txt[: len(beats)])]
    if not words:
        return
    hide = set(str(p.get("hide", "caption")).split(","))
    ctx.plan.texts = [t for t in ctx.plan.texts if not (t.preset in hide and t.from_frame < b and t.from_frame + t.duration_frames > a)]
    start = words[0].frame
    ctx.plan.fx.append(FxEvent(kind="typeMask", from_frame=start, duration_frames=b - start, words=words, params=style))


REDACT_LABELS = ["REDACTED", "", "CLASSIFIED", "", "§ 4.2", "", "", "NOFORN", "", "WITHHELD"]


def f_redact(ctx: Ctx, a, b, clips, p) -> None:
    grid = [g for g in ctx.grid(float(p.get("div", 2))) if a <= g < b]
    max_bars = int(p.get("maxBars", 3))
    lines = np.linspace(0.12, 0.84, 24)
    step = int(round(ctx.period / 2))
    boxes = []
    for g in grid:
        for _ in range(int(ctx.rng.integers(1, max_bars + 1))):
            y = float(lines[int(ctx.rng.integers(0, len(lines)))])
            x = float(ctx.rng.uniform(0.04, 0.32))
            w = float(min(0.95 - x, ctx.rng.uniform(0.25, 0.72)))
            h = float(ctx.rng.uniform(0.028, 0.05))
            d = step * int(ctx.rng.integers(1, 4))
            lab = REDACT_LABELS[int(ctx.rng.integers(0, len(REDACT_LABELS)))]
            boxes.append(FxBox(from_frame=g, duration_frames=min(d, b - g), x=round(x, 4), y=round(y, 4),
                               w=round(w, 4), h=round(h, 4), label=lab))
    ctx.plan.fx.append(FxEvent(kind="redact", from_frame=a, duration_frames=b - a, boxes=boxes,
                               params={k: v for k, v in p.items() if k in ("color", "grow")}))


def f_subliminal(ctx: Ctx, a, b, clips, p) -> None:
    offs = [g for k, g in enumerate(ctx.grid(4)) if k % 2 == 1 and a <= g < b]
    words = str(p.get("words", "")).split()
    mode = str(p.get("mode", "text"))
    count = int(p.get("count", max(1, len(words))))
    hold = int(p.get("hold", 1))
    if not offs:
        return
    picks = [offs[int(round(k * (len(offs) - 1) / max(1, count - 1)))] for k in range(count)] if count > 1 else [offs[len(offs) // 2]]
    last = ctx.plan.clips[-1]
    style = {k: v for k, v in p.items() if k in ("font", "weight", "fit", "bg", "color")}
    for k, f in enumerate(picks):
        kind_k = mode if mode != "mixed" else ("future" if k % 3 == 2 else "text")
        if kind_k == "future":  # a frame from the ending
            fr = ctx.pframe(last, last.from_frame + int(ctx.rng.integers(0, last.duration_frames)))
            ev = FxEvent(kind="subliminal", from_frame=f, duration_frames=hold,
                         layers=[FxLayer(src=last.src, frames=[fr] * hold)], params={"mode": "future"})
        elif kind_k == "invert":
            ev = FxEvent(kind="subliminal", from_frame=f, duration_frames=hold, params={"mode": "invert"})
        else:
            w = words[k % len(words)] if words else "LOOK"
            ev = FxEvent(kind="subliminal", from_frame=f, duration_frames=hold, words=[Word(text=w, frame=f)],
                         params={"mode": "text", **style})
        ctx.plan.fx.append(ev)
    ctx.notes.append(f"subliminal inserts at {picks}")


def f_consent(ctx: Ctx, a, b, clips, p) -> None:
    beats = [x for x in ctx.beats_in(a, b) if x <= b - ctx.period] or ctx.beats_in(a, b)  # >= a beat ticked
    tick = int(p.get("tickFrame", beats[-1] if beats else b - 10))
    params = {k: v for k, v in p.items() if k in ("text", "sub", "dim")}
    ctx.plan.fx.append(FxEvent(kind="consent", from_frame=a, duration_frames=b - a, params={**params, "tickFrame": tick}))


def f_hud(ctx: Ctx, a, b, clips, p) -> None:
    boxes = []
    for k, c in enumerate(clips):
        cy = float(np.clip(ctx.rng.normal(0.46, 0.06), 0.3, 0.62))
        lat, lon = ctx.rng.uniform(10, 60), ctx.rng.uniform(-120, 140)
        if str(p.get("labels", "coords")) == "measure":
            dim = ctx.rng.uniform(1.2, 48.0)
            label = f"FIG. {k + 1} · {noun(c)} · Ø {dim:.1f} M"
        else:
            label = f"TGT-{k + 1:02d} · {lat:.4f}N {abs(lon):.4f}{'E' if lon > 0 else 'W'}"
        boxes.append(FxBox(from_frame=c.from_frame, duration_frames=c.duration_frames, x=0.29, y=round(cy - 0.12, 4),
                           w=0.42, h=0.24, label=label))
    ctx.plan.fx.append(FxEvent(kind="hud", from_frame=a, duration_frames=b - a, boxes=boxes,
                               params={k: v for k, v in p.items() if k in ("color", "lock", "timecode")}))


def f_clauses(ctx: Ctx, a, b, clips, p) -> None:
    lines = [s.strip() for s in str(p.get("lines", "")).split("|") if s.strip()]
    every = int(p.get("everyBars", 1))
    bars = ctx.bars_in(a, b)[::every] or [a]
    for k, bar in enumerate(bars):
        if k >= len(lines):
            break
        end = bars[k + 1] if k + 1 < len(bars) else b
        ctx.plan.texts.append(TextOverlay(text=lines[k], from_frame=bar, duration_frames=max(1, end - bar),
                                          preset="typewriter", position="upper", font_family="Inter",
                                          size=float(p.get("size", 42)), color=str(p.get("color", "#d9d9d4")),
                                          weight=500))


def f_palindrome(ctx: Ctx, a, b, clips, p) -> None:
    """The second half plays the first half backwards: frame mid + j shows what played at mid - 1 - j. The
    mirror point is a bar line, so mirrored cuts stay on the beat grid and the last frame is the first."""
    bars = [x for x in ctx.bars_in(a + 1, b) if x > a]
    if not bars:
        return
    mid = min(bars, key=lambda x: abs(x - (a + b) / 2))
    L = min(mid - a, b - mid)
    run: list[int] = []
    cur: Clip | None = None
    t0 = mid

    def flush(end: int) -> None:
        if cur is not None and run:
            ctx.plan.fx.append(FxEvent(kind="remap", from_frame=t0, duration_frames=end - t0,
                                       layers=[FxLayer(src=cur.src, frames=list(run))], params={"pattern": "palindrome"}))

    for t in range(mid, mid + L):
        u = 2 * mid - 1 - t
        c = ctx.clip_at(u)
        if cur is None or c.id != cur.id:
            flush(t)
            cur, run, t0 = c, [], t
        run.append(ctx.pframe(c, u))
    flush(mid + L)
    ctx.notes.append(f"palindrome: [{a}, {mid}) mirrored into [{mid}, {mid + L})")


def f_silence(ctx: Ctx, a, b, clips, p) -> None:
    """The rug pull: the music cuts out at `a` (the drop), the drop's image freezes in total silence, and the
    beat returns `bars` bars later on a flash."""
    end = int(round(a + float(p.get("bars", 1)) * ctx.bar_len))
    near = ctx.beats_in(end - int(ctx.period), end + int(ctx.period))
    end = min(min(near, key=lambda x: abs(x - end)) if near else end, ctx.n - 1)
    if end <= a:
        return
    boost = float(p.get("boost", 0.0))
    mix = ctx.plan.audio.mix
    if boost > 0 and mix is not None:
        # a louder drop (user note on silence_drop, 2026-11-28): the build sits `boost` dB down and closes a
        # low-pass over its last bars, the music bus goes fully silent, then the drop slams in open with a boom
        # and an impact; the master's loudness normalisation lifts the whole, so the drop lands far louder
        pre = max(0, a - int(round(float(p.get("filterBars", 2)) * ctx.bar_len)))
        if pre > 0:
            mix.automation.append(MusicAutomation(from_frame=0, to_frame=pre, gain_db=-boost * 0.6))
        mix.automation.append(MusicAutomation(from_frame=pre, to_frame=a, lowpass_from_hz=14000.0,
                                              lowpass_to_hz=float(p.get("filterTo", 700.0)), gain_db=-boost))
        mix.automation.append(MusicAutomation(from_frame=a, to_frame=end, gain_db=-90.0))
        # dead air means no sound at all: the base edit's drop hits (and anything else) inside the gap go too
        mix.sfx = [q for q in mix.sfx if not (a - 2 <= q.at_frame < end and not (q.kind == "riser" and q.at_frame <= a + 1))]
        for kind in p.get("hits", ["boom", "impact"]):
            mix.sfx.append(SfxCue(kind=kind, at_frame=end, gain_db=float(p.get("hitGain", 2.0))))
        ctx.remix = True
        ctx.notes.append(f"silence: build -{boost:g} dB + low-pass from {pre}, silent [{a}, {end}), drop hits at {end}")
    else:
        ctx.mutes.append((a, end))
    c = ctx.clip_at(a)
    hold = ctx.pframe(c, a + (c.duration_frames // 2 if str(p.get("hold", "first")) == "mid" else 0))
    ctx.plan.fx.append(FxEvent(kind="remap", from_frame=a, duration_frames=end - a,
                               layers=[FxLayer(src=c.src, frames=[hold])], params={"pattern": "freeze"}))
    ctx.plan.impacts = [i for i in ctx.plan.impacts if not (a <= i.frame <= end)]  # dead air: not even the drop flash
    ctx.plan.impacts += [Impact(frame=end, kind="flash", intensity=1.0, duration_frames=5),
                         Impact(frame=end, kind="punch", intensity=1.0, duration_frames=7)]
    ctx.plan.impacts.sort(key=lambda i: i.frame)
    word = str(p.get("word", ""))
    if word:
        ctx.plan.texts.append(TextOverlay(text=word, from_frame=a + int(ctx.period), duration_frames=end - a - int(ctx.period),
                                          preset="subtitle", position="lower", font_family="Inter", size=40,
                                          color="#f2f2f0", weight=500))
    ctx.notes.append(f"silence {a}-{end}: music muted, {c.id} frozen")


SECTION_HUE = {"intro": 0.58, "quote": 0.1, "build": 0.13, "drop": 0.0, "groove": 0.33, "breakdown": 0.66,
               "outro": 0.75, "payoff": 0.8}


def f_timeline(ctx: Ctx, a, b, clips, p) -> None:
    """The edit shows its own timeline: every clip block, text block, beat tick and the waveform come from
    this very plan, so the playhead crosses each cut exactly as it happens. Optionally the export 'fails' on
    the last bars: the picture freezes under an error dialog."""
    boxes, layers = [], []
    for c in ctx.plan.clips:
        name = Path(c.source.path).name if c.source.path else f"{c.id}.mp4"
        boxes.append(FxBox(from_frame=c.from_frame, duration_frames=c.duration_frames,
                           x=SECTION_HUE.get(c.section, 0.5), y=0, w=0, h=0, label=name))
        layers.append(FxLayer(src=c.src, frames=[ctx.pframe(c, c.from_frame + c.duration_frames // 3)]))
    for t in ctx.plan.texts:
        boxes.append(FxBox(from_frame=t.from_frame, duration_frames=t.duration_frames, x=0.15, y=1, w=0, h=0,
                           label=(t.text or " ".join(w.text for w in t.words))[:48]))
    wave = "".join(chr(33 + int(round(float(v) * 93))) for v in ctx.feats["energy"][: ctx.n])
    topic = (ctx.plan.meta.topic or "EDIT").upper().replace(" ", "_")
    params: dict[str, float | str] = {
        "name": str(p.get("name", f"{topic}_v37_FINAL_final2.prproj")),
        "wave": wave,
        "bars": ",".join(str(x) for x in ctx.bars if 0 <= x < ctx.n),
        "lead": float(p.get("lead", 6)),
        "slide": float(p.get("slide", 8)),
    }
    err_bars = float(p.get("errorBars", 0))
    if err_bars > 0:
        ef = int(round(b - err_bars * ctx.bar_len))
        near = ctx.bars_in(ef - int(ctx.period), ef + int(ctx.period))
        ef = near[0] if near else ef
        if a < ef < b:
            c = ctx.clip_at(ef)
            ctx.plan.fx.append(FxEvent(kind="remap", from_frame=ef, duration_frames=b - ef,
                                       layers=[FxLayer(src=c.src, frames=[ctx.pframe(c, ef)])], params={"pattern": "freeze"}))
            if int(p.get("errorMute", 0)):  # the music dies a beat after the freeze
                ctx.mutes.append((ef + int(ctx.period), b))
            params.update(errorFrame=float(ef), errorTitle=str(p.get("errorTitle", "Export failed")),
                          errorText=str(p.get("errorText", "The render could not be completed because the viewer is still watching.")))
            # the dialog owns the centre: base words still on screen end where it appears, words after it go
            kept = []
            for t in ctx.plan.texts:
                if t.position == "center" and t.from_frame + t.duration_frames > ef:
                    if t.from_frame >= ef:
                        continue
                    t.duration_frames = ef - t.from_frame
                kept.append(t)
            ctx.plan.texts = kept
    ctx.plan.fx.append(FxEvent(kind="timeline", from_frame=a, duration_frames=b - a, layers=layers, boxes=boxes,
                               frames=[int(x) for x in ctx.beats], params=params))


def _boomerang(c: Clip, L: int, plen: int) -> list[int]:
    seq = list(range(c.pre_roll, min(plen, c.pre_roll + c.duration_frames)))
    seq = seq + seq[-2:0:-1] if len(seq) > 2 else seq
    return [seq[j % len(seq)] for j in range(L)] if seq else [0] * L


def global_at(plan: EditPlan, prop: str, frame: int, default: float = 1.0) -> float:
    """A global track's value at `frame` (linear between keyframes; "hold" steps; held past either end)."""
    v = default
    for t in plan.tracks:
        if t.target != "global" or t.prop != prop or not t.keyframes:
            continue
        ks = sorted(t.keyframes, key=lambda k: k.frame)
        v = ks[0].value if frame <= ks[0].frame else ks[-1].value
        for k0, k1 in zip(ks, ks[1:], strict=False):
            if k0.frame <= frame < k1.frame:
                v = k0.value if k1.easing == "hold" else k0.value + (k1.value - k0.value) * (frame - k0.frame) / (k1.frame - k0.frame)
    return v


def paint_for(plan: EditPlan, hexc: str, frame: int) -> str:
    """The colour to paint inside the graded picture so it shows as `hexc` at `frame`: inverts the grade's
    contrast/brightness and the global brightness/contrast tracks (CSS order), so a paper stays one paper
    across a drop that lifts the contrast. Saturation is left alone (papers are near neutral)."""
    g = plan.look.grade
    tc, tb = global_at(plan, "contrast", frame), global_at(plan, "brightness", frame)

    def inv(v: float) -> float:
        v = (v - 0.5) / max(tc, 1e-3) + 0.5
        v = v / max(tb, 1e-3) / max(g.brightness, 1e-3)
        return min(1.0, max(0.0, (v - 0.5) / max(g.contrast, 1e-3) + 0.5))

    return "#" + "".join(f"{round(inv(int(hexc[i:i + 2], 16) / 255) * 255):02x}" for i in (1, 3, 5))


def _catalogue_name(c: Clip, p: dict, no: int) -> str:
    """The entry's caption. `items` [{match, from?, to?, name, line?}] names what is really in the shot (matched on
    the source file name and, optionally, a source-time window); anything unmatched falls back to the file's last
    word. `line` (or the cycling `lines`) is the maker or a fact, never a made-up price."""
    stem = Path(c.source.path).stem if c.source.path else c.id
    t = c.source.start + c.source.duration / 2
    for it in p.get("items") or []:
        if str(it.get("match", "")) in stem and float(it.get("from", -1e9)) <= t < float(it.get("to", 1e9)):
            name, line = str(it["name"]), it.get("line")
            break
    else:
        name, line = noun(c).title(), None
    if line is None:
        lines = p.get("lines") or ([p["tag"]] if p.get("tag") else [])
        line = lines[(no - 1) % len(lines)] if lines else ""
    return f"{name} — {line}" if line else name


def f_catalogue(ctx: Ctx, a, b, clips, p) -> None:
    """Luxury catalogue: every `every`-th shot floats as an object on museum paper, held (boomeranged) until
    the next pick, under a catalogue number and its name; captions and titles in the range are hidden."""
    x, y, w, h = (float(p.get(k, d)) for k, d in (("x", 0.13), ("y", 0.29), ("w", 0.74), ("h", 0.39)))
    paper = str(p.get("paper", "#f3f0ea"))
    ink = str(p.get("ink", "#161514"))
    font = str(p.get("font", "Cormorant Garamond"))
    every = max(1, int(p.get("every", 2)))
    picks = clips[::every]
    if not picks:
        return
    hide = set(str(p.get("hide", "caption,impact,subtitle,title,kinetic")).split(","))
    ctx.plan.texts = [t for t in ctx.plan.texts if not (t.preset in hide and t.from_frame < b and t.from_frame + t.duration_frames > a)]
    steps = []
    no = ctx.catalogue_no or int(p.get("startNo", int(ctx.rng.integers(2, 9)))) - 1
    for k, c in enumerate(picks):
        s = max(a, c.from_frame) if k else a
        e = picks[k + 1].from_frame if k + 1 < len(picks) else b
        if e <= s:
            continue
        steps.append(FxStep(frame=s, cells=[FxCell(x=x, y=y, w=w, h=h, layer=FxLayer(src=c.src, frames=_boomerang(c, e - s, ctx.plen(c))))]))
        no += 1
        ctx.catalogue_no = no
        ctx.plan.texts.append(TextOverlay(text=f"No. {no:02d}", from_frame=s, duration_frames=e - s, preset="subtitle",
                                          position="upper", font_family=font, size=float(p.get("noSize", 44)), color=ink,
                                          weight=500))
        ctx.plan.texts.append(TextOverlay(text=_catalogue_name(c, p, no), from_frame=s,
                                          duration_frames=e - s, preset="subtitle", position="lower", font_family=font,
                                          size=float(p.get("nameSize", 58)), color=ink, weight=500, italic=True))
    ctx.plan.fx.append(FxEvent(kind="panels", from_frame=a, duration_frames=b - a, steps=steps,
                               params={"gutter": 0, "gutterColor": paint_for(ctx.plan, paper, a), "flash": 0, "shadow": 1}))


TECHNIQUES = {
    "ghost": t_ghost, "trails": t_trails, "slitscan": t_slitscan, "datamosh": t_datamosh, "dither": t_dither,
    "pixelsort": t_pixelsort, "glyphs": t_glyphs,
    "remap": f_remap, "panels": f_panels, "mirror": f_mirror, "portal": f_portal, "scan": f_scan,
    "typeMask": f_typemask, "redact": f_redact, "subliminal": f_subliminal, "consent": f_consent, "hud": f_hud,
    "clauses": f_clauses, "blueprint": t_blueprint, "palimpsest": t_palimpsest, "palindrome": f_palindrome,
    "silence": f_silence, "timeline": f_timeline, "catalogue": f_catalogue,
}


# --- concepts --------------------------------------------------------------------------------------------

def concept_names() -> list[str]:
    return sorted(p.name[:-5] for p in resources.files(CONCEPT_PKG).iterdir() if p.name.endswith(".json"))


def load_concept(name: str) -> dict:
    path = Path(name)
    if path.suffix == ".json" and path.exists():
        return json.loads(path.read_text())
    f = resources.files(CONCEPT_PKG) / f"{name}.json"
    if not f.is_file():
        raise ValueError(f"unknown concept {name!r}; known: {', '.join(concept_names())}")
    return json.loads(f.read_text())


def _merge_look(plan: EditPlan, look: dict) -> None:
    if not look:
        return
    cur = plan.look.model_dump()
    for k, v in look.items():
        if isinstance(v, dict) and isinstance(cur.get(k), dict):
            cur[k] = {**cur[k], **v}
        else:
            cur[k] = v
    plan.look = type(plan.look).model_validate(cur)


def apply_concept(plan: EditPlan, recipe: dict, feats: dict[str, np.ndarray], seed: int = 0,
                  public: Path | None = None) -> Ctx:
    """Mutates `plan` (fx events, texts, impacts, clip srcs, look) and returns the context with the treatments
    to run (in order), music mutes and notes."""
    ctx = Ctx(plan=plan, seed=seed, feats=feats, public=public)  # captures the quote before any text goes
    # The base edit's words stay by default. A form that brings its own typography (word_window, terms of
    # service) lists the base presets that would fight it, e.g. "stripTexts": ["impact", "kinetic", "drop"].
    strip = set(recipe.get("stripTexts", []))
    n0 = len(plan.texts)
    plan.texts = [t for t in plan.texts if t.preset not in strip]
    if len(plan.texts) < n0:
        ctx.notes.append(f"dropped {n0 - len(plan.texts)} stylised text(s): {', '.join(sorted(strip))}")
    _merge_look(plan, recipe.get("look", {}))
    for rule in recipe.get("rules", []):
        tech = rule["technique"]
        if tech not in TECHNIQUES:
            raise ValueError(f"unknown technique {tech!r}")
        a, b, clips = resolve(ctx, rule.get("where", {}))
        if b <= a:
            ctx.notes.append(f"{tech}: empty range, skipped")
            continue
        hide = set(rule.get("hideTexts", []))  # base words that would sit on top of this rule's picture
        if hide:
            plan.texts = [t for t in plan.texts
                          if not (t.preset in hide and t.from_frame < b and t.from_frame + t.duration_frames > a)]
        TECHNIQUES[tech](ctx, a, b, clips, dict(rule.get("params", {})))
    plan.fx.sort(key=lambda e: (e.from_frame, 0 if e.kind == "panels" else 1))
    plan.meta.notes = list(plan.meta.notes) + [f"avant {recipe.get('name', '?')}: drop @{ctx.drop}"] + ctx.notes
    return ctx

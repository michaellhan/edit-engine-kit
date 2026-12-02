"""Drop lift at plan time (docs/PLAN.md S2): the drop must be the loudest moment of the edit.

The taste check measures it on the finished video, after the render slot is spent: the first 2 s of the drop
against the loudest level before it (the 95th percentile of the RMS curve up to the 1.5 s leading into the drop).
Starship (2026-11-29) failed it: the launch roar and the song's build were as loud as the drop that should end
them. This runs the same measurement on the plan's own audio before the render: the real mixer
(mixer.mix_to_array) and the real master (loudness gain + true-peak limiter, which squashes a loud drop), measured
exactly as taste.check_audio does. When the drop is short of MARGIN_DB over everything before it, everything before
the drop frame is lowered by the shortfall: dialogue and SFX placed before it, and the music before it (a piece
crossing the drop is split there, so the drop itself is never touched). Then it measures again, up to PASSES times,
because the master turns the whole edit up when its quiet part gets quieter, and the limiter then holds the drop down.

Deterministic: the same plan and media give the same gains. A voice_only piece whose isolated voice is not cached
yet is measured on its original audio (levelled per piece like the real one), so planning never runs demucs.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

import numpy as np

from . import mixer
from .edl import EditPlan, MusicPiece
from .taste import HOP, drop_level, loudest_before_drop

log = logging.getLogger(__name__)

MARGIN_DB = 2.0  # the drop's first 2 s sit this far over the loudest moment before it (taste fails under +1)
MAX_CUT_DB = 8.0  # never lower the build by more than this in all
PASSES = 3


def curve(y: np.ndarray, sr: int = mixer.SR) -> np.ndarray:
    """RMS dBFS per HOP window of a mix (mono sum), as taste.loudness_curve reads the finished video."""
    x = y.mean(axis=1) if y.ndim == 2 else y
    n = int(sr * HOP)
    if x.size < n:
        return np.full(1, -90.0)
    x = x[: x.size // n * n].reshape(-1, n).astype(np.float64)
    return 20 * np.log10(np.sqrt(np.mean(x ** 2, axis=1) + 1e-12) + 1e-9)


def _measurable(mix, cache: Path):
    """The mix as the measurement plays it: voice_only pieces without a cached isolated voice play original."""
    from .voice import _key as voice_key

    m = mix.model_copy(deep=True)
    for d in m.dialogue:
        if not d.voice_only:
            continue
        length = int(round((d.src_end - d.src_start) * mixer.SR))
        try:
            f = cache / "voice" / f"{voice_key(Path(d.path), d.src_start, length / mixer.SR, mixer.SR)}.npy"
            d.voice_only = f.exists() and f.with_suffix(".json").exists()
        except OSError:
            d.voice_only = False
    return m


def mastered_curve(plan: EditPlan, cache: Path) -> np.ndarray:
    mix = _measurable(plan.audio.mix, cache)
    y, _ = mixer.mix_to_array(mix, fps=plan.fps, duration_frames=plan.duration_frames, cache_dir=cache)
    with tempfile.TemporaryDirectory() as tmp:
        y, _ = mixer.master(y, mix.target_lufs, Path(tmp))
    return curve(y)


def lift(db: np.ndarray, drop: float) -> float:
    """dB by which the drop's first 2 s exceed the loudest moment before it."""
    return drop_level(db, drop) - loudest_before_drop(db, drop)


def lower_before(plan: EditPlan, drop_frame: int, cut_db: float) -> None:
    """Everything before drop_frame `cut_db` quieter; the drop and what follows unchanged."""
    mix = plan.audio.mix
    fps = plan.fps
    music: list[MusicPiece] = []
    for m in mix.music:
        n = round((m.src_end - m.src_start) * fps)
        if m.at_frame >= drop_frame:
            music.append(m)
        elif m.at_frame + n <= drop_frame:
            music.append(m.model_copy(update={"gain_db": round(m.gain_db - cut_db, 2)}))
        else:  # crosses the drop: split exactly on the drop frame
            t = round(m.src_start + (drop_frame - m.at_frame) / fps, 4)
            music.append(m.model_copy(update={"src_end": t, "fade_out_frames": 0,
                                              "gain_db": round(m.gain_db - cut_db, 2)}))
            music.append(m.model_copy(update={"src_start": t, "at_frame": drop_frame, "fade_in_frames": 0}))
    mix.music = music
    for d in mix.dialogue:
        if d.at_frame < drop_frame:
            d.gain_db = round(d.gain_db - cut_db, 2)
    for c in mix.sfx:
        if c.at_frame < drop_frame:  # a riser that ENDS on the drop has its hit there and stays
            c.gain_db = round(c.gain_db - cut_db, 2)


def level(plan: EditPlan, drop_frame: int, cache: Path, measure=None) -> list[str]:
    """Make the drop the loudest moment (in place). Returns plan notes. `measure(plan) -> db curve` for tests."""
    if plan.audio is None or plan.audio.mix is None or drop_frame <= int(1.5 * plan.fps):
        return []
    measure = measure or (lambda p: mastered_curve(p, cache))
    drop = drop_frame / plan.fps
    first = now = lift(measure(plan), drop)
    total = 0.0
    for _ in range(PASSES):
        need = MARGIN_DB - now
        if need <= 0.05 or total >= MAX_CUT_DB:
            break
        cut = round(min(need + 0.3, MAX_CUT_DB - total), 1)  # a little over: the master claws some back
        lower_before(plan, drop_frame, cut)
        total += cut
        now = lift(measure(plan), drop)
    if total == 0:
        return [f"drop lift: the drop is {first:+.1f} dB over the loudest moment before it"]
    stop = f"cap {MAX_CUT_DB:.0f} dB" if total >= MAX_CUT_DB - 0.05 else f"{PASSES} passes"
    return [f"drop lift: the drop was {first:+.1f} dB over the loudest moment before it; everything before it "
            f"lowered {total:.1f} dB -> {now:+.1f} dB"
            + ("" if now >= MARGIN_DB - 0.3 else f" (still short of +{MARGIN_DB:.0f}: {stop})")]


def drop_frame(plan: EditPlan) -> int | None:
    """The frame the taste check measures the drop at (taste.drop_seconds: the first montage / drop clip after a
    story, intro or hook section). None when there is nothing before a drop to level: no such clip, or the edit
    opens on its montage (drop_seconds would then name the montage's second shot)."""
    from .taste import drop_seconds

    first = min(plan.clips, key=lambda c: c.from_frame, default=None)
    if first is None or first.section in ("montage", "drop"):
        return None
    d = drop_seconds(plan)
    return None if d is None else round(d * plan.fps)


def guard(plan: EditPlan, cache: Path, measure=None) -> list[str]:
    """level() at the drop the taste check will measure, for any edit path (story / mog, create, remake; treatment
    runs level() itself). Never raises: a level guard must never block a render, and on a failure the plan's mix is
    left exactly as it was built. Returns plan notes (none without a mixed audio track or a drop)."""
    if plan.audio is None or plan.audio.mix is None:
        return []
    f = drop_frame(plan)
    if f is None:
        return []
    built = plan.audio.mix.model_copy(deep=True)
    try:
        return level(plan, f, cache, measure)
    except Exception as exc:  # noqa: BLE001 - a level guard must never block a render
        log.warning("drop lift not measured: %s", exc)
        plan.audio.mix = built
        return [f"drop lift: not measured ({exc})"]

"""Three creative interpretations of the same inputs, meant to differ the way different editors would: in
which part of the song they cut to, how the edit opens, how fast it moves, and how hard it hits. Not seeds.

Each interpretation is a deterministic transform of the chosen Style (pacing, impacts, motion) plus a hook
strategy and plain-language instructions for the storyboard director. `distinctness` measures how two
finished plans actually differ, and the pipeline re-picks a window when a variant comes out too close to
an earlier one.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .edl import EditPlan
from .styles import Style

LENGTHS = (0.5, 1.0, 2.0, 4.0, 8.0)


@dataclass(frozen=True)
class Interpretation:
    name: str
    summary: str
    pace: dict[str, float]  # section -> multiplier on beats per cut (>1 slower), "*" for any other section
    hook: str  # "impact" | "calm" | "motion"
    flash_scale: float  # multiplier on flash spacing in bars (>1 = fewer flashes); 0 disables
    punch_every: int | None  # override motion.punch_every
    instructions: str


INTERPRETATIONS: tuple[Interpretation, ...] = (
    Interpretation(
        "signature", "the style as designed, cut to the strongest part of the song",
        pace={}, hook="impact", flash_scale=1.0, punch_every=None,
        instructions="Make the definitive version of this style: the most arresting shot first, a clear rise "
                     "into the drop, the best shot held on the drop.",
    ),
    Interpretation(
        "slow_burn", "patient and atmospheric: long calm holds, then one big release",
        pace={"drop": 1.0, "*": 2.0}, hook="calm", flash_scale=2.0, punch_every=8,
        instructions="Slow burn: open on a still, atmospheric, beautiful shot and let shots breathe; build "
                     "tension with restraint; save the most powerful shot for the drop. Few effects.",
    ),
    Interpretation(
        "rapid_fire", "high energy from the first frame: fast cutting, mid-action opening, hard hits",
        pace={"intro": 0.5, "groove": 0.5, "build": 0.5, "drop": 0.5, "*": 1.0}, hook="motion", flash_scale=1.0,
        punch_every=2,
        instructions="Rapid fire: open mid-action on the most kinetic shot, relentless momentum, every cut a "
                     "hit; favour movement and close shots; the hardest hits on the drop.",
    ),
)


def get_interpretation(name: str) -> Interpretation:
    for i in INTERPRETATIONS:
        if i.name == name:
            return i
    raise ValueError(f"unknown interpretation {name!r}; choose from {[i.name for i in INTERPRETATIONS]}")


def _snap(beats: float) -> float:
    return min(LENGTHS, key=lambda x: abs(math.log2(max(beats, 0.25)) - math.log2(x)))


def apply_interpretation(style: Style, interp: Interpretation) -> Style:
    """The style transformed for an interpretation (a new Style; the input is not modified)."""
    st = style.model_copy(deep=True)
    if interp.name == "signature":
        return st
    st.name = f"{style.name}+{interp.name}"
    for label, sp in st.cut.pacing.items():
        k = interp.pace.get(label, interp.pace.get("*", 1.0))
        sp.beats_per_cut = _snap(sp.beats_per_cut * k)
        if sp.pattern:
            sp.pattern = [_snap(x * k) for x in sp.pattern]
        if sp.accelerate_to:
            sp.accelerate_to = _snap(sp.accelerate_to * k)
        if sp.hold_first:
            sp.hold_first = _snap(sp.hold_first * max(1.0, k))
        if k > 1 and sp.beats_per_cut >= 4:
            sp.snap = "downbeat"
    if max(interp.pace.values(), default=1.0) > 1:
        st.cut.max_clip_s = max(st.cut.max_clip_s, 4.0)  # long holds must stay reachable
    if min(interp.pace.values(), default=1.0) < 1:
        st.cut.min_clip_s = min(st.cut.min_clip_s, 0.3)
    if interp.flash_scale == 0:
        st.impacts.flash_every_bars = 0
    elif st.impacts.flash_every_bars:
        st.impacts.flash_every_bars = max(1, round(st.impacts.flash_every_bars * interp.flash_scale))
    if interp.punch_every is not None:
        st.motion.punch_every = interp.punch_every
    st.instructions = " ".join(x for x in (style.instructions, interp.instructions) if x)
    return st


# -- how different are two finished plans? -------------------------------------------------------------


def distinctness(a: EditPlan, b: EditPlan) -> dict:
    """Measured differences between two plans: music window overlap (fraction of the shorter), footage
    overlap (Jaccard of segment ids), cut-rate ratio, and whether they open on the same segment."""
    wa = (a.meta.window_start, a.meta.window_end)
    wb = (b.meta.window_start, b.meta.window_end)
    inter = max(0.0, min(wa[1], wb[1]) - max(wa[0], wb[0]))
    win = inter / max(1e-6, min(wa[1] - wa[0], wb[1] - wb[0]))
    sa = {c.source.segment_id for c in a.clips}
    sb = {c.source.segment_id for c in b.clips}
    jac = len(sa & sb) / max(1, len(sa | sb))
    ra = len(a.clips) / max(1e-6, a.duration_frames / a.fps)
    rb = len(b.clips) / max(1e-6, b.duration_frames / b.fps)
    ratio = max(ra, rb) / max(1e-6, min(ra, rb))
    same_hook = a.clips[0].source.segment_id == b.clips[0].source.segment_id
    differs = [win < 0.5, jac < 0.6, ratio >= 1.3, not same_hook]
    return {
        "window_overlap": round(win, 3),
        "footage_jaccard": round(jac, 3),
        "cut_rate_ratio": round(ratio, 3),
        "same_hook": same_hook,
        "dimensions_differing": sum(differs),
        "distinct": sum(differs) >= 2,
    }

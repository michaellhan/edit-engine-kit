"""Critique loop: Gemini watches a low-resolution preview of the edit (with its audio), compares it with the
style / reference description, scores it and proposes a few typed revisions. Code applies them to the
storyboard (and, for pacing, the style), and the planner re-plans deterministically: the critic never
touches timing directly, and its choices pass the same validation as the director's.

Revision kinds (closed vocabulary):
- replace: put another segment in a slot          - swap: exchange two slots' shots
- effect: set a slot's accent (none/punch/flash/slowmo)
- retitle: change or remove the on-screen title (<= 3 words)
- pacing: cut a music section faster or slower (beats per cut halved / doubled within musical lengths)
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from dataclasses import replace as dc_replace

from pydantic import BaseModel, Field

from ..edl import EditPlan
from ..planner import Slot, SlotPick, Storyboard
from ..scenes import Segment
from ..styles import Style
from .footage import SegmentTags
from .gemini import GeminiClient, GeminiUnavailable, Image, video_fps

log = logging.getLogger(__name__)

KINDS = ("replace", "swap", "effect", "retitle", "pacing")
MAX_REVISIONS = 4
LENGTHS = (0.5, 1.0, 2.0, 4.0, 8.0)
ALT_MAX = 30


class Scores(BaseModel):
    hook: int = Field(ge=0, le=10, description="Does the first second stop the scroll?")
    pacing: int = Field(ge=0, le=10, description="Cut rhythm vs the music: holds, builds, hits on the drop")
    coherence: int = Field(ge=0, le=10, description="Shots belong together and serve the topic and arc")
    visual_quality: int = Field(ge=0, le=10, description="Framing, crops, sharpness, no captions/logos")
    style_match: int = Field(ge=0, le=10, description="Matches the target style / references")
    overall: int = Field(ge=0, le=10, description="Would a viral-edit editor post this?")


class Revision(BaseModel):
    kind: str = Field(description="|".join(KINDS))
    slot: int | None = None
    other_slot: int | None = Field(default=None, description="swap only")
    segment_id: str | None = Field(default=None, description="replace only: an id from the alternatives list")
    effect: str | None = Field(default=None, description="effect only: none|punch|flash|slowmo")
    title: str | None = Field(default=None, description="retitle only; empty string removes the title")
    section: str | None = Field(default=None, description="pacing only: intro|groove|build|drop|breakdown|outro")
    direction: str | None = Field(default=None, description="pacing only: faster|slower")
    reason: str = ""


class Critique(BaseModel):
    scores: Scores
    verdict: str = Field(description="Two sentences: what works, what holds it back")
    issues: list[str] = Field(default_factory=list)
    revisions: list[Revision] = Field(default_factory=list, description=f"At most {MAX_REVISIONS}, most important first")


PROMPT = """You are a demanding editor of viral short-form edits. The video above is a low-resolution preview
of an automated {seconds:.0f}-second vertical edit (with its music). Judge it as a viewer would.
Topic: {topic}
Target style: {style} - {style_desc}
{reference}{instructions}On-screen title: {title}
Timeline (slot | music section | length | role | shot | accent):
{timeline}

Alternative shots that are not used yet (id | length | description):
{alternatives}
{history}
Score each dimension 0-10 (be strict: 7+ means genuinely good), give a two-sentence verdict, list the
concrete issues, and propose at most {max_rev} revisions that would most improve the edit, most important
first. Revision kinds: replace (slot + segment_id from the alternatives, which must be at least as long as
the slot), swap (slot + other_slot), effect (slot + none|punch|flash|slowmo), retitle (title of at most 3
words, or "" for none), pacing (section + faster|slower). Propose nothing if the edit is already good.
Do not output timestamps."""


def _tags(seg: Segment) -> SegmentTags:
    return SegmentTags.model_validate(seg.tags) if seg.tags else SegmentTags(segment_id=seg.id)


def _timeline(plan: EditPlan, by_id: dict[str, Segment]) -> str:
    accents: dict[int, list[str]] = {}
    for imp in plan.impacts:
        accents.setdefault(imp.frame, []).append(imp.kind)
    lines = []
    for i, c in enumerate(plan.clips):
        seg = by_id.get(c.source.segment_id)
        desc = _tags(seg).description if seg else ""
        acc = ",".join(sorted(set(accents.get(c.from_frame, [])))) + (" slowmo" if c.speed < 1 else "")
        lines.append(f"slot {i} | {c.section or '?'} | {c.duration_frames / plan.fps:.2f}s | {c.role or '-'} | "
                     f"{c.source.segment_id}{f' {desc!r}' if desc else ''} | {acc.strip() or '-'}")
    return "\n".join(lines)


def _alternatives(plan: EditPlan, segments: list[Segment], limit: int = ALT_MAX) -> list[Segment]:
    """Unused segments the critic may swap in, best first. Leaves out pieces of shots the planner would
    reject (already at its per-shot cap) and captioned or logo-marked segments when there are enough
    others: on real footage the critic kept asking for a replacement the cap rejected, and once "fixed" a
    captioned clip with another piece of the same captioned news package."""
    used = {c.source.segment_id for c in plan.clips}
    by_id = {s.id: s for s in segments}
    shots = Counter((by_id[c.source.segment_id].source, by_id[c.source.segment_id].shot_index)
                    for c in plan.clips if c.source.segment_id in by_id)
    n_shots = len({(s.source, s.shot_index) for s in segments}) or 1
    cap = max(2, math.ceil(1.5 * len(plan.clips) / n_shots))
    rest = [s for s in segments if s.id not in used and shots[(s.source, s.shot_index)] < cap]
    clean = [s for s in rest if not {"text", "watermark"} & set(s.flags)]
    if len(clean) >= min(limit, 5):
        rest = clean
    rest.sort(key=lambda s: -(0.5 * _tags(s).visual_impact + 0.5 * _tags(s).cinematic_quality) * s.quality)
    return rest[:limit]


def _reference_text(style: Style) -> str:
    ref = style.reference or {}
    if not ref:
        return ""
    bits = [f"{ref.get('cuts_per_second', 0):.2f} cuts/s", f"median shot {ref.get('beats_per_cut', 0):.1f} beats",
            f"{ref.get('on_beat', 0):.0%} of cuts on the beat", f"flashes {ref.get('flash_rate', 0):.2f}/s"]
    out = f"The style was learned from reference edits that measure: {', '.join(bits)}.\n"
    insight = ref.get("insight") or {}
    for k in ("aesthetic", "narrative", "typography", "composition", "grade"):
        if insight.get(k):
            out += f"Reference {k}: {insight[k]}\n"
    return out


def history_text(rounds: list[tuple[int, int, list[str]]]) -> str:
    """Earlier rounds as (version, overall score, revisions applied after it), so the critic builds on its
    own earlier advice instead of reversing it (seen on real footage: it asked for a faster drop, then
    complained about rapid cutting in the next round)."""
    if not rounds:
        return ""
    lines = [f"- v{v} scored {sc}/10; then applied: {'; '.join(applied) or 'nothing'}" for v, sc, applied in rounds]
    return ("\nEarlier rounds of this critique (this preview is the result of the revisions listed last):\n"
            + "\n".join(lines) + "\nDo not reverse an earlier revision unless the preview shows it made the edit "
            "worse; focus on what is still holding the edit back.\n")


def critique(client: GeminiClient, preview: bytes, plan: EditPlan, segments: list[Segment], style: Style,
             topic: str | None, history: str = "") -> Critique:
    """One critic call (raises GeminiUnavailable). `preview` is an MP4 (low resolution, with audio).
    `history` (from history_text) describes earlier rounds of the loop."""
    by_id = {s.id: s for s in segments}
    alts = _alternatives(plan, segments)
    prompt = PROMPT.format(
        seconds=plan.duration_frames / plan.fps, topic=topic or "(none given)", style=style.name,
        style_desc=style.description, reference=_reference_text(style),
        instructions=f"Creative instructions: {style.instructions}\n" if style.instructions else "",
        title=repr(plan.texts[0].text) if plan.texts else "(none)",
        timeline=_timeline(plan, by_id),
        alternatives="\n".join(f"{s.id} | {s.duration:.1f}s | {_tags(s).description or '-'}"
                               f"{' | issues: ' + ','.join(s.flags) if s.flags else ''}" for s in alts) or "(none)",
        max_rev=MAX_REVISIONS, history=history,
    )
    c = client.generate("critic", prompt, Critique, images=[Image(preview, mime="video/mp4", label="preview:",
                                                                    fps=video_fps(plan.duration_frames / plan.fps))],
                        temperature=0.2)
    c.revisions = c.revisions[:MAX_REVISIONS]
    return c


def _snap(beats: float) -> float:
    return min(LENGTHS, key=lambda x: abs(math.log2(max(beats, 0.25)) - math.log2(x)))


def apply_revisions(
    critique_: Critique, storyboard: Storyboard, style: Style, segments: list[Segment], n_slots: int
) -> tuple[Storyboard, Style, list[str]]:
    """New storyboard and style with the critic's revisions applied, plus a note per revision (applied or
    why not). Picks are only proposals: the planner validates them again when re-planning."""
    sb = dc_replace(storyboard, picks=[dc_replace(p) for p in storyboard.picks], notes=list(storyboard.notes))
    while len(sb.picks) < n_slots:
        sb.picks.append(SlotPick())
    st = style.model_copy(deep=True)
    known = {s.id for s in segments}
    notes: list[str] = []

    def ok_slot(i: int | None) -> bool:
        return i is not None and 0 <= i < n_slots

    for r in critique_.revisions:
        kind = r.kind.strip().lower()
        if kind == "replace" and ok_slot(r.slot) and r.segment_id in known:
            sb.picks[r.slot] = dc_replace(sb.picks[r.slot], segment_id=r.segment_id)
            notes.append(f"replace slot {r.slot} -> {r.segment_id}")
        elif kind == "swap" and ok_slot(r.slot) and ok_slot(r.other_slot) and r.slot != r.other_slot:
            a, b = sb.picks[r.slot], sb.picks[r.other_slot]
            sb.picks[r.slot] = dc_replace(a, segment_id=b.segment_id)
            sb.picks[r.other_slot] = dc_replace(b, segment_id=a.segment_id)
            notes.append(f"swap slots {r.slot} and {r.other_slot}")
        elif kind == "effect" and ok_slot(r.slot) and r.effect in ("none", "punch", "flash", "slowmo"):
            p = sb.picks[r.slot]
            sb.picks[r.slot] = dc_replace(p, punch=r.effect == "punch", flash=r.effect == "flash",
                                          speed=0.5 if r.effect == "slowmo" else 1.0)
            notes.append(f"effect slot {r.slot} -> {r.effect}")
        elif kind == "retitle" and r.title is not None:
            words = r.title.strip().split()
            sb.title = " ".join(words[:3]) or None
            notes.append(f"retitle -> {sb.title!r}")
        elif kind == "pacing" and r.section in st.cut.pacing and r.direction in ("faster", "slower"):
            sp = st.cut.pacing[r.section]
            k = 0.5 if r.direction == "faster" else 2.0
            new = _snap(sp.beats_per_cut * k)
            if new == sp.beats_per_cut:
                notes.append(f"pacing {r.section} {r.direction}: already at the limit")
                continue
            sp.beats_per_cut = new
            sp.pattern = [_snap(x * k) for x in sp.pattern] if sp.pattern else None
            if sp.accelerate_to:
                sp.accelerate_to = _snap(sp.accelerate_to * k)
            st.cut.max_clip_s = max(st.cut.max_clip_s, 4.0) if k > 1 else st.cut.max_clip_s
            st.cut.min_clip_s = min(st.cut.min_clip_s, 0.3) if k < 1 else st.cut.min_clip_s
            notes.append(f"pacing {r.section} -> {new:g} beats per cut")
        else:
            notes.append(f"ignored invalid revision: {r.model_dump(exclude_none=True)}")
    return sb, st, notes


def remap_picks(storyboard: Storyboard, old_slots: list[Slot], new_slots: list[Slot],
                segments: list[Segment] | None = None) -> Storyboard:
    """After a pacing change the slots move: each new slot inherits the pick of the old slot that covered its
    start (the first new slot of a drop keeps the hero). A later piece of a split slot gets no accents and,
    when `segments` is given, an unused shot from the same source as its parent's pick, so cutting faster
    stays on the chosen material instead of pulling in whatever the generic ranking likes (seen on real
    footage: a faster drop filled its new slots with off-theme daytime shots). The planner validates it."""
    by_id = {s.id: s for s in segments or []}
    used = {p.segment_id for p in storyboard.picks if p.segment_id}
    picks = []
    for ns in new_slots:
        src = next((k for k, os in enumerate(old_slots) if os.start <= ns.start < os.end), None)
        p = storyboard.picks[src] if src is not None and src < len(storyboard.picks) else SlotPick()
        if src is not None and old_slots[src].start != ns.start:  # a later piece of a split slot
            parent = by_id.get(p.segment_id or "")
            sibling = None
            if parent is not None:
                need = (ns.end - ns.start) / 30.0
                cands = [s for s in segments if s.source == parent.source and s.id not in used
                         and s.shot_index != parent.shot_index and s.duration >= need]
                cands.sort(key=lambda s: (-s.quality, s.start))
                sibling = cands[0].id if cands else None
            if sibling:
                used.add(sibling)
            p = dc_replace(p, segment_id=sibling, punch=False, flash=False, speed=1.0, role=p.role)
        picks.append(p)
    return dc_replace(storyboard, picks=picks)


__all__ = ["Critique", "Revision", "Scores", "apply_revisions", "critique", "history_text", "remap_picks",
           "GeminiUnavailable"]

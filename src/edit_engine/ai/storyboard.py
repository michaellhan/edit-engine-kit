"""Storyboard director: concept, opening hook, which shot goes in which slot, hero shots on climaxes, and
effect hints, chosen from tagged footage.

The slots come from the music (planner.plan_slots): their number, order and frame lengths are fixed before
the director runs. The director only fills them, and the planner validates every choice
(planner._validated_picks): unknown or too-short segments, back-to-back repeats, and slow motion the style
does not allow are dropped and replaced by the planner's own choice. So the model can make the edit better
but cannot break its timing.

`heuristic_storyboard` makes the same kind of decisions offline from the tags (Gemini or heuristic).
"""

from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from ..audio import AudioAnalysis, Window
from ..planner import Slot, SlotPick, Storyboard
from ..scenes import Segment
from ..styles import Style
from .footage import MOMENTS, SegmentTags
from .gemini import GeminiClient, GeminiUnavailable

log = logging.getLogger(__name__)

ROLES = ("hook", "build", "drop", "hero", "breakdown", "outro", "intro", "transition", "filler")
EFFECTS = ("none", "punch", "flash", "slowmo")
CATALOG_MAX = 60
HOOK_WORDS = {"impact": "most arresting", "calm": "stillest, most beautiful", "motion": "most kinetic"}
SECTION_ROLE = {"intro": "intro", "groove": "filler", "build": "build", "drop": "drop", "breakdown": "breakdown",
                "outro": "outro"}


class SlotChoice(BaseModel):
    slot: int
    segment_id: str
    role: str = Field(description="|".join(ROLES))
    effect: str = Field(default="none", description="|".join(EFFECTS))


class StoryboardResponse(BaseModel):
    concept: str = Field(description="One or two sentences: the idea and arc of this edit")
    title: str | None = Field(default=None, description="On-screen title, at most 3 words, or null")
    slots: list[SlotChoice]


def _tags(seg: Segment) -> SegmentTags:
    return SegmentTags.model_validate(seg.tags) if seg.tags else SegmentTags(segment_id=seg.id)


def _score(seg: Segment, want: str) -> float:
    t = _tags(seg)
    base = {"hook": 0.7 * t.visual_impact + 0.3 * t.cinematic_quality,
            "hook_calm": 0.6 * t.cinematic_quality + 0.4 * (1.0 - t.movement),
            "hook_motion": 0.6 * t.movement + 0.4 * t.visual_impact,
            "hero": 0.5 * t.visual_impact + 0.5 * t.cinematic_quality}.get(want, t.visual_impact)
    moment = {"hook_calm": "breakdown", "hook_motion": "drop"}.get(want, want)  # tag that backs the strategy
    return base * seg.quality + (0.25 if moment in t.suitable_for else 0.0)


def heuristic_storyboard(slots: list[Slot], segments: list[Segment], style: Style, fps: int = 30,
                         hook: str = "impact") -> Storyboard:
    """Offline director: a hook chosen by strategy ("impact": the most arresting shot; "calm": a still,
    beautiful shot, in slow motion where the style allows; "motion": the most kinetic shot), best-quality
    high-impact shots as heroes on each drop, section-appropriate roles elsewhere (the planner fills those)."""
    picks = [SlotPick(role=SECTION_ROLE.get(s.section, "")) for s in slots]
    used: set[str] = set()

    def best(slot: Slot, want: str, speed: float = 1.0) -> Segment | None:
        need = slot.frames / fps * speed
        cands = [s for s in segments if s.id not in used and s.duration + 1e-6 >= need]
        return max(cands, key=lambda s: (_score(s, want), -s.start), default=None)

    if slots:
        calm_ok = slots[0].energy == "low" or (hook == "calm" and slots[0].energy != "high")
        slow = style.motion.slowmo if (style.motion.slowmo and calm_ok and hook != "motion") else None
        want = {"calm": "hook_calm", "motion": "hook_motion"}.get(hook, "hook")
        first = best(slots[0], want, slow or 1.0)
        if first is not None:
            picks[0] = SlotPick(segment_id=first.id, role="hook", speed=slow or 1.0)
            used.add(first.id)
    for s in slots:
        if s.drop_start:
            hero = best(s, "hero")
            if hero is not None:
                picks[s.index] = SlotPick(segment_id=hero.id, role="hero", punch=True)
                used.add(hero.id)
    hook_desc = next((p.segment_id for p in picks if p.role == "hook"), None)
    return Storyboard(
        concept=f"{style.name}: open on the {HOOK_WORDS.get(hook, 'most arresting')} shot ({hook_desc}), "
                "hold the best shot on each drop",
        picks=picks,
        director="heuristic",
    )


def _catalog(segments: list[Segment], limit: int = CATALOG_MAX) -> list[Segment]:
    # Segments Gemini has looked at come first: heuristic tags carry scores but no description, and a real
    # dance job opened on an undescribed, washed-out blur that only looked strong by its heuristic scores.
    ranked = sorted(segments, key=lambda s: (_tags(s).source != "gemini",
                                             -(0.5 * _tags(s).visual_impact + 0.5 * _tags(s).cinematic_quality) * s.quality))
    by_src: dict[str, list[Segment]] = {}
    for s in ranked:
        by_src.setdefault(s.source, []).append(s)
    out: list[Segment] = []
    queues = list(by_src.values())
    while len(out) < limit and any(queues):
        for q in queues:
            if q and len(out) < limit:
                out.append(q.pop(0))
    return sorted(out, key=lambda s: (s.source, s.start))


def _line(seg: Segment) -> str:
    t = _tags(seg)
    bits = [f"{seg.id}", f"{seg.duration:.1f}s", f"{t.shot_type}/{t.camera_motion}",
            f"move {t.movement:.1f} impact {t.visual_impact:.1f} quality {t.cinematic_quality:.1f}"]
    if t.suitable_for:
        bits.append("suits " + ",".join(t.suitable_for))
    if t.description:
        bits.append(f'"{t.description}"')
    if t.subjects:
        bits.append("shows " + ", ".join(t.subjects[:3]))
    if t.emotion:
        bits.append(f"mood {t.emotion}")
    # every soft QC flag the viewer would notice (low_contrast was missing: a real job then filled 7 of 23
    # slots with near-black frames of a rocket streak in the night sky)
    issues = sorted({*t.issues, *[f for f in seg.flags
                                  if f in ("text", "watermark", "blurry", "low_contrast", "wide_subject")]})
    if issues:
        bits.append("issues " + ",".join(issues))
    return " | ".join(bits)


PROMPT = """You are the storyboard director of a {seconds:.0f}-second vertical TikTok edit.
Topic: {topic}
Style: {style} - {style_desc}
{instructions}
The music is already cut into {n} slots (fixed; you cannot change their number, order or length):
{slots}

Footage (id | length | shot/camera | scores 0-1 | suited moments | description | subjects | mood | issues):
{catalog}

Choose a segment id for EVERY slot (slot 0..{last}). A segment must be at least as long as its slot
(twice as long if you ask for slowmo). Build an arc, not a list of nice shots:
- slot 0 is the hook: the single most scroll-stopping shot that is relevant to the topic;
- put your strongest hero shot on the first slot of each drop and give it effect "punch";
- builds should rise in movement and intensity; breakdowns and intros can breathe;
- keep it coherent with the topic and mood; skip off-topic or flawed shots (captions, logos, blur) unless
  nothing else fits; never use the same segment in two adjacent slots and avoid repeats overall;
- vary what is on screen: no single landmark or subject in more than about a third of the slots, unless
  the footage offers nothing else that fits; ids are source#shot.piece, and pieces of one shot look alike,
  so use at most two pieces of the same shot;
- group related shots into short sequences (2-4 slots of one place, time of day or action) that follow
  the arc, instead of alternating between sources on every cut;
- effects are optional accents: "punch" (zoom hit), "flash" (white flash on the cut), "slowmo" (only in
  calm slots); use "none" for most slots. Avoid generic motivational-montage choices.
Write a concept (the idea and arc in 1-2 sentences) and optionally a title of at most 3 words.
Never output timestamps."""


def gemini_storyboard(
    client: GeminiClient,
    slots: list[Slot],
    segments: list[Segment],
    style: Style,
    audio: AudioAnalysis,
    window: Window,
    topic: str | None,
    instructions: str = "",
    fps: int = 30,
) -> Storyboard:
    """Ask the director model for a storyboard; raises GeminiUnavailable (callers fall back)."""
    cat = _catalog(segments)
    slot_lines = "\n".join(
        f"slot {s.index}: {s.section or 'section ?'}{' (DROP starts here)' if s.drop_start else ''}"
        f"{' (new section)' if s.section_start and not s.drop_start else ''}, energy {s.energy}, "
        f"{s.beats:g} beats = {s.frames / fps:.2f} s"
        for s in slots
    )
    prompt = PROMPT.format(
        seconds=window.duration, topic=topic or "(none given; infer from the footage)", style=style.name,
        style_desc=style.description, instructions=(f"Creative instructions: {instructions}\n" if instructions else ""),
        n=len(slots), slots=slot_lines, catalog="\n".join(_line(s) for s in cat), last=len(slots) - 1,
    )
    resp = client.generate("director", prompt, StoryboardResponse, temperature=0.5)
    known = {s.id for s in segments}
    picks = [SlotPick(role=SECTION_ROLE.get(s.section, "")) for s in slots]
    notes: list[str] = []
    bad = 0
    for c in resp.slots:
        if not 0 <= c.slot < len(slots):
            continue
        if c.segment_id not in known:
            bad += 1
            continue
        eff = c.effect if c.effect in EFFECTS else "none"
        role = c.role if c.role in ROLES else picks[c.slot].role
        picks[c.slot] = SlotPick(segment_id=c.segment_id, role=role, speed=0.5 if eff == "slowmo" else 1.0,
                                 punch=eff == "punch", flash=eff == "flash")
    if bad:
        notes.append(f"director: {bad} unknown segment ids ignored")
    missing = sum(1 for p in picks if p.segment_id is None)
    if missing:
        notes.append(f"director: {missing}/{len(slots)} slots left to the planner")
    title = (resp.title or "").strip() or None
    if title and len(title.split()) > 4:
        title = " ".join(title.split()[:3])
    return Storyboard(concept=resp.concept.strip(), title=title, picks=picks, director="gemini", notes=notes)


def make_storyboard(
    client: GeminiClient | None,
    slots: list[Slot],
    segments: list[Segment],
    style: Style,
    audio: AudioAnalysis,
    window: Window,
    topic: str | None,
    instructions: str = "",
    fps: int = 30,
    hook: str = "impact",
) -> Storyboard:
    if client is not None and client.available:
        try:
            return gemini_storyboard(client, slots, segments, style, audio, window, topic, instructions, fps)
        except GeminiUnavailable as exc:
            log.warning("storyboard director unavailable (%s); using heuristic storyboard", exc)
            sb = heuristic_storyboard(slots, segments, style, fps, hook)
            sb.notes.append(f"gemini storyboard failed: {str(exc)[:160]}")
            return sb
    return heuristic_storyboard(slots, segments, style, fps, hook)


__all__ = ["MOMENTS", "StoryboardResponse", "gemini_storyboard", "heuristic_storyboard", "make_storyboard"]

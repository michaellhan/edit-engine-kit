"""Deterministic edit planner: beats + segments + style  ->  EditPlan.

Every timestamp is derived from measured audio features and quantized to integer frames here, once.
Randomness (clip choice tie-breaks, in-points) comes only from a seeded RNG, so a given input + seed
always produces the same edit.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field, replace

import numpy as np

from .audio import AudioAnalysis, Window
from .edl import AudioTrack, Clip, ClipSource, EditPlan, Impact, Look, PlanMeta, TextOverlay
from .scenes import Segment
from .styles import Energy, Style

TARGET_MOTION: dict[str, float] = {"low": 0.25, "mid": 0.55, "high": 0.85}


def energy_class(e: float) -> Energy:
    return "high" if e >= 0.7 else "mid" if e >= 0.4 else "low"


def beat_grid(audio: AudioAnalysis, window: Window, fps: int) -> tuple[list[int], int]:
    """Beat positions inside the window as frames relative to the window start (always starting at 0)."""
    total = int(round(window.duration * fps))
    frames = sorted(
        {
            int(round((b - window.start) * fps))
            for b in audio.beats
            if window.start - 1e-3 <= b <= window.end + 1e-3
        }
    )
    frames = [f for f in frames if 0 <= f < total]
    if not frames or frames[0] > 1:
        frames.insert(0, 0)
    else:
        frames[0] = 0
    return frames, total


@dataclass(frozen=True)
class Slot:
    """One clip position on the timeline, fixed by the music (the director fills it, never moves it)."""

    index: int
    start: int  # frame, relative to the window start
    end: int
    energy: Energy
    section: str
    beats: float  # length in beats
    section_start: bool  # first slot of a music section
    drop_start: bool  # first slot of a drop (the climax hit)

    @property
    def frames(self) -> int:
        return self.end - self.start


@dataclass
class SlotPick:
    """A director's choice for one slot. Validated by the planner before use."""

    segment_id: str | None = None
    role: str = ""
    speed: float = 1.0  # < 1 = slow motion (prep retimes the source)
    punch: bool = False
    flash: bool = False


@dataclass
class Storyboard:
    concept: str = ""
    title: str | None = None
    picks: list[SlotPick] = field(default_factory=list)  # one per slot, in slot order
    director: str = "heuristic"
    notes: list[str] = field(default_factory=list)


def plan_slots(audio: AudioAnalysis, window: Window, style: Style, fps: int = 30) -> list[Slot]:
    cuts, energies, _, sections = cut_points(audio, window, style, fps)
    spb = 60.0 / max(audio.tempo, 1e-6)
    slots = []
    for i in range(len(cuts) - 1):
        sec = sections[i]
        start = i == 0 or sec != sections[i - 1]
        slots.append(Slot(i, cuts[i], cuts[i + 1], energies[i], sec, round((cuts[i + 1] - cuts[i]) / fps / spb, 2),
                          start, start and sec == "drop"))
    return slots


SECTION_ENERGY: dict[str, Energy] = {
    "intro": "low", "breakdown": "low", "outro": "low", "groove": "mid", "build": "mid", "drop": "high",
}


def cut_points(
    audio: AudioAnalysis, window: Window, style: Style, fps: int
) -> tuple[list[int], list[Energy], list[int], list[str]]:
    """Choose cut frames. Returns (cut frames incl. 0 and end, energy per clip, beat frames, section per clip).

    With detected music structure, cuts follow per-section pacing (style.cut.pacing): every phrase line and
    section start is a cut, a pattern restarts on each phrase, builds accelerate, drops open on a held hero
    shot, calm sections cut on bar lines. Not every beat is a cut. Without structure, falls back to the
    energy-class rule."""
    m = audio.music
    if not m.sections or len(audio.beats) < 16:
        cuts, energies, beats = _energy_cut_points(audio, window, style, fps)
        return cuts, energies, beats, [""] * len(energies)
    return _structured_cut_points(audio, window, style, fps)


def _structured_cut_points(
    audio: AudioAnalysis, window: Window, style: Style, fps: int
) -> tuple[list[int], list[Energy], list[int], list[str]]:
    m = audio.music
    beat_frames, total = beat_grid(audio, window, fps)
    rules = style.cut
    min_f = max(1, int(math.ceil(rules.min_clip_s * fps)))
    max_f = int(rules.max_clip_s * fps)
    bt = np.asarray(audio.beats)
    idx = [i for i, b in enumerate(audio.beats) if window.start - 1e-3 <= b < window.end - 1e-3]
    if len(idx) < 2:
        cuts, energies, beats = _energy_cut_points(audio, window, style, fps)
        return cuts, energies, beats, [""] * len(energies)

    def frame_of(t: float) -> int:
        return int(round((t - window.start) * fps))

    # Positions on a half-beat lattice (beat i -> 2i, its "and" -> 2i+1), so 8th-note cuts are possible.
    def pos_frame(pos: int) -> int:
        i, half = divmod(pos, 2)
        if i + 1 < len(bt):
            t = bt[i] + (0.5 * (bt[i + 1] - bt[i]) if half else 0.0)
        else:
            t = bt[min(i, len(bt) - 1)]
        return frame_of(float(t))

    in_bar = m.beat_in_bar
    phrase_set = {round(p, 3) for p in m.phrases}
    forced = {2 * idx[0]}
    for i in idx:
        t = round(audio.beats[i], 3)
        if t in phrase_set or any(abs(sec.start - audio.beats[i]) < 1e-3 for sec in m.sections):
            forced.add(2 * i)
    forced_sorted = sorted(forced) + [2 * (idx[-1] + 1)]

    cut_pos: list[int] = []
    labels: list[str] = []
    for a, b in zip(forced_sorted[:-1], forced_sorted[1:], strict=True):
        sec = m.section_at(audio.beats[a // 2])
        label = sec.label if sec else "groove"
        pace = rules.pacing_for(label)
        sec_first = sec is not None and a // 2 == sec.start_beat
        p, k, held = a, 0, False
        while p < b:
            cut_pos.append(p)
            labels.append(label)
            if sec_first and not held and pace.hold_first:
                step, held = pace.hold_first, True
            elif pace.pattern:
                step = pace.pattern[k % len(pace.pattern)]
                k += 1
            else:
                step = pace.beats_per_cut
            if pace.accelerate_to is not None and sec is not None:
                prog = (p / 2 - sec.start_beat) / max(1, sec.end_beat - sec.start_beat)
                step = step + (pace.accelerate_to - step) * min(1.0, max(0.0, prog))
            i = p // 2
            # 8th-note steps only where the music actually has an 8th pulse.
            sub = m.beat_subdivision[i] if i < len(m.beat_subdivision) else 1
            halves = max(1, int(round(step * 2))) if sub >= 2 else max(2, int(round(step)) * 2)
            nxt = p + halves
            if pace.snap == "downbeat" and in_bar:
                while nxt < b and nxt // 2 < len(in_bar) and (nxt % 2 or in_bar[nxt // 2] != 0):
                    nxt += 1
            p = nxt

    frames = [min(max(pos_frame(p), 0), total) for p in cut_pos]
    cuts, sec_labels = [0], [labels[0]]
    for f, lab in zip(frames[1:], labels[1:], strict=True):
        if f - cuts[-1] >= min_f and total - f >= min_f:
            cuts.append(f)
            sec_labels.append(lab)
    cuts.append(total)
    # Split holds that exceed the max clip length on the beat grid (no new section).
    out, out_labels = [cuts[0]], []
    for (a, b), lab in zip(zip(cuts[:-1], cuts[1:], strict=True), sec_labels, strict=True):
        while b - a > max_f:
            inner = [f for f in beat_frames if a + min_f <= f <= a + max_f and b - f >= min_f]
            if not inner:
                break
            a = inner[-1]
            out.append(a)
            out_labels.append(lab)
        out.append(b)
        out_labels.append(lab)
    cuts = out
    energies: list[Energy] = []
    for (a, _b), lab in zip(zip(cuts[:-1], cuts[1:], strict=True), out_labels, strict=True):
        measured = energy_class(audio.mean_energy(window.start + a / fps, window.start + _b / fps))
        base = SECTION_ENERGY.get(lab, measured)
        energies.append("high" if "high" in (base, measured) and lab != "breakdown" else base)
    return cuts, energies, beat_frames, out_labels


def _energy_cut_points(
    audio: AudioAnalysis, window: Window, style: Style, fps: int
) -> tuple[list[int], list[Energy], list[int]]:
    """Fallback: cut every N beats by section energy class."""
    beats, total = beat_grid(audio, window, fps)
    rules = style.cut
    min_f = max(1, int(math.ceil(rules.min_clip_s * fps)))
    max_f = int(rules.max_clip_s * fps)

    cuts: list[int] = [0]
    energies: list[Energy] = []
    i = 0
    while i < len(beats):
        t = window.start + beats[i] / fps
        cls = energy_class(audio.mean_energy(t, t + 60.0 / max(audio.tempo, 1.0)))
        n = rules.beats_per_cut[cls]
        if i == 0:
            n = max(n, rules.intro_hold_beats)
        j = i + n
        # Respect max clip length by cutting earlier on the grid (never below one beat).
        while j > i + 1 and j < len(beats) and beats[j] - cuts[-1] > max_f:
            j -= 1
        # Respect min clip length by extending to later beats.
        while j < len(beats) and beats[j] - cuts[-1] < min_f:
            j += 1
        end = beats[j] if j < len(beats) else total
        energies.append(cls)
        cuts.append(end)
        i = j
        if end >= total:
            break
    cuts[-1] = total
    # A sliver at the end gets merged into the previous clip.
    if len(cuts) > 2 and cuts[-1] - cuts[-2] < min_f:
        del cuts[-2]
        energies.pop()
    return cuts, energies, beats


def _rank_norm(values: list[float]) -> list[float]:
    if len(values) <= 1:
        return [0.5] * len(values)
    order = np.argsort(np.argsort(values))
    return (order / (len(values) - 1)).tolist()


def assign_segments(
    slots: list[tuple[int, int, Energy]],
    segments: list[Segment],
    fps: int,
    rng: np.random.Generator,
    fixed: dict[int, tuple[Segment, float]] | None = None,
) -> list[tuple[Segment, float]]:
    """Pick a segment and in-point for each (start, end, energy) slot. `fixed` slots (a director's validated
    choices: slot -> (segment, speed)) are kept, get a centred in-point, and count toward reuse penalties."""
    fixed = fixed or {}
    # director-chosen footage, including neighbouring pieces a pick was extended into
    fixed_ids = {s.id for s in segments for f, _ in fixed.values()
                 if s.source == f.source and s.start < f.end - 1e-3 and f.start < s.end - 1e-3}
    if not segments:
        raise ValueError("No usable segments in the source footage.")
    m_norm = dict(zip((s.id for s in segments), _rank_norm([s.motion for s in segments]), strict=True))
    s_norm = dict(zip((s.id for s in segments), _rank_norm([s.sharpness for s in segments]), strict=True))
    usage: Counter[str] = Counter()
    shot_usage: Counter[tuple[str, int]] = Counter()  # pieces of one long shot look alike
    picks: list[tuple[Segment, float]] = []
    prev: Segment | None = None
    for i, (start, end, cls) in enumerate(slots):
        need = (end - start) / fps
        if i in fixed:
            seg, speed = fixed[i]
            picks.append((seg, round(seg.start + max(0.0, seg.duration - need * speed) * 0.5, 4)))
            usage[seg.id] += 1
            shot_usage[(seg.source, seg.shot_index)] += 1
            prev = seg
            continue
        nxt = fixed[i + 1][0] if i + 1 in fixed else None
        best, best_score = segments[0], -1e9
        for seg in segments:
            score = -abs(m_norm[seg.id] - TARGET_MOTION[cls]) + 0.25 * s_norm[seg.id]
            score -= 0.9 * usage[seg.id] + 0.3 * shot_usage[(seg.source, seg.shot_index)]
            if prev is not None:
                if seg.source == prev.source:
                    # mild: short same-source sequences read as intentional; a strong penalty made fills
                    # rotate through the sources like a round-robin (seen on real footage)
                    score -= 0.15
                    if seg.shot_index == prev.shot_index:
                        score -= 0.8
            if nxt is not None and seg.source == nxt.source and seg.shot_index == nxt.shot_index:
                score -= 0.6
            if seg.id in fixed_ids:
                score -= 0.5  # keep the director's shots for the moments it chose them for
            if seg.duration + 1e-6 < need:
                score -= 1.0
            if seg.brightness < 0.05:
                score -= 0.8
            score -= 1.0 * (1.0 - seg.quality)  # QC soft flags (blur, captions, logo, washed out)
            score += float(rng.uniform(0.0, 0.12))
            if score > best_score:
                best, best_score = seg, score
        slack = max(0.0, best.duration - need)
        k = usage[best.id]
        frac = float(rng.uniform(0.15, 0.85)) if k == 0 else (0.5 + 0.618 * k) % 1.0
        picks.append((best, round(best.start + slack * frac, 4)))
        usage[best.id] += 1
        shot_usage[(best.source, best.shot_index)] += 1
        prev = best
    return picks


def plan_impacts(
    audio: AudioAnalysis,
    window: Window,
    style: Style,
    fps: int,
    cuts: list[int],
    energies: list[Energy],
    sections: list[str] | None = None,
    hints: list[SlotPick] | None = None,
) -> list[Impact]:
    total = cuts[-1]
    rules = style.impacts
    in_win = [
        (o, s) for o, s in zip(audio.onsets, audio.onset_strength, strict=True) if window.start <= o < window.end - 0.05
    ]
    candidates: list[Impact] = []
    if in_win:
        thresh = float(np.percentile([s for _, s in in_win], rules.onset_percentile))
        inner_cuts = np.array(cuts[1:-1]) if len(cuts) > 2 else np.array([], dtype=int)
        for o, s in in_win:
            if s < thresh:
                continue
            f = int(round((o - window.start) * fps))
            if f <= 0 or f >= total - 2:
                continue
            near = inner_cuts[np.abs(inner_cuts - f) <= 2] if len(inner_cuts) else []
            if len(near):
                candidates.append(Impact(frame=int(near[0]), kind="flash", intensity=s, duration_frames=rules.flash_frames))
            else:
                clip_idx = min(max(0, int(np.searchsorted(cuts, f, side="right")) - 1), len(energies) - 1)
                label = sections[clip_idx] if sections else ""
                allowed = label in rules.shake_sections if label else energies[clip_idx] != "low"
                if allowed:
                    candidates.append(Impact(frame=f, kind="shake", intensity=s, duration_frames=rules.shake_frames))

    m = audio.music
    inner = np.array(cuts[1:-1]) if len(cuts) > 2 else np.array([], dtype=int)
    drops = [d for d in m.drops if window.start + 0.2 < d < window.end - 0.3]
    if not m.sections:
        # No structure: the drop is the largest rise in section energy between consecutive beats.
        beat_times = [b for b in audio.beats if window.start + 0.3 < b < window.end - 0.3]
        if len(beat_times) >= 2:
            e = [audio.mean_energy(b, b + 0.4) - audio.mean_energy(b - 0.8, b - 0.05) for b in beat_times]
            if max(e) > 0.2:
                drops = [beat_times[int(np.argmax(e))]]
    for d in drops:
        f = int(round((d - window.start) * fps))
        f = int(inner[np.argmin(np.abs(inner - f))]) if len(inner) else f
        candidates.append(Impact(frame=f, kind="flash", intensity=1.0, duration_frames=rules.flash_frames + 2))
        candidates.append(Impact(frame=f, kind="punch", intensity=1.0, duration_frames=style.motion.punch_frames))

    # Bar-line flashes: only inside drop sections, every Nth bar line that is also a cut.
    if rules.flash_every_bars > 0 and len(inner):
        n = 0
        for d in audio.downbeats:
            if not (window.start + 0.05 < d < window.end - 0.3):
                continue
            sec = m.section_at(d)
            if m.sections and (sec is None or sec.label != "drop"):
                continue
            f = int(round((d - window.start) * fps))
            near = inner[np.abs(inner - f) <= 2]
            if len(near) and n % rules.flash_every_bars == 0:
                candidates.append(Impact(frame=int(near[0]), kind="flash", intensity=0.75, duration_frames=rules.flash_frames))
            n += 1

    # Punch-zoom into clips that start on a strong beat in a "punchy" energy section.
    for idx, start in enumerate(cuts[1:-1], start=1):
        if sections and sections[idx] and sections[idx] != "drop":
            continue
        every = max(1, style.motion.punch_every)
        if energies[idx] in style.motion.punch_on and idx % every == 0:
            candidates.append(Impact(frame=start, kind="punch", intensity=0.7, duration_frames=style.motion.punch_frames))

    # Director hints (storyboard): a punch / flash on a chosen clip start. Same budget as everything else.
    for idx, pick in enumerate(hints or []):
        if idx == 0 or idx >= len(cuts) - 1:
            continue
        if pick.punch:
            candidates.append(Impact(frame=cuts[idx], kind="punch", intensity=0.9, duration_frames=style.motion.punch_frames))
        if pick.flash:
            candidates.append(Impact(frame=cuts[idx], kind="flash", intensity=0.9, duration_frames=rules.flash_frames))

    # Rate-limit per kind (strongest first), then sort by frame.
    min_gap = int(fps / max(rules.max_per_second, 0.1))
    accepted: list[Impact] = []
    for imp in sorted(candidates, key=lambda x: -x.intensity):
        gap = min_gap if imp.kind != "punch" else max(2, min_gap // 2)
        if all(a.kind != imp.kind or abs(a.frame - imp.frame) >= gap for a in accepted):
            accepted.append(imp)
    return sorted(accepted, key=lambda x: (x.frame, x.kind))


def plan_edit(
    audio: AudioAnalysis,
    window: Window,
    segments: list[Segment],
    style: Style,
    *,
    fps: int = 30,
    width: int = 1080,
    height: int = 1920,
    topic: str | None = None,
    title: str | None = None,
    seed: int = 0,
    director: str = "none",
    storyboard: Storyboard | None = None,
) -> EditPlan:
    rng = np.random.default_rng(seed)
    cuts, energies, beats, sections = cut_points(audio, window, style, fps)
    slots = [(cuts[i], cuts[i + 1], energies[i]) for i in range(len(cuts) - 1)]
    rejected: list[str] = []
    chosen: dict[int, Segment] = {}
    board = _validated_picks(storyboard, slots, segments, style, fps, rejected, chosen)
    fixed = {i: (chosen[i], bp.speed) for i, bp in enumerate(board) if bp.segment_id is not None}
    picks = assign_segments(slots, segments, fps, rng, fixed=fixed)

    kb = style.motion.kenburns
    clips: list[Clip] = []
    for i, ((start, end, cls), (seg, in_point)) in enumerate(zip(slots, picks, strict=True)):
        drift = kb * (1.0 if cls == "low" else 0.7 if cls == "mid" else 0.5)
        z0, z1 = (1.0, 1.0 + drift) if i % 2 == 0 else (1.0 + drift, 1.0)
        clips.append(
            Clip(
                id=f"c{i:03d}",
                src=f"clips/c{i:03d}.mp4",
                from_frame=start,
                duration_frames=end - start,
                zoom_from=round(z0, 4),
                zoom_to=round(z1, 4),
                energy=cls,
                section=sections[i],
                role=board[i].role,
                speed=board[i].speed,
                source=ClipSource(
                    path=seg.source,
                    start=in_point,
                    duration=round((end - start) / fps * board[i].speed, 4),
                    segment_id=seg.id,
                    subject_x=seg.subject_x,
                    subject_y=seg.subject_y,
                    avoid_boxes=[list(b) for b in (*seg.overlay_boxes, *seg.text_boxes)],
                ),
            )
        )

    impacts = plan_impacts(audio, window, style, fps, cuts, energies, sections, hints=board)
    texts: list[TextOverlay] = []
    label = title or (storyboard.title if storyboard else None) or topic
    if label and style.text.show_title:
        texts.append(TextOverlay(text=label, from_frame=0, duration_frames=cuts[1] if len(cuts) > 2 else cuts[-1]))

    return EditPlan(
        fps=fps,
        width=width,
        height=height,
        duration_frames=cuts[-1],
        audio=AudioTrack(src="audio.wav", source_path=audio.path, start=window.start, end=window.end),
        look=Look(
            grade=style.grade,
            text=style.text,
            flash_color=style.impacts.flash_color,
            flash_opacity=style.impacts.flash_opacity,
            flash_mode=style.impacts.flash_mode,
            shake_px=style.impacts.shake_px,
            punch_scale=style.motion.punch_scale,
        ),
        clips=clips,
        impacts=impacts,
        texts=texts,
        beat_frames=beats,
        meta=PlanMeta(
            style=style.name,
            topic=topic,
            tempo=round(audio.tempo, 3),
            seed=seed,
            window_start=window.start,
            window_end=window.end,
            director=director,
            notes=[*([f"concept: {storyboard.concept}"] if storyboard and storyboard.concept else []),
                   *(storyboard.notes if storyboard else []), *rejected],
        ),
    )


def _validated_picks(
    storyboard: Storyboard | None, slots: list[tuple[int, int, Energy]], segments: list[Segment], style: Style, fps: int,
    rejected: list[str] | None = None,
    chosen: dict[int, Segment] | None = None,
) -> list[SlotPick]:
    """Keep only what the deterministic rules allow: known segment ids that are long enough (at the chosen
    speed), no shot twice in a row, slow motion only where the style allows it and never in high-energy
    slots. A pick that is too short is first extended into the contiguous pieces of the same shot (segments
    are <= 3 s chunks of longer cut-free shots). Anything rejected falls back to the planner's own pick for
    that slot (segment_id None). `chosen` receives the (possibly extended) segment per accepted slot."""
    out = [SlotPick() for _ in slots]
    if storyboard is None:
        return out
    by_id = {s.id: s for s in segments}
    slow = style.motion.slowmo
    prev = None
    # Pieces of one long shot look alike: at most this many director picks per shot (more when the footage
    # has few shots for the number of slots). Seen on real footage: 7 of 23 slots were pieces of one
    # tracking shot of a rocket streak in a night sky, despite a prompt rule against it.
    n_shots = len({(s.source, s.shot_index) for s in segments}) or 1
    per_shot_max = max(2, math.ceil(1.5 * len(slots) / n_shots))
    per_shot: Counter[tuple[str, int]] = Counter()
    for i, (start, end, cls) in enumerate(slots):
        if i >= len(storyboard.picks):
            break
        p = storyboard.picks[i]
        speed = 1.0
        if p.speed < 1.0 and slow is not None and cls != "high":
            speed = slow
        seg = by_id.get(p.segment_id or "")
        if seg is not None:
            seg = _extend_within_shot(seg, (end - start) / fps * speed, segments)
        why = ("unknown or excluded segment" if p.segment_id and seg is None
               else "too short" if seg is not None and seg.duration + 1e-6 < (end - start) / fps * speed
               else "repeats the previous slot" if seg is not None and seg.id == prev
               else f"more than {per_shot_max} pieces of one shot"
               if seg is not None and per_shot[(seg.source, seg.shot_index)] >= per_shot_max else "")
        if why:
            seg = None
            if rejected is not None:
                rejected.append(f"planner: slot {i} pick {p.segment_id} rejected ({why})")
        out[i] = SlotPick(segment_id=seg.id if seg else None, role=p.role, speed=speed if seg else 1.0,
                          punch=p.punch, flash=p.flash)
        if seg is not None:
            per_shot[(seg.source, seg.shot_index)] += 1
            if chosen is not None:
                chosen[i] = seg
        prev = seg.id if seg else None
    return out


def _extend_within_shot(seg: Segment, need: float, segments: list[Segment]) -> Segment:
    """`seg`, grown into the contiguous usable pieces of the same shot (forward, then backward) until it is
    at least `need` seconds long; unchanged if it already is or if the shot has no room."""
    if seg.duration + 1e-6 >= need:
        return seg
    same = sorted((s for s in segments if s.source == seg.source and s.shot_index == seg.shot_index),
                  key=lambda s: s.start)
    start, end = seg.start, seg.end
    for s in same:
        if end - start + 1e-6 >= need:
            break
        if s.start >= end - 1e-3 and s.start - end < 0.02:
            end = s.end
    for s in reversed(same):
        if end - start + 1e-6 >= need:
            break
        if s.end <= start + 1e-3 and start - s.end < 0.02:
            start = s.start
    if (start, end) == (seg.start, seg.end):
        return seg
    return replace(seg, start=start, end=end)

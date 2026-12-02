"""Compile an EditDesign (creative intent in musical/content units) into an EditPlan v3 (exact frames).

Deterministic: same design + measurements => same plan. Everything the director chose is validated here;
anything that cannot be honoured is repaired in the least surprising way and written to plan notes.

Timing model
- The chosen music (optionally a slowed treatment) starts at `start_bar`. A music cursor tracks where in the
  track the timeline is. Moments with music "play"/"duck" advance it; "silent" moments pause it (music resumes
  from the same point afterwards, or from `music_jump_to_bar`).
- Beat/bar lengths are measured on the real beat grid of the track while music plays, so cuts land on beats.
  During silence a beat is the nominal 60/tempo seconds.
- Soundbite moments last as long as the quote (+ a short tail); with music playing the cut after them snaps
  to the next beat (or downbeat) unless `align_end` is "free".
"""

from __future__ import annotations

import bisect
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import qc, vocals
from .ai.design import EditDesign, Moment, MusicOption, ShotChoice
from .audio import AudioAnalysis
from .edl import (
    AudioMix,
    AudioTrack,
    Clip,
    ClipOverlay,
    ClipSource,
    DialoguePiece,
    EditPlan,
    Impact,
    Keyframe,
    Look,
    MusicAutomation,
    MusicPiece,
    PlanMeta,
    SfxCue,
    TextOverlay,
    Track,
    Transition,
    Word,
)
from .introflow import bed_level, bed_lift, clean_handovers, flow_cut, lead_fill
from .occlusion import MAX_COVER_S
from .scenes import Segment
from .stars import NAME, event_key, has_people, person_names, star_present
from .styles import MAX_PUNCH, Style
from .transcribe import join_words
from .visual import background_peak

TRANSITION_FRAMES = {"cut": 0, "whip": 6, "zoom_through": 8, "glitch": 6, "flash": 4, "dip_black": 8,
                     "blur": 6, "match": 6}
TRANSITION_KIND = {"cut": "cut", "whip": "whip", "zoom_through": "zoomThrough", "glitch": "glitch",
                   "flash": "flash", "dip_black": "dipBlack", "blur": "blur", "match": "match"}
MIN_SHOT_FRAMES = 3
MAX_FLASHES_PER_S = 3  # WCAG 2.3.1 three-flash threshold
APEX_LEAD_FRAMES = 1  # a beat-length shot opens on its motion peak: the cut lands with the action
TALKING_END_MAX_FRAMES = 40  # a talking shot may end the edit only as a quick beat
ENDING_MAX_BARS = 2  # a trimmed ending cut the phrase short (critic: "music cuts off after 7 bars")
MAX_OVERLAYS = 2  # layered pictures per edit: the refs use one or two, never a pattern
SCREEN_BG_PEAK = 0.25  # median max(R,G,B) of a screen card: near-black, any hue
SCREEN_DARK = 0.35  # a screen-blend card must be darker than this (bright footage just washes the shot out)
ENDING_RESERVE_S = 3.0  # a held final shot: the reserved replacement must hold about this long
# The quote's picture runs on this long after its last word: a breath before the drop (user, Deterrence: "first
# clip stops a bit abruptly, could let it run a tiny bit longer"; 4 frames cut the speaker off mid-exhale).
SOUNDBITE_TAIL_FRAMES = 10
MOVE_PUSH = 1.08  # a designed push_in / pull_out (was 1.12; user rule 2026-11-29: don't over-zoom)
# Outro (_outro): every edit ends on purpose (user: "ending a little abrupt, no solid ending clip, make clear it's
# ending"). The final shot is a payoff (swapped when weak), held to the next downbeat for a last hit, then rings
# out: a slow push while the picture fades to black and the music fades with it.
OUTRO_RING_BEATS = 2.0
OUTRO_RING_F = (20, 45)
OUTRO_FADE_F = 24  # the picture's fade to black (at most): the last part of the ring
OUTRO_PUSH = 1.08  # a static final shot gets a slow push
STROBE_MIN_SHOTS, STROBE_MAX_BEATS = 4, 0.75  # a run of sub-beat cuts in a strobe design is a strobe moment
OUTRO_MIN_IMPACT = 0.6  # a final shot under this visual impact (or murky / dark / busy) is swapped for a payoff
CAPTION_TAIL_S = 1.0  # a burned caption is still up (or already up) this long into the windows beside it
ENDING_SEEN_S = 0.25  # a segment showing this long inside an ending hold is judged with it
ENDING_WHIP = 0.7  # Gemini movement at or above this on a pan / tilt / zoom: too restless to hold as the ending
OUTRO_FLASH = 0.5
OUTRO_LP_HZ = (5000.0, 300.0)  # a sung ring-out closes behind this low-pass sweep
# Hook -> drop lead-in (_hook_lead_in): bed low-pass opening under the quote (Hz), a dip under the last half beat
# (the song still carries across the cut: user rule intro-flows-into-edit; it was a -30 dB drop-out), and a
# lighter duck while filtered (the filter clears the voice band). Push, settle and swell: introflow.flow_cut.
LEAD_LP_HZ = (420.0, 1500.0)
LEAD_DIP_DB = -10.0
LEAD_GAP_MIN_F, LEAD_GAP_MAX_F = 4, 10
LEAD_DUCK_DB = -8.0
MAX_DURATION_S = 75.0
VOX_UNDER_QUOTE_S = 0.25  # seconds of lyrics tolerated under a soundbite


STAR_SLOTS = ("hook", "hero", "drop", "payoff", "climax", "peak")  # moment names that must show the star
LIPSYNC_CUTAWAY_S = 3.0  # same-source footage further than this from the voice instant is a deliberate cutaway


@dataclass
class SoundbiteRef:
    id: str
    path: str
    start: float
    end: float
    text: str
    words: list[tuple[str, float, float]] = field(default_factory=list)  # (text, start, end) absolute seconds
    translation: str = ""  # English subtitle of a non-English line: the captions show it instead

    @property
    def duration(self) -> float:
        return self.end - self.start

    def caption_words(self) -> list[tuple[str, float]]:
        """(word, start seconds) for the captions: the spoken words, or the English subtitle's words spread
        evenly over the speech (a translation has no word timings)."""
        if not self.translation or not self.words:
            return [(w, ws) for w, ws, _ in self.words]
        en = self.translation.split()
        a, b = self.words[0][1], self.words[-1][2]
        return [(w, a + (b - a) * k / len(en)) for k, w in enumerate(en)]


@dataclass
class MusicRef:
    option: MusicOption
    analysis: AudioAnalysis  # measured on the (treated) file at option.path
    vocals: list[tuple[float, float, str]] = field(default_factory=list)  # vocal lines, treated-file seconds
    ref_drop_bar: int | None = None  # bar of the reference edit's drop (music taken with `ref-music`)


@dataclass
class CompileInputs:
    design: EditDesign
    music: dict[str, MusicRef]
    soundbites: dict[str, SoundbiteRef]
    segments: list[Segment]
    style: Style
    black_path: str  # a black 1080x1920 video file used for 'black' shots
    topic: str | None = None
    fps: int = 30
    width: int = 1080
    height: int = 1920
    seed: int = 0
    tracks: dict[str, list[list[float]]] = field(default_factory=dict)  # segment id -> subject track samples
    layouts: dict[str, str] = field(default_factory=dict)  # segment id -> fill | fitBlur (measured suggestion)
    # segment id -> "fill" where the located subject fits a 9:16 crop: outranks a measured fit
    subject_layouts: dict[str, str] = field(default_factory=dict)
    speaker_segments: dict[str, str] = field(default_factory=dict)  # soundbite id -> segment id it lies in
    talking: set[str] = field(default_factory=set)  # segment ids showing someone speaking: always 1x
    stars: list[str] = field(default_factory=list)  # named people the edit is about (stars.star_names)
    grain: float = 0.12
    apexes: dict[str, float] = field(default_factory=dict)  # segment id -> motion peak (source s, apex.py)
    emphasis: dict[str, list[str]] = field(default_factory=dict)  # soundbite id -> caption words to lift
    dark_open: dict[str, float] = field(default_factory=dict)  # soundbite id -> s of black picture under its start
    # source path -> spans where something blocks the lens or the picture fades away (occlusion.py): holds end
    # before them
    occlusions: dict[str, list[list[float]]] = field(default_factory=dict)


# --- music map ---------------------------------------------------------------------------------------


def bars_of(a: AudioAnalysis) -> list[float]:
    """Bar start times (downbeats), falling back to every 4th beat."""
    if a.downbeats and len(a.downbeats) >= 2:
        return list(a.downbeats)
    return list(a.beats[::4])


def bar_map(a: AudioAnalysis, max_lines: int = 64, vocals: list[tuple[float, float, str]] | None = None) -> str:
    """LLM-readable bar map: per bar group the section, energy, events and the lyric sung there (vocal
    lines that start in the group). No timestamps are asked back."""
    bars = bars_of(a)
    mus = a.music
    drops = list(mus.drops)
    builds = list(mus.builds)
    lines = []
    group = max(1, math.ceil(len(bars) / max_lines))
    for i in range(0, len(bars), group):
        t0 = bars[i]
        t1 = bars[min(i + group, len(bars) - 1)] if i + group < len(bars) else a.duration
        sec = mus.section_at(t0)
        ev = []
        if any(t0 - 0.05 <= d < t1 - 0.05 for d in drops):
            ev.append("DROP")
        if any(b0 <= t0 < b1 for b0, b1 in builds):
            ev.append("build")
        e = a.mean_energy(t0, t1)
        if vocals:
            sung = [txt for v0, _v1, txt in vocals if t0 - 0.05 <= v0 < t1 - 0.05]
            held = any(v0 < t0 - 0.05 < v1 for v0, v1, _ in vocals)
            if sung:
                lyric = " / ".join(sung)
                ev.append(f'vox "{lyric[:48]}{"…" if len(lyric) > 48 else ""}"')
            elif held:
                ev.append("vox (line continues)")
        bar_label = f"bar {i}" if group == 1 else f"bars {i}-{min(i + group, len(bars)) - 1}"
        lines.append(f"{bar_label}: {sec.label if sec else '?'} energy {e:.2f}{' ' + ' '.join(ev) if ev else ''}")
    return "\n".join(lines)


def music_option(id_: str, path: str, treatment: str, a: AudioAnalysis,
                 vocals: list[tuple[float, float, str]] | None = None) -> MusicOption:
    return MusicOption(id=id_, path=path, treatment=treatment, tempo=a.tempo, duration=a.duration,
                       bar_map=bar_map(a, vocals=vocals), bars=len(bars_of(a)))


RAMPS = ("ramp_in", "ramp_out", "velocity_hit", "freeze")

# --- speed --------------------------------------------------------------------------------------------


def speed_keys(preset: str, n: int) -> tuple[float, list[Keyframe], float]:
    """(constant speed, keys, motion blur) for a speed preset over a clip of n frames."""
    if preset == "slow":
        return 0.5, [], 0.0
    if preset == "very_slow":
        return 0.3, [], 0.0
    if preset == "fast":
        return 1.8, [], 0.5
    a, b = max(1, round(n * 0.35)), max(2, round(n * 0.75))
    if preset == "ramp_in":
        return 1.0, [Keyframe(frame=0, value=2.6, easing="linear"),
                     Keyframe(frame=a, value=0.35, easing="easeOutExpo"),
                     Keyframe(frame=n, value=0.35, easing="linear")], 0.6
    if preset == "ramp_out":
        return 1.0, [Keyframe(frame=0, value=0.35, easing="linear"),
                     Keyframe(frame=b - 1, value=0.35, easing="linear"),
                     Keyframe(frame=n, value=2.6, easing="easeInExpo")], 0.6
    if preset == "velocity_hit":
        return 1.0, [Keyframe(frame=0, value=2.4, easing="linear"),
                     Keyframe(frame=a, value=0.3, easing="easeOutExpo"),
                     Keyframe(frame=b, value=0.3, easing="linear"),
                     Keyframe(frame=n, value=2.4, easing="easeInExpo")], 0.6
    if preset == "freeze":
        return 1.0, [Keyframe(frame=0, value=1.0, easing="linear"),
                     Keyframe(frame=a, value=1.0, easing="linear"),
                     Keyframe(frame=a + 1, value=0.0, easing="hold"),
                     Keyframe(frame=n, value=0.0, easing="hold")], 0.0
    return 1.0, [], 0.0


def _source_seconds(speed: float, keys: list[Keyframe], n: int, fps: int, pre: int = 0, post: int = 0
                    ) -> tuple[float, float]:
    """Source seconds consumed before (pre-roll) and from the clip start to the end incl. post-roll."""
    try:
        from .cliprender import source_span  # single source of truth when available
        probe = Clip(id="probe", src="", from_frame=0, duration_frames=n, speed=speed, pre_roll=pre, post_roll=post,
                     source=ClipSource(path="", start=0.0, duration=0.0, segment_id="", speed_keys=keys))
        t0, t1 = source_span(probe, fps)
        return -t0, t1
    except Exception:  # noqa: BLE001 - fallback integration with the same semantics
        if not keys:
            return pre * speed / fps, (n + post) * speed / fps
        f = np.arange(n + post)
        kf = [k.frame for k in keys]
        kv = [k.value for k in keys]
        sp = np.interp(np.clip(f, 0, n), kf, kv)
        return pre * kv[0] / fps, float(sp.sum()) / fps


# --- compiler -----------------------------------------------------------------------------------------


def bottom_banner(seg: Segment) -> float | None:
    """Top edge (0-1) of a scorebug / ticker band across the lower frame, or None. A game's scorebug shows
    the wrong score and quarter for the moment the edit labels (NFL: "0 - 3, 1ST 10:54" under "DOWN 11 IN
    THE 4TH"), so game shots crop it out. Bands above 0.77 of the height are left (hiding them would take
    more than MAX_BUG_ZOOM)."""
    bands = [b for b in (*seg.overlay_boxes, *seg.text_boxes)
             if b[1] >= 0.77 and b[3] - b[1] <= 0.2 and b[2] - b[0] >= 0.15]
    return round(min(b[1] for b in bands) - 0.01, 4) if bands else None


def source_banners(segments: list[Segment], min_count: int = 2, min_share: float = 0.15) -> dict[str, float]:
    """{source: scorebug band} for broadcasts whose band shows up in enough of their segments. The visual pass
    finds a scorebug's text box on only some segments of a game (NFL: 2 of 7 in the Monangai TD, so a
    "2ND & GOAL, 2ND 4:07" bug stayed on screen); a broadcast keeps it in one place, so every segment of the
    source crops at the highest band seen. One-off lower thirds in b-roll or speeches don't spread."""
    by: dict[str, list[float | None]] = {}
    for s in segments:
        if s.usable and (not s.src_width or not s.src_height or s.src_width > s.src_height):
            by.setdefault(s.source, []).append(bottom_banner(s))
    out = {}
    for src, bands in by.items():
        got = [b for b in bands if b is not None]
        if len(got) >= min_count and len(got) >= min_share * len(bands):
            out[src] = min(got)
    return out


def inset_y(seg: Segment, layout: str) -> float:
    """Where an inset card sits (0 = top, 1 = bottom of the free space): never over the clip's face. A fill
    crop keeps the source's full height, so the subject's head height carries over: a head in the upper half
    puts the card low, otherwise high. A fitted picture keeps its centre band clear: the card goes above it
    (AI: a GPU card covered Jensen's face at the old fixed 0.42)."""
    if layout != "fill":
        return 0.08
    box = (seg.tags or {}).get("subject_box")
    head = box[1] + 0.15 * (box[3] - box[1]) if box and len(box) == 4 else seg.subject_y - 0.1
    return 0.86 if head < 0.5 else 0.08


def _gemini_captions(seg: Segment) -> bool:
    return any("caption" in i.lower() or "subtitle" in i.lower() for i in (seg.tags or {}).get("issues") or [])


SPEAKS = ("speak", "talk", "says", "saying", "said", "tells", "telling", "asks", "answer", "address", "interview",
          "explain", "declar", "proclaim", "shout", "yell", "speech", "conversation", "argu",
          "whisper", "monolog")


def _describe(seg: Segment) -> str:
    return str((seg.tags or {}).get("description", ""))


def _speaks(seg: Segment) -> bool:
    """Gemini's description of the shot has someone speaking in it."""
    d = _describe(seg).lower()
    return any(w in d for w in SPEAKS)


def _burned_subtitles(seg: Segment, near: list[Segment] = ()) -> bool:
    """Text on screen through most of the shot reaching into the lower frame: the source's own subtitles or a
    lower third (text_boxes are one union box per segment, so position alone can't tell lines apart). Gemini's
    "captions" issue on this or any `near` segment (the rest of the quote) counts too: white subtitles over a
    busy crowd defeat the text detector (AI, CNBC atrium clip: two caption lines on screen at once)."""
    return (seg.text_ratio >= 0.6 and any(b[3] > 0.7 and b[2] - b[0] > 0.35 for b in seg.text_boxes)) \
        or any(_gemini_captions(s) for s in (seg, *near))


def _whips(seg: Segment) -> bool:
    """A fast pan / tilt / zoom (Gemini): held as an ending, a fixed crop loses the subject it chases."""
    t = seg.tags or {}
    return t.get("camera_motion") in ("pan", "tilt", "zoom") and float(t.get("movement", 0.5)) >= ENDING_WHIP


def _texty(seg: Segment) -> bool:
    """A title / logo / slogan card or a frame full of text."""
    t = seg.tags or {}
    words = " ".join([t.get("description", ""), *(t.get("subjects") or []), *(t.get("issues") or [])]).lower()
    return ("text" in seg.flags or seg.text_ratio > 0.3 or t.get("shot_type") == "graphic"
            or any(w in words for w in ("logo", "slogan", "title card", "text reads", "tagline", "wordmark")))


class Compiler:
    def __init__(self, inp: CompileInputs):
        self.inp = inp
        self.fps = inp.fps
        self.notes: list[str] = []
        self.locked: set[str] = set()  # lip-synced clip ids: their in-point is the quote's, never moved
        self.seg_by_id = {s.id: s for s in inp.segments}
        self.banners = source_banners(inp.segments)
        self._names: list[str] | None = None  # people a name label may name (stars.person_names), on first use
        self.clips: list[Clip] = []
        self.impacts: list[Impact] = []
        self.tracks: list[Track] = []
        self.texts: list[TextOverlay] = []
        self.music_pieces: list[MusicPiece] = []
        self.dialogue: list[DialoguePiece] = []
        self.sfx: list[SfxCue] = []
        self.automation: list[MusicAutomation] = []
        self.quote_spans: list[tuple[int, int, str]] = []  # (start, end, music mode) of each quote moment
        self.beat_frames: list[int] = []
        self.used: dict[str, int] = {}
        self.apex_aligned = 0
        self.reserved: set[str] = set()  # kept for the ending swap
        self.overlays = 0
        self.prelap_frames = 0  # build_under whose song can only start partway into the quote (lead_fill loops it)
        self.frame = 0
        d = inp.design
        if d.music_id not in inp.music:
            alt = next(iter(inp.music))
            self.notes.append(f"music {d.music_id!r} unknown -> {alt}")
            d = d.model_copy(update={"music_id": alt})
        self.design = d
        self.night_sources = qc.night_sources(inp.segments)
        self.mref = inp.music[d.music_id]
        a = self.mref.analysis
        self.beats = list(a.beats)
        self.bars = bars_of(a)
        self.beat_s = 60.0 / a.tempo if a.tempo > 0 else 0.5
        sb = min(max(0, d.start_bar), max(0, len(self.bars) - 2))
        if sb != d.start_bar:
            self.notes.append(f"start_bar {d.start_bar} out of range -> {sb}")
        self.mpos = self.bars[sb] if self.bars else 0.0  # music cursor (seconds in the treated file)
        self.music_on = False

    # -- vocals in the music -----------------------------------------------------------------------------
    def _clean_bar(self, pos: float, dur: float) -> int | None:
        """Nearest bar to `pos` (forward first, within 16 bars) that does not start mid vocal line and,
        for dur > 0, has no lyrics in [bar, bar + dur)."""
        vox = self.mref.vocals
        i0 = bisect.bisect_left(self.bars, pos - 0.02)
        order = sorted(range(len(self.bars) - 1), key=lambda i: (abs(i - i0), i < i0))
        for i in order:
            if abs(i - i0) > 16:
                break
            t = self.bars[i]
            if vocals.inside(vox, t) is None and (dur <= 0 or (vocals.overlap(vox, t, t + dur) <= VOX_UNDER_QUOTE_S
                                                             and t + dur < self.mref.analysis.duration)):
                return i
        return None

    def _avoid_vocals(self, m: Moment, sb: SoundbiteRef | None) -> Moment:
        """Music must not enter mid vocal line, and lyrics must not play under a quote."""
        vox = self.mref.vocals
        if m.music not in ("play", "duck") or not vox:
            return m
        jump = m.music_jump_to_bar if m.music_jump_to_bar is not None and 0 <= m.music_jump_to_bar < len(self.bars) \
            else None
        contiguous = self.music_on and jump is None and bool(self.music_pieces)
        pos = self.bars[jump] if jump is not None else self.mpos
        if sb is None:
            line = vocals.inside(vox, pos)
            rd = self.mref.ref_drop_bar
            if line is not None and rd is not None and 0 <= rd < len(self.bars) and abs(pos - self.bars[rd]) < 0.05:
                # the reference edit entered here: its editor's choice beats our lyric timing (whisper's)
                self.notes.append(f"moment {m.name}: music enters on the reference edit's drop (bar {rd})")
                return m
            if not contiguous and line is not None:
                b = self._clean_bar(pos, 0.0)
                if b is not None:
                    self.notes.append(f"moment {m.name}: music would enter mid-line \"{line[2][:30]}\" -> bar {b}")
                    return m.model_copy(update={"music_jump_to_bar": b})
            return m
        dur = sb.duration + 0.3
        if vocals.overlap(vox, pos, pos + dur) <= VOX_UNDER_QUOTE_S:
            return m
        if not contiguous:
            b = self._clean_bar(pos, dur)
            if b is not None:
                self.notes.append(f"moment {m.name}: lyrics under the quote -> music from bar {b}")
                return m.model_copy(update={"music_jump_to_bar": b})
        self.notes.append(f"moment {m.name}: lyrics would talk over the quote -> music paused")
        return m.model_copy(update={"music": "silent"})

    # -- music helpers ---------------------------------------------------------------------------------
    def _beat_index(self, t: float) -> int:
        return max(0, bisect.bisect_left(self.beats, t - 0.02))

    def _music_time_after_beats(self, t: float, n: float) -> float:
        """Music time n beats after t on the measured grid (fractional beats interpolate). Off-grid t moves
        by n nominal beats and then snaps to the nearest measured beat."""
        i = self._beat_index(t)
        on_beat = i < len(self.beats) and abs(self.beats[i] - t) < 0.03
        if on_beat:
            whole, frac = int(math.floor(n)), n - math.floor(n)
            j = i + whole
            if j + 1 < len(self.beats):
                return self.beats[j] + frac * (self.beats[j + 1] - self.beats[j])
            return self.beats[i] + n * self.beat_s
        target = t + n * self.beat_s
        if n == int(n):
            k = bisect.bisect_left(self.beats, target)
            near = [self.beats[x] for x in (k - 1, k) if 0 <= x < len(self.beats)]
            if near:
                return min(near, key=lambda b: abs(b - target))
        return target

    def _start_music(self, jump_bar: int | None) -> None:
        if jump_bar is not None:
            if 0 <= jump_bar < len(self.bars):
                self.mpos = self.bars[jump_bar]
            else:
                self.notes.append(f"music_jump_to_bar {jump_bar} out of range; ignored")
        last = self.music_pieces[-1] if self.music_pieces else None
        contiguous = (last is not None and self.music_on and abs(last.src_end - self.mpos) < 1e-3)
        if not contiguous:
            if last is not None and last.fade_out_frames == 0:
                last.fade_out_frames = 2
            self.music_pieces.append(MusicPiece(path=self.mref.option.path, src_start=round(self.mpos, 4),
                                                src_end=round(self.mpos, 4), at_frame=self.frame,
                                                treatment="normal", fade_in_frames=1))
        self.music_on = True

    def _advance_music(self, frames: int) -> None:
        self.mpos += frames / self.fps
        p = self.music_pieces[-1]
        p.src_end = round(self.mpos, 4)

    def _frames_for_beats(self, n: float) -> int:
        if self.music_on:
            # frames from the current timeline frame to the music time n beats ahead, anchored on the piece start
            p = self.music_pieces[-1]
            t_end = self._music_time_after_beats(self.mpos, n)
            end_frame = p.at_frame + round((t_end - p.src_start) * self.fps)
            return max(MIN_SHOT_FRAMES, end_frame - self.frame)
        return max(MIN_SHOT_FRAMES, round(n * self.beat_s * self.fps))

    def _snap_end(self, frames: int, align: str) -> int:
        """Extend a free length so the following cut lands on the next beat/downbeat (music playing)."""
        if not self.music_on or align == "free":
            return frames
        grid = self.bars if align == "downbeat" else self.beats
        t = self.mpos + frames / self.fps
        i = bisect.bisect_left(grid, t - 0.02)
        if i >= len(grid):
            return frames
        p = self.music_pieces[-1]
        end_frame = p.at_frame + round((grid[i] - p.src_start) * self.fps)
        return max(frames, end_frame - self.frame)

    # -- footage -------------------------------------------------------------------------------------
    def _segment(self, sid: str) -> Segment | None:
        if sid == "black":
            return None
        seg = self.seg_by_id.get(sid)
        if seg is None:
            self.notes.append(f"unknown segment {sid!r}")
        return seg

    def _overlay(self, seg: Segment, shot: ShotChoice | None, n: int, layout: str = "fill") -> ClipOverlay | None:
        """Validate a director's layered picture: screen needs a logo/graphic card (or a mostly dark frame) so the
        blend reads as marks over the shot; inset needs a readable shot of its own. At most MAX_OVERLAYS."""
        if shot is None or shot.overlay_mode == "none" or not shot.overlay_id:
            return None
        sid, mode = shot.overlay_id, shot.overlay_mode
        ov = self.seg_by_id.get(sid)
        why = ""
        if ov is None:
            why = "unknown segment"
        elif ov.source == seg.source and ov.shot_index == seg.shot_index:
            why = "same shot as the clip"
        elif self.overlays >= MAX_OVERLAYS:
            why = f"already {MAX_OVERLAYS} overlays"
        elif "blank" in ov.flags or (qc.night_sensor(ov) if mode == "screen" else self._hard(ov)):
            why = "hard to read"  # a screen card is meant to be dark: only sensor footage is refused there
        elif mode == "screen" and not (ov.brightness < SCREEN_DARK and (_texty(ov) or ov.brightness < 0.2)):
            why = "screen blend needs a logo/graphic card on a dark background"
        elif mode == "screen" and background_peak(ov.source, (ov.start + ov.end) / 2) > SCREEN_BG_PEAK:
            why = "card background isn't black (a screen blend would tint the frame)"
        if why:
            self.notes.append(f"{seg.id}: overlay {sid} ({mode}) skipped: {why}")
            return None
        lo, hi = self._shot_extent(ov)
        need = n / self.fps
        t0 = ov.start if ov.start + need <= hi else max(lo, hi - need)
        self.overlays += 1
        self.used[ov.id] = self.used.get(ov.id, 0) + 1
        self.notes.append(f"{seg.id}: {mode} overlay {sid}")
        box = None
        if mode == "screen" and ov.text_boxes:  # crop the card to its mark so the wordmark spans the frame
            bx = ov.text_boxes
            x0, y0 = min(b[0] for b in bx), min(b[1] for b in bx)
            x1, y1 = max(b[2] for b in bx), max(b[3] for b in bx)
            mx, my = 0.04, 0.06
            box = [round(max(0.0, x0 - mx), 4), round(max(0.0, y0 - my), 4),
                   round(min(1.0, x1 + mx), 4), round(min(1.0, y1 + my), 4)]
        return ClipOverlay(path=ov.source, start=round(t0, 4), segment_id=ov.id, mode=mode,
                           opacity=0.8 if mode == "screen" else 1.0, box=box,
                           y=inset_y(seg, layout) if mode == "inset" else None)

    def _apex_offset(self, preset: str, speed: float, keys: list[Keyframe], n: int) -> float:
        """Source seconds from a clip's first frame to the frame where its motion apex should land: a ramp's
        slow (or frozen) moment; the first inner beat of a held shot; else right on the cut (the hit opens the
        shot, so the cut itself lands with the action)."""
        bf = round(self.beat_s * self.fps)
        if preset in ("ramp_in", "velocity_hit", "freeze") and keys:
            h = max(1, round(n * 0.35))  # speed_keys' slow / freeze point
        elif n >= round(1.75 * bf):
            h = bf
        else:
            h = APEX_LEAD_FRAMES
        from .cliprender import time_map

        probe = Clip(id="probe", src="", from_frame=0, duration_frames=max(n, h + 1), speed=speed,
                     source=ClipSource(path="", start=0.0, duration=0.0, segment_id="", speed_keys=keys))
        return float(time_map(probe, self.fps)[min(h, max(n, h + 1) - 1)])

    def _shot_extent(self, seg: Segment, raw: bool = False) -> tuple[float, float]:
        """The cut-free shot a segment belongs to (segments are <= 3 s pieces of longer shots), less what lies
        beyond something blocking the lens (`_unblocked`) unless `raw`."""
        same = [s for s in self.inp.segments if s.source == seg.source and s.shot_index == seg.shot_index]
        lo, hi = min(s.start for s in same), max(s.end for s in same)
        return (lo, hi) if raw else self._uncaptioned(seg, same, *self._unblocked(seg, lo, hi))

    def _uncaptioned(self, seg: Segment, same: list[Segment], lo: float, hi: float) -> tuple[float, float]:
        """The stretch of [lo, hi] holding `seg` clear of the burned captions and the blank windows among `same`
        (its camera shot, or its source for a talking shot). A captioned window (qc.burned_caption) is avoided
        with CAPTION_TAIL_S either side of it, where the caption is still coming or going (Palantir: Gemini saw
        the "KARP · CEO · MEETINGS" card on one Bilderberg window; the clip of the next window opened on its last
        0.6 s); a captioned segment chosen anyway keeps them. A blank window (black leader, a fade from black) is
        avoided as it is (the AI edit's star-tunnel shot opened on 1 s of the black before its fade-in)."""
        captioned = qc.burned_caption(seg, seg.source in self.banners)
        spans = sorted([(max(lo, s.start - CAPTION_TAIL_S), min(hi, s.end + CAPTION_TAIL_S)) for s in same
                        if s.id != seg.id and not captioned and qc.burned_caption(s, s.source in self.banners)]
                       + [(max(lo, s.start), min(hi, s.end)) for s in same
                          if s.id != seg.id and "blank" in s.flags and "blank" not in seg.flags])
        pieces, at = [], lo
        for a, b in spans:
            if a > at + 1e-6:
                pieces.append((at, a))
            at = max(at, b)
        if at < hi - 1e-6:
            pieces.append((at, hi))
        if not spans or not pieces:
            return lo, hi
        return max(pieces, key=lambda p: (min(p[1], seg.end) - max(p[0], seg.start), p[1] - p[0]))

    def _source_extent(self, seg: Segment, raw: bool = False) -> tuple[float, float]:
        """The contiguous run of segments around `seg` in its source (across camera cuts with no gap): one
        continuous timeline, e.g. an interview cutting between angles."""
        same = sorted((s for s in self.inp.segments if s.source == seg.source), key=lambda s: s.start)
        lo, hi = self._shot_extent(seg, raw=True)
        for s in same:
            if s.start <= hi + 0.15 and s.end > hi:
                hi = s.end
        for s in reversed(same):
            if s.end >= lo - 0.15 and s.start < lo:
                lo = s.start
        return (lo, hi) if raw else self._uncaptioned(seg, same, *self._unblocked(seg, lo, hi))

    def _unblocked(self, seg: Segment, lo: float, hi: float) -> tuple[float, float]:
        """The clear stretch of [lo, hi] around the segment's start: a hold ends before a passer-by fills the
        lens, or the picture fades or dissolves away (occlusion.py). A segment that starts inside a short cover
        takes the longer clear stretch beside it; one inside a long change (a picture of its own the scene
        detector missed) keeps [lo, hi]."""
        spans = sorted((a, b) for a, b in self.inp.occlusions.get(seg.source, []) if b > lo and a < hi)
        if not spans:
            return lo, hi
        inside = next(((a, b) for a, b in spans if a <= seg.start < b), None)
        if inside is not None and inside[1] - inside[0] > MAX_COVER_S:
            return lo, hi
        pieces, at = [], lo
        for a, b in spans:
            if a > at + 1e-6:
                pieces.append((at, a))
            at = max(at, b)
        if at < hi - 1e-6:
            pieces.append((at, hi))
        if not pieces:
            return lo, hi
        if inside is not None:
            near = [p for p in pieces if abs(p[1] - inside[0]) < 1e-6 or abs(p[0] - inside[1]) < 1e-6]
            return max(near or pieces, key=lambda p: p[1] - p[0])
        return next((p for p in pieces if p[0] <= seg.start + 1e-6 < p[1]), (lo, hi))

    FILL_SHOT_BEATS = 4  # a moment the design left empty cuts every bar instead of holding one filler shot

    def _filler_shots(self, m: Moment, total: int) -> list[ShotChoice]:
        """Shots for a moment the design left without any: one distinct, unused, non-talking shot per bar.
        Blue Planet's lazy design (drop and payoff with no shots) held one dolphin shot for 8.8 s and the sea's
        surface for 8.7 s ("DOLPHINS FIX", 2026-11-30)."""
        n = max(1, round(total / max(1.0, self.FILL_SHOT_BEATS * self.beat_s * self.fps)))
        avoid = set(self.inp.talking)
        out: list[ShotChoice] = []
        for _ in range(n):
            seg = self._fallback_segment(avoid) or (self._fallback_segment(set()) if not out else None)
            if seg is None:
                break
            avoid.add(seg.id)
            out.append(ShotChoice(segment_id=seg.id))
        if not out:
            return [ShotChoice(segment_id="black")]
        self.notes.append(f"moment {m.name}: the design listed no shots; {len(out)} filler shots, one per bar")
        return out

    def _fallback_segment(self, avoid: set[str]) -> Segment | None:
        cands = [s for s in self.inp.segments if s.usable and s.id not in avoid]
        if not cands:
            return None
        cands.sort(key=lambda s: (self.used.get(s.id, 0), -((s.tags or {}).get("visual_impact", 0.5)
                                                             * s.quality)))
        return cands[0]

    def _layout(self, seg: Segment | None, want: str) -> str:
        if seg is None:
            return "fill"
        if want == "fit_blur":
            return "fitBlur"
        if seg.id in self.inp.subject_layouts:  # measured on the frame; the director never sees the crop
            return self.inp.subject_layouts[seg.id]
        if want == "fill":
            return "fill"
        if seg.src_width and seg.src_height and seg.src_height >= seg.src_width:
            return "fill"  # already vertical
        if seg.id in self.inp.layouts:
            return self.inp.layouts[seg.id]
        t = seg.tags or {}
        if t.get("shot_type") == "graphic" or "wide_subject" in seg.flags:
            return "fitBlur"
        return "fill"

    def _add_clip(self, seg: Segment | None, n: int, shot: ShotChoice | None, *, start: float | None = None,
                  role: str = "", section: str = "") -> Clip:
        idx = len(self.clips)
        talking = seg is not None and seg.id in self.inp.talking
        if talking and shot is not None and shot.speed != "normal":
            self.notes.append(f"{seg.id}: someone is talking; {shot.speed} -> normal speed")
            shot = shot.model_copy(update={"speed": "normal"})
        speed, keys, blur = speed_keys(shot.speed if shot else "normal", n)
        if seg is None:
            src = ClipSource(path=self.inp.black_path, start=0.0, duration=round(n / self.fps, 4), segment_id="black")
        else:
            lo, hi = self._shot_extent(seg)
            if talking:  # read on through the source's camera cuts rather than slow a talking mouth
                lo, hi = self._source_extent(seg)
            _, need = _source_seconds(speed, keys, n, self.fps)
            t0 = seg.start if start is None else start
            apex = self.inp.apexes.get(seg.id) if start is None and not talking else None
            if apex is not None:  # the action's peak lands on the beat (or the ramp's slow-motion moment)
                t0 = max(lo, apex - self._apex_offset(shot.speed if shot else "normal", speed, keys, n))
                self.apex_aligned += 1
            if start is None:  # a segment opening inside a cover or a caption's tail plays from its clear stretch
                t0 = max(t0, lo)
            if seg.source in self.inp.occlusions \
                    and (lo, hi) != (self._source_extent if talking else self._shot_extent)(seg, raw=True):
                self.notes.append(f"c{idx:03d}: {seg.id} plays inside {lo:.2f}-{hi:.2f}s of its shot: beyond that "
                                  "something blocks the lens or the picture changes")
            if t0 + need > hi:
                t0 = max(lo, hi - need)
            if t0 + need > hi + 1e-3:  # the whole shot is too short at this speed: slow down instead of jumping
                if keys:
                    keys = []
                    speed = 1.0
                    self.notes.append(f"{seg.id}: ramp needs {need:.2f}s of a {hi - lo:.2f}s shot; played at 1x")
                _, need = _source_seconds(speed, keys, n, self.fps)
                if t0 + need > hi + 1e-3:
                    speed = max(0.25, (hi - t0) / (n / self.fps))
                    self.notes.append(f"{seg.id}: shot too short; slowed to {speed:.2f}x")
                    _, need = _source_seconds(speed, keys, n, self.fps)
            tags = seg.tags or {}
            layout = self._layout(seg, shot.layout if shot else "auto")
            if layout == "fitBlur" and (self.inp.style.grade.letterbox or 0) < 0.01 and not qc.curated_still(seg):
                # user rule (2026-11-28): every edit fills the 9:16 frame. A fitted 16:9 band over blur reads as a
                # small picture (an anime intro, a 4:3 speech, a graphic all did); only curated stills keep their fit
                self.notes.append(f"{seg.id}: fills the frame (full-screen rule; measured or asked fit_blur)")
                layout = "fill"
            if layout == "fitBlur" and (self.inp.style.grade.letterbox or 0) >= 0.01:
                layout = "fitBlack"  # letterboxed style: the black around the fit joins the bars (a wider band)
            landscape = seg.src_width > seg.src_height if seg.src_width and seg.src_height else True
            # a talking shot that carries its own words (a quote's lip-synced picture, a held ending) keeps its bottom
            # band: it may be the burned-in subtitles of the quote. One cut into a montage plays under the music, so
            # its band is just a band (NFL: Caleb's 4th-down sneak, talking because of the call, kept the
            # "1ST & 10 · 4TH 1:56" scorebug the game shots beside it lost)
            speaks = talking and start is not None
            bottom = (bottom_banner(seg) or self.banners.get(seg.source)) \
                if landscape and not speaks and not qc.curated_still(seg) else None
            subject_y = seg.subject_y
            letterbox = float(self.inp.style.grade.letterbox or 0)
            if letterbox >= 0.01 and layout == "fill" and qc.curated_still(seg) and not self.inp.tracks.get(seg.id):
                from .cliprender import band_for
                from .stills import band_subject_y
                subject_y = band_subject_y(seg.source, band_for(letterbox)) or subject_y  # keep the head in the band
            src = ClipSource(
                path=seg.source, start=round(t0, 4), duration=round(need, 4), segment_id=seg.id,
                subject_x=seg.subject_x, subject_y=subject_y,
                avoid_boxes=[list(b) for b in (*seg.overlay_boxes, *seg.text_boxes)],
                layout=layout, crop_bottom=bottom,
                track=self.inp.tracks.get(seg.id, []),
                speed_keys=keys, motion_blur=blur, overlay=self._overlay(seg, shot, n, layout),
            )
            self.used[seg.id] = self.used.get(seg.id, 0) + 1
            del tags
        z0, z1 = 1.0, 1.0
        move = shot.move if shot else "none"
        if move == "push_in":  # gentle: the user rule against over-zooming (styles.MAX_PUNCH)
            z0, z1 = 1.0, MOVE_PUSH
        elif move == "pull_out":
            z0, z1 = MOVE_PUSH, 1.0
        elif move == "drift":
            z0, z1 = 1.0, 1.04
        clip = Clip(id=f"c{idx:03d}", src=f"clips/c{idx:03d}.mp4", from_frame=self.frame, duration_frames=n,
                    zoom_from=z0, zoom_to=z1, role=role, section=section, speed=speed, source=src)
        if move == "punch_in":
            f = self.frame
            self.tracks.append(Track(target=clip.id, prop="scale", keyframes=[
                Keyframe(frame=f, value=MAX_PUNCH, easing="hold"), Keyframe(frame=f + 7, value=1.0, easing="easeOutExpo")]))
        tname = shot.transition_in if shot else "cut"
        if idx > 0 and tname != "cut":
            tf = TRANSITION_FRAMES[tname]
            half = tf // 2
            prev = self.clips[-1]
            if prev.duration_frames >= tf and n >= tf:
                clip.transition_in = Transition(kind=TRANSITION_KIND[tname], frames=tf)
                clip.pre_roll = half + 1
                prev.post_roll = tf - half + 1
                self._shift_for_preroll(clip)
                self._extend_postroll(prev)
            else:
                self.notes.append(f"{clip.id}: {tname} transition needs {tf} frames on both sides; hard cut")
        self.clips.append(clip)
        return clip

    def _shift_for_preroll(self, clip: Clip) -> None:
        """Make sure the source has pre-roll material before the in-point."""
        if clip.source.segment_id == "black" or clip.id in self.locked:
            return
        seg = self.seg_by_id.get(clip.source.segment_id)
        lo = self._shot_extent(seg)[0] if seg else 0.0
        need = clip.pre_roll * (clip.source.speed_keys[0].value if clip.source.speed_keys else clip.speed) / self.fps
        if clip.source.start - need < lo:
            clip.source.start = round(lo + need, 4)

    def _extend_postroll(self, clip: Clip) -> None:
        if clip.source.segment_id == "black":
            return
        seg = self.seg_by_id.get(clip.source.segment_id)
        hi = self._shot_extent(seg)[1] if seg else math.inf
        pre, total = _source_seconds(clip.speed, clip.source.speed_keys, clip.duration_frames, self.fps,
                                     clip.pre_roll, clip.post_roll)
        if clip.id in self.locked:  # lip sync: read on through the source (same timeline), never re-time
            clip.source.duration = round(total, 4)
            return
        if clip.source.start + total > hi:
            clip.source.start = round(max(0.0, hi - total), 4)
        clip.source.duration = round(total, 4)

    # -- moment -------------------------------------------------------------------------------------
    WORD_TEXT_S = 1.1
    STAMP_MAX_S = 2.0  # stamps 12-20 frames a word, a drop word ~60 frames, a phrase card 45-60 (text study)
    PUNCHLINE = 0.5  # a slammed word lands in the quote's second half: its punchline, never mid-sentence
    RAMP_MIN_BEATS = 2.0  # a velocity ramp shorter than this is over before it reads
    HERO_MIN_IMPACT = 0.8  # a murky hero shot is swapped only for one at least this striking
    QUOTE_HOLD_S = 4.0  # an on_camera quote longer than this cuts away mid-quote when the moment lists cutaways
    QUOTE_OPEN_S = 1.8  # the speaker's opening phrase before the first cutaway
    QUOTE_PUNCH_S = 1.5  # at least this much of the quote's end is the speaker again (the punchline)
    QUOTE_MIN_FACE_S = 1.0  # a face piece shorter than this is a flicker
    QUOTE_MIN_AWAY_S = 1.2  # a cutaway span shorter than this is not worth leaving the face

    def _word_text(self, t, sb: SoundbiteRef, start: int, total: int) -> TextOverlay | str:
        """One word of the quote's punchline slammed on screen as it is said (user-liked ref: "again" over
        Jensen's eyes; All Eyes: "EFFED UP" on Karp's last line). The last time the word is said counts; a
        word said only in the quote's first half is dropped (critic: "a giant ADVERSARY across Karp's chest
        mid-sentence looks amateurish"). Returns the reason when there is no slam."""
        def norm(w: str) -> str:
            return "".join(ch for ch in w.lower() if ch.isalnum())

        key = norm(t.on_word)
        hits = [ws for w, ws, _ in sb.words if key and norm(w) == key]
        if not hits:
            return "not in the quote"
        hit = hits[-1]
        if sb.duration > 0 and (hit - sb.start) / sb.duration < self.PUNCHLINE:
            return "said mid-sentence, not on the punchline"
        f = start + round((hit - sb.start) * self.fps)
        n = min(start + total - f, round(self.WORD_TEXT_S * self.fps))
        if n < 6:
            return "too close to the moment's end"
        preset = t.preset if t.preset != "subtitle" else "impact"
        return TextOverlay(text=t.text or t.on_word, from_frame=f, duration_frames=n, preset=preset,
                           position=t.position)

    def _lyric_text(self, t, start: int, total: int) -> TextOverlay | None:
        """The song's own line as giant kinetic words, each word on its sung moment (refs: 'MONEY / IN THE
        RICH MAN'S WORLD' over the chorus). Word times are spread over the measured vocal line."""
        if not self.music_on or not self.music_pieces or not self.mref.vocals:
            return None
        p = self.music_pieces[-1]
        t0, t1 = self.mpos, self.mpos + total / self.fps
        lines = [(a, b, txt) for a, b, txt in self.mref.vocals if t0 - 0.05 <= a < t1 - 0.2]
        if not lines:
            self.notes.append("lyric text: no sung line in this moment")
            return None
        words: list[Word] = []
        for a, b, txt in lines[:1]:  # one line, big (two lines read as a lyric video)
            ws = txt.split()
            for k, w in enumerate(ws):
                tw = a + (b - a) * k / max(1, len(ws))
                words.append(Word(text=w, frame=p.at_frame + round((tw - p.src_start) * self.fps)))
        f0 = max(start, words[0].frame)
        end_s = lines[0][1]
        f1 = min(start + total, p.at_frame + round((end_s - p.src_start) * self.fps) + 12)
        if f1 - f0 < 8:
            return None
        return TextOverlay(text=join_words(w.text for w in words), from_frame=f0, duration_frames=f1 - f0,
                           preset="kinetic", words=[w for w in words if w.frame < f1], position=t.position)

    def _caption_gap(self, f0: int, f1: int) -> None:
        """Hide the captions while a slammed word is on screen (the caption would repeat it underneath)."""
        out: list[TextOverlay] = []
        for t in self.texts:
            end = t.from_frame + t.duration_frames
            if t.preset != "caption" or end <= f0 or t.from_frame >= f1:
                out.append(t)
                continue
            for a, b in ((t.from_frame, f0), (f1, end)):
                ws = [w for w in t.words if a <= w.frame < b]
                if b - a >= 4 and ws:
                    out.append(t.model_copy(update={"from_frame": a, "duration_frames": b - a, "words": ws,
                                                    "text": join_words(w.text for w in ws)}))
        self.texts = out

    def _build_under(self, m: Moment, sb: SoundbiteRef | None, index: int) -> Moment:
        """Pre-lap: start the music so that the point the next moment plays from (its music_jump_to_bar, or
        where the music would resume) arrives exactly when the quote ends. The track's own build rises under
        the words and the drop lands on the cut (refs: "the song's natural bass drop lands on the exact frame
        after Anakin finishes"). The song is under the quote from its first frame (user rule: "start music at
        very start, kinda weird to have it start halfway through the talking intro clip"): sung lines before the
        drop sit behind the lead-in low-pass, and when the song's lead before the drop is shorter than the
        quote it starts from its top partway in and _intro_bed loops its opening bars under the start. Falls
        back to duck when the music is already playing."""
        if sb is None or self.music_on:
            return m.model_copy(update={"music": "duck"})
        m = m.model_copy(update={"align_end": "free"})
        total = self._moment_frames(m, sb)
        moments = self.design.moments
        nxt = moments[index + 1] if index + 1 < len(moments) else None
        jb = nxt.music_jump_to_bar if nxt is not None else None
        target = self.bars[jb] if jb is not None and 0 <= jb < len(self.bars) else self.mpos
        pre = target - total / self.fps
        if pre >= 0:
            self.mpos = pre
            sung = vocals.overlap(self.mref.vocals, pre, target)
            self.notes.append(f"moment {m.name}: music builds under the quote from {pre:.2f}s; drop on the cut"
                              + (f" ({sung:.1f}s of sung lines behind the lead-in low-pass)" if sung > 0.3 else ""))
            return m
        self.prelap_frames = math.ceil(round(-pre * self.fps, 6))
        self.mpos = pre  # virtual start; the piece itself begins prelap_frames later (frame-exact, at song >= 0)
        self.notes.append(f"moment {m.name}: the song's {target:.2f}s before the drop is shorter than the quote; it "
                          f"starts from its top {self.prelap_frames / self.fps:.2f}s in, its opening bars looped "
                          "under the start")
        return m

    def _moment_frames(self, m: Moment, sb: SoundbiteRef | None) -> int:
        if m.length_unit == "soundbite":
            if sb is None:
                self.notes.append(f"moment {m.name}: soundbite length without a soundbite; 4 beats")
                return self._frames_for_beats(4)
            tail = 0 if sb.id.endswith("~cut") else SOUNDBITE_TAIL_FRAMES
            n = math.ceil(sb.duration * self.fps) + tail
            return self._snap_end(n, m.align_end)
        beats = m.length * (4 if m.length_unit == "bars" else 1)
        if beats <= 0:
            beats = 4
        n = self._frames_for_beats(beats)
        if sb is not None and n < math.ceil(sb.duration * self.fps):
            self.notes.append(f"moment {m.name}: {beats:g} beats is shorter than soundbite {sb.id}; extended")
            n = self._snap_end(math.ceil(sb.duration * self.fps) + SOUNDBITE_TAIL_FRAMES, m.align_end)
        return n

    def _shot_lengths(self, m: Moment, shots: list[ShotChoice], total: int) -> list[int]:
        if not shots:
            return [total]
        start_frame = self.frame
        lengths: list[int] = []
        acc_beats = 0.0
        fixed = [s.beats for s in shots]
        free_count = sum(1 for b in fixed if b <= 0)
        for i, s in enumerate(shots):
            if i == len(shots) - 1:
                lengths.append(total - sum(lengths))
                break
            if s.beats > 0 and self.music_on:
                acc_beats += s.beats
                end = self._frames_for_beats(acc_beats)  # measured from the moment start (self.frame)
                lengths.append(end - (sum(lengths)))
            elif s.beats > 0:
                lengths.append(round(s.beats * self.beat_s * self.fps))
            else:
                rest = total - sum(lengths) - sum(round(b * self.beat_s * self.fps) for b in fixed[i + 1:] if b > 0)
                share = rest // max(1, free_count)
                free_count -= 1
                if self.music_on:  # snap the cut to the nearest beat
                    share = self._snap_to_grid(start_frame + sum(lengths) + share) - start_frame - sum(lengths)
                lengths.append(share)
        # repair: every shot at least MIN_SHOT_FRAMES, total preserved
        out = [max(MIN_SHOT_FRAMES, x) for x in lengths]
        over = sum(out) - total
        while over > 0 and len(out) > 1:
            j = int(np.argmax(out))
            if out[j] - over >= MIN_SHOT_FRAMES:
                out[j] -= over
                over = 0
            else:
                over -= out[j] - MIN_SHOT_FRAMES
                out[j] = MIN_SHOT_FRAMES
        if sum(out) > total:  # too many shots for the moment: drop from the end
            while len(out) > 1 and sum(out) > total:
                out.pop()
                self.notes.append(f"moment {m.name}: too many shots for its length; dropped one")
            out[-1] = total - sum(out[:-1])
        elif sum(out) < total:
            out[-1] += total - sum(out)
        return out

    def readability(self, seg_id: str) -> float:
        seg = self.seg_by_id.get(seg_id)
        if seg is None:
            return 1.0  # black / unknown: nothing to read
        return qc.readability(seg, fit_blur=self._layout(seg, "auto") == "fitBlur")

    def _empty_crop(self, sh: ShotChoice) -> bool:
        """A fill shot whose crop window is mostly flat dark screen (visual.empty_crop_share): a webcam tile
        beside a screen share, cropped to the frame's aspect, is a head over black. Curated stills are composed
        on purpose, and a shot shown whole (fitBlur) shows the whole frame anyway."""
        g = self.seg_by_id.get(sh.segment_id)
        if g is None or qc.curated_still(g) or self._layout(g, sh.layout) != "fill":
            return False
        from .cliprender import band_for
        from .visual import EMPTY_CROP_SHARE, EMPTY_CROP_ZOOM, empty_crop_share
        track = self.inp.tracks.get(g.id) or []
        point = tuple(float(v) for v in track[len(track) // 2][1:4]) if track else None
        if point is None or point[2] < EMPTY_CROP_ZOOM:
            return False  # only a tracker zoomed onto a small face: a subject on a dark stage is not a screen
        lb = float(self.inp.style.grade.letterbox or 0)
        aspect = 1080 / (1920 * (band_for(lb) if lb >= 0.01 else 1.0))
        avoid = tuple(tuple(round(float(v), 4) for v in b) for b in (*g.overlay_boxes, *g.text_boxes))
        return empty_crop_share(g.source, (g.start + g.end) / 2, round(aspect, 4), g.subject_x,
                                g.subject_y, avoid, point) >= EMPTY_CROP_SHARE

    def _hard(self, seg: Segment) -> bool:
        return qc.hard_to_read(seg) or seg.source in self.night_sources

    def _night(self, seg: Segment) -> bool:  # a sensor picture or a murky frame: hard to read at any length
        return (qc.night_sensor(seg) or seg.source in self.night_sources
                or (0 < seg.brightness < qc.VERY_DIM and not qc.curated_still(seg)))

    def _readable_swap(self, shots: list[ShotChoice], i: int, n: int, *, need_clear: bool = False,
                       any_source: bool = False, bright: bool = False, min_impact: float = 0.0,
                       repeat: bool = False) -> str | None:
        """An unused, usable segment of the same source (same footage, so the same meaning in the edit) that
        reads within `n` frames and whose shot can hold them at the shot's speed; best impact x quality.
        `any_source`: when the source has nothing readable (a night-vision reel), an instant shot from another
        source the design already uses (on topic, same look) instead of stretching a neighbour over the gap.
        `bright`: replacing a murky drop shot, the swap must be clearly bright or backlit (not murky, dark, busy,
        borderline or an abstract graphic).
        `min_impact`: the drop's hero (the ramped shot) is only replaced by a shot as striking (Gemini
        visual_impact); a microscope eye is no stand-in for a drone swarm.
        `repeat`: the shot being replaced is a second use of a camera shot that stays in the edit, so that
        camera shot is out too."""
        seg = self.seg_by_id.get(shots[i].segment_id)
        if seg is None:
            return None
        from collections import Counter
        in_edit = [self.seg_by_id[x] for x in ({s_.segment_id for mo in self.design.moments for s_ in mo.shots}
                                               | {s_.segment_id for s_ in shots} | set(self.used))
                   if x in self.seg_by_id]
        design_sources = {g.source for g in in_edit}
        src_uses = Counter(g.source for g in in_edit)  # spread replacements: not four newspaper shots in a row
        cam_shots = {(g.source, g.shot_index) for g in in_edit if g.id != seg.id or repeat}
        taken = ({s.segment_id for s in shots} | set(self.used) | self.reserved  # later moments' picks too
                 | {s_.segment_id for mo in self.design.moments for s_ in mo.shots})
        sp, keys, _ = speed_keys(shots[i].speed, n)
        need = _source_seconds(sp, keys, n, self.fps)[1]
        best, best_key = None, -1.0
        for c in self.inp.segments:
            same = c.source == seg.source
            if ((not same and not (any_source and c.source in design_sources)) or c.id in taken or not c.usable
                    or c.id in self.inp.talking or (c.tags or {}).get("source") != "gemini"
                    or qc.burned_caption(c, c.source in self.banners)):
                continue
            cls = qc.read_class(self.readability(c.id))
            if (c.source, c.shot_index) in cam_shots:  # the same camera shot twice reads as a repeat
                continue
            if not same and (cls != "instant" or self._hard(c)):
                continue
            if n < round(qc.min_read_seconds(cls, self.beat_s, jitter=qc.BEAT_JITTER) * self.fps) - 1:
                continue
            if need_clear and (cls == "busy" or "dark" in c.flags or self._hard(c)
                               or self.readability(c.id) <= self.readability(seg.id)):
                continue  # a swap must read better than what it replaces
            if bright and (qc.murky(c) or "dark" in c.flags or cls == "busy" or self._hard(c)
                           or (c.tags or {}).get("shot_type") == "graphic"
                           or (c.brightness < qc.MURKY_BRIGHTNESS + 0.03 and c.contrast < qc.BACKLIT_CONTRAST)):
                continue  # replacing mud: the swap must be clearly bright or backlit, and a real subject
            if float((c.tags or {}).get("visual_impact", 0.5)) < min_impact:
                continue
            lo, hi = self._shot_extent(c)
            if hi - lo + 1e-3 < need:
                continue
            if self._empty_crop(shots[i].model_copy(update={"segment_id": c.id})):
                continue
            key = (float((c.tags or {}).get("visual_impact", 0.5)) * c.quality
                   + (1.0 if same else -0.15 * src_uses[c.source]))
            if key > best_key:
                best, best_key = c.id, key
        return best

    def _strobe(self, m: Moment) -> bool:
        """A strobe: images flashed two to four a second as one pattern (an equation strobe), read as a family
        rather than one by one. The moment says so by name, or the design's concept is a strobe and the moment
        is a run of sub-beat cuts (the Alpoge "EQUATION STROBE" opened on a 'drop' moment of 0.5-0.75 beat
        shots). The readability merge folded every one of those shots into its neighbour: 39 cuts became 12."""
        if "strobe" in m.name.lower():
            return True
        d = self.design
        beats = [s.beats for s in m.shots]
        return ("strobe" in f"{d.name} {d.concept}".lower() and len(beats) >= STROBE_MIN_SHOTS
                and all(0 < b <= STROBE_MAX_BEATS for b in beats))

    def _readable(self, m: Moment, shots: list[ShotChoice], lengths: list[int]
                  ) -> tuple[list[ShotChoice], list[int]]:
        """Every shot stays up long enough to be understood: one beat for an instantly readable shot, two or
        more for a busy one (qc.READ_MIN). A shot under its floor merges with a neighbour: the less readable
        of the two (or the one whose footage can't hold the joint length) is dropped and the other takes both
        slots, so the remaining cuts stay on the grid. The user's rule: "you can do 1 cut per beat if the shots
        are easy to understand". In a strobe (_strobe) each shot gets the next faster class's floor: a clear
        shot may flash for half a beat, a busy one needs a beat."""
        shots, lengths = list(shots), list(lengths)
        drop = "drop" in m.name.lower()
        strobe = self._strobe(m)
        def labelled(sh: ShotChoice) -> bool:
            g = self.seg_by_id.get(sh.segment_id)
            return g is not None and (qc.burned_caption(g, g.source in self.banners) or self._empty_crop(sh))

        def holds(sh: ShotChoice, n: int) -> bool:
            g = self.seg_by_id.get(sh.segment_id)
            if g is None:
                return sh.segment_id == "black"
            lo, hi = self._shot_extent(g)
            sp, keys, _ = speed_keys(sh.speed, n)
            return hi - lo + 1e-3 >= _source_seconds(sp, keys, n, self.fps)[1]

        i = 0
        while i < len(shots):  # a lower-third label / burned-in captions under a montage shot
            s_ = shots[i]
            if not labelled(s_):
                i += 1
                continue
            alt, where = self._readable_swap(shots, i, lengths[i]), "same source"
            if alt is None:
                alt, where = self._readable_swap(shots, i, lengths[i], any_source=True), "another source in the edit"
            if alt is not None:
                self.notes.append(f"moment {m.name}: {s_.segment_id} {'shows mostly empty screen in its crop' if self._empty_crop(s_) else 'carries a lower third / burned-in captions'}; "
                                  f"swapped for {alt} ({where})")
                shots[i] = s_.model_copy(update={"segment_id": alt})
                i += 1
                continue
            # nothing clean to swap in: a clean neighbour takes the slot too, so the cuts stay on the grid
            nbrs = [k for k in (i - 1, i + 1) if 0 <= k < len(shots) and not labelled(shots[k])
                    and holds(shots[k], lengths[k] + lengths[i])]
            if not nbrs:
                self.notes.append(f"moment {m.name}: {s_.segment_id} carries a lower third; kept: no clean stand-in")
                i += 1
                continue
            k = max(nbrs, key=lambda k: self.readability(shots[k].segment_id))
            a, b = sorted((i, k))
            kept = shots[k] if k == a else shots[k].model_copy(update={"transition_in": shots[a].transition_in})
            self.notes.append(f"moment {m.name}: {s_.segment_id} carries a lower third and nothing clean can stand "
                              f"in; dropped, {shots[k].segment_id} holds {lengths[a] + lengths[b]} f")
            shots[a:b + 1] = [kept]
            lengths[a:b + 1] = [lengths[a] + lengths[b]]
            i = a + 1
        for i, s_ in enumerate(shots):  # busy / thermal / night vision: a faster-reading shot of the same footage
            seg = self.seg_by_id.get(s_.segment_id)  # is better at any length
            dim = drop and seg is not None and qc.murky(seg)  # the drop must read at a glance: no mud
            if seg is not None and (qc.read_class(self.readability(s_.segment_id)) == "busy" or self._hard(seg)
                                    or dim):
                hero = s_.speed in RAMPS  # the one ramped shot: its stand-in must hit as hard
                impact = float((seg.tags or {}).get("visual_impact", 0.5))
                floor = max(self.HERO_MIN_IMPACT, impact - 0.1) if hero else 0.0
                if dim:  # a murky shot is only traded for one as striking: the judge preferred Deterrence's
                    floor = max(floor, impact)  # dusk jet (0.95) to a cleanroom (0.6) and abstract streaks
                alt = self._readable_swap(shots, i, lengths[i], need_clear=not dim, bright=dim, min_impact=floor)
                where = "same source"
                if alt is None and self._night(seg):  # murk stays in its source: another source's 'brighter'
                    # shot cost Deterrence its tactical-map beat (the judge's pick) for a generic military clip
                    alt, where = self._readable_swap(shots, i, lengths[i], need_clear=not dim, bright=dim,
                                                     any_source=True, min_impact=floor), "another source in the edit"
                if alt is not None:
                    why = "murky (dim and flat) in the drop" if dim else "hard to read"
                    self.notes.append(f"moment {m.name}: {s_.segment_id} is {why}; swapped for {alt} ({where})")
                    shots[i] = s_.model_copy(update={"segment_id": alt})
                elif dim:
                    self.notes.append(f"moment {m.name}: {s_.segment_id} is murky in the drop; kept: nothing "
                                      "brighter is as striking" + (" (the hero ramp)" if hero else ""))
        while len(shots) > 1:
            bad = None
            for i, (s, n) in enumerate(zip(shots, lengths, strict=True)):
                if s.segment_id == "black":
                    continue
                cls = qc.read_class(self.readability(s.segment_id))
                if strobe:  # flashed as one pattern: each shot gets the next faster class's floor
                    cls = qc.READ_CLASSES[max(0, qc.READ_CLASSES.index(cls) - 1)]
                seg = self.seg_by_id.get(s.segment_id)
                if (n < round(qc.min_read_seconds(cls, self.beat_s, jitter=qc.BEAT_JITTER) * self.fps) - 1
                        or (seg is not None and self._night(seg))):  # unswappable night vision / murk: drop it
                    bad = i
                    break
            if bad is None:
                break
            alt = self._readable_swap(shots, bad, lengths[bad], need_clear=True)
            if alt is not None:
                self.notes.append(f"moment {m.name}: {shots[bad].segment_id} too busy for {lengths[bad]} f; "
                                  f"swapped for {alt} (same source, reads faster)")
                shots[bad] = shots[bad].model_copy(update={"segment_id": alt})
                continue
            nbrs = [k for k in (bad + 1, bad - 1) if 0 <= k < len(shots)]

            def nbr_key(k: int, bad: int = bad) -> tuple:  # the neighbour that can absorb the slot best
                seg = self.seg_by_id.get(shots[k].segment_id)
                if seg is None:
                    return (False, False, False, 0.0)
                lo, hi = self._shot_extent(seg)
                n2 = lengths[k] + lengths[bad]
                sp, keys, _ = speed_keys(shots[k].speed, n2)
                score = self.readability(shots[k].segment_id)
                return (not self._hard(seg), hi - lo + 1e-3 >= _source_seconds(sp, keys, n2, self.fps)[1],
                        qc.read_class(score) != "busy", score)

            j = max(nbrs, key=nbr_key)
            a, b = sorted((bad, j))
            joint = lengths[a] + lengths[b]

            def keep_key(k: int, joint: int = joint) -> tuple:
                seg = self.seg_by_id.get(shots[k].segment_id)
                if seg is None:
                    return (False, False, False, 0.0)
                lo, hi = self._shot_extent(seg)
                sp, keys, _ = speed_keys(shots[k].speed, joint)
                score = self.readability(shots[k].segment_id)
                return (not self._hard(seg), hi - lo + 1e-3 >= _source_seconds(sp, keys, joint, self.fps)[1],
                        qc.read_class(score) != "busy", score)

            keep = max((a, b), key=keep_key)
            drop = b if keep == a else a
            self.notes.append(
                f"moment {m.name}: {shots[bad].segment_id} is hard to read "
                f"({qc.read_class(self.readability(shots[bad].segment_id))}, {lengths[bad]} f); "
                f"dropped {shots[drop].segment_id}, {shots[keep].segment_id} holds {joint} f")
            kept = shots[keep] if keep == a else shots[keep].model_copy(update={"transition_in": shots[a].transition_in})
            shots[a:b + 1] = [kept]
            lengths[a:b + 1] = [joint]
        return shots, lengths

    def _snap_to_grid(self, frame: int) -> int:
        p = self.music_pieces[-1]
        t = p.src_start + (frame - p.at_frame) / self.fps
        i = bisect.bisect_left(self.beats, t)
        cands = [self.beats[k] for k in (i - 1, i) if 0 <= k < len(self.beats)]
        if not cands:
            return frame
        best = min(cands, key=lambda b: abs(b - t))
        return p.at_frame + round((best - p.src_start) * self.fps)

    def _event_frames(self, at: str, start: int, cuts: list[int], end: int, words: list[int]) -> list[int]:
        if at == "start":
            return [start]
        if at == "end":
            return [end]
        if at == "each_cut":
            return cuts or [start]
        if at == "first_word":
            return words[:1] or [start]
        if at == "last_word":
            return words[-1:] or [end]
        return [start]

    def _add_effect(self, kind: str, f: int, intensity: float, start: int, end: int) -> None:
        if kind in ("flash", "shake"):
            self.impacts.append(Impact(frame=f, kind=kind, intensity=intensity, duration_frames=4 if kind == "flash" else 6))
        elif kind == "zoom_punch":
            self.impacts.append(Impact(frame=f, kind="punch", intensity=intensity, duration_frames=7))
        elif kind == "rgb_split":
            self.tracks.append(Track(prop="rgbSplit", keyframes=[
                Keyframe(frame=max(0, f - 1), value=0, easing="hold"), Keyframe(frame=f, value=18 * intensity, easing="hold"),
                Keyframe(frame=f + 8, value=0, easing="easeOutExpo")]))
        elif kind == "glitch":
            self.tracks.append(Track(prop="glitch", keyframes=[
                Keyframe(frame=max(0, f - 1), value=0, easing="hold"), Keyframe(frame=f, value=min(1.0, intensity), easing="hold"),
                Keyframe(frame=f + 5, value=0, easing="hold")]))
        elif kind == "blur_in":
            self.tracks.append(Track(prop="blur", keyframes=[
                Keyframe(frame=f, value=24 * intensity, easing="hold"), Keyframe(frame=f + 10, value=0, easing="easeOutExpo")]))
        elif kind == "strobe":
            k = 0
            for bf in self.beat_frames:
                if start <= bf < end:
                    self.impacts.append(Impact(frame=bf, kind="flash", intensity=0.35 * intensity, duration_frames=3))
                    k += 1
        elif kind == "fade_black":
            # black on the moment's last frame, full brightness again from the next moment's first frame: global
            # brightness tracks multiply, so a dip left at 0 blacked out the rest of the edit (Predators, 2026-12-01)
            self.tracks.append(Track(prop="brightness", keyframes=[
                Keyframe(frame=max(start, end - 12), value=1, easing="hold"),
                Keyframe(frame=max(start + 1, end - 1), value=0, easing="easeIn"),
                Keyframe(frame=end, value=1, easing="hold")]))

    def _two_world_grade(self) -> None:
        """The style's drop grade (styles.DropGrade) from the first quote -> drop hard cut on; from the first
        frame when the edit has no such pivot."""
        dg = self.inp.style.drop_grade
        if dg is None or not self.clips:
            return
        cut_frames = {c.from_frame for c in self.clips}
        at = next((end for _, end, _ in self.quote_spans
                   if end < self.frame and end in cut_frames and self._music_at(end) is not None), 0)
        for prop, v in (("saturate", dg.saturate), ("contrast", dg.contrast)):
            if abs(v - 1.0) > 1e-6:
                keys = [Keyframe(frame=0, value=v, easing="hold")] if at == 0 else [
                    Keyframe(frame=at - 1, value=1.0, easing="hold"), Keyframe(frame=at, value=v, easing="hold")]
                self.tracks.append(Track(prop=prop, keyframes=keys))
        if at:
            self.notes.append(f"two-world grade: drop look from frame {at}")

    def _cap_flashes(self) -> None:
        """At most MAX_FLASHES_PER_S flashes in any one second (WCAG 2.3.1's three-flash threshold): a strobe
        or per-cut flashes at a fast tempo can exceed it. The strongest flashes are kept."""
        flashes = sorted((i for i in self.impacts if i.kind == "flash"), key=lambda i: (-i.intensity, i.frame))
        kept: list[Impact] = []
        for im in flashes:  # keep it if every one-second window around it still has room
            if all(sum(lo <= k.frame < lo + self.fps for k in kept) < MAX_FLASHES_PER_S
                   for lo in range(im.frame - self.fps + 1, im.frame + 1)):
                kept.append(im)
        dropped = len(flashes) - len(kept)
        if dropped:
            keep = {id(k) for k in kept}
            self.impacts = [i for i in self.impacts if i.kind != "flash" or id(i) in keep]
            self.notes.append(f"{dropped} flashes dropped: at most {MAX_FLASHES_PER_S} per second")

    def _sfx(self, kind: str, f: int, gain: float) -> None:
        self.sfx.append(SfxCue(kind=kind, at_frame=max(0, f), gain_db=gain))

    def _styled(self, t: TextOverlay) -> TextOverlay:
        """Fill font/colour/weight from the style's per-preset text looks (styles are data)."""
        ps = self.inp.style.text.presets.get(t.preset)
        if ps is None:
            return t
        return t.model_copy(update={"font_family": t.font_family or ps.fontFamily, "color": t.color or ps.color,
                                    "weight": t.weight or ps.weight, "size": t.size or ps.size,
                                    "accent": t.accent or ps.accent, "phrase": t.phrase or ps.phrase,
                                    "reveal": t.reveal or ps.reveal, "italic": t.italic or ps.italic,
                                    "case": t.case or ps.case, "tracking": t.tracking or ps.tracking,
                                    "shadow": t.shadow or ps.shadow, "opacity": t.opacity or ps.opacity,
                                    "strobe": t.strobe or ps.strobe, "box": t.box or ps.box,
                                    "emphasis": t.emphasis or ps.emphasis, "emph_color": t.emph_color or ps.emph_color})

    def compile_moment(self, m: Moment, mi: int) -> None:
        sb = None
        if m.soundbite_id:
            sb = self.inp.soundbites.get(m.soundbite_id)
            if sb is None:
                self.notes.append(f"moment {m.name}: unknown soundbite {m.soundbite_id!r}")
            elif m.cut_off_words:
                sb = truncate_soundbite(sb, m.cut_off_words)
                if sb.id.endswith("~cut"):
                    m = m.model_copy(update={"align_end": "free"})
        m = self._avoid_vocals(m, sb)
        if m.music == "build_under":
            m = self._build_under(m, sb, mi)
        if m.music == "build_under":  # from _build_under's pre-roll point (maybe partway into the quote)
            off, self.prelap_frames = self.prelap_frames, 0
            self.frame += off
            self.mpos += off / self.fps
            self._start_music(None)
            self.frame -= off
            self.mpos -= off / self.fps
        elif m.music in ("play", "duck"):
            self._start_music(m.music_jump_to_bar)
        else:
            if self.music_on and self.music_pieces:
                self.music_pieces[-1].fade_out_frames = max(self.music_pieces[-1].fade_out_frames, 2)
            self.music_on = False
            if m.music_jump_to_bar is not None and 0 <= m.music_jump_to_bar < len(self.bars):
                self.mpos = self.bars[m.music_jump_to_bar]
        start = self.frame
        total = self._moment_frames(m, sb)
        # beat frames inside this moment (for strobe and the plan's beat list)
        if self.music_on:
            p = self.music_pieces[-1]
            for b in self.beats:
                fr = p.at_frame + round((b - p.src_start) * self.fps)
                if max(start, p.at_frame) <= fr < start + total and b >= self.mpos - 0.02:
                    self.beat_frames.append(fr)

        # shots
        word_frames: list[int] = []
        cuts: list[int] = []
        face_span: tuple[int, int] | None = None
        if sb is not None and m.soundbite_mode in ("on_camera", "reveal"):
            seg_id = self.inp.speaker_segments.get(sb.id.removesuffix("~cut"))
            seg = self.seg_by_id.get(seg_id) if seg_id else None
            if seg is None:
                seg = next((s for s in self.inp.segments if s.source == sb.path and s.start <= sb.start < s.end), None)
            pick = self._speaker_elsewhere(m, seg)
            if seg is None:
                self.notes.append(f"{sb.id}: no footage segment covers the speaker; using voiceover")
                m = m.model_copy(update={"soundbite_mode": "voiceover"})
            elif pick is not None:
                self.notes.append(f"{sb.id}: the footage under the quote ({seg.id}: "
                                  f"\"{_describe(seg)[:60]}\") shows nobody speaking (voice over other picture); "
                                  f"voiceover over the design's {pick.id}, which shows the speaker")
                m = m.model_copy(update={"soundbite_mode": "voiceover", "shots": self._speaker_cover(m, pick, total)})
            else:
                first = m.shots[0] if m.shots else ShotChoice(segment_id=seg.id)
                face = first.model_copy(update={"segment_id": seg.id, "speed": "normal"})
                pieces = self._dark_open(m, sb, seg, total, self._quote_pieces(m, sb, seg, total))
                if len(pieces) > 1:  # the speaker's context label names the face: only while it is on screen
                    face_span = next(((start + f0, f1 - f0) for k, f0, f1, _ in pieces if k == "face"), None)
                for kind, f0, f1, shots in pieces:
                    self.frame = start + f0
                    if f0 > 0:
                        cuts.append(self.frame)
                    if kind == "face":
                        self._add_clip_lipsync(seg, f1 - f0, face, sb, m.name, offset=f0 / self.fps)
                    else:
                        self._lay_shots(m, shots, f1 - f0, sb, cuts)
                self.frame = start
                near = [s for s in self.inp.segments if s.source == seg.source and s.start < sb.end and s.end > sb.start]
                if m.captions and _burned_subtitles(seg, near):
                    self.notes.append(f"{seg.id}: subtitles already burned in; our captions skipped")
                    m = m.model_copy(update={"captions": False})
        if not (sb is not None and m.soundbite_mode in ("on_camera", "reveal")):
            shots = m.shots or self._filler_shots(m, total)
            self._lay_shots(m, shots, total, sb, cuts)
            self.frame = start  # rewind; the moment advances below
        # dialogue + captions
        if sb is not None:
            self.quote_spans.append((start, start + total, m.music))
            # refs keep the bed audible under speech; a build under a quote sits ~12 dB down (ref: -10..-14)
            duck = {"duck": -9.0, "play": -5.0, "silent": 0.0, "build_under": -12.0}[m.music]
            self.dialogue.append(DialoguePiece(path=sb.path, src_start=sb.start, src_end=sb.end, at_frame=start,
                                               duck_db=duck, voice_only=True))
            words = [Word(text=w, frame=start + round((ws - sb.start) * self.fps)) for w, ws, _ in sb.words]
            word_frames = [w.frame for w in words]
            if m.captions and words:
                lift = {_norm_word(w) for w in self.inp.emphasis.get(sb.id.removesuffix("~cut"), [])}
                cap = [Word(text=w, frame=start + round((ws - sb.start) * self.fps), emph=_norm_word(w) in lift)
                       for w, ws in sb.caption_words()]
                self.texts.append(self._styled(TextOverlay(text=join_words(w.text for w in cap), from_frame=start,
                                                           duration_frames=total, phrase=bool(sb.translation),
                                                           preset="caption", words=cap, position="lower")))
        # texts
        for t in m.texts:
            if t.lyric:
                ov = self._lyric_text(t, start, total)
                if ov is not None:
                    self.texts.append(self._styled(ov))
                continue
            if t.on_word:
                ov = self._word_text(t, sb, start, total) if sb is not None else "no quote in this moment"
                if isinstance(ov, TextOverlay):
                    self.texts.append(self._styled(ov))
                    self._caption_gap(ov.from_frame, ov.from_frame + ov.duration_frames)
                else:
                    self.notes.append(f"moment {m.name}: on_word {t.on_word!r} {ov}; text skipped")
                continue
            if not t.text:
                continue
            if t.span == "first_shot" and len(self.clips):
                first = next((c for c in self.clips if c.from_frame >= start), None)
                f0, n = (first.from_frame, first.duration_frames) if first else (start, total)
            elif t.span == "last_shot":
                last = self.clips[-1]
                f0, n = last.from_frame, last.duration_frames
            elif face_span is not None and t.preset == "subtitle":
                f0, n = face_span  # "ALEX KARP · CEO" over a cutaway of soldiers misnames them (the judge)
            else:
                f0, n = start, total
            if t.preset in ("impact", "drop"):  # a stamp or drop word holds <= 2 s, then cuts out (references)
                n = min(n, round(self.STAMP_MAX_S * self.fps))
            self.texts.append(self._styled(TextOverlay(text=t.text, from_frame=f0, duration_frames=max(6, n),
                                                       preset=t.preset, position=t.position)))
        end = start + total
        for e in m.effects:
            for f in self._event_frames(e.at, start, cuts, end, word_frames):
                self._add_effect(e.kind, min(f, end - 1) if e.at != "end" else f, e.intensity, start, end)
        for s in m.sfx:
            for f in self._event_frames(s.at, start, cuts, end, word_frames):
                self._sfx(s.kind, f, s.gain_db)
        if self.music_on:
            self._advance_music(total)
        self.frame = end

    def _speaker_elsewhere(self, m: Moment, seg: Segment | None) -> Segment | None:
        """The design's first shot when it, not the footage under the quote, shows the speaker: trailers lay a
        line over other picture, so the shot under the words can be someone else entirely (F1: Brad Pitt's "If the
        last thing I do..." over a couple kissing; Avatar: Varang's "Your goddess has no dominion" over Neytiri
        snarling, "CAPTION AND FIRST CLIP NOT MATCHED", 2026-11-30), while the director picked, by eye, a shot of
        the speaker talking from another source. Judged on Gemini's descriptions; without them, None."""
        if seg is None or not m.shots:
            return None
        pick = self.seg_by_id.get(m.shots[0].segment_id)
        if pick is None or pick.source == seg.source:
            return None
        if (seg.tags or {}).get("source") != "gemini" or (pick.tags or {}).get("source") != "gemini":
            return None
        return pick if _speaks(pick) and not _speaks(seg) else None

    DARK_OPEN_S = 0.6  # a quote whose own picture stays black this long at its start opens on other shots

    def _dark_open(self, m: Moment, sb: SoundbiteRef, seg: Segment, total: int,
                   pieces: list[tuple[str, int, int, list[ShotChoice]]]
                   ) -> list[tuple[str, int, int, list[ShotChoice]]]:
        """A trailer often fades in from black while the line starts (Dune Part Two, 2026-12-01: "He who can
        destroy a thing..." played over 2.3 s of black, captions alone, before Paul's face lit up). The words
        before the picture lights up play over other shots of the speaker (else the moment's other shots, else
        filler); the lip-synced face takes over from the first word start after the black."""
        dark = self.inp.dark_open.get(sb.id.removesuffix("~cut"), 0.0)
        if dark < self.DARK_OPEN_S or not pieces or pieces[0][0] != "face" or pieces[0][1] != 0:
            return pieces
        fps, keep = self.fps, round(self.QUOTE_MIN_FACE_S * self.fps)
        starts = [round((ws - sb.start) * fps) for _w, ws, _we in sb.words]
        df = next((f for f in starts if f >= dark * fps), round(dark * fps))
        rest = [(k, max(f0, df), f1, sh) for k, f0, f1, sh in pieces if f1 > df]
        extra: list[ShotChoice] = []
        end = df
        if rest and rest[0][0] == "face" and rest[0][2] - rest[0][1] < keep:  # too little face left: a flicker
            end, rest = rest[0][2], rest[1:]
            if rest and rest[0][0] == "broll":
                end, extra, rest = rest[0][2], list(rest[0][3]), rest[1:]
        if not any(k == "face" for k, *_ in rest):
            return pieces
        def free(c: ShotChoice) -> bool:  # a talking shot from the quote's own file is re-synced to the voice
            g = self.seg_by_id.get(c.segment_id)  # (_enforce_lipsync): it would show the black again
            return c.segment_id != seg.id and not (g is not None and g.source == seg.source
                                                   and (c.segment_id in self.inp.talking or _speaks(g)))

        cover = [c for c in self._speaker_cover(m, seg, df) if free(c)]
        if not cover:
            cover = [c for c in m.shots if c.segment_id != seg.id
                     and getattr(self.seg_by_id.get(c.segment_id), "source", seg.source) != seg.source]
        cover = [c.model_copy(update={"beats": 0.0}) for c in cover] or self._filler_shots(m, end)
        cover += [c for c in extra if c.segment_id not in {x.segment_id for x in cover} and free(c)]
        if not cover:
            return pieces
        self.notes.append(f"{sb.id}: the picture under the quote is black for its first {dark:.1f} s (a fade-in); "
                          f"the words before it lights up play over {', '.join(c.segment_id for c in cover)}")
        return [("broll", 0, end, cover), *rest]

    SPEAKER_SHOT_S = 2.2  # a voiceover over its speaker changes picture about this often

    def _star_face(self, seg: Segment) -> bool:
        """A close-up Gemini's own tags name as the star (not the file name: every clip of an "Avatar: Fire and
        Ash" trailer matched the star "Ash Na'vi", and banshee riders covered Varang's line, 2026-11-30)."""
        t = seg.tags or {}
        if t.get("source") != "gemini" or t.get("shot_type") not in ("close", "extreme_close"):
            return False
        from dataclasses import replace

        return star_present(replace(seg, source=""), self.inp.stars)

    def _same_speaker(self, pick: Segment):
        """(test, name) for the close-ups that show the pick's speaker: the edit's star when Gemini names them in
        the pick, else the pick's own labelled subject. Avatar (2026-11-30): Gemini named Varang in 2 shots and
        called her "Ash Na'vi woman" in every close-up, so a star-only test found no cover and held one shot
        for 7.5 s. A label needs a capital (a name or a people: "Ash Na'vi woman", "Neytiri"), never "fire"."""
        if self.inp.stars and self._star_face(pick):
            return self._star_face, self.inp.stars[0]
        t = pick.tags or {}
        if t.get("source") != "gemini" or t.get("shot_type") not in ("close", "extreme_close"):
            return None
        label = next((str(x) for x in t.get("subjects") or [] if re.search(r"\b[A-Z]", str(x))), None)
        if not label:
            return None

        def same(s: Segment) -> bool:
            u = s.tags or {}
            return (u.get("source") == "gemini" and u.get("shot_type") in ("close", "extreme_close")
                    and label in (str(x) for x in u.get("subjects") or []))
        return same, label

    def _speaker_cover(self, m: Moment, pick: Segment, total: int) -> list[ShotChoice]:
        """The shots a quote voiced over its speaker plays: the design's own, then (when the pick shows the edit's
        star) more of the star, each ~SPEAKER_SHOT_S, so the voice stays on its speaker instead of reading on
        through the pick's source into other people (F1: Brad's 0.8 s close-up ran on into Damson Idris and a gym
        for the rest of his 6.8 s line). Shots where the star isn't talking come first: no lips out of sync."""
        shots = list(m.shots)
        want = max(1, round(total / self.fps / self.SPEAKER_SHOT_S))
        who = None if len(shots) >= want else self._same_speaker(pick)
        if who is None:
            return shots
        shows, name = who
        have = {s.segment_id for s in shots}
        cands = [s for s in self.inp.segments
                 if s.usable and s.id not in have and not self.used.get(s.id) and shows(s)
                 and not self._hard(s) and not qc.burned_caption(s, s.source in self.banners)
                 and s.duration >= 0.6 * self.SPEAKER_SHOT_S]
        talking = self.inp.talking
        cands.sort(key=lambda s: (s.id in talking or _speaks(s), s.source != pick.source,
                                  -((s.tags or {}).get("visual_impact", 0.5) * s.quality), s.id))
        extra = []
        for s in cands:  # one shot per camera shot: no two windows of the same shot side by side
            if len(shots) + len(extra) >= want:
                break
            if all(not (e.source == s.source and e.shot_index == s.shot_index) for e in extra):
                extra.append(s)
        if extra:
            self.notes.append(f"moment {m.name}: the quote stays on its speaker: {len(extra)} more shots of "
                              f"{name} ({', '.join(e.id for e in extra)})")
        first = shots[0]
        if pick.duration < total / self.fps / (len(extra) + len(shots)):  # its own camera shot, not a read-on
            first = first.model_copy(update={"beats": max(1.0, float(round(pick.duration / self.beat_s)))})
        return [first, *[ShotChoice(segment_id=e.id, move="drift") for e in extra], *shots[1:]]

    def _quote_pieces(self, m: Moment, sb: SoundbiteRef, seg: Segment, total: int
                      ) -> list[tuple[str, int, int, list[ShotChoice]]]:
        """How a quote moment alternates the lip-synced speaker ("face") and the moment's cutaway shots
        ("broll"), as (kind, first frame, end frame, shots) relative to the moment start. Cuts sit on word
        starts. reveal: cutaways, then the face from the punchline (the quote's last sentence). on_camera: the
        face throughout, unless the quote runs over QUOTE_HOLD_S and the moment lists cutaways: then face for
        the first phrase, cutaways, face again for the punchline (the liked references change picture every
        ~2 s inside a quote; a 6.6 s hold on Karp was the slow hook every critic named)."""
        fps = self.fps
        broll = [s.model_copy(update={"beats": 0.0}) for s in m.shots
                 if s.segment_id != seg.id and (self.seg_by_id.get(s.segment_id) is None
                                                or self.seg_by_id[s.segment_id].source != seg.source)]
        whole = [("face", 0, total, [])]
        if not broll or not sb.words:
            if m.soundbite_mode == "reveal":
                self.notes.append(f"moment {m.name}: reveal without cutaway shots; on camera throughout")
            return whole
        starts = [round((ws - sb.start) * fps) for _w, ws, _we in sb.words]
        ends = [starts[i + 1] for i, (w, _ws, _we) in enumerate(sb.words[:-1])
                if w.rstrip("\"'”’)").endswith((".", "?", "!"))]  # frames where a new sentence starts

        def near(f: float) -> int:
            return min((x for x in starts if 0 < x < total), key=lambda x: abs(x - f), default=round(f))

        min_face, min_away = round(self.QUOTE_MIN_FACE_S * fps), round(self.QUOTE_MIN_AWAY_S * fps)
        p = ends[-1] if ends else None
        if p is None or total - p < min_face or total - p > 0.55 * total:
            p = near(total - max(self.QUOTE_PUNCH_S * fps, 0.35 * total))
        if m.soundbite_mode == "reveal":
            if p < min_away or total - p < min_face:
                self.notes.append(f"moment {m.name}: quote too short to reveal the speaker; on camera throughout")
                return whole
            return [("broll", 0, p, broll), ("face", p, total, [])]
        if total < self.QUOTE_HOLD_S * fps:
            return whole
        first = [e for e in ends if self.QUOTE_MIN_FACE_S * fps <= e <= 3.0 * fps]
        a = first[0] if first else near(self.QUOTE_OPEN_S * fps)
        if p - a < min_away or a < min_face:
            return whole
        return [("face", 0, a, []), ("broll", a, p, broll), ("face", p, total, [])]

    def _lay_shots(self, m: Moment, shots: list[ShotChoice], total: int, sb: SoundbiteRef | None,
                   cuts: list[int]) -> None:
        """Lay `shots` over `total` frames from self.frame (a whole moment, or the cutaway span of a quote):
        beat-timed lengths, readability merges, unusable / repeated / missing-star swaps. Leaves self.frame at
        the end of the span; cuts after its first frame go to `cuts`."""
        s0 = self.frame
        lengths = self._shot_lengths(m, shots, total)
        shots, lengths = self._readable(m, shots, lengths)
        used_here: set[str] = set()
        for shot, n in zip(shots, lengths, strict=False):
            seg = self._segment(shot.segment_id)
            if shot.segment_id != "black" and (seg is None or not seg.usable or shot.segment_id in used_here):
                alt = self._fallback_segment(used_here)
                if seg is not None:
                    why = "unusable" if not seg.usable else "repeated in the moment"
                    self.notes.append(f"moment {m.name}: {shot.segment_id} {why} -> {alt.id if alt else 'black'}")
                seg = alt
            # frame one shows the star (critic, anime: "two seconds on a spinning sword in fog before any
            # character"): even b-roll swaps there; a news / title card may still open
            opener = self.frame == 0 and bool(self.inp.stars) and seg is not None and not _texty(seg)
            # the quote's own footage is what it narrates: the toe-tap replay under "are the feet down?"
            # stays though it shows the receiver, not the QB star (NFL: swapped for a celebration)
            narrated = sb is not None and seg is not None and Path(seg.source).name == Path(sb.path).name
            if seg is not None and (self._star_slot(m) or opener) and not star_present(seg, self.inp.stars) \
                    and (has_people(seg) or opener) and not narrated:
                alt = self._star_swap(seg, n, used_here | {x.segment_id for x in shots})
                self.notes.append(f"moment {m.name}: {seg.id} doesn't show {self.inp.stars[0]}"
                                  + (f"; swapped for {alt.id}" if alt else "; no unused star shot from that source / event"))
                if alt is not None:
                    seg, shot = alt, shot.model_copy(update={"segment_id": alt.id})
            if seg is not None:
                used_here.add(seg.id)
            if self.frame > s0:
                cuts.append(self.frame)
            self._add_clip(seg, n, shot, role=m.name, section=m.name)
            self.frame += n

    def _add_clip_lipsync(self, seg: Segment, n: int, shot: ShotChoice, sb: SoundbiteRef, name: str,
                          offset: float = 0.0) -> None:
        """The speaker saying the quote from `offset` seconds into it, for n frames (exact lip sync)."""
        shot = shot.model_copy(update={"speed": "normal"})
        at = sb.start + offset
        clip = self._add_clip(seg, n, shot, start=at, role=name, section=name)
        # Lip sync is exact: picture and voice come from the same source at the same source times, at 1x. The
        # clip reads straight through the source (past a camera cut if the quote runs on: still the same
        # timeline, so still in sync); nothing may move this in-point later.
        if abs(clip.source.start - at) > 1e-3:
            self.notes.append(f"{sb.id}: quote runs past the speaker's camera shot; reading on through the source")
        clip.source.start = round(at, 4)
        clip.speed = 1.0
        clip.source.speed_keys = []
        clip.source.motion_blur = 0.0
        self.locked.add(clip.id)

    def _enforce_lipsync(self) -> None:
        """Every clip under a dialogue piece from the same source must show the same source instant the voice
        plays (|offset| <= 1 frame) at 1x, unless it is a cutaway: a non-talking shot more than LIPSYNC_CUTAWAY_S
        away (game footage under its own commentary). Violations are repaired (in-point snapped, speed reset) and noted;
        `lipsync_errors()` is the independent check tests and the plan validator run."""
        for c in self.clips:
            for dp in self.dialogue:
                if c.source.path != dp.path:
                    continue
                a1 = dp.at_frame + round((dp.src_end - dp.src_start) * self.fps)
                if c.from_frame >= a1 or c.from_frame + c.duration_frames <= dp.at_frame:
                    continue
                want = dp.src_start + (c.from_frame - dp.at_frame) / self.fps
                if (abs(c.source.start - want) > LIPSYNC_CUTAWAY_S
                        and c.source.segment_id not in self.inp.talking):
                    continue  # a cutaway from elsewhere in the source (nobody's mouth to match), not a sync slip
                if abs(c.source.start - want) * self.fps > 1 or c.speed != 1.0 or c.source.speed_keys:
                    self.notes.append(f"{c.id}: lip sync repaired (offset {(c.source.start - want) * self.fps:+.1f} f)")
                    c.source.start, c.speed, c.source.speed_keys = round(want, 4), 1.0, []

    def _strip_end_card(self, d: EditDesign) -> EditDesign:
        """No text-on-black end card (the user dislikes it): trailing black shots are dropped, so the edit
        ends on footage. Black frames mid-edit (a hard stop before a drop) are untouched."""
        moments = list(d.moments)
        changed = False
        while moments:
            last = moments[-1]
            if not last.shots:
                break
            keep = list(last.shots)
            while keep and keep[-1].segment_id == "black":
                keep.pop()
            if len(keep) == len(last.shots) or (not keep and (len(moments) == 1 or last.soundbite_id)):
                break  # a quote over nothing but black keeps its moment (its words matter); rare
            changed = True
            if keep:
                moments[-1] = last.model_copy(update={"shots": keep})
                break
            moments.pop()
        if not changed:
            return d
        self.notes.append("ending: black end card removed; the edit ends on footage")
        return d.model_copy(update={"moments": moments})

    def _ending_ok(self, s: Segment, used: set[str]) -> bool:
        """A segment an ending hold may show: unused, readable, nobody talking, no text, not murky, and tagged by
        Gemini with a subject (something the eye lands on). Never a logo / slogan card: an end card by another
        name."""
        t = s.tags or {}
        return (s.usable and s.id not in used and s.id not in self.inp.talking and "dark" not in s.flags
                and not qc.murky(s) and t.get("source") == "gemini" and bool(t.get("subjects"))
                and qc.read_class(self.readability(s.id)) != "busy" and not self._hard(s) and not _texty(s))

    def _ending_pick(self, secs: float, used: set[str], in_edit: set[str],
                     names: list[str] | None = None) -> Segment | None:
        """The strongest unused shot that holds `secs` as the ending, never another window of a camera shot the
        edit already shows. The hold plays the tail of the camera shot ([hi - secs, hi], _replace_last), often
        well past the segment that was tagged, so every segment the window shows is judged: each must pass
        _ending_ok and the window scores as its weakest (the NFL edit closed on 5.9 s of a hype trailer judged by
        one 'quarterback throws' segment: the camera whips after the ball and the held crop ends on trees).
        Preference: a source already in the edit, the star (when a payoff), a steady picture (a fast pan loses
        its subject in a held crop), a shot Gemini sees as an outro, then payoff (impact x cinematic quality: the
        head-on jet, not a deck crew standing around). With `names` (a closing name label), a shot of those people
        comes first. Returns the segment that fills most of the window."""
        cams = {(self.seg_by_id[i].source, self.seg_by_id[i].shot_index) for i in used if i in self.seg_by_id}
        best, best_key, seen = None, None, set()
        for c in self.inp.segments:
            cam = (c.source, c.shot_index)
            if cam in cams or not self._ending_ok(c, used):
                continue
            lo, hi = self._shot_extent(c)
            if hi - lo + 1e-3 < secs or (cam, lo, hi) in seen:
                continue
            seen.add((cam, lo, hi))
            a, b = max(lo, hi - secs), hi

            def overlap(s: Segment, a=a, b=b) -> float:
                return min(b, s.end) - max(a, s.start)

            shown = [s for s in self.inp.segments if (s.source, s.shot_index) == cam and overlap(s) > ENDING_SEEN_S]
            if not shown or not all(self._ending_ok(s, used) for s in shown):
                continue
            payoff = round(min(_payoff(s) for s in shown), 1)
            star = (any(self._seg_shows(s, names) for s in shown) and not any(self._names_other(s, names) for s in shown)
                    if names else any(star_present(s, self.inp.stars) for s in shown) and payoff >= 0.3)
            steady = not any(_whips(s) for s in shown)
            outro = any("outro" in ((s.tags or {}).get("suitable_for") or []) for s in shown)
            instant = all(qc.read_class(self.readability(s.id)) == "instant" for s in shown)
            key = (c.source in in_edit, star, steady, outro, payoff, instant, min(s.quality for s in shown))
            if best_key is None or key > best_key:
                main = max(shown, key=overlap)
                best, best_key = (main if self._shot_extent(main) == (lo, hi) else c), key
        return best

    PIVOT_KEEP_EFFECTS = ("flash",)
    PIVOT_SFX_ORDER = ("impact", "subDrop", "boom")

    def _hero_ramp(self, d: EditDesign) -> EditDesign:
        """At most one speed ramp per edit, long enough to read: the hero shot's (the drop's first shot when it
        has one); any other ramp plays at normal speed. A ramp squeezed into one beat is over before the eye
        catches it (Palantir, Deterrence: ramp_in on a 1-beat drop shot), so the kept ramp gets at least
        RAMP_MIN_BEATS, taken from the shots after it. A design with no ramp keeps none: watched at 8 fps the
        Palantir references play their footage at normal speed (this used to force ramp_in onto the drop)."""
        ramps = [(mi, si) for mi, m in enumerate(d.moments) for si, s in enumerate(m.shots) if s.speed in RAMPS]
        drop = next((mi for mi, m in enumerate(d.moments) if "drop" in m.name.lower()), None)
        moments = [m.model_copy(update={"shots": [s.model_copy() for s in m.shots]}) for m in d.moments]
        if not ramps:
            return d
        keep = next((r for r in ramps if r == (drop, 0)), None) or next((r for r in ramps if r[0] == drop), ramps[0])
        for mi, si in ramps:
            if (mi, si) != keep:
                s = moments[mi].shots[si]
                self.notes.append(f"moment {moments[mi].name}: {s.segment_id} {s.speed} -> normal (one ramp per edit)")
                s.speed = "normal"
        m = moments[keep[0]]
        hero = m.shots[keep[1]]
        need, orig = self.RAMP_MIN_BEATS - hero.beats, hero.beats
        if m.length_unit != "soundbite" and 0 < hero.beats and need > 0:
            j = keep[1] + 1
            while need > 1e-6 and j < len(m.shots) and m.shots[j].beats > 0:
                give = min(need, m.shots[j].beats)
                hero.beats += give
                need -= give
                m.shots[j].beats -= give
                if m.shots[j].beats < 0.5:  # nothing readable left: the hero absorbs the rest
                    hero.beats += m.shots[j].beats
                    self.notes.append(f"moment {m.name}: {m.shots[j].segment_id} folded into the hero ramp")
                    m.shots.pop(j)
                else:
                    j += 1
            if hero.beats > orig:
                self.notes.append(f"moment {m.name}: hero ramp {hero.segment_id} held {hero.beats:g} beats")
        return d.model_copy(update={"moments": moments})

    def _one_talker_at_a_time(self, d: EditDesign) -> EditDesign:
        """Never two talking clips back to back (the user, 2026-11-29: "dont like two back to back intro talking
        clips even if some relevance"): a quote moment straight after a quote from another clip is dropped. A
        second speaker can come later, after other footage (the middle of the edit)."""
        out: list[Moment] = []
        for m in d.moments:
            prev = out[-1] if out else None
            a = self.inp.soundbites.get(prev.soundbite_id) if prev is not None and prev.soundbite_id else None
            b = self.inp.soundbites.get(m.soundbite_id) if m.soundbite_id else None
            if a is not None and b is not None and Path(a.path) != Path(b.path):
                self.notes.append(f"moment {m.name}: quote {b.id} straight after {a.id} (another clip) dropped: "
                                  "never two talking clips back to back")
                continue
            out.append(m)
        return d.model_copy(update={"moments": out}) if len(out) != len(d.moments) else d

    def _no_repeat_shots(self, d: EditDesign) -> EditDesign:
        """One camera shot appears once per edit. The designer can pick two pieces of one shot (Jensen: the
        atrium walk-in as the drop's hero AND as the ending, both jensen_cnbc_better-ceo shot 0; the user: "repeat
        intro clip for no reason"). The use that stays: the lip-synced one (its quote comes from that source),
        then the longest, then the first; every other use is swapped for an unused shot of the same source
        (another camera shot), or an instant-reading shot from another source in the edit. Nothing fits: kept,
        with a note."""
        uses: dict[tuple[str, int], list[tuple[int, int]]] = {}
        for mi, m in enumerate(d.moments):
            for si, s in enumerate(m.shots):
                g = self.seg_by_id.get(s.segment_id)
                if g is not None:
                    uses.setdefault((g.source, g.shot_index), []).append((mi, si))
        repeats = {k: v for k, v in uses.items() if len(v) > 1}
        if not repeats:
            return d
        moments = [m.model_copy(update={"shots": [s.model_copy() for s in m.shots]}) for m in d.moments]

        def synced(mi: int, si: int) -> bool:
            m = moments[mi]
            sb = self.inp.soundbites.get(m.soundbite_id) if m.soundbite_id else None
            g = self.seg_by_id[m.shots[si].segment_id]
            return sb is not None and m.soundbite_mode == "on_camera" and Path(sb.path).stem == Path(g.source).stem

        prev, self.design = self.design, d.model_copy(update={"moments": moments})
        try:
            for at in repeats.values():
                keep = max(at, key=lambda p: (synced(*p), moments[p[0]].shots[p[1]].beats, -p[0], -p[1]))
                for mi, si in at:
                    if (mi, si) == keep:
                        continue
                    m = moments[mi]
                    s = m.shots[si]
                    n = max(1, round(max(s.beats, 1.0) * self.beat_s * self.fps))
                    floor = self.HERO_MIN_IMPACT if s.speed in RAMPS else 0.0
                    alt, where = self._readable_swap(m.shots, si, n, min_impact=floor, repeat=True), "same source"
                    if alt is None:
                        alt, where = (self._readable_swap(m.shots, si, n, any_source=True, min_impact=floor,
                                                          repeat=True), "another source in the edit")
                    kept = moments[keep[0]].shots[keep[1]].segment_id
                    if alt is None:
                        self.notes.append(f"moment {m.name}: {s.segment_id} is the same camera shot as {kept}; kept: "
                                          "no unused shot can stand in")
                        continue
                    self.notes.append(f"moment {m.name}: {s.segment_id} is the same camera shot as {kept} "
                                      f"(moment {moments[keep[0]].name}); swapped for {alt} ({where}): one camera "
                                      "shot appears once")
                    m.shots[si] = s.model_copy(update={"segment_id": alt})
        finally:
            self.design = prev
        return d.model_copy(update={"moments": moments})

    def _hard_pivot(self, d: EditDesign) -> EditDesign:
        """Quote -> montage handoff: the references hard-cut on the drop with zero transition FX (sometimes one
        white flash). A glitch/whip plus a zoom punch, shake and two impacts stacked on that frame read as
        "bolted on" (the user: "dont love the transition from the intro clip to the real clip"). Keep a hard cut,
        at most a flash, and one hit sound."""
        moments = list(d.moments)
        changed = False
        for i in range(1, len(moments)):
            prev, m = moments[i - 1], moments[i]
            if not prev.soundbite_id or not m.shots:
                continue
            upd: dict = {}
            first = m.shots[0]
            if first.transition_in not in ("cut", "flash", "match"):
                upd["shots"] = [first.model_copy(update={"transition_in": "cut"}), *m.shots[1:]]
            fx = [e for e in m.effects if e.at != "start" or e.kind in self.PIVOT_KEEP_EFFECTS]
            if len(fx) != len(m.effects):
                upd["effects"] = fx
            start_sfx = [x for x in m.sfx if x.at == "start" and x.kind in self.PIVOT_SFX_ORDER]
            keep = min(start_sfx, key=lambda x: self.PIVOT_SFX_ORDER.index(x.kind)) if start_sfx else None
            sfx = [x for x in m.sfx if x.at != "start" or x is keep]
            if len(sfx) != len(m.sfx):
                upd["sfx"] = sfx
            if upd:
                moments[i] = m.model_copy(update=upd)
                changed = True
                self.notes.append(f"moment {m.name}: hard cut out of the quote (no {first.transition_in} / stacked "
                                  "hits on the drop, as the references do)")
        return d.model_copy(update={"moments": moments}) if changed else d

    def _music_at(self, frame: int) -> MusicPiece | None:
        for p in self.music_pieces:
            n = round((p.src_end - p.src_start) * self.fps)
            if p.at_frame <= frame < p.at_frame + n:
                return p
        return None

    def _hook_lead_in(self) -> None:
        """Quote -> drop as a musical lead-in instead of two videos butted together (user: "need a better
        transition from the start hook of someone talking to the edit"). Under the quote the bed sits behind a
        low-pass that slowly opens (LEAD_LP_HZ) and dips under the last half beat so the final word reads, while
        the song still carries across the cut (user rule intro-flows-into-edit: "carry the song, a sound or a
        motion across the cut"); the drop comes in unfiltered on the frame of the cut. introflow.flow_cut adds
        the reverse swell into the cut, a push in on the speaker's last beat and the first shot settling out of
        it. The picture stays a hard cut (the judge and the refs prefer it to transition FX)."""
        cut_frames = {c.from_frame for c in self.clips}
        for start, end, mode in self.quote_spans:
            if end >= self.frame or end not in cut_frames or self._music_at(end) is None:
                continue  # the edit ends on the quote, or no music drop follows it
            gap = int(np.clip(round(0.5 * self.beat_s * self.fps), LEAD_GAP_MIN_F, LEAD_GAP_MAX_F))
            bed = mode in ("build_under", "duck") and self._music_at(max(start, end - gap - 1)) is not None
            if bed and end - gap - start >= self.fps:
                self.automation.append(MusicAutomation(from_frame=start, to_frame=end - gap,
                                                       lowpass_from_hz=LEAD_LP_HZ[0], lowpass_to_hz=LEAD_LP_HZ[1]))
                self.automation.append(MusicAutomation(from_frame=end - gap, to_frame=end,
                                                       lowpass_from_hz=LEAD_LP_HZ[1], lowpass_to_hz=LEAD_LP_HZ[1],
                                                       gain_db=LEAD_DIP_DB))
                for dp in self.dialogue:  # the filter already clears the voice band: duck less, hear the build
                    if dp.at_frame == start and dp.duck_db < LEAD_DUCK_DB:
                        dp.duck_db = LEAD_DUCK_DB
            flow = flow_cut(self.clips, self.tracks, self.sfx, end, self.fps, self.beat_s)
            self.notes.append(f"lead-in at frame {end}: " + (f"bed low-passed under the quote, dipped for the last {gap} f"
                              if bed else "no bed under the quote") + "; " + "; ".join(flow))

    def _intro_bed(self) -> None:
        """Standing rule song-from-the-very-start: under a quote the music builds under, the song is there from the
        quote's first frame. A song that can only start partway in (its lead before the drop is shorter than the
        quote) gets its opening bars looped under the start (introflow.lead_fill); a quiet opening is lifted toward
        a bed level so it is heard under the duck from the first word (introflow.bed_lift)."""
        for start, end, mode in self.quote_spans:
            if mode != "build_under":
                continue
            covered = self._music_at(start) is not None
            i = next((k for k, p in enumerate(self.music_pieces) if start < p.at_frame < end), None)
            if not covered and i is not None:
                loops, main = lead_fill(self.music_pieces[i], start, self.beats, self.mref.analysis.tempo, self.fps)
                if loops:
                    self.music_pieces[i:i + 1] = [*loops, main]
                    self.notes.append(f"quote at frame {start}: the song's opening bars loop under the quote's first "
                                      f"{(main.at_frame - start) / self.fps:.2f}s, so it plays from the first word")
            lift = bed_lift(self.music_pieces, start, end, self.fps)
            if lift:
                self.automation.extend(lift)
                self.notes.append(f"quote at frame {start}: quiet song opening lifted up to "
                                  f"{max(x.gain_db for x in lift):.0f} dB, heard from the first word")

    def _reserve_ending(self) -> None:
        """A design that ends on a talking shot will get that shot swapped (see _no_silent_talking_end): keep
        the best replacement out of the montage's own swaps so the ending isn't left with the leftovers."""
        d = self.design
        last = next((m for m in reversed(d.moments) if m.shots), None)
        if last is None or last.shots[-1].segment_id not in self.inp.talking:
            return
        ids = {s_.segment_id for mo in d.moments for s_ in mo.shots}
        srcs = {self.seg_by_id[i].source for i in ids if i in self.seg_by_id}
        pick = self._ending_pick(ENDING_RESERVE_S, ids, srcs)
        if pick is not None:
            self.reserved.add(pick.id)

    def _no_silent_talking_end(self) -> None:
        """The final shot must not be someone talking with no voice (critic: "closing on muted Karp clips
        drains all energy at the end"; a moving mouth under music also reads as broken lip sync). Swap it for
        the strongest unused, readable, non-talking shot, preferring sources already in the edit."""
        if not self.clips:
            return
        last = self.clips[-1]
        sid = last.source.segment_id
        if sid not in self.inp.talking or last.id in self.locked or last.duration_frames <= TALKING_END_MAX_FRAMES:
            return  # a quick reaction beat (the sword grin) is fine; a held talking head is not
        n = last.duration_frames
        best = self._ending_pick(n / self.fps, {c.source.segment_id for c in self.clips} - self.reserved,
                                 {c.source.path for c in self.clips})
        if best is None:
            self.notes.append(f"ending: {sid} is a silent talking shot but nothing readable can replace it")
            return
        self._replace_last(best, n)
        self.notes.append(f"ending: silent talking shot {sid} -> {best.id} (ends on footage that reads)")

    def _replace_last(self, best: Segment, n: int) -> Clip:
        """Swap the last shot for `best`, `n` frames long (longer = the edit grows and the music runs on), taken
        from the end of its camera shot: a fly-by or a reveal has arrived by then."""
        last = self.clips.pop()
        sid = last.source.segment_id
        self.tracks = [t for t in self.tracks if t.target != last.id]
        self.used[sid] = max(0, self.used.get(sid, 1) - 1)
        old_end = self.frame
        self.frame = last.from_frame
        lo, hi = self._shot_extent(best)
        clip = self._add_clip(best, n, ShotChoice(segment_id=best.id, move="push_in"), start=max(lo, hi - n / self.fps),
                              role=last.role, section=last.section)
        clip.transition_in, clip.pre_roll = last.transition_in, last.pre_roll
        self.frame = last.from_frame + n
        self._grow_end(old_end)
        return clip

    def _grow_end(self, old_end: int) -> None:
        """The timeline now ends at self.frame instead of old_end: the music and text ending there run on."""
        extra = self.frame - old_end
        if extra <= 0:
            return
        for t in self.texts:
            if t.from_frame + t.duration_frames == old_end and t.preset not in ("impact", "drop"):  # stamps cut out
                t.duration_frames += extra
        if self.music_on and self.music_pieces:
            self._advance_music(extra)

    def _extend_last(self, extra: int, *, locked_ok: bool = False, read_through: bool = True) -> str:
        """Hold the last shot `extra` frames longer, footage permitting: its in-point moves back inside its own
        camera shot when the hold runs past the shot's end (an apex-aligned in-point can sit near it), then it
        reads on through its source's next cut when that is the same event (`read_through`), else it slows to
        >= 0.7x. Returns '' when done, else why not."""
        last = self.clips[-1]
        seg = self.seg_by_id.get(last.source.segment_id)
        if (last.id in self.locked and not locked_ok) or last.source.speed_keys or seg is None:
            return "the last shot cannot be extended"
        n = last.duration_frames + extra
        _, need = _source_seconds(last.speed, [], n, self.fps)
        lo, hi = (self._source_extent if last.id in self.locked else self._shot_extent)(seg)
        if last.source.start + need > hi + 1e-3 and last.id not in self.locked:  # lip sync pins a quote's in-point
            start = max(lo, hi - need)
            if start < last.source.start - 1e-3:
                last.source.start = round(start, 4)
                self.notes.append(f"ending: {seg.id} starts earlier in its shot to hold")
        if last.source.start + need > hi + 1e-3 and read_through:  # read on through the source's next cut
            nxt = [x for x in self.inp.segments if x.source == seg.source and x.shot_index == seg.shot_index + 1]
            if nxt and min(x.start for x in nxt) - hi < 0.15:
                hi = self._unblocked(seg, lo, max(x.end for x in nxt))[1]
                if last.source.start + need <= hi + 1e-3:
                    self.notes.append("ending: last shot reads on through its source's next cut")
        avail = hi - last.source.start
        if need > avail + 1e-3:
            slow = avail / (n / self.fps)  # stretch the final shot into slow motion instead
            if (slow >= 0.7 * min(1.0, last.speed) and last.source.segment_id not in self.inp.talking
                    and last.id not in self.locked):
                last.speed = round(min(last.speed, slow), 4)
                need = avail
                self.notes.append(f"ending: last shot slowed to {last.speed:.2f}x")
            else:
                return "the last shot has no more footage"
        old_end = self.frame
        last.duration_frames = n
        last.source.duration = round(need, 4)
        self.frame += extra
        self._grow_end(old_end)
        return ""

    def _weak_end(self, c: Clip, *, labels: bool = True) -> bool:
        """A final shot that can't carry the ending: murky, dark, busy, low impact, or someone talking; or a hold
        that shows talking, murk or text anywhere (it may play past the segment the design named: the AI edit's
        closing hold ran into the source's own subtitles), or a closing name label that misnames it."""
        seg = self.seg_by_id.get(c.source.segment_id or "")
        if seg is None or c.id in self.locked:
            return False  # black, or a closing quote: the design meant it
        t = seg.tags or {}
        if (seg.id in self.inp.talking or qc.murky(seg) or "dark" in seg.flags
                or qc.read_class(self.readability(seg.id)) == "busy"):
            return True
        a, b = c.source.start, c.source.start + c.source.duration
        shown = [s for s in self.inp.segments if (s.source, s.shot_index) == (seg.source, seg.shot_index)
                 and min(b, s.end) - max(a, s.start) > ENDING_SEEN_S] or [seg]
        if any(s.id in self.inp.talking or qc.murky(s) or "dark" in s.flags or self._lettered(s) for s in shown):
            return True
        if labels and self._misnamed(c):  # the closing title names people the shot doesn't show
            return True
        # the star on screen carries an ending that a middling impact score undersells: the director's "hold on
        # the Ford Field celebration" (Caleb, impact 0.5) was swapped for subjectless trailer b-roll
        return (not any(star_present(s, self.inp.stars) for s in shown)
                and float(t.get("visual_impact", 0.5)) < OUTRO_MIN_IMPACT)

    def _lettered(self, s: Segment) -> bool:
        """Words on the picture (a text overlay, burned captions, a frame of text), not a channel bug in the
        corner; a card the user picked may be the punchline."""
        return not qc.curated_still(s) and ("text" in s.flags or s.text_ratio > 0.3
                                            or qc.burned_caption(s, s.source in self.banners))

    def _sung_between(self, t0: float, t1: float) -> bool:
        return any(a < t1 and b > t0 for a, b, _ in self.mref.vocals)

    def _outro(self) -> None:
        """A clear ending instead of the music stopping on the last frame of a montage shot (user: "ending a
        little abrupt, no solid ending clip, make clear it's ending"). The final shot is a payoff (a weak one is
        swapped for the strongest unused shot), held to the next downbeat unless a new sung line starts first;
        a last hit lands there (boom + soft flash), then the shot rings out for OUTRO_RING_BEATS with a slow
        push while the picture fades to black and the music fades under it."""
        if not self.clips:
            return
        last = self.clips[-1]
        cur = self.frame
        ring, hit, inside = 0, cur, False
        if self.music_on and self.music_pieces:
            ring = int(np.clip(round(OUTRO_RING_BEATS * self.beat_s * self.fps), *OUTRO_RING_F))
            bar_s = self.bars[1] - self.bars[0] if len(self.bars) > 1 else 4 * self.beat_s
            i = bisect.bisect_left(self.bars, self.mpos - 0.02)
            # the hit on the next downbeat, else right away; the music under the ring must hold no new sung line
            # (a lyric starting under the fade sounds chopped) and the song must still be playing
            nxt = self.bars[i] if i < len(self.bars) and last.id not in self.locked else None  # a closing line
            cands = [t for t in (nxt, self.mpos) if t is not None and t - self.mpos <= bar_s * 1.01]  # rings now
            fits = [t for t in cands if t + ring / self.fps <= self.mref.analysis.duration]
            hit_t = next((t for t in fits if not self._sung_between(self.mpos + 0.1, t + ring / self.fps - 0.05)),
                         None)
            line = vocals.inside(self.mref.vocals, self.mpos, lead=0.0, tail=0.15)
            if hit_t is None and line is not None and line[1] - self.mpos <= bar_s * 1.01:
                # mid-line: finish the line, hit on the beat after it (the downbeat when it is that beat), and
                # let the next line's start sink under the closing low-pass below
                k = bisect.bisect_left(self.beats, line[1] - 0.05)
                b = bisect.bisect_left(self.bars, line[1] - 0.05)
                t = self.beats[k] if k < len(self.beats) else line[1]
                if b < len(self.bars) and self.bars[b] - t < 0.5 * self.beat_s:
                    t = self.bars[b]
                if t + ring / self.fps <= self.mref.analysis.duration:
                    hit_t = t
                    self.notes.append(f"outro: finishes the lyric \"{line[2][:30]}\" before the last hit")
            if hit_t is None and fits and line is not None:
                hit_t = fits[-1]  # already mid-line, sung either way: ring out now, under the low-pass
            if hit_t is None:
                inside = True  # ring out inside the shot already there
            else:
                hit = cur + max(0, round((hit_t - self.mpos) * self.fps))
        elif last.id in self.locked:  # a closing quote with the music out: it would end in dead air
            ring = int(np.clip(round(OUTRO_RING_BEATS * self.beat_s * self.fps), *OUTRO_RING_F))
        ext = 0 if inside else hit + ring - cur
        if ext > 0 and last.id in self.locked and hit == cur:  # locked = a lip-synced speaker on camera
            # A closing quote rings out right after its line, but holding the speaker shows his mouth moving
            # under the music or in silence (Karp says "I mean, go online" after "Look who hates us"; with the
            # music out the edit ended in dead air 8 frames after the word). The last hit cuts to the strongest
            # unused payoff shot and that rings out instead.
            used = {c.source.segment_id for c in self.clips} - self.reserved
            best = self._ending_pick(ext / self.fps, used, {c.source.path for c in self.clips})
            if best is None and not self.music_on:
                ring = ext = 0
            elif best is not None:  # no _grow_end: the quote's captions end with the line
                lo, hi = self._shot_extent(best)
                last = self._add_clip(best, ext, ShotChoice(segment_id=best.id, move="push_in"),
                                      start=max(lo, hi - ext / self.fps), role="outro", section=last.section)
                self.frame += ext
                if self.music_on:
                    self._advance_music(ext)
                self.notes.append(f"outro: closing line -> last hit on {best.id} (the speaker isn't held)")
                if not any(i.kind == "flash" and abs(i.frame - cur) <= 2 for i in self.impacts):
                    self.impacts.append(Impact(frame=cur, kind="flash", intensity=OUTRO_FLASH, duration_frames=4))
                ext = 0
        weak = self._weak_end(last)
        if weak:
            used = {c.source.segment_id for c in self.clips} - self.reserved
            names = self._misnamed(last)
            best = self._ending_pick((last.duration_frames + ext) / self.fps, used, {c.source.path for c in self.clips},
                                     names or None)
            cur_seg = self.seg_by_id[last.source.segment_id]
            if names and not self._weak_end(last, labels=False) and (best is None or not self._seg_shows(best, names)):
                # only the label is wrong and no shot of them can hold the end: the shot stays, the label moves
                best, weak = None, False
            elif best is not None and not names and cur_seg.id not in self.inp.talking \
                    and _payoff(best) < _payoff(cur_seg):
                self.notes.append(f"outro: final shot {cur_seg.id} is weak but nothing unused is as striking; kept")
                best, weak = None, False
            if best is not None:
                sid = last.source.segment_id
                last = self._replace_last(best, last.duration_frames + ext)
                self.notes.append(f"outro: weak final shot {sid} -> {best.id}")
                ext, weak = 0, False
        if ext > 0:
            # never read on through a source cut here: a different picture would arrive under the last hit
            why = "the final shot is weak" if weak else self._extend_last(ext, locked_ok=True, read_through=False)
            if why:  # the shot can't (or shouldn't) hold: a final payoff shot carries the ring-out instead
                used = {c.source.segment_id for c in self.clips} - self.reserved
                best = self._ending_pick(ext / self.fps, used, {c.source.path for c in self.clips}) \
                    if ext >= max(12, round(self.beat_s * self.fps)) else None
                if best is None:
                    why += "; nothing unused can hold the ring-out"
                else:
                    why = ""
                    old_end = self.frame
                    lo, hi = self._shot_extent(best)
                    last = self._add_clip(best, ext, ShotChoice(segment_id=best.id, move="push_in"),
                                          start=max(lo, hi - ext / self.fps), role="outro", section=last.section)
                    self.frame += ext
                    self._grow_end(old_end)
                    self.notes.append(f"outro: {best.id} added to hold the ending")
            if why:
                inside = True
                self.notes.append(f"outro: not extended ({why}); fading inside the last shot")
        if inside:  # no room to grow: the last hit and the ring-out happen inside the existing ending
            hit = cur - min(ring, cur // 3)
        end = self.frame
        if last.zoom_from == last.zoom_to and not any(t.target == last.id and t.prop == "scale" for t in self.tracks):
            last.zoom_to = round(last.zoom_from * OUTRO_PUSH, 4)
        if hit < end and ring:
            if not any(x.kind in ("boom", "impact", "subDrop") and abs(x.at_frame - hit) <= 2 for x in self.sfx):
                # sized to the ring-out: a full 5 s boom tail would be cut off by the last frame
                self.sfx.append(SfxCue(kind="boom", at_frame=hit, gain_db=-3.0, duration_frames=end - hit))
            if hit > last.from_frame and not any(i.kind == "flash" and abs(i.frame - hit) <= 2 for i in self.impacts):
                self.impacts.append(Impact(frame=hit, kind="flash", intensity=OUTRO_FLASH, duration_frames=4))
        fade = max(12, min(OUTRO_FADE_F, end - hit if hit < end else OUTRO_FADE_F, last.duration_frames))
        self.tracks.append(Track(prop="brightness", keyframes=[
            Keyframe(frame=max(0, end - fade), value=1, easing="hold"), Keyframe(frame=end, value=0, easing="easeIn")]))
        if self.music_pieces and self.music_on:
            p = self.music_pieces[-1]
            p.fade_out_frames = max(p.fade_out_frames, end - hit if hit < end else 12)
            t_hit = p.src_start + (hit - p.at_frame) / self.fps
            if hit < end and self._sung_between(t_hit, t_hit + (end - hit) / self.fps):
                # singing under the ring-out: it closes behind a low-pass, a wind-down rather than a chopped word
                self.automation.append(MusicAutomation(from_frame=hit, to_frame=end, lowpass_from_hz=OUTRO_LP_HZ[0],
                                                       lowpass_to_hz=OUTRO_LP_HZ[1]))
                self.notes.append("outro: vocals under the ring-out close behind a low-pass")
        self.notes.append(f"outro: final hit at frame {hit}, rings out {end - hit} f to a fade at {end}")

    def _finish_on_phrase(self) -> None:
        """An edit that ends mid lyric sounds chopped: extend the last shot to the beat after the line ends
        when that is at most ENDING_MAX_BARS away (footage permitting: a held final shot, as the references end);
        otherwise trim back before the line."""
        if not self.music_on or not self.mref.vocals or not self.clips:
            return
        line = vocals.inside(self.mref.vocals, self.mpos, lead=0.0, tail=0.15)
        if line is None:
            return
        k = bisect.bisect_left(self.beats, line[1] - 0.02)
        end_t = self.beats[k] if k < len(self.beats) else line[1]
        extra = math.ceil((end_t - self.mpos) * self.fps)
        bar_s = self.bars[1] - self.bars[0] if len(self.bars) > 1 else 4 * self.beat_s
        why = ""
        if extra <= 0 or extra > ENDING_MAX_BARS * bar_s * self.fps * 1.01:
            why = f"the line ends more than {ENDING_MAX_BARS} bars later"
        else:
            why = self._extend_last(extra)
        if why:
            # fall back to ending on the beat before the line starts (dropping or shortening the last shots)
            k0 = bisect.bisect_right(self.beats, line[0] + 0.02) - 1
            cut_t = self.beats[k0] if k0 >= 0 else line[0]
            trim = math.ceil((self.mpos - cut_t) * self.fps)
            new_end = self.frame - trim
            straddle = next((c for c in self.clips if c.from_frame < new_end < c.from_frame + c.duration_frames), None)
            if straddle is not None and new_end - straddle.from_frame < 6:
                new_end = straddle.from_frame  # don't leave a flash frame: end on the previous cut
                straddle = None
            cut_clips = [c for c in self.clips if c.from_frame + c.duration_frames > new_end]
            ok = (0 < self.frame - new_end <= bar_s * self.fps * 1.01 and new_end >= self.fps * 2
                  and not any(c.id in self.locked for c in cut_clips))
            if ok:
                trimmed = self.frame - new_end
                self.clips = [c for c in self.clips if c.from_frame < new_end]
                if straddle is not None:
                    straddle.duration_frames = new_end - straddle.from_frame
                    if not straddle.source.speed_keys:  # a ramp keeps its longer source span; prep cuts frames
                        straddle.source.duration = round(
                            _source_seconds(straddle.speed, [], straddle.duration_frames, self.fps)[1], 4)
                self.clips[-1].post_roll = 0
                kept = {c.id for c in self.clips}
                self.tracks = [t for t in self.tracks if t.target in kept]
                for t in self.texts:
                    if t.from_frame + t.duration_frames > new_end:
                        t.duration_frames = max(1, new_end - t.from_frame)
                self.texts = [t for t in self.texts if t.from_frame < new_end]
                self.impacts = [i for i in self.impacts if i.frame < new_end]
                self.sfx = [x for x in self.sfx if x.at_frame < new_end]
                self.beat_frames = [f for f in self.beat_frames if f < new_end]
                self.mpos -= trimmed / self.fps
                self.music_pieces[-1].src_end = round(self.mpos, 4)
                self.frame = new_end
                self.notes.append(f"ending trimmed {trimmed} f to stop before the lyric \"{line[2][:30]}\" ({why})")
                return
            self.notes.append(f"ending cuts the lyric \"{line[2][:30]}\" mid-line ({why})")
            return
        self.notes.append(f"ending extended {extra} f to finish the lyric \"{line[2][:30]}\"")

    def _star_slot(self, m: Moment) -> bool:
        """Hook, hero, drop and payoff moments of a person-led edit must show the star."""
        return bool(self.inp.stars) and any(w in m.name.lower() for w in STAR_SLOTS)

    def _star_swap(self, seg: Segment, n: int, used_here: set[str]) -> Segment | None:
        """An unused, readable star shot long enough for `n` frames from the same source (same game, nearest in
        time) or the same event; never from another game or event (NFL: a Thanksgiving locker-room beat was
        swapped for a 2019 drive, breaking "only Thanksgiving from the drop on"), and never one with a burned
        caption (chess: "World Champion Gukesh D arrives for Game 3" came back under a drop word)."""
        need = n / self.fps * 0.5  # slow-mo / speed changes stretch a shot; half the slot is the floor
        ev = event_key(seg.source)
        cands = [s for s in self.inp.segments
                 if s.usable and s.id not in used_here and not self.used.get(s.id) and s.duration >= need
                 and event_key(s.source) == ev and star_present(s, self.inp.stars) and not self._hard(s)
                 and not qc.burned_caption(s, s.source in self.banners)]
        if not cands:
            return None
        return min(cands, key=lambda s: (s.source != seg.source, abs(s.start - seg.start) if s.source == seg.source
                                         else 0.0, -((s.tags or {}).get("visual_impact", 0.5) * s.quality)))

    LABEL_SHIFT_S = 3.0  # a name label moves at most this far (outside its own moment) to land on its person
    LABEL_PRESETS = ("impact", "drop", "title", "subtitle")

    LABEL_JOINS = ("vs", "v", "x", "and", "versus")  # "GUKESH VS SINDAROV": one label naming two people

    def _label_names(self, text: str) -> list[str]:
        """The people a text overlay names when it is a name label ("ALEX KARP", "ALEX KARP · CEO", "GUKESH",
        "GUKESH VS SINDAROV"): stars or full names Gemini gave in two or more shots, whose words are most of the
        text ("KARP'S WAR" is a line about him, not a label). A pairing splits at its join word and each side
        names one person, by full name or by one of its words alone. Empty when it is not a label."""
        toks = re.findall(r"[a-z0-9à-ÿ]+", text.lower())
        if self._names is None:
            self._names = person_names(self.inp.stars, self.inp.segments)
        parts, cur = [], []
        for w in toks:
            if w in self.LABEL_JOINS and cur:
                parts.append(cur)
                cur = []
            elif w not in self.LABEL_JOINS:
                cur.append(w)
        parts += [cur] if cur else []
        found, covered = [], 0
        for part in parts:
            for name in self._names:
                nt = [w for w in re.findall(r"[a-z0-9à-ÿ]+", name.lower()) if len(w) >= 3]
                if not nt:
                    continue
                full = all(w in part for w in nt)
                short = len(part) <= 2 and any(len(w) >= 4 and w in part for w in nt)  # "GUKESH", "KARP"
                if full or short:
                    found.append(name)
                    covered += sum(w in nt for w in part)
                    break
        words = sum(len(p) for p in parts)
        return found if found and covered > words / 2 else []

    def _labels_on_their_person(self) -> None:
        """A name label sits over a shot of that person. A readability merge or a swap can leave it over someone
        or something else (Palantir: the Karp shot under "ALEX KARP" was too busy for its 25 frames, so the
        explosion after it took the slot and the label). A label whose first shot, or half its span, shows the
        person stays; otherwise it moves to the nearest shot of them in its own moment, or within LABEL_SHIFT_S,
        where no other stamp is up. Failing that it is dropped."""
        big = self.LABEL_PRESETS
        for t in list(self.texts):
            if t.preset not in big or not (names := self._label_names(t.text)):
                continue
            name = " / ".join(names)

            def shows(c: Clip, names: list[str] = names) -> bool:
                return self._shows_names(c, names)

            f0, f1 = t.from_frame, t.from_frame + t.duration_frames
            under = sorted((c for c in self.clips if c.from_frame < f1 and c.from_frame + c.duration_frames > f0),
                           key=lambda c: c.from_frame)
            seen = sum(min(f1, c.from_frame + c.duration_frames) - max(f0, c.from_frame) for c in under if shows(c))
            if (under and shows(under[0])) or seen >= 0.5 * t.duration_frames:
                continue
            role = under[0].role if under else None
            # stamps it may not land on: not one the design already had up with it (a moment-long title)
            others = [o for o in self.texts if o is not t and o.preset in big
                      and not (o.from_frame < f1 and o.from_frame + o.duration_frames > f0)]

            def free(c: Clip, n: int, others: list[TextOverlay] = others) -> bool:
                return not any(o.from_frame < c.from_frame + n and o.from_frame + o.duration_frames > c.from_frame
                               for o in others)

            near = [c for c in self.clips if shows(c) and free(c, min(c.duration_frames, t.duration_frames))
                    and (c.role == role or abs(c.from_frame - f0) <= self.LABEL_SHIFT_S * self.fps)]
            i = self.texts.index(t)
            if not near:
                del self.texts[i]
                self.notes.append(f'text "{t.text}" dropped: no shot of {name} under it or near it')
                continue
            c = min(near, key=lambda c: (c.role != role, abs(c.from_frame - f0)))
            self.texts[i] = t.model_copy(update={"from_frame": c.from_frame,
                                                 "duration_frames": max(6, min(c.duration_frames, t.duration_frames))})
            self.notes.append(f'text "{t.text}" moved to {c.id} ({c.source.segment_id}): the shot under it '
                              f"doesn't show {name}")

    def _shows_names(self, c: Clip, names: list[str]) -> bool:
        """The clip shows the person a name label names (one of a pairing's people, and nobody else named: a
        "GUKESH VS SINDAROV" over Gukesh beside Abdusattorov misnames Abdusattorov)."""
        g = self.seg_by_id.get(c.source.segment_id)
        return g is not None and self._seg_shows(g, names)

    def _seg_shows(self, g: Segment, names: list[str]) -> bool:
        return star_present(g, names) and (len(names) == 1 or not self._names_other(g, names))

    def _misnamed(self, c: Clip) -> list[str]:
        """The names of a name label on clip `c` (starting on it, or half of it over it) that doesn't show them
        (empty when none)."""
        f0, f1 = c.from_frame, c.from_frame + c.duration_frames
        for t in self.texts:
            over = min(f1, t.from_frame + t.duration_frames) - max(f0, t.from_frame)
            if t.preset in self.LABEL_PRESETS and (f0 <= t.from_frame < f1 or over >= 0.5 * t.duration_frames):
                names = self._label_names(t.text)
                if names and not self._shows_names(c, names):
                    return names
        return []

    def _names_other(self, g: Segment, names: list[str]) -> bool:
        """Gemini names someone in this shot who is none of `names` (a full name sharing no word with them)."""
        own = {w for n in names for w in re.findall(r"[a-z0-9à-ÿ]+", n.lower()) if len(w) >= 3}
        return any(NAME.match(str(x)) and not own & set(re.findall(r"[a-z0-9à-ÿ]+", str(x).lower()))
                   for x in (g.tags or {}).get("subjects") or [])

    def _face_shot(self, seg: Segment | None) -> bool:
        return seg is not None and ((seg.tags or {}).get("shot_type") in ("close", "extreme_close")
                                    or seg.id in self.inp.talking)

    def _text_off_faces(self) -> None:
        """Over a close-up or a talking shot: an impact stamp sits on the eye line, one line across the face
        like the references' stamps and eye bars (mercurytm's "I AM", Jensen's "again"), clear of the mouth
        and the forehead; kinetic lyric lines move below the mouth (critic, NBA + NFL: "giant text hides
        Wemby's mouth", "text across Caleb's forehead"). The captions step aside for either."""
        for t in list(self.texts):
            if t.preset not in ("impact", "kinetic") or t.position == "lower":
                continue
            f0, f1 = t.from_frame, t.from_frame + t.duration_frames
            under = [c for c in self.clips if c.from_frame < f1 and c.from_frame + c.duration_frames > f0]
            faces = [c for c in under if self._face_shot(self.seg_by_id.get(c.source.segment_id))]
            if not faces:
                continue
            eye = self._eye_line(faces[0]) if t.preset == "impact" else None
            if eye is not None:
                self.texts[self.texts.index(t)] = t.model_copy(update={"y": eye})
                self.notes.append(f"text \"{t.text[:24]}\" stamped on the eye line ({eye:.2f})")
            else:
                self.texts[self.texts.index(t)] = t.model_copy(update={"position": "lower"})
                self.notes.append(f"text \"{t.text[:24]}\" moved below the face (was {t.position})")
            self._caption_gap(f0, f1)

    # Share of Gemini's subject box (a person's box, head down) that the head takes, by shot type
    FACE_SHARE = {"extreme_close": 0.9, "close": 0.6, "medium": 0.34, "wide": 0.22}
    TEXT_HALF = {"subtitle": 0.025, "kinetic": 0.06, "title": 0.07}  # half a text block's height (fraction of H)
    TEXT_Y_RANGE = (0.12, 0.8)  # text.ts textBox clamps y to this
    LABEL_MAX_S = 3.0  # a context label over a talking face reads in under 3 s (AI reviewer: 9 s on the forehead)

    def _face_band(self, clip: Clip) -> tuple[float, float] | None:
        """Where the head of a filled person shot sits on screen (top, bottom as fractions of the height), from
        Gemini's subject box through the tracked crop; None when there is no box or no person to keep clear."""
        seg = self.seg_by_id.get(clip.source.segment_id or "")
        if seg is None or clip.source.layout != "fill":
            return None
        tags = seg.tags or {}
        box, st = tags.get("subject_box"), tags.get("shot_type")
        if not (box and len(box) == 4 and box[3] > box[1]) or st == "graphic" \
                or (st not in self.FACE_SHARE and seg.id not in self.inp.talking):
            return None
        top, bot = box[1], box[1] + self.FACE_SHARE.get(st, 0.34) * (box[3] - box[1])
        if clip.source.track:
            _, _, cy, zoom = clip.source.track[0][:4]
            top, bot = 0.5 + (top - cy) * zoom, 0.5 + (bot - cy) * zoom
        return max(0.0, top), min(1.0, bot)

    def _text_clear_of_faces(self) -> None:
        """Labels, lyric lines and titles keep off the head of the person under them: the AI reviewer flagged
        "STARBASE, TEXAS" on Musk's forehead for 9 s, THE JOY OF FINDING OUT across Feynman's chin and MASTERY
        over Honnold's subtitles (2026-11-29). A text whose block overlaps the head moves just above it or just
        below it (whichever is nearer and fits on screen); a context label over a talking face is cut to
        LABEL_MAX_S. Impact stamps keep the eye line (a deliberate device); captions keep their place."""
        lo, hi = self.TEXT_Y_RANGE
        for t in list(self.texts):
            if t.preset not in self.TEXT_HALF:
                continue
            f0, f1 = t.from_frame, t.from_frame + t.duration_frames
            under = [c for c in self.clips if c.from_frame < f1 and c.from_frame + c.duration_frames > f0]
            bands = [b for c in under if (b := self._face_band(c)) is not None]
            new = t
            if t.preset == "subtitle" and any(c.source.segment_id in self.inp.talking for c in under) \
                    and t.duration_frames > (cap := round(self.LABEL_MAX_S * self.fps)):
                new = new.model_copy(update={"duration_frames": cap})
                self.notes.append(f"text \"{t.text[:24]}\" over a talking face cut to {self.LABEL_MAX_S:.0f}s")
            h = self.TEXT_HALF[t.preset]
            y = t.y or {"upper": 0.24, "lower": 0.74 if t.preset == "subtitle" else 0.69}.get(t.position, 0.5)
            if bands:
                top, bot = min(b[0] for b in bands), max(b[1] for b in bands)
                if y + h > top and y - h < bot:
                    above, below = top - h - 0.02, bot + h + 0.02
                    fits = [v for v in (above, below) if lo <= v <= hi]
                    ny = min(fits, key=lambda v: abs(v - y)) if fits else (lo if top - lo > hi - bot else hi)
                    new = new.model_copy(update={"y": round(ny, 3)})
                    self.notes.append(f"text \"{t.text[:24]}\" moved off the face to y {ny:.2f} (head {top:.2f}-"
                                      f"{bot:.2f}{'' if fits else ', no clear band: nearest edge'})")
            caps = self._caption_bands(f0, f1)
            fy = new.y or y
            if caps and any(fy + h > a and fy - h < b for a, b in caps):
                # A spoken-line caption owns its band: the title / label goes where it clears the captions, as
                # far off any face as it can get (avatar-fire-and-ash 2026-11-30: a title moved off the face
                # landed on the lower caption, "AVATAR: FIRE AND ASH" through "Your goddess has no dominion").
                ny = self._clear_spot(y, h, caps, bands)
                if ny is not None:
                    new = new.model_copy(update={"y": round(ny, 3)})
                    self.notes.append(f"text \"{t.text[:24]}\" moved clear of the captions to y {ny:.2f}")
            if new is not t:
                self.texts[self.texts.index(t)] = new

    CAPTION_HALF = 0.045  # half a caption line's height incl. its emphasis lift (54 px Montserrat at 1920 H)

    def _caption_bands(self, f0: int, f1: int) -> list[tuple[float, float]]:
        """Screen bands (top, bottom fractions of H) of the captions on screen during [f0, f1); text.ts places
        a caption at its y, else 0.24 / 0.69 / 0.5 for upper / lower / center."""
        out = []
        for c in self.texts:
            if c.preset != "caption" or c.from_frame >= f1 or c.from_frame + c.duration_frames <= f0:
                continue
            cy = c.y or {"upper": 0.24, "lower": 0.69}.get(c.position or "lower", 0.5)
            out.append((cy - self.CAPTION_HALF, cy + self.CAPTION_HALF))
        return out

    def _clear_spot(self, y: float, h: float, caps: list[tuple[float, float]],
                    faces: list[tuple[float, float]]) -> float | None:
        """A text centre in TEXT_Y_RANGE whose block (y +- h) misses every caption band, with the least overlap
        with the faces and then nearest `y`; None when no spot clears the captions."""
        lo, hi = self.TEXT_Y_RANGE
        pad = 0.02
        cand = {y, lo, hi, *(a - h - pad for a, _ in caps), *(b + h + pad for _, b in caps),
                *(a - h - pad for a, _ in faces), *(b + h + pad for _, b in faces)}

        def overlap(v: float, bands) -> float:
            return sum(max(0.0, min(v + h, b) - max(v - h, a)) for a, b in bands)

        ok = [v for v in cand if lo <= v <= hi and overlap(v, caps) == 0.0]
        return min(ok, key=lambda v: (round(overlap(v, faces), 3), abs(v - y))) if ok else None

    EYE_RANGE = (0.3, 0.5)  # below the platform's top bar, above the mouth

    def _eye_line(self, clip) -> float | None:
        """Where the eyes of a filled face shot sit on screen (fraction of the height), from Gemini's subject
        box (a fill crop keeps the source's height; a tracked crop zooms about its centre)."""
        seg = self.seg_by_id.get(clip.source.segment_id or "")
        if seg is None or clip.source.layout != "fill":
            return None
        tags = seg.tags or {}
        box = tags.get("subject_box")
        if box and len(box) == 4 and box[3] > box[1]:
            eye = box[1] + (0.38 if tags.get("shot_type") in ("close", "extreme_close") else 0.16) * (box[3] - box[1])
        else:
            eye = 0.38  # talking heads are framed with the eyes near the upper third
        if clip.source.track:
            _, _, cy, zoom = clip.source.track[0][:4]
            eye = 0.5 + (eye - cy) * zoom
        lo, hi = self.EYE_RANGE
        return round(min(hi, max(lo, eye)), 3)

    def _full_bleed_ending(self) -> None:
        """The last picture fills the frame: a shrunken fit-blur payoff reads as an afterthought (critic: "a
        shrunken letterboxed fit_blur finale"). Graphics and curated stills keep their fit."""
        last = self.clips[-1]
        seg = self.seg_by_id.get(last.source.segment_id or "")
        if last.source.layout != "fitBlur" or seg is None or qc.curated_still(seg) \
                or (seg.tags or {}).get("shot_type") == "graphic":
            return
        last.source.layout = "fill"
        self.notes.append(f"{seg.id}: last shot fills the frame (fit_blur ending -> fill)")

    def compile(self) -> EditPlan:
        d = self.design = self._hero_ramp(self._hard_pivot(self._no_repeat_shots(self._one_talker_at_a_time(
            self._strip_end_card(self.design)))))
        self._reserve_ending()
        for i, m in enumerate(d.moments):
            self.compile_moment(m, i)
        self._finish_on_phrase()
        self._no_silent_talking_end()
        self._outro()
        self._enforce_lipsync()
        self._intro_bed()
        self._hook_lead_in()
        self._cap_flashes()
        self._two_world_grade()
        if self.frame > MAX_DURATION_S * self.fps:
            self.notes.append(f"design runs {self.frame / self.fps:.1f}s (> {MAX_DURATION_S:.0f}s cap)")
        if self.music_pieces:  # the outro set the ring-out fade; never shorter than 2 frames (no click)
            last = self.music_pieces[-1]
            last.fade_out_frames = max(last.fade_out_frames, 2)
        # the last clip must not have post-roll beyond the timeline (harmless), first clip no transition
        if self.clips:
            self.clips[0].transition_in = Transition()
            self.clips[0].pre_roll = 0
            self._full_bleed_ending()
            self._labels_on_their_person()
            self._text_off_faces()
            self._text_clear_of_faces()
        st = self.inp.style
        mus_path = self.mref.option.path
        total = self.frame
        mix = AudioMix(music=self.music_pieces, dialogue=self.dialogue, sfx=self.sfx, automation=self.automation,
                       bass_db=st.audio.bass_db, target_lufs=st.audio.target_lufs)
        # every quote that hands over to the song lands on its clean voice, and no duck buries the song under a
        # quote (introflow.clean_handovers / bed_level, the user's 2026-11-30 transition notes)
        self.notes.extend(clean_handovers(mix.dialogue, self.fps, self.beat_s, total))
        try:
            self.notes.extend(bed_level(mix, self.fps, total))
        except Exception as exc:  # noqa: BLE001 - a level measurement must never block a plan
            self.notes.append(f"bed level not measured ({exc})")
        notes = [f"design: {d.name}", f"concept: {d.concept}", f"hook: {d.hook_strategy}", *self.notes]
        if self.apex_aligned:
            notes.append(f"{self.apex_aligned} clips start so their motion peak lands on the beat")
        return EditPlan(
            fps=self.fps, width=self.inp.width, height=self.inp.height, duration_frames=total,
            audio=AudioTrack(src="audio.wav", source_path=mus_path,
                             start=self.music_pieces[0].src_start if self.music_pieces else 0.0,
                             end=self.music_pieces[-1].src_end if self.music_pieces else 0.0,
                             mix=mix),
            look=Look(grade=st.grade, text=st.text, flash_color=st.impacts.flash_color,
                      flash_opacity=st.impacts.flash_opacity, flash_mode=st.impacts.flash_mode,
                      shake_px=st.impacts.shake_px,
                      punch_scale=st.motion.punch_scale, grain=self.inp.grain),
            clips=self.clips, impacts=sorted(self.impacts, key=lambda i: i.frame), texts=self.texts,
            tracks=self.tracks, beat_frames=sorted(set(self.beat_frames)),
            meta=PlanMeta(style=st.name, topic=self.inp.topic, tempo=round(self.mref.analysis.tempo, 3),
                          seed=self.inp.seed, window_start=self.music_pieces[0].src_start if self.music_pieces else 0.0,
                          window_end=self.music_pieces[-1].src_end if self.music_pieces else 0.0,
                          director="design", notes=notes),
        )


def _payoff(seg: Segment) -> float:
    """Visual impact x cinematic quality: how hard a shot lands as a payoff."""
    t = seg.tags or {}
    return float(t.get("visual_impact", 0.5)) * float(t.get("cinematic_quality", 0.5))


def lipsync_errors(plan: EditPlan, talking: set[str] | None = None) -> list[str]:
    """Clips that show a quote's own source while it plays but are out of sync (> 1 frame) or re-timed. A shot
    more than LIPSYNC_CUTAWAY_S from the voice instant is a cutaway, unless `talking` lists its segment."""
    mix = plan.audio.mix if plan.audio else None
    errs: list[str] = []
    for dp in (mix.dialogue if mix else []):
        a1 = dp.at_frame + round((dp.src_end - dp.src_start) * plan.fps)
        for c in plan.clips:
            if c.source.path != dp.path or c.from_frame >= a1 or c.from_frame + c.duration_frames <= dp.at_frame:
                continue
            want = dp.src_start + (c.from_frame - dp.at_frame) / plan.fps
            off = (c.source.start - want) * plan.fps
            if abs(off) > LIPSYNC_CUTAWAY_S * plan.fps and c.source.segment_id not in (talking or set()):
                continue
            if abs(off) > 1 or c.speed != 1.0 or c.source.speed_keys:
                errs.append(f"{c.id} ({c.source.segment_id}): offset {off:+.1f} frames, speed {c.speed}")
    return errs


CUT_INTO_WORD_S = 0.12  # how much of the first dropped word is heard before the cut


def truncate_soundbite(sb: SoundbiteRef, drop_words: int) -> SoundbiteRef:
    """Mid-sentence cutoff: keep the words before the last `drop_words`, plus the first ~0.12 s of the next word
    (the cut lands inside it). Returns sb unchanged when it has too few timed words."""
    if drop_words <= 0 or len(sb.words) <= drop_words:
        return sb
    keep = sb.words[: len(sb.words) - drop_words]
    cut_word = sb.words[len(sb.words) - drop_words]
    end = min(cut_word[2], cut_word[1] + CUT_INTO_WORD_S)
    words = [*keep, (cut_word[0].rstrip(".,!?") + "-", cut_word[1], end)]
    en = sb.translation.split()
    tr = " ".join(en[: max(1, round(len(en) * (len(keep) + 0.5) / len(sb.words)))]).rstrip(".,!?") + "-" if en else ""
    return SoundbiteRef(id=f"{sb.id}~cut", path=sb.path, start=sb.start, end=end,
                        text=join_words(w for w, _, _ in words), words=words, translation=tr)


def _norm_word(w: str) -> str:
    return "".join(ch for ch in w.lower() if ch.isalnum() or ch in "$%")


def compile_design(inp: CompileInputs) -> EditPlan:
    return Compiler(inp).compile()


def black_clip(path: Path, fps: int = 30, seconds: float = 30.0) -> Path:
    """A black 1080x1920 video for 'black' shots (made once)."""
    if path.exists():
        return path
    from .media import ffmpeg

    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(["-f", "lavfi", "-i", f"color=c=black:s=1080x1920:r={fps}:d={seconds}", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", "-preset", "veryfast", str(path)])
    return path

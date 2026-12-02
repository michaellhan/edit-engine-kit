"""The user's own intro clip in front of a reference song's drop (`create --intro`).

The format of edits like the Honnold one: an interview line plays on camera with word captions while the
song's build rises quietly under it, and the montage hits on the drop the frame after the last word. The
user picks the clip (and optionally the span), the director designs everything after it, and
`force_intro` makes every design (director's, critic's revisions, rerenders) open with it:

- a clip with speech becomes the soundbite `intro` (on camera, captions, music builds under it);
  `design.start_bar` is the drop bar, so `_build_under` pre-laps the music to land the drop on the cut;
- a clip without speech is held over the bars before the drop (music plays; the drop follows it).

The drop bar is the reference's drop when the music came from `ref-music` (MusicRef.ref_drop_bar), else the
track's first detected drop.
"""

from __future__ import annotations

import bisect
import logging
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .ai.design import EditDesign, Moment, ShotChoice, SoundbiteOption
from .compiler import MusicRef, SoundbiteRef, bars_of

log = logging.getLogger(__name__)

INTRO_ID = "intro"
LEAD_S = 0.08  # before the first word
TAIL_S = 0.15  # after the last word
MAX_VISUAL_BARS = 8


@dataclass
class IntroSpec:
    path: str
    start: float | None = None
    end: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def parse_intro(text: str) -> IntroSpec:
    """'clip.mp4', 'clip.mp4@12.5-31' or 'clip.mp4@1:02.5-1:20' (seconds or m:ss in the source)."""
    m = re.match(r"^(.*?)@([\d:.]+)?-([\d:.]+)?$", text)
    path, a, b = (m.group(1), m.group(2), m.group(3)) if m else (text, None, None)

    def secs(v: str | None) -> float | None:
        if not v:
            return None
        parts = [float(x) for x in v.split(":")]
        return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))

    spec = IntroSpec(str(Path(path).expanduser()), secs(a), secs(b))
    if spec.start is not None and spec.end is not None and spec.end <= spec.start:
        raise ValueError(f"intro span ends before it starts: {text}")
    return spec


def intro_words(words: list[tuple[str, float, float]], start: float | None, end: float | None
                ) -> list[tuple[str, float, float]]:
    """Words whose middle lies inside [start, end] (open ends = the whole source)."""
    lo = -math.inf if start is None else start
    hi = math.inf if end is None else end
    return [w for w in words if lo <= (w[1] + w[2]) / 2 <= hi]


def intro_soundbite(path: str, words: list[tuple[str, float, float]], all_words: list[tuple[str, float, float]],
                    duration: float, env=None) -> SoundbiteRef:
    """The intro as a soundbite: from just before its first word to just after its last, never into a
    neighbouring word. With `env` (soundbites.rms_envelope_db of `path`) both edges are measured on the audio:
    the first word's onset and the last word's decay, bounded by the neighbours' sound (whisper's times alone
    ran a hair long and caught half of the next word: the user, 2026-11-29)."""
    first, last = words[0], words[-1]
    prev_end = max((w[2] for w in all_words if w[2] <= first[1] + 1e-3 and w is not first), default=0.0)
    next_start = min((w[1] for w in all_words if w[1] >= last[2] - 1e-3 and w is not last), default=duration)
    start = max(0.0, prev_end, first[1] - LEAD_S)
    end = min(duration, next_start, last[2] + TAIL_S)
    if env is not None:
        from .soundbites import clean_span

        start, end = clean_span(env, all_words, first[1], last[2], fit=True)
        end = min(duration, end)
    from .transcribe import join_words

    return SoundbiteRef(id=INTRO_ID, path=path, start=round(start, 3), end=round(end, 3),
                        text=join_words([w[0] for w in words]), words=list(words))


def register(lib, spec: IntroSpec, mezz: str, words: list[tuple[str, float, float]], duration: float,
             env=None) -> dict:
    """Add the intro to the library: a soundbite (speech) or the clip's segments (no speech). Returns
    lib.intro."""
    span = intro_words(words, spec.start, spec.end)
    segs = [s for s in lib.segments if Path(s.source) == Path(mezz)]
    lo = spec.start if spec.start is not None else 0.0
    hi = spec.end if spec.end is not None else duration
    if span:
        sb = intro_soundbite(mezz, span, words, duration, env)
        lib.soundbites[INTRO_ID] = sb
        seg = next((s for s in segs if s.start - 0.05 <= sb.start < s.end), segs[0] if segs else None)
        if seg is not None:
            lib.speaker_segments[INTRO_ID] = seg.id
        lib.soundbite_options.insert(0, SoundbiteOption(
            id=INTRO_ID, text=sb.text, duration=round(sb.duration, 2), source=Path(mezz).stem, score=1.0,
            notes="THE INTRO: the user's chosen opening clip. Every design opens with it."))
        lib.intro = {"kind": "speech", "id": INTRO_ID, "text": sb.text, "seconds": round(sb.duration, 2),
                     "spec": spec.to_dict()}
    else:
        shots = [s.id for s in segs if s.end > lo + 0.05 and s.start < hi - 0.05]
        lib.intro = {"kind": "visual", "segments": shots, "seconds": round(hi - lo, 2), "spec": spec.to_dict()}
    return lib.intro


# AI reviewer on the 2026-11-29 batch: an 8-12 s intro inside a ~15 s target left 2-7 s of montage (Alexander: 4 shots
# in 2.4 s, then a 6 s hold; Jim Simons: 4 shots ending on a stock photo held 4 s, "dead, unmotivated ending").
MONTAGE_AFTER_INTRO = ("The length target is for the montage AFTER the intro, not the whole edit: after the drop run "
                       "at least 8 s and at least 6 different shots of real motion, no shot held over ~3 s, and end on "
                       "a moving shot, never a still photo, a graphic or a static frame held to the fade.")


def director_note(intro: dict) -> str:
    if intro["kind"] == "speech":
        return (f"REQUIRED STRUCTURE: every design opens with soundbite '{INTRO_ID}' (the user's chosen intro clip, "
                f"{intro['seconds']:.1f} s: \"{intro['text'][:160]}\"), on camera with captions, music build_under, "
                "and the montage hits on the very next frame at the music's drop (marked REFERENCE EDIT'S DROP when "
                "the track came from a reference edit). Do not use that soundbite anywhere else. Design what comes "
                "after the drop; no other quote straight after the intro (a second talking clip only in the middle, "
                "after the montage has run). " + MONTAGE_AFTER_INTRO)
    return (f"REQUIRED STRUCTURE: every design opens with the user's chosen intro clip (segments "
            f"{', '.join(intro['segments'][:6])}), held over the bars before the drop; the montage hits on the drop. "
            "Design what comes after the drop. " + MONTAGE_AFTER_INTRO)


def drop_bar(mref: MusicRef) -> int | None:
    if mref.ref_drop_bar is not None:
        return mref.ref_drop_bar
    a = mref.analysis
    bars = bars_of(a)
    drops = a.music.drops
    if not drops or not bars:
        return None
    return max(0, min(len(bars) - 1, bisect.bisect_left(bars, drops[0] - 0.05)))


def force_intro(design: EditDesign, intro: dict, music: dict[str, MusicRef]) -> EditDesign:
    """`design` opening with the intro and the drop on the cut after it (idempotent)."""
    mref = music.get(design.music_id) or next(iter(music.values()))
    db = drop_bar(mref)
    moments = list(design.moments)
    first = moments[0] if moments else None
    if intro["kind"] == "speech":
        mine = first if first is not None and first.soundbite_id == INTRO_ID else None
        rest = [m for m in moments if m is not mine and m.soundbite_id != INTRO_ID]
        head = (mine or Moment(name="intro", intent="the user's chosen intro clip", soundbite_id=INTRO_ID))
        head = head.model_copy(update={"length_unit": "soundbite", "music": "build_under", "align_end": "free",
                                       "captions": True, "music_jump_to_bar": None})
        update: dict = {}
        if db is not None:
            update["start_bar"] = db  # build_under pre-laps the music so bar `db` lands on the cut
    else:
        segs = set(intro["segments"])
        rest = [m for m in moments if not (m.name == "intro" and {s.segment_id for s in m.shots} <= segs)]
        bar_s = 4 * 60.0 / mref.analysis.tempo if mref.analysis.tempo > 0 else 2.0
        n = max(1, min(MAX_VISUAL_BARS, round(intro["seconds"] / bar_s)))
        if db is not None:
            n = min(n, db) or n
        head = Moment(name="intro", intent="the user's chosen intro clip", length_unit="bars", length=n,
                      music="play", shots=[ShotChoice(segment_id=s) for s in intro["segments"]])
        update = {"start_bar": max(0, db - n)} if db is not None else {}
    if rest:  # the drop continues the music from the cut: no jump (a jump re-checks lyrics and may move it)
        nxt = rest[0]
        rest[0] = nxt.model_copy(update={"music": "play" if nxt.music in ("silent", "build_under") else nxt.music,
                                         "music_jump_to_bar": None})
    return design.model_copy(update={**update, "moments": [head, *rest]})

"""The creative director designs the whole edit before any timeline exists.

The model sees the music (as a bar map: sections, energy, drops), the footage library (tagged segments),
the soundbites (transcribed quotes with ids and lengths), the style playbook learned from real references,
and the user's past feedback. It returns several complete `EditDesign`s: music choice and treatment, the
starting bar, and an ordered list of moments (hook, quote, build, drop, payoff, ending...) with content,
length in musical or soundbite units, pacing inside the moment, speed treatment, transitions, effects, text,
sound effects and what the music does (play, duck, stop). It never emits seconds or frames: `compiler.py`
turns the design into exact frames and validates every choice.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .. import qc
from ..scenes import Segment
from ..stars import star_present
from .gemini import GeminiClient, GeminiUnavailable

log = logging.getLogger(__name__)

Speed = Literal["normal", "slow", "very_slow", "fast", "ramp_in", "ramp_out", "velocity_hit", "freeze"]
Move = Literal["none", "push_in", "pull_out", "punch_in", "drift"]
Layout = Literal["auto", "fill", "fit_blur"]
TransitionName = Literal["cut", "whip", "zoom_through", "glitch", "flash", "dip_black", "blur", "match"]
EffectName = Literal["flash", "shake", "zoom_punch", "rgb_split", "glitch", "blur_in", "strobe", "fade_black"]
SfxName = Literal["whoosh", "riser", "impact", "subDrop", "glitch", "reverse", "click", "boom"]
At = Literal["start", "end", "each_cut", "first_word", "last_word"]


class ShotChoice(BaseModel):
    segment_id: str = Field(description="A footage segment id from the library, or 'black' for a black frame")
    beats: float = Field(default=0, description="Length in beats inside the moment (0 = share the rest equally). "
                         "Fractions allowed (0.5 = half a beat).")
    speed: Speed = "normal"
    move: Move = "none"
    layout: Layout = "auto"
    transition_in: TransitionName = "cut"
    overlay_id: str = Field(default="", description="Optional second library segment layered onto this shot "
                            "(see overlay_mode)")
    overlay_mode: Literal["none", "screen", "inset"] = Field(
        default="none", description="screen: a logo / wordmark / HUD card on a dark background blended over the "
        "shot so only its bright marks glow through; inset: the overlay shot as a framed card over the darkened "
        "shot (collage)")
    why: str = Field(default="", description="A few words: what the viewer instantly sees and why it serves the "
                     "concept here (montage shots must be obviously connected to the idea)")


class TextChoice(BaseModel):
    text: str = ""
    preset: Literal["title", "impact", "typewriter", "kinetic", "subtitle", "drop"] = "impact"
    position: Literal["center", "upper", "lower"] = "center"
    span: Literal["moment", "first_shot", "last_shot"] = "moment"
    on_word: str = Field(default="", description="In a quote moment: slam `text` (default: this word) on screen "
                         "the instant the speaker says this word, for about a second")
    lyric: bool = Field(default=False, description="Show the song's sung words inside this moment as big kinetic "
                        "text, timed to the vocal (text is ignored)")


class EffectChoice(BaseModel):
    kind: EffectName
    at: At = "start"
    intensity: float = Field(default=1.0, description="0.3 subtle .. 1 normal .. 1.5 heavy")


class SfxChoice(BaseModel):
    kind: SfxName
    at: At = "start"
    gain_db: float = 0.0


class Moment(BaseModel):
    name: str = Field(description="hook | setup | quote | build | drop | payoff | breather | ending | ...")
    intent: str = Field(description="One sentence: what this moment does to the viewer and why")
    length_unit: Literal["beats", "bars", "soundbite"] = "beats"
    length: float = Field(default=4, description="Count of beats or bars (ignored for 'soundbite')")
    soundbite_id: str | None = Field(default=None, description="A soundbite id; its audio plays in this moment")
    soundbite_mode: Literal["on_camera", "voiceover", "reveal"] = Field(
        default="on_camera", description="on_camera = show the speaker saying it (lip-synced); a quote over ~4 s "
        "cuts away to the moment's shots mid-quote and returns to the speaker for the punchline. voiceover = the "
        "quote plays over the moment's shots. reveal = the shots carry the quote as voiceover and the speaker "
        "appears (lip-synced) only for the punchline, the quote's last line")
    captions: bool = Field(default=True, description="Word-synced captions for the soundbite")
    cut_off_words: int = Field(default=0, ge=0, description=(
        "Cut the quote off early: drop its last N words and cut INTO the first dropped word (a mid-sentence "
        "cutoff). Put the drop (next moment: music play + music_jump_to_bar) right after it so the music slams in "
        "on the cut. 0 = play the whole quote."))
    music: Literal["play", "duck", "silent", "build_under"] = Field(
        default="play", description="play = music continues; duck = continues quietly under the quote; silent = "
        "music stops for this moment and resumes where it stopped (or at music_jump_to_bar) afterwards; "
        "build_under (a quote moment that opens the edit or follows silence) = the music leading into the next "
        "moment's music_jump_to_bar plays quietly under the quote, so its own build rises under the words and the "
        "drop lands on the frame after the last word")
    music_jump_to_bar: int | None = Field(default=None, description="Resume the music at this bar when this "
                                          "moment starts (e.g. jump to the drop after a silent quote)")
    align_end: Literal["beat", "downbeat", "free"] = Field(
        default="beat", description="Where the cut after this moment lands; free = right after the quote ends")
    shots: list[ShotChoice] = Field(default_factory=list)
    texts: list[TextChoice] = Field(default_factory=list)
    effects: list[EffectChoice] = Field(default_factory=list)
    sfx: list[SfxChoice] = Field(default_factory=list)


class EditDesign(BaseModel):
    name: str = Field(description="Short slug for this candidate, e.g. 'cold-open-quote'")
    concept: str = Field(description="The idea of the edit in one or two sentences")
    hook_strategy: str = Field(description="What the first frame, first second and first three seconds do")
    music_id: str = Field(description="One of the music ids offered")
    start_bar: int = Field(default=0, description="Bar of the chosen music where the edit's music starts")
    moments: list[Moment]
    ending: Literal["hard_cut", "fade_black", "loop", "hold"] = "hard_cut"
    why_it_works: str = Field(default="", description="Why a viewer watches to the end, rewatches or shares")


class DesignSet(BaseModel):
    designs: list[EditDesign]


# --- inventory text -----------------------------------------------------------------------------------


@dataclass
class MusicOption:
    id: str  # "<stem>" or "<stem>@slowed"
    path: str
    treatment: str
    tempo: float
    duration: float
    bar_map: str  # human/LLM-readable map of bars, sections, energy, drops
    bars: int = 0


@dataclass
class SoundbiteOption:
    id: str
    text: str
    duration: float
    source: str
    score: float = 0.0
    notes: str = ""


@dataclass
class DesignInputs:
    topic: str
    style_brief: str
    playbook: str
    feedback: str
    music: list[MusicOption]
    soundbites: list[SoundbiteOption]
    segments: list[Segment]
    sources: dict[str, str] = field(default_factory=dict)  # source stem -> description
    talking: set[str] = field(default_factory=set)  # segment ids where someone on screen is speaking
    n_designs: int = 3
    target: str = "15-35 s"
    extra: str = ""
    stars: list[str] = field(default_factory=list)  # named people the edit is about: ★ in the footage list
    music_each: bool = False  # parallel designs: design i only gets track i (and its variants) to try songs
    board_dir: Path | None = None  # tile cache: the director also sees contact sheets of the footage list
    concepts: bool = True  # parallel designs: one premise each (ai/concepts.py) instead of structural bets


def segment_line(seg: Segment, stars: list[str] | None = None) -> str:
    t = seg.tags or {}
    issues = sorted({*seg.flags, *(t.get("issues") or []), *(["murky"] if qc.murky(seg) else [])})
    bits = [
        f"{seg.id}",
        f"{seg.duration:.1f}s",
        t.get("shot_type", ""),
        t.get("camera_motion", ""),
        f"impact {t.get('visual_impact', 0.5):.1f}",
        f"cine {t.get('cinematic_quality', 0.5):.1f}",
        f"move {t.get('movement', seg.motion):.1f}",
        f"read {qc.read_class(qc.readability(seg))}",
    ]
    desc = t.get("description") or ""
    if t.get("emotion"):
        desc += f" [{t['emotion']}]"
    if issues:
        desc += f" (issues: {', '.join(issues)})"
    star = "★ " if stars and star_present(seg, stars) else ""
    return star + " | ".join(b for b in bits if b) + f" — {desc}"


MIN_READABLE = 60  # described segments left after hiding hard-to-read footage


def pick_inventory(segments: list[Segment], max_segments: int = 240, stars: list[str] | None = None
                   ) -> list[Segment]:
    """What the director sees: described (Gemini-tagged) segments first, one per camera shot unless the shot is
    long, spread round-robin over every source by quality. Hard-to-read footage (busy, thermal, night vision)
    is left out: the director can't pick what the viewer can't decode. Listing everything (or the first N in file order)
    blows past the model's deadline and hides whole sources."""
    from collections import defaultdict

    def described(sg: Segment) -> bool:
        return bool((sg.tags or {}).get("description"))

    night = qc.night_sources(segments)
    readable = [sg for sg in segments if not ((described(sg) and qc.hard_to_read(sg)) or sg.source in night)]
    if sum(described(sg) for sg in readable) >= MIN_READABLE:  # a thin library keeps everything it has
        segments = readable
    clean = [sg for sg in segments if not qc.stray_logo(sg)]  # a corner logo the crop can't avoid stays visible
    if sum(described(sg) for sg in clean) >= MIN_READABLE:
        segments = clean
    clean = [sg for sg in segments if not qc.burned_caption(sg)]  # a centred lower third survives every crop
    if sum(described(sg) for sg in clean) >= MIN_READABLE:
        segments = clean
    by_src: dict[str, list[Segment]] = defaultdict(list)
    for sg in sorted(segments, key=lambda x: (not described(x), not star_present(x, stars or []),
                                              not (x.tags or {}).get("focus"), -x.quality, x.source, x.start)):
        # star shots first in each source, then UI punch-ins (ai/uifocus.py: the few product screens that read)
        by_src[sg.source].append(sg)
    queues: list[list[Segment]] = []
    for src in sorted(by_src):
        seen: dict[int, int] = defaultdict(int)
        q = []
        for sg in by_src[src]:
            if seen[sg.shot_index] >= 2:  # at most two windows of one camera shot
                continue
            seen[sg.shot_index] += 1
            q.append(sg)
        queues.append(q)
    chosen: list[Segment] = []
    while len(chosen) < max_segments and any(queues):
        for q in queues:
            if q and len(chosen) < max_segments:
                chosen.append(q.pop(0))
    return sorted(chosen, key=lambda x: (x.source, x.start))


def inventory_text(inp: DesignInputs, max_segments: int = 240, tiles: bool = False) -> str:
    """`tiles`: number each footage line like the contact sheets (`[tile N]`, ai/board.py)."""
    out = ["## Music options"]
    for m in inp.music:
        out.append(f"### music_id `{m.id}` — {m.tempo:.1f} BPM, {m.duration:.0f} s, {m.bars} bars, treatment "
                   f"{m.treatment}\n{m.bar_map}")
    out.append("\n## Soundbites (id | seconds | score | text)")
    if not inp.soundbites:
        out.append("(none available)")
    for s in inp.soundbites:
        note = f" ({s.notes})" if s.notes else ""
        out.append(f"- `{s.id}` | {s.duration:.1f}s | {s.score:.2f} | \"{s.text}\"{note}")
    out.append("\n## Footage library (segment id | length | shot | camera | scores — description)")
    if inp.stars:
        out.append(f"★ marks shots where {' / '.join(inp.stars[:3])} is visible. The edit is about them: the hook, "
                   "hero, drop and payoff shots must be ★ shots (pure scene b-roll with nobody in it — arena, crowd, "
                   "city — excepted). Never land a drop or a payoff on someone else.")
    by_source: dict[str, list[Segment]] = {}
    inv = pick_inventory(inp.segments, max_segments, inp.stars)
    number = {sg.id: i + 1 for i, sg in enumerate(inv)}
    for seg in inv:
        by_source.setdefault(seg.source, []).append(seg)
    for src, segs in by_source.items():
        stem = src.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        out.append(f"### source {stem}" + (f": {inp.sources[stem]}" if stem in inp.sources else ""))
        out.extend(f"- {f'[tile {number[s.id]}] ' if tiles else ''}{segment_line(s, inp.stars)}"
                   + (" [TALKING: mouth moves; silent under music]" if s.id in inp.talking else "") for s in segs)
    out.append("- black — a pure black frame (a brief hard stop mid-edit; never the last shot)")
    cards = overlay_cards(inp.segments)
    if cards:
        out.append("\n## Logo / wordmark cards on dark backgrounds (only as overlay_id with overlay_mode screen)")
        out.extend(f"- `{c.id}` — {(c.tags or {}).get('description', '')}" for c in cards)
    return "\n".join(out)


CARD_DARK = 0.35  # matches compiler.SCREEN_DARK
CARD_WORDS = ("logo", "wordmark", "emblem")


def overlay_cards(segments: list[Segment], limit: int = 6) -> list[Segment]:
    """Described logo / wordmark cards dark enough to screen-blend over footage (the refs' translucent mark)."""
    out = [s for s in segments if s.usable and 0 < s.brightness < CARD_DARK
           and ("text" in s.flags or s.text_ratio > 0.3 or (s.tags or {}).get("shot_type") == "graphic")
           and any(w in (s.tags or {}).get("description", "").lower() for w in CARD_WORDS)]
    return sorted(out, key=lambda s: s.brightness)[:limit]


PROMPT = """You are the creative director and editor of a short-form vertical (9:16) video for TikTok.
Topic: {topic}
Style: {style_brief}
Target duration: {target}

What decides success on TikTok: viewers do not swipe away in the first second, watch to the end, rewatch
and share. Design for that, using real craft — not maximum motion or cut count.

## Style playbook (learned from real, successful edits of this kind)
{playbook}

## The user's feedback on earlier edits (follow it; it outranks the playbook)
{feedback}

{inventory}
{board}
## Your job
Design {n} DIFFERENT complete edits (different hook strategies, music moments and arcs — each one should be
a genuinely different bet, not a variation in cut rate). For each:
- music_id + start_bar: pick the strongest musical moment(s); know exactly where the drop lands relative to
  your moments. Music can stop (music: silent) for a quote and slam back (music_jump_to_bar = the drop).
- moments in order. Lengths are in beats/bars of the chosen music, or 'soundbite' (= the quote's own length).
  NEVER write seconds or frame numbers. Inside a moment, shots split the length (shot.beats; fractions allowed;
  off-beat rhythms like 1.5 + 0.5 + 2 are fine when they serve the music).
- The first frame and first second must stop the scroll: a recognisable subject, a shocking or intriguing
  line, a strong image, motion or text — decide deliberately and explain in hook_strategy.
- Use the soundbites: the most quotable lines are often the spine of these edits. on_camera shows the speaker
  saying it; voiceover lays it over b-roll; reveal opens on b-roll under the words and cuts to the speaker's
  face for the punchline (a strong image in the first second, the face when the line lands). Keep captions
  on for quotes unless the text is redundant. The opening quote plays unbroken on the speaker (on_camera, no
  cutaway shots) when the speaker fills the frame: the user-liked references open on a talking head, and the
  pairwise judge preferred Deterrence's unbroken 6.6 s Karp setup to the same edit with two cutaways in 4 of 4
  orders ("keeps the spoken setup unbroken for a stronger beat-drop contrast"). The contrast between the held
  setup and the montage is the hook. Cutaways (shots listed in a quote moment) are for a later quote over ~4 s
  or a weak-framed speaker: on_camera then shows the speaker for the first phrase, the cutaways (b-roll of what
  the words name, in order), and the speaker again for the last line; reveal shows the cutaways first and cuts
  to the face for the punchline. The compiler times every cut to the speech and keeps the face lip-synced.
  cut_off_words truncates a quote mid-sentence so the next moment's drop interrupts the speaker.
  Each quote's note says how its speaker looks on screen. Open on_camera only with a speaker who fills the
  frame; a speaker marked SMALL (wide two-shot) is a weak first second: use that line as voiceover over strong
  footage, or pick another line.
- ONE talking clip opens the edit. Never two quotes from different clips back to back, even related ones (the
  user: "dont like two back to back intro talking clips even if some relevance"). A second speaker can come
  later, in the middle, with montage between them; the compiler drops a quote that directly follows another
  clip's quote.
- Rhythm follows the music's shape, not a metronome. Measured on the edits the user liked: the setup holds
  (one quote or shot for 6-12 beats), then the montage runs 1, 1, 2, 1, 1, 2... beats (median 1.1 beats, with a
  2-beat breather every 3-4 cuts). The last edit cut every 2 beats evenly and felt slow and samey. So:
  hold the setup; right before the drop hold ONE shot for 3-4 beats (the breath before the hit; a quote can
  be that hold), then accelerate into the drop (2, 1, then 0.5-beat hits on `instant` shots in the last bar
  before it). Watched at full frame rate, the references' drop is mostly one beat per cut, a cold,
  machine-like rhythm (alternate 1 and 2 beats above ~140 BPM). What keeps it from feeling samey is the
  content, not the lengths: group the montage into clusters of 2-5 related shots that escalate in scale
  (software and faces -> one aircraft -> fleets, swarms, orbit), give the hero image one 2-3 beat breather
  about halfway, and land a single high-recognition shot (an alliance, a famous face, an unexpected brand) on
  a heavy downbeat two-thirds through. A 0.5 + 0.5 double-hit is optional. After the payoff leave one breath
  (2-4 beats on the strongest image) before the end.
- Accents are few and placed where the references put them (the playbook): on the drop's first beat a white
  flash (effect flash at start) with an impact or subDrop sfx, and 1-3 more flashes only at chapter pivots
  inside the montage (never on every cut); a riser ending on the drop only if the music has no build of its
  own; one axial punch_in on a speaker mid-quote; at most one zoom_punch in the edit. Speed follows the
  playbook: if its references play footage at normal speed (the Palantir ones do, with an occasional natural
  slow-motion shot), do the same. At most ONE speed ramp in the whole edit (the compiler keeps only one), and
  only on a shot with a clear motion peak, 2 beats long so it reads: ramp_in, velocity_hit or freeze (the
  compiler lands the peak in the slow or frozen moment). Every shot's in-point is chosen so its motion peak
  lands on the beat, so pick shots with real action for the hits. No shake (16 of 20 references use none), no
  strobe, no whoosh except under a whip transition. A plain hard cut on the beat is the default.
- The drop's first beat is the edit's best hero shot: bright, instantly readable, unmistakably {topic}. Every
  montage shot must read in a split second on a phone: skip dim, murky or off-topic filler (issues `dark`,
  `murky`: dim and flat, e.g. a dusk silhouette; the compiler swaps murky shots out of the drop). A backlit
  silhouette against a bright sky reads and is fine. Generic texture the viewer can't place - a lab (an eye
  at a microscope, cells), a factory machine, an anonymous office worker typing - reads as stock filler: the
  pairwise judge calls such shots "confusing, off-topic" in every comparison it loses. Every shot shows the
  topic's own world (its hardware, people, product screens, logo, places) or the thing the quote names.
- Shot length follows readability (each footage line says `read instant|clear|busy`). The user: "you can do
  1 cut per beat if the shots are easy to understand", but fast cuts on busy shots made an earlier edit "hard
  to tell what's going on". One beat only for `instant` shots (one obvious subject: a jet, a logo, a speaker's
  face). Busy, thermal and night-vision footage is left out of the library: what you see reads. The compiler merges
  any shot cut shorter than its class allows. Fill each shot's `why`: what the viewer sees in half a second
  and why it belongs to this concept; if you can't say it, pick another shot ("a few I just don't get").
- Shots marked TALKING show someone speaking. Outside their own quote their mouth moves silently under the
  music, which the critic calls energy-draining and the user reads as broken lip sync. Use them only as a short
  reaction beat (a grin, a gesture), never to end the edit and never two in a row.
- The handoff from the opening quote into the montage is the edit's hinge (the user: "dont love the
  transition from the intro clip to the real clip"). Do what the references do: the quote's last word lands
  on the drop and the cut is a plain hard cut (at most a white flash and one impact), no glitch/whip there.
  The references' alternatives to a bare cut are a bridge in the last bar before the drop: the punchline's
  last word stamped big (on_word impact text) with a subDrop, a logo screen-blended over the speaker, or a
  half-beat `black` shot of silence before the montage slams in.
  Prefer music: build_under on the quote with the next moment's music_jump_to_bar on the drop, so the track's
  own build rises under the words (a silent quote then a slam is the other proven option). The opening shot
  must earn its seconds: a speaker who fills the frame saying the sharpest line, cut as short as the line
  allows; cut_off_words to end it on the punch, but never inside the punchline's own clause (the judge
  preferred Karp's full "...totally effed up if they screw with us" over a cut after "effed up": a quote
  cut before its last words sounds like a mistake, not a hard cut).
- Text is a device, used deliberately (the user wants more than captions: "text on screen images on top of
  clips"), never decoration on a schedule. Proven in the references, pick one or two per edit:
  a small context label over the opening quote (preset subtitle, position upper: e.g. "Q4 2024 EARNINGS
  CALL"); one word of the quote's punchline slammed big as it is said (on_word, preset impact: the user-liked
  edit puts "again" over Jensen's eyes; All Eyes slams "EFFED UP" on Karp's last line, which the pairwise judge
  credits every time) - a word from the quote's last line, right before the drop, never mid-sentence (critic:
  "a giant ADVERSARY across Karp's chest mid-sentence looks amateurish"; the compiler drops early slams); the song's own line as giant kinetic words where the lyric lands on the image
  (lyric: true, on a moment whose bars show `vox`, e.g. 'MONEY / IN THE RICH MAN'S WORLD'); one word of the
  quote or lyric filling the whole frame on the drop's first beat (preset drop: Thorfinn's "YOU"). Impact is a
  one-line serif stamp across the eyes (1-3 words: mercurytm's red "I AM"), never a two-line slab. The words
  are always the speaker's or singer's own, exactly as said (never a paraphrase, a softened swear or a
  headline you wrote), or a name, product or date. No invented hype words over the montage (critics read
  them as cheesy).
- Layered pictures (the references' other device), at most one or two per edit and only where they say
  something: overlay_mode screen with overlay_id = a {topic} logo / wordmark / HUD card on a dark background
  (the one place a logo segment is welcome) blended over a shot of its power (the translucent company mark
  over a jet or a command room); overlay_mode inset with overlay_id = a second shot shown as a framed card
  over the first (the product on screen over the person who sells it, a headline over the event). Never on
  the opening quote's speaker, never on the drop's first shot (that is a clean hard cut), never two in a row.
- Use only ids from the lists above. The edit is about {topic}: most montage shots should visibly BE {topic}
  (its people, product UI, logo, events — see the source descriptions); other companies' footage and generic
  hardware only support it. Avoid segments with issues (captions, logos, blur) unless nothing else shows it.
- Build to a payoff and end ON FOOTAGE. The compiler adds the outro (whatever `ending` says): the final
  shot holds to the next downbeat for a last hit, then rings out ~2 beats with a slow push while picture and
  music fade, so make the last shot a payoff that can hold ~2-3 s (a weak or talking one is swapped). No end card: never finish on black or a text-only screen (the user dislikes it; the compiler removes it).
  The proven closer is a short second line from the same speaker (a final `ending` moment, on_camera, a
  soundbite of 1-2.5 s that answers the opening quote) right after the payoff shot: on Deterrence the pairwise
  judge preferred Karp's "judge us by our enemies" to the sword clip in both orders ("a punchy closing line
  that reinforces the hook"), while a held logo, a bright hero shot and a loop to the opening frame all lost
  ("fizzles on a static shot"). Use it when such a line exists; otherwise end on a human moment, not a
  static shot.
- Music with vocals: the bar map shows `vox "lyric"` where a line starts. The compiler never lets music
  enter mid-line and never plays lyrics under a quote (it pauses the music instead), so start the music and
  jumps on a bar where a line begins or on an instrumental bar, and put quotes over instrumental bars. A
  lyric that lands ironically on the right image is a strong tool.
- why_it_works: be honest and specific.
{extra}
Return JSON matching the schema."""


BOARD_NOTE = """
## Contact sheets (the attached images)
Every footage line's [tile N] is a picture on the contact sheets: the segment's middle frame, cropped to 9:16
the way the viewer will see it. The text tags are another model's quick guesses; the pictures are the truth.
Choose with your eyes, like an editor scrubbing footage: pick shots that look striking at phone size (one
clear subject, strong composition and light, scale, a sense of motion) and pass over flat, cluttered,
generic or ugly frames (dull tables and dashboards, people milling at an event, letterbox bars, washed-out
video) even when their tags score high. Look for shots that rhyme (the same shape, motion or framing) to cut
between. Write segment ids in the design, never tile numbers.
"""


def design_prompt(inp: DesignInputs) -> str:
    return PROMPT.format(
        topic=inp.topic,
        style_brief=inp.style_brief or "(none)",
        target=inp.target,
        playbook=inp.playbook or "(no playbook yet: use your knowledge of the best edits of this kind)",
        feedback=inp.feedback or "(none yet)",
        inventory=inventory_text(inp, tiles=inp.board_dir is not None),
        board=BOARD_NOTE if inp.board_dir is not None else "",
        n=inp.n_designs,
        extra=inp.extra,
    )


def _board(inp: DesignInputs) -> dict:
    """generate() kwargs that attach the contact sheets (built lazily: a cached answer decodes no frames)."""
    if inp.board_dir is None:
        return {}
    from .board import sheets, sheets_key

    inv = pick_inventory(inp.segments, 240, inp.stars)
    return {"images": lambda: sheets(inv, inp.board_dir), "images_key": sheets_key(inv), "media_low": False}


def complete(d: EditDesign) -> bool:
    """Every moment has something to show: shots, or a soundbite (its speaker). The model sometimes returns
    a lazy design whose drop is 16 beats with no shots (the compiler would hold one filler shot for 8 s)."""
    return bool(d.moments) and all(m.shots or m.soundbite_id for m in d.moments)


RETRY_NOTE = ("\nYOUR PREVIOUS ANSWER WAS INCOMPLETE: it returned fewer than {n} designs and left moments with no "
              "shots. Return all {n} designs; every moment that is not a soundbite lists its shots.\n")


def gemini_designs(client: GeminiClient, inp: DesignInputs, *, temperature: float = 0.9) -> list[EditDesign]:
    res = client.generate(role="director", prompt=design_prompt(inp), schema=DesignSet, temperature=temperature,
                          **_board(inp))
    good = [d for d in res.designs if complete(d)]
    if len(good) < inp.n_designs:
        log.warning("director returned %d complete of %d designs; asking again", len(good), len(res.designs))
        retry = replace(inp, extra=inp.extra + RETRY_NOTE.format(n=inp.n_designs))
        try:
            res2 = client.generate(role="director", prompt=design_prompt(retry), schema=DesignSet,
                                   temperature=temperature, **_board(retry))
            names = {d.name for d in good}
            good += [d for d in res2.designs if complete(d) and d.name not in names]
        except GeminiUnavailable as exc:
            log.warning("director retry failed: %s", exc)
    return good[:max(inp.n_designs, 1)] or res.designs


# --- offline fallback -----------------------------------------------------------------------------------


def heuristic_designs(inp: DesignInputs) -> list[EditDesign]:
    """A plain but valid design without a model: strongest quote cold open, then b-roll on the beat."""
    if not inp.music:
        raise ValueError("no music")
    m = inp.music[0]
    ranked = sorted((s for s in inp.segments if s.usable), key=lambda s: -(
        (s.tags or {}).get("visual_impact", 0.5) + (s.tags or {}).get("cinematic_quality", 0.5)) * s.quality)
    pool = [s.id for s in ranked[:24]] or ["black"]
    quotes = sorted(inp.soundbites, key=lambda s: -s.score)
    moments: list[Moment] = []
    if quotes:
        moments.append(Moment(name="hook", intent="open on the strongest line", length_unit="soundbite",
                              soundbite_id=quotes[0].id, music="duck"))
    moments.append(Moment(name="build", intent="b-roll on the beat", length=8,
                          shots=[ShotChoice(segment_id=pool[i % len(pool)], beats=2) for i in range(4)]))
    moments.append(Moment(name="drop", intent="fast cuts on the drop", length=8,
                          shots=[ShotChoice(segment_id=pool[(4 + i) % len(pool)], beats=1) for i in range(8)],
                          effects=[EffectChoice(kind="flash")], sfx=[SfxChoice(kind="impact")]))
    return [EditDesign(name="heuristic", concept="strongest quote, then montage", hook_strategy="quote first",
                       music_id=m.id, start_bar=0, moments=moments)]


BETS = (
    "THIS DESIGN'S BET: open cold on the sharpest quote, then a tight payoff montage.",
    "THIS DESIGN'S BET: open on the strongest image with the music already hitting (no quote first; a quote, if "
    "any, comes later as the turn).",
    "THIS DESIGN'S BET: a fuller arc: a setup quote, a build, the drop montage, a breath or second quote, payoff.",
)


VISUAL_BETS = (  # no soundbites (e.g. anime, music-only footage)
    "THIS DESIGN'S BET: a cold open on the single most striking image, then a montage that peaks on the drop.",
    "THIS DESIGN'S BET: a slow, held setup over the intro that snaps into fast cuts exactly on the drop.",
    "THIS DESIGN'S BET: a story told in images: setup, rising action, the decisive moment on the drop, aftermath.",
)


def parallel_designs(client: GeminiClient, inp: DesignInputs, targets: list[str]) -> list[EditDesign]:
    """One director call per design, all at once (each call is minutes of model time; three in one call took
    3-5 min). Each call gets its own bet and length so the set stays genuinely different."""
    from concurrent.futures import ThreadPoolExecutor

    bets: tuple[str, ...] = BETS if inp.soundbites else VISUAL_BETS
    if inp.concepts:  # idea first: each design executes a different premise (falls back to structural bets)
        from .concepts import concept_bet, make_concepts

        ideas = make_concepts(client, inp, n=max(len(targets), 3))
        if ideas:
            bets = tuple(concept_bet(c) for c in ideas[:len(targets)])
            log.info("concepts: %s", ", ".join(c.name for c in ideas))

    tracks = list(dict.fromkeys(m.id.split("@")[0] for m in inp.music))  # base tracks, offered order

    def one(i: int) -> list[EditDesign]:
        sub = replace(inp, n_designs=1, target=targets[i], extra=(inp.extra + "\n" + bets[i % len(bets)]).strip())
        if inp.music_each and len(tracks) > 1:  # each design tries a different song
            track = tracks[i % len(tracks)]
            sub = replace(sub, music=[m for m in inp.music if m.id.split("@")[0] == track],
                          extra=sub.extra + "\n(Use the music offered below even if the concept names another.)")
        try:
            return gemini_designs(client, sub)[:1]
        except GeminiUnavailable as exc:
            log.warning("design %d failed: %s", i + 1, exc)
            return []

    with ThreadPoolExecutor(len(targets)) as ex:
        res = list(ex.map(one, range(len(targets))))
    out: list[EditDesign] = []
    for ds in res:
        for d in ds:
            if any(o.name == d.name for o in out):
                d = d.model_copy(update={"name": f"{d.name}-{len(out) + 1}"})
            out.append(d)
    return out


def make_designs(client: GeminiClient | None, inp: DesignInputs,
                 targets: list[str] | None = None) -> tuple[list[EditDesign], str]:
    """`targets`: one length per design -> parallel single-design calls (faster); else one call for all."""
    if client is not None and client.available and targets and len(targets) > 1:
        ds = parallel_designs(client, inp, targets)
        if ds:
            return ds, "gemini"
    if client is not None and client.available:
        try:
            ds = gemini_designs(client, inp)
            if ds:
                return ds, "gemini"
        except GeminiUnavailable as exc:
            log.warning("design director failed (%s); retrying with the analysis model", exc)
            try:
                res = client.generate(role="analysis", prompt=design_prompt(inp), schema=DesignSet, temperature=0.9,
                                      **_board(inp))
                if res.designs:
                    return res.designs, "gemini-fallback"
            except GeminiUnavailable as exc2:
                log.warning("fallback director failed, using heuristic design: %s", exc2)
    return heuristic_designs(inp), "heuristic"

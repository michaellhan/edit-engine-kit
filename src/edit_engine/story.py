"""`edit-engine story`: hand-curated storyline edits (the ajm_films / locoprezident43 formats).

Two formats from accounts the user pointed at (2026-11-28; notes in docs/STORY_FORMATS.md):

- **dialogue -> drop** (ajm_films, movie edits, 16:9 landscape): a famous scene plays with its own sound and
  word-timed kinetic captions beside the speaker, the song creeping underneath; on the frame after the last
  line the song's drop hits and a short montage of the character's iconic moments cuts on the beat; a title
  stamp on the last shot.
- **storyline** (locoprezident43, NBA, 9:16): a hook title, then a story told in clips with their own game /
  mic'd-up / press audio over a soft song, each clip cropped to a 4:5 window over a blurred copy of itself,
  quote captions (yellow, outlined), red labels ("IGNORES LAMELO"), green stat counters ("52 PTS"), warm
  flash hits on the turns, slow motion on reactions.

The spec (`<project>/story/<name>.json`) is curated by eye like a remake spec: source spans in seconds. Code
owns every frame: spans become integer frames once, here; montage cuts land on the song's measured beats after
its drop; captions come from word-timed transcripts. Same spec -> same plan.
"""

from __future__ import annotations

import json
import logging
import math
import shutil
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from .config import get_settings
from .edl import (
    AudioMix,
    AudioTrack,
    Card,
    Clip,
    ClipSource,
    DialoguePiece,
    EditPlan,
    Impact,
    Keyframe,
    Look,
    MusicPiece,
    PlanMeta,
    TextOverlay,
    Track,
    Transition,
    Word,
)
from .media import probe_audio
from .styles import load_style

log = logging.getLogger(__name__)

FPS = 30
BLACK = "@black"  # a shot `src` that is plain black (a montage breath on a bass gap)
TAGS_OFF = True  # no-tag-watermark rule (2026-11-30): an end_text handle ("@laserboat") is dropped for now


class Label(BaseModel):
    """A text over one shot: quote (yellow, outlined), label (red caps), stat (green caps), title (white)."""

    text: str
    # accent: the spec's caption font, case and shadow in its emph colour (p4pulya: the stuttered first word in
    # red serif caps over the quick shots, the same look as the card that follows)
    kind: Literal["quote", "label", "stat", "title", "narration", "accent"] = "label"
    at: float = 0.0  # seconds into the shot (output time)
    dur: float | None = None  # seconds; None = to the end of the shot
    # TextOverlay fields over the kind's look (font_family, size, fill, y, x, strobe, blend, tracking, box...): the
    # inbox-1129 poster titles (Gojo's epithet list in a tall serif, a name filling the frame, a strobed word)
    style: dict[str, Any] = Field(default_factory=dict)


class CardSpec(BaseModel):
    """A designed card over one shot (edl.Card, remotion/src/Cards.tsx): the homa_dsp motivation cards
    (definition, toggle, branch, highlight, strike, stack, chat, pin, statement, flash) and the isaac3or overlays
    (dictionary, symbol, evidence). A montage shot of "@black" with one card is a card beat. kind "sketch" makes a
    pencil sketch (sketch.py) of `from_src` at `t` (window around sx, sy; zoom; aspect w/h) and pops it in as an
    image card (small, then filling the frame)."""

    kind: Literal["definition", "toggle", "branch", "highlight", "strike", "stack", "chat", "pin", "statement",
                  "image", "flash", "dictionary", "symbol", "evidence", "sketch", "rank"]
    at: float = 0.0  # seconds into the shot (output time)
    dur: float | None = None  # seconds; None = to the end of the shot
    text: str = ""
    sub: str = ""
    note: str = ""
    lines: list[str] = Field(default_factory=list)
    bg: str = ""
    color: str = ""
    accent: str = ""
    path: str = ""  # image: a still relative to the project dir
    enter: Literal["", "blur", "pop", "fade", "none"] = ""
    exit: Literal["", "zoom", "blur", "fade", "none"] = ""
    x: float = 0.0
    y: float = 0.0
    scale: float = 0.0
    opacity: float = 0.0
    blend: str = ""
    params: dict[str, float | str] = Field(default_factory=dict)
    # sketch
    from_src: str = ""
    t: float = 0.0
    sx: float = 0.5
    sy: float = 0.5
    zoom: float = 1.0
    aspect: float = 0.75
    strength: float = 1.0


class Shot(BaseModel):
    src: str  # path relative to the project dir, or "@black"
    start: float  # seconds in the source
    # "black": the screen is black while the shot's own sound and captions play (the realizedsanth switch-up
    # card: the taunt line read word by word on black between the bait and the drop)
    picture: Literal["source", "black"] = "source"
    end: float | None = None  # story shots: source end; montage shots may give `beats` instead
    beats: float | None = None  # montage: length in beats of the song (default spec.montage_beats)
    speed: float = 1.0  # < 1 = slow motion (optical-flow in-betweens in cliprender)
    audio: bool = False  # play the source's own sound (dialogue, mic'd up, crowd)
    gain_db: float = 0.0
    duck_db: float | None = None  # music level change while this shot's audio plays (None = spec.duck_db)
    # seconds over which the shot's own sound fades in / out under the song (a crowd roar or a commentary call
    # that should swell in, not switch on); 0 = a cut with only anti-click edges
    audio_fade_in: float = 0.0
    audio_fade_out: float = 0.0
    voice_only: bool = False  # strip the source's music bed under the voice
    captions: bool = False  # word-timed captions of the shot's speech
    # tighten [start, end] to the speech inside it: cut in the quiet just before the first word and just after the
    # last word's decay (soundbites.clean_span, measured on the source audio)
    fit_words: bool = False
    lead: float | None = None  # fit_words: seconds kept before the first word (None = its measured onset)
    tail: float | None = None  # fit_words: seconds kept after the last word (None = its measured decay); a lead /
    # tail never reaches into a neighbouring word (the user, 2026-11-29: cuts clipped half of the next word)
    # caption words to colour (case-insensitive, no punctuation). None = the line's punch phrase, picked by
    # ai/emphasis.heuristic ("you will CONQUER DEATH": the user, 2026-11-29, for all edits); [] = none
    emph: list[str] | None = None
    skip_words: list[str] = Field(default_factory=list)  # transcript words to leave out of the captions
    fix_words: dict[str, str] = Field(default_factory=dict)  # transcript corrections ("Neville" for "Novel")
    # presser exchange (gth_editzz KD ref): the reporter's question in one colour behind a "Reporter-" tag, the
    # player's answer in the caption colour, the bar in red. None = spec.captions.color; the prefix shows with the
    # shot's first word.
    caption_color: str | None = None
    caption_prefix: str = ""
    # this shot's caption height (fraction of the frame), over spec.captions.y: a 16:9 outro line said over a face
    # sits low (0.82) while the switch-up card on black stays centred (infinity-war: "You should have gone for the
    # head" sat on Thanos's chin at 0.5)
    caption_y: float | None = None
    labels: list[Label] = Field(default_factory=list)
    cards: list[CardSpec] = Field(default_factory=list)  # designed cards over this shot (a card beat: "@black")
    x: float = 0.5  # subject centre (crop)
    y: float = 0.5
    zoom: float = 1.0  # > 1 = punched in (crop tightened); with zoom_to, a push
    zoom_to: float | None = None
    fx: Literal["", "flash", "warm", "punch", "shake"] = ""  # a hit on this shot's first frame
    track: bool = True  # vertical canvas: the 9:16 window follows the subject (False = static crop at x, y)
    # with track False: the hand-checked window stays at x, y (no re-centring on a face, no switch to following).
    # Two-person shots (a father holding his son) always "cut a face" for the detector, and the re-centre moved
    # the window onto one of them (redmond: Jim alone, Derek cut out, the rings bug in the corner)
    keep_x: bool = False
    # False: the followed window stays at the widest 9:16 crop (zoom 1) and only pans; the tracker's face zoom is
    # dropped (brunson-yes-sir: broadcast NBA shots jumped between 1.0 and 1.22 zoom, "weird zooms")
    track_zoom: bool = True
    crop_bottom: float | None = None  # overrides spec.crop_bottom for this shot
    area: list[int] | None = None  # vertical: picture [x, y, w, h] px inside baked-in bars (None = detected)
    # a deliberate close-up accent: the framing check (tracking.framing_problems) leaves this shot alone
    close_ok: bool = False
    # the montage in-point and span were checked on frames: keep them as written, never moved or slowed by
    # snap_into_shot. Its cut finder reads blaster strobes and lit smoke as cuts and misses dark-to-dark cuts
    # (rogue-one's hallway, 2026-12-03: it moved 'Help us!' a second early and slowed Vader's close-up into it)
    keep_start: bool = False
    # this shot's own grade on top of the style's (multipliers, None = as the style): saturate 0 = black and white
    # (the Quincy Hall reference turns mono the moment he crosses the line), contrast/brightness crush a shot to
    # silhouettes (the Kirishima reference)
    saturate: float | None = None
    contrast: float | None = None
    brightness: float | None = None


class Phrase(BaseModel):
    """One line of on-screen narration (the ca.editz "text over music" format): no voice, the story is read."""
    text: str
    dur: float | None = None  # seconds on screen; None = reading time (narration_secs)
    hold: float = 0.0  # extra seconds after it (a beat of silence before the next line)


class Voiceover(BaseModel):
    """Sound laid on the timeline independent of the cuts: a narrator's track (the story read aloud under its
    narration lines), or a span of a clip's own sound that keeps playing while the picture cuts away."""
    path: str  # audio or video file, relative to the project dir
    at: float = 0.0  # timeline seconds
    start: float = 0.0  # seconds in the source
    end: float | None = None  # seconds in the source; None = to its end
    gain_db: float = 0.0
    duck_db: float | None = None  # music level change while it plays (None = spec.duck_db)
    voice_only: bool = False  # strip the source's music bed (voice.isolated_voice)
    reverb: float = 0.0  # 0..1 wet; its tail rings on after the words, so a cut-off last word settles


class Song(BaseModel):
    path: str
    drop: float | None = None  # seconds in the song that land on the first montage frame
    start: float = 0.0  # without a drop: seconds in the song at timeline frame 0
    # "under": the song creeps in under the story; "drop": silent until the first montage frame, where it hits
    # at full level (after a bait song cut off by a black card)
    enter: Literal["under", "drop"] = "under"
    gain_db: float = 0.0
    fade_out: float = 1.5  # seconds (1.0 read as a hard cutoff to the AI reviewer)
    # "phrase": the last montage shot moves so the edit ends on the song's break or a phrase line (phrase_end);
    # "as_cut": the montage ends where its beats add up
    end: Literal["phrase", "as_cut"] = "phrase"
    # "outro": the song stops dead on the outro's first frame and the outro plays on its own sound alone (leon,
    # 2026-12-03: Stansfield's shot in the corridor kills the song, then 'This is... from... Mathilda.' over the
    # film's sound). bed_level leaves a silent song silent, so the outro's lines don't pull it back in
    until: Literal["end", "outro"] = "end"
    # False: never lift the song's quiet opening (introflow.bed_lift). Long-take edits whose only source sound is a
    # crowd / commentary swell at the payoff keep the song's own build into the drop (eddie-hall: Power's 12 dB rise
    # would have been flattened by a 10 dB lift meant for a talking intro)
    lift: bool = True
    # False: no reverse swell into the drop. With no talking intro it is a sound effect out of nowhere (coraline-eyes-
    # covered-in-ink-and-bleach, loved 2026-12-20: "no need for weird transitoin soound in middl rest fine")
    swell: bool = True
    # the song's real tempo when the beat tracker misreads it (Immigrant Song's gallop read as 75 BPM, really 112.5):
    # the montage grid is re-tracked at it (audio.beats_at_tempo)
    bpm: float | None = None
    # "strict": the montage grid is drop + k * 60 / bpm (audio.strict_beats) instead of the re-tracked one, for a
    # steady song whose tracked grid slips in a fill (Arcane (slowed), 2026-12-03: half a beat off after it). Needs
    # bpm and drop, both measured on the kicks
    grid: Literal["tracked", "strict"] = "tracked"
    # the scene / event this song is actually heard in (the Joker stairs: Rock and Roll Part 2). Only that lets a
    # hard-no song (classic rock, oldies, novelty...) or a title pun on the topic under an edit (user rule
    # trending-tiktok-audio-only, 2026-12-02; musiccatalog.song_guard)
    scene: str = ""
    # the user's own words asking for this song ("use Toxic for Amy Dunne"): only that lets a new edit use a song
    # that is not a trending TikTok sound (2+ edit accounts post with it now) or one the user liked in an edit
    # (2026-12-02: "just use what's trending on tiktok no need to be experimental there")
    asked: str = ""


class MusicCue(BaseModel):
    """A second song on the timeline: the bait (realizedsanth: two seconds of "wassup beijing" under the rival,
    cut dead before the card, then the real song's drop)."""
    path: str
    at: float = 0.0  # timeline seconds
    start: float = 0.0  # seconds in the song
    end: float  # seconds in the song (the hard cut)
    gain_db: float = 0.0
    fade_out: float = 0.0  # seconds; 0 = a dead stop


class CaptionStyle(BaseModel):
    font_family: str = "Poppins"
    color: str = "#ffffff"
    emph_color: str = "#ffd34d"
    weight: int = 800
    size: float = 0.0
    y: float = 0.62
    case: Literal["", "upper", "lower", "as_is"] = "upper"
    shadow: Literal["", "none", "soft", "lift", "glow", "thin", "outline", "halo"] = "soft"
    phrase: bool = False
    italic: bool = False
    max_words: int = 0  # words shown at once (0 = groups of up to 3; 1 = one word at a time, the p4pulya card)
    box: str = ""  # opaque colour behind a caption that grows word by word


class StorySpec(BaseModel):
    name: str
    topic: str
    style: str  # look preset (grade, impacts, text)
    # vertical = the full 9:16 screen (user rule 2026-11-28: always fill it, never a band inside 9:16); the 9:16
    # window follows each shot's subject (tracking.subject_track). landscape = a true 1920x1080 edit, which
    # TikTok plays with its "full screen" button (user ask 2026-11-29, realizedsanth reference); films with
    # baked-in cinema bars are zoomed to fill the 16:9 frame. vertical_band is kept only for comparison.
    canvas: Literal["vertical", "landscape", "vertical_band"] = "vertical"
    crop_bottom: float | None = None  # vertical: every crop ends above this line (a broadcast scorebug), 0-1
    band: float = 0.703  # vertical_band: the window's share of the height (0.703 = 4:5)
    hook: str = ""  # title over the opening (storyline format)
    hook_s: float = 2.6
    hook_y: float = 0.30
    hook_size: float = 0.0  # px; 0 = automatic fit
    label_y: float | None = None  # labels' vertical centre (None = captions.y); vertical_band: ~0.92 = the blur under the window
    label_size: float = 0.0  # px; 0 = automatic fit
    song: Song
    bait: list[MusicCue] = Field(default_factory=list)  # other songs placed by time (an intro's bait song)
    duck_db: float = -12.0  # music under source audio
    # master loudness (None = the style's audio.target_lufs): a quieter master leaves the limiter room for a drop that
    # must beat a shouted intro (a dynamic 1980s song under "No! No! No!" stays held down at -9)
    target_lufs: float | None = None
    story: list[Shot] = Field(default_factory=list)
    montage: list[Shot] = Field(default_factory=list)
    montage_beats: float = 2.0
    # shots after the montage at their own length (a closing line with its own sound and captions over the
    # song, ducked: the amusadagreat political edits end on the candidate's last line)
    outro: list[Shot] = Field(default_factory=list)
    flash_every: int = 0  # montage: a flash on every n-th cut (0 = only shots with fx)
    captions: CaptionStyle = Field(default_factory=CaptionStyle)
    # designed caption cards (captiondesign.py): "franz" = the user's "franz captions" (caption_styles/franz.json):
    # the spoken captions restyled as cards (emphasis, face, colour, place chosen per card); lyric_captions also
    # puts the song's words on screen (Whisper transcript), giant punch words on the beat
    caption_style: str = ""
    lyric_captions: bool = False
    narration: list[Phrase] = Field(default_factory=list)  # read-only story text, back to back from frame 0
    narration_y: float = 0.78
    narration_size: float = 0.0  # px; 0 = automatic fit
    narration_quotes: bool = True  # wrap each line in curly quotes (the reference's look)
    voiceover: list[Voiceover] = Field(default_factory=list)  # a narrator / a quote heard over other shots
    # True: voiceover and bait `at` times were worked out from the story shots' written lengths (end - start);
    # the planner moves each to where that moment landed once word edges and the landing's settle changed those
    # lengths (retime_at). the-northman / the-revenant, 2026-12-03: the story grew 0.45 / 0.57 s, so each
    # voiceover ran that far ahead of the shot captioned for it and the song's breath into the drop stopped short
    # of the crash. False: `at` is plan time, as written
    retime: bool = False
    end_text: str = ""  # stamp over the last shot (franchise / topic word)
    end_text_s: float = 1.6
    end_font: str = ""
    end_color: str = ""
    seed: int = 1
    notes: str = ""


# ------------------------------------------------------------------------------------------- helpers ----

def to_frames(t: float) -> int:
    return int(round(t * FPS))


CONTEXT_S = 1.0  # seconds transcribed either side of a spoken span (its neighbouring words)
SLIVER_S = 0.1  # a word-edge start this close before a source camera cut snaps to the cut (no 1-3 f flash)
SNAP_S = 0.02  # ... landing this far after it, inside the new shot
TALK_APART_S = 2.0  # less non-talking picture than this between two talking clips = back to back


def talks(shot: Shot) -> bool:
    """A talking shot: it plays its own speech (sound on, with captions, voice isolation or a word fit). Game /
    crowd sound without captions is not talking."""
    return shot.audio and (shot.captions or shot.voice_only or shot.fit_words)


def back_to_back_talkers(spec: StorySpec) -> list[tuple[str, str]]:
    """Pairs of talking clips from different sources that follow each other in the story (before the drop) with
    less than TALK_APART_S of non-talking picture between them. Consecutive shots of one source are one clip
    (a speech cut tight). User rule 2026-11-29: "dont like two back to back intro talking clips even if some
    relevance"; a second talking clip can come later, in the middle, after the first."""
    out: list[tuple[str, str]] = []
    last: str | None = None
    apart = 0.0
    for shot in spec.story:
        if talks(shot):
            if last is not None and shot.src != last and apart < TALK_APART_S:
                out.append((last, shot.src))
            last, apart = shot.src, 0.0
        elif last is not None:
            apart += max(0.0, ((shot.end if shot.end is not None else shot.start) - shot.start) / shot.speed)
    return out


def check_talking_intro(spec: StorySpec) -> None:
    pairs = back_to_back_talkers(spec)
    if pairs:
        a, b = pairs[0]
        raise ValueError(
            f"{spec.name}: talking clips back to back in the story: {Path(a).stem} then {Path(b).stem}. The user "
            "(2026-11-29) does not like two talking intro clips back to back, even related ones. Open on ONE "
            "talking clip; a second can come later, in the middle: after the drop (a montage shot with audio + "
            "captions and its own `beats`, or a voiceover over the montage), in the outro, or after at least "
            f"{TALK_APART_S:.0f} s of other footage.")


def check_song(spec: StorySpec, project: Path, notes: list[str]) -> None:
    """Trending TikTok audios only (user rule trending-tiktok-audio-only, 2026-12-02: most of 60 edits came back
    "wrong song"; then "just use what's trending on tiktok no need to be experimental there"): refuse a hard-no
    song or a title pun on the project's subject unless song.scene says the song is heard in that scene, and a song
    that is not trending (or liked by the user in an edit) unless song.asked holds the user's words or this spec
    was rendered before (a rerender keeps its song); note the song's TikTok tier and the user's verdicts on it."""
    from .musiccatalog import song_guard

    refuse, said = song_guard(spec.song.path, scene=spec.song.scene, topic=project.name, name=spec.name,
                              asked=spec.song.asked)
    notes.extend(said)
    if refuse:
        raise ValueError(f"{spec.name}: " + " ".join(refuse))


def beat_time(grid: list[float], k: float) -> float | None:
    """Seconds of beat `k` of the grid; fractional beats interpolate between their neighbours (k = 1.5 is the
    off-beat 8th: UK drill's 3-3-2 bass, which the realizedsanth reference cuts on every 1.5 beats). None past
    the last beat."""
    i = int(k + 1e-6)
    f = k - i
    if i >= len(grid) or (f > 1e-6 and i + 1 >= len(grid)):
        return None
    return grid[i] if f <= 1e-6 else grid[i] + f * (grid[i + 1] - grid[i])


PHRASE_SHIFT_BEATS = 4  # the most the last montage shot is lengthened to reach the music's end
LAST_SHOT_MAX_S = 4.0  # ... and never past this (unless it was planned longer): a long final hold reads as a stall


def phrase_end(beats: list[float], grid: list[float], energy) -> tuple[list[float], str]:
    """Montage beats with the last shot lengthened or shortened so the edit ends where the music does, not
    mid-phrase. The AI reviewer marked 33 of 70 edits for a song cut off at the end (Askeladd, Levi: "hard cutoff
    of music and vocal line at the very end", "no fade or tail ringout"): the montage stopped wherever its beats
    added up (22.5 beats after the drop). The end moves to the best integer beat counted from the drop, at most
    PHRASE_SHIFT_BEATS later and never leaving the last shot under one beat: the song's own break first (its energy
    falls away right after that beat: the phrase finishes, the music pauses), then a 16-beat phrase line, then 8,
    then a bar; each beat moved costs a little, so an end already on a break or a phrase line stays. `energy` is
    an AudioAnalysis (mean_energy(start, end))."""
    k = sum(beats)
    last = beats[-1]
    t_last = beat_time(grid, k - last)
    if len(grid) < 2 or t_last is None:
        return beats, ""

    def is_break(j: int) -> bool:
        tb, tj, ta = beat_time(grid, j - 1), beat_time(grid, j), beat_time(grid, j + 0.5)
        if tb is None or tj is None or ta is None:
            return False
        before = energy.mean_energy(tb, tj)
        return before > 0 and energy.mean_energy(tj, ta) < 0.6 * before

    def line(j: int) -> int:
        return next((n for n in (16, 8, 4) if j % n == 0), 0)

    def score(j: int) -> float:
        return 3.0 * is_break(j) + {16: 2.0, 8: 1.0, 4: 0.5, 0: 0.0}[line(j)] - 0.15 * abs(j - k)

    t_planned = beat_time(grid, k)
    longest = max(LAST_SHOT_MAX_S, (t_planned - t_last) if t_planned is not None else 0.0)
    cands = [j for j in range(max(1, math.ceil(k - last + 1 - 1e-6)), math.floor(k + PHRASE_SHIFT_BEATS + 1e-6) + 1)
             if (tj := beat_time(grid, j)) is not None and tj - t_last <= longest + 1e-6]
    if not cands:
        return beats, ""
    best = max(cands, key=lambda j: (score(j), -abs(j - k)))
    if abs(best - k) < 1e-6:
        return beats, ""
    new_last = round(last + best - k, 4)
    why = "the song's own break" if is_break(best) else (f"a {line(best)}-beat line" if line(best) else "a beat")
    return [*beats[:-1], new_last], (f"montage ends on beat {best} after the drop ({why}), not mid-phrase: last shot "
                                     f"{last:g} -> {new_last:g} beats")


def narration_secs(text: str) -> float:
    """Reading time of one narration line: 0.5 s + 0.24 s a word, clamped to 1.0-2.4 s (the
    reference holds 2-5 word fragments for 1.0-2.0 s)."""
    n = len(text.split())
    return min(2.4, max(1.0, 0.5 + 0.24 * n))


def narration_frames(spec: StorySpec) -> list[tuple[int, int, str]]:
    """[(from_frame, frames, text)] of the narration, back to back from frame 0."""
    out, at = [], 0
    for ph in spec.narration:
        n = max(6, to_frames(ph.dur if ph.dur is not None else narration_secs(ph.text)))
        text = f"\u201c{ph.text}\u201d" if spec.narration_quotes else ph.text
        out.append((at, n, text))
        at += n + to_frames(ph.hold)
    return out


def _norm(w: str) -> str:
    return "".join(ch for ch in w.lower() if ch.isalnum() or ch == "'")


def spoken(src: Path, start: float, end: float, cache: Path) -> list:
    """Whisper words of the spec span [start, end] of `src` (transcribed with CONTEXT_S either side, cached: the
    neighbouring words bound the cut, see soundbites.clean_span). One transcript per spec span serves both
    fit_words and the captions, so they always agree."""
    from .transcribe import transcribe

    return list(transcribe(src, cache_dir=cache, start=max(0.0, start - CONTEXT_S), end=end + CONTEXT_S).words)


def _inside(w, start: float, end: float) -> bool:
    """A word belongs to [start, end) when its midpoint does (whisper can clamp a first word's start to the
    transcribed span's start, so start alone is unreliable)."""
    return start <= (w.start + w.end) / 2 < end


def fix_word_clashes(spec: StorySpec) -> list[str]:
    """fix_words keys are matched normalised, so "god" and "god?" are one key and the later silently wins
    (malinin-quad-god: {"god": "God", "god?": "God?"} captioned "the Quad God? status."). A plan note per clash."""
    out = []
    for sec in ("story", "montage", "outro"):
        for i, shot in enumerate(getattr(spec, sec, None) or []):
            seen: dict[str, tuple[str, str]] = {}
            for k, v in shot.fix_words.items():
                n = _norm(k.rsplit("@", 1)[0]) + ("@" + k.rsplit("@", 1)[1] if "@" in k else "")
                if n in seen and seen[n][1] != v:
                    out.append(f"fix_words clash: {sec} {i + 1} {Path(shot.src).stem}: '{seen[n][0]}' and '{k}' are "
                               f"the same word ('{n}'), so every one becomes '{v}'; keep one key (or use word@time)")
                seen[n] = (k, v)
    return out


def caption_words(words: list, start: float, end: float, speed: float, at: int, shot: Shot) -> list[Word]:
    """Words of [start, end) -> timeline frames (offset `at`), corrected and emphasised."""
    skip = {_norm(w) for w in shot.skip_words}
    fixes = {_norm(k): v for k, v in shot.fix_words.items() if "@" not in k}
    # "word@12.34" fixes only the word whisper put at that time (as the plan notes print it), for a word said
    # more than once: senna's "you no longer racing driver" needs "no@50.56" -> "are no", the other "no" kept
    timed = [(_norm(k.rsplit("@", 1)[0]), float(k.rsplit("@", 1)[1]), v) for k, v in shot.fix_words.items()
             if "@" in k]
    emph = {_norm(w) for w in shot.emph or []}
    out: list[Word] = []
    for w in words:
        if not _inside(w, start, end):
            continue
        n = _norm(w.text)
        if not n or n in skip:
            continue
        hit = [v for k, t, v in timed if k == n and abs(t - w.start) < 0.03]
        text = hit[0] if hit else fixes.get(n, w.text.strip())
        if not text.strip():  # a fix to "" drops a word whisper invented ("the@37.22": "")
            continue
        f = at + to_frames((max(w.start, start) - start) / speed)
        out.append(Word(text=text, frame=f, emph=_norm(text) in emph or n in emph))
    # a multi-word entry ("you're a crook", "CONQUER DEATH") colours that run of words where it is said in order;
    # matched as a whole set member it never hit, so phrase emphasis was silently dropped (ossoff, 2026-11-30)
    phrases = [[_norm(t) for t in p.split() if _norm(t)] for p in shot.emph or [] if len(p.split()) > 1]
    if phrases and out:
        toks = [_norm(w.text) for w in out]
        hits = set()
        for ph in phrases:
            for i in range(len(toks) - len(ph) + 1):
                if toks[i:i + len(ph)] == ph:
                    hits.update(range(i, i + len(ph)))
        out = [w.model_copy(update={"emph": True}) if i in hits else w for i, w in enumerate(out)]
    if shot.emph is None and out:
        from .ai.emphasis import heuristic

        lift = {_norm(w) for w in heuristic(" ".join(w.text for w in out))}
        out = [w.model_copy(update={"emph": _norm(w.text) in lift}) for w in out]
    return out


def settle_limit(cuts: list[float], end: float, duration: float) -> float:
    """Latest source time the intro's settled picture may run to: a frame before the first camera cut at or after
    `end`, else the source's last frame. A cut within half a frame of `end` counts (miliband-hell-yes: the end sat
    at 91.75 against a cut at 91.77, the old `> end + 0.02` test let it pass, and the settle ran 0.4 s into
    Channel 4's end card)."""
    limit = duration - 1.0 / FPS
    nxt = [c for c in cuts if c > end - 0.5 / FPS]
    if nxt:
        limit = min(limit, min(nxt) - 1.0 / FPS)
    return limit


CUT_SCAN_FPS = 30  # source_cuts samples every source at this fixed rate, so frame i is at t0 + i / CUT_SCAN_FPS


def source_cuts(src: str, t0: float, t1: float) -> list[float]:
    """Hard cuts of `src` inside [t0, t1] (source seconds): mean grey frame difference at 160x90 well above
    its local level. Used to keep a montage shot inside one camera shot. Frames are resampled to a fixed rate
    so their times are exact even when the window runs past the end of the file (the decoded length was once
    taken to fill the whole window: a shot near the end of denji-type-boys-iris-out's fight file, 150.07 s long,
    saw its cuts drift up to 1.5 s late and was moved across the real cut it was meant to avoid) or the source
    is variable frame rate."""
    import subprocess

    import numpy as np

    W, H = 160, 90
    t0 = max(0.0, t0)
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", src,
                          "-vf", f"fps={CUT_SCAN_FPS},scale={W}:{H},format=gray", "-f", "rawvideo", "-threads", "2",
                          "-"], capture_output=True).stdout
    n = len(raw) // (W * H)
    if n < 3:
        return []
    fr = np.frombuffer(raw[: n * W * H], np.uint8).reshape(n, H, W).astype(np.float32)
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    rate = CUT_SCAN_FPS
    floor = max(18.0, 4.0 * (np.median(d) + 1e-3))

    def around(i: int, j: int) -> float:  # the largest difference in the 3 frames before i and after j
        return max(d[max(0, i - 3):i].max(initial=0), d[j + 1:j + 4].max(initial=0))

    found = [i for i in range(len(d)) if d[i] > floor and d[i] > 2.0 * around(i, i)]
    # a cut through one blended frame (a 1-frame dissolve in the source) splits its change over two differences,
    # neither twice its neighbour, so it went unseen: their sum is the cut, timed at the blend frame (ichigo-
    # substitute-soul-reaper-capo: the intro's settle ran 4 frames into the pink name card that opens at 54.07 s,
    # which the montage showed again later). Judged against the neighbouring pairs, not single differences: a 50 fps
    # handheld shot scanned at 30 fps differs in a steady high-high-low rhythm that a pair alone mistook for cuts
    def pairs_around(i: int) -> float:
        js = [*range(max(0, i - 4), i - 1), *range(i + 2, min(len(d) - 1, i + 5))]
        return max((d[j] + d[j + 1] for j in js), default=0.0)

    for i in range(len(d) - 1):
        p = d[i] + d[i + 1]
        if (p > floor and min(d[i], d[i + 1]) > 0.2 * p and p > 2.0 * pairs_around(i)
                and not any(abs(c - i) <= 1 for c in found)):
            found.append(i)
    return [t0 + (i + 1) / rate for i in sorted(found)]


def snap_into_shot(src: str, start: float, need: float, *, min_speed: float = 0.6) -> tuple[float, float, str]:
    """(start, speed, note): move `start` so [start, start + need] holds no source cut, staying in the camera
    shot that contains the original start; a shot shorter than `need` is slowed down (not below min_speed)."""
    cuts = source_cuts(src, start - 3.0, start + need + 3.0)
    # the file's start is a boundary too: with no cut found before a shot near 0 s the span was moved to a
    # negative in-point (lamine-yamal 2.00 -> -0.68 s, 2026-11-29)
    prev = max([c for c in cuts if c <= start + 0.02], default=start - 3.0)
    nxt = min([c for c in cuts if c > start + 0.02], default=start + need + 3.0)
    pad = 1.5 / FPS
    lo, hi = max(0.0, prev + pad), nxt - pad
    # a start just after a cut moves up to lo, and the span is measured from there: measured from the start, a
    # start 0.03 s past a cut was moved 0.04 s later and ran 2 frames past the next cut (braveheart's 0.4 s 'NOW!')
    if hi - max(start, lo) >= need:
        return max(start, lo), 1.0, ""
    if hi - lo >= need:
        return hi - need, 1.0, f"moved {start:.2f}->{hi - need:.2f}s to stay in one shot"
    sp = (hi - lo) / need
    if sp >= min_speed:
        return lo, sp, f"shot is {hi - lo:.2f}s for {need:.2f}s; slowed to {sp:.2f}x"
    return start, 1.0, f"shot at {start:.2f}s is only {hi - lo:.2f}s; a cut stays inside"


LABEL_LOOK = {
    "quote": dict(color="#ffe53b", font_family="Poppins", weight=800, case="upper", shadow="outline"),
    "label": dict(color="#ff2b2b", font_family="Poppins", weight=800, case="upper", shadow="outline"),
    "stat": dict(color="#3dff4a", font_family="Poppins", weight=800, case="upper", shadow="outline"),
    "title": dict(color="#ffffff", font_family="Poppins", weight=700, case="as_is", shadow="outline"),
    "narration": dict(color="#ffffff", font_family="Anton", weight=400, case="as_is", shadow="outline"),
}


# ------------------------------------------------------------------------------------------- plan ----

SEAM_S = 0.1  # neighbouring shots of one source this close (source seconds) play as one continuous take


def seams(shots: list[Shot], i: int) -> tuple[bool, bool]:
    """Whether shot i's start / end joins its neighbour frame to frame: the same source, picture and speed, the
    next one starting where this one ends (a talking clip split on its camera cuts for a new crop each)."""
    def joined(a: Shot, b: Shot) -> bool:
        return (a.src == b.src and a.src != BLACK and a.audio and b.audio and a.speed == b.speed == 1.0
                and a.end is not None and abs(b.start - a.end) <= SEAM_S)
    return (i > 0 and joined(shots[i - 1], shots[i]), i + 1 < len(shots) and joined(shots[i], shots[i + 1]))


def retime_at(t: float, written: list[float], placed: list[tuple[int, int, float]], fps: int = FPS) -> float:
    """Spec time `t`, worked out from the story shots' written lengths (`written`, output seconds each), -> plan
    time, given where each story shot was placed (`placed`: start frame, frames, seconds of source the word edges
    added in front of its written start). Inside story shot i, t keeps its offset from that shot's start (plus that
    lead, so it stays on the same moment of the source), clamped to the shot; past the story it keeps its offset
    from the story's end."""
    if not written or len(written) != len(placed):
        return t
    starts = [0.0]
    for w in written:
        starts.append(starts[-1] + w)
    if t >= starts[-1] - 1e-6:
        f, n, _ = placed[-1]
        return (f + n) / fps + (t - starts[-1])
    i = max(0, min(len(written) - 1, sum(1 for s in starts[1:-1] if s <= t + 1e-6)))
    f, n, lead = placed[i]
    return min(max(f / fps + (t - starts[i]) + lead, f / fps), (f + n) / fps)


def _looks_alike(src: str, a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Whether two spans of `src` show the same framing: the best edge-layout correlation between span a's middle
    and end frames and span b's start and middle frames reaches scenes.SAME_SHOT_CORR."""
    import cv2

    from .scenes import SAME_SHOT_CORR, _structure

    cap = cv2.VideoCapture(src)
    try:
        def sig(t: float):
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000.0)
            ok, frame = cap.read()
            return _structure(frame) if ok else None

        sa = [x for x in (sig((a[0] + a[1]) / 2), sig(a[1] - 0.05)) if x is not None]
        sb = [x for x in (sig(b[0] + 0.05), sig((b[0] + b[1]) / 2)) if x is not None]
        return any(float(x @ y) >= SAME_SHOT_CORR for x in sa for y in sb)
    finally:
        cap.release()


def repeated_takes(uses: list[tuple[str, str, float, float, int]], max_gap: float = 180.0) -> list[str]:
    """Notes for clips that show one camera take twice (user rule, jensen-fall-and-return: different segments of one
    shot are the same clip to the eye). `uses`: (label, source path, start, end, timeline order) per placed clip.
    Spans of a source are checked in source order: two neighbours with no hard cut between them are one take,
    except a take split frame to frame for a new crop and played straight through (consecutive on the timeline).
    A take only counts as repeated when the two spans also look alike (edge-layout correlation of their frames at
    scenes.SAME_SHOT_CORR, the test for "same framing"): a long follow-camera take that moved on to another picture,
    or a soft cut source_cuts misses, is not the same clip to the eye."""
    out: list[str] = []
    by: dict[str, list[tuple[float, float, str, int]]] = {}
    for label, src, a, b, k in uses:
        by.setdefault(src, []).append((a, b, label, k))
    for src, spans in by.items():
        spans.sort()
        for (a0, b0, n0, k0), (a1, b1, n1, k1) in zip(spans, spans[1:], strict=False):
            if a1 < b0 - SEAM_S:
                out.append(f"repeat: {n0} {a0:.2f}-{b0:.2f}s and {a1:.2f}-{b1:.2f}s overlap (the same frames twice)")
            elif a1 - b0 <= SEAM_S:
                if abs(k1 - k0) != 1:
                    out.append(f"repeat: {n0} {a0:.2f}-{b0:.2f}s and {a1:.2f}-{b1:.2f}s are one continuous take, "
                               f"placed apart; show one camera take once")
            elif a1 - b0 <= max_gap and not source_cuts(src, b0, a1) and _looks_alike(src, (a0, b0), (a1, b1)):
                out.append(f"repeat: {n0} {a0:.2f}s and {a1:.2f}s are one camera take (no cut between {b0:.2f} "
                           f"and {a1:.2f}s); show one camera take once")
    return out


def make_card(cd: CardSpec, at: int, n: int, project: Path, cache: Path) -> Card:
    """A story CardSpec -> edl.Card at timeline frame `at` for `n` frames (a sketch is drawn here, cached)."""
    fields = cd.model_dump(include={"text", "sub", "note", "lines", "bg", "color", "accent", "enter", "exit", "x",
                                    "y", "scale", "opacity", "blend", "params"})
    if cd.kind == "sketch":
        from .sketch import sketch_still

        png = sketch_still((project / cd.from_src).resolve(), cd.t, cache / "sketch", cx=cd.sx, cy=cd.sy,
                           zoom=cd.zoom, aspect=cd.aspect, strength=cd.strength)
        return Card(kind="image", from_frame=at, duration_frames=n, path=str(png), src=f"cards/{png.name}",
                    **fields)
    if cd.kind == "image" or cd.path:  # an image card, or a rank card's portrait
        p = (project / cd.path).resolve()
        return Card(kind=cd.kind, from_frame=at, duration_frames=n, path=str(p), src=f"cards/{p.name}", **fields)
    return Card(kind=cd.kind, from_frame=at, duration_frames=n, **fields)


def build_plan(spec: StorySpec, project: Path, cache: Path) -> EditPlan:
    from .ingest import ingest

    style = load_style(spec.style)
    W, H = (1920, 1080) if spec.canvas == "landscape" else (1080, 1920)
    icache = cache / "ingest"
    tcache = cache / "transcripts"

    def path_of(rel: str) -> tuple[Path, str]:
        if rel == BLACK:
            from .compiler import black_clip

            p = black_clip(cache / "black_1080x1920.mp4", fps=FPS)  # cropped to any canvas, still black
            return p, str(p)
        p = (project / rel).resolve()
        return p, ingest(p, icache).path

    clips: list[Clip] = []
    impacts: list[Impact] = []
    texts: list[TextOverlay] = []
    cards: list[Card] = []
    tracks: list[Track] = []
    dialogue: list[DialoguePiece] = []
    sound_only: set[int] = set()  # pieces of shots that play sound but don't talk (a gunshot, a crowd roar)
    notes: list[str] = []
    uses: list[tuple[str, str, float, float, int]] = []  # picture spans placed, for repeated_takes
    cs = spec.captions
    notes.extend(fix_word_clashes(spec))

    framing: list[str] = []  # montage shots that read over-zoomed in 9:16 (tracking.framing_problems)

    def add_clip(shot: Shot, at: int, n: int, section: str, words: list | None = None,
                 audio_end: float | None = None) -> Clip:
        orig, src = path_of(shot.src)
        need = n / FPS * shot.speed
        z0 = max(1.0, shot.zoom)
        z1 = max(1.0, shot.zoom_to if shot.zoom_to is not None else shot.zoom)
        track = []
        bottom = shot.crop_bottom if shot.crop_bottom is not None else spec.crop_bottom
        black = shot.src == BLACK or shot.picture == "black"
        pic_src, pic_start = src, shot.start
        if not black:
            uses.append((orig.stem, src, shot.start, shot.start + need, len(clips)))
        sx, sy, follow, pbox = shot.x, shot.y, shot.track, None
        st0 = None  # the subject track a static vertical window is judged on (re-centre, framing)
        if spec.canvas == "vertical" and not black and not shot.track:
            # a static 9:16 window must still hold the subject (2026-11-30: usain-bolt "clip zoom awful at start",
            # a centre crop of an interview he sat at the right of showed his knees; conor "zoom weird on some
            # clips even start", a fixed window on a handheld close-up had his face half out of frame). No x / y in
            # the spec: sit on the tracked subject. A window that still cuts the face often: follow it instead.
            from .tracking import STATIC_CUT_SHARE, crop_rect, static_cut_share, static_point, subject_track

            explicit = bool({"x", "y"} & shot.model_fields_set)
            if explicit:  # the hand-picked window's own face is the subject (a two-shot: the speaker it frames)
                from .media import probe_video

                vi = probe_video(Path(src))
                if vi.width and vi.height:
                    bx, by, bw, bh = (float(v) for v in crop_rect(vi.width, vi.height, W, H, shot.x, shot.y, z0))
                    pbox = [round(bx / vi.width, 4), round(by / vi.height, 4), round((bx + bw) / vi.width, 4),
                            round((by + bh) / vi.height, 4)]
            st0 = subject_track(src, shot.start, shot.start + need, cache_dir=cache / "tracks",
                                default_xy=(shot.x, shot.y), prefer_box=pbox)
            pt = static_point(st0)
            if pt is not None and not explicit:
                sx, sy = pt
            share = static_cut_share(st0.faces, src_w=st0.src_w, src_h=st0.src_h, cx=sx, cy=sy, zoom=z0,
                                     out_w=W, out_h=H)
            # a hand-placed window whose subject shows no face (seen from behind, a hand, an object) is kept when
            # every face found lies wholly outside it: those are bystanders, not a subject it cuts (l-lawliet's
            # "Bang!" framed L from behind with his finger gun; the task force's faces at the left of the room
            # would have moved the window onto them and out of his shot)
            outside = explicit and pbox is not None and bool(st0.faces) and all(
                (f[3] if len(f) >= 5 else f[2]) <= pbox[0] or (f[1] if len(f) >= 5 else f[0]) >= pbox[2]
                for f in st0.faces)
            if shot.keep_x:
                sx, sy = shot.x, shot.y
                if share > STATIC_CUT_SHARE:
                    notes.append(f"{orig.stem}@{shot.start:.2f}: static crop at x {shot.x:.2f} kept by keep_x (a face "
                                 f"is cut in {share:.0%} of frames)")
            elif outside and share > STATIC_CUT_SHARE:
                notes.append(f"{orig.stem}@{shot.start:.2f}: static crop at x {shot.x:.2f} kept: every face found "
                             f"is outside it (its subject shows no face)")
            elif share > STATIC_CUT_SHARE and pt is not None:
                was = share
                share = static_cut_share(st0.faces, src_w=st0.src_w, src_h=st0.src_h, cx=pt[0], cy=pt[1], zoom=z0,
                                         out_w=W, out_h=H)
                if share <= STATIC_CUT_SHARE:
                    sx, sy = pt
                    notes.append(f"{orig.stem}@{shot.start:.2f}: static crop at x {shot.x:.2f} cut the face in "
                                 f"{was:.0%} of frames; re-centred on the subject (x {sx:.2f})")
                else:
                    follow = True
                    notes.append(f"{orig.stem}@{shot.start:.2f}: a static crop cuts the face in {share:.0%} of "
                                 f"frames (it moves); the window follows the subject instead")
        if black:  # sound and captions stay the shot's own; the picture is black
            pic_src, pic_start = path_of(BLACK)[1], 0.0
        elif spec.canvas == "vertical" and follow:
            from .tracking import subject_track

            st = subject_track(src, shot.start, shot.start + need, cache_dir=cache / "tracks",
                               default_xy=(shot.x, shot.y), prefer_box=pbox)
            span = max(need, 1e-6)
            # a hand punch-in on top of the tracked crop stops at the face crop's cap (user rule: don't over-zoom)
            from .tracking import MAX_UPSCALE_FACE, max_zoom

            zcap = max_zoom(st.src_w, st.src_h, W, H, MAX_UPSCALE_FACE) if st.src_w and st.src_h else 99.0
            if not shot.track_zoom:
                st.samples = [[t, cx, cy, 1.0] for t, cx, cy, _ in st.samples]
            track = [[round(t, 4), cx, cy,
                      round(min(z * (z0 + (z1 - z0) * min(1.0, max(0.0, (t - shot.start) / span))), max(z, zcap)), 4)]
                     for t, cx, cy, z in st.samples]
            if max(z0, z1) > 1.0 and any(r[3] < z * max(z0, z1) - 1e-3 for r, (_, _, _, z) in zip(track, st.samples,
                                                                                                strict=True)):
                notes.append(f"{orig.stem}@{shot.start:.2f}: zoom {max(z0, z1):.2f} capped at {zcap:.2f} (over-zoom)")
            # films baked into 16:9 with 2.39:1 bars: keep the 9:16 window inside the picture (no black bands)
            from .tracking import active_area, fit_track_to_area

            area = tuple(shot.area) if shot.area else active_area(Path(src), shot.start, shot.start + need,
                                                                   cache_dir=cache / "tracks")
            if shot.area:
                from .tracking import area_past_picture

                past = area_past_picture(Path(src), shot.start, shot.start + need, area, cache_dir=cache / "tracks")
                if past:
                    notes.append(f"{orig.stem}@{shot.start:.2f}: {past}")
            if area is not None:
                from .media import probe_video

                vi = probe_video(Path(src))
                track, up = fit_track_to_area(track, area, vi.width, vi.height)
                if up > 2.6:
                    notes.append(f"{orig.stem}@{shot.start:.2f}: picture inside bars needs {up:.1f}x upscale")
            if section == "drop" and not shot.close_ok:
                from .tracking import framing_problems

                probs = framing_problems(st.faces, track, src_w=st.src_w, src_h=st.src_h, out_w=W, out_h=H,
                                         area=area)
                if "face_cut" in st.flags:
                    probs.append("the face is cut by the 9:16 window")
                if probs:
                    framing.append(f"{orig.stem}@{shot.start:.2f}: {'; '.join(probs)}")
        else:  # a static (or pushing) punch-in around the subject point
            area = None
            # baked-in bars (a film's 2.39:1 bars, a windowboxed clip): zoom so the picture fills the frame. Vertical
            # static shots kept them before (itachi-sorry-sasuke-this-is-it: its talking intro, a 960x540 picture in
            # a 1280x720 file, opened the edit with black bands top and bottom; user rule: full 9:16 frame)
            if spec.canvas in ("landscape", "vertical"):
                from .tracking import active_area

                area = tuple(shot.area) if shot.area else active_area(Path(src), shot.start, shot.start + need,
                                                                       cache_dir=cache / "tracks")
                if shot.area:
                    from .tracking import area_past_picture

                    past = area_past_picture(Path(src), shot.start, shot.start + need, area,
                                             cache_dir=cache / "tracks")
                    if past:
                        notes.append(f"{orig.stem}@{shot.start:.2f}: {past}")
            if z0 > 1.0 or z1 > 1.0 or area is not None:
                track = [[round(shot.start, 4), sx, sy, z0],
                         [round(shot.start + need, 4), sx, sy, z1]]
            if area is not None:
                from .media import probe_video
                from .tracking import fit_track_to_area

                vi = probe_video(Path(src))
                track, up = fit_track_to_area(track, area, vi.width, vi.height, W, H)
                if up > (1.6 if spec.canvas == "landscape" else 2.6):
                    notes.append(f"{orig.stem}@{shot.start:.2f}: picture inside bars needs {up:.1f}x upscale")
            # static windows are judged too, talking shots included (hinata-because-i-love-you: both intro shots
            # were source close-ups, her face filling the 9:16 frame and cut at the forehead, and no FRAMING
            # block was printed because only followed montage shots were checked)
            if st0 is not None and not shot.close_ok:
                from .tracking import framing_problems

                probs = framing_problems(st0.faces, track, src_w=st0.src_w, src_h=st0.src_h, out_w=W, out_h=H,
                                         area=area)
                if probs:
                    what = "" if section == "drop" else f" ({section} shot)"
                    framing.append(f"{orig.stem}@{shot.start:.2f}{what}: {'; '.join(probs)}")
        c = Clip(id=f"c{len(clips):03d}", src=f"clips/c{len(clips):03d}.mp4", from_frame=at, duration_frames=n,
                 speed=shot.speed, section=section,
                 source=ClipSource(path=pic_src, start=pic_start, duration=round(need, 4),
                                   segment_id=f"{orig.stem}@{shot.start:.2f}", subject_x=sx, subject_y=sy,
                                   track=track, layout="fill",
                                   crop_bottom=bottom if spec.canvas == "vertical" else None,
                                   band_blur=spec.band if spec.canvas == "vertical_band" else 0.0))
        clips.append(c)
        for prop in ("saturate", "contrast", "brightness"):
            v = getattr(shot, prop)
            if v is not None and abs(v - 1.0) > 1e-6:  # a clip track holds its one value over the clip's span
                tracks.append(Track(target=c.id, prop=prop, keyframes=[Keyframe(frame=at, value=round(v, 4))]))
        if shot.fx == "flash":
            impacts.append(Impact(frame=at, kind="flash", intensity=1.0, duration_frames=5))
        elif shot.fx == "warm":  # a warm light-leak hit: brightness + warm tint pulse
            impacts.append(Impact(frame=at, kind="flash", intensity=0.75, duration_frames=7))
        elif shot.fx == "punch":
            impacts.append(Impact(frame=at, kind="punch", intensity=1.0, duration_frames=8))
        elif shot.fx == "shake":
            impacts.append(Impact(frame=at, kind="shake", intensity=1.0, duration_frames=6))
        if shot.audio:
            # a settled landing (introflow.settle_end): the picture runs on after the last word, the sound stops
            # before the next one
            a_end = shot.start + need if audio_end is None else min(shot.start + need, audio_end)
            dialogue.append(DialoguePiece(path=str(orig), src_start=round(shot.start, 4),
                                          src_end=round(a_end, 4), at_frame=at, gain_db=shot.gain_db,
                                          duck_db=spec.duck_db if shot.duck_db is None else shot.duck_db,
                                          voice_only=shot.voice_only,
                                          fade_in_frames=to_frames(shot.audio_fade_in),
                                          fade_out_frames=to_frames(shot.audio_fade_out)))
            if not talks(shot):
                sound_only.add(id(dialogue[-1]))
            if abs(shot.speed - 1.0) > 1e-3:
                notes.append(f"{c.id}: source audio at speed {shot.speed} plays at 1x (only {need:.2f}s used)")
        if shot.captions:
            if words is None:
                words = spoken(orig, shot.start, shot.start + need, tcache)
            heard = shot.start + need if audio_end is None else min(shot.start + need, audio_end)
            words = caption_words(words, shot.start, heard, shot.speed, at, shot)
            if words and shot.caption_prefix:
                words.insert(0, Word(text=shot.caption_prefix, frame=words[0].frame, emph=False))
            if words:
                texts.append(TextOverlay(
                    text=" ".join(w.text for w in words), from_frame=at, duration_frames=n, preset="caption",
                    words=words, font_family=cs.font_family, color=shot.caption_color or cs.color,
                    weight=cs.weight, size=cs.size,
                    y=cs.y if shot.caption_y is None else shot.caption_y, case=cs.case, shadow=cs.shadow,
                    phrase=cs.phrase, italic=cs.italic,
                    emphasis="color", emph_color=cs.emph_color, max_words=cs.max_words,
                    box=cs.box, reveal=bool(cs.box)))
        for lb in shot.labels:
            a = at + min(n - 1, to_frames(lb.at))
            d = n - (a - at) if lb.dur is None else min(to_frames(lb.dur), n - (a - at))
            look = LABEL_LOOK[lb.kind] if lb.kind != "accent" else dict(
                color=cs.emph_color, font_family=cs.font_family, weight=cs.weight, case=cs.case or "upper",
                shadow=cs.shadow or "none", italic=cs.italic)
            kw = dict(preset="title", size=spec.label_size, **look,
                      y=(cs.y if spec.label_y is None else spec.label_y) if lb.kind != "title" else spec.hook_y)
            texts.append(TextOverlay(text=lb.text, from_frame=a, duration_frames=max(1, d), **{**kw, **lb.style}))
        for cd in shot.cards:
            a = at + min(n - 1, to_frames(cd.at))
            d = n - (a - at) if cd.dur is None else min(to_frames(cd.dur), n - (a - at))
            cards.append(make_card(cd, a, max(1, d), project, cache))
        return c

    def own_length(shot: Shot, at: int, section: str, seam: tuple[bool, bool] = (False, False),
                   landing: bool = False) -> int:
        """Place a shot at its own length (story / outro); returns the frame after it. `seam`: its start / end
        joins a neighbouring shot of the same source frame to frame (a talking clip split on its own camera cuts),
        so that edge stays as written: the sound plays straight through it, no word is cut there, and a word-edge
        move would replay or drop frames across the seam (jinwoo-arise-currency: 3.59 -> 3.53 replayed the
        system window and the onset of "A")."""
        if shot.end is None:
            raise ValueError(f"{section} shot {shot.src}@{shot.start} needs an end")
        written_start = shot.start
        words = None
        all_words = None  # with their neighbours, for the landing's settle
        env = None
        land = landing and shot.audio and not seam[1] and abs(shot.speed - 1.0) < 1e-3
        if shot.fit_words or shot.captions:
            words = spoken((project / shot.src).resolve(), shot.start, shot.end, tcache)
        elif land:  # only for the settle: a clip with no speech (or no audio stream) just has no words
            try:
                words = spoken((project / shot.src).resolve(), shot.start, shot.end, tcache)
            except Exception as e:  # noqa: BLE001
                log.info("no words for the landing of %s: %s", shot.src, e)
        if words and (shot.fit_words or shot.audio):
            # both edges in the quiet between words, measured on the source audio: never half a word, never
            # the start of the next one (whisper's word times alone ran over: the user, 2026-11-29)
            from .soundbites import clean_span, rms_envelope_db, settle_stretched

            skip = {_norm(x) for x in shot.skip_words}
            src = (project / shot.src).resolve()
            env = rms_envelope_db(src, cache_dir=cache / "envelopes")
            if shot.voice_only or land:
                # heard as the voice alone (voice_only, or the intro's ending crossfaded to it by
                # introflow.clean_handovers): its word edges are measured on the voice, not under the crowd
                from .soundbites import voice_envelope

                env = voice_envelope(env, src, shot.start - CONTEXT_S, shot.end + CONTEXT_S, cache / "audio")
            # a word whisper stretched back over the silence before it starts at its measured onset, for the
            # cut and the captions alike
            settled = settle_stretched(env, [(w.text, w.start, w.end) for w in words])
            for w, (_t, s1, _e) in zip(words, settled):
                if s1 != w.start and shot.start - CONTEXT_S <= w.end and w.start <= shot.end:
                    notes.append(f"{Path(shot.src).stem}: '{w.text.strip()}' stretched by whisper over "
                                 f"{w.start:.2f}-{w.end:.2f}; starts at its onset {s1:.2f}")
            words = [w.model_copy(update={"start": s1}) if s1 != w.start else w
                     for w, (_t, s1, _e) in zip(words, settled)]
            all_words = words
            missed: list[str] = []
            a0, b0 = clean_span(env, [(w.text, w.start, w.end) for w in words], shot.start, shot.end,
                                fit=shot.fit_words, lead=shot.lead, tail=shot.tail, skip=skip, report=missed)
            notes.extend(f"unheard word: {Path(shot.src).stem}: {m}" for m in missed)
            a0, b0 = shot.start if seam[0] else a0, shot.end if seam[1] else b0
            if (a0, b0) != (shot.start, shot.end):
                # the words are the ones clean_span kept (inside the written span); a cut moved a few hundredths
                # earlier into the gap must not pull in the previous word's tail as a caption (tyson: "out.")
                words = [w for w in words if _inside(w, shot.start, shot.end)]
                ws = [w for w in words if _inside(w, a0, b0) and _norm(w.text)]
                notes.append(f"{Path(shot.src).stem} {shot.start:.2f}-{shot.end:.2f} -> {a0:.2f}-{b0:.2f}"
                             f"{' (fit)' if shot.fit_words else ' (word edges)'}: "
                             + " ".join(f"{w.text.strip()}@{w.start:.2f}" for w in ws))
                # an edge moved out past the source's own camera cut shows a sliver of the neighbouring shot
                # (tommy-own-revolution-omens: 11.64 -> 11.07 for "All" opened on 0.5 s of the pub before the moor)
                for edge, lo, hi in (("start", a0, shot.start), ("end", shot.end, b0)):
                    if hi - lo < 0.04:
                        continue
                    cut = [c for c in source_cuts(str(src), lo - 0.3, hi + 0.05) if lo < c <= hi + 0.02]
                    if cut and edge == "start" and cut[-1] - lo <= SLIVER_S:
                        # a start a few frames before a compilation's cut flashes the shot before for a frame
                        # or two (boris-only-one-chlorinated-chicken: "Hasta" measured at 191.21 over the
                        # crowd of the previous clip, cut at 191.24); that sound belongs to the clip before,
                        # so the start snaps to the cut
                        a0 = min(shot.start, cut[-1] + SNAP_S)
                        notes.append(f"cut snapped: {Path(shot.src).stem} start {lo:.2f} sat "
                                     f"{to_frames(cut[-1] - lo)} f before the camera cut at {cut[-1]:.2f}; "
                                     f"starts at {a0:.2f}, after it")
                        continue
                    if cut:
                        at_ = lo if edge == "start" else hi
                        notes.append(f"cut crossed: {Path(shot.src).stem} {edge} moved to {at_:.2f} for a whole word "
                                     f"crosses the camera cut at {cut[0]:.2f}: {to_frames(abs(cut[0] - at_))} f of the "
                                     f"{'shot before' if edge == 'start' else 'next shot'} show; move the {edge} "
                                     f"or let the word go")
                shot = shot.model_copy(update={"start": round(a0, 3), "end": round(b0, 3)})
        audio_end = None
        if land and all_words and env is not None:
            # the intro's last word is never cut off (the user, 2026-11-30, gladiator: "never cut off ending of
            # intros some silence is fine"): LAND_SETTLE_S after its measured decay before the cut; the picture
            # runs on to there (not past the source's next camera cut or its end), the sound stops before the
            # next word
            from .introflow import LAND_SETTLE_S, settle_end
            from .media import probe_video

            src = (project / shot.src).resolve()
            cuts = source_cuts(str(src), max(0.0, shot.end - 0.1), shot.end + LAND_SETTLE_S + 0.5)
            limit = settle_limit(cuts, shot.end, probe_video(src).duration)
            pic_end, aud_end = settle_end(env, [(w.text, w.start, w.end) for w in all_words], shot.end, limit=limit)
            if pic_end - shot.end >= 1.0 / FPS:
                notes.append(f"{Path(shot.src).stem}: the intro's last word settles before the cut: picture "
                             f"{shot.end:.2f} -> {pic_end:.2f}s, its sound to {aud_end:.2f}s (settle_end)")
                audio_end = aud_end
                shot = shot.model_copy(update={"end": round(pic_end, 3)})
        n = max(2, to_frames((shot.end - shot.start) / shot.speed))
        if section == "story":
            story_placed.append((at, n, (written_start - shot.start) / shot.speed))
        add_clip(shot, at, n, section, words, audio_end=audio_end)
        return at + n

    # story: each shot at its own length
    check_talking_intro(spec)
    check_song(spec, project, notes)
    at = 0
    # the line that lands is the last story shot, or the last one with sound when only silent black holds follow
    # it (a beat of black after the card for the song's own pickup: harry-potter's "Don't call it a comeback!")
    land_i = len(spec.story) - 1
    while land_i > 0 and spec.story[land_i].src == BLACK and not spec.story[land_i].audio:
        land_i -= 1
    story_placed: list[tuple[int, int, float]] = []  # each story shot: start frame, frames, source lead (retime_at)
    for i, shot in enumerate(spec.story):
        at = own_length(shot, at, "story", seams(spec.story, i), landing=i == land_i and bool(spec.montage))
    story_frames = at
    story_written = [(s.end - s.start) / s.speed for s in spec.story if s.end is not None]

    def timeline_at(t: float, what: str) -> float:
        """A voiceover / bait cue's `at` in plan time (spec.retime: moved with the story shots it was timed by)."""
        if not spec.retime:
            return t
        t2 = retime_at(t, story_written, story_placed)
        if abs(t2 - t) >= 0.5 / FPS:
            notes.append(f"{what} at {t:.2f}s -> {t2:.2f}s (retime: the story runs {story_frames / FPS:.2f}s, "
                         f"written {sum(story_written):.2f}s)")
        return t2


    # song placement and the montage beat grid
    song_path = str((project / spec.song.path).resolve())
    # cached, and m4a/aac/opus decoded first (libsndfile can't read them: every .m4a song failed a story job with
    # "Format not recognised", 2026-11-29)
    from .pipeline import analyze_music

    a = analyze_music(Path(song_path), cache)
    if spec.song.bpm:
        from .audio import anchor_beats, beats_at_tempo

        measured = a.tempo
        if spec.song.grid == "strict" and spec.song.drop is not None:
            from .audio import strict_beats

            beats = strict_beats(spec.song.drop, spec.song.bpm, a.duration)
            notes.append(f"beat grid strict at {spec.song.bpm:g} bpm from the drop {spec.song.drop:.3f} (song.grid; "
                         f"the tracker read {measured:.1f})")
        else:
            beats = beats_at_tempo(song_path, spec.song.bpm)
            if spec.song.drop is not None:  # the grid's phase comes from the drop measured on the hit
                beats = anchor_beats(beats, spec.song.drop)
            notes.append(f"beat grid re-tracked at {spec.song.bpm:g} bpm (song.bpm; the tracker read {measured:.1f})"
                         + (" and anchored on the drop" if spec.song.drop is not None else ""))
        a.beats, a.tempo = beats, float(spec.song.bpm)
    if spec.song.drop is not None:
        s0 = spec.song.drop - story_frames / FPS
    else:
        s0 = spec.song.start
    music_at = 0
    if spec.song.enter == "drop" and spec.song.drop is not None:  # silent until the montage, then the drop
        music_at, s0 = story_frames, spec.song.drop
    if s0 < 0:  # the song starts late, on a whole frame, with its drop still exactly on the cut
        music_at = math.ceil(round(-s0 * FPS, 6))
        s0 = round(s0 + music_at / FPS, 6)
    if spec.montage:
        drop = spec.song.drop if spec.song.drop is not None else s0 + story_frames / FPS
        grid = [b for b in a.beats if b >= drop - 0.03]
        if not grid or abs(grid[0] - drop) > 0.08:
            grid = [drop, *[b for b in a.beats if b > drop + 0.1]]
            notes.append(f"drop {drop:.2f}s is not on a beat; the first cut is the drop, then the beat grid")
        else:
            # The nearby detected beat identifies the grid position, but the declared drop owns the cut.
            grid[0] = drop
        plan_beats = [shot.beats or spec.montage_beats for shot in spec.montage]
        tail = spec.montage[-1]
        if spec.song.end == "phrase" and not spec.outro and tail.src != BLACK and tail.picture != "black":
            plan_beats, msg = phrase_end(plan_beats, grid, a)
            if msg:
                notes.append(msg)
        k = 0.0
        for i, shot in enumerate(spec.montage):
            nb = plan_beats[i]
            t0, t1 = beat_time(grid, k), beat_time(grid, k + nb)
            if t0 is None or t1 is None:
                notes.append(f"montage shot {i} runs past the song's beats; stopped")
                break
            f0 = story_frames + to_frames(t0 - drop)
            f1 = story_frames + to_frames(t1 - drop)
            if f1 - f0 < 2:  # too short to read: the next shot takes this slot (no gap)
                continue
            k += nb
            need = (f1 - f0) / FPS * shot.speed
            if shot.src != BLACK and shot.picture != "black" and not shot.keep_start:
                _o, msrc = path_of(shot.src)
                st, sp, msg = snap_into_shot(msrc, shot.start, need)
                if msg:
                    notes.append(f"montage {i} {Path(shot.src).stem}: {msg}")
                shot = shot.model_copy(update={"start": round(st, 4), "speed": round(shot.speed * sp, 4)})
            c = add_clip(shot, f0, f1 - f0, "drop")
            if spec.flash_every and i > 0 and i % spec.flash_every == 0 and not shot.fx and shot.src != BLACK:
                impacts.append(Impact(frame=f0, kind="flash", intensity=0.8, duration_frames=3))
            if i == 0 and not shot.fx:
                impacts.append(Impact(frame=f0, kind="flash", intensity=1.0, duration_frames=4))
            at = c.from_frame + c.duration_frames
    montage_end = at
    for i, shot in enumerate(spec.outro):
        at = own_length(shot, at, "outro", seams(spec.outro, i))
    total = at
    notes.extend(repeated_takes(uses))
    # the user, 2026-11-30, repeated on five edits: "too zoomed for all edits dont want just face mostly"
    notes.extend(f"framing: {f} -- the user wants faces whole with room around them and the surroundings in view: "
                 f"pick a wider shot (head and shoulders or more, the action, the place), or set close_ok on a "
                 f"deliberate close-up accent" for f in framing)

    # narration: the story read as text over the music, independent of the cuts
    if spec.narration:
        lines = narration_frames(spec)
        end = lines[-1][0] + lines[-1][1]
        if end > story_frames:
            notes.append(f"narration runs {end - story_frames} frames past the story ({end} > {story_frames})")
        elif story_frames - end > FPS:
            notes.append(f"story runs {(story_frames - end) / FPS:.2f}s past the last narration line")
        for f0, n, text in lines:
            texts.append(TextOverlay(text=text, from_frame=f0, duration_frames=max(1, min(n, total - f0)),
                                     preset="title", y=spec.narration_y, size=spec.narration_size,
                                     **LABEL_LOOK["narration"]))
            notes.append(f"narration {f0 / FPS:6.2f}s +{n / FPS:.2f}s {text}")

    # voiceover: placed by the spec's own times (a narrator's line timings are measured when it is made)
    for v in spec.voiceover:
        vpath = (project / v.path).resolve()
        end = v.end if v.end is not None else probe_audio(vpath).duration
        f0 = to_frames(timeline_at(v.at, f"voiceover {Path(v.path).name} {v.start:.2f}"))
        span = max(0.0, min(end - v.start, (total - f0) / FPS))
        if span <= 0:
            notes.append(f"voiceover {Path(v.path).name} at {v.at:.2f}s is past the end; skipped")
            continue
        dialogue.append(DialoguePiece(path=str(vpath), src_start=round(v.start, 4), src_end=round(v.start + span, 4),
                                      at_frame=f0, gain_db=v.gain_db,
                                      duck_db=spec.duck_db if v.duck_db is None else v.duck_db,
                                      voice_only=v.voice_only, reverb=v.reverb))
        notes.append(f"voiceover {Path(v.path).name} {v.start:.2f}-{v.start + span:.2f}s at {f0 / FPS:.2f}s")
    dialogue.sort(key=lambda d: d.at_frame)

    # hook title / end stamp
    if spec.hook:
        texts.append(TextOverlay(text=spec.hook, from_frame=0, duration_frames=min(total, to_frames(spec.hook_s)),
                                 preset="title", y=spec.hook_y, size=spec.hook_size,
                                 **{**LABEL_LOOK["title"], "weight": 800}))
    if spec.end_text.lstrip().startswith("@") and TAGS_OFF:
        notes.append(f"end_text {spec.end_text!r} dropped: no tag or handle on edits for now (no-tag-watermark rule)")
    elif spec.end_text and clips:
        last = clips[-1]
        n = min(last.duration_frames, to_frames(spec.end_text_s))
        texts.append(TextOverlay(text=spec.end_text, from_frame=total - n, duration_frames=n, preset="title",
                                 position="center", font_family=spec.end_font, color=spec.end_color,
                                 shadow="glow"))

    # audio: the song across the edit, ducked under source sound; fades out over the last second
    stop = montage_end if spec.song.until == "outro" and spec.outro else total
    fade = min(total, to_frames(spec.song.fade_out)) if stop == total else 1  # one frame: a dead stop, no click
    if stop < total:
        notes.append(f"song stops dead at the outro ({stop / FPS:.2f}s, song.until); the outro plays on its own sound")
    hit = spec.song.enter == "drop" and music_at == story_frames
    music = [MusicPiece(path=song_path, src_start=round(s0, 4), src_end=round(s0 + (stop - music_at) / FPS, 4),
                        at_frame=music_at, gain_db=spec.song.gain_db, fade_in_frames=4 if music_at and not hit else 0,
                        fade_out_frames=fade)]
    for cue in spec.bait:
        cpath = str((project / cue.path).resolve())
        f0 = to_frames(timeline_at(cue.at, f"bait {Path(cue.path).name} {cue.start:.2f}"))
        span = min(cue.end - cue.start, (total - f0) / FPS)
        if span <= 0:
            notes.append(f"bait {Path(cue.path).name} at {cue.at:.2f}s is empty or past the end; skipped")
            continue
        music.append(MusicPiece(path=cpath, src_start=round(cue.start, 4), src_end=round(cue.start + span, 4),
                                at_frame=f0, gain_db=cue.gain_db, fade_out_frames=to_frames(cue.fade_out)))
        notes.append(f"bait {Path(cue.path).name} {cue.start:.2f}-{cue.start + span:.2f}s at {f0 / FPS:.2f}s")
    # standing rules (introflow): the song is there from the first frame of the talking intro -- its opening
    # bars loop when its lead before the drop is shorter than the story, a quiet opening is lifted to a bed
    # level -- and the cut into the montage flows (push in, settle, reverse swell)
    automation, sfx = [], []
    if spec.song.enter == "under" and story_frames > 0:
        from .introflow import bed_lift, lead_fill, skip_lead_silence

        if music_at > 0:
            loops, main = lead_fill(music[0], 0, a.beats, a.tempo, FPS)
            if loops:
                music = [*loops, main, *music[1:]]
                notes.append(f"song's lead before the drop is {music_at / FPS:.2f}s shorter than the story: its "
                             f"opening bars loop under the start ({len(loops)} piece(s)) so it plays from frame 0")
        else:
            loops, main, skipped = skip_lead_silence(music[0], a.beats, a.tempo, FPS)
            if loops:
                music = [*loops, main, *music[1:]]
                notes.append(f"song opens on {skipped:.1f}s of silence: it starts where it is heard, its first bars "
                             f"looping under the start ({len(loops)} piece(s)); the drop keeps its frame")
        main_pieces = [m for m in music if m.path == song_path]
        # the lift is for a song under a talking intro (heard under the voice). A story with no sound of its own
        # keeps the song's own quiet opening: kipchoge-first-human-under-two-hours (silent story shots) had a soft
        # intro lifted 12 dB, then the master's 10 dB on top, "audio at the start seems distorted" (2026-11-30)
        talking = any(sh.audio for sh in spec.story)  # a voice over black still talks
        automation = bed_lift(main_pieces, 0, story_frames, FPS) if talking and spec.song.lift else []
        if automation:
            notes.append(f"quiet song opening lifted up to {max(x.gain_db for x in automation):.0f} dB under the "
                         "talking intro, so the song is heard from the first frame")
    music.sort(key=lambda m: m.at_frame)
    if spec.song.enter == "under" and 0 < story_frames < total and spec.montage:
        from .introflow import flow_cut

        notes.extend(flow_cut(clips, tracks, sfx, story_frames, FPS, 60.0 / max(a.tempo, 1.0),
                              swell=spec.song.swell))
    mix = AudioMix(music=music, dialogue=dialogue, sfx=sfx, automation=automation, bass_db=style.audio.bass_db,
                   target_lufs=spec.target_lufs if spec.target_lufs is not None else style.audio.target_lufs)
    # the transition the user keeps asking for (introflow, 2026-11-30): every line that hands over to the song
    # lands on its clean voice, and no duck buries the song under the talking intro
    from .introflow import bed_level, clean_handovers

    # only speech lands on its isolated voice: a sound-only hit (john-wick's Dragon's Breath blast, 13 frames) had its
    # first and last 6 frames crossfaded to the demucs vocal stem, which removed the bang itself
    notes.extend(clean_handovers([d for d in mix.dialogue if id(d) not in sound_only], FPS,
                                 60.0 / max(a.tempo, 1.0), total))
    notes.extend(bed_level(mix, FPS, total))
    grade = style.grade.model_copy()
    if spec.canvas != "landscape":
        grade.letterbox = 0.0  # full screen (user rule); vertical_band bakes its band + blur into each proxy
    look = Look(grade=grade, text=style.text, flash_color=style.impacts.flash_color,
                flash_opacity=style.impacts.flash_opacity, flash_mode=style.impacts.flash_mode,
                shake_px=style.impacts.shake_px, punch_scale=style.motion.punch_scale,
                grain=float(getattr(style, "grain", 0.0) or 0.0))
    for c in clips[1:]:
        c.transition_in = Transition(kind="cut")
    notes.append(f"story {story_frames / FPS:.2f}s + montage {(montage_end - story_frames) / FPS:.2f}s"
                 + (f" + outro {(total - montage_end) / FPS:.2f}s" if spec.outro else "") + f" = {total / FPS:.2f}s; "
                 f"song {Path(song_path).name} from {s0:.2f}s ({a.tempo:.0f} bpm)")
    return EditPlan(
        fps=FPS, width=W, height=H, duration_frames=total,
        audio=AudioTrack(src="audio.wav", source_path=song_path, start=round(s0, 4),
                         end=round(s0 + total / FPS, 4), mix=mix),
        look=look, clips=clips, impacts=sorted(impacts, key=lambda i: i.frame), texts=texts, tracks=tracks,
        cards=cards, beat_frames=sorted({c.from_frame for c in clips[1:]}),
        meta=PlanMeta(style=style.name, topic=spec.topic, tempo=a.tempo, seed=spec.seed, window_start=s0,
                      window_end=s0 + total / FPS, director="story", notes=[spec.notes, *notes] if spec.notes else notes))


def story(spec_path: Path, *, scale: float = 0.5, render: bool = True, final: bool = False) -> Path:
    """Build (and render) a story spec; returns the job dir. The project is the spec's grandparent
    (`<project>/story/<name>.json`) or its parent."""
    from .remake import render_plan_to

    s = get_settings()
    spec = StorySpec.model_validate_json(spec_path.read_text())
    project = spec_path.parent.parent if spec_path.parent.name == "story" else spec_path.parent
    job = s.work_dir / "jobs" / f"{time.strftime('%Y%m%d-%H%M%S')}-story-{spec.name}"
    job.mkdir(parents=True, exist_ok=True)
    (job / "spec.json").write_text(spec.model_dump_json(indent=1))
    plan = build_plan(spec, project, s.work_dir / "cache")
    if spec.caption_style:
        from .captiondesign import apply_to_plan

        try:
            plan, cnotes = apply_to_plan(plan, style=spec.caption_style, lyrics=spec.lyric_captions,
                                         cache_dir=s.work_dir / "cache")
            (job / "captions.txt").write_text("\n".join(cnotes) + "\n")
            print(f"captions: {spec.caption_style}, {len(cnotes)} cards -> {job / 'captions.txt'}", flush=True)
        except Exception as exc:  # noqa: BLE001 - designed captions never cost a render: the plain ones stay
            print(f"WARNING: caption style {spec.caption_style!r} failed ({exc}); keeping the plain captions",
                  flush=True)
    from .captiondesign import make_legible

    plan = make_legible(plan, s.work_dir / "cache")  # plain captions that would not read on their shot change colour
    from .droplift import guard

    # the drop is the loudest moment (taste drop_lift), measured on the plan's own mix before the render. Here and
    # not in build_plan: treatment builds on build_plan, changes the audio (chant, hush) and levels it itself
    plan.meta.notes.extend(guard(plan, s.work_dir / "cache" / "audio"))
    from . import opening

    opening.warn(plan)  # nobody speaks and nothing is written in the first second
    (job / "plan.json").write_text(plan.model_dump_json(indent=1))
    print(f"plan: {plan.duration_frames / plan.fps:.2f}s, {len(plan.clips)} clips, {len(plan.texts)} texts "
          f"-> {job / 'plan.json'}", flush=True)
    for n in plan.meta.notes:
        print(f"  note: {n}", flush=True)
    tight = [n for n in plan.meta.notes if n.startswith("framing: ")]
    if tight:
        print(f"FRAMING: {len(tight)} shot(s) read over-zoomed in 9:16 (the user: 'dont want just face "
              f"mostly'); swap them for wider shots before rendering:", flush=True)
        for n in tight:
            print(f"  - {n.split(' -- ')[0][len('framing: '):]}", flush=True)
    if render:
        out = render_plan_to(plan, job / ("final" if final else "preview"), scale=1.0 if final else scale)
        print(f"video: {out}", flush=True)
        dest_dir = s.output_dir / (project.name if final else "unreviewed")
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / (f"{spec.name}.mp4" if final else f"{spec.name}-preview.mp4")
        shutil.copy2(out, dest)
        print(f"output: {dest}", flush=True)
        (job / "result.json").write_text(json.dumps({"video": str(dest)}, indent=1))
    return job

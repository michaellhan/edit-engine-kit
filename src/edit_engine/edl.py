"""The EditPlan: the single contract between the Python planner and the Remotion renderer.

Serialized with camelCase keys (`plan.to_props()`), it is passed verbatim as Remotion input props and
mirrored by `remotion/src/types.ts`. All times on the timeline are integer frames.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from .styles import Grade, TextStyle

SCHEMA_VERSION = 3


class _Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


Easing = Literal["linear", "easeIn", "easeOut", "easeInOut", "easeInExpo", "easeOutExpo", "hold"]


class Keyframe(_Model):
    """A value at a frame. For timeline tracks `frame` is a timeline frame; for speed keys it is the clip's
    local output frame. `easing` shapes the segment that ENDS at this keyframe ("hold" = step)."""

    frame: int
    value: float
    easing: Easing = "easeInOut"


TrackProp = Literal["scale", "x", "y", "rotation", "blur", "rgbSplit", "brightness", "contrast", "saturate",
                    "shake", "opacity", "glitch"]


class Track(_Model):
    """A keyframed property. target "global" = the whole graded picture, otherwise a clip id (that clip's
    layer). x/y are in px, rotation in degrees, blur in px, rgbSplit in px of channel offset, shake in px
    amplitude, glitch 0..1 (slice displacement), the rest are multipliers (1 = neutral)."""

    target: str = "global"
    prop: TrackProp
    keyframes: list[Keyframe]


TransitionKind = Literal["cut", "whip", "zoomThrough", "glitch", "flash", "dipBlack", "blur", "match"]


class Transition(_Model):
    """How a clip comes in from the previous one. It is centred on the cut: the previous clip is extended by
    frames//2 and this one starts frames//2 early (the planner makes sure the sources have the material)."""

    kind: TransitionKind = "cut"
    frames: int = 0
    direction: Literal["left", "right", "up", "down"] = "left"
    intensity: float = 1.0


class ClipOverlay(_Model):
    """A second picture composited onto the clip by cliprender.py (FFmpeg prep only, ignored by Remotion).
    screen: full-frame screen blend (a white-on-black logo / HUD becomes a translucent overlay);
    inset: a framed card of the other footage over the slightly darkened clip (collage);
    difference: a full-frame 9:16 layer difference-blended (black leaves the clip untouched, bright areas
    print as a negative: the afterimage burn of treatment.py, intensity baked into the layer's frames);
    replace: a full-frame 9:16 composite already made in output space, shown instead of the clip (the silhouette
    window of window.py: the clip's own proxy, matte-composited with a second source)."""

    path: str
    start: float
    segment_id: str
    mode: Literal["screen", "inset", "difference", "replace"] = "screen"
    opacity: float = 0.85
    box: list[float] | None = None  # normalised x0,y0,x1,y1 of the overlay frame to use (a card's logo / text)
    y: float | None = None  # inset: card position in the free height (0 top .. 1 bottom); None = INSET_Y


class ClipSource(_Model):
    """Where a clip's pixels come from (consumed by the FFmpeg prep step, ignored by Remotion)."""

    path: str
    start: float
    duration: float
    segment_id: str
    subject_x: float = 0.5
    subject_y: float = 0.5
    avoid_boxes: list[list[float]] = Field(default_factory=list)  # [x0,y0,x1,y1] fractions: logos/captions to crop out
    crop_bottom: float | None = None  # the crop / fitted picture ends above this line (0-1): a scorebug band
    # v3 (cliprender.py). layout: fill = crop to 9:16 (static or along `track`), fitBlur = whole frame fitted
    # to the width over a blurred, zoomed copy, fitBlack = fitted over black.
    layout: Literal["fill", "fitBlur", "fitBlack"] = "fill"
    track: list[list[float]] = Field(default_factory=list)  # [t_source_s, cx, cy, zoom] smoothed subject path
    speed_keys: list[Keyframe] = Field(default_factory=list)  # local output frame -> playback speed
    motion_blur: float = 0.0  # shutter fraction 0..1 applied where source frames are skipped (speed > 1)
    overlay: ClipOverlay | None = None
    # fill only: crop to a centred band this share of the height (0.703 = a 4:5 window on 9:16) and fill the
    # space above and below with a blurred, darkened copy of the band (the NBA storyline look). 0 = off.
    band_blur: float = 0.0


class Clip(_Model):
    id: str
    src: str  # path relative to the render job's public dir
    from_frame: int
    duration_frames: int
    zoom_from: float = 1.0
    zoom_to: float = 1.0
    energy: Literal["low", "mid", "high"] = "mid"
    section: str = ""  # music section the clip sits in (intro/groove/build/drop/breakdown/outro)
    role: str = ""  # storyboard role (hook, hero, ...) when a director assigned one
    speed: float = 1.0  # playback speed of the source (< 1 = slow motion; applied in FFmpeg prep)
    source: ClipSource
    transition_in: Transition = Field(default_factory=Transition)
    # How much extra proxy material exists before from_frame / after the end, for transitions (frames).
    pre_roll: int = 0
    post_roll: int = 0


class Impact(_Model):
    frame: int
    kind: Literal["flash", "shake", "punch"]
    intensity: float = 1.0
    duration_frames: int = 4


class Word(_Model):
    text: str
    frame: int  # timeline frame the word appears (from word-timed transcripts for captions)
    emph: bool = False  # caption: the word that carries the line (a name, a number, the claim; ai/emphasis.py)


# --- avant techniques (src/edit_engine/avant, remotion/src/Avant.tsx) --------------------------------------
# Picture-layer kinds draw proxies inside the graded picture; overlay kinds draw above the grade, under the
# flash and grain. Every proxy reference is explicit: a source file and the proxy frame to show on each
# timeline frame (the planner computes the mapping; Remotion only looks it up via <Freeze>).
FxKind = Literal["remap", "panels", "mirror", "portal", "scan", "typeMask", "redact", "subliminal", "consent", "hud",
                 "timeline"]


class FxLayer(_Model):
    """A proxy file (relative to the job's public dir) and the proxy frame shown on each frame of the event
    (or step). Shorter than the event: the last frame holds."""

    src: str
    frames: list[int] = Field(default_factory=list)


class FxCell(_Model):
    """One window of a panels step, a normalised rect (x, y, w, h) on the 9:16 frame."""

    x: float
    y: float
    w: float
    h: float
    layer: FxLayer
    label: str = ""


class FxStep(_Model):
    frame: int  # timeline frame this layout starts (it lasts until the next step or the event end)
    cells: list[FxCell] = Field(default_factory=list)


class FxBox(_Model):
    """A rectangle for [from_frame, from_frame + duration_frames): a redaction bar, a HUD bracket."""

    from_frame: int
    duration_frames: int
    x: float
    y: float
    w: float
    h: float
    label: str = ""


class FxEvent(_Model):
    """One avant technique over [from_frame, from_frame + duration_frames).

    remap: layers[0] drawn full-frame (time remap); mirror: layers[0] folded into params.segments wedges;
    portal: layers[0] = outer world (held), layers[1] = the inner shot growing out of params.px/py;
    scan: layers[0] = the old picture, wiped away by a glowing line; panels: steps of cells;
    typeMask: words punched out of a paper field; subliminal: words[0] or layers[0] for one or two frames;
    redact / hud: boxes; consent: a self-ticking agreement card (params.text, params.tickFrame);
    timeline: the edit's own NLE timeline (boxes = clip / text blocks, layers = their thumbnails, params.wave =
    the music energy per frame, params.errorFrame = the failed export)."""

    kind: FxKind
    from_frame: int
    duration_frames: int
    layers: list[FxLayer] = Field(default_factory=list)
    steps: list[FxStep] = Field(default_factory=list)
    words: list[Word] = Field(default_factory=list)
    boxes: list[FxBox] = Field(default_factory=list)
    frames: list[int] = Field(default_factory=list)  # mirror: rotation snap frames
    params: dict[str, float | str] = Field(default_factory=dict)


TextPreset = Literal["title", "caption", "impact", "typewriter", "kinetic", "subtitle", "drop", "franz"]


class TextOverlay(_Model):
    text: str
    from_frame: int
    duration_frames: int
    # v3. Old plans: preset "title" with no words = the original fading title.
    preset: TextPreset = "title"
    words: list[Word] = Field(default_factory=list)
    position: Literal["center", "upper", "lower"] = "center"
    font_family: str = ""  # "" = look.text.fontFamily
    size: float = 0.0  # px; 0 = automatic fit
    color: str = ""
    weight: int = 0
    accent: str = ""  # caption: colour of the spoken word ("" = default highlight)
    phrase: bool = False  # caption: whole phrases (<= ~5 words) appear at once, no per-word pop
    reveal: bool = False  # caption: words appear as spoken (<= 3 per group), no pop, no highlight, soft shadow
    italic: bool = False
    # Look (docs: the reference text study; every text cuts in and out on integer frames, no animated entrance)
    case: Literal["", "upper", "lower", "as_is"] = ""  # "" = look.text.uppercase (sentence case for captions)
    tracking: float = 0.0  # em; 0 = the preset's default
    shadow: Literal["", "none", "soft", "lift", "glow", "thin", "outline", "halo"] = ""  # "" = the preset's default; never a rim
    opacity: float = 0.0  # 0 = opaque
    y: float = 0.0  # vertical centre as a fraction of the height (the compiler's eye line); 0 = from position
    strobe: bool = False  # drop word: 2 frames on, 2 off
    box: str = ""  # opaque box colour behind captions / a corner name tag
    emphasis: Literal["", "bright", "color", "tier", "none"] = ""  # caption: how Word.emph words stand out
    emph_color: str = ""
    max_words: int = 0  # caption: words shown at once (0 = the preset's groups; 1 = one word at a time, p4pulya)
    # franz: one designed caption card (captiondesign.py + caption_styles/*.json choose all of these)
    x: float = 0.0  # horizontal centre as a fraction of the width; 0 = centred
    width: float = 0.0  # the widest the block may be, fraction of the width; 0 = the preset's
    fill: float = 0.0  # a giant word stretched tall: its cap height fills this fraction of the height
    lines: list[int] = Field(default_factory=list)  # words per line of a stacked card; [] = one line, fit to width
    blend: Literal["", "difference", "overlay", "screen", "exclusion"] = ""  # CSS mix-blend-mode with the picture
    emph_font: str = ""  # Word.emph words in a face of their own
    emph_scale: float = 0.0  # Word.emph words this much bigger; 0 = the same size
    # words behind the subject (behind.py): `matte` = public folder of per-frame mask PNGs (f<frame>.png, alpha =
    # where the word shows), `behind` = id of the clip whose picture transform the mask follows
    matte: str = ""
    behind: str = ""


CardKind = Literal["definition", "toggle", "branch", "highlight", "strike", "stack", "chat", "pin", "statement",
                   "image", "flash", "dictionary", "symbol", "evidence", "rank"]


class Card(_Model):
    """A designed motion-graphic card (remotion/src/Cards.tsx), drawn above the graded picture, under the texts.
    The homa_dsp motivation montage: definition ("Winner." /noun/ meaning), toggle (Motivation off, Discipline
    on), branch (If you -> Try / Don't try -> Win / Lose, then a push into Win), highlight (highlighter over book
    text on paper), strike (a line struck through, the answer under it), stack ("Try Again." & Again & Again...),
    chat (a user bubble, then a bold reply), pin (COMFORT ZONE circle, YOUR POTENTIAL pin far outside), statement
    (serif line or heavy stacked lines), image (a sketch still that pops in small, then fills the frame), flash
    (a solid colour frame that falls into a tint). The isaac3or overlays: dictionary (a dark dictionary panel),
    symbol (a labelled triangle stamp), evidence (a search-snippet finding with its key phrase marked). Timing
    is in card-local frames (cardmath.ts); `params` holds per-kind knobs (toggle from/to bits, branch win, image
    s0/s1/grow, flash hold/tail, drift, flash_frames). rank = one card of a red ranking (redrank.py): layout, beats,
    lit, imgH in params."""

    kind: CardKind
    from_frame: int
    duration_frames: int
    text: str = ""
    sub: str = ""
    note: str = ""
    lines: list[str] = Field(default_factory=list)
    bg: str = ""  # "" / "none" = over the picture; black | paper | red | white | #hex
    color: str = ""
    accent: str = ""
    src: str = ""  # image cards: path in the job's public dir (prep copies `path` there)
    path: str = ""  # image cards: the source file
    enter: Literal["", "blur", "pop", "fade", "none"] = ""
    exit: Literal["", "zoom", "blur", "fade", "none"] = ""
    x: float = 0.0  # centre, fraction of the width; 0 = 0.5
    y: float = 0.0
    scale: float = 0.0  # 0 = 1
    opacity: float = 0.0  # 0 = 1
    blend: str = ""
    params: dict[str, float | str] = Field(default_factory=dict)


class MusicPiece(_Model):
    """A range of a music file placed on the timeline. Several pieces = a music edit (cut, pause, resume)."""

    path: str
    src_start: float  # seconds in the (treated) file
    src_end: float
    at_frame: int
    gain_db: float = 0.0
    fade_in_frames: int = 0
    fade_out_frames: int = 0
    treatment: Literal["normal", "slowed"] = "normal"


class DialoguePiece(_Model):
    path: str
    src_start: float
    src_end: float
    at_frame: int
    gain_db: float = 0.0
    duck_db: float = -12.0  # music level change while this plays
    reverb: float = 0.0  # 0..1 wet
    voice_only: bool = False  # strip the source's own music bed (voice.isolated_voice) so it never meets the song
    # the source's room / crowd / bed crossfades to the isolated voice over the last N frames (first N: from it),
    # so the words land clean on a cut the song carries (introflow.clean_handovers); 0 = the source as it is
    clean_out_frames: int = 0
    clean_in_frames: int = 0
    # raised-cosine fade of the piece itself (crowd / commentary under the song comes in and goes out instead of
    # cutting hard: the user on femke-bol, 2026-11-30, "too abrupt transition"); 0 = only the anti-click edges
    fade_in_frames: int = 0
    fade_out_frames: int = 0


class SfxCue(_Model):
    kind: Literal["whoosh", "riser", "impact", "subDrop", "glitch", "reverse", "click", "boom"]
    at_frame: int  # the hit point (risers/reverses END here, others start here)
    gain_db: float = 0.0
    duration_frames: int = 0  # 0 = the sound's natural length (risers: their build length)


class MusicAutomation(_Model):
    """Music-bus automation over [from_frame, to_frame): a low-pass whose cutoff glides (log-linearly) from
    lowpass_from_hz to lowpass_to_hz (0 = no filter), and a gain change. Edges ramp over ~10 ms. Used for the
    hook -> drop lead-in: the bed sits filtered under the quote, drops out under the last word, then the drop
    slams in open."""

    from_frame: int
    to_frame: int
    lowpass_from_hz: float = 0.0
    lowpass_to_hz: float = 0.0
    gain_db: float = 0.0


class AudioMix(_Model):
    """The audio timeline (rendered to one wav by mixer.py; Remotion only plays the result)."""

    music: list[MusicPiece] = Field(default_factory=list)
    dialogue: list[DialoguePiece] = Field(default_factory=list)
    sfx: list[SfxCue] = Field(default_factory=list)
    automation: list[MusicAutomation] = Field(default_factory=list)
    bass_db: float = 0.0  # low-shelf boost on the music bus (styles.AudioRules)
    target_lufs: float = -14.0


class AudioTrack(_Model):
    src: str
    source_path: str
    start: float
    end: float
    fade_out_frames: int = 8
    volume: float = 1.0
    mix: AudioMix | None = None  # v3: when set, prep renders this instead of cutting source_path


class Look(_Model):
    grade: Grade
    text: TextStyle
    flash_color: str = "#ffffff"
    flash_opacity: float = 0.8
    flash_mode: Literal["color", "invert", "mixed"] = "color"  # invert: flash frames show the picture as a negative
    shake_px: float = 14
    punch_scale: float = 1.15
    grain: float = 0.0  # film grain opacity 0..1


class PlanMeta(_Model):
    style: str
    topic: str | None = None
    tempo: float
    seed: int
    window_start: float
    window_end: float
    director: str = "none"
    notes: list[str] = Field(default_factory=list)


class EditPlan(_Model):
    version: int = SCHEMA_VERSION
    fps: int
    width: int
    height: int
    duration_frames: int
    audio: AudioTrack
    look: Look
    clips: list[Clip]
    impacts: list[Impact]
    texts: list[TextOverlay] = Field(default_factory=list)
    tracks: list[Track] = Field(default_factory=list)
    fx: list[FxEvent] = Field(default_factory=list)
    cards: list[Card] = Field(default_factory=list)
    beat_frames: list[int] = Field(default_factory=list)
    meta: PlanMeta

    def to_props(self) -> dict:
        return self.model_dump(by_alias=True, mode="json")

    def cut_frames(self) -> list[int]:
        return [c.from_frame for c in self.clips[1:]]

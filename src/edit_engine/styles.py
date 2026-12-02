"""Edit style presets (data, not code). Add a style by dropping a JSON file into `styles/`."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Energy = Literal["low", "mid", "high"]


SectionLabel = Literal["intro", "groove", "build", "drop", "breakdown", "outro"]


class SectionPacing(BaseModel):
    """How a section is cut. Lengths are in beats; 0.5 = an 8th-note cut (only where the music has an
    8th-note pulse). Phrase boundaries always cut, so a pattern restarts on every phrase."""

    beats_per_cut: float = 2.0
    pattern: list[float] | None = None  # cycled; overrides beats_per_cut (e.g. [2, 1, 1] = long-short-short)
    accelerate_to: float | None = None  # builds: shorten linearly toward this by the end of the section
    hold_first: float | None = None  # hold the section's first shot this long (hero shot on the drop)
    snap: Literal["beat", "downbeat"] = "beat"  # downbeat: cuts only on bar lines


def _default_pacing() -> dict[str, SectionPacing]:
    return {
        "intro": SectionPacing(beats_per_cut=4, snap="downbeat"),
        "groove": SectionPacing(beats_per_cut=2),
        "build": SectionPacing(beats_per_cut=2, accelerate_to=0.5),
        "drop": SectionPacing(pattern=[2, 1, 1], hold_first=4),
        "breakdown": SectionPacing(beats_per_cut=4, snap="downbeat"),
        "outro": SectionPacing(beats_per_cut=4, snap="downbeat"),
    }


class CutRules(BaseModel):
    # Fallback when the track has no detected structure (very short clips, beatless audio).
    beats_per_cut: dict[Energy, int] = Field(default_factory=lambda: {"low": 2, "mid": 1, "high": 1})
    intro_hold_beats: int = 4
    min_clip_s: float = 0.3
    max_clip_s: float = 2.5
    pacing: dict[str, SectionPacing] = Field(default_factory=_default_pacing)

    def pacing_for(self, label: str) -> SectionPacing:
        return self.pacing.get(label) or _default_pacing().get(label) or SectionPacing()


MAX_PUNCH = 1.1  # user rule 2026-11-29 ("feels overzoomed", sports: "awful zooming"): no tight punch-ins


class MotionRules(BaseModel):
    kenburns: float = 0.07  # total scale drift over a clip
    punch_scale: float = 1.1  # capped at MAX_PUNCH: a punch-in never loses the face or the play
    punch_frames: int = 7
    punch_on: list[Energy] = Field(default_factory=lambda: ["high"])
    punch_every: int = 4  # punch-zoom every Nth clip inside drop sections (the drop itself always punches)
    slowmo: float | None = None  # speed a director may use for slow motion outside high-energy slots (None: never)

    @field_validator("punch_scale")
    @classmethod
    def _cap_punch(cls, v: float) -> float:
        return min(float(v), MAX_PUNCH)


class ImpactRules(BaseModel):
    onset_percentile: float = 88
    flash_opacity: float = 0.8
    flash_frames: int = 4
    flash_color: str = "#ffffff"
    shake_px: float = 14
    shake_frames: int = 6
    max_per_second: float = 1.5
    flash_every_bars: int = 2  # in drop sections, flash on every Nth bar line that is a cut (0 disables)
    shake_sections: list[str] = Field(default_factory=lambda: ["drop"])  # where onset shakes are allowed
    # "invert": a flash turns the picture negative for its frames instead of washing it with flash_color
    # (dark anime / aura edits: inverted hit frames read as white flashes without blowing out the frame);
    # "mixed": the hit frame blows out to flash_color, then the decaying frames go negative
    flash_mode: Literal["color", "invert", "mixed"] = "color"


class Grade(BaseModel):
    contrast: float = 1.0
    saturate: float = 1.0
    brightness: float = 1.0
    sepia: float = 0.0
    hueRotate: float = 0.0
    tint: str = "#000000"
    tintOpacity: float = 0.0
    tintBlend: str = "soft-light"
    vignette: float = 0.0
    letterbox: float = 0.0  # fraction of height covered by each bar


class AudioRules(BaseModel):
    """Master bus character. Edit audios are mastered loud with the low end pushed (bass-boosted phonk / rage
    edits sit around -9 LUFS); documentary styles keep TikTok's -14."""

    bass_db: float = 0.0  # low-shelf gain on the music bus (below ~100 Hz), before mastering
    target_lufs: float = -14.0


class DropGrade(BaseModel):
    """The second world of a two-world grade: multipliers on the base grade from the hook's hard cut into the
    drop (the Palantir refs keep the quote in flat natural colour, then go near-monochrome: measured post-drop
    saturation ~0.06). Edits without a quote -> drop pivot use it throughout."""

    saturate: float = 1.0
    contrast: float = 1.0


class PresetText(BaseModel):
    """Per text preset look (caption, impact, ...); empty values fall back to the renderer's defaults."""

    fontFamily: str = ""
    color: str = ""
    weight: int = 0
    size: float = 0.0
    accent: str = ""  # unused since the text overhaul: a highlight that follows the speaker emphasises nothing
    phrase: bool = False  # captions: phrase-at-a-time instead of TikTok word pops
    reveal: bool = False  # captions: words appear as spoken, no pop or highlight (documentary interview look)
    italic: bool = False
    case: str = ""  # upper | lower | as_is ("" = look default)
    tracking: float = 0.0  # em
    shadow: str = ""  # none | soft | lift | glow | thin
    opacity: float = 0.0
    strobe: bool = False
    box: str = ""
    emphasis: str = ""  # captions: bright | color | tier | none
    emph_color: str = ""


class TextStyle(BaseModel):
    show_title: bool = True
    uppercase: bool = True
    color: str = "#ffffff"
    letterSpacing: float = 0.2
    weight: int = 800
    fontFamily: str = "Helvetica Neue, Arial, sans-serif"
    presets: dict[str, PresetText] = Field(default_factory=dict)


class Style(BaseModel):
    name: str
    description: str = ""
    keywords: list[str] = Field(default_factory=list)
    cut: CutRules = Field(default_factory=CutRules)
    motion: MotionRules = Field(default_factory=MotionRules)
    impacts: ImpactRules = Field(default_factory=ImpactRules)
    grade: Grade = Field(default_factory=Grade)
    drop_grade: DropGrade | None = None
    audio: AudioRules = Field(default_factory=AudioRules)
    text: TextStyle = Field(default_factory=TextStyle)
    grain: float = 0.0  # film grain opacity 0..1 (story plans: Look.grain)
    # Learned presets (reference.py): plain-language creative instructions for the storyboard director, and
    # the measured reference statistics they came from (kept for inspection; the planner ignores them).
    instructions: str = ""
    reference: dict = Field(default_factory=dict)


def presets_dir() -> Path:
    """Where learned presets live (git-ignored: they derive from the user's own reference edits)."""
    from .config import get_settings

    return get_settings().presets_dir


def list_styles(include_presets: bool = False) -> list[str]:
    """Built-in styles (what the director chooses from); with include_presets, learned presets too."""
    root = resources.files("edit_engine") / "styles"
    names = {p.name[:-5] for p in root.iterdir() if p.name.endswith(".json")}
    if include_presets and presets_dir().is_dir():
        names |= {p.stem for p in presets_dir().glob("*.json")}
    return sorted(names)


def load_style(name: str) -> Style:
    """A built-in style by name, else a learned preset by name, else a path to a preset JSON file."""
    f = resources.files("edit_engine") / "styles" / f"{name}.json"
    if not f.is_file():
        f = presets_dir() / f"{name}.json"
    if not f.is_file() and name.endswith(".json"):
        f = Path(name)
    if not f.is_file():
        raise ValueError(f"Unknown style '{name}'. Available: {', '.join(list_styles(include_presets=True))}")
    return Style.model_validate(json.loads(f.read_text()))

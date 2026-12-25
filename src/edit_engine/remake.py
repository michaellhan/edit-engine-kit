"""`edit-engine remake`: rebuild an edit the user loves, with a different intro and different clips.

The user shares a reference ("make a very similar one, different intro, different clips, the rest the same").
What stays is MEASURED from the reference, never invented: a template (`templates/<name>.json`) holds the
reference's cut frames after its intro, each slot's colour world (warm / cold / mono / black), its effect
(flash in, VHS glitch) and a plain description of what the slot shows. A per-edit spec
(`<project>/remake.json`) supplies what changes:

- the intro: a dialogue clip (its own picture and sound) that plays before the reference's pivot;
- the audio after the pivot: either the reference's own audio (`"mode": "reference"`: the song and the
  declaration exactly as the reference mixed them) or a clean song aligned to the reference plus the new
  show's own declaration (`"mode": "song"`);
- the footage: the project's library. Gemini fills every slot by eye from 16:9 contact sheets (the slot's
  description and world), code validates each pick (unique, long enough, no repeats of a camera shot back to
  back) and falls back to the tag ranking.

Timing: slot k of the template keeps its exact length; the timeline is [intro][reference from its pivot on],
so every cut, flash and the drop land where the reference put them relative to the music.

Colour worlds are applied per clip as an FFmpeg filter on a short graded extract of the source (cached), so the
EditPlan contract is unchanged; grain and vignette come from the style's Look. The picture fills the full 9:16
frame (user rule, 2026-11-28: no square or letterbox band, even where the reference has one).
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
import math
import time
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field

from .config import get_settings
from .edl import (
    AudioMix,
    AudioTrack,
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
)
from .media import ffmpeg
from .scenes import Segment
from .styles import load_style

log = logging.getLogger(__name__)

# Per-world FFmpeg grades (the reference: scorched sepia-orange destruction, icy blue-white other world,
# amber-tinted monochrome chaos). Bloom = a blurred copy screened over the picture. Templates may override.
WORLDS: dict[str, str] = {
    # near-duotones: most of the source colour goes, then each channel gets its own tone curve
    "warm": ("hue=s=0.18,eq=contrast=1.22:brightness=0.0,"
             "curves=r='0/0.05 0.25/0.33 0.5/0.68 1/1':g='0/0.02 0.25/0.16 0.5/0.43 1/0.94':"
             "b='0/0.0 0.25/0.06 0.5/0.2 1/0.76'"),
    "cold": ("hue=s=0.15,eq=contrast=1.25:brightness=0.02,"
             "curves=r='0/0.0 0.3/0.1 0.6/0.5 1/0.96':g='0/0.02 0.3/0.2 0.6/0.66 1/0.99':"
             "b='0/0.1 0.3/0.55 0.6/0.92 1/1'"),
    "mono": ("hue=s=0,eq=contrast=1.4:brightness=-0.02,"
             "curves=r='0/0.02 0.5/0.52 1/1':g='0/0.02 0.5/0.49 1/0.97':b='0/0.02 0.5/0.44 1/0.9'"),
    "none": "null",
}
BLOOM = {"warm": 0.32, "cold": 0.42, "mono": 0.25, "none": 0.0}
GRAIN = 0.22
EXTRACT_PAD_S = 0.3
MIN_SPEED = 0.55  # a slot longer than its shot slows the shot down this far, no further
TILE_W, TILE_H = 320, 180
SHEET_COLS, SHEET_ROWS = 5, 5
MAX_CANDIDATES = 150
GRADE_VERSION = "grade-v1"


# --------------------------------------------------------------------------------------------- data ----

class Slot(BaseModel):
    from_: int = Field(alias="from")
    world: str = "warm"
    want: str = ""
    fx: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


class Template(BaseModel):
    name: str
    description: str = ""
    reference: str = ""
    fps: int = 30
    pivot: int
    drop: int
    end: int
    style: str = "rumbling"
    worlds: dict[str, str] = Field(default_factory=dict)
    slots: list[Slot]

    def spans(self) -> list[tuple[Slot, int, int]]:
        """(slot, from, to) in reference frames."""
        out = []
        for i, s in enumerate(self.slots):
            to = self.slots[i + 1].from_ if i + 1 < len(self.slots) else self.end
            out.append((s, s.from_, to))
        return out


class IntroSpec(BaseModel):
    path: str
    start: float
    end: float
    world: str = "warm"
    gain_db: float = 0.0
    isolate: bool = True  # song mode: strip the scene's own music (demucs) so the line sits on our song
    audio_path: str = ""  # the intro's sound from another file (e.g. a dub) with the same timing; "" = path
    spans: list[list[float | str]] = Field(default_factory=list)  # [start, end] or [start, end, path] pieces,
    # (a tight cut of a long scene); empty = [[start, end]]
    focus: list[list[float]] = Field(default_factory=list)  # [t0, t1, subject_x]: an intro shot whose middle
    # falls in [t0, t1] (source seconds) is cropped around subject_x (when the detected subject is wrong)

    def focus_x(self, t0: float, t1: float, default: float) -> float:
        mid = (t0 + t1) / 2
        return next((float(f[2]) for f in self.focus if f[0] <= mid <= f[1]), default)

    def pieces(self) -> list[tuple[str, float, float]]:
        """(path, start, end) per intro piece, in order (a span without a path is from `path`)."""
        if not self.spans:
            return [(self.path, self.start, self.end)]
        return [(str(sp[2]) if len(sp) > 2 else self.path, float(sp[0]), float(sp[1])) for sp in self.spans]

    def frames(self, fps: int) -> list[int]:
        return [to_frames(b - a, fps) for _p, a, b in self.pieces()]


class SpeechPiece(BaseModel):
    path: str
    start: float
    end: float
    at: float  # seconds after the pivot where this piece starts
    gain_db: float = 0.0
    reverb: float = 0.12
    isolate: bool = True
    duck_db: float | None = None  # song level under this piece; None = audio.duck_db. 0 for a voice stem
    # separated from the reference's own mix (the song stem already sits at the reference's balance)


class AudioSpec(BaseModel):
    mode: str = "reference"  # reference | song
    path: str  # reference: the reference's audio (ref-music's ref_<name>.wav); song: the clean song
    song_at_pivot: float = 0.0  # song mode: the song second that plays at the reference's pivot
    drop: float | None = None  # song mode with ANOTHER song: its drop second. The drop lands on the template's
    # drop (song_at_pivot follows) and every other cut moves to this song's nearest beat (retime()).
    snap: float = 0.22  # retime: the farthest (seconds) a cut moves to reach a beat
    gain_db: float = 0.0
    speech: list[SpeechPiece] = Field(default_factory=list)
    duck_db: float = -7.0  # song level under the intro / speech


class RemakeSpec(BaseModel):
    template: str = "rumbling"
    topic: str = ""
    hero: str = ""
    intro: IntroSpec
    audio: AudioSpec
    exclude: list[str] = Field(default_factory=list)  # source filename globs kept out of the montage;
    # "<glob>@<a>-<b>" keeps only that time range out (e.g. a shot the reference itself used)
    prefer: list[str] = Field(default_factory=list)  # source filename globs shown first on the sheets
    crops: dict[str, list[int]] = Field(default_factory=dict)  # source filename glob -> [x, y, w, h] source
    # pixels kept (cuts a channel logo / copyright line off before the 9:16 crop, which may reach the edges)
    notes: str = ""  # extra direction for the shot picker
    outro_text: str = ""  # a title shown over the black outro (where the reference had its creator's logo)
    group: str = ""  # renders are copied to output/unreviewed/<group>/ (default: the project's folder name)
    seed: int = 0


class Pick(BaseModel):
    slot: int
    tile: int
    why: str = ""


class Picks(BaseModel):
    picks: list[Pick]


def load_template(name: str) -> Template:
    f = resources.files("edit_engine") / "templates" / f"{name}.json"
    if not f.is_file():
        f = Path(name)
    return Template.model_validate(json.loads(f.read_text()))


def load_spec(project: Path, spec_path: Path | None = None) -> RemakeSpec:
    p = spec_path or project / "remake.json"
    spec = RemakeSpec.model_validate(json.loads(p.read_text()))

    def fix(path: str) -> str:
        q = Path(path).expanduser()
        return str(q if q.is_absolute() or q.exists() else project / q)

    spec.intro.path = fix(spec.intro.path)
    spec.intro.spans = [[sp[0], sp[1], fix(str(sp[2]))] if len(sp) > 2 else sp for sp in spec.intro.spans]
    if spec.intro.audio_path:
        spec.intro.audio_path = fix(spec.intro.audio_path)
    spec.audio.path = fix(spec.audio.path)
    for s in spec.audio.speech:
        s.path = fix(s.path)
    return spec


def check_one_intro(spec: RemakeSpec) -> None:
    """The intro is ONE talking clip (user rule 2026-11-29: "dont like two back to back intro talking clips even
    if some relevance"). Spans of one file are one clip cut tight; a second file is a second talker."""
    files = list(dict.fromkeys(str(Path(p).resolve()) for p, _a, _b in spec.intro.pieces()))
    if len(files) > 1:
        raise ValueError(f"the intro joins {len(files)} clips back to back ({', '.join(Path(f).stem for f in files)}). "
                         "The user (2026-11-29) does not like two talking intro clips back to back, even related "
                         "ones: keep one clip's spans.")


def clean_intro_edges(spec: RemakeSpec, cache: Path) -> list[str]:
    """Move each intro piece's edges out of any word they cut, into the quiet between words (measured on the
    piece's audio, with whisper words for context): hand-set spans ran a hair long and caught half of the next
    word (the user, 2026-11-29). Edges already in a gap stay. Returns notes; any failure keeps the spans."""
    from .soundbites import clean_span, rms_envelope_db
    from .transcribe import transcribe

    notes: list[str] = []
    out: list[list[float | str]] = []
    pieces = list(spec.intro.pieces())
    for k, (pp, a, b) in enumerate(pieces):
        audio = spec.intro.audio_path if spec.intro.audio_path and pp == spec.intro.path else pp
        a1, b1 = a, b
        try:
            tr = transcribe(Path(audio), cache_dir=cache / "transcripts", start=max(0.0, a - 1.0), end=b + 1.0)
            env = rms_envelope_db(audio, cache_dir=cache / "envelopes")
            if k == len(pieces) - 1:
                # the intro's ending is crossfaded to the voice (introflow.clean_handovers): its last word's edges
                # are measured on the voice alone
                from .soundbites import voice_envelope

                env = voice_envelope(env, audio, a - 1.0, b + 1.0, cache / "audio")
            a1, b1 = clean_span(env, [(w.text, w.start, w.end) for w in tr.words], a, b)
        except Exception as e:  # never block the remake on a transcript
            log.warning("intro word edges for %s skipped: %s", Path(pp).name, e)
        if (a1, b1) != (a, b):
            notes.append(f"intro {Path(pp).stem} {a:.2f}-{b:.2f} -> {a1:.2f}-{b1:.2f} (word edges)")
        out.append([a1, b1, pp] if pp != spec.intro.path else [a1, b1])
    if spec.intro.spans:
        spec.intro.spans = out
    else:
        spec.intro.start, spec.intro.end = float(out[0][0]), float(out[0][1])
    return notes


def song_at_pivot_for(tpl: Template, drop_s: float) -> float:
    """The song second at the template's pivot so the song's drop lands on the template's drop."""
    return drop_s - (tpl.drop - tpl.pivot) / tpl.fps


def retime(tpl: Template, beats: list[float], song_at_pivot: float, snap: float = 0.22,
           min_gap: int = 6) -> tuple[Template, int]:
    """The template on another song: pivot, drop and end stay (so the length and the declaration's timing are the
    reference's), every other cut moves to the song's nearest beat within `snap` seconds. Returns (template, moved)."""
    fps, b = tpl.fps, np.asarray(sorted(beats), dtype=float)
    fixed = {tpl.pivot, tpl.drop}
    slots, prev, moved = [], None, 0
    for s in tpl.slots:
        f = s.from_
        if f not in fixed and len(b):
            t = song_at_pivot + (f - tpl.pivot) / fps
            k = int(np.argmin(np.abs(b - t)))
            if abs(b[k] - t) <= snap:
                g = tpl.pivot + to_frames(b[k] - song_at_pivot, fps)
                nxt = [x.from_ for x in tpl.slots if x.from_ > f]
                hi = (nxt[0] if nxt else tpl.end) - min_gap
                if (prev is None or g >= prev + min_gap) and g <= hi and g != f:
                    f, moved = g, moved + 1
        slots.append(s.model_copy(update={"from_": f}))
        prev = f
    return tpl.model_copy(update={"slots": slots}), moved


# ---------------------------------------------------------------------------------------- timeline ----

def to_frames(t: float, fps: int) -> int:
    return int(round(t * fps))


@dataclass
class TimedSlot:
    index: int
    slot: Slot
    at: int  # timeline frame
    n: int  # frames


def timeline(tpl: Template, intro_frames: int) -> list[TimedSlot]:
    """The template's slots on our timeline: the intro takes [0, intro_frames), then the reference from its
    pivot on, slot lengths unchanged."""
    return [TimedSlot(i, s, intro_frames + (a - tpl.pivot), b - a) for i, (s, a, b) in enumerate(tpl.spans())
            if b > a]


# ------------------------------------------------------------------------------------------ shots ----

def _matches(path: str, globs: list[str]) -> bool:
    name = Path(path).name
    return any(fnmatch.fnmatch(name, g) for g in globs if "@" not in g)


def _excluded_span(path: str, start: float, end: float, globs: list[str]) -> bool:
    """True if [start, end] overlaps an excluded time range ("<file glob>@<a>-<b>", seconds)."""
    name = Path(path).name
    for g in globs:
        if "@" not in g:
            continue
        pat, _, rng = g.rpartition("@")
        a, _, b = rng.partition("-")
        if fnmatch.fnmatch(name, pat) and end > float(a) and start < float(b):
            return True
    return False


def shot_extents(segments: list[Segment]) -> dict[str, tuple[float, float]]:
    """segment id -> (start, end) of its whole camera shot (all segments of that shot in its source)."""
    by: dict[tuple[str, int], list[Segment]] = {}
    for s in segments:
        by.setdefault((s.source, s.shot_index), []).append(s)
    out = {}
    for group in by.values():
        lo, hi = min(s.start for s in group), max(s.end for s in group)
        for s in group:
            out[s.id] = (lo, hi)
    return out


def score(seg: Segment) -> float:
    t = seg.tags or {}
    return float(t.get("visual_impact", 0.5)) * 0.6 + float(t.get("cinematic_quality", 0.5)) * 0.4 \
        + 0.15 * float(seg.quality)


def candidates(segments: list[Segment], spec: RemakeSpec, original_of: dict[str, str],
               limit: int = MAX_CANDIDATES) -> list[Segment]:
    """Segments the picker may use: not the intro span, not excluded sources, not text-heavy; preferred
    sources first, then by tag score; at most one segment per camera shot (the rest of the shot is used for
    length anyway) unless the shot is long."""
    used = [(Path(p).resolve(), a, b) for p, a, b in spec.intro.pieces()]
    out: list[Segment] = []
    seen: dict[tuple[str, int], int] = {}
    for s in sorted(segments, key=lambda s: (not _matches(original_of.get(s.source, s.source), spec.prefer),
                                             -score(s), s.id)):
        orig = original_of.get(s.source, s.source)
        if _matches(orig, spec.exclude) or _excluded_span(orig, s.start, s.end, spec.exclude):
            continue
        if any(Path(orig).resolve() == up and s.end > a - 0.5 and s.start < b + 0.5 for up, a, b in used):
            continue
        if s.duration < 0.25 or "text" in s.flags or s.text_ratio > 0.5:
            continue
        key = (s.source, s.shot_index)
        if seen.get(key, 0) >= 2:
            continue
        seen[key] = seen.get(key, 0) + 1
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _tile(seg: Segment, cache: Path) -> np.ndarray:
    st = Path(seg.source).stat()
    key = hashlib.sha1(f"{seg.source}|{st.st_size}|{st.st_mtime_ns}|{seg.start:.3f}|{seg.end:.3f}|w".encode())
    f = cache / f"{key.hexdigest()[:20]}.jpg"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        t = seg.start + 0.5 * seg.duration
        ffmpeg(["-ss", f"{t:.3f}", "-i", seg.source, "-frames:v", "1",
                "-vf", f"scale={TILE_W}:{TILE_H}:force_original_aspect_ratio=decrease,"
                       f"pad={TILE_W}:{TILE_H}:(ow-iw)/2:(oh-ih)/2", "-q:v", "4", str(f)])
    img = cv2.imread(str(f))
    return img if img is not None else np.zeros((TILE_H, TILE_W, 3), np.uint8)


def sheets(segs: list[Segment], cache: Path) -> list:
    """Numbered 16:9 contact sheets of the candidate shots (the edit crops a 9:16 window around the subject)."""
    from .ai.gemini import Image

    per = SHEET_COLS * SHEET_ROWS
    out = []
    for i in range(0, len(segs), per):
        tiles = []
        for j, s in enumerate(segs[i:i + per]):
            t = _tile(s, cache).copy()
            cv2.rectangle(t, (0, 0), (58, 30), (0, 0, 0), -1)
            cv2.putText(t, str(i + j + 1), (4, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2, cv2.LINE_AA)
            tiles.append(t)
        while len(tiles) % SHEET_COLS:
            tiles.append(np.zeros((TILE_H, TILE_W, 3), np.uint8))
        rows = [np.hstack(tiles[r:r + SHEET_COLS]) for r in range(0, len(tiles), SHEET_COLS)]
        ok, jpg = cv2.imencode(".jpg", np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 82])
        if ok:
            out.append(Image(data=jpg.tobytes(), label=f"Contact sheet {len(out) + 1}: tiles {i + 1}-"
                                                       f"{i + len(segs[i:i + per])}"))
    return out


PICK_PROMPT = """You are the editor remaking a viral {template} edit for "{topic}". The reference's timing,
music and colour worlds are fixed; you choose WHICH SHOT fills each slot, by looking at the numbered contact
sheets (each tile = the middle frame of a usable shot, shown whole; the edit fills a FULL 9:16 VERTICAL
screen, so it crops a tall window, about a third of the tile's width, around the subject, and grades it).
{hero_line}
Slots (in order; seconds = how long it is on screen; world = its grade: warm = scorched sepia destruction,
cold = icy blue-white other world / reactions, mono = monochrome chaos):
{slots}

Rules:
- Fill EVERY slot with exactly one tile number. Never use a tile twice; avoid two tiles that are the same shot.
- Match the slot's description as closely as the footage allows; the CENTREPIECE and THE DROP get the most
  epic, cleanest shots; reaction slots get faces/characters; micro-cuts (< 0.4 s) need instantly readable shots.
- Prefer tiles whose subject (a face, a titan, a figure) reads inside a tall centre-ish crop; a wide vista still
  works if its middle third is striking on its own.
- Long slots (>= 2 s) need shots that stay interesting (motion, scale); avoid tiles with burned-in subtitles,
  big logos or title cards.
- A tile's shot must last at least {min_speed:.2f} x the slot's seconds (it can be slowed that far, no more):
  check the shot lengths below, above all for the long slots (the CENTREPIECE needs one of the longest shots).
- Build a story arc like the reference: awe -> terror and destruction -> the hero's power -> the others'
  reactions -> the hero's face.
Shot length per tile (tile: seconds): {lengths}
{notes}
Return one pick per slot: slot index, tile number, and a few words why."""


def pick_shots(slots: list[TimedSlot], cands: list[Segment], spec: RemakeSpec, tpl: Template, client,
               cache: Path, fps: int, extents: dict[str, tuple[float, float]] | None = None
               ) -> tuple[dict[int, Segment], list[str]]:
    """slot index -> segment. Gemini picks by eye; invalid, duplicate or too-short picks (the whole camera shot
    can't fill the slot even slowed to MIN_SPEED) fall back to the tag ranking."""
    from .ai.gemini import GeminiUnavailable

    ext = extents or {}

    def shot_len(seg: Segment) -> float:
        lo, hi = ext.get(seg.id, (seg.start, seg.end))
        return hi - lo

    def fits(seg: Segment, ts: TimedSlot) -> bool:
        return shot_len(seg) + 1e-3 >= ts.n / fps * MIN_SPEED

    notes: list[str] = []
    fill = [ts for ts in slots if ts.slot.world != "black"]
    chosen: dict[int, Segment] = {}
    if client is not None and getattr(client, "available", False) and cands:
        lines = "\n".join(f"{ts.index}: {ts.n / fps:.2f} s, {ts.slot.world}: {ts.slot.want}" for ts in fill)
        prompt = PICK_PROMPT.format(template=tpl.name, topic=spec.topic or "this subject", slots=lines,
                                    hero_line=f"The hero / subject of the edit: {spec.hero}." if spec.hero else "",
                                    notes=spec.notes, min_speed=MIN_SPEED,
                                    lengths=", ".join(f"{i + 1}: {shot_len(c):.1f}" for i, c in enumerate(cands)))
        key = "remake-sheets:" + hashlib.sha1("|".join(f"{s.id}:{s.start:.3f}" for s in cands).encode()).hexdigest()
        try:
            res = client.generate("director", prompt, Picks, images=lambda: sheets(cands, cache / "remake_tiles"),
                                  images_key=key, temperature=0.4, media_low=False)
            for p in res.picks:
                if 1 <= p.tile <= len(cands) and p.slot not in chosen:
                    chosen[p.slot] = cands[p.tile - 1]
            notes.append(f"gemini picked {len(chosen)}/{len(fill)} slots")
        except GeminiUnavailable as e:
            notes.append(f"gemini unavailable ({e}); tag ranking")
    used_shots: dict[tuple[str, int], int] = {}
    out: dict[int, Segment] = {}
    pool = list(cands)
    prev_key = None
    for ts in fill:
        seg = chosen.get(ts.index)
        k = (seg.source, seg.shot_index) if seg else None
        if seg is None or k in used_shots or k == prev_key or not fits(seg, ts):
            if seg is not None:
                why = "repeats a shot" if (k in used_shots or k == prev_key) else \
                    f"is a {shot_len(seg):.2f}s shot for {ts.n / fps:.2f}s"
                notes.append(f"slot {ts.index}: {seg.id} {why}; replaced")
            free = [s for s in pool if (s.source, s.shot_index) not in used_shots
                    and (s.source, s.shot_index) != prev_key]
            seg = next((s for s in free if fits(s, ts)), None) or \
                max(free, key=shot_len, default=None)
            if seg is None:
                seg = pool[ts.index % len(pool)] if pool else None
            if seg is None:
                continue
            k = (seg.source, seg.shot_index)
        used_shots[k] = ts.index
        prev_key = k
        out[ts.index] = seg
    return out, notes


# ------------------------------------------------------------------------------------------ grade ----

def crops_for(sources: list[str], spec: RemakeSpec, original_of: dict[str, str]) -> dict[str, list[int]]:
    """source path (as the plan uses it) -> the spec's crop for its original file name, if any."""
    out = {}
    for src in sources:
        name = Path(original_of.get(src, src)).name
        hit = next((c for g, c in spec.crops.items() if fnmatch.fnmatch(name, g)), None)
        if hit:
            out[src] = list(hit)
    return out


def grade_filter(world: str, tpl: Template | None = None) -> str:
    base = (tpl.worlds.get(world) if tpl else None) or WORLDS.get(world, "null")
    bloom = BLOOM.get(world, 0.0)
    if bloom <= 0:
        return base
    return (f"{base},split[a][b];[b]gblur=sigma=18,curves=all='0/0 0.55/0.15 1/1'[g];"
            f"[a][g]blend=all_mode=screen:all_opacity={bloom}")


def graded_extract(src: str, t0: float, dur: float, world: str, tpl: Template | None, cache: Path,
                   crop: list[int] | None = None) -> tuple[str, float]:
    """A short graded copy of src around [t0, t0+dur] -> (path, start inside it), cropped to `crop`
    ([x, y, w, h]) first if given. Cached by content."""
    if world in ("none", "black"):
        return src, t0
    st = Path(src).stat()
    ss = max(0.0, t0 - EXTRACT_PAD_S)
    filt = (f"crop={crop[2]}:{crop[3]}:{crop[0]}:{crop[1]}," if crop else "") + grade_filter(world, tpl)
    key = hashlib.sha1(f"{GRADE_VERSION}|{src}|{st.st_size}|{st.st_mtime_ns}|{ss:.3f}|{dur:.3f}|{filt}".encode())
    out = cache / f"{key.hexdigest()[:24]}.mp4"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp.mp4")
        ffmpeg(["-ss", f"{ss:.4f}", "-i", src, "-t", f"{dur + 2 * EXTRACT_PAD_S:.4f}", "-filter_complex", filt,
                "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p",
                "-threads", "2", str(tmp)])
        tmp.rename(out)
    return str(out), round(t0 - ss, 4)


# ------------------------------------------------------------------------------------------- plan ----

def intro_shots(a: float, b: float, n: int, fps: int, segs: list[Segment]
                ) -> list[tuple[float, int, float, float]]:
    """An intro piece [a, b] (n frames) split at its camera cuts -> [(source start, frames, subject_x, subject_y)],
    so each shot gets its own 9:16 crop over its subject. One piece at the centre if the source has no segments."""
    segs = sorted((g for g in segs if g.end > a and g.start < b), key=lambda g: g.start)
    if not segs:
        return [(a, n, 0.5, 0.5)]
    shots: list[list] = []  # [start, end, shot_index, [(overlap, sx, sy)]]
    for g in segs:
        lo, hi = max(a, g.start), min(b, g.end)
        if shots and shots[-1][2] == g.shot_index:
            shots[-1][1] = hi
            shots[-1][3].append((hi - lo, g.subject_x, g.subject_y))
        else:
            if shots:
                shots[-1][1] = lo
            shots.append([lo, hi, g.shot_index, [(hi - lo, g.subject_x, g.subject_y)]])
    shots[0][0], shots[-1][1] = a, b
    out, done = [], 0
    for i, (_lo, hi, _k, subj) in enumerate(shots):
        end = n if i == len(shots) - 1 else min(n, int(round((hi - a) * fps)))
        k = end - done
        if k <= 0:
            continue
        w = sum(o for o, _x, _y in subj) or 1.0
        out.append((round(a + done / fps, 4), k, sum(o * x for o, x, _y in subj) / w,
                    sum(o * y for o, _x, y in subj) / w))
        done = end
    return out


def in_point(start: float, lo: float, hi: float, need: float) -> tuple[float, float]:
    """(source in-point, speed) for `need` seconds of a shot spanning [lo, hi], wanted from `start` (the part the
    picker saw). Play it from `start` if it lasts; else slow it (down to MIN_SPEED); only then move the in-point
    back (shot detection can miss a dissolve, so earlier in a 'shot' may be another picture)."""
    if start + need <= hi + 1e-3:
        return start, 1.0
    if start + need * MIN_SPEED <= hi + 1e-3:
        return start, (hi - start) / need
    t0 = max(lo, hi - need * MIN_SPEED)
    return t0, max(MIN_SPEED, min(1.0, (hi - t0) / need))


def lit_start(src: str, start: float, mid: float, ratio: float = 0.55, step: float = 0.1) -> float:
    """The first time from `start` whose picture is at least `ratio` as bright as the frame at `mid` (skips a fade
    in from black that the picker, judging the middle frame, could not see). `start` if it can't be read."""
    cap = cv2.VideoCapture(src)
    try:
        def luma(t: float) -> float | None:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            return float(cv2.cvtColor(cv2.resize(frame, (64, 36)), cv2.COLOR_BGR2GRAY).mean()) if ok else None

        ref = luma(mid)
        if not ref or ref < 30:
            return start
        t = start
        while t < mid:
            y = luma(t)
            if y is None or y >= ratio * ref:
                return round(t, 3)
            t += step
        return round(mid, 3)
    finally:
        cap.release()


def build_plan(tpl: Template, spec: RemakeSpec, intro_src: dict[str, str], picks: dict[int, Segment],
               extents: dict[str, tuple[float, float]], cache: Path, black: Path, notes: list[str],
               crops: dict[str, list[int]] | None = None, segments: list[Segment] | None = None) -> EditPlan:
    fps = tpl.fps
    style = load_style(tpl.style)
    intro_frames = sum(spec.intro.frames(fps))
    slots = timeline(tpl, intro_frames)
    clips: list[Clip] = []
    impacts: list[Impact] = []
    tracks: list[Track] = []
    gcache = cache / "remake_grade"

    def add(n: int, at: int, src: str, start: float, seg_id: str, world: str, *, speed: float = 1.0,
            sx: float = 0.5, sy: float = 0.5, avoid=(), section: str = "", role: str = "") -> Clip:
        need = n / fps * speed
        path, s0 = graded_extract(src, start, need, world, tpl, gcache, (crops or {}).get(src))
        c = Clip(id=f"c{len(clips):03d}", src=f"clips/c{len(clips):03d}.mp4", from_frame=at, duration_frames=n,
                 speed=speed, section=section, role=role,
                 source=ClipSource(path=path, start=s0, duration=round(need, 4), segment_id=seg_id,
                                   subject_x=sx, subject_y=sy, avoid_boxes=[list(b) for b in avoid]))
        clips.append(c)
        return c

    at = 0
    for (p, a, b), n in zip(spec.intro.pieces(), spec.intro.frames(fps), strict=True):
        src = intro_src.get(p, p)
        for t, k, sx, sy in intro_shots(a, b, n, fps, [g for g in (segments or []) if g.source == src]):
            sx = spec.intro.focus_x(t, t + k / fps, sx)
            add(k, at, src, t, "intro", spec.intro.world, sx=sx, sy=sy, section="intro", role="intro")
            at += k
    for ts in slots:
        if ts.slot.world == "black":
            add(ts.n, ts.at, str(black), 0.0, "black", "none", section="outro")
            continue
        seg = picks.get(ts.index)
        if seg is None:
            add(ts.n, ts.at, str(black), 0.0, "black", "none", section="missing")
            notes.append(f"slot {ts.index}: no footage; black")
            continue
        lo, hi = extents.get(seg.id, (seg.start, seg.end))
        need = ts.n / fps
        start = lit_start(seg.source, seg.start, (seg.start + seg.end) / 2)
        if start > seg.start + 1e-3:
            notes.append(f"slot {ts.index}: {seg.id} fades in; starts {start - seg.start:.2f}s later")
        t0, speed = in_point(start, lo, hi, need)
        if speed < 0.999:
            notes.append(f"slot {ts.index}: {seg.id} is {hi - t0:.2f}s for {need:.2f}s; slowed to {speed:.2f}x")
        section = "drop" if ts.at >= intro_frames + (tpl.drop - tpl.pivot) else "pivot"
        c = add(ts.n, ts.at, seg.source, t0, seg.id, ts.slot.world, speed=speed, sx=seg.subject_x,
                sy=seg.subject_y, avoid=[*seg.overlay_boxes], section=section, role=ts.slot.want[:40])
        if "flash_in" in ts.slot.fx:
            impacts.append(Impact(frame=ts.at, kind="flash", intensity=1.0, duration_frames=8))
        if "glitch" in ts.slot.fx:
            a, b = ts.at, ts.at + ts.n
            c.transition_in = Transition(kind="glitch", frames=0)
            tracks.append(Track(target="global", prop="glitch", keyframes=[
                Keyframe(frame=a, value=0.0, easing="hold"), Keyframe(frame=a + 1, value=0.9, easing="linear"),
                Keyframe(frame=b - 2, value=0.55, easing="linear"), Keyframe(frame=b, value=0.0, easing="linear")]))
            tracks.append(Track(target="global", prop="rgbSplit", keyframes=[
                Keyframe(frame=a, value=0.0, easing="hold"), Keyframe(frame=a + 1, value=16.0, easing="linear"),
                Keyframe(frame=b, value=4.0, easing="linear")]))
    total = slots[-1].at + slots[-1].n if slots else intro_frames
    texts = []
    outro = next((ts for ts in slots if ts.slot.world == "black"), None)
    if spec.outro_text and outro is not None:
        a = outro.at + 12
        texts.append(TextOverlay(text=spec.outro_text, from_frame=a, duration_frames=max(15, min(75, total - a - 20)),
                                 preset="title", position="center"))
    ref_len = tpl.end / fps
    notes.append(f"length {total / fps:.2f}s (reference {ref_len:.2f}s; intro {intro_frames / fps:.2f}s vs the "
                 f"reference's {tpl.pivot / fps:.2f}s)")
    mix, mus_path = audio_mix(tpl, spec, intro_frames, total, style, cache)
    # standing rules (introflow): in song mode the song plays from the intro's first frame (opening bars looped
    # if its lead is short, a quiet opening lifted); every remake's intro -> pivot cut flows (push in, settle;
    # a reverse swell only in song mode -- the reference's own audio brings its pivot in)
    if 0 < intro_frames < total:
        from .introflow import bed_lift, flow_cut, lead_fill

        beat_s = 0.5
        if spec.audio.mode == "song" and mix.music:
            from .audio import analyze_audio

            an = analyze_audio(spec.audio.path)
            beat_s = 60.0 / max(an.tempo, 1.0)
            loops, main = lead_fill(mix.music[0], 0, an.beats, an.tempo, fps)
            if loops:
                mix.music = [*loops, main, *mix.music[1:]]
                notes.append(f"song's lead is shorter than the intro: its opening bars loop under the start "
                             f"({len(loops)} piece(s)) so it plays from frame 0")
            mix.automation = bed_lift([m for m in mix.music if m.path == spec.audio.path], 0, intro_frames, fps)
            if mix.automation:
                notes.append(f"quiet song opening lifted up to {max(x.gain_db for x in mix.automation):.0f} dB "
                             "under the intro")
        notes.extend(flow_cut(clips, tracks, mix.sfx, intro_frames, fps, beat_s, swell=spec.audio.mode == "song"))
    if mix.dialogue:
        # the intro's last line lands on its clean voice and no duck buries the song (introflow, 2026-11-30)
        from .introflow import bed_level, clean_handovers

        notes.extend(clean_handovers(mix.dialogue, fps, beat_s if 0 < intro_frames < total else 0.5, total))
        try:
            notes.extend(bed_level(mix, fps, total))
        except Exception as exc:  # noqa: BLE001 - a level measurement must never block a plan
            notes.append(f"bed level not measured ({exc})")
    look = Look(grade=style.grade, text=style.text, flash_color=style.impacts.flash_color,
                flash_opacity=style.impacts.flash_opacity, flash_mode=style.impacts.flash_mode,
                shake_px=style.impacts.shake_px, punch_scale=style.motion.punch_scale, grain=GRAIN)
    beats = sorted({c.from_frame for c in clips[1:]})
    plan = EditPlan(
        fps=fps, width=1080, height=1920, duration_frames=total,
        audio=AudioTrack(src="audio.wav", source_path=mus_path, start=mix.music[0].src_start if mix.music else 0.0,
                         end=mix.music[-1].src_end if mix.music else 0.0, mix=mix),
        look=look, clips=clips, impacts=impacts, texts=texts, tracks=tracks, beat_frames=beats,
        meta=PlanMeta(style=style.name, topic=spec.topic, tempo=0.0, seed=spec.seed,
                      window_start=0.0, window_end=total / fps, director="remake",
                      notes=[f"remake of template {tpl.name}", *notes]))
    from .droplift import guard

    plan.meta.notes.extend(guard(plan, cache / "audio"))  # the template's drop is the loudest moment
    from . import opening

    opening.warn(plan)  # nobody speaks and nothing is written in the first second
    return plan


def isolate_voice(path: str, start: float, end: float, cache: Path) -> tuple[str, float, float]:
    """The voice of [start, end] of `path` without its music/effects (demucs two-stem separation, cached)
    -> (wav path, start, end inside it). Falls back to the original audio if demucs is unavailable."""
    import subprocess
    import sys

    st = Path(path).stat()
    pad = 0.5
    ss = max(0.0, start - pad)
    key = hashlib.sha1(f"voice-v1|{path}|{st.st_size}|{st.st_mtime_ns}|{ss:.3f}|{end:.3f}".encode()).hexdigest()[:20]
    out = cache / f"{key}.wav"
    if not out.exists():
        work = cache / f"{key}.work"
        work.mkdir(parents=True, exist_ok=True)
        clip = work / "clip.wav"
        ffmpeg(["-ss", f"{ss:.4f}", "-i", path, "-t", f"{end + pad - ss:.4f}", "-vn", "-ac", "2", "-ar", "44100",
                str(clip)])
        proc = subprocess.run([sys.executable, "-m", "demucs", "--two-stems", "vocals", "-n", "htdemucs_ft", "-j", "2",
                               "-o", str(work), str(clip)], capture_output=True, text=True)
        stem = work / "htdemucs_ft" / "clip" / "vocals.wav"
        if proc.returncode != 0 or not stem.exists():
            log.warning("demucs failed for %s (%s); using the original audio", path, proc.stderr[-300:])
            return path, start, end
        stem.rename(out)
    return str(out), round(start - ss, 4), round(end - ss, 4)


def audio_mix(tpl: Template, spec: RemakeSpec, intro_frames: int, total: int, style,
              cache: Path | None = None) -> tuple[AudioMix, str]:
    fps = tpl.fps
    a = spec.audio
    vcache = (cache or get_settings().work_dir / "cache") / "voice"
    intro_pieces = []
    at = 0
    for (pp, p0, p1), n in zip(spec.intro.pieces(), spec.intro.frames(fps), strict=True):
        ip, i0, i1 = (spec.intro.audio_path if spec.intro.audio_path and pp == spec.intro.path else pp), p0, p1
        if a.mode == "song" and spec.intro.isolate:
            ip, i0, i1 = isolate_voice(ip, i0, i1, vcache)
        intro_pieces.append(DialoguePiece(path=ip, src_start=i0, src_end=i1, at_frame=at, gain_db=spec.intro.gain_db,
                                          duck_db=0.0 if a.mode == "reference" else a.duck_db))
        at += n
    tail = (total - intro_frames) / fps
    fade = min(60, max(2, total - (intro_frames + tpl.slots[-1].from_ - tpl.pivot))) \
        if tpl.slots and tpl.slots[-1].world == "black" else 30
    if a.mode == "reference":
        music = [MusicPiece(path=a.path, src_start=round(tpl.pivot / fps, 4),
                            src_end=round(tpl.pivot / fps + tail, 4), at_frame=intro_frames, gain_db=a.gain_db,
                            fade_in_frames=1, fade_out_frames=fade)]
        dialogue = list(intro_pieces)
    else:
        s0 = a.song_at_pivot - intro_frames / fps
        at = 0
        if s0 < 0:  # the song starts late, on a whole frame, its pivot still exactly on the cut
            at = math.ceil(round(-s0 * fps, 6))
            s0 = round(s0 + at / fps, 6)
        music = [MusicPiece(path=a.path, src_start=round(s0, 4), src_end=round(a.song_at_pivot + tail, 4),
                            at_frame=at, gain_db=a.gain_db, fade_in_frames=6, fade_out_frames=fade)]
        dialogue = list(intro_pieces)
        for p in a.speech:
            pp, p0, p1 = (isolate_voice(p.path, p.start, p.end, vcache) if p.isolate else (p.path, p.start, p.end))
            dialogue.append(DialoguePiece(path=pp, src_start=p0, src_end=p1,
                                          at_frame=intro_frames + to_frames(p.at, fps), gain_db=p.gain_db,
                                          duck_db=a.duck_db if p.duck_db is None else p.duck_db,
                                          reverb=p.reverb))
    return AudioMix(music=music, dialogue=dialogue, bass_db=style.audio.bass_db,
                    target_lufs=style.audio.target_lufs), a.path


# -------------------------------------------------------------------------------------------- run ----

def remake(project: Path, *, spec_path: Path | None = None, scale: float = 0.5, render: bool = True,
           final: bool = False, name: str | None = None) -> Path:
    """Build (and render) the remake for `project`; returns the job dir."""
    from .ai.gemini import make_client
    from .compiler import black_clip
    from .create import build_library

    s = get_settings()
    cache = s.work_dir / "cache"
    spec = load_spec(project, spec_path)
    check_one_intro(spec)
    edge_notes = clean_intro_edges(spec, cache)
    for n in edge_notes:
        print(n, flush=True)
    tpl = load_template(spec.template)
    retimed = ""
    if spec.audio.mode == "song" and spec.audio.drop is not None:
        from .audio import analyze_audio

        spec.audio.song_at_pivot = song_at_pivot_for(tpl, spec.audio.drop)
        a = analyze_audio(spec.audio.path)
        tpl, moved = retime(tpl, a.beats, spec.audio.song_at_pivot, spec.audio.snap)
        retimed = (f"retimed to {Path(spec.audio.path).name} ({a.tempo:.0f} bpm): drop at {spec.audio.drop:.2f}s, "
                   f"{moved}/{len(tpl.slots)} cuts moved onto its beats")
        print(retimed, flush=True)
    label = name or (spec_path.stem if spec_path else "remake")
    job = s.work_dir / "jobs" / f"{time.strftime('%Y%m%d-%H%M%S')}-{label}-{project.name}"
    job.mkdir(parents=True, exist_ok=True)
    (job / "spec.json").write_text(spec.model_dump_json(indent=1))
    client = make_client()
    extra = [Path(p) for p, _a, _b in spec.intro.pieces()]
    lib = build_library(project, client, cache, transcribe_speech=False, topic=spec.topic, extra_videos=extra)
    original_of = {mezz: orig for orig, mezz in lib.paths.items()}
    intro_src = {p: lib.paths.get(str(Path(p).resolve()), p) for p, _a, _b in spec.intro.pieces()}
    cands = candidates(lib.usable, spec, original_of)
    intro_frames = sum(spec.intro.frames(tpl.fps))
    slots = timeline(tpl, intro_frames)
    extents = shot_extents(lib.segments)
    picks, notes = pick_shots(slots, cands, spec, tpl, client, cache, tpl.fps, extents)
    (job / "picks.json").write_text(json.dumps(
        [{"slot": i, "world": tpl.slots[i].world, "want": tpl.slots[i].want, "segment": seg.id,
          "source": Path(original_of.get(seg.source, seg.source)).name, "start": seg.start,
          "description": (seg.tags or {}).get("description", "")} for i, seg in sorted(picks.items())], indent=1))
    black = black_clip(cache / "black_1080x1920.mp4", fps=tpl.fps, seconds=30.0)
    if retimed:
        notes.append(retimed)
    notes.extend(edge_notes)
    crops = crops_for([seg.source for seg in picks.values()], spec, original_of)
    plan = build_plan(tpl, spec, intro_src, picks, extents, cache, black, notes, crops, lib.segments)
    (job / "plan.json").write_text(plan.model_dump_json(indent=1))
    print(f"plan: {plan.duration_frames / plan.fps:.2f}s (reference {tpl.end / tpl.fps:.2f}s), {len(plan.clips)} clips "
          f"-> {job / 'plan.json'}", flush=True)
    if render:
        out = render_plan_to(plan, job / ("final" if final else "preview"), scale=1.0 if final else scale)
        print(f"video: {out}", flush=True)
        import shutil

        seen = s.output_dir / "unreviewed" / (spec.group or project.name)
        seen.mkdir(parents=True, exist_ok=True)
        dest = seen / f"{time.strftime('%H%M')}-{label}-{'FULL' if final else 'preview'}.mp4"
        shutil.copy2(out, dest)
        print(f"unreviewed: {dest}", flush=True)
        if final:
            dest = s.output_dir / project.name / f"{project.name}-{label}-{tpl.name}.mp4"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out, dest)
            print(f"output: {dest}", flush=True)
    print(f"gemini {client.usage.to_dict() if hasattr(client.usage, 'to_dict') else client.usage}", flush=True)
    return job


def render_plan_to(plan: EditPlan, cdir: Path, *, scale: float) -> Path:
    from .prep import prep_all
    from .render import render_plan
    from .verify import verify_video

    cdir.mkdir(parents=True, exist_ok=True)
    prep_all(plan, cdir / "public", scale=scale, cache_dir=get_settings().work_dir / "cache" / "proxies")
    out = cdir / ("preview.mp4" if scale < 1 else "final.mp4")
    render_plan(plan, cdir, out, scale=scale)
    rep = verify_video(out, width=round(plan.width * scale / 2) * 2, height=round(plan.height * scale / 2) * 2,
                       fps=plan.fps, expected_duration=plan.duration_frames / plan.fps)
    (cdir / "verify.json").write_text(json.dumps(rep.to_dict(), indent=1))
    return out

"""Treatments: edits that start from an artistic premise (docs/PLAN.md, S1).

A treatment is a story spec (story.py) with a premise and a technique that is built into the cut, not painted
over a finished montage. The premise names the idea, why it belongs to this subject, and its setup / turn /
payoff; `taste.check_spec` refuses a technique without a why.

Techniques (each resolved from measured features, all timing in integer frames, same inputs => same plan):

chant   The subject's own words become the song's build. Steps of the beat grid before the drop each say one or
        more named source spans ("hits") on a subdivision of the beat (every 4 beats, 2, 1/2, 1/4 ...), so a
        sentence accelerates into a stutter, falls silent and the drop lands on the frame after. The picture is the
        speaker saying that word, punched in step by step. Under the chant the song can play as its instrumental
        stem (demucs), so its own vocals never talk over the subject; the full song returns on the drop.

before  Silent picture shots laid on the beat grid so the last one ends exactly on the drop (each `beats` long);
        `hush` mutes the song for that many beats before the drop (the held breath a drop needs).
        src "@black" is a black frame (an afterimage glows on it).

afterimage  Bright frames burn into the screen like a retinal afterimage and stay there in the complementary
        colour, fading in beats and swelling on the kick, until a clear beat (afterimage.py).

window  The subject's silhouette (Apple Vision person matte) becomes a window onto a second source: their work,
        their memory, what they see (window.py). Each window names a beat inside the shot and the layer.

Usage:
    .venv/bin/python -m edit_engine.treatment assets/X/treatment/NAME.json [--plan-only] [--animatic]
A render goes to output/studio/<name>.mp4 at full size (one render per edit: no preview-then-final), then
`taste check` runs on it and its findings are written beside the video.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from .afterimage import Afterimage
from .config import get_settings
from .edl import DialoguePiece, EditPlan, Impact, MusicPiece, TextOverlay
from .story import FPS, Shot, StorySpec, to_frames
from .window import Window

# ------------------------------------------------------------------------------------------------ spec ----


class Premise(BaseModel):
    idea: str  # one sentence: what the edit is
    why: str  # why this technique belongs to this subject (not to any subject)
    setup: str = ""
    turn: str = ""
    payoff: str = ""
    edit_type: str = ""  # rage, hype, aura, sad, ironic ... (CLAUDE.md music pairing)


class Hit(BaseModel):
    """A named span of a source the chant can say: [start, end] are the words (source seconds)."""

    src: str | None = None  # default: chant.src
    start: float
    end: float
    text: str = ""  # what is said (on-screen word); "" = no text
    x: float = 0.5  # the mouth / face (crop centre)
    y: float = 0.42
    snap: bool = True  # move start to the speech onset within SNAP_S (whisper word times are +-0.1 s)


class Step(BaseModel):
    """A stretch of the beat grid. `say` names hits, cycled once per subdivision; empty = picture without voice."""

    beats: float
    every: float | None = None  # beats per hit (None = one hit for the whole step)
    say: list[str] = Field(default_factory=list)
    audio: bool = True  # False: the picture of the hit, silent (a held breath before the drop)
    speed: float = 1.0  # picture speed (< 1 = slow motion)
    zoom: tuple[float, float] = (1.0, 1.0)  # punch-in at the step's first and last hit
    text: bool = False  # the hit's words stamped big on screen, cut on its frames
    flash: bool = False  # a flash on the step's first frame
    music: bool = True  # False: the song is silent under this step


class Chant(BaseModel):
    src: str
    hits: dict[str, Hit]
    steps: list[Step]
    lead: float = 0.04  # picture and voice start this long before the word onset
    tail: float = 0.10  # the voice runs this long past a hit's last word (if the slot is long enough)
    gain_db: float = 0.0
    duck_db: float = -4.0  # song under the voice (the voice is the rhythm, so only a little)
    voice_only: bool = False
    music: Literal["song", "instrumental"] = "instrumental"
    bed_db: float = -3.0  # the song under the chant sits this much lower, so the drop is the loudest moment
    text_y: float = 0.74
    text_color: str = "#ffffff"
    text_font: str = ""
    crop_bottom: float | None = None


class Treatment(StorySpec):
    premise: Premise
    chant: Chant | None = None
    before: list[Shot] = Field(default_factory=list)  # silent beat-length shots that end on the drop
    hush: float = 0.0  # beats before the drop with the song silent
    afterimage: Afterimage | None = None
    window: list[Window] = Field(default_factory=list)  # silhouette windows (window.py)


BLACK = "@black"
EXTRA = {"premise", "chant", "before", "hush", "afterimage", "window"}  # Treatment fields that are not StorySpec fields


# --------------------------------------------------------------------------------------------- helpers ----

SNAP_S = 0.12


def beat_time(beats: list[float], x: float) -> float:
    """Song time of fractional beat index x (linear between beats, extrapolated by the last interval)."""
    b = np.asarray(beats, float)
    if x <= 0:
        return float(b[0] + x * (b[1] - b[0]))
    if x >= len(b) - 1:
        return float(b[-1] + (x - len(b) + 1) * (b[-1] - b[-2]))
    i = int(np.floor(x))
    return float(b[i] + (x - i) * (b[i + 1] - b[i]))


def snap_onset(path: Path, t: float, window: float = SNAP_S) -> float:
    """The speech onset nearest `t` within +-window (librosa onsets on the source audio, backtracked to the rise),
    or `t` when there is none."""
    import librosa

    from .mixer import decode

    sr = 16000
    a = max(0.0, t - window - 0.25)
    y = decode(path, start=a, duration=2 * window + 0.5, sr=sr, channels=1)[:, 0]
    if y.size < sr // 10 or float(np.max(np.abs(y))) < 1e-4:
        return t
    hop = 64
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    on = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop, backtrack=True, units="time")
    cands = [a + float(o) for o in on if abs(a + float(o) - t) <= window]
    return min(cands, key=lambda o: abs(o - t)) if cands else t


def _speech_lufs(path: Path, start: float, end: float) -> float:
    """Loudness of a soundbite exactly as mixer.py measures it before levelling (80 Hz high-pass, compression,
    gated integrated loudness, short pieces padded to one 400 ms block)."""
    from scipy import signal

    from .mixer import SR, _compress_speech, decode, integrated_lufs

    n = int(round((end - start) * SR))
    mono = decode(path, start=start, duration=n / SR + 0.05, channels=1)[:n, 0]
    if len(mono) < n:
        mono = np.concatenate([mono, np.zeros(n - len(mono), np.float32)])
    mono = signal.sosfilt(signal.butter(2, 80, "high", fs=SR, output="sos"), mono).astype(np.float32)
    return integrated_lufs(_compress_speech(mono))


def instrumental(song: Path, t0: float, t1: float, out_dir: Path) -> tuple[Path, float]:
    """The song's accompaniment (demucs: everything but vocals) over [t0, t1] as a wav, cached by song identity
    and span. Returns (path, file start in song seconds)."""
    from .mixer import SR, decode
    from .voice import separate

    st = song.stat()
    key = hashlib.sha1(f"{song.resolve()}|{st.st_size}|{int(st.st_mtime)}|{t0:.3f}|{t1:.3f}".encode()).hexdigest()[:12]
    out = out_dir / f"{song.stem}.inst-{key}.wav"
    if not out.exists():
        import soundfile as sf

        stereo = decode(song, start=t0, duration=t1 - t0, sr=SR, channels=2)
        _v, acc = separate(stereo, SR)
        out_dir.mkdir(parents=True, exist_ok=True)
        sf.write(out, acc, SR)
    return out, t0


def _file_lufs(path: Path) -> float:
    from .mixer import decode, integrated_lufs

    return integrated_lufs(decode(path, channels=2))


# ----------------------------------------------------------------------------------------------- chant ----


@dataclass
class HitSlot:
    name: str
    hit: Hit
    src: Path
    start: float  # picture start (source s): the snapped onset - lead
    frames: int
    step: int
    audio: bool
    zoom: float
    text: bool
    flash: bool
    music: bool
    speed: float
    zoom_to: float  # a single-hit step pushes from zoom to zoom_to; subdivided steps hold each hit's zoom
    voice_start: float = 0.0  # where the hit's voice starts (source s): the onset - lead, whatever the picture does


def drop_index(beats: list[float], drop: float) -> int:
    i = int(np.argmin(np.abs(np.asarray(beats) - drop)))
    if abs(beats[i] - drop) > 0.08:
        raise ValueError(f"song drop {drop:.2f}s is not on a beat (nearest {beats[i]:.2f}s)")
    return i


def drop_position(beats: list[float], drop: float) -> float:
    """Beat index of the drop: the beat's own index when the drop is on one (drop_index), else fractional between
    its neighbours (a bass that enters on the 'and', like ski slopes at 10.13 s). For hush / afterimage / window."""
    b = np.asarray(beats, float)
    i = int(np.argmin(np.abs(b - drop)))
    if abs(b[i] - drop) <= 0.08 or len(b) < 2:
        return float(i)
    j = int(np.searchsorted(b, drop)) - 1
    j = min(max(j, 0), len(b) - 2)
    return j + (drop - b[j]) / (b[j + 1] - b[j])


def chant_slots(chant: Chant, project: Path, beats: list[float], drop: float,
                onset=snap_onset, cuts=None) -> tuple[list[HitSlot], list[str]]:
    """The chant laid on the beat grid so that it ends exactly on the drop. Frame lengths come from differences of
    to_frames(drop - beat time), so every boundary is the beat's own frame counted back from the drop. `cuts(src,
    t0, t1)` (story.source_cuts) keeps each voiced hit's picture inside one camera shot."""
    notes: list[str] = []
    di = drop_index(beats, drop)
    total = sum(s.beats for s in chant.steps)
    x = -total
    slots: list[HitSlot] = []
    onsets: dict[str, float] = {}

    def back(xb: float) -> int:  # frames from beat position xb (relative to the drop) to the drop
        return to_frames(drop - beat_time(beats, di + xb))

    last_name = None
    for si, step in enumerate(chant.steps):
        every = step.every or step.beats
        k = max(1, int(round(step.beats / every)))
        for j in range(k):
            x0, x1 = x + j * every, x + min(step.beats, (j + 1) * every)
            n = back(x0) - back(x1)
            if n < 1:
                notes.append(f"step {si} hit {j}: shorter than a frame, skipped")
                continue
            name = step.say[j % len(step.say)] if step.say else last_name
            if name is None:
                raise ValueError(f"step {si} says nothing and no hit precedes it")
            hit = chant.hits[name]
            src = (project / (hit.src or chant.src)).resolve()
            if name not in onsets:
                onsets[name] = onset(src, hit.start) if hit.snap else hit.start
                if abs(onsets[name] - hit.start) > 1e-3:
                    notes.append(f"hit {name}: onset {hit.start:.2f} -> {onsets[name]:.3f}s")
            z0, z1 = step.zoom
            z = z0 + (z1 - z0) * (j / (k - 1) if k > 1 else 0.0)
            zt = z1 if k == 1 else z
            start = max(0.0, onsets[name] - chant.lead)
            if not step.say:  # a silent continuation of the last hit's picture
                prev = slots[-1]
                start = prev.start + prev.frames / FPS * prev.speed
            slot = HitSlot(name, hit, src, round(start, 4), n, si, step.audio and bool(step.say), round(z, 4),
                           step.text and bool(step.say), step.flash and j == 0, step.music, step.speed, round(zt, 4),
                           voice_start=round(start, 4))
            if cuts is not None and step.say:
                keep_in_shot(slot, cuts(str(src), slot.start - 0.1, slot.start + n / FPS + 0.2), notes)
            slots.append(slot)
            last_name = name
        x += step.beats
    return slots, notes


def keep_in_shot(slot: HitSlot, cuts: list[float], notes: list[str], min_speed: float = 0.75) -> None:
    """A hit's picture must not run into the source's next camera shot. The voice is placed separately and keeps
    its 1x timing, so the picture is slowed a little to end before the cut (lips drift by a few frames at the end),
    or, when that would be too slow, it starts earlier."""
    need = slot.frames / FPS * slot.speed
    nxt = min([c for c in cuts if slot.start + 0.02 < c < slot.start + need], default=None)
    if nxt is None:
        return
    room = nxt - 1.5 / FPS - slot.start
    if room / need >= min_speed:
        slot.speed = round(slot.speed * room / need, 4)
        notes.append(f"hit {slot.name}: picture slowed to {slot.speed:.2f}x to end before the cut at {nxt:.2f}s")
    else:
        slot.start = round(nxt - 1.5 / FPS - need, 4)
        notes.append(f"hit {slot.name}: picture starts at {slot.start:.2f}s to end before the cut at {nxt:.2f}s")


def chant_shots(chant: Chant, slots: list[HitSlot], project: Path) -> list[Shot]:
    out = []
    for s in slots:
        rel = str(s.src.relative_to(project.resolve())) if s.src.is_relative_to(project.resolve()) else str(s.src)
        out.append(Shot(src=rel, start=s.start, end=round(s.start + s.frames / FPS * s.speed, 6), speed=s.speed,
                        x=s.hit.x, y=s.hit.y, zoom=max(1.0, s.zoom),
                        zoom_to=max(1.0, s.zoom_to) if abs(s.zoom_to - s.zoom) > 1e-4 else None,
                        track=s.frames >= 30 and max(s.zoom, s.zoom_to) <= 1.0, crop_bottom=chant.crop_bottom))
    return out


def _apply_chant(plan: EditPlan, t: Treatment, chant: Chant, slots: list[HitSlot], first: int, song: Path,
                 beats: list[float], drop: float, project: Path, notes: list[str]) -> None:
    """Voice, text, flashes and the music edit for the chant clips plan.clips[first:first + len(slots)]."""
    clips = plan.clips[first: first + len(slots)]
    chant_at = clips[0].from_frame
    story_end = clips[-1].from_frame + clips[-1].duration_frames
    full: dict[str, float] = {}
    for c, s in zip(clips, slots, strict=True):
        c.section = "build"
        if not c.source.track:  # a static crop exactly at the hit's face (prep's default would bias to centre)
            need = s.frames / FPS * s.speed
            c.source.track = [[s.start, s.hit.x, s.hit.y, max(1.0, s.zoom)],
                              [round(s.start + need, 4), s.hit.x, s.hit.y, max(1.0, s.zoom_to)]]
        if s.audio:
            v0 = s.voice_start
            end = min(v0 + s.frames / FPS, s.hit.end + chant.tail)
            if end - v0 > 0.02:
                key = f"{s.src}|{s.name}"
                if key not in full:
                    full[key] = _speech_lufs(s.src, v0 + chant.lead, s.hit.end + chant.tail)
                part = _speech_lufs(s.src, v0, end)
                # the mixer levels each piece by its own loudness; give every slice the whole hit's gain instead
                comp = (part - full[key]) if np.isfinite(part) and np.isfinite(full[key]) else 0.0
                plan.audio.mix.dialogue.append(DialoguePiece(
                    path=str(s.src), src_start=v0, src_end=round(end, 4), at_frame=c.from_frame,
                    gain_db=round(chant.gain_db + comp, 2), duck_db=chant.duck_db, voice_only=chant.voice_only))
        if s.text and s.hit.text:
            plan.texts.append(TextOverlay(text=s.hit.text, from_frame=c.from_frame, duration_frames=c.duration_frames,
                                          preset="impact", y=chant.text_y, color=chant.text_color,
                                          font_family=chant.text_font, case="upper", shadow="lift"))
        if s.flash:
            plan.impacts.append(Impact(frame=c.from_frame, kind="flash", intensity=0.9, duration_frames=3))
    plan.impacts.sort(key=lambda i: i.frame)
    plan.audio.mix.dialogue.sort(key=lambda d: d.at_frame)

    # the music edit: nothing before the chant; under it the instrumental (or the song), silent where a step says
    # so; the full song from the drop on.
    old = plan.audio.mix.music[0]
    s0 = drop - (story_end - chant_at) / FPS  # song time at the chant's first frame
    pieces: list[MusicPiece] = []
    if chant.music == "instrumental":
        ipath, f0 = instrumental(song, max(0.0, s0 - 1.0), drop + 0.5, project / "music" / "stems")
        comp = round(_file_lufs(ipath) - _file_lufs(song), 2)  # the mixer stages each file by its own loudness
        notes.append(f"chant over the instrumental stem {ipath.name} ({comp:+.1f} dB file loudness vs the song)")
    else:
        ipath, f0, comp = song, 0.0, 0.0
    runs: list[tuple[int, int]] = []  # [frame, frame) where the song plays under the chant
    for c, s in zip(clips, slots, strict=True):
        if not s.music:
            continue
        if runs and runs[-1][1] == c.from_frame:
            runs[-1] = (runs[-1][0], c.from_frame + c.duration_frames)
        else:
            runs.append((c.from_frame, c.from_frame + c.duration_frames))
    for a, b in runs:
        ta = s0 + (a - chant_at) / FPS
        pieces.append(MusicPiece(path=str(ipath), src_start=round(ta - f0, 4), src_end=round(ta - f0 + (b - a) / FPS, 4),
                                 at_frame=a, gain_db=round(old.gain_db + comp + chant.bed_db, 2),
                                 fade_in_frames=1 if a == chant_at else 0,
                                 fade_out_frames=0))
    after = plan.duration_frames - story_end
    if after > 0:
        pieces.append(MusicPiece(path=str(song), src_start=round(drop, 4), src_end=round(drop + after / FPS, 4),
                                 at_frame=story_end, gain_db=old.gain_db, fade_out_frames=old.fade_out_frames))
    plan.audio.mix.music = pieces
    plan.audio.start = round(s0, 4)
    notes.append(f"chant {len(slots)} hits over {(story_end - chant_at) / FPS:.2f}s, frames {chant_at}-{story_end}; "
                 f"drop at frame {story_end} (song {drop:.2f}s)")


# ---------------------------------------------------------------------------------- before / hush / black ----


def black_source(cache: Path, w: int = 1080, h: int = 1920) -> Path:
    import subprocess

    from .media import require_binary

    out = cache / "afterimage" / f"black-{w}x{h}.mp4"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        f"color=c=black:s={w}x{h}:r={FPS}:d=30", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        str(out)], check=True)
    return out


def before_shots(shots: list[Shot], beats: list[float], drop: float) -> tuple[list[Shot], list[int]]:
    """The `before` shots as story shots whose frame lengths are differences of the beat frames counted back from
    the drop, so the last one ends exactly on it (the chant's rule)."""
    di = drop_index(beats, drop)
    total = sum(s.beats or 0 for s in shots)

    def back(xb: float) -> int:
        return to_frames(drop - beat_time(beats, di + xb))

    out, frames, x = [], [], -total
    for i, s in enumerate(shots):
        if not s.beats:
            raise ValueError(f"before shot {i} needs beats")
        n = back(x) - back(x + s.beats)
        out.append(s.model_copy(update={"end": round(s.start + n / FPS * s.speed, 6), "beats": None}))
        frames.append(n)
        x += s.beats
    return out, frames


def hush_music(plan: EditPlan, a: int, b: int) -> None:
    """Silence every music piece over timeline frames [a, b): split it, the far side resuming at the same song
    time it would have reached (the drop stays on its frame)."""
    out: list[MusicPiece] = []
    for m in plan.audio.mix.music:
        n = round((m.src_end - m.src_start) * FPS)
        e = m.at_frame + n
        if e <= a or m.at_frame >= b:
            out.append(m)
            continue
        if m.at_frame < a:
            out.append(m.model_copy(update={"src_end": round(m.src_start + (a - m.at_frame) / FPS, 4),
                                            "fade_out_frames": 1}))
        if e > b:
            out.append(m.model_copy(update={"src_start": round(m.src_start + (b - m.at_frame) / FPS, 4), "at_frame": b,
                                            "fade_in_frames": 0}))
    plan.audio.mix.music = out


# ----------------------------------------------------------------------------------------------- build ----


def build_plan(t: Treatment, project: Path, cache: Path) -> EditPlan:
    from .pipeline import analyze_music
    from .story import build_plan as story_plan

    song = (project / t.song.path).resolve()
    a = analyze_music(song, cache)  # cached; m4a decoded first (libsndfile can't read it)
    notes: list[str] = [f"premise: {t.premise.idea}", f"why: {t.premise.why}"]
    black = str(black_source(cache))

    def unblack(shots: list[Shot]) -> list[Shot]:
        return [x.model_copy(update={"src": black, "track": False}) if x.src == BLACK else x for x in shots]

    spec = StorySpec.model_validate(t.model_dump(exclude=EXTRA))
    spec = spec.model_copy(update={"story": unblack(spec.story), "montage": unblack(spec.montage),
                                   "outro": unblack(spec.outro)})
    slots: list[HitSlot] = []
    if t.window and t.song.drop is None:
        raise ValueError("windows are placed by beat from the drop: give song.drop")
    if t.chant is not None and t.before:
        raise ValueError("a treatment has a chant or before shots, not both: each ends on the drop")
    if t.chant is not None:
        if t.song.drop is None:
            raise ValueError("a chant needs song.drop: it ends on the drop")
        from .story import source_cuts

        slots, n = chant_slots(t.chant, project, list(a.beats), t.song.drop, cuts=source_cuts)
        notes += n
        spec = spec.model_copy(update={"story": [*spec.story, *chant_shots(t.chant, slots, project)]})
    n_before = 0
    if t.before:
        if t.song.drop is None:
            raise ValueError("before shots need song.drop: they end on the drop")
        shots, _ = before_shots(unblack(t.before), list(a.beats), t.song.drop)
        n_before = len(shots)
        spec = spec.model_copy(update={"story": [*spec.story, *shots]})
    plan = story_plan(spec, project, cache)
    if t.chant is not None:
        _apply_chant(plan, t, t.chant, slots, len(t.story), song, list(a.beats), t.song.drop, project, notes)
    if t.song.drop is not None and (t.hush or t.afterimage is not None or t.window):
        pre = len(t.story) + len(slots) + n_before
        drop_frame = plan.clips[pre - 1].from_frame + plan.clips[pre - 1].duration_frames if pre else 0
        beats, di = list(a.beats), drop_position(list(a.beats), t.song.drop)

        def frame_of(x: float) -> int:
            return drop_frame - to_frames(t.song.drop - beat_time(beats, di + x))

        if t.hush:
            hush_music(plan, frame_of(-t.hush), drop_frame)
            notes.append(f"hush: song silent over frames {frame_of(-t.hush)}-{drop_frame} before the drop")
        if t.window:
            from .window import apply as open_windows

            notes += open_windows(plan, t.window, frame_of, project, cache)
        if t.afterimage is not None:
            from .afterimage import apply as burn

            grid = sorted({f for f in (frame_of(i - di) for i in range(len(beats))) if 0 <= f < plan.duration_frames})
            notes += burn(plan, t.afterimage, frame_of, grid, cache)
    if t.song.drop is not None and plan.audio is not None and plan.audio.mix is not None:
        from .droplift import level as lift_drop
        from .taste import drop_seconds

        d = drop_seconds(plan)  # where the taste check will measure it
        if d is not None:
            try:
                notes += lift_drop(plan, round(d * plan.fps), cache / "audio")
            except Exception as exc:  # noqa: BLE001 - a level guard must never block a render
                notes.append(f"drop lift: not measured ({exc})")
    plan.meta.director = "treatment"
    plan.meta.notes = [*notes, *plan.meta.notes]
    return plan


def treatment(spec_path: Path, *, render: bool = True, animatic: bool = False) -> Path:
    from .taste import check, check_spec, format_findings

    s = get_settings()
    raw = json.loads(spec_path.read_text())
    problems = [f for f in check_spec(raw) if f.level == "fail"]
    if problems:
        raise SystemExit("treatment refused: " + "; ".join(f.message for f in problems))
    t = Treatment.model_validate(raw)
    project = spec_path.parent.parent if spec_path.parent.name in ("treatment", "story") else spec_path.parent
    job = s.work_dir / "jobs" / f"{time.strftime('%Y%m%d-%H%M%S')}-treatment-{t.name}"
    job.mkdir(parents=True, exist_ok=True)
    (job / "spec.json").write_text(t.model_dump_json(indent=1))
    plan = build_plan(t, project, s.work_dir / "cache")
    from .captiondesign import make_legible

    plan = make_legible(plan, s.work_dir / "cache")  # plain captions that would not read on their shot change colour
    from . import opening

    opening.warn(plan)  # nobody speaks and nothing is written in the first second
    (job / "plan.json").write_text(plan.model_dump_json(indent=1))
    print(f"plan: {plan.duration_frames / FPS:.2f}s, {len(plan.clips)} clips -> {job / 'plan.json'}", flush=True)
    for n in plan.meta.notes:
        print(f"  note: {n}", flush=True)
    if animatic:
        from .animatic import render_animatic

        print(f"animatic: {render_animatic(job)}", flush=True)
    if render:
        from .remake import render_plan_to

        out = render_plan_to(plan, job / "final", scale=1.0)
        dest = s.output_dir / "studio" / f"{t.name}.mp4"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out, dest)
        shutil.copy2(job / "plan.json", dest.with_suffix(".plan.json"))
        found = check(dest, plan)
        report = format_findings(dest, found)
        dest.with_suffix(".taste.txt").write_text(report + "\n")
        print(report, flush=True)
        (job / "result.json").write_text(json.dumps({"video": str(dest)}, indent=1))
        print(f"output: {dest}", flush=True)
    return job


def main(argv: list[str] | None = None) -> int:
    if argv is None:  # `python -m edit_engine.treatment`: the whole job runs on the Mac mini when it answers
        import sys

        from .remotejob import maybe_run_remote

        maybe_run_remote(sys.argv[1:], module="edit_engine.treatment")
    p = argparse.ArgumentParser(prog="python -m edit_engine.treatment", description=__doc__.split("\n\n")[0])
    p.add_argument("spec", type=Path)
    p.add_argument("--plan-only", action="store_true")
    p.add_argument("--animatic", action="store_true", help="also cut an ffmpeg animatic of the plan (seconds)")
    a = p.parse_args(argv)
    treatment(a.spec, render=not a.plan_only, animatic=a.animatic)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

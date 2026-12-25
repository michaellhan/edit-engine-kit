"""`edit-engine create`: the design-first pipeline (docs/PLAN.md milestone P).

project dir (e.g. assets/palantir) = footage/ + music/ (+ SOURCES.md). Steps:
1. Library: ingest, shot segments, QC, Gemini tags (cached) for every footage source.
2. Speech: word-timed transcripts of sources with speech -> soundbite candidates (rated, cached).
3. Music: each track as-is and slowed (+ reverb) -> measured beat grids -> bar maps.
4. Director (strong model): N complete EditDesigns from playbook + feedback + inventory.
5. Compile each design to an EditPlan v3 (subject tracks computed for the shots it uses), render a preview.
6. Write a review page (candidates side by side, favourites + notes saved for later jobs).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import preflight, qc
from .ai.design import DesignInputs, EditDesign, SoundbiteOption, make_designs
from .ai.footage import apply_tags, tag_segments
from .ai.gemini import make_client
from .ai.refstudy import load_playbook_text
from .ai.uifocus import focus_ui
from .compiler import CompileInputs, MusicRef, SoundbiteRef, black_clip, compile_design, music_option
from .config import get_settings
from .edl import EditPlan
from .ingest import ingest_all
from .media import collect_videos
from .pipeline import analyze_footage, analyze_music
from .scenes import Segment
from .stars import fix_star_words, star_names
from .styles import load_style
from .transcribe import SPEECH_PROMPT  # whole-file transcripts (story spans are cut from them)

log = logging.getLogger(__name__)
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac", ".webm"}
TAG_LIMIT = 470
MAX_DEBAR_UPSCALE = 2.6  # zooming past baked-in letterbox bars may upscale this far before we fit instead
UI_PUSH = 0.94  # a punched-in UI shot starts this much wider and pushes in to its crop over the clip
HOLD_S = 1.5  # clips this long (and the last one) are checked for a passer-by covering the lens (occlusion.py)


@dataclass
class Library:
    segments: list[Segment]
    usable: list[Segment]
    soundbites: dict[str, SoundbiteRef]
    soundbite_options: list[SoundbiteOption]
    speaker_segments: dict[str, str]
    sources: dict[str, str] = field(default_factory=dict)
    talking: set[str] = field(default_factory=set)  # segment ids where someone on screen is speaking
    stars: list[str] = field(default_factory=list)  # named people the edit is about (topic / brief, Gemini subjects)
    star_boxes: dict[str, list[float]] = field(default_factory=dict)  # segment id -> the star's box (crop centre)
    subject_boxes: dict[str, list[float]] = field(default_factory=dict)  # segment id -> located shot subject
    action_boxes: dict[str, list[float]] = field(default_factory=dict)  # "<segment id>@<t>" -> action box at t
    action_times: dict[str, list[float]] = field(default_factory=dict)  # segment id -> source times asked
    client: object | None = None  # the job's Gemini client (budgeted), for per-plan star boxes
    paths: dict[str, str] = field(default_factory=dict)  # original file path -> normalized (mezzanine) path
    intro: dict | None = None  # the user's intro clip (intro.register), forced at the start of every design


def _music_files(d: Path) -> list[Path]:
    return sorted(p for p in d.iterdir() if p.suffix.lower() in AUDIO_EXT) if d.exists() else []


def speech_sources(project: Path, paths: list[Path]) -> list[Path]:
    """Sources worth transcribing. `<project>/speech.txt` lists filename globs (one per line); without it,
    everything. Whisper on music-only b-roll is slow and hallucinates, so projects should list speakers."""
    import fnmatch

    f = project / "speech.txt"
    if not f.exists():
        return paths
    pats = [ln.strip() for ln in f.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    return [p for p in paths if any(fnmatch.fnmatch(p.name, pat) for pat in pats)]


def _speech_paths(project: Path, sources) -> list[Path]:
    """Match speech.txt globs against the ORIGINAL filenames (normalized mezzanines live in the cache)."""
    keep = {Path(s.original).name for s in sources}
    keep = {n for n in keep if speech_sources(project, [Path(n)])}
    return [Path(s.path) for s in sources if Path(s.original).name in keep]


def build_library(project: Path, client, cache: Path, *, transcribe_speech: bool = True, topic: str = "",
                  extra_videos: list[Path] | tuple = ()) -> Library:
    """`extra_videos` (e.g. the intro clip) join the footage and are always transcribed."""
    videos = collect_videos([project / "footage"])
    videos += [Path(v) for v in extra_videos if Path(v).resolve() not in {x.resolve() for x in videos}]
    sources = ingest_all(videos, cache)
    paths = [Path(s.path) for s in sources]
    segments = analyze_footage(paths, cache)
    apply_watermarks(project, sources, segments)
    qc.mark_dark(segments)
    qc.mark_stills(segments)
    usable = qc.usable_segments(segments)
    tags = tag_segments(usable, client, limit=TAG_LIMIT)
    apply_tags(usable, tags)
    focus_ui(usable, client)  # product screens: punch in on one element so they read at phone size
    sbs: dict[str, SoundbiteRef] = {}
    opts: list[SoundbiteOption] = []
    speaker: dict[str, str] = {}
    talking: set[str] = set()
    if transcribe_speech:
        speech = _speech_paths(project, sources)
        forced = {Path(v).resolve() for v in extra_videos}
        speech += [Path(s.path) for s in sources if Path(s.original).resolve() in forced and Path(s.path) not in speech]
        sbs, opts, speaker = _soundbites(speech, segments, client, cache, topic, star_names(topic, segments))
        talking = talking_segments(speech, segments, cache)
    return Library(segments=segments, usable=usable, soundbites=sbs, soundbite_options=opts,
                   speaker_segments=speaker, talking=talking, stars=star_names(topic, segments), client=client,
                   paths={str(Path(s.original).resolve()): str(s.path) for s in sources})


def apply_watermarks(project: Path, sources, segments: list[Segment]) -> int:
    """Declared watermarks (`<project>/watermarks.json`: {"filename glob": [[x0, y0, x1, y1], ...]}, fractions of
    the frame) join each matching segment's overlay boxes, tagged hard ([..., 1.0]) so every fill crop keeps them
    out of frame (cliprender.avoid_hard). User rule (2026-11-28): no source watermarks in an edit."""
    import fnmatch

    f = project / "watermarks.json"
    if not f.exists():
        return 0
    rules = json.loads(f.read_text())
    by_mezz = {str(Path(s.path)): Path(s.original).name for s in sources}
    n = 0
    for seg in segments:
        name = by_mezz.get(str(Path(seg.source)), Path(seg.source).name)
        boxes = [list(map(float, b[:4])) + [1.0] for g, bs in rules.items() if fnmatch.fnmatch(name, g) for b in bs]
        if boxes:
            seg.overlay_boxes = [b for b in seg.overlay_boxes if not (len(b) > 4 and b[4] >= 1.0)] + boxes
            n += 1
    if n:
        log.info("watermarks: %d segments carry declared logo boxes", n)
    return n


def add_intro(lib: Library, spec, cache: Path, topic: str = "") -> dict:
    """Register the user's intro clip (already ingested via build_library's extra_videos). A line in another
    language gets an English translation, which the captions show (user rule: non-English speech is subtitled)."""
    from .intro import INTRO_ID, register
    from .media import probe_video
    from .transcribe import transcribe

    mezz = lib.paths.get(str(Path(spec.path).resolve()))
    if mezz is None:
        raise RuntimeError(f"intro clip {spec.path} was not ingested")
    tr = transcribe(Path(mezz), cache_dir=cache / "transcripts", prompt=SPEECH_PROMPT)
    words = [(fix_names(w.text), w.start, w.end) for w in tr.words if w.text.strip()]
    try:  # word edges measured on the audio (intro.intro_soundbite)
        from .soundbites import rms_envelope_db

        env = rms_envelope_db(mezz, cache_dir=cache / "envelopes")
    except Exception as e:
        log.warning("intro envelope skipped: %s", e)
        env = None
    intro = register(lib, spec, mezz, words, probe_video(Path(mezz)).duration, env)
    sb = lib.soundbites.get(INTRO_ID) if intro["kind"] == "speech" else None
    if sb is not None and tr.language not in ("", "en") and lib.client is not None:
        from .ai.soundbites import translate_line

        en = fix_names(translate_line(sb.text, lib.client, topic=topic))
        if en:
            sb.translation = en
            intro["english"] = en
            lib.soundbite_options[0].notes += f' English: "{en}"'
        else:
            log.warning("intro is in %s and could not be translated: captions show the original words", tr.language)
    log.info("intro: %s", {k: v for k, v in intro.items() if k != "spec"})
    return intro


TALKING_COVER = 0.35  # share of a segment covered by words that marks it as "someone is talking"


def talking_segments(paths: list[Path], segments: list[Segment], cache: Path) -> set[str]:
    """Segments of speech sources where words are being spoken (cached transcripts). Such a shot must play at
    1x even without its audio: a slowed talking mouth reads as broken lip sync (user feedback)."""
    from .transcribe import transcribe

    out: set[str] = set()
    for p in paths:
        try:
            tr = transcribe(p, cache_dir=cache / "transcripts", prompt=SPEECH_PROMPT)
        except Exception as exc:  # noqa: BLE001
            log.warning("no transcript for %s: %s", p.name, exc)
            continue
        words = [(w.start, w.end) for w in tr.words]
        for s in segments:
            if Path(s.source) != Path(p) or s.duration <= 0:
                continue
            cov = sum(max(0.0, min(b, s.end) - max(a, s.start)) for a, b in words)
            if cov / s.duration >= TALKING_COVER and not offscreen_voice(s):
                out.add(s.id)
    return out


SPEAKING_WORDS = ("speak", "talk", "interview", "podium", "microphone", "mic ", "press conference", "lectern",
                  "address", "says", "saying", "speech", "presser", "answer", "explain", "comment", "question", "reflect",
                  "thoughtful", "expression", "gestur", "stage", "panel",
                  "conversation", "discuss", "remarks", "conference", "studio", "host", "anchor", "reporter", "mouth",
                  "seated", "sits", "camera", "asks", "responds", "laugh", "smil")
FACE_SHOTS = ("close", "extreme_close")


def offscreen_voice(seg: Segment) -> bool:
    """Words under a shot nobody on screen is saying: not a close-up, and Gemini describes no one speaking,
    sitting for an interview or addressing a camera (broadcast commentary over game action, a narrator over
    b-roll). Such a shot can be slowed and cut freely; anything that might show the speaker stays 1x."""
    t = seg.tags or {}
    if t.get("source") != "gemini" or t.get("shot_type") in FACE_SHOTS:
        return False
    return not any(w in t.get("description", "").lower() for w in SPEAKING_WORDS)


NAME_FIXES = [(r"\bPalant(?:ra|er|eer|ear|ier|ire)\b", "Palantir"), (r"\bPal(?:l)?antir\b", "Palantir"),
              (r"\bPalantarians?\b", "Palantirians"), (r"\bAlex Carp\b", "Alex Karp"), (r"\bTeal\b", "Thiel")]


def fix_names(text: str) -> str:
    """Whisper misspells proper nouns even with a prompt ("Palantra"); captions must not."""
    import re

    for pat, rep in NAME_FIXES:
        text = re.sub(pat, rep, text)
    return text


def _soundbites(paths: list[Path], segments: list[Segment], client, cache: Path, topic: str = "",
                stars: list[str] = ()):
    from .soundbites import soundbites_for
    from .transcribe import join_words

    refs: dict[str, SoundbiteRef] = {}
    opts: list[SoundbiteOption] = []
    speaker: dict[str, str] = {}
    for p in paths:
        try:
            bites = soundbites_for(p, cache_dir=cache, client=client, topic=topic,
                                   prompt=SPEECH_PROMPT)
        except Exception as exc:  # noqa: BLE001 - a source without usable speech is fine
            log.warning("soundbites failed for %s: %s", p.name, exc)
            continue
        for sb in bites:
            fixed = fix_star_words([fix_names(w.text) for w in sb.words], list(stars))
            text = join_words(fixed) if fixed and stars else fix_names(sb.text)
            refs[sb.id] = SoundbiteRef(id=sb.id, path=str(sb.path), start=sb.start, end=sb.end, text=text,
                                       words=[(t, w.start, w.end) for t, w in zip(fixed, sb.words, strict=True)],
                                       translation=fix_names(sb.translation))
            note = getattr(sb, "theme", "") or ""
            if sb.translation:  # the director reads the meaning; the captions show the English
                note = f"English: \"{fix_names(sb.translation)}\"" + (f"; {note}" if note else "")
            opts.append(SoundbiteOption(id=sb.id, text=text, duration=sb.duration, source=Path(sb.path).stem,
                                        score=float(getattr(sb, "score", 0.0) or 0.0), notes=note))
            seg = next((s for s in segments if Path(s.source) == Path(sb.path) and s.start - 0.05 <= sb.start < s.end),
                       None)
            if seg is not None:
                speaker[sb.id] = seg.id
    opts.sort(key=lambda o: -o.score)
    return refs, opts, speaker


def source_notes(project: Path, limit: int = 220) -> dict[str, str]:
    """stem -> what the source shows, from the project's SOURCES.md tables (a "What it shows" column), so the
    director knows e.g. that broll_anduril-* is another company's footage and promo_* is Palantir's own."""
    f = project / "SOURCES.md"
    out: dict[str, str] = {}
    if not f.exists():
        return out
    col = None
    for line in f.read_text().splitlines():
        if not line.startswith("|"):
            col = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if col is None:
            col = next((i for i, c in enumerate(cells) if c.lower().startswith("what it shows")), -1)
            continue
        if col < 0 or len(cells) <= col or not cells[0].startswith("`"):
            continue
        stem = Path(cells[0].strip("`")).stem
        text = cells[col].replace("<br>", " ")
        out[stem] = text[:limit] + ("…" if len(text) > limit else "")
    return out


# Lengths are an experiment variable, not a rule. 357 edits from 9 creators in this niche (docs/REFERENCE_LENGTHS.md):
# relative to each creator's median, 16-20 s and 26-30 s did best, <= 10 s worst; the user's two liked refs are
# 15 and 17 s (dialogue setup ~8 s + payoff montage ~7 s). Candidates deliberately span the range.
LENGTH_EXPERIMENT_S = (15, 20, 35)  # one-idea short; the 20 s that works; long montage (chess/NBA/NFL/anime top third: 36-46 s)


def length_target(target: str, n: int) -> str:
    """'experiment' -> one length per design (cycling LENGTH_EXPERIMENT_S); anything else is passed through."""
    if target != "experiment":
        return target
    parts = [f"design {i + 1}: about {LENGTH_EXPERIMENT_S[i % len(LENGTH_EXPERIMENT_S)]} s" for i in range(n)]
    return ("LENGTH EXPERIMENT — " + "; ".join(parts) + " (+-3 s; seconds = beats x 60 / BPM). Short = one idea: "
            "a setup quote then a tight payoff montage; long = a fuller montage arc. Say the length you built in "
            "why_it_works")


_LENGTH_NOTE = ("(+-3 s; seconds = beats x 60 / BPM). Short = one idea: a setup quote then a tight payoff montage; "
                "long = a fuller montage arc. Say the length you built in why_it_works")


def design_targets(target: str, n: int) -> list[str]:
    """Per-design length guidance for parallel director calls. 'experiment' cycles LENGTH_EXPERIMENT_S; a target
    with 'design N: ...' parts gives each design its own part (each parallel call sees only its own: given the
    whole string, every call picked freely and all came out ~20 s); anything else goes to every design."""
    import re

    if target == "experiment":
        return [f"about {LENGTH_EXPERIMENT_S[i % len(LENGTH_EXPERIMENT_S)]} s {_LENGTH_NOTE}" for i in range(n)]
    parts = {int(k): v.strip() for k, v in re.findall(r"design\s*(\d+)\s*:\s*([^;]+)", target, flags=re.I)}
    if not parts:
        return [target] * n
    keys = sorted(parts)
    return [f"{parts.get(i + 1, parts[keys[i % len(keys)]])} {_LENGTH_NOTE}" for i in range(n)]


def _catalogued(opt):
    """The track's music-catalog line (type, moods, which edits it fits, the user's verdict) on top of its bar map,
    so the director pairs the music type with the edit type (user rule, 2026-11-28)."""
    from .musiccatalog import describe

    d = describe(opt.id)
    if d:
        opt.bar_map = f"{d}\n{opt.bar_map}"
    return opt


def music_options(project: Path, cache: Path, *, slowed: bool = True, only: list[str] | None = None
                  ) -> dict[str, MusicRef]:
    """Each track (and its slowed treatment). `only`: track stems to offer (e.g. one ref-music track).
    Tracks taken from a reference edit (`ref-music` sidecar) keep the reference's version: no slowed
    treatment, and the bar grid is phased on the reference's drop."""
    out: dict[str, MusicRef] = {}
    from .audio import time_scaled
    from .mixer import SLOWED_SPEED
    from .musiccatalog import song_guard
    from .refmusic import apply_marks, load_marks
    from .vocals import music_vocals, scale_ranges

    left_out: list[str] = []
    for f in _music_files(project / "music"):
        if only and f.stem not in only and f.name not in only:
            continue
        # trending TikTok sounds only, no experimental picks (user, 2026-12-02); a reference edit's own song
        # (ref-music sidecar) is a TikTok sound the user chose
        refuse, _ = song_guard(str(f), topic=project.name) if load_marks(f) is None else ([], [])
        if refuse:
            log.warning("music %s left out: %s", f.name, refuse[0])
            left_out.append(f"{f.name}: {refuse[0]}")
            continue
        a = analyze_music(f, cache)
        vox = music_vocals(f, cache)  # lyrics/voice lines: music never enters mid-line or under a quote
        ref = load_marks(f)
        if ref is not None:
            bar = apply_marks(a, (ref.get("marks") or {}).get("drop_s"))
            opt = music_option(f.stem, str(f), "normal", a, vox)
            song = ref.get("song") or {}
            if bar is not None:
                opt.bar_map = (f"REFERENCE EDIT'S DROP: bar {bar} (the reference edit this track was taken from "
                               f"hits its montage here; land the drop on it)\n" + opt.bar_map)
            if song.get("title"):
                opt.bar_map = f"song: \"{song['title']}\" by {song.get('artist') or '?'}\n" + opt.bar_map
            out[f.stem] = MusicRef(_catalogued(opt), a, vox, ref_drop_bar=bar)
            continue
        out[f.stem] = MusicRef(_catalogued(music_option(f.stem, str(f), "normal", a, vox)), a, vox)
        if slowed:
            try:
                from .mixer import treated_path

                tp = treated_path(f, "slowed", cache_dir=cache / "treated")
                b = time_scaled(a, 1 / SLOWED_SPEED, str(tp))  # a resample: the original's grid, stretched
                svox = scale_ranges(vox, 1 / SLOWED_SPEED)
                out[f"{f.stem}@slowed"] = MusicRef(_catalogued(music_option(f"{f.stem}@slowed", str(tp), "slowed", b,
                                                                            svox)), b, svox)
            except Exception as exc:  # noqa: BLE001
                log.warning("slowed treatment failed for %s: %s", f.name, exc)
    if not out and left_out:
        raise ValueError("no music this edit may use (trending TikTok sounds only, user rule "
                         "trending-tiktok-audio-only):\n  " + "\n  ".join(left_out))
    return out


def feedback_text(style: str) -> str:
    from .userrefs import notes_text, parse_links, refs_root

    f = get_settings().work_dir / "feedback" / f"{style}.jsonl"
    lines = [notes_text(parse_links(refs_root() / "links.txt"))] if (refs_root() / "links.txt").exists() else []
    lines = [x for x in lines if x]
    if not f.exists():
        return "\n".join(lines)
    for raw in f.read_text().splitlines()[-40:]:
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            continue
        pick = f"picked {d['favourite']}" if d.get("favourite") else ""
        lines.append(f"- {d.get('date', '')} {pick}: {d.get('note', '')}".strip())
    return "\n".join(lines)


FIT_BLUR_FLAGS = {"face_cut", "upscale_too_high", "text_cut", "letterbox_soft"}


def locate_stars(plan: EditPlan, lib: Library) -> None:
    """The star's box in each planned shot that shows them (one frame each, cached Gemini), so the 9:16 crop
    centres on the star rather than on whoever the footage tagger called the main subject."""
    if not lib.stars or lib.client is None:
        return
    from .ai.starbox import star_boxes
    from .stars import star_present

    by_id = {s.id: s for s in lib.segments}
    items = []
    for c in plan.clips:
        seg = by_id.get(c.source.segment_id)
        if seg is None or seg.id in lib.star_boxes or not star_present(seg, lib.stars) or qc.curated_still(seg):
            continue
        if seg.src_width and seg.src_height and seg.src_height >= seg.src_width:
            continue  # already vertical: nothing to crop
        items.append((seg.id, seg.source, (seg.start + seg.end) / 2,
                      seg.src_width / seg.src_height if seg.src_height else 16 / 9,
                      (seg.tags or {}).get("description", "")))
    found = star_boxes(lib.client, items, lib.stars[0])
    lib.star_boxes.update(found)
    for sid, *_ in items:
        lib.star_boxes.setdefault(sid, [])  # asked: don't ask again for this job (empty = not visible)


def locate_subjects(plan: EditPlan, lib: Library) -> None:
    """The essential subject of every planned landscape shot that has no star box (one frame each, cached
    Gemini box_2d): the crop centres on it and its width decides fill vs fit (critic, every topic: "tactical
    monitors become a guy's shoulder", "a baffling tabletop cylinder", "the jet off the edge, empty desert")."""
    if lib.client is None:
        return
    from .ai.starbox import subject_boxes

    by_id = {s.id: s for s in lib.segments}
    items, seen = [], set()
    for c in plan.clips:
        seg = by_id.get(c.source.segment_id)
        if seg is None or seg.id in seen or seg.id in lib.subject_boxes or lib.star_boxes.get(seg.id) \
                or seg.id in lib.talking or qc.curated_still(seg):
            continue
        if not seg.src_width or not seg.src_height or seg.src_height >= seg.src_width:
            continue  # already vertical: nothing to crop
        seen.add(seg.id)
        items.append((seg.id, seg.source, (seg.start + seg.end) / 2, seg.src_width / seg.src_height,
                      (seg.tags or {}).get("description", "")))
    lib.subject_boxes.update(subject_boxes(lib.client, items))
    for sid, *_ in items:
        lib.subject_boxes.setdefault(sid, [])


ACTION_SAMPLE_S = 0.8  # one action box per this much played source (1-3 per clip)


def _action_id(sid: str, t: float) -> str:
    return f"{sid}@{t:.2f}"


def action_samples(lib: Library, sid: str) -> list[tuple[float, list[float]]]:
    """(source time, action box) pairs located for a segment (only the frames where an action was seen)."""
    return [(t, lib.action_boxes[_action_id(sid, t)]) for t in lib.action_times.get(sid, [])
            if lib.action_boxes.get(_action_id(sid, t))]


def locate_action(plan: EditPlan, lib: Library) -> None:
    """Where the moment happens in each landscape shot a plan plays, at 1-3 instants inside the source span
    the clip really reads (cached Gemini boxes): the crop follows that, not saliency or a midpoint box
    (NBA, user: "the clip zoom is weird not focused on the action at all"). Talking heads keep face framing.
    Opt-in (EDIT_ENGINE_ACTION_CROP=1) until it has been checked on real footage."""
    if lib.client is None or os.environ.get("EDIT_ENGINE_ACTION_CROP", "") not in ("1", "true", "yes"):
        return
    from .ai.starbox import action_boxes
    from .cliprender import source_span

    by_id = {s.id: s for s in lib.segments}
    items = []
    for c in plan.clips:
        seg = by_id.get(c.source.segment_id)
        if seg is None or seg.id in lib.action_times or seg.id in lib.talking or qc.curated_still(seg) \
                or (seg.tags or {}).get("focus"):
            continue
        if not seg.src_width or not seg.src_height or seg.src_height >= seg.src_width:
            continue  # already vertical: nothing to crop
        t0, t1 = source_span(c, plan.fps)
        t0, t1 = max(t0, seg.start), min(t1, seg.end)
        if t1 <= t0:
            t0, t1 = seg.start, seg.end
        k = int(np.clip(np.ceil((t1 - t0) / ACTION_SAMPLE_S), 1, 3))
        times = [round(t0 + (i + 0.5) * (t1 - t0) / k, 2) for i in range(k)]
        lib.action_times[seg.id] = times
        desc = (seg.tags or {}).get("description", "")
        items += [(_action_id(seg.id, t), seg.source, t, seg.src_width / seg.src_height, desc) for t in times
                  if _action_id(seg.id, t) not in lib.action_boxes]
    found = action_boxes(lib.client, items, lib.stars[0] if lib.stars else "")
    lib.action_boxes.update(found)
    for it in items:
        lib.action_boxes.setdefault(it[0], [])


def subject_layouts(segments: list[Segment], boxes: dict[str, list[float]]) -> dict[str, str]:
    """"fill" for every segment whose located subject (star or shot subject) fits a 9:16 crop: a shot fitted
    because its action looked wide fills the frame again, centred on it (NFL: "tiny horizontal fit_blur
    ribbons"). Never the reverse: fitting the shots whose subject spans the frame lost both orders of the
    pairwise judge (Palantir: "letterboxed opening", "jarring switches between letterbox and full-bleed"),
    even though the crops lose context; the crop follows the subject instead."""
    out: dict[str, str] = {}
    for seg in segments:
        box = boxes.get(seg.id)
        if not box or not seg.src_width or not seg.src_height or seg.src_height >= seg.src_width:
            continue
        crop_w = (9 / 16) * seg.src_height / seg.src_width  # 9:16 crop width as a share of the source width
        if box[2] - box[0] <= 0.9 * crop_w and box[3] - box[1] <= 0.95:
            out[seg.id] = "fill"
    return out


def _subject_hint(seg: Segment, lib: Library, shot: int) -> dict:
    """The semantic subject (Gemini subject box) of a camera shot, so a crop without a face follows the jet,
    not the dust it kicks up (critic: "the fill crop leaves almost the entire frame as blurry brown desert
    with only the nose of the jet peeking in"). Taken from the shot's segment that has a box (the asked-for
    segment first); boxes covering most of the frame say nothing about where to crop."""
    person = lib.star_boxes.get(seg.id) if shot == seg.shot_index else None
    star = (person or lib.subject_boxes.get(seg.id)) if shot == seg.shot_index else None
    if star:  # the star (or the shot's essential subject), located in this very shot
        hint = {"prefer_box": star, "default_xy": (round((star[0] + star[2]) / 2, 4), round((star[1] + star[3]) / 2, 4))}
        if person:  # located at the segment's midpoint frame (locate_stars): follow that face, not a bigger one
            hint["prefer_t"] = round((seg.start + seg.end) / 2, 3)
        return hint
    same = sorted((s for s in lib.segments if s.source == seg.source and s.shot_index == shot),
                  key=lambda s: s.id != seg.id)
    for s in same:
        box = (s.tags or {}).get("subject_box")
        if box and len(box) == 4 and (box[2] - box[0]) < 0.8:
            box = [float(v) for v in box]
            return {"prefer_box": box, "default_xy": (round((box[0] + box[2]) / 2, 4), round((box[1] + box[3]) / 2, 4))}
    return {}


FRAMED_TOL = 0.03  # a source within this share of the output's aspect ratio is already framed for it


def _framed_for(seg: Segment, out_w: int, out_h: int, cache: Path) -> bool:
    """The source already has the output's shape (a 9:16 TikTok without baked-in bars): its own framing is the
    composition, and the subject tracker's face punch-in only loses it. The chess edit closed on a 1.86x crop of
    a group photo (the nearest face was the back of a third player's head, the stars standing behind him left
    as a headless torso), and tweet cards played at 2.8x on the avatar with the post cut off at the right."""
    sw, sh = seg.src_width, seg.src_height
    if not sw or not sh or abs(sw / sh - out_w / out_h) > FRAMED_TOL * out_w / out_h:
        return False
    try:
        from .tracking import active_area

        return active_area(Path(seg.source), seg.start, seg.end, cache_dir=cache / "tracks") is None
    except (ImportError, OSError, ValueError):
        return True


def _framing(seg: Segment, t0: float, t1: float, lib: Library, cache: Path, out_w: int = 1080, out_h: int = 1920
             ) -> tuple[list[list[float]], set[str]] | None:
    """Subject track over the source span [t0, t1) of `seg` (one camera shot at a time, so a source cut
    re-frames instead of smoothing across it) and the crop-check flags; FIT_BLUR_FLAGS mean the 9:16 fill crop
    cannot hold the subject and the shot renders fitted over blur. None without the tracking extras."""
    try:
        from .tracking import (
            MAX_UPSCALE,
            MAX_UPSCALE_ACTION,
            MAX_UPSCALE_FACE,
            action_track,
            active_area,
            base_crop,
            crop_check,
            face_in_action,
            fit_track_to_area,
            frame_text_boxes,
            subject_track,
        )
    except ImportError:
        return None
    focus = (seg.tags or {}).get("focus")
    if focus:  # UI punch-in (ai/uifocus.py): a slow push into (or pan across) the one element that reads
        x0, x1, fy, fz = float(focus["x0"]), float(focus["x1"]), float(focus["y"]), float(focus["zoom"])
        z0 = fz if x0 != x1 else round(max(1.0, fz * UI_PUSH), 3)  # a pan travels at one zoom
        return [[round(t0, 3), x0, fy, z0], [round(t1, 3), x1, fy, fz]], set()
    if qc.curated_still(seg) or _framed_for(seg, out_w, out_h, cache):
        return [], set()  # the whole frame: the static crop at zoom 1 (see _framed_for)
    shots = sorted({s.shot_index for s in lib.segments
                    if s.source == seg.source and s.start < t1 and s.end > t0} | {seg.shot_index})
    samples: list[list[float]] = []
    flags: set[str] = set()
    for shot in shots:
        same = [s for s in lib.segments if s.source == seg.source and s.shot_index == shot]
        lo, hi = max(t0, min(s.start for s in same)), min(t1, max(s.end for s in same))
        if shot == seg.shot_index:  # the whole shot for the main one (cache-friendly, stable framing)
            lo, hi = min(lo, min(s.start for s in same)), max(hi, max(s.end for s in same))
        if hi - lo < 0.1:
            continue
        try:
            tr = subject_track(Path(seg.source), lo, hi, cache_dir=cache / "tracks", **_subject_hint(seg, lib, shot))
        except Exception as exc:  # noqa: BLE001
            log.warning("tracking failed for %s: %s", seg.id, exc)
            continue
        acts = action_samples(lib, seg.id) if shot == seg.shot_index else []
        if acts and not face_in_action(tr, acts):  # follow the located action, not saliency or a stray face
            tr = action_track(acts, lo, hi, src_w=tr.src_w or seg.src_width, src_h=tr.src_h or seg.src_height,
                              out_w=out_w, out_h=out_h)
        boxes = [list(b) for b in (*seg.text_boxes, *seg.overlay_boxes)]
        samples.extend(frame_text_boxes(tr.samples, seg.text_boxes, tr.faces, tr.src_w or seg.src_width,
                                        tr.src_h or seg.src_height, out_w, out_h)
                       if shot == seg.shot_index and seg.text_boxes else [list(x) for x in tr.samples])
        if (seg.tags or {}).get("shot_type") == "graphic" and not boxes:
            boxes = [[0.1, 0.1, 0.9, 0.9]]  # UI / graphic: the whole frame is content that must stay readable
        try:
            flags |= set(tr.flags) | set(crop_check(
                tr, tr.faces, src_w=tr.src_w or seg.src_width, src_h=tr.src_h or seg.src_height, text_boxes=boxes,
                max_upscale={"face": MAX_UPSCALE_FACE, "action": MAX_UPSCALE_ACTION}.get(tr.kind, MAX_UPSCALE)))
        except Exception:  # noqa: BLE001
            flags |= set(tr.flags)
    if samples:
        samples.sort(key=lambda x: x[0])
        sw, sh = seg.src_width or 1920, seg.src_height or 1080
        same = [x for x in lib.segments if x.source == seg.source and x.shot_index == seg.shot_index]
        # bars are constant within a camera shot; a fast clip may read too few frames to detect them
        area = active_area(Path(seg.source), min(t0, min(x.start for x in same)), max(t1, max(x.end for x in same)),
                           cache_dir=cache / "tracks")
        if area is not None:  # baked-in letterbox: zoom past the bars, or fit the picture if that's too soft
            fitted, up = fit_track_to_area(samples, area, sw, sh, out_w, out_h)
            base_up = out_w / (base_crop(sw, sh, out_w, out_h)[0])
            if up > max(MAX_DEBAR_UPSCALE, base_up * 1.05):
                flags.add("letterbox_soft")
            else:
                samples = fitted
    return samples, flags


FRAMING_WORKERS = 3  # shots framed at once (each an ffmpeg decode with 2 threads + face detection), as prep


def _framings(items: list[tuple[Segment, float, float]], lib: Library, cache: Path, out_w: int, out_h: int
              ) -> list[tuple[list[list[float]], set[str]] | None]:
    """_framing for each (segment, t0, t1), in order, FRAMING_WORKERS at a time. Spans that share a whole-shot
    track (same camera shot, same subject hint: its cache key) go to one worker one after another, so it is
    computed once and then read from the cache; an interview's quotes with their own star boxes are separate
    tracks and run side by side. Each result is the one a single _framing call returns. Cold, on the NFL
    "routine" edit: the library's speaker check + the compile took 162 s one at a time, 97-124 s this way."""
    groups: dict[tuple[str, int, str], list[int]] = {}
    for i, (seg, _, _) in enumerate(items):
        hint = json.dumps(_subject_hint(seg, lib, seg.shot_index), sort_keys=True, default=str)
        groups.setdefault((seg.source, seg.shot_index, hint), []).append(i)
    out: list = [None] * len(items)

    def run(idx: list[int]) -> None:
        for i in idx:
            seg, t0, t1 = items[i]
            out[i] = _framing(seg, t0, t1, lib, cache, out_w, out_h)

    if FRAMING_WORKERS <= 1 or len(groups) <= 1:
        for idx in groups.values():
            run(idx)
        return out
    from concurrent.futures import ThreadPoolExecutor

    import cv2

    prev = cv2.getNumThreads()
    cv2.setNumThreads(2)  # each worker's face detector on 2 threads, not all cores each (as prep's renderer)
    try:
        with ThreadPoolExecutor(FRAMING_WORKERS) as ex:
            list(ex.map(run, groups.values()))
    finally:
        cv2.setNumThreads(prev)
    return out


def _tracks_for(plan: EditPlan, lib: Library, cache: Path) -> tuple[dict[str, list[list[float]]], dict[str, str]]:
    """Subject tracks and layout suggestions for the fill-layout segments a plan uses."""
    from .cliprender import band_of, source_span

    by_id = {s.id: s for s in lib.segments}
    out_h = round(plan.height * band_of(plan))  # a letterboxed style crops to the band, not 9:16
    spans = [(c.source.segment_id, *source_span(c, plan.fps)) for c in plan.clips  # what each clip really reads
             if c.source.segment_id in by_id]                                    # (a quote can run past a cut)
    first: dict[str, tuple[str, float, float]] = {}
    for sp in spans:
        first.setdefault(sp[0], sp)
    done = dict(zip(first.values(), _framings([(by_id[sid], t0, t1) for sid, t0, t1 in first.values()], lib,
                                              cache, plan.width, out_h), strict=True))
    tracks: dict[str, list[list[float]]] = {}
    layouts: dict[str, str] = {}
    for sid, t0, t1 in spans:  # in clip order, as one at a time: a repeat is framed only if the first had no track
        if sid in tracks:
            continue
        res = done[(sid, t0, t1)] if (sid, t0, t1) in done else _framing(by_id[sid], t0, t1, lib, cache, plan.width,
                                                                          out_h)
        if res is None:
            return {}, {}
        samples, flags = res
        if samples:
            tracks[sid] = samples
        if flags & FIT_BLUR_FLAGS:
            layouts[sid] = "fitBlur"
    return tracks, layouts


def annotate_speaker_framing(lib: Library, cache: Path, top_n: int = 80, band: float = 1.0) -> None:
    """Tell the director how each top quote's speaker will look on screen: the same crop check that picks
    fill vs fitBlur at render time. A wide two-shot renders as a small band over blur — a weak hook."""
    by_id = {s.id: s for s in lib.segments}
    todo = [(o, by_id.get(lib.speaker_segments.get(o.id, "")), lib.soundbites.get(o.id))
            for o in lib.soundbite_options[:top_n]]
    todo = [(o, seg, sb) for o, seg, sb in todo if seg is not None and sb is not None]
    framed = _framings([(seg, sb.start, sb.end) for _, seg, sb in todo], lib, cache, 1080, round(1920 * band))
    for (o, _, _), res in zip(todo, framed, strict=True):
        if res is None:
            return
        small = bool(res[1] & FIT_BLUR_FLAGS)
        tag = ("speaker SMALL on screen (wide shot, fitted over blur): weak on_camera hook, prefer voiceover"
               if small else "speaker fills the frame")
        o.notes = f"{o.notes}; {tag}" if o.notes else tag


def clip_apexes(plan: EditPlan, lib: Library, cache: Path) -> dict[str, float]:
    """Motion apexes (apex.py) of the footage shots a plan plays: not talking heads (lip sync owns their
    in-point), curated stills or UI punch-ins (their motion is a synthetic pan)."""
    from .apex import motion_apexes

    by_id = {s.id: s for s in lib.segments}
    segs = {sid: by_id[sid] for c in plan.clips if (sid := c.source.segment_id) in by_id}
    use = [s for s in segs.values() if s.id not in lib.talking and not qc.curated_still(s)
           and not (s.tags or {}).get("focus")]
    return motion_apexes(use, cache / "apex")


def clip_occlusions(plan: EditPlan, lib: Library, cache: Path) -> dict[str, list[list[float]]]:
    """Covered spans (occlusion.py) in the camera shots of a plan's held clips (>= HOLD_S) and its last clip:
    where a passer-by fills the lens or the picture fades or dissolves away, so the compiler ends a hold
    before it. Short montage shots are not measured: their action can read as a cover."""
    from .occlusion import occlusions

    by_id = {s.id: s for s in lib.segments}
    last = len(plan.clips) - 1
    held = [c for i, c in enumerate(plan.clips) if c.duration_frames >= round(HOLD_S * plan.fps) or i == last]
    segs = [g for c in held if (g := by_id.get(c.source.segment_id)) is not None and not qc.curated_still(g)
            and not (g.tags or {}).get("focus")]
    return occlusions(segs, lib.segments, cache / "occlusion") if segs else {}


def caption_emphasis(design: EditDesign, lib: Library, topic: str) -> dict[str, list[str]]:
    """The word(s) each captioned quote of this design lifts (ai/emphasis.py): one cached director call."""
    from .ai.emphasis import key_words

    lines = {}
    for m in design.moments:
        sb = lib.soundbites.get(m.soundbite_id or "")
        if sb is not None and m.captions:
            lines[sb.id] = sb.translation or sb.text
    return key_words(lib.client, lines, topic, lib.stars) if lines else {}


def flag_label_plates(lib: Library, segments: list[Segment], cache: Path) -> list[str]:
    """Mark `plate` on segments whose 9:16 tile shows a lower-third label plate (ai/board.mark_plates), except a
    plate inside a broadcast's scorebug band, which the compiler crops off anyway, and `caption` on the windows a
    burned caption runs on into (qc.captions_run_on). Returns the flagged ids."""
    from .ai.board import mark_plates
    from .compiler import source_banners
    from .qc import captions_run_on

    banners = source_banners(lib.usable)
    for g in lib.usable:  # on a broadcast, the captions Gemini saw are the scorebug band the compiler crops off
        if g.source in banners and "caption" in g.flags:
            g.flags = [f for f in g.flags if f != "caption"]
    run_on = captions_run_on(lib.usable, set(banners))  # a caption Gemini saw runs on into the next window
    return mark_plates(segments, cache / "board", banners) + run_on


def voice_word_edges(design: EditDesign, lib: Library, cache: Path) -> list[str]:
    """Each quote the design plays gets its cut points measured on the isolated voice (soundbites.clean_span over
    voice_envelope), as story / remake / --intro do: the compiler plays quotes voice_only, and edges measured on
    the full mix can't see a word die away under a trailer's score (F1's intro lost the end of "A thousand
    times.", 2026-11-30: "NEVER DO THAT AGAIN"). Updates lib.soundbites in place, once per quote; returns notes."""
    from dataclasses import replace

    from .intro import INTRO_ID
    from .soundbites import clean_span, rms_envelope_db, voice_envelope
    from .transcribe import transcribe

    done = lib.__dict__.setdefault("_voice_edges", set())
    notes: list[str] = []
    for m in design.moments:
        sid = m.soundbite_id or ""
        sb = lib.soundbites.get(sid)
        if sb is None or sid == INTRO_ID or sid in done:
            continue
        done.add(sid)
        try:
            tr = transcribe(Path(sb.path), cache_dir=cache / "transcripts", prompt=SPEECH_PROMPT)
            words = [(w.text, w.start, w.end) for w in tr.words if w.text.strip()]
            env = rms_envelope_db(sb.path, cache_dir=cache / "envelopes")
            env = voice_envelope(env, sb.path, sb.start - 1.0, sb.end + 1.0, cache / "audio")
            report: list[str] = []
            a, b = clean_span(env, words, sb.start, sb.end, report=report)
        except Exception as e:  # noqa: BLE001 - the extracted edges stand; never block a design on this
            log.warning("voice word edges for %s skipped: %s", sid, e)
            continue
        if abs(a - sb.start) > 0.005 or abs(b - sb.end) > 0.005:
            notes.append(f"{sid}: {sb.start:.2f}-{sb.end:.2f} -> {a:.2f}-{b:.2f} (word edges on the voice)")
            lib.soundbites[sid] = replace(sb, start=a, end=b)
        notes += [f"{sid}: {r}" for r in report]
    return notes


DARK_LUMA = 18.0  # mean luma (0-255) of the frame's middle band below which a quote's picture reads as black


def quote_dark_open(design: EditDesign, lib: Library, step: float = 0.1, max_s: float = 3.0) -> dict[str, float]:
    """Seconds of black picture under the start of each on-camera quote (a trailer's fade-in under the first
    words), measured on the middle band of the frame so letterbox bars don't count. The compiler opens such a
    quote on other shots until the face is lit (compiler._dark_open)."""
    import cv2

    out: dict[str, float] = {}
    for m in design.moments:
        sb = lib.soundbites.get(m.soundbite_id or "")
        if sb is None or m.soundbite_mode not in ("on_camera", "reveal") or sb.id in out:
            continue
        cap = cv2.VideoCapture(str(sb.path))
        try:
            t, lit = 0.0, None
            while t < min(max_s, sb.end - sb.start):
                cap.set(cv2.CAP_PROP_POS_MSEC, (sb.start + t) * 1000.0)
                ok, fr = cap.read()
                if not ok:
                    break
                h = fr.shape[0]
                if float(cv2.cvtColor(fr[h // 4: 3 * h // 4], cv2.COLOR_BGR2GRAY).mean()) >= DARK_LUMA:
                    lit = t
                    break
                t += step
            dark = t if lit is None else lit
        except Exception as e:  # noqa: BLE001 - never block a design on a measurement
            log.warning("dark-open check for %s skipped: %s", sb.id, e)
            dark = 0.0
        finally:
            cap.release()
        out[sb.id] = round(dark, 2)
    return out


def compile_with_tracks(design: EditDesign, lib: Library, music: dict[str, MusicRef], style_name: str,
                        topic: str, cache: Path, seed: int = 0) -> EditPlan:
    # lower-third labels on the design's sources (its picks and their same-source stand-ins): the compiler swaps
    # a captioned montage shot for clean footage
    by_id = {g.id: g for g in lib.segments}
    srcs = {by_id[sh.segment_id].source for m in design.moments for sh in m.shots if sh.segment_id in by_id}
    flagged = flag_label_plates(lib, [g for g in lib.usable if g.source in srcs], cache)
    if flagged:
        log.info("label plates (lower thirds) on %d segments of the design's sources", len(flagged))
    if lib.intro:
        from .intro import force_intro

        design = force_intro(design, lib.intro, music)
    edge_notes = voice_word_edges(design, lib, cache)
    st = load_style(style_name)
    black = str(black_clip(cache / "black_1080x1920.mp4"))
    base = CompileInputs(design=design, music=music, soundbites=lib.soundbites, segments=lib.segments, style=st,
                         black_path=black, topic=topic, seed=seed, speaker_segments=lib.speaker_segments,
                         talking=lib.talking, stars=lib.stars, emphasis=caption_emphasis(design, lib, topic),
                         dark_open=quote_dark_open(design, lib))
    plan = compile_design(base)
    covered: dict[str, list[list[float]]] = {}  # preflight: blank stretches the clips showed
    spec = (lib.intro or {}).get("spec") or {}
    skip = {lib.paths.get(str(Path(spec["path"]).resolve()), spec["path"])} if spec.get("path") else set()  # yours
    for round_ in range(preflight.ROUNDS + 1):
        base.apexes = clip_apexes(plan, lib, cache)
        base.occlusions = clip_occlusions(plan, lib, cache)
        for src, spans in covered.items():
            base.occlusions[src] = [*base.occlusions.get(src, []), *spans]
        if base.apexes or base.occlusions:  # in-points move so each shot's action peaks on the beat and holds end
            plan = compile_design(base)     # before a passer-by covers the lens; tracks follow the new spans
        locate_stars(plan, lib)
        locate_subjects(plan, lib)
        locate_action(plan, lib)
        located = subject_layouts(lib.segments,
                                  {**lib.subject_boxes, **{k: v for k, v in lib.star_boxes.items() if v}})
        located |= {s.id: "fill" for s in lib.segments if (s.tags or {}).get("focus")}  # punched-in UI fills
        tracks, layouts = _tracks_for(plan, lib, cache)
        if tracks or layouts or located:
            base.tracks, base.layouts, base.subject_layouts = tracks, layouts, located
            plan = compile_design(base)
        # what the clips really show (their frames along their crops): black or a label plate goes back in
        found = preflight.check(plan, lib.segments, cache / "preflight", skip)
        if round_ == preflight.ROUNDS or not preflight.apply(found, lib.segments, covered):
            break
        log.info("%s; recompiling", "; ".join(f.note() for f in found))
    plan.meta.notes.extend(f.note() for f in found)
    plan.meta.notes.extend(edge_notes)
    from .captiondesign import make_legible
    from .droplift import guard

    plan = make_legible(plan, cache)  # plain captions that would not read on their shot change colour
    plan.meta.notes.extend(guard(plan, cache / "audio"))  # the drop (its "drop" moment) is the loudest moment
    from . import opening

    opening.warn(plan)  # nobody speaks and nothing is written in the first second
    return plan


def top_references(ref_dir: Path, n: int = 2) -> list[Path]:
    """The n most-viewed reference edits (yt-dlp info.json view counts), as small inline-able copies."""
    from .ai.refstudy import _small_copy
    from .userrefs import sync

    liked = [Path(r.file) for r in sync() if r.file and not r.bad]
    cache = get_settings().work_dir / "cache" / "refstudy"
    if not ref_dir.exists():
        return [_small_copy(v, cache) for v in liked[:n]]
    # An explicit dir is the reference set (it used to be outranked by every liked ref anywhere, so the critic
    # judged rage edits against the Palantir favourites); the user's favourites inside it come first.
    fav = {v.resolve() for v in liked}
    scored = []
    for v in collect_videos([ref_dir]):
        j = v.with_suffix(".info.json")
        views = (json.loads(j.read_text()).get("view_count") or 0) if j.exists() else 0
        scored.append((float("inf") if v.resolve() in fav else views, v))
    scored.sort(key=lambda x: -x[0])
    return [_small_copy(v, cache) for _, v in scored[:n]]


def revision_drift(orig: EditDesign, orig_s: float, rev: EditDesign, rev_s: float) -> str:
    """Why a critic revision is no longer the same bet ('' if it is): other music, or the length moved > 30%."""
    if rev.music_id.split("@")[0] != orig.music_id.split("@")[0]:
        return f"music changed {orig.music_id} -> {rev.music_id}"
    if orig_s > 0 and abs(rev_s - orig_s) / orig_s > 0.3:
        return f"length changed {orig_s:.1f}s -> {rev_s:.1f}s"
    return ""


_RENDER_LOCK = threading.Lock()


def refine_candidate(client, built: dict, lib: Library, music: dict[str, MusicRef], inp: DesignInputs, style: str,
                     topic: str, cache: Path, refs: list[Path], rounds: int, scale: float, seed: int = 0) -> dict:
    """Judge vs references -> revised design -> render -> pairwise vs the current best in both orders; the
    revision replaces it only when it wins both."""
    from .ai.judge import compare_both_orders, compare_to_references

    best = built
    history = [{"version": 0, "video": str(built["video"])}]
    cdir = Path(built["video"]).parent
    orig = built["design"]
    orig_s = built["plan"].duration_frames / built["plan"].fps
    keep = (f"\nThis candidate is ONE deliberately different bet among several (a length and concept experiment). "
            f"Keep its concept (\"{orig.concept[:200]}\"), its music `{orig.music_id}` and its length (about "
            f"{orig_s:.0f} s). Fix the execution inside that bet; do not turn it into a different edit, even if the "
            f"references are a different length.")
    for r in range(1, rounds + 1):
        try:
            cmp = compare_to_references(client, Path(best["video"]), best["design"], refs, inp, inp.feedback, keep)
        except Exception as exc:  # noqa: BLE001 - the critic must never block a render
            log.warning("critique failed: %s", exc)
            break
        vdir = cdir / "versions" / f"v{r}"
        vdir.mkdir(parents=True, exist_ok=True)
        (vdir / "critique.json").write_text(cmp.model_dump_json(indent=1))
        rec = {"version": r, "vs_references": cmp.vs_references, "would_post": cmp.would_post,
               "gaps": cmp.gaps, "problems": [p.model_dump() for p in cmp.problems]}
        design = cmp.revised_design
        plan = compile_with_tracks(design, lib, music, style, topic, cache, seed)
        (vdir / "plan.json").write_text(plan.model_dump_json(indent=1))
        (vdir / "design.json").write_text(design.model_dump_json(indent=1))
        drift = revision_drift(orig, orig_s, design, plan.duration_frames / plan.fps)
        if drift:  # the critic rewrote the bet instead of fixing it: keep the experiment intact
            log.warning("revision %d of %s rejected: %s", r, cdir.name, drift)
            rec["rejected"] = drift
            history.append(rec)
            break
        try:
            with _RENDER_LOCK:  # concurrent critique loops share the CPU budget: one render at a time
                video = render_candidate(plan, vdir, scale=scale)
            winner, (v1, v2) = compare_both_orders(client, Path(best["video"]), video, topic)
        except Exception as exc:  # noqa: BLE001
            log.warning("revision %d failed: %s", r, exc)
            rec["error"] = str(exc)[:300]
            history.append(rec)
            break
        # pair_winner "B" only when the revision wins both orders (the judge has position bias)
        rec.update({"video": str(video), "pair_winner": winner, "orders": [v1.winner, v2.winner],
                    "margin": v1.margin, "reason": v1.reason, "reason_swapped": v2.reason})
        history.append(rec)
        if winner == "B":
            best = {**best, "design": design, "plan": plan, "video": video}
    (cdir / "versions.json").write_text(json.dumps(history, indent=1))
    return {**best, "history": history}


def pick_best(client, built: list[dict], topic: str, job: Path) -> int:
    """Index of the candidate the pairwise judge prefers: a knockout, each match judged in both orders. The
    incumbent stays on a split or tie (position bias), so earlier candidates win close calls. -> selection.json."""
    from .ai.judge import compare_both_orders

    idx = [i for i, b in enumerate(built) if b.get("video")]
    if len(idx) <= 1:
        return idx[0] if idx else 0
    champ, matches = idx[0], []
    for i in idx[1:]:
        a, b = built[champ], built[i]
        try:
            winner, (v1, _) = compare_both_orders(client, Path(a["video"]), Path(b["video"]), topic)
        except Exception as exc:  # noqa: BLE001 - the judge must never block a render
            log.warning("judge %s vs %s failed: %s", a["name"], b["name"], exc)
            matches.append({"a": a["name"], "b": b["name"], "error": str(exc)[:300]})
            continue
        matches.append({"a": a["name"], "b": b["name"], "winner": winner, "reason": v1.reason})
        if winner == "B":
            champ = i
    (job / "selection.json").write_text(json.dumps({"picked": built[champ]["name"], "matches": matches}, indent=1))
    log.info("judge picked %s", built[champ]["name"])
    return champ


def create(project: Path, topic: str, *, style: str = "corporate_dystopia", playbook_dir: Path | None = None,
           n_designs: int = 1, preview_scale: float = 0.5, render: bool = True, seed: int = 0,
           target: str = "experiment", extra: str = "", rounds: int = 0,
           ref_dir: Path | None = None, music_each: bool = False, intro: str | None = None,
           music_only: list[str] | None = None, drafts: str = "flash", critique: str = "best") -> Path:
    """Run the design-first pipeline; returns the job directory (candidates/<name>/ + review.html).

    Cost defaults (2026-11-28): `drafts="flash"` writes the concepts and first designs on the analysis model, and
    `critique="best"` lets the (Flash) judge pick one candidate for the critic's redesign on the director model,
    references or not. `drafts="neon"` / `critique="all"` restore director-model drafts / a critique per
    candidate (which needs references)."""
    s = get_settings()
    cache = s.work_dir / "cache"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    job = s.work_dir / "jobs" / f"{stamp}-create-{project.name}"
    job.mkdir(parents=True, exist_ok=True)
    timings: dict[str, float] = {}
    t = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        timings[name] = round(now - t, 1)
        t = now

    client = make_client()
    if drafts == "flash" and client is not None:
        client.models.update({"concepts": client.models["analysis"], "design": client.models["analysis"]})
    spec = None
    if intro:
        from .intro import director_note, parse_intro

        spec = parse_intro(intro)
        (job / "intro.json").write_text(json.dumps(spec.to_dict()))
    if music_only:
        (job / "music.json").write_text(json.dumps(music_only))
    lib = build_library(project, client, cache, topic=topic, extra_videos=[Path(spec.path)] if spec else ())
    if spec:
        extra = (extra + "\n" + director_note(add_intro(lib, spec, cache, topic))).strip()
    lib.stars = star_names(f"{topic} {extra}", lib.segments)
    from .cliprender import band_for

    annotate_speaker_framing(lib, cache, band=band_for(load_style(style).grade.letterbox or 0.0))
    lap("library")
    music = music_options(project, cache, only=music_only)
    if not music:
        raise RuntimeError(f"no music in {project / 'music'}" + (f" matching {music_only}" if music_only else ""))
    lap("music")
    playbook = load_playbook_text(playbook_dir) if playbook_dir else ""
    inp = DesignInputs(topic=topic, style_brief=load_style(style).description, playbook=playbook,
                       feedback=feedback_text(project.name), music=[m.option for m in music.values()],
                       soundbites=lib.soundbite_options[:80], segments=lib.usable, n_designs=n_designs,
                       target=length_target(target, n_designs), extra=extra, sources=source_notes(project),
                       talking=lib.talking, music_each=music_each, stars=lib.stars, board_dir=cache / "board")
    from .ai.design import pick_inventory

    for _ in range(2):  # the director never sees shots under a lower-third label; their stand-ins get checked too
        if not flag_label_plates(lib, pick_inventory(lib.usable, stars=lib.stars), cache):
            break
    lap("label plates")
    designs, director = make_designs(client, inp, design_targets(target, n_designs))
    (job / "designs.json").write_text(json.dumps([d.model_dump() for d in designs], indent=1))
    lap("design")
    built = []
    if lib.intro:
        from .intro import force_intro

        designs = [force_intro(d, lib.intro, music) for d in designs]
    for i, d in enumerate(designs):
        name = f"{i + 1}-{d.name}"[:48]
        cdir = job / "candidates" / name
        cdir.mkdir(parents=True, exist_ok=True)
        plan = compile_with_tracks(d, lib, music, style, topic, cache, seed)
        (cdir / "plan.json").write_text(plan.model_dump_json(indent=1))
        (cdir / "design.json").write_text(d.model_dump_json(indent=1))
        out = None
        if render:
            out = render_candidate(plan, cdir, scale=preview_scale)
        built.append({"name": name, "design": d, "plan": plan, "video": out})
    lap("compile_render")
    from .review import write_review_page

    # First look before the critique: the user's notes outrank the critic, so don't make them wait for it.
    _write_summary(job, topic, director, timings, client, built)
    write_review_page(job, project.name, built)
    print(f"first look: {job / 'review.html'}  ({timing_line(timings)})", flush=True)
    refs = top_references(ref_dir) if (render and rounds > 0 and ref_dir) else []
    if critique == "best" and render and rounds > 0 and client is not None and client.available and any(
            b["video"] for b in built):
        i = pick_best(client, built, topic, job)
        lap("judge")
        built[i] = refine_candidate(client, built[i], lib, music, inp, style, topic, cache, refs, rounds,
                                    preview_scale, seed)
        lap("critique")
        _write_summary(job, topic, director, timings, client, built)
        write_review_page(job, project.name, built)
    elif critique == "all" and refs and client is not None and client.available:
        # critic/judge calls are network-bound: run every candidate's loop at once (renders stay serialised)
        from concurrent.futures import ThreadPoolExecutor

        def one(b: dict) -> dict:
            if not b["video"]:
                return b
            return refine_candidate(client, b, lib, music, inp, style, topic, cache, refs, rounds, preview_scale,
                                    seed)

        with ThreadPoolExecutor(max(1, len(built))) as ex:
            built = list(ex.map(one, built))
        lap("critique")
        _write_summary(job, topic, director, timings, client, built)
        write_review_page(job, project.name, built)
    print(f"timings: {timing_line(timings)}", flush=True)
    if client is not None and client.usage.calls:
        u = client.usage
        print(f"gemini: {u.calls} calls, ~${u.usd:.2f} (thinking {u.thoughts_tokens / 1e3:.0f}k tokens); "
              f"today's spend: edit-engine gemini-spend", flush=True)
    return job


def timing_line(timings: dict[str, float]) -> str:
    total = sum(timings.values())
    return " · ".join(f"{k} {v:.0f}s" for k, v in timings.items()) + f" · total {total / 60:.1f} min"


def _write_summary(job: Path, topic: str, director: str, timings: dict, client, built: list[dict]) -> None:
    (job / "summary.json").write_text(json.dumps({
        "topic": topic, "director": director, "timings": timings,
        "gemini": client.usage.to_dict() if client else None,
        "candidates": [{"name": b["name"], "video": str(b["video"]) if b["video"] else None,
                        "seconds": b["plan"].duration_frames / b["plan"].fps, "notes": b["plan"].meta.notes,
                        "history": b.get("history")}
                       for b in built]}, indent=1))


def render_candidate(plan: EditPlan, cdir: Path, *, scale: float = 0.5) -> Path:
    from .compiler import lipsync_errors
    from .prep import prep_all
    from .render import render_plan
    from .verify import verify_video

    errs = lipsync_errors(plan)
    if errs:  # a face whose words drift is worse than no render
        raise RuntimeError(f"plan fails the lip-sync check: {'; '.join(errs[:3])}")
    cache = get_settings().work_dir / "cache" / "proxies"
    prep_all(plan, cdir / "public", scale=scale, cache_dir=cache)
    out = cdir / ("preview.mp4" if scale < 1 else "final.mp4")
    render_plan(plan, cdir, out, scale=scale)
    rep = verify_video(out, width=round(plan.width * scale / 2) * 2, height=round(plan.height * scale / 2) * 2,
                       fps=plan.fps, expected_duration=plan.duration_frames / plan.fps)
    (cdir / "verify.json").write_text(json.dumps(rep.to_dict(), indent=1))
    return out


def finalize(job: Path, candidate: str | None = None) -> Path:
    """Render a candidate (default: the review favourite, else the first) at full 1080x1920 -> output/."""
    import shutil

    cands = sorted((job / "candidates").iterdir())
    if candidate is None:
        from .review import latest_favourite

        fav = latest_favourite(job)
        candidate = fav or cands[0].name
    cdir = next(c for c in cands if c.name == candidate or c.name.startswith(candidate))
    best = _best_version_dir(cdir)  # the refined version that won its pairwise comparisons
    plan = EditPlan.model_validate_json((best / "plan.json").read_text())
    fdir = cdir / "final"
    fdir.mkdir(exist_ok=True)
    video = render_candidate(plan, fdir, scale=1.0)
    out = get_settings().output_dir / f"{job.name}-{cdir.name}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(video, out)
    return out


def _best_version_dir(cdir: Path) -> Path:
    best = cdir
    hist = cdir / "versions.json"
    if hist.exists():
        for rec in json.loads(hist.read_text()):
            if rec.get("pair_winner") == "B":
                best = cdir / "versions" / f"v{rec['version']}"
    return best


def rerender(job: Path, project: Path, topic: str, *, style: str = "palantir", scale: float = 0.5,
             only: str | None = None, seed: int = 0, plan_only: bool = False) -> Path:
    """Re-compile each candidate's best design with the current code and render it into a new job dir (no
    new Gemini designs): the fast loop for checking compiler/renderer fixes on real designs. `plan_only`:
    plan.json and notes only (the check before the one render)."""
    from .review import write_review_page

    s = get_settings()
    cache = s.work_dir / "cache"
    out = s.work_dir / "jobs" / f"{time.strftime('%Y%m%d-%H%M%S')}-rerender-{job.name.split('-create-')[-1]}"
    spec = None
    if (job / "intro.json").exists():
        from .intro import IntroSpec

        spec = IntroSpec(**json.loads((job / "intro.json").read_text()))
        (out / "intro.json").parent.mkdir(parents=True, exist_ok=True)
        (out / "intro.json").write_text(json.dumps(spec.to_dict()))
    tracks = json.loads((job / "music.json").read_text()) if (job / "music.json").exists() else None
    if tracks:
        out.mkdir(parents=True, exist_ok=True)
        (out / "music.json").write_text(json.dumps(tracks))
    lib = build_library(project, make_client(), cache, topic=topic, extra_videos=[Path(spec.path)] if spec else ())
    if spec:
        add_intro(lib, spec, cache, topic)
    music = music_options(project, cache, only=tracks)
    built = []
    for cdir in sorted((job / "candidates").iterdir()):
        if only and not cdir.name.startswith(only):
            continue
        src = _best_version_dir(cdir)
        design = EditDesign.model_validate_json((src / "design.json").read_text())
        ndir = out / "candidates" / cdir.name
        ndir.mkdir(parents=True, exist_ok=True)
        plan = compile_with_tracks(design, lib, music, style, topic, cache, seed)
        (ndir / "plan.json").write_text(plan.model_dump_json(indent=1))
        (ndir / "design.json").write_text(design.model_dump_json(indent=1))
        (ndir / "from.txt").write_text(str(src))
        if plan_only:
            print(f"{cdir.name}: {plan.duration_frames / plan.fps:.2f}s, {len(plan.clips)} clips")
            for n in plan.meta.notes:
                print(f"  note: {n}")
            continue
        video = render_candidate(plan, ndir, scale=scale)
        built.append({"name": cdir.name, "design": design, "plan": plan, "video": video})
    if plan_only:
        return out
    (out / "summary.json").write_text(json.dumps({"from": str(job), "candidates": [
        {"name": b["name"], "video": str(b["video"]), "seconds": b["plan"].duration_frames / b["plan"].fps,
         "notes": b["plan"].meta.notes} for b in built]}, indent=1))
    write_review_page(out, project.name, built)
    return out

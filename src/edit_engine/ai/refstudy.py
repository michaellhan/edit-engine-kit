"""Study real reference edits and distil a style playbook.

Each reference is watched in full (video + audio) by the director model, which writes a second-by-second
breakdown: hook, structure, how soundbites and music are used, techniques (and where), typography, ending,
and why it performs. Deterministic measurements from `reference.py` (cut timing vs the beat, shot lengths,
flashes, shake, grade) are attached as evidence. A second call combines all breakdowns into a playbook of
concrete, reusable techniques expressed in the director's vocabulary, plus measured ranges that are priors
for experiments, not constants. The playbook goes into every design prompt for that style.

Timestamps in breakdowns are analysis only; they never reach a timeline.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict
from pathlib import Path

from pydantic import BaseModel, Field

from ..media import ffmpeg
from .gemini import GeminiClient, GeminiUnavailable, video_image

log = logging.getLogger(__name__)
MAX_INLINE_BYTES = 18_000_000


class Beat(BaseModel):
    at_s: float = Field(description="Approximate start (seconds) in the reference")
    to_s: float
    picture: str = Field(description="What is on screen: subject, framing, motion")
    sound: str = Field(description="What we hear: music part, quote (verbatim if short), SFX, silence")
    techniques: list[str] = Field(default_factory=list, description="Editing techniques used here")
    purpose: str = Field(description="What this beat does to the viewer")


class Technique(BaseModel):
    name: str
    how: str = Field(description="Exactly how it is executed (timing relative to the music, duration, curve)")
    where: str = Field(description="Where in the edit and how often")
    why: str


class Breakdown(BaseModel):
    summary: str
    duration_s: float
    first_frame: str
    first_second: str
    first_three_seconds: str
    hook_type: str = Field(description="e.g. shocking quote cold open, visual hero shot, text question, drop start")
    arc: str = Field(description="The structure in one line, e.g. quote -> build -> drop montage -> final quote")
    timeline: list[Beat]
    music: str = Field(description="Genre, track if recognisable, treatment (slowed, reverb, sped up), how it is "
                       "cut (pauses, jumps, where the drop lands)")
    soundbites: str = Field(description="Who speaks, which lines, on camera or voiceover, ducking/silence")
    sfx: str
    techniques: list[Technique]
    typography: str = Field(description="Fonts (style), size, placement, animation, captions or not")
    look: str = Field(description="Grade, contrast, grain, letterbox, overlays")
    pacing: str = Field(description="Shot lengths and how pacing changes over the edit")
    ending: str
    why_it_performs: str = Field(description="Honest reasons people watch to the end, rewatch, share")
    weaknesses: str
    footage_needed: list[str] = Field(default_factory=list, description="Kinds of shots this edit relies on")


class PlaybookTechnique(BaseModel):
    name: str
    recipe: str = Field(description="How to do it in the director's vocabulary (moments, music play/duck/silent, "
                        "jumps to the drop, shot beats, speed presets, transitions, effects, sfx, text presets)")
    when: str
    why: str
    seen_in: list[str] = Field(default_factory=list, description="Reference ids that use it")


class Playbook(BaseModel):
    style: str
    essence: str = Field(description="What these edits are, in a short paragraph")
    hook_patterns: list[str]
    arcs: list[str] = Field(description="Common structures, each as a moment sequence")
    audio: list[str] = Field(description="Music choice/treatment, soundbite use, silence, SFX patterns")
    techniques: list[PlaybookTechnique]
    typography: list[str]
    look: list[str]
    pacing: list[str] = Field(description="Observed pacing as ranges (priors to experiment with, not rules)")
    endings: list[str]
    footage_priorities: list[str] = Field(description="Which shots matter most, in order")
    avoid: list[str]


BREAKDOWN_PROMPT = """You are a top short-form video editor studying a TikTok edit ({label}).{user_note}
Watch the whole video WITH its audio. Describe precisely how it is made, as if teaching another editor to
recreate the craft (not the content). Be concrete: timings relative to the music, durations, speed curves,
transition types, caption style, exact quotes when short. Times are approximate seconds in this video.
Measured facts from frame analysis (trust these over impressions for counts and timing):
{metrics}
Return JSON matching the schema."""

PLAYBOOK_PROMPT = """You are writing the editing playbook for "{style}" edits, distilled from {n} real, successful
TikTok edits studied below (each with measured facts). The playbook will be given to an AI director that
designs edits in this vocabulary:
- moments (hook, quote, build, drop, payoff, ending...), each with a length in beats/bars or 'soundbite'
- music per moment: play | duck | silent (music stops, resumes later or jumps to a bar such as the drop)
- shots with beats, speed presets (normal, slow, very_slow, fast, ramp_in, ramp_out, velocity_hit, freeze),
  moves (push_in, pull_out, punch_in, drift), layouts (fill = 9:16 crop following the subject, fit_blur =
  whole frame over a blurred copy), transitions (cut, whip, zoom_through, glitch, flash, dip_black, blur, match)
- effects (flash, shake, zoom_punch, rgb_split, glitch, blur_in, strobe, fade_black) and sfx (whoosh, riser,
  impact, subDrop, glitch, reverse, click, boom) at start/end/each_cut/first_word/last_word
- text presets: caption (word-synced quotes), impact, kinetic, typewriter, title, subtitle
Some studies are marked USER-LIKED or USER-DISLIKED: those were picked by the person these edits are for and
outrank view counts. Their notes are direct creative feedback. Build the playbook mainly from USER-LIKED and
high-view edits, and turn USER-DISLIKED traits into 'avoid' entries (unless a liked edit also does them).
Extract what actually makes these edits work: hook patterns, arcs, audio patterns, concrete technique recipes
in that vocabulary, typography, look, pacing ranges (as observed ranges — priors for experiments, not rules),
endings, which footage matters most, and what to avoid. Prefer techniques seen in several references; say
which references use each. Do not invent techniques the references do not show.

{studies}
Return JSON matching the schema."""


def _small_copy(path: Path, cache_dir: Path) -> Path:
    """A <= ~18 MB 540p copy with audio for inline upload (cached by source identity)."""
    st = path.stat()
    key = hashlib.sha1(f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:12]
    out = cache_dir / f"{path.stem}-{key}-540.mp4"
    if out.exists():
        return out
    cache_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg(["-i", str(path), "-vf", "scale=-2:'min(960,ih)'", "-r", "24", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "30", "-threads", "2", "-c:a", "aac", "-b:a", "96k", "-ac", "1", "-movflags", "+faststart",
            str(out)])
    if out.stat().st_size > MAX_INLINE_BYTES:
        ffmpeg(["-y", "-i", str(path), "-vf", "scale=-2:640", "-r", "20", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "34", "-threads", "2", "-c:a", "aac", "-b:a", "64k", "-ac", "1", str(out)])
    return out


def _metrics_text(path: Path, cache_dir: Path) -> tuple[str, dict]:
    from ..reference import analyze_reference

    st = path.stat()
    cache_dir.mkdir(parents=True, exist_ok=True)
    cf = cache_dir / f"metrics-{path.stem}-{st.st_size}-{st.st_mtime_ns}.json"
    if cf.exists():
        d = json.loads(cf.read_text())
    else:
        try:
            d = asdict(analyze_reference(path))
        except Exception as exc:  # noqa: BLE001 - metrics are evidence, not required
            log.warning("metrics failed for %s: %s", path.name, exc)
            d = {}
        cf.write_text(json.dumps(d))
    if not d:
        return "(no measurements)", d
    keep = ["duration", "cuts_per_second", "median_shot_s", "p10_shot_s", "p90_shot_s", "tempo", "beats_per_cut",
            "on_beat", "on_downbeat", "on_offbeat", "flash_rate", "shake_rate", "slowmo_share", "letterbox",
            "text_share", "saturation", "luma"]
    lines = [f"- {k}: {round(d[k], 3) if isinstance(d[k], float) else d[k]}" for k in keep if k in d]
    cuts = d.get("cuts") or []
    lines.append(f"- cut times (s): {', '.join(f'{c:.2f}' for c in cuts[:80])}")
    return "\n".join(lines), d


def study_reference(client: GeminiClient, path: Path, cache_dir: Path, label: str, user_note: str = ""
                    ) -> tuple[Breakdown, dict]:
    metrics_txt, metrics = _metrics_text(path, cache_dir)
    small = _small_copy(path, cache_dir)
    st = small.stat()
    video = video_image(small, f"Reference {label}:")  # ~8 fps: at the default 1 fps the cuts are invisible
    bd = client.generate(role="director", prompt=BREAKDOWN_PROMPT.format(label=label, metrics=metrics_txt, user_note=user_note),
                         schema=Breakdown, images=[video], temperature=0.2, media_low=False,
                         images_key=f"{small.name}|{st.st_size}|fps={video.fps:g}", rules=False)
    return bd, metrics


def build_playbook(client: GeminiClient, style: str, refs: list[Path], out_dir: Path, cache_dir: Path,
                   info: dict[str, dict] | None = None, user: dict[str, tuple[bool, str]] | None = None) -> Playbook:
    """`user`: file stem -> (bad, note) for the user's own references (userrefs.py)."""
    user = user or {}
    """Study every reference and write playbook.json, breakdowns.json and playbook.md into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    from concurrent.futures import ThreadPoolExecutor

    def one(p: Path):
        bad, note = user.get(p.stem, (False, ""))
        un = ""
        if p.stem in user:
            un = ("\nThe person these edits are for DISLIKES this one" if bad else
                  "\nThe person these edits are for picked this one as a favourite") + (f": {note}" if note else ".")
        try:
            return p, study_reference(client, p, cache_dir, p.stem, un)
        except GeminiUnavailable as exc:
            log.warning("study failed for %s: %s", p.name, exc)
            return p, None

    studies: list[dict] = []
    with ThreadPoolExecutor(3) as ex:
        results = list(ex.map(one, refs))
    for p, res in results:
        if res is None:
            continue
        bd, metrics = res
        label = p.stem
        meta = (info or {}).get(p.stem, {})
        tag = ("USER-DISLIKED" if user[label][0] else "USER-LIKED") if label in user else ""
        studies.append({"id": label, "user": tag, "user_note": user.get(label, (False, ""))[1],
                        "views": meta.get("view_count"), "title": meta.get("title"),
                        "breakdown": bd.model_dump(), "metrics": {k: v for k, v in metrics.items()
                                                                  if not isinstance(v, list)}})
    (out_dir / "breakdowns.json").write_text(json.dumps(studies, indent=1))
    if not studies:
        raise GeminiUnavailable("no reference could be studied")
    pb = synthesize_playbook(client, style, studies)
    (out_dir / "playbook.json").write_text(pb.model_dump_json(indent=1))
    (out_dir / "playbook.md").write_text(playbook_markdown(pb))
    return pb


def _studies_text(studies: list[dict], *, timelines: bool = True) -> str:
    def bd(s: dict) -> dict:
        return s["breakdown"] if timelines else {k: v for k, v in s["breakdown"].items() if k != "timeline"}

    return "\n\n".join(f"### {s['id']} {s.get('user', '')} (views: {s['views']}, title: {s['title']})"
                       f"{' user note: ' + s['user_note'] if s.get('user_note') else ''}\n"
                       f"{json.dumps(bd(s), separators=(',', ':'))}\nmeasured: {json.dumps(s['metrics'])}"
                       for s in studies)


def synthesize_playbook(client: GeminiClient, style: str, studies: list[dict]) -> Playbook:
    """One synthesis call over all breakdowns. The strong model sometimes hits its server deadline on ~50k
    tokens of input, so: full breakdowns -> without per-beat timelines -> the faster analysis model."""
    attempts = [("director", True), ("director", False), ("analysis", False)]
    last: Exception | None = None
    for role, timelines in attempts:
        prompt = PLAYBOOK_PROMPT.format(style=style, n=len(studies), studies=_studies_text(studies, timelines=timelines))
        try:
            return client.generate(role=role, prompt=prompt, schema=Playbook, temperature=0.2, rules=False)
        except GeminiUnavailable as exc:
            log.warning("playbook synthesis (%s, timelines=%s) failed: %s", role, timelines, exc)
            last = exc
    raise GeminiUnavailable(f"playbook synthesis failed: {last}")


def playbook_markdown(pb: Playbook) -> str:
    out = [f"# Playbook: {pb.style}", "", pb.essence, ""]

    def section(title: str, items: list[str]) -> None:
        out.extend([f"## {title}", *[f"- {i}" for i in items], ""])

    section("Hooks", pb.hook_patterns)
    section("Arcs", pb.arcs)
    section("Audio", pb.audio)
    out.append("## Techniques")
    for t in pb.techniques:
        seen = f" (seen in: {', '.join(t.seen_in)})" if t.seen_in else ""
        out.append(f"- **{t.name}**{seen}: {t.recipe} When: {t.when} Why: {t.why}")
    out.append("")
    section("Typography", pb.typography)
    section("Look", pb.look)
    section("Pacing (observed ranges, priors not rules)", pb.pacing)
    section("Endings", pb.endings)
    section("Footage priorities", pb.footage_priorities)
    section("Avoid", pb.avoid)
    return "\n".join(out)


def load_playbook_text(style_dir: Path) -> str:
    md = style_dir / "playbook.md"
    return md.read_text() if md.exists() else ""

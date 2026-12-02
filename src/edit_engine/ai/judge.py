"""Audiovisual judging, pairwise, against real references and between candidates (no absolute scores).

- `compare_to_references`: the critic watches a candidate next to top references (all with audio) and says
  where it falls short, what to fix, and returns a revised EditDesign in the director's vocabulary.
- `compare_pair`: which of two candidates a viewer would watch to the end / share, per dimension.
- `compare_both_orders`: the calibrated judge (`judge_pair`, JUDGE_VARIANT) in both orders; a winner only when both
  agree. Every judge model tried here
  has position bias (gemini-4-argon and gemini-4-neon each picked the video shown first in both orders on some
  pairs), so a one-order verdict is close to a coin flip.
The revised design is compiled and rendered again; a candidate only replaces its parent if it wins the
pairwise comparison (pipeline). The user's A/B picks in the review page outrank all of this.
"""

from __future__ import annotations

import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .design import DesignInputs, EditDesign, inventory_text
from .gemini import GeminiClient, Image, video_image

log = logging.getLogger(__name__)
DIMENSIONS = ("first second / hook", "audio (music, quotes, sfx, silence)", "pacing and rhythm",
              "footage relevance and quality", "framing and text legibility", "payoff and ending",
              "polish (transitions, effects, grade)")


class Problem(BaseModel):
    at_s: float = Field(description="Approximate second in the candidate")
    what: str
    fix: str


class RefComparison(BaseModel):
    vs_references: Literal["far_worse", "worse", "comparable", "better"]
    first_second: str = Field(description="Would a viewer stop scrolling? Why / why not")
    gaps: list[str] = Field(description="What the references do that the candidate does not, most important first")
    problems: list[Problem]
    would_post: bool
    revised_design: EditDesign = Field(description="The candidate's design revised to fix the most important "
                                                   "problems, using only ids from the inventory")


class DimVerdict(BaseModel):
    dimension: str
    winner: Literal["A", "B", "tie"]
    why: str


class PairVerdict(BaseModel):
    dimensions: list[DimVerdict]
    winner: Literal["A", "B", "tie"]
    margin: Literal["clear", "slight", "none"]
    reason: str


JUDGE_W, JUDGE_H = 540, 960  # every video the judge sees: candidates are 540x960 previews, references and
# finals are 576x1024..1080x1920, and a sharper picture is a confound (Dominance at 1080p vs 540p candidates)


def judge_box(width: int, height: int) -> tuple[int, int]:
    """The frame the judge sees a video in: JUDGE_W x JUDGE_H, or JUDGE_H x JUDGE_W for a landscape video (true 16:9
    edits, 2026-11-29: padded into 9:16 the reviewer marked every one down as letterboxed). Same pixel count."""
    return (JUDGE_H, JUDGE_W) if width > height else (JUDGE_W, JUDGE_H)


def matched(path: Path) -> Path:
    """`path` fit + padded into its judge_box (audio kept), cached in work/cache/judge by file identity."""
    import hashlib

    from ..config import get_settings
    from ..media import probe_video

    try:
        info = probe_video(path)
    except Exception:  # noqa: BLE001 - unprobeable: send as is
        return path
    box = judge_box(info.width, info.height)
    if (info.width, info.height) == box:
        return path
    st = path.stat()
    key = hashlib.sha1(f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]
    size = f"{JUDGE_W}" if box == (JUDGE_W, JUDGE_H) else f"{box[0]}x{box[1]}"
    out = get_settings().work_dir / "cache" / "judge" / f"{path.stem[:40]}-{key}-{size}.mp4"
    with _MATCH_LOCKS.setdefault(str(out), threading.Lock()):  # both orders of a pair run in parallel
        if out.exists() and _playable(out, box):
            return out
        return _transcode_matched(path, out, box)  # missing, or a broken copy (two writers raced before the lock)


def _playable(path: Path, box: tuple[int, int] = (JUDGE_W, JUDGE_H)) -> bool:
    from ..media import probe_video

    try:
        info = probe_video(path)
    except Exception:  # noqa: BLE001
        return False
    return (info.width, info.height) == box and info.duration > 0


_MATCH_LOCKS: dict[str, threading.Lock] = {}


def _transcode_matched(path: Path, out: Path, box: tuple[int, int] = (JUDGE_W, JUDGE_H)) -> Path:
    import os
    import subprocess

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"{out.stem}.{os.getpid()}.{threading.get_ident()}.tmp.mp4")
    w, h = box
    vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "2", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", str(tmp)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=300)
    except Exception as exc:  # noqa: BLE001 - the judge still runs, just unmatched
        log.warning("judge: could not match %s to %dx%d: %s", path.name, w, h, exc)
        tmp.unlink(missing_ok=True)
        return path
    tmp.replace(out)
    return out


def _video(path: Path, label: str) -> Image:
    # matched resolution, sampled at ~8 fps (at Gemini's default 1 fps the judge misses shots)
    return video_image(matched(path), label)


REF_PROMPT = """You are a demanding short-form editor judging an automated TikTok edit about {topic}.
{opening} would they stop scrolling in the first
second, watch to the end, rewatch, share? Be specific and honest; do not reward motion or effects for their
own sake. Name concrete problems with approximate seconds and a fix each.

Then revise the candidate's design to fix the most important problems. The design language and the full
inventory (music, soundbites, footage ids) are below; use only ids that exist. Never write seconds or frames
in the design. Keep what works. Text: a slammed word on the quote's punchline (on_word in its last line, into
the drop) is the references' strongest text device - keep it, or add one; move a slam that lands mid-sentence
to the punchline instead of deleting it.
{keep}

## Candidate's current design
{design}

{inventory}
{feedback}
Return JSON matching the schema."""


def compare_to_references(client: GeminiClient, candidate: Path, design: EditDesign, refs: list[Path],
                          inp: DesignInputs, feedback: str = "", keep: str = "") -> RefComparison:
    """`keep`: what the revision must preserve (this candidate's bet: concept, music, length). With no `refs` the
    critic judges against the style as it knows it (create's Neon final runs even without --references)."""
    images = [_video(r, f"Reference {i + 1}:") for i, r in enumerate(refs)]
    images.append(_video(candidate, "CANDIDATE:"))
    opening = (f"First you see {len(refs)} real, successful reference edits of this style, then the CANDIDATE "
               "(watch everything with\naudio). Compare the candidate to the references as a viewer would:" if refs
               else "You see the CANDIDATE (watch it with audio). Compare it to the most successful edits of this "
                    "style you know (vs_references = against those) as a viewer would:")
    prompt = REF_PROMPT.format(topic=inp.topic, opening=opening, design=design.model_dump_json(indent=1), keep=keep,
                               inventory=inventory_text(inp),
                               feedback=f"\n## The user's feedback so far (outranks your taste)\n{feedback}"
                               if feedback else "")
    return client.generate(role="critic", prompt=prompt, schema=RefComparison, images=images, temperature=0.3,
                           media_low=False)


PAIR_PROMPT = """Two versions of a TikTok edit about {topic}: A then B (watch both with audio).
Which would more viewers watch to the end, rewatch and share? Judge each dimension: {dims}.
A tie is allowed only when they are genuinely equivalent. Return JSON matching the schema."""


def _well_formed(v: PairVerdict) -> bool:
    """The judge sometimes returns schema-valid junk (2 of 7 dimensions, reason "" or "test"): not a verdict."""
    return len({d.dimension for d in v.dimensions}) >= len(DIMENSIONS) - 1 and len(v.reason.strip()) >= 20


def compare_pair(client: GeminiClient, a: Path, b: Path, topic: str) -> PairVerdict:
    images = [_video(a, "A:"), _video(b, "B:")]
    for temperature in (0.1, 0.4):  # the retry's temperature is a new cache key, so junk isn't served again
        v = client.generate(role="critic", prompt=PAIR_PROMPT.format(topic=topic, dims="; ".join(DIMENSIONS)),
                            schema=PairVerdict, images=images, temperature=temperature, media_low=False)
        if _well_formed(v):
            return v
        log.warning("malformed pairwise verdict (%d dimensions, reason %r); retrying", len(v.dimensions),
                    v.reason[:40])
    raise ValueError("the pairwise judge returned a malformed verdict twice")


def judge_variant() -> str:
    """The pairwise judge used for promotions: EDIT_ENGINE_JUDGE, default the calibrated one (JUDGE_VARIANT)."""
    v = os.environ.get("EDIT_ENGINE_JUDGE", JUDGE_VARIANT)
    return v if v in ("pair", "noted") else JUDGE_VARIANT


def judge_pair(client: GeminiClient, a: Path, b: Path, topic: str) -> PairVerdict:
    return (compare_pair_noted if judge_variant() == "noted" else compare_pair)(client, a, b, topic)


def compare_both_orders(client: GeminiClient, a: Path, b: Path, topic: str) -> tuple[str, list[PairVerdict]]:
    """Judge (a, b) and (b, a). Returns "A" or "B" (in the caller's order) only when both orders agree, "split"
    when they disagree (the judge followed position, not content) and "tie" otherwise; plus both verdicts, the
    second still in its own (swapped) labels."""
    with ThreadPoolExecutor(2) as ex:
        v1, v2 = ex.map(lambda p: judge_pair(client, p[0], p[1], topic), [(a, b), (b, a)])
    w2 = {"A": "B", "B": "A", "tie": "tie"}[v2.winner]
    if v1.winner == w2:
        return v1.winner, [v1, v2]
    return ("split" if "tie" not in (v1.winner, w2) else "tie"), [v1, v2]


# ---- judge variants (measured by ai/judgecal.py; the calibrated one is JUDGE_VARIANT) ----
# Calibration 2026-11-28 (gemini-4-neon, 8 fps, 540x960; 10 known-answer pairs = an edit vs a copy degraded one
# way, both orders): "pair" and "noted" both decide 8/10 right, 0 wrong. Both catch a 1.5 s freeze, a blurred
# first 2 s, a washed-out grade and a cut-off ending every time, and both MISS a 7-frame (233 ms) A/V offset (they
# call the two "identical"): beat sync must stay deterministic, the judge cannot police it. "noted" (notes on
# each video before comparing, one call) had no position splits (pair: 1 in 11) and picked the first-shown video
# exactly half the time (pair: 0.56). On 5 real candidate pairs "noted" gave the same verdict in both orders
# every time; "pair" split on 2 of the 3 it decided and returned junk twice on a fourth. "notes" (each video watched
# alone, then a text-only comparison) degenerates on this model: half its verdicts broke after the second
# dimension ("Wait", "Placeholder"). "scores" (per-video 1-10 totals) got 3 of 10 wrong. Reports: work/judgecal/.
JUDGE_VARIANT = "noted"


class TimedNote(BaseModel):
    at_s: float = Field(description="Approximate second in the video")
    what: str


class DimScore(BaseModel):
    dimension: str
    score: int = Field(description="1 (unwatchable) .. 10 (as good as the best human edits)")


class WatchNotes(BaseModel):
    summary: str = Field(description="What the edit is, in one sentence")
    first_second: str = Field(description="What the first second shows; would it stop the scroll?")
    beat_sync: str = Field(description="Do cuts and hits land exactly on the music's beats? Name any that land early "
                                       "or late; is speech in sync with the lips?")
    dead_spots: list[TimedNote] = Field(description="Frozen, empty, murky, blurred or overlong moments")
    picture: str = Field(description="Grade, contrast, sharpness, framing, text legibility")
    audio: str = Field(description="Music energy and mix, quotes, sound effects, silence")
    ending: str = Field(description="Does it land on purpose, or stop abruptly mid-phrase?")
    problems: list[TimedNote] = Field(description="Every flaw a demanding editor would fix, most serious first")
    scores: list[DimScore] = Field(description="One score per dimension")


NOTES_PROMPT = """You are a demanding short-form editor. Watch this TikTok edit about {topic} with audio, closely,
frame by frame where it matters. Write precise notes that would let a colleague compare it with another cut of
the same edit without seeing either: what the first second shows, whether every cut and hit lands on the beat
(early or late by even a few frames counts), any frozen, blurred, murky or empty moment with its second, the
picture (grade, contrast, sharpness, framing, text), the audio (music energy, mix, quotes, sync), how it ends,
and every flaw. Be concrete; do not praise. Score each dimension: {dims}. Return JSON matching the schema."""


def watch_notes(client: GeminiClient, video: Path, topic: str) -> WatchNotes:
    """One video on its own (no position to be biased by); cached per video by the client."""
    return client.generate(role="critic", prompt=NOTES_PROMPT.format(topic=topic, dims="; ".join(DIMENSIONS)),
                           schema=WatchNotes, images=[_video(video, "VIDEO:")], temperature=0.1, media_low=False)


NOTES_PAIR_PROMPT = """Two cuts of a TikTok edit about {topic}. A demanding editor watched each one on its own and
wrote the notes below (identical instructions for both). From the notes, which cut would more viewers watch to
the end, rewatch and share? Weigh concrete defects (off-beat cuts, frozen or blurred moments, a weak first
second, a washed-out picture, an abrupt ending) over style preferences. Judge each dimension: {dims}. A tie is
allowed only when the notes describe equivalent cuts. Return JSON matching the schema.

## Cut A
{a}

## Cut B
{b}"""


def _notes_text(n: WatchNotes) -> str:
    return n.model_dump_json(indent=1, exclude={"scores"})


def compare_by_notes(client: GeminiClient, a: WatchNotes, b: WatchNotes, topic: str) -> PairVerdict:
    prompt = NOTES_PAIR_PROMPT.format(topic=topic, dims="; ".join(DIMENSIONS), a=_notes_text(a), b=_notes_text(b))
    for temperature in (0.1, 0.4):
        v = client.generate(role="critic", prompt=prompt, schema=PairVerdict, temperature=temperature)
        if _well_formed(v):
            return v
    raise ValueError("the notes judge returned a malformed verdict twice")


def score_total(n: WatchNotes) -> float:
    return float(sum(max(1, min(10, s.score)) for s in n.scores))


class NotedVerdict(BaseModel):
    notes_a: WatchNotes = Field(description="Video A on its own, as if B did not exist")
    notes_b: WatchNotes = Field(description="Video B on its own, as if A did not exist")
    dimensions: list[DimVerdict]
    winner: Literal["A", "B", "tie"]
    margin: Literal["clear", "slight", "none"]
    reason: str


NOTED_PROMPT = """Two versions of a TikTok edit about {topic}: A then B (watch both with audio, closely).
First write notes on each video on its own, as if you had not seen the other: its first second, whether every
cut and hit lands on the beat (a few frames early or late counts), frozen, blurred, murky or empty moments with
their seconds, the picture, the audio, the ending, every flaw. Only then compare them: which would more viewers
watch to the end, rewatch and share? Concrete defects outweigh style preferences, and the order you saw them in
is irrelevant. Judge each dimension: {dims}. A tie is allowed only when they are genuinely equivalent.
Return JSON matching the schema."""


def compare_pair_noted(client: GeminiClient, a: Path, b: Path, topic: str) -> PairVerdict:
    images = [_video(a, "A:"), _video(b, "B:")]
    for temperature in (0.1, 0.4):
        v = client.generate(role="critic", prompt=NOTED_PROMPT.format(topic=topic, dims="; ".join(DIMENSIONS)),
                            schema=NotedVerdict, images=images, temperature=temperature, media_low=False)
        pv = PairVerdict(dimensions=v.dimensions, winner=v.winner, margin=v.margin, reason=v.reason)
        if _well_formed(pv):
            return pv
        log.warning("malformed noted verdict (%d dimensions); retrying", len(v.dimensions))
    raise ValueError("the noted judge returned a malformed verdict twice")

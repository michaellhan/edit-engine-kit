"""Gemini ratings for soundbite candidates (text only, cached, batched, budgeted).

The heuristic scores from `soundbites.py` pre-select the `limit` most promising candidates (near-duplicates
dropped); Gemini rates them in batches of `batch` (one call each). Ratings blend with the heuristic (so a
model glitch cannot zero a strong quote) and set `rated_by="gemini"`; unrated candidates then lose 15% quotability so the
two scales stay comparable. Without a key, past the budget or on any
failure the heuristic scores simply stay. The model sees ids and text only, never edits times.
"""

from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from ..soundbites import Soundbite, top_soundbites
from .gemini import GeminiClient, GeminiUnavailable

log = logging.getLogger(__name__)

BATCH = 30
LIMIT = 90


class BiteRating(BaseModel):
    id: str
    quotability: float = Field(description="0-1: works as a standalone spoken moment in a viral edit")
    intensity: float = Field(description="0-1: conviction, force, menace or emotional charge of the delivery/words")
    theme: str = Field(default="", description="2-4 words, e.g. 'western values', 'deterrence', 'mocking critics'")
    interviewer: bool = Field(default=False, description="true if this is likely the interviewer, not the subject")


class BiteRatings(BaseModel):
    ratings: list[BiteRating]


PROMPT = """You are choosing spoken soundbites for a short vertical (TikTok) edit about: {topic}.
Successful edits of this kind lay one or two bold, self-contained lines from the subject over music: a hook
line that stops the scroll, a line that lands right before the drop, a closing line people quote.

Rate every candidate below. Use exactly the ids given.
- quotability (0-1): a complete, memorable thought that makes sense without context; bold, confident, quotable,
  surprising or provocative. Low for fragments, hedging, filler, rambling, lists, mid-argument clauses.
- intensity (0-1): force and conviction of the words (and, as far as text shows, the delivery).
- theme: a few words naming what it is about.
- interviewer: true if the line sounds like the interviewer's question or remark rather than the subject.

Candidates (id | seconds | text):
{lines}
"""


def rate_soundbites(bites: list[Soundbite], client: GeminiClient, *, topic: str, limit: int = LIMIT,
                    batch: int = BATCH) -> int:
    """Rate up to `limit` candidates in place; returns how many got Gemini ratings."""
    if not client.available or not bites:
        return 0
    pool = top_soundbites(bites, n=limit, max_overlap=0.8)
    by_id = {b.id: b for b in bites}
    rated = 0
    for i in range(0, len(pool), batch):
        chunk = sorted(pool[i:i + batch], key=lambda b: b.id)
        lines = "\n".join(f"{b.id} | {b.duration:.1f} | {b.text}" for b in chunk)
        try:
            resp = client.generate("director", PROMPT.format(topic=topic or "the subject", lines=lines),
                                   BiteRatings, temperature=0.2)
        except GeminiUnavailable as exc:
            log.info("soundbite rating fell back to heuristics: %s", exc)
            break
        allowed = {b.id for b in chunk}
        for r in resp.ratings:
            b = by_id.get(r.id)
            if b is None or r.id not in allowed:
                continue
            q = min(1.0, max(0.0, r.quotability))
            it = min(1.0, max(0.0, r.intensity))
            if r.interviewer:
                q *= 0.3
            b.quotability = round(max(0.0, 0.75 * q + 0.25 * b.quotability - 0.075 * (2 - b.clean_edges)), 4)
            b.intensity = round(0.6 * it + 0.4 * b.intensity, 4)
            b.theme = r.theme[:60]
            b.rated_by = "gemini"
            rated += 1
    if rated:  # keep the two scales comparable: unrated candidates were the heuristic's weaker ones
        for b in bites:
            if b.rated_by != "gemini":
                b.quotability = round(0.85 * b.quotability, 4)
    return rated


TRANSLATE_TOP = 25  # per source: the lines that can reach the director's top-80 list


class BiteTranslation(BaseModel):
    id: str
    english: str = Field(description="natural English subtitle for the line, as a fan sub would write it")


class BiteTranslations(BaseModel):
    translations: list[BiteTranslation]


TRANSLATE_PROMPT = """Translate these spoken lines (from {topic}) into short, natural English subtitles for an
English-speaking TikTok audience. Keep names, attitude and punch; no notes or brackets. Use exactly the ids given.

Lines (id | text):
{lines}
"""


def translate_soundbites(bites: list[Soundbite], client: GeminiClient, *, topic: str,
                         top: int = TRANSLATE_TOP) -> int:
    """English subtitles for the best non-English lines (one cached call per source); returns how many."""
    if not client.available or not bites:
        return 0
    pool = sorted(sorted(bites, key=lambda b: -b.score)[:top], key=lambda b: b.id)
    lines = "\n".join(f"{b.id} | {b.text}" for b in pool)
    try:
        resp = client.generate("director", TRANSLATE_PROMPT.format(topic=topic or "a video", lines=lines),
                               BiteTranslations, temperature=0.2, rules=False)
    except GeminiUnavailable as exc:
        log.info("soundbite translation skipped: %s", exc)
        return 0
    by_id = {b.id: b for b in pool}
    done = 0
    for t in resp.translations:
        b = by_id.get(t.id)
        en = " ".join(t.english.split())
        if b is not None and en and en != b.text:
            b.translation = en[:200]
            done += 1
    return done


def translate_line(text: str, client: GeminiClient, *, topic: str, line_id: str = "intro") -> str:
    """English subtitle for one non-English line (the user's intro clip); "" when unavailable."""
    if not client.available or not text.strip():
        return ""
    try:
        resp = client.generate("director", TRANSLATE_PROMPT.format(topic=topic or "a video",
                                                                   lines=f"{line_id} | {text}"),
                               BiteTranslations, temperature=0.2, rules=False)
    except GeminiUnavailable as exc:
        log.info("intro translation skipped: %s", exc)
        return ""
    en = next((" ".join(t.english.split()) for t in resp.translations if t.id == line_id), "")
    return en[:200] if en and en != text else ""

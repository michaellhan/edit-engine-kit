"""Idea first: premises for an edit, before any shot is chosen.

The edits people share are built on an idea: a news anchor announcing Jensen is back as CEO, Padme's
"if it works" recast as the Roman Empire, a Thiel line answered by a roll call of defense companies. The
montage is the payoff of that idea, not the idea. Shots and pacing were designed in one call, so the idea
came out as a by-product of whatever quote ranked highest. This module asks for several distinct premises
first: what the setup is, where the meaning turns, what the payoff proves. Each design then executes one of
them. The candidates differ in idea, not just in cut rate.
"""

from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from .gemini import GeminiClient, GeminiUnavailable

log = logging.getLogger(__name__)


class Concept(BaseModel):
    name: str = Field(description="Short slug, e.g. 'judge-us-by-our-enemies'")
    premise: str = Field(description="The idea in one sentence: what the viewer gets and feels")
    setup: str = Field(description="How it opens: which soundbite id(s) or image, and why the first second "
                       "stops the scroll")
    turn: str = Field(description="Where the meaning flips or the drop lands, and what exactly lands there "
                      "(the word, the image, the music hit)")
    payoff: str = Field(description="What the montage shows and proves; which footage sources it draws on")
    ending: str = Field(description="How it ends (a second line, a loop to the opening, a held image) and why")
    music: str = Field(description="Which offered music id and why it fits (irony, menace, triumph...)")
    format: str = Field(description="Which proven reference format it adapts, or 'new' with why it can work")
    risk: str = Field(description="The honest weakness of this idea")


class ConceptSet(BaseModel):
    concepts: list[Concept] = Field(description="Ranked best first")


PROMPT = """You are the creative lead for a short vertical TikTok edit about {topic}.
Style: {style_brief}

The edits that get shared are built on ONE clear idea, set up in the first seconds and paid off on the beat
drop. Examples from the edits the user picked as favourites:
- A breaking-news anchor says "Nvidia's board has reinstated Jensen Huang as CEO", Jensen pops up over the
  anchor ("Hello... again"), the stock chart crashes then spikes on the drop, then a hype montage of
  Jensen and GPUs. Idea: the king is back (current events, a playful turn).
- Star Wars: "then they should be made to." "That sounds an awful lot like a dictatorship." "Well, if it
  works..." and the SPQR banner fades over Anakin's face; the drop is a Roman Empire montage. Idea: a
  famous line recast as a thesis.
- A Thiel podcast line, then a roll call of logos on the beat (Palantir, Anduril, Lockheed, Northrop), then
  jets. Idea: the new defense order, named.
- A boxer grinning and throwing punches at the camera, then the fight, timed so the knockout lands on the
  drop. Idea: one iconic moment, built up to and delivered.

## What the playbook learned from successful edits of this kind
{playbook}

## The user's feedback (outranks everything else)
{feedback}

## Raw material
### Soundbites (id | seconds | text) — the spoken lines available, with the speaker on camera
{soundbites}

### Footage sources (what exists; individual shots are chosen later)
{sources}

### Music
{music}

## Your job
Write {n} genuinely different premises for this edit, ranked best first. Each one is a bet on a different
idea, not a variation of cut rate. Ground every premise in the material above: name the soundbite ids it
uses and the footage sources the payoff needs. Prefer ideas a viewer can say in one sentence and would send
to a friend, such as a provocation answered, a twist, an irony, a reveal or a callback. Avoid the generic
"quote, then military montage" unless the quote itself is the idea. Be honest in `risk`.
{extra}
Return JSON matching the schema."""


def concept_prompt(*, topic: str, style_brief: str, playbook: str, feedback: str, soundbites: list, sources: dict,
                   music: list, n: int, extra: str = "") -> str:
    sb = "\n".join(f"- `{s.id}` | {s.duration:.1f}s | \"{s.text}\"" + (f" ({s.notes})" if s.notes else "")
                   for s in soundbites) or "(none)"
    src = "\n".join(f"- {k}: {v}" for k, v in sources.items()) or "(no descriptions)"
    from ..musiccatalog import describe, pairing_guide

    mus = "\n".join(f"- `{m.id}`: {m.tempo:.0f} BPM, {m.duration:.0f} s, {m.treatment}"
                    + (f"\n  {d}" if (d := describe(m.id)) else "") for m in music) or "(none)"
    if music:
        mus += "\n\n" + pairing_guide()
    return PROMPT.format(topic=topic, style_brief=style_brief or "(none)", playbook=_short(playbook, 6000),
                         feedback=feedback or "(none yet)", soundbites=sb, sources=_short(src, 12000), music=mus,
                         n=n, extra=extra)


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "\n(...)"


def make_concepts(client: GeminiClient | None, inp, n: int = 6) -> list[Concept]:
    """`inp`: design.DesignInputs. Returns ranked concepts, or [] when no model is available or it fails."""
    if client is None or not client.available:
        return []
    prompt = concept_prompt(topic=inp.topic, style_brief=inp.style_brief, playbook=inp.playbook,
                            feedback=inp.feedback, soundbites=inp.soundbites, sources=inp.sources, music=inp.music,
                            n=n, extra=inp.extra)
    try:
        res = client.generate(role="director", prompt=prompt, schema=ConceptSet, temperature=0.9)
    except GeminiUnavailable as exc:
        log.warning("concepts failed (%s); designs fall back to structural bets", exc)
        return []
    return res.concepts


def concept_bet(c: Concept) -> str:
    """The instruction one design call gets: execute this premise."""
    return ("THIS DESIGN'S CONCEPT (execute this idea; every moment, shot, text and sound serves it):\n"
            f"- name: {c.name}\n- premise: {c.premise}\n- setup: {c.setup}\n- turn: {c.turn}\n"
            f"- payoff: {c.payoff}\n- ending: {c.ending}\n- music: {c.music}\n- weakness to avoid: {c.risk}")

"""Creative direction: topic -> style choice, on-screen title, mood notes.

The director makes *creative* choices only. It never produces timestamps or cut points; those come from
deterministic audio/visual analysis in the planner.

`HeuristicDirector` works offline with no API key. `GeminiDirector` uses the Gemini API through the shared
client (ai/gemini.py: cache, call budget, retries) when GEMINI_API_KEY is set, and falls back to the
heuristic on any error.
"""

from __future__ import annotations

import logging
from typing import Protocol

from pydantic import BaseModel, Field

from ..config import get_settings
from ..styles import list_styles, load_style
from .gemini import GeminiClient, GeminiUnavailable, make_client

log = logging.getLogger(__name__)


class CreativeBrief(BaseModel):
    style: str = Field(description="One of the available style preset names")
    title: str | None = Field(default=None, description="Short on-screen title (<= 3 words), or null")
    mood: str = Field(default="", description="One-line mood description")
    rationale: str = Field(default="", description="Why this style fits the topic")


class Director(Protocol):
    name: str

    def brief(self, topic: str | None, styles: list[str]) -> CreativeBrief: ...


class HeuristicDirector:
    name = "heuristic"

    def brief(self, topic: str | None, styles: list[str]) -> CreativeBrief:
        default = "corporate_dystopia" if "corporate_dystopia" in styles else styles[0]
        if not topic:
            return CreativeBrief(style=default, title=None, mood="", rationale="no topic given; default style")
        words = topic.lower()
        best, best_hits = default, 0
        for name in styles:
            hits = sum(1 for k in load_style(name).keywords if k in words)
            if hits > best_hits:
                best, best_hits = name, hits
        title = " ".join(topic.split()[:3])
        return CreativeBrief(
            style=best,
            title=title,
            mood=load_style(best).description.split(":")[0],
            rationale=f"keyword match ({best_hits} hits)" if best_hits else "no keyword match; default style",
        )


class GeminiDirector:
    name = "gemini"

    def __init__(self, client: GeminiClient):
        self.client = client

    def brief(self, topic: str | None, styles: list[str]) -> CreativeBrief:
        catalog = "\n".join(f"- {s}: {load_style(s).description}" for s in styles)
        prompt = (
            "You are the creative director for a short-form vertical video edit (TikTok, 15-20 s, "
            "beat-synchronized montage).\n"
            f"Topic: {topic or '(none)'}\n"
            f"Available style presets:\n{catalog}\n"
            "Pick the single best preset, a punchy on-screen title of at most 3 words (or null), and a "
            "one-line mood. Do not output any timestamps."
        )
        try:
            brief = self.client.generate("director", prompt, CreativeBrief, temperature=0.4)
            if brief.style not in styles:
                raise GeminiUnavailable(f"model chose unknown style {brief.style!r}")
            return brief
        except GeminiUnavailable as exc:  # network, quota, budget, schema... never block an edit on the LLM
            log.warning("Gemini director failed (%s); using heuristic director", exc)
            return HeuristicDirector().brief(topic, styles)


def get_director(mode: str = "auto", client: GeminiClient | None = None) -> Director:
    """mode: 'auto' (Gemini if a key is configured), 'gemini' (require key), 'none'/'heuristic'."""
    if mode in ("none", "heuristic"):
        return HeuristicDirector()
    client = client or make_client()
    if client.available:
        return GeminiDirector(client)
    if mode == "gemini":
        raise RuntimeError("--director gemini requires GEMINI_API_KEY (see .env.example)")
    return HeuristicDirector()


def list_gemini_models() -> list[str]:
    """Models visible to the configured key that support generateContent (used to verify GEMINI_MODEL)."""
    s = get_settings()
    if not s.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    from google import genai

    client = genai.Client(api_key=s.gemini_api_key)
    out = []
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if not actions or "generateContent" in actions:
            out.append(m.name.removeprefix("models/"))
    return sorted(out)


__all__ = ["CreativeBrief", "Director", "GeminiDirector", "HeuristicDirector", "get_director", "list_gemini_models", "list_styles"]

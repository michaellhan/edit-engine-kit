"""Caption emphasis: the word or two of each spoken line a viewer must catch, chosen by meaning.

Top edits caption a quote plainly and lift the words that carry it: the name, the number, or the punch phrase
("we are the BEST", "$10 BILLION"). Never a highlight that just follows the speaker word by word.

The framework (user rule 2026-11-29, from alexander-gaugamela-charge: "'conquer death' can both be emphasized
instead of just death ... find a framework to generalize what to emphasize"): lift the PUNCH PHRASE, every word
that carries the line's claim, usually one to three words:
- a number or a name, when the line turns on it ("$10 BILLION", "what PALANTIR does");
- otherwise the line's last strong word AND the strong word that governs it right before it (a loaded verb and
  its object, an adjective and its noun: "you will CONQUER DEATH", "CONQUER your FEAR", "the WORLD CHAMPION"),
  skipping at most one function word between them; a lone last word only when the word before it is filler
  ("we are the BEST");
- both sides of a contrast when the line sets one up ("not FEAR but GLORY", "LIVE or DIE").
The director model picks the words for the lines a design actually uses (one cached call per set of lines);
every pick must be a word of its line. Without a key, or for a line the model skips, the deterministic
fallback below applies the same rules.
"""

from __future__ import annotations

import logging
import re

from pydantic import BaseModel, Field

from .gemini import GeminiClient

log = logging.getLogger(__name__)

MAX_WORDS = 3


class LineEmphasis(BaseModel):
    id: str
    words: list[str] = Field(description="1-3 words copied exactly from the line: its punch phrase")


class EmphasisBatch(BaseModel):
    lines: list[LineEmphasis]


PROMPT = """Captions for spoken lines in a TikTok edit about {topic}. The caption shows each line plainly and
makes its PUNCH PHRASE stand out (bigger, bolder, coloured): every word a viewer must catch to get the point,
usually 1-3 words. Pick by meaning: the name or the number when the line turns on it; otherwise the last strong
word together with the strong word that governs it right before it, a loaded verb and its object or an adjective
and its noun ("you will conquer death" -> conquer, death, never just death; "the world champion" -> world,
champion); both sides of a contrast ("not fear but glory" -> fear, glory); a single word only when the word
before it is filler ("we are the best" -> best; "judge us by our enemies" -> enemies). Never a pronoun, article,
filler or auxiliary verb. Copy each word exactly as written in its line. Use exactly the ids given.

Lines (id | text):
{lines}"""

NUMBER_WORDS = {"hundred", "thousand", "million", "billion", "trillion", "percent", "half", "double", "triple",
                "zero", "one", "two", "three", "four", "five", "ten", "twenty", "fifty", "first", "last", "never"}
STOP = {"the", "a", "an", "and", "or", "but", "so", "to", "of", "in", "on", "at", "for", "with", "by", "from",
        "is", "are", "was", "were", "be", "been", "being", "am", "do", "does", "did", "have", "has", "had", "will",
        "would", "can", "could", "should", "may", "might", "must", "shall", "i", "you", "he", "she", "it", "we",
        "they", "me", "him", "her", "us", "them", "my", "your", "his", "its", "our", "their", "this", "that",
        "these", "those", "there", "here", "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
        "not", "no", "yes", "just", "very", "really", "like", "um", "uh", "yeah", "okay", "ok", "actually",
        "basically", "literally", "kind", "sort", "thing", "things", "going", "gonna", "get", "got", "know",
        "think", "mean", "say", "said", "if", "then", "than", "also", "too", "all", "some", "any", "more", "most",
        "much", "many", "about", "into", "out", "up", "down", "over", "because", "as", "let", "lets", "let's",
        "im", "i'm", "it's", "that's", "don't", "dont", "we're", "you're", "they're"}


CONTRASTS = [("life", "death"), ("live", "die"), ("win", "lose"), ("fear", "glory"), ("fear", "courage"),
             ("love", "hate"), ("rise", "fall"), ("heaven", "hell"), ("war", "peace"), ("rich", "poor"),
             ("first", "last"), ("always", "never"), ("begin", "end"), ("light", "dark"), ("weak", "strong"),
             ("hero", "villain"), ("king", "slave"), ("best", "worst"), ("god", "man")]
CONTRAST_WORDS = {w for pair in CONTRASTS for w in pair}
# words that may sit between a punch word and the word governing it
LINKERS = {"the", "a", "an", "my", "your", "his", "her", "its", "our", "their", "this", "that", "these", "those",
           "of", "in", "on", "at", "for", "with", "by", "from", "to", "into"}


def _strong(n: str) -> bool:
    """A word that can carry a claim: not a function word, and long enough to mean something (short loaded
    words like 'war' or 'die' count through CONTRAST_WORDS)."""
    return bool(n) and n not in STOP and (len(n) >= 4 or n in CONTRAST_WORDS)


def norm(w: str) -> str:
    return "".join(ch for ch in w.lower() if ch.isalnum() or ch in "$%")


def heuristic(text: str, stars: list[str] = ()) -> list[str]:
    """The punch phrase by the module's rules: numbers, then names (a star's name, or a capitalised word that
    doesn't open the sentence); else both sides of a contrast; else the last strong word with the strong word
    that governs it ("you will conquer death" -> conquer, death)."""
    words = text.split()
    star_parts = {norm(p) for s in stars for p in s.split() if len(p) > 2}
    picks: list[str] = []
    for i, w in enumerate(words):
        n = norm(w)
        if not n:
            continue
        clean = w.strip(".,!?;:\"'()")
        is_num = bool(re.search(r"\d", n)) or n in NUMBER_WORDS - {"one", "first", "last", "never"}
        prev = words[i - 1] if i else ""
        is_name = n in star_parts or (clean[:1].isupper() and i > 0 and not prev.endswith((".", "!", "?"))
                                      and n not in STOP and n != "i")
        if (is_num or is_name) and clean not in picks:
            picks.append(clean)
    if picks:
        return picks[:2]
    clean = [w.strip(".,!?;:\"'()") for w in words]
    lows = [norm(w) for w in words]
    present = set(lows)
    for a, b in CONTRASTS:  # both sides of a contrast the line sets up
        if a in present and b in present:
            i, j = lows.index(a), lows.index(b)
            return [clean[min(i, j)], clean[max(i, j)]]
    strong = [i for i, n in enumerate(lows) if _strong(n)]
    if not strong:
        return []
    last = strong[-1]
    out = [clean[last]]
    # the word that governs it: directly before, or with one determiner/preposition between ("conquer your
    # fear", "failure in sports"); never across a clause break ("fear! And") or a wh-word ("understand how small")
    for k in (last - 1, last - 2):
        if k < 0:
            break
        if k == last - 2 and lows[last - 1] not in LINKERS:
            break
        if k not in strong:
            continue
        if words[k].rstrip("\"')")[-1:] not in ".,!?;:":
            out.insert(0, clean[k])
        break
    return out


def _valid(words: list[str], text: str) -> list[str]:
    have = {norm(w) for w in text.split()}
    out = [w for w in words if norm(w) and norm(w) in have and norm(w) not in STOP]
    return out[:MAX_WORDS]


def key_words(client: GeminiClient | None, lines: dict[str, str], topic: str,
              stars: list[str] = ()) -> dict[str, list[str]]:
    """{line id: emphasised words} for every line (the model's picks where valid, else the fallback)."""
    out = {i: heuristic(t, list(stars)) for i, t in lines.items() if t.strip()}
    if not out or client is None or not client.available:
        return out
    ids = sorted(out)
    listing = "\n".join(f"{i} | {lines[i]}" for i in ids)
    try:
        resp = client.generate(role="director", prompt=PROMPT.format(topic=topic or "the subject", lines=listing),
                               schema=EmphasisBatch, temperature=0.1)
    except Exception as exc:  # noqa: BLE001 - the LLM never blocks a render
        log.warning("caption emphasis: %s; using the fallback", exc)
        return out
    for le in resp.lines:
        if le.id in out:
            got = _valid(le.words, lines[le.id])
            if got:
                out[le.id] = got
    return out

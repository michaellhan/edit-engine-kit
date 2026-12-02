"""Who the edit is about: the named people of the topic / brief, found in Gemini's per-segment subjects.

Person-led edits (a player, a CEO, a chess champion) fail when hero and drop beats show someone else or crop the
star out (critic, NBA: "the drop lands on a dead wide shot of Warriors players with Wemby cut off the edge").
Gemini already names the people it sees in each segment (`tags.subjects`, e.g. "Victor Wembanyama"); this module
picks the star names and answers "is the star in this shot?" without any new model calls.
"""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from .scenes import Segment

NAME = re.compile(r"^[A-Z][\w'’.-]+(?: [A-Z][\w'’.-]+)+")  # "Victor Wembanyama", "Rome Odunze"
PERSON_WORDS = ("player", "defender", "teammate", "team", "coach", "referee", "trainer", "reporter", "host",
                "athlete", "fighter", "speaker", "executive", "official", "guard", "quarterback", "receiver",
                "opponent", "rival", "presenter", "anchor", "ceo", "founder")
# a featured person who could stand in for the star; "workers", "a man on a crosswalk", "people" are b-roll
STOP = {"the", "and", "with", "from", "after", "before", "season", "return", "revenge", "november", "december",
        "thanksgiving", "walk", "off", "game", "games", "night", "tonight", "edit"}
DOMINANT = 0.25  # a named person in this share of described segments is the star even if the topic omits them


SINGLE = re.compile(r"^[A-Z][a-zà-ÿ'’-]{2,}$")  # a one-word name ("Asta"), only when the topic says it


def _names(seg: Segment) -> list[str]:
    subj = [str(s).strip() for s in (seg.tags or {}).get("subjects") or []]
    return [m.group(0) for s in subj if (m := NAME.match(s))] + [s for s in subj if SINGLE.match(s)]


def _hits(name: str, words: set[str]) -> bool:
    toks = [t.lower().strip("'’.") for t in name.split()]
    return any(t in words for t in toks if len(t) >= 3)


def star_names(text: str, segments: list[Segment]) -> list[str]:
    """Names of the people the topic / brief names, or the one person who dominates the library. A possessive
    ("Asta's Devil Union", "Wembanyama's revenge") names the star outright and beats incidental matches with
    title words ("Black Clover" -> "Black Bulls"). Ordered by how often Gemini saw them."""
    counts: Counter[str] = Counter(n for s in segments for n in _names(s))
    raw = re.findall(r"[a-zà-ÿ]+(?:['’]s)?", text.lower())
    owners = {w[:-2] for w in raw if w.endswith(("'s", "’s")) and len(w) >= 5}
    words = {w.rstrip("s").rstrip("'’") if w.endswith(("'s", "’s")) else w for w in raw}
    words = {w for w in words if len(w) >= 3 and w not in STOP}
    ranked = [n for n, _ in counts.most_common() if " " in n or n.lower() in words]  # one-word names: only if named
    for tier in (owners, words):
        named = [n for n in ranked if tier and _hits(n, tier)]
        if named:
            return named
    described = sum(bool((s.tags or {}).get("description")) for s in segments) or 1
    top = [(n, k) for n, k in counts.most_common() if " " in n][:1]  # full names only ("Crowd" is not a person)
    return [top[0][0]] if top and top[0][1] / described >= DOMINANT else []


def person_names(stars: list[str], segments: list[Segment], min_count: int = 2) -> list[str]:
    """The stars, then every full name Gemini gave in at least `min_count` segments (the other people an edit
    may label: "PETER THIEL" in a Karp edit)."""
    counts: Counter[str] = Counter(n for s in segments for n in _names(s) if " " in n)
    return list(dict.fromkeys([*stars, *(n for n, k in counts.most_common() if k >= min_count)]))


def _tokens(stars: list[str]) -> set[str]:
    return {t.lower().strip("'’.") for n in stars for t in n.split() if len(t) >= 4}


def event_key(source: str) -> str:
    """Curated sources are named <kind>_<event>_<what> ("game_tg_odunze-toe-tap", "jensen_gtc2026_robots"):
    the first two fields name the game / event, so a swap can stay inside it."""
    parts = Path(source).stem.split("_")
    return "_".join(parts[:2]) if len(parts) >= 3 else Path(source).stem


def star_present(seg: Segment, stars: list[str]) -> bool:
    """Gemini names (or describes) one of the stars in this segment, or the curated file is named after them
    ("game_tg_odunze-toe-tap-gw-td": Gemini sees "a receiver", the file says who)."""
    if not stars:
        return False
    t = seg.tags or {}
    text = " ".join([*(str(x) for x in t.get("subjects") or []), t.get("description", ""),
                     re.sub(r"[_-]", " ", Path(seg.source).stem)]).lower()
    toks = _tokens(stars)
    return any(re.search(rf"\b{re.escape(w)}\b", text) for w in toks)


def has_people(seg: Segment) -> bool:
    """Someone who could be mistaken for the subject is featured (a named person, players, a coach, a speaker):
    unlike arena, crowd, city or workers-on-site b-roll, such a shot in a hero slot should be the star."""
    t = seg.tags or {}
    subj = [str(x) for x in t.get("subjects") or []]
    if any(NAME.match(s) for s in subj):
        return True
    words = " ".join(subj).lower()
    return any(re.search(rf"\b{w}s?\b", words) for w in PERSON_WORDS)


_CORE = re.compile(r"^([^\w]*)([\w'’-]+?)((?:['’]s)?[^\w]*)$")


def fix_star_words(words: list[str], stars: list[str]) -> list[str]:
    """Whisper mishears star names ("Jensen Wong", "Wembenyama"); captions must spell them right. A capitalised
    word after a star's first name becomes their surname, and a capitalised word spelt almost like a star's
    surname (same initial and length +-1, ratio >= 0.8) becomes it. Punctuation and a possessive are kept."""
    full = [n.split() for n in stars if len(n.split()) >= 2]
    surnames = {n.split()[-1] for n in stars if len(n.split()[-1]) >= 6}
    out = list(words)
    for i, w in enumerate(out):
        m = _CORE.match(w)
        if not m or not m.group(2)[:1].isupper():
            continue
        pre, core, post = m.groups()
        prev = _CORE.match(out[i - 1]) if i else None
        fix = next((n[-1] for n in full if prev and prev.group(2).lower() == n[0].lower() and not prev.group(3)
                    and core.lower() != n[-1].lower() and core.lower() not in (t.lower() for t in n)), None)
        if fix is None and core not in surnames:  # same initial, same length +-1: "Wembenyama", not "Williamson"
            fix = next((t for t in surnames if t[0] == core[0] and abs(len(t) - len(core)) <= 1
                        and SequenceMatcher(None, core.lower(), t.lower()).ratio() >= 0.8), None)
        if fix:
            out[i] = f"{pre}{fix}{post}"
    return out

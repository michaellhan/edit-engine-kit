"""How an edit opens: when its first spoken line and its first words on screen start.

From TikTok's own watch time (work/autopost/watch_time.jsonl: 18 @laserboat posts, read 2026-12-24): edits whose line
starts within the first second kept 43% of viewers at 3 s against 30% for the others, and were watched 6.4 s against
3.7 s on average; words on screen within the first second went with 7.4 s against 5.0 s. A small sample (p about 0.03),
so it warns and nudges the posting order, and never blocks a render. Length (under 20 s), a dark first shot and a steady
first shot made no difference in the same posts.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .edl import EditPlan

ROOT = Path(__file__).resolve().parents[2]
FAST_S = 1.0  # the line / the words have to start within this
LINE_FIRST, LINE_LATE = "line first", "line late"


def _starts(fps: float, dialogue: list[dict], texts: list[dict]) -> tuple[float | None, float | None]:
    line = min((d["at_frame"] / fps for d in dialogue), default=None)
    words = min((t["from_frame"] / fps for t in texts), default=None)
    return line, words


def starts(plan: dict) -> tuple[float | None, float | None]:
    """(seconds until the first spoken line, until the first words on screen) of a plan.json; None = it has none."""
    return _starts(plan["fps"], (plan.get("audio", {}).get("mix") or {}).get("dialogue") or [], plan.get("texts") or [])


def kind(line: float | None) -> str:
    return LINE_FIRST if line is not None and line <= FAST_S else LINE_LATE


@lru_cache(maxsize=1)
def _plans() -> dict[str, Path]:
    """{job name without its time stamp and kind: its latest plan.json}; job folders are <day>-<time>-<kind>-<edit id>."""
    out: dict[str, Path] = {}
    for d in sorted((ROOT / "work" / "jobs").glob("*-*-*-*")):
        out[d.name.split("-", 3)[3]] = d / "plan.json"
    return out


def of_edit(eid: str) -> str | None:
    """"line first" / "line late" for a finished edit, from the latest plan of that name; None when there is none here."""
    p = _plans().get(eid)
    try:
        return kind(starts(json.loads(p.read_text()))[0]) if p else None
    except (OSError, ValueError, KeyError):
        return None


def note(plan: EditPlan) -> str | None:
    """What to change when nobody speaks and nothing is written in the first second; None when the edit opens well."""
    d = plan.model_dump(include={"fps": True, "audio": {"mix"}, "texts": True})
    line, words = starts(d)
    if line is not None and line > FAST_S:
        return (f"hook: the first line starts at {line:.1f} s; most viewers are gone by 3 s. Start the edit on the line "
                "with its caption up, or move the shots before it after the drop")
    if words is None or words > FAST_S:
        when = "never come" if words is None else f"come at {words:.1f} s"
        return f"hook: the first words on screen {when}; put the line's caption (or the stakes) up in the first second"
    return None


def warn(plan: EditPlan) -> None:
    """Adds the note to the plan and prints it, before the render."""
    n = note(plan)
    if n:
        plan.meta.notes.append(n)
        print(f"HOOK: {n[len('hook: '):]}", flush=True)

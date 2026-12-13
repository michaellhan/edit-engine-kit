"""Holds new edits to 10 a day while michael-han.com/edits/new has 20 or more unrated (the user, 2026-12-07: about
100 new edits a night was far more than they could review; "cap new edits at ~10/day until New is under 20").

`check(cmd, argv)` runs in remotejob.maybe_run_remote after ratedguard, before anything uploads or renders. A job
that would put a new edit on the New page (create, story, mog, treatment, remake, make, avant; not --plan-only) stops
with exit 66 when the page has NEW_FULL or more unrated edits and DAILY or more of its edits were made today.
Not counted: rerenders (rerender / finalize, EDIT_ENGINE_QUEUE_ID, EDIT_ENGINE_ASK) and EDIT_ENGINE_NEWCAP=off.
Spend the slot on the rerender queue instead, or wait for the user's ratings.
"""

from __future__ import annotations

import os
import sys

NEW_COMMANDS = frozenset({"create", "story", "mog", "treatment", "remake", "make", "avant", "meme"})
NEW_FULL = int(os.environ.get("EDIT_ENGINE_NEWCAP_FULL", "20"))
DAILY = int(os.environ.get("EDIT_ENGINE_NEWCAP_DAILY", "10"))
EXIT = 66


def blocked(cmd: str | None, argv: list[str], unrated: int, made_today: int) -> str | None:
    """Why this job may not run now, or None."""
    if cmd not in NEW_COMMANDS or "--plan-only" in argv or "--no-render" in argv:
        return None
    if os.environ.get("EDIT_ENGINE_NEWCAP", "").strip().lower() in ("off", "0", "no"):
        return None
    if os.environ.get("EDIT_ENGINE_QUEUE_ID", "").strip() or os.environ.get("EDIT_ENGINE_ASK", "").strip():
        return None
    if os.environ.get("EDIT_ENGINE_ON_MINI") == "1":
        return None
    if unrated >= NEW_FULL and made_today >= DAILY:
        return (f"the New page has {unrated} unrated edits (cap applies at {NEW_FULL}) and {made_today} were made "
                f"today (limit {DAILY}/day)")
    return None


def check(cmd: str | None, argv: list[str]) -> None:
    try:
        from .sitebacklog import visible_unrated

        why = blocked(cmd, argv, *visible_unrated())
    except Exception as exc:  # noqa: BLE001 - a broken check must not stop every job
        print(f"[newcap] WARNING: couldn't check the daily new-edit cap ({exc!r}); going on", file=sys.stderr)
        return
    if why:
        print(f"[newcap] not starting a new edit: {why}. Work the rerender queue or wait for ratings "
              f"(a rerender the user asked for: EDIT_ENGINE_ASK=...; override: EDIT_ENGINE_NEWCAP=off).",
              file=sys.stderr)
        raise SystemExit(EXIT)

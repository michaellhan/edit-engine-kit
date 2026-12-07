"""The New page's backlog: unrated edits taken off michael-han.com/edits/new so the user has a realistic number to
review (the user, 2026-12-07: "350 edits in queue i dont have time to look over all of them").

Nothing is deleted: a backlog edit keeps its render in output/ and its New-page id; `sitegallery new` just leaves it
off the page (and drops its web copy). `restore ID` puts one back on the next refresh.

    python -m edit_engine.sitebacklog cut [--before 2026-12-02] [--per-cat 3] [--dry-run]
    python -m edit_engine.sitebacklog list | restore ID... | count

`cut` sends every unrated New edit made before --before to the backlog (made under the old song rules, which the
user marked "wrong song" on most of), then keeps --per-cat edits per category of the rest and sends the others too.
Within a category the kept ones are the most likely to please: the song-fit pick first (site_song_picks), then a
taste score from the user's own verdicts on earlier edits whose names share words with this one (love 1, ok 0.5,
no 0; "switch-up", "slowed", "mono"...), then the newest. The AI reviewer's score is not used: it did not predict
the user's verdicts (2026-12-07: edits it scored 6+ got the most "no"s).

newcap.py reads `visible_unrated()` to hold new edits to 10 a day while the New page has 20 or more unrated.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

from . import sitegallery as sg

BACKLOG = sg.RATINGS.with_name("site_backlog.json")
STOP = {"the", "a", "of", "to", "and", "in", "on", "vs", "is", "it", "for", "with", "you", "i", "my", "me"}


def load(path: Path | None = None) -> dict[str, dict]:
    try:
        return json.loads((path or BACKLOG).read_text())
    except (OSError, ValueError):
        return {}


def ids(path: Path | None = None) -> set[str]:
    return set(load(path))


def _save(data: dict[str, dict], path: Path | None = None) -> None:
    p = path or BACKLOG
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(p)


def _words(eid: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", eid.lower()) if len(w) > 2 and w not in STOP and not w.isdigit()}


def taste_scores(rated: dict[str, str], prior: float = 0.55, weight: float = 3.0) -> dict[str, float]:
    """Smoothed verdict value per name word, from the user's rated edits {id: love|ok|no}."""
    val = {"love": 1.0, "ok": 0.5, "no": 0.0}
    acc: dict[str, list[float]] = defaultdict(list)
    for eid, verdict in rated.items():
        if verdict in val:
            for w in _words(eid):
                acc[w].append(val[verdict])
    return {w: (sum(v) + prior * weight) / (len(v) + weight) for w, v in acc.items() if len(v) >= 2}


def taste(eid: str, scores: dict[str, float], prior: float = 0.55) -> float:
    vals = [scores[w] for w in _words(eid) if w in scores]
    return sum(vals) / len(vals) if vals else prior


def plan_cut(edits: list[dict], owner: dict[str, dict], before: str, per_cat: int) -> tuple[list[dict], list[tuple[dict, str]]]:
    """(kept, [(edit, why)]) for the unrated New edits in `edits` (new.json entries)."""
    unrated = [e for e in edits if not sg._reviewed(owner.get(e["id"]))]
    scores = taste_scores({k: v.get("r") for k, v in owner.items() if v.get("r")})
    out: list[tuple[dict, str]] = []
    rest: dict[str, list[dict]] = defaultdict(list)
    for e in unrated:
        if (e.get("made_at") or "")[:10] < before:
            out.append((e, f"made before {before} (old song rules)"))
        else:
            rest[e.get("cat") or "other"].append(e)
    kept: list[dict] = []
    for cat, group in rest.items():
        group.sort(key=lambda e: (bool(e.get("pick")), taste(e["id"], scores), e.get("made_at") or ""), reverse=True)
        kept += group[:per_cat]
        out += [(e, f"over {per_cat} per category ({cat})") for e in group[per_cat:]]
    return kept, out


def cut(before: str = "2026-12-02", per_cat: int = 3, dry_run: bool = False) -> None:
    manifest = json.loads((sg.GALLERY / "new.json").read_text())
    kept, out = plan_cut(manifest.get("edits", []), sg._owner(), before, per_cat)
    index = json.loads(sg.NEW_INDEX.read_text()) if sg.NEW_INDEX.exists() else {}
    for e in sorted(kept, key=lambda e: (e.get("cat") or "", e["id"])):
        print(f"  keep  {e.get('cat', ''):11} {e['id']}{'  (song pick)' if e.get('pick') else ''}")
    print(f"{len(kept)} kept on New, {len(out)} to the backlog")
    if dry_run:
        return
    data = load()
    now = time.strftime("%Y-%m-%d %H:%M")
    for e, why in out:
        data.setdefault(e["id"], {"src": index.get(e["id"], ""), "cat": e.get("cat", ""), "title": e.get("title", ""),
                                  "made_at": e.get("made_at", ""), "why": why, "at": now})
    _save(data)
    print(f"wrote {BACKLOG} ({len(data)} in the backlog); the New page drops them on its next refresh")


def restore(eids: list[str]) -> None:
    data = load()
    for eid in eids:
        print(("restored " if data.pop(eid, None) else "not in the backlog: ") + eid)
    _save(data)


def visible_unrated() -> tuple[int, int]:
    """(unrated edits the New page shows, edits on it made today) from the last new.json."""
    try:
        edits = json.loads((sg.GALLERY / "new.json").read_text()).get("edits", [])
    except (OSError, ValueError):
        return 0, 0
    owner, today = sg._owner(), time.strftime("%Y-%m-%d")
    unrated = sum(1 for e in edits if not sg._reviewed(owner.get(e["id"])))
    made_today = sum(1 for e in edits if (e.get("made_at") or "")[:10] == today)
    return unrated, made_today


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "count"
    if cmd == "cut":
        opt = {a.split("=")[0]: (a.split("=", 1)[1] if "=" in a else None) for a in argv[1:]}
        args = argv[1:]
        def val(name: str, default: str) -> str:
            if name in args and args.index(name) + 1 < len(args):
                return args[args.index(name) + 1]
            return opt.get(name) or default
        cut(val("--before", "2026-12-02"), int(val("--per-cat", "3")), "--dry-run" in args)
    elif cmd == "restore":
        restore(argv[1:])
    elif cmd == "list":
        for eid, v in sorted(load().items(), key=lambda kv: kv[1].get("made_at", ""), reverse=True):
            print(f"{v.get('made_at', '')[:10]}  {v.get('cat', ''):11} {eid}  ({v.get('why', '')})")
    elif cmd == "count":
        n, today = visible_unrated()
        print(f"backlog {len(load())}; New page {n} unrated, {today} made today")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

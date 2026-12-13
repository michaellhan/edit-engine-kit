"""Categories for michael-han.com/edits (the user, 2026-11-30: "allow searching of edits sorting by category").

Every edit on the page gets one category (`cat` in edits.json / new.json) so the page can filter, group and search by
it. The taxonomy and its keywords are data (site_categories.json): an edit's title (x3), blurb (x2), id (x1) and the AI
reviewer's summary (x1) are matched against each category's keywords as whole words, accents and punctuation
ignored, and the best score wins (ties go to the earlier category). `ids` pins an edit, or every edit whose id starts
with a key, to a category. No match = the fallback. Free and offline: no Gemini call.

siterank.rank() (the end of `sitegallery build`, `new` and `rank`) calls apply() before it writes the manifests, so the
page's categories follow every refresh.

    .venv/bin/python -m edit_engine.sitecats            # every edit on the site with its category, grouped
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name("site_categories.json")
WEIGHTS = (("title", 3), ("blurb", 2), ("id", 1), ("summary", 1))


def norm(text: str) -> str:
    """Lowercase, accents dropped, anything but letters and digits a space, padded: ' gotze s 113th minute '."""
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


@lru_cache(maxsize=1)
def taxonomy() -> dict:
    data = json.loads(DATA.read_text())
    cats = []
    for c in data["categories"]:
        words = [norm(k).strip() for k in c["keywords"]]
        cats.append({"id": c["id"], "label": c["label"],
                     "re": re.compile(r" (?:" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + r") ")})
    return {"cats": cats, "fallback": data.get("fallback", cats[-1]["id"]), "ids": data.get("ids", {}),
            "contains": data.get("id_contains", {})}


def labels() -> list[dict]:
    """[{id, label}] in page order (the chips)."""
    return [{"id": c["id"], "label": c["label"]} for c in taxonomy()["cats"]]


def _hits(rx: re.Pattern, text: str) -> int:
    # Overlapping whole-word matches: each keyword hit counts once per place it occurs.
    n, i = 0, 0
    while (m := rx.search(text, i)) is not None:
        n += 1
        i = m.end() - 1  # keep the trailing space so the next word can match
    return n


def category(entry: dict, summary: str = "") -> str:
    tx = taxonomy()
    eid = entry.get("id", "")
    for key, cat in tx["contains"].items():  # a format named in the id (meme.py: <topic>-<sound>-meme-<victim>)
        if key in eid:
            return cat
    for key in sorted(tx["ids"], key=len, reverse=True):
        if eid == key or eid.startswith(key + "-"):
            return tx["ids"][key]
    fields = {"title": entry.get("title", ""), "blurb": entry.get("blurb", ""), "id": eid.replace("-", " "),
              "summary": summary or (entry.get("ai") or {}).get("summary", "")}
    texts = {k: norm(v) for k, v in fields.items()}
    best, best_score = tx["fallback"], 0
    for c in tx["cats"]:
        s = sum(w * _hits(c["re"], texts[f]) for f, w in WEIGHTS)
        if s > best_score:
            best, best_score = c["id"], s
    return best


def apply(manifest: dict, summaries: dict[str, str] | None = None) -> dict:
    """Writes `cat` on every edit and the chip list (`categories`) on the manifest; returns it."""
    summaries = summaries or {}
    for e in manifest.get("edits", []):
        e["cat"] = category(e, summaries.get(e["id"], ""))
    manifest["categories"] = labels()
    return manifest


def main(argv: list[str]) -> None:
    from .sitegallery import GALLERY

    seen: dict[str, dict] = {}
    for name in ("edits.json", "new.json"):
        p = GALLERY / name
        if p.exists():
            for e in json.loads(p.read_text()).get("edits", []):
                seen.setdefault(e["id"], e)
    groups: dict[str, list[dict]] = {c["id"]: [] for c in labels()}
    for e in seen.values():
        groups.setdefault(category(e), []).append(e)
    for c in labels():
        items = groups.get(c["id"], [])
        print(f"\n{c['label']} ({len(items)})")
        for e in items:
            print(f"  {e['id'][:52]:52}  {e['title'][:60]}")


if __name__ == "__main__":
    main(sys.argv[1:])

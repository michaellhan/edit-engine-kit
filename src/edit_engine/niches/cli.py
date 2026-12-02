"""python -m edit_engine.niches <command>

  probe URL|@handle ... [--full]   fetch public TikTok metrics (JSON lines); the only source of numbers
  build                            research + curation -> data/niches.json (re-fetches every URL)
  craft [ID ...] [--no-gemini] [--force] [--download-only]   download samples, measure craft, Gemini watch
                                   (measuring: run under heavy; --download-only is network-only)
  list [CATEGORY]                  ranked table
  show ID                          one niche as JSON
  brief ID [K]                     K production variants (style + brief) for `edit-engine create`
  accounts                         proposed account clusters
  report [INTRO_FILE]              docs/NICHES_REPORT.md from niches.json
"""

from __future__ import annotations

import json
import logging
import sys


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    cmd, rest = argv[0], argv[1:]
    if cmd == "probe":
        from .probe import main as probe_main
        return probe_main(rest)
    if cmd == "build":
        from .build import build
        db = build()
        print(f"{len(db.niches)} niches, {len(db.method.get('dropped', []))} unfetchable URLs dropped")
        return 0
    if cmd == "craft":
        from .craft import run
        run([a for a in rest if not a.startswith("--")] or None, use_gemini="--no-gemini" not in rest,
            force="--force" in rest, download_only="--download-only" in rest)
        return 0
    from .db import get, load, select, variations
    db = load()
    if cmd == "list":
        cat = rest[0] if rest else None
        print(f"{'#':>3} {'cat':<4} {'overall':>7} {'viral':>5} {'rep':>4} {'comp':>4} {'foot':>4} {'auto':>4}  "
              f"{'status':<9} {'strength':<8} id")
        for n in select(db, category=cat):
            s = n.scores
            print(f"{n.rank_overall:>3} {n.category[:4]:<4} {s.overall:>7.2f} {s.viral_potential.value:>5.1f} "
                  f"{s.repeatability.value:>4.1f} {s.low_competition.value:>4.1f} {s.footage_availability.value:>4.1f} "
                  f"{s.automation_fit.value:>4.1f}  {n.status:<9} {n.evidence_strength:<8} {n.id}")
        return 0
    if cmd == "show":
        print(get(db, rest[0]).model_dump_json(indent=1, exclude_none=True))
        return 0
    if cmd == "brief":
        print(json.dumps(variations(get(db, rest[0]), int(rest[1]) if len(rest) > 1 else 3), indent=1,
                         ensure_ascii=False))
        return 0
    if cmd == "report":
        from pathlib import Path

        from .report import write
        print(write(db, intro=Path(rest[0]).read_text() if rest else ""))
        return 0
    if cmd == "accounts":
        for a in db.accounts:
            print(f"{a.id}: {a.name} [{a.category}] -> {', '.join(a.niches)}\n    {a.rationale}")
        return 0
    print(f"unknown command {cmd!r}\n{__doc__}", file=sys.stderr)
    return 2

"""Engine-facing access to the niche database: load, select, and turn a niche into production inputs.

    from edit_engine.niches.db import load, select, variations
    db = load()
    for n in select(db, category="sports", top=5, require_status="verified"):
        for v in variations(n, 3, seed=7):
            ...  # v["style"], v["brief"], v["concept"] -> `edit-engine create ... --style S --brief B`
"""

from __future__ import annotations

import random
from functools import lru_cache
from pathlib import Path

from .build import DATA_DIR
from .schema import Niche, NicheDB

STATUS_ORDER = {"hypothesis": 0, "partial": 1, "verified": 2}


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> NicheDB:
    return NicheDB.model_validate_json(Path(path).read_text())


def load(path: Path | None = None) -> NicheDB:
    p = Path(path or DATA_DIR / "niches.json")
    return _load(str(p), p.stat().st_mtime)


def get(db: NicheDB, niche_id: str) -> Niche:
    for n in db.niches:
        if n.id == niche_id:
            return n
    raise KeyError(niche_id)


def select(db: NicheDB, category: str | None = None, account: str | None = None, top: int | None = None,
           require_status: str = "hypothesis", require_permitted_footage: bool = False,
           min_overall: float = 0.0) -> list[Niche]:
    """Niches best-first (overall score), filtered."""
    out = [n for n in db.niches
           if (category is None or n.category == category)
           and (account is None or n.engine.account == account)
           and STATUS_ORDER[n.status] >= STATUS_ORDER[require_status]
           and n.scores.overall >= min_overall
           and (not require_permitted_footage or any(s.permission == "permitted" for s in n.footage_sources))]
    out.sort(key=lambda n: (-n.scores.overall, n.id))
    return out[:top] if top else out


def permitted_sources(n: Niche) -> list[dict]:
    return [s.model_dump() for s in n.footage_sources if s.permission == "permitted"]


def variations(n: Niche, k: int = 3, seed: int = 0) -> list[dict]:
    """k distinct production variants: different concept seeds crossed with the niche's styles.

    Deterministic for (niche, k, seed). Concepts are hypotheses from research; the measured craft and the
    verified sounds go into every brief so all variants stay inside what performs in the niche."""
    rng = random.Random(f"{n.id}:{seed}")
    styles = [n.engine.style, *n.engine.alt_styles]
    concepts = list(n.concept_seeds) or [n.summary]
    rng.shuffle(concepts)
    out = []
    for i in range(k):
        concept = concepts[i % len(concepts)]
        style = styles[i % len(styles)]
        out.append({
            "niche": n.id, "variant": i, "style": style, "concept": concept,
            "brief": f"{n.engine.brief}\nThis variant's concept: {concept}",
            "hashtags": n.engine.hashtags,
            "sound_hints": [s["title"] for s in n.sounds[:3]],
        })
    return out

"""Build `niches/data/niches.json` from researcher findings + curation, re-verifying every number.

Inputs (all in `niches/data/`):
- `research/*.json`  raw researcher output (`{"slice", "niches": [...]}`), kept for provenance. Their metric
                     fields are *ignored*: every video URL and account is fetched again through `probe`, and
                     only the probe's output reaches the database. A URL that cannot be fetched is dropped and
                     listed in `method.dropped`.
- `curation.json`    which niches are kept per category, merges, judged scores (competition, automation fit,
                     footage overrides) with rationale, engine style mapping, account clusters.
- `craft/<id>.json`  measured craft from downloaded samples (`niches.craft`), merged in when present.

Scores are 0-10 (higher = better for us). viral_potential and repeatability are computed from verified
numbers by the formulas below; competition and automation fit are judged by rubric; footage availability is
judged from the cited sources. Same inputs => same file (apart from generated_at).
"""

from __future__ import annotations

import json
import logging
import math
import statistics
from datetime import date
from pathlib import Path

from . import probe
from .schema import (
    Account,
    AccountCluster,
    AccountSummary,
    Claim,
    EngineHints,
    FootageSource,
    MeasuredCraft,
    Niche,
    NicheDB,
    NicheMetrics,
    Score,
    Scores,
    Sound,
    VideoEvidence,
)

log = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent / "data"
SMALL_MAX_FOLLOWERS = 100_000
OUTPERFORM_VPF = 5.0
RECENT_DAYS = 365  # a niche video with views >= 5x its author's followers
WEIGHTS = {"viral_potential": 0.30, "repeatability": 0.25, "automation_fit": 0.20,
           "footage_availability": 0.15, "low_competition": 0.10}
CATEGORY_STYLE = {"corporate_intellectual": "corporate_dystopia", "sports": "nba", "ironic": "cultural_mashup"}

METHOD = {
    "evidence_levels": {
        "verified": "fetched from TikTok public pages by edit_engine.niches.probe (fetched_at recorded)",
        "measured": "computed by reference.analyze_reference on a downloaded sample video",
        "model_observed": "Gemini watched the sample at 8 fps and described it; can be wrong",
        "observed": "read by a researcher on the cited page",
        "hypothesis": "inference, untested",
        "judged": "score assigned by rubric from the evidence; rationale given",
    },
    "small_account": f"<= {SMALL_MAX_FOLLOWERS:,} followers at fetch time",
    "outperforming_video": f"views >= {OUTPERFORM_VPF:g}x the author's followers at fetch time",
    "repeatable_small_account": ("small, has a verified video in the niche, >= 8 recent videos probed, and (median views per follower >= 2 or "
                                 ">= 30% of recent videos over 100K views); recent videos cover all the "
                                 "account's topics, not only this niche"),
    "scores": {
        "viral_potential": ("0.5 * lin(log10(median niche video views), 4.5..6.7) + 0.5 * lin(log10(median "
                            "views/follower of small-account niche videos), 0..2.3), over the videos posted in "
                            "the last 12 months when there are >= 2 (else all videos, x0.6); lin maps to 0..10"),
        "repeatability": ("10 * mean of the best two small accounts' (0.5*share_over_100k + 0.3*share_over_"
                          "followers + 0.2*lin01(log10(median views/follower), 0..1.5)) * recency(the account's "
                          "last post: 1.0 within 6 months, 0.8 within a year, else 0.5) * min(1, videos/8)), "
                          "x0.8 with only one small account"),
        "low_competition": "judged: 10 = few accounts working the niche; rationale per niche",
        "footage_availability": ("judged from cited sources: permitted sources and how much footage exists; "
                                 "rights-managed-only footage caps it at 5"),
        "automation_fit": ("judged: how much of a good edit the current engine can make unattended "
                           "(music-driven montage of abundant clips = high; needs exact quotes, game "
                           "states or narrative knowledge = lower)"),
        "overall": " + ".join(f"{w:g}*{k}" for k, w in WEIGHTS.items()),
    },
    "caveats": [
        "Follower counts are at fetch time, not at posting time: an account that grew from a hit shows a "
        "lower views/follower ratio for that hit than it had when posted.",
        "Discovery was via web search over tiktok.com plus profile snowballing (TikTok search needs a login), "
        "so niches with poor search-engine coverage are under-represented.",
        "Competition and automation-fit scores are judgments, not measurements.",
    ],
}


def lin(x: float | None, lo: float, hi: float) -> float:
    if x is None:
        return 0.0
    return round(max(0.0, min(1.0, (x - lo) / (hi - lo))) * 10, 2)


def _log10(x: float | None) -> float | None:
    return math.log10(x) if x and x > 0 else None


def account_strength(s: AccountSummary) -> float:
    """0..1 repeatability of one account's recent videos, discounted when the account has gone quiet."""
    if not s.n:
        return 0.0
    last = s.window[1] if s.window and len(s.window) > 1 else None
    return round((0.5 * (s.share_over_100k or 0) + 0.3 * (s.share_over_followers or 0)
                  + 0.2 * lin(_log10(s.median_views_per_follower), 0, 1.5) / 10)
                 * recency(last) * min(1.0, s.n / 8), 3)


def age_days(day: str | None, today: date | None = None) -> float | None:
    try:
        return ((today or date.today()) - date.fromisoformat(day)).days if day else None
    except ValueError:
        return None


def recency(day: str | None, today: date | None = None) -> float:
    """1.0 for activity in the last 6 months, 0.8 within a year, 0.5 older (or unknown)."""
    d = age_days(day, today)
    return 0.5 if d is None or d > 365 else 0.8 if d > 182 else 1.0


def is_repeatable(a: Account) -> bool:
    s = a.recent
    return bool(a.followers is not None and a.followers <= SMALL_MAX_FOLLOWERS and s.n >= 8 and (
        (s.median_views_per_follower or 0) >= 2 or (s.share_over_100k or 0) >= 0.3))


def niche_metrics(videos: list[VideoEvidence], accounts: list[Account], today: date | None = None) -> NicheMetrics:
    """Reach numbers use the last 12 months of videos when there are at least two (else all, flagged)."""
    recent = [v for v in videos if (age_days(v.posted, today) or 10_000) <= RECENT_DAYS]
    basis = recent if len(recent) >= 2 else videos
    small = [v for v in basis if v.author_followers is not None and v.author_followers <= SMALL_MAX_FOLLOWERS
             and v.views_per_follower is not None]
    views = [v.views for v in basis if v.views is not None]
    vpf = [v.views_per_follower for v in small]
    posted = {v.handle for v in videos}
    smalls = [a for a in accounts if a.followers is not None and a.followers <= SMALL_MAX_FOLLOWERS
              and a.handle in posted]
    return NicheMetrics(
        videos=len(videos), recent_videos=len(recent), small_account_videos=len(small),
        median_views=int(statistics.median(views)) if views else None,
        median_views_per_follower_small=round(statistics.median(vpf), 2) if vpf else None,
        max_views_per_follower_small=max(vpf) if vpf else None,
        small_accounts=len(smalls), repeatable_small_accounts=sum(is_repeatable(a) for a in smalls),
        established_accounts=sum(1 for a in accounts if a.followers and a.followers > SMALL_MAX_FOLLOWERS),
        newest_video=max((v.posted for v in videos if v.posted), default=None),
    )


def viral_score(m: NicheMetrics) -> Score:
    r = 1.0 if m.recent_videos >= 2 else 0.6
    v = round((0.5 * lin(_log10(m.median_views), 4.5, 6.7)
               + 0.5 * lin(_log10(m.median_views_per_follower_small), 0, 2.3)) * r, 1)
    basis = (f"the {m.recent_videos} videos from the last 12 months" if m.recent_videos >= 2 else
             f"all {m.videos} videos (fewer than 2 from the last 12 months: x0.6)")
    why = (f"over {basis}: median {m.median_views or 0:,} views; small-account videos median "
           f"{m.median_views_per_follower_small}x followers (n={m.small_account_videos})")
    return Score(value=v, basis="verified", rationale=why)


def repeat_score(accounts: list[Account], videos: list[VideoEvidence] | None = None) -> Score:
    """Only accounts with a verified video in the niche count (their recent videos cover all their topics)."""
    posted = {v.handle for v in videos} if videos is not None else {a.handle for a in accounts}
    smalls = sorted((a for a in accounts if a.followers is not None and a.followers <= SMALL_MAX_FOLLOWERS
                     and a.recent.n and a.handle in posted), key=lambda a: -account_strength(a.recent))
    if not smalls:
        return Score(value=0.0, basis="verified",
                     rationale="no small account with a verified niche video and probed recent videos")
    best = [account_strength(a.recent) for a in smalls[:2]]
    v = round(10 * statistics.mean(best) * (1.0 if len(smalls) >= 2 else 0.8), 1)
    top = ", ".join(f"@{a.handle} ({a.followers:,} followers, median {a.recent.median_views or 0:,} views, "
                    f"{int((a.recent.share_over_100k or 0) * 100)}% over 100K of {a.recent.n})" for a in smalls[:2])
    return Score(value=v, basis="verified", rationale=top)


def footage_score(sources: list[FootageSource], override: list | None) -> Score:
    if override:
        return Score(value=float(override[0]), basis="judged", rationale=override[1])
    p = sum(s.permission == "permitted" for s in sources)
    r = sum(s.permission == "restricted" for s in sources)
    v = 8.0 if p >= 2 else 6.0 if p == 1 else 4.0 if r else 1.0
    return Score(value=v, basis="judged",
                 rationale=f"{p} permitted / {r} rights-managed / {len(sources) - p - r} unclear sources cited")


def _video(url: str) -> VideoEvidence | None:
    d = probe.video(url)
    if not d.get("ok"):
        return None
    if not d.get("author_followers"):  # video pages sometimes report 0 followers: take the profile's count
        prof = probe.profile(d["handle"])
        if prof.get("ok") and prof.get("followers"):
            d = d | {"author_followers": prof["followers"],
                     "views_per_follower": round((d.get("views") or 0) / prof["followers"], 2)}
        else:
            d = d | {"author_followers": None, "views_per_follower": None}
    return VideoEvidence(**{k: d.get(k) for k in VideoEvidence.model_fields if k != "sound"},
                         sound=Sound(**(d.get("sound") or {})))


def _account(raw: dict, niche_vids: list[VideoEvidence]) -> Account | None:
    h = probe.handle_of(raw.get("handle", ""))
    if not h:
        return None
    rec = probe.recent(h)
    prof = rec.get("profile") or probe.profile(h)
    if not prof.get("ok"):
        return None
    summ = AccountSummary(**rec["summary"]) if rec.get("ok") else AccountSummary()
    acc = Account(handle=prof["handle"], url=prof["url"], niche_share=raw.get("niche_share", ""),
                  followers=prof.get("followers"), verified_badge=prof.get("verified", False), recent=summ,
                  fetched_at=rec.get("fetched_at") or prof.get("fetched_at"),
                  error=None if rec.get("ok") else rec.get("error"))
    small = acc.followers is not None and acc.followers <= SMALL_MAX_FOLLOWERS
    hit = any(v.handle == acc.handle and (v.views_per_follower or 0) >= OUTPERFORM_VPF for v in niche_vids)
    if raw.get("role") == "official":
        acc.role = "official"
    elif not small:
        acc.role = "established"
    elif is_repeatable(acc):
        acc.role = "small_outperformer"
    elif hit:
        acc.role = "one_hit"
    else:
        acc.role = "small"
    return acc


def _status(m: NicheMetrics, videos: list[VideoEvidence]) -> tuple[str, str]:
    hits = sum(1 for v in videos if v.author_followers is not None and v.author_followers <= SMALL_MAX_FOLLOWERS
               and (v.views_per_follower or 0) >= OUTPERFORM_VPF)
    if m.repeatable_small_accounts >= 2 and hits >= 3:
        strength = "strong"
    elif m.repeatable_small_accounts >= 1 or hits >= 2:
        strength = "moderate"
    else:
        strength = "weak"
    if not videos:
        status = "hypothesis"
    elif m.repeatable_small_accounts >= 1 and hits >= 2:
        status = "verified"
    else:
        status = "partial"
    return status, strength


def _claims(raw: list[dict]) -> list[Claim]:
    out = []
    for c in raw or []:
        ev = c.get("evidence", "hypothesis")
        if ev == "verified":  # researchers may only cite probe fields as verified; we keep them as observed
            ev = "observed"
        if ev not in ("observed", "hypothesis", "model_observed", "measured"):
            ev = "hypothesis"
        out.append(Claim(aspect=c.get("aspect", "other"), claim=c.get("claim", ""), evidence=ev,
                         source=c.get("source", "")))
    return out


def load_research() -> dict[str, dict]:
    found: dict[str, dict] = {}
    for f in sorted((DATA_DIR / "research").glob("*.json")):
        for n in json.loads(f.read_text()).get("niches", []):
            n["_slice"] = f.stem
            found[n["id"]] = n
    return found


def _merge(base: dict, other: dict) -> dict:
    out = dict(base)
    for k in ("subjects", "accounts", "videos", "craft", "footage_sources", "hashtags", "risks", "concept_seeds",
              "queries_used", "sounds"):
        out[k] = list(base.get(k) or []) + [x for x in (other.get(k) or []) if x not in (base.get(k) or [])]
    return out


def build_niche(raw: dict, cur: dict, dropped: list[str]) -> Niche:
    videos: list[VideoEvidence] = []
    seen: set[str] = set()
    for v in raw.get("videos", []):
        url = v.get("url") if isinstance(v, dict) else v
        if not url or url in seen:
            continue
        seen.add(url)
        ev = _video(url)
        if ev is None:
            dropped.append(f"{raw['id']}: video {url}")
        elif ev.url not in {x.url for x in videos}:
            videos.append(ev)
    videos.sort(key=lambda v: -(v.views_per_follower or 0))
    accounts: list[Account] = []
    for a in raw.get("accounts", []):
        acc = _account(a, videos)
        if acc is None:
            dropped.append(f"{raw['id']}: account {a.get('handle')}")
        elif acc.handle not in {x.handle for x in accounts}:
            accounts.append(acc)
    m = niche_metrics(videos, accounts)
    status, strength = _status(m, videos)
    sources = [FootageSource(**{k: s.get(k, "") for k in ("name", "url", "licence", "notes")},
                             permission=s.get("permission") if s.get("permission") in
                             ("permitted", "restricted", "unclear") else "unclear")
               for s in raw.get("footage_sources", [])]
    comp = cur.get("low_competition") or [5.0, "not judged"]
    auto = cur.get("automation_fit") or [5.0, "not judged"]
    sc = {"viral_potential": viral_score(m), "repeatability": repeat_score(accounts, videos),
          "low_competition": Score(value=float(comp[0]), basis="judged", rationale=comp[1]),
          "footage_availability": footage_score(sources, cur.get("footage_availability")),
          "automation_fit": Score(value=float(auto[0]), basis="judged", rationale=auto[1])}
    overall = round(sum(WEIGHTS[k] * sc[k].value for k in WEIGHTS), 2)
    # sounds actually seen on the verified videos (verified), most common first
    tally: dict[tuple, list[str]] = {}
    for v in videos:
        if v.sound.title:
            tally.setdefault((v.sound.title, v.sound.author, v.sound.original), []).append(v.url)
    sounds = [{"title": t, "author": a, "original": o, "seen_on": urls, "evidence": "verified"}
              for (t, a, o), urls in sorted(tally.items(), key=lambda kv: -len(kv[1]))]
    tags: dict[str, int] = {}
    for v in videos:
        for t in v.hashtags:
            tags[t] = tags.get(t, 0) + 1
    hashtags = [t for t, _ in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))][:15]
    craft_file = DATA_DIR / "craft" / f"{raw['id']}.json"
    measured, model_claims = None, []
    if craft_file.exists():
        cj = json.loads(craft_file.read_text())
        measured = MeasuredCraft(**cj["measured"]) if cj.get("measured") else None
        model_claims = [Claim(**c) for c in cj.get("model_observed", [])]
    category = cur.get("category") or raw["category"]
    hints = EngineHints(style=cur.get("style") or CATEGORY_STYLE[category], alt_styles=cur.get("alt_styles", []),
                        account=cur.get("account", ""), hashtags=hashtags[:8],
                        footage_queries=cur.get("footage_queries", []), brief="")
    niche = Niche(
        id=raw["id"], name=cur.get("name") or raw["name"], category=category, subjects=raw.get("subjects", []),
        summary=cur.get("summary") or raw.get("summary", ""), status=status, evidence_strength=strength,
        metrics=m, scores=Scores(**sc, overall=overall), accounts=accounts, videos=videos, sounds=sounds,
        craft=model_claims + _claims(raw.get("craft")), measured_craft=measured, footage_sources=sources,
        hashtags=hashtags, competition=raw.get("competition", ""), risks=raw.get("risks", []),
        concept_seeds=raw.get("concept_seeds", []), engine=hints, research_notes=raw.get("notes", ""),
        queries_used=raw.get("queries_used", []))
    niche.engine.brief = compose_brief(niche)
    return niche


def compose_brief(n: Niche) -> str:
    """A `create --brief` text from the niche's evidence (measured/verified facts first, then hypotheses)."""
    parts = [f"Niche: {n.name}. {n.summary}"]
    mc = n.measured_craft
    if mc and mc.n_videos:
        parts.append(
            f"Measured on {mc.n_videos} top small-account edits: ~{mc.duration_s:.0f} s long, a cut every "
            f"{mc.median_shot_s:.2f} s ({mc.cuts_per_second:.1f}/s), {int((mc.on_beat or 0) * 100)}% of cuts on the "
            f"beat, first cut at {mc.first_cut_s:.1f} s, flashes {mc.flash_rate:.2f}/s, "
            f"{'letterboxed, ' if (mc.letterbox or 0) > 0.05 else ''}text on screen {int((mc.text_share or 0) * 100)}%"
            f"{' (' + mc.text_band + ')' if mc.text_band else ''}.")
    if n.sounds:
        parts.append("Sounds on the verified top videos: " + "; ".join(
            f"{s['title']}" + (f" ({s['author']})" if s.get("author") else "") for s in n.sounds[:4]) + ".")
    seen = [c for c in n.craft if c.evidence in ("model_observed", "observed")][:6]
    if seen:
        parts.append("Observed craft: " + " ".join(f"[{c.aspect}] {c.claim}" for c in seen))
    if n.concept_seeds:
        parts.append("Concept ideas (untested): " + " | ".join(n.concept_seeds[:3]))
    return "\n".join(parts)


def rank(niches: list[Niche]) -> None:
    for i, n in enumerate(sorted(niches, key=lambda n: (-n.scores.overall, n.id)), 1):
        n.rank_overall = i
    for cat in {n.category for n in niches}:
        for i, n in enumerate(sorted((n for n in niches if n.category == cat),
                                     key=lambda n: (-n.scores.overall, n.id)), 1):
            n.rank_in_category = i


def build(out: Path | None = None) -> NicheDB:
    research = load_research()
    curation = json.loads((DATA_DIR / "curation.json").read_text())
    dropped: list[str] = []
    niches = []
    for nid, cur in curation["niches"].items():
        raw = research.get(cur.get("from", nid))
        if raw is None:
            raise KeyError(f"curation names {nid!r} but no research entry {cur.get('from', nid)!r}")
        raw = dict(raw, id=nid)
        for other in cur.get("merge", []):
            raw = _merge(raw, research[other])
        niches.append(build_niche(raw, cur, dropped))
        log.debug("built %s", nid)
    rank(niches)
    niches.sort(key=lambda n: (n.category, n.rank_in_category))
    db = NicheDB(generated_at=probe.now_iso(), method=METHOD | {"dropped": dropped},
                 accounts=[AccountCluster(**a) for a in curation.get("accounts", [])], niches=niches)
    path = out or DATA_DIR / "niches.json"
    path.write_text(db.model_dump_json(indent=1, exclude_none=True) + "\n")
    return db

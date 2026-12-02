"""Render docs/NICHES_REPORT.md from niches.json: every number in the report comes from the database."""

from __future__ import annotations

from pathlib import Path

from ..config import REPO_ROOT
from .schema import Niche, NicheDB

CAT_TITLE = {"corporate_intellectual": "Corporate / intellectual / futuristic", "sports": "Sports",
             "ironic": "Unexpected / ironic"}


def _k(n: int | float | None) -> str:
    if n is None:
        return "?"
    n = float(n)
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}K" if n >= 1e3 else f"{n:.0f}"


def _row(n: Niche) -> str:
    s = n.scores
    return (f"| {n.rank_in_category} | [{n.name}](#{n.id}) | **{s.overall:.1f}** | {s.viral_potential.value:.1f} | "
            f"{s.repeatability.value:.1f} | {s.low_competition.value:.0f} | {s.footage_availability.value:.0f} | "
            f"{s.automation_fit.value:.0f} | {n.status} | {n.metrics.repeatable_small_accounts} | "
            f"{_k(n.metrics.median_views)} | {n.metrics.median_views_per_follower_small or '-'}x |")


def _niche(n: Niche) -> list[str]:
    s, m = n.scores, n.metrics
    out = [f'<a id="{n.id}"></a>', f"### {n.rank_in_category}. {n.name}", "",
           f"`{n.id}` · status **{n.status}** · evidence {n.evidence_strength} · overall {s.overall:.2f} "
           f"(#{n.rank_overall} of all) · style `{n.engine.style}`"
           + (f" (alt {', '.join(f'`{x}`' for x in n.engine.alt_styles)})" if n.engine.alt_styles else "")
           + (f" · account `{n.engine.account}`" if n.engine.account else ""), "", n.summary, ""]
    out.append(f"**Verified evidence** ({m.videos} videos, {m.small_account_videos} from small accounts; newest "
               f"{m.newest_video}):")
    for v in n.videos[:4]:
        out.append(f"- [@{v.handle}]({v.url}): {_k(v.views)} views on {_k(v.author_followers)} followers "
                   f"(**{v.views_per_follower}x**), {_k(v.likes)} likes, {_k(v.shares)} shares, posted {v.posted}, "
                   f"{v.duration_s} s, sound \"{v.sound.title}\"")
    acc = [a for a in n.accounts if a.recent.n]
    if acc:
        out.append("")
        out.append("**Accounts** (latest videos, all topics):")
        for a in acc[:4]:
            r = a.recent
            out.append(f"- [@{a.handle}]({a.url}) {a.role}: {_k(a.followers)} followers, median "
                       f"{_k(r.median_views)} views over {r.n} videos ({r.median_views_per_follower}x), "
                       f"{int((r.share_over_100k or 0) * 100)}% over 100K, {r.posts_per_week}/week, "
                       f"{r.window[0] if r.window else '?'} to {r.window[1] if r.window else '?'}")
    mc = n.measured_craft
    if mc and mc.n_videos:
        out += ["", f"**Measured craft** ({mc.n_videos} samples): {mc.duration_s:.0f} s, "
                f"{mc.cuts_per_second:.2f} cuts/s (median shot {mc.median_shot_s:.2f} s), first cut "
                f"{mc.first_cut_s:.2f} s, "
                + (f"{mc.tempo_bpm:.0f} BPM, {int((mc.on_beat or 0) * 100)}% of cuts on a beat, " if mc.tempo_bpm else "")
                + f"flashes {mc.flash_rate:.2f}/s, shakes {mc.shake_rate:.2f}/s, slow-mo {int((mc.slowmo_share or 0) * 100)}%, "
                f"luma {mc.luma:.2f}, saturation {mc.saturation:.2f}, tint {mc.tint}, "
                f"letterbox {mc.letterbox:.2f}, on-screen text {int((mc.text_share or 0) * 100)}%"
                + (f" ({mc.text_band})" if mc.text_band else "")]
    watched = [c for c in n.craft if c.evidence == "model_observed"]
    if watched:
        out += ["", "**Watched by Gemini** (model_observed):"]
        out += [f"- *{c.aspect}*: {c.claim}" for c in watched if c.aspect in ("hook", "structure", "transitions",
                                                                           "text", "grade", "audio")]
    if n.sounds:
        out += ["", "**Sounds on the top videos** (verified): " + "; ".join(
            f"\"{x['title']}\"" + (f" ({x['author']})" if x.get("author") else "") for x in n.sounds[:5])]
    obs = [c for c in n.craft if c.evidence in ("observed", "hypothesis")][:5]
    if obs:
        out += ["", "**Researcher notes**:"] + [f"- *{c.aspect}* ({c.evidence}): {c.claim}" for c in obs]
    if n.footage_sources:
        out += ["", "**Footage**: " + "; ".join(
            (f"[{f.name}]({f.url})" if f.url else f.name) + f" = **{f.permission}**" for f in n.footage_sources)]
    out += ["", f"**Scores**: viral {s.viral_potential.value} ({s.viral_potential.rationale}); repeatability "
            f"{s.repeatability.value} ({s.repeatability.rationale}); competition {s.low_competition.value} "
            f"({s.low_competition.rationale}); footage {s.footage_availability.value} "
            f"({s.footage_availability.rationale}); automation {s.automation_fit.value} ({s.automation_fit.rationale})"]
    if n.risks:
        out += ["", "**Risks**: " + " · ".join(n.risks)]
    if n.concept_seeds:
        out += ["", "**Concept seeds** (hypothesis):"] + [f"- {c}" for c in n.concept_seeds[:4]]
    return out + [""]


def render(db: NicheDB, intro: str = "") -> str:
    out = ["# Niche research report", "",
           f"Generated from `src/edit_engine/niches/data/niches.json` ({db.generated_at}). Every number below "
           "was fetched from TikTok's public pages by `niches.probe` (or measured from downloaded samples) and "
           "is re-fetched on every build; nothing is typed in. Scores and craft notes say what kind of evidence "
           "they rest on (see [NICHES.md](NICHES.md)).", ""]
    ns = db.niches
    status = {k: sum(n.status == k for n in ns) for k in ("verified", "partial", "hypothesis")}
    handles = {v.handle for n in ns for v in n.videos}
    out += [f"**In the database**: {len(ns)} niches ({status['verified']} verified, {status['partial']} partial, "
            f"{status['hypothesis']} hypothesis); {sum(len(n.videos) for n in ns)} fetched videos from "
            f"{len(handles)} creators; {sum(n.metrics.repeatable_small_accounts for n in ns)} repeatable "
            f"small-account entries; {sum(bool(n.measured_craft and n.measured_craft.n_videos) for n in ns)} niches "
            f"with measured craft; {sum(any(f.permission == 'permitted' for f in n.footage_sources) for n in ns)} "
            "niches with at least one footage source whose licence permits reuse.", ""]
    if intro:
        out += [intro, ""]
    out += ["Columns: overall = weighted score; viral = verified reach and views per follower of small accounts; "
            "rep = repeatability of the best small accounts; comp = low competition (judged, 10 = open); foot = "
            "footage availability/permission (judged); auto = automation fit (judged); rep. acc = repeatable small "
            "accounts; median = median niche video views; vpf = median views per follower of small-account niche "
            "videos.", ""]
    for cat, title in CAT_TITLE.items():
        ns = sorted((n for n in db.niches if n.category == cat), key=lambda n: n.rank_in_category)
        out += [f"## {title}", "", "| # | niche | overall | viral | rep | comp | foot | auto | status | rep. acc | "
                "median | vpf |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        out += [_row(n) for n in ns] + [""]
    out += ["## Proposed accounts (hypothesis)", ""]
    for a in db.accounts:
        out.append(f"- **{a.name}** (`{a.id}`): {', '.join(a.niches)}. {a.rationale}")
    out += ["", "## Caveats", ""] + [f"- {c}" for c in db.method.get("caveats", [])]
    if db.method.get("dropped"):
        out += ["", f"{len(db.method['dropped'])} researcher URLs could not be fetched at build time and were dropped."]
    out += ["", "## Niches in detail", ""]
    for cat, title in CAT_TITLE.items():
        out += [f"## {title} (detail)", ""]
        for n in sorted((n for n in db.niches if n.category == cat), key=lambda n: n.rank_in_category):
            out += _niche(n)
    return "\n".join(out) + "\n"


def write(db: NicheDB, path: Path | None = None, intro: str = "") -> Path:
    p = path or REPO_ROOT / "docs" / "NICHES_REPORT.md"
    p.write_text(render(db, intro))
    return p

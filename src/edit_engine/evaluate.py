"""`edit-engine eval`: run the whole pipeline on the real CC corpus (assets/real, see SOURCES.md) and collect
what a reviewer needs to judge the results: verify status, timing, QC and Gemini usage, plan statistics, a
round-trip measurement of the rendered video (cuts found vs planned, flashes, letterbox), and a contact
sheet per edit (one frame from the middle of every clip). Judging quality stays a human (or critic) job;
this makes it fast and repeatable. Results go to work/eval/<stamp>/ (report.md + report.json).
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import get_settings
from .media import ffmpeg

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Scenario:
    name: str
    footage: list[str]  # file names under assets/real/footage
    music: str  # file name under assets/real/music
    topic: str
    style: str | None = None
    what: str = ""  # what this scenario stresses


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("china_cinematic",
             ["shanghai_bund_light_show.webm", "shanghai_lujiazui_timelapse.webm", "shanghai_night_skyline.webm",
              "hongkong_stanley_drone.webm", "beijing_park_games.webm", "zhangjiajie_tianmen_parkour_news.webm"],
             "macleod_ishikari_lore.mp3", "China rising: neon megacities and ancient mountains",
             what="slow 82 BPM folk track; AV1/VFR, letterboxed drone source, logo + captions in the news package"),
    Scenario("tech_dystopia",
             ["nasa_orion_mission_control_broll.webm", "falcon9_starlink_launch.webm",
              "nasa_gpm_data_processing_servers.mp4"],
             "macleod_edm_detection_mode.mp3", "Palantir: the all-seeing machine", style="corporate_dystopia",
             what="few sources, pre-cut b-roll reel, 6-minute EDM track with long breakdowns"),
    Scenario("dance_mashup",
             ["yokohama_lion_dance_vertical.ogv", "tbilisoba_georgian_street_dance.webm",
              "jumpstyle_shuffle_dance.webm", "singhtoo_masked_lion_dance.webm", "budots_dance_video.ogv",
              "polish_girl_street_dance.webm", "nyc_chinatown_lunar_new_year_parade.webm"],
             "macleod_club_diver.mp3", "Street dances of the world", style="cultural_mashup",
             what="vertical phone source, handheld, Theora/VP8 originals, news captions, 140 BPM club track"),
    Scenario("rubato_folk",
             ["tbilisoba_georgian_street_dance.webm", "singhtoo_masked_lion_dance.webm",
              "polish_girl_street_dance.webm"],
             "brahms_hungarian_dance_1_usaf_strings.ogg", "Folk dance", style="cultural_mashup",
             what="non-steady tempo (rubato strings): beat tracking and cut timing under tempo changes"),
)


@dataclass
class EvalRow:
    scenario: str
    ok: bool = False
    error: str = ""
    outputs: list[str] = field(default_factory=list)
    stats: list[dict] = field(default_factory=list)


def contact_sheet(video: Path, plan, out: Path, cols: int = 6) -> Path | None:
    """One frame from the middle of each clip of a rendered edit, tiled."""
    frames = [(c.from_frame + c.duration_frames // 2) / plan.fps for c in plan.clips]
    if not frames:
        return None
    sel = "+".join(f"eq(n\\,{int(round(t * plan.fps))})" for t in frames)
    rows = -(-len(frames) // cols)
    try:
        ffmpeg(["-i", str(video), "-vf", f"select='{sel}',scale=180:320,tile={cols}x{rows}:padding=4",
                "-frames:v", "1", "-fps_mode", "vfr", str(out)])
    except Exception as exc:
        log.warning("contact sheet failed for %s: %s", video, exc)
        return None
    return out


def _stats(res, render_check: bool) -> dict:
    from .reference import analyze_reference

    plan = res.plan
    secs = plan.duration_frames / plan.fps
    planned = [c.from_frame / plan.fps for c in plan.clips[1:]]
    beats = set(plan.beat_frames)
    row = {
        "variant": res.name,
        "job": str(res.job_dir),
        "style": plan.meta.style,
        "window": [round(plan.meta.window_start, 2), round(plan.meta.window_end, 2)],
        "tempo": plan.meta.tempo,
        "clips": len(plan.clips),
        "cuts_per_second": round(len(planned) / secs, 3),
        "cuts_on_beat_frames": round(sum(1 for c in plan.clips[1:] if c.from_frame in beats) / max(1, len(planned)), 3),
        "impacts": {k: sum(1 for i in plan.impacts if i.kind == k) for k in ("flash", "shake", "punch")},
        "slowmo_clips": sum(1 for c in plan.clips if c.speed < 1),
        "sources_used": len({c.source.path for c in plan.clips}),
        "director": plan.meta.director,
        "notes": plan.meta.notes,
        "timings": res.timings,
    }
    if res.report is not None:
        row["verify_ok"] = res.report.ok
        row["problems"] = res.report.problems
    if render_check and res.output:
        m = analyze_reference(Path(res.output))
        hit = sum(1 for t in planned if any(abs(f - t) <= 1.5 / plan.fps for f in m.cuts))
        row["render_check"] = {"planned_cuts_found": f"{hit}/{len(planned)}", "extra_cuts": len(m.cuts) - hit,
                               "flashes_found": len(m.flash_times), "letterbox": round(m.letterbox, 3)}
    return row


def run_eval(names: list[str] | None = None, *, director: str = "auto", variants: int = 1, critique: int = 0,
             plan_only: bool = False, render_check: bool = True) -> Path:
    from .pipeline import make_edit

    s = get_settings()
    root = s.assets_dir / "real"
    out_dir = s.work_dir / "eval" / time.strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    chosen = [sc for sc in SCENARIOS if not names or sc.name in names]
    rows: list[EvalRow] = []
    for sc in chosen:
        row = EvalRow(sc.name)
        rows.append(row)
        missing = [f for f in sc.footage if not (root / "footage" / f).exists()]
        if missing or not (root / "music" / sc.music).exists():
            row.error = f"missing media: {missing or sc.music} (see assets/real/SOURCES.md)"
            continue
        try:
            res = make_edit([root / "footage" / f for f in sc.footage], root / "music" / sc.music, style=sc.style,
                            topic=sc.topic, director=director, variants=variants, critique_revisions=critique,
                            plan_only=plan_only, out=out_dir / f"{sc.name}.mp4")
        except Exception as exc:  # one broken scenario must not hide the others
            log.exception("scenario %s failed", sc.name)
            row.error = f"{type(exc).__name__}: {str(exc)[:400]}"
            continue
        for r in res.variants or [res]:
            st = _stats(r, render_check and not plan_only)
            if r.output:
                row.outputs.append(str(r.output))
                sheet = contact_sheet(Path(r.output), r.plan, out_dir / f"{Path(r.output).stem}-contact.jpg")
                st["contact_sheet"] = str(sheet) if sheet else None
            row.stats.append(st)
        row.ok = all(st.get("verify_ok", True) for st in row.stats)
    (out_dir / "report.json").write_text(json.dumps([r.__dict__ for r in rows], indent=1, default=str))
    _write_report(out_dir, chosen, rows)
    return out_dir


def _write_report(out_dir: Path, scenarios: list[Scenario], rows: list[EvalRow]) -> None:
    by = {sc.name: sc for sc in scenarios}
    lines = ["# edit-engine eval", "", f"{time.strftime('%Y-%m-%d %H:%M')}; corpus: assets/real (SOURCES.md).", "",
             "| scenario | variant | verify | style | clips | cuts/s | on beat | flash/shake/punch | slow-mo | sources | "
             "render check |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r.error:
            first = r.error.strip().splitlines()[0][:160].replace("|", "/") if r.error.strip() else "error"
            lines.append(f"| {r.scenario} | - | ERROR | {first} | | | | | | | |")
            continue
        for st in r.stats:
            imp = st["impacts"]
            rc = st.get("render_check") or {}
            check = f"{rc.get('planned_cuts_found', '-')} cuts, +{rc.get('extra_cuts', 0)}" if rc else "-"
            lines.append(
                f"| {r.scenario} | {st['variant']} | {'OK' if st.get('verify_ok') else '-' if 'verify_ok' not in st else 'FAIL'}"
                f" | {st['style']} | {st['clips']} | {st['cuts_per_second']:.2f} | {st['cuts_on_beat_frames']:.0%} | "
                f"{imp['flash']}/{imp['shake']}/{imp['punch']} | {st['slowmo_clips']} | {st['sources_used']} | {check} |")
    lines.append("")
    for r in rows:
        sc = by[r.scenario]
        lines += [f"## {r.scenario}", "", f"Topic: {sc.topic}. Stresses: {sc.what}.", ""]
        if r.error:
            lines += ["```", r.error.strip(), "```", ""]
        for st in r.stats:
            lines.append(f"**{st['variant']}** ({st['director']}, window {st['window'][0]}-{st['window'][1]} s, "
                         f"tempo {st['tempo']:.1f})")
            if st.get("contact_sheet"):
                lines.append(f"\n![{r.scenario} {st['variant']}]({Path(st['contact_sheet']).name})\n")
            lines += [f"- {n}" for n in st["notes"]] + [""]
    (out_dir / "report.md").write_text("\n".join(lines))

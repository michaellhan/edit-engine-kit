"""End-to-end orchestration: inputs -> analysis -> plan -> FFmpeg prep -> Remotion render -> verify."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import qc
from .ai.critic import apply_revisions, critique, history_text, remap_picks
from .ai.director import get_director
from .ai.footage import apply_tags, tag_segments
from .ai.gemini import GeminiClient, GeminiUnavailable, make_client
from .ai.storyboard import make_storyboard
from .audio import AudioAnalysis, Window, analyze_audio, select_window
from .config import get_settings
from .edl import EditPlan
from .ingest import ingest_all
from .media import MediaError, collect_videos, ffmpeg
from .planner import Storyboard, plan_edit, plan_slots
from .prep import prep_all
from .render import render_plan
from .scenes import Segment, detect_shots, segment_shots
from .styles import Style, list_styles, load_style
from .variants import INTERPRETATIONS, apply_interpretation, distinctness
from .verify import VerifyReport, verify_video
from .visual import annotate_segments

log = logging.getLogger(__name__)
CACHE_VERSION = 3
AUDIO_CACHE_VERSION = 4  # bump when only the music analysis changes (2: 3:2 tempo correction; 3: steady unless the steady grid fails, half-time above 145; 4: half_time flag)


@dataclass
class EditResult:
    output: Path | None
    job_dir: Path
    plan: EditPlan
    report: VerifyReport | None
    timings: dict[str, float]
    name: str = "signature"
    variants: list[EditResult] = field(default_factory=list)  # all variants (including this one) when > 1


def _cache_key(path: Path, extra: str = "") -> str:
    st = path.stat()
    raw = f"{CACHE_VERSION}|{path.resolve()}|{st.st_size}|{st.st_mtime_ns}|{extra}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def analyze_footage(videos: list[Path], cache_dir: Path) -> list[Segment]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    segments: list[Segment] = []
    for v in videos:
        cf = cache_dir / f"seg-{v.stem}-{_cache_key(v)}.json"
        if cf.exists():
            segments.extend(Segment(**d) for d in json.loads(cf.read_text()))
            continue
        segs = annotate_segments(segment_shots(detect_shots(v)))
        cf.write_text(json.dumps([s.to_dict() for s in segs]))
        segments.extend(segs)
    qc.mark_duplicates(segments)  # across sources (per-file analysis only saw its own file)
    return segments


def qc_summary(segments: list[Segment], used: list[Segment]) -> dict:
    flags: dict[str, int] = {}
    for s in segments:
        for f in s.flags:
            flags[f] = flags.get(f, 0) + 1
    used_ids = {s.id for s in used}
    return {
        "segments": len(segments),
        "usable": len(used),
        "flag_counts": dict(sorted(flags.items())),
        "excluded": {s.id: s.flags for s in segments if s.id not in used_ids},
    }


def analyze_music(audio: Path, cache_dir: Path) -> AudioAnalysis:
    cache_dir.mkdir(parents=True, exist_ok=True)
    cf = cache_dir / f"audio-{audio.stem}-{_cache_key(audio, f'audio{AUDIO_CACHE_VERSION}')}.json"
    if cf.exists():
        return AudioAnalysis(**json.loads(cf.read_text()))
    src = audio
    if audio.suffix.lower() not in {".wav", ".flac", ".ogg", ".mp3"}:  # libsndfile can't read m4a/aac/opus/webm
        import subprocess

        src = cf.with_suffix(".wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(audio), "-vn", "-ac", "1", "-ar", "44100", str(src)],
                       check=True)
    a = analyze_audio(src)
    a.path = str(audio)
    if src != audio:
        src.unlink(missing_ok=True)
    cf.write_text(json.dumps(a.to_dict()))
    return a


def _storyboard_dict(story: Storyboard) -> dict:
    return {"concept": story.concept, "title": story.title, "director": story.director, "notes": story.notes,
            "picks": [{"slot": i, "segment": p.segment_id, "role": p.role, "speed": p.speed, "punch": p.punch,
                       "flash": p.flash} for i, p in enumerate(story.picks)]}


@dataclass
class _Ctx:
    """Everything shared by all variants and versions of one job."""

    music: AudioAnalysis
    usable: list[Segment]
    client: GeminiClient | None
    topic: str | None
    title: str | None
    brief_title: str | None
    director_name: str
    rationale: str
    seed: int


def _plan(ctx: _Ctx, st: Style, window: Window, story: Storyboard) -> EditPlan:
    plan = plan_edit(
        ctx.music, window, ctx.usable, st, topic=ctx.topic, title=ctx.title or story.title or ctx.brief_title,
        seed=ctx.seed, director=f"{ctx.director_name}+{story.director}", storyboard=story,
    )
    if ctx.rationale:
        plan.meta.notes.append(f"director[{ctx.director_name}]: {ctx.rationale}")
    return plan


def _render(plan: EditPlan, job_dir: Path, out: Path, concurrency: int | None, timings: dict, lap) -> VerifyReport:
    prep_all(plan, job_dir / "public")
    lap("ffmpeg_prep")
    render_plan(plan, job_dir, out, concurrency=concurrency)
    lap("remotion_render")
    report = verify_video(out, width=plan.width, height=plan.height, fps=plan.fps,
                          expected_duration=plan.duration_frames / plan.fps)
    lap("verify")
    (job_dir / "verify.json").write_text(json.dumps(report.to_dict(), indent=1))
    return report


def refine(
    ctx: _Ctx, st: Style, window: Window, story: Storyboard, plan: EditPlan, vdir: Path, revisions: int,
    concurrency: int | None = None,
) -> tuple[EditPlan, Style, Storyboard, list[dict]]:
    """Critique loop: preview (540x960) -> Gemini critic -> typed revisions -> deterministic re-plan, at most
    `revisions` times. Every version is kept in vdir/versions/vN (storyboard, plan, critique, preview), with
    a side-by-side compare.mp4 and index.md. Returns the best-scored version (ties keep the earlier one)."""
    root = vdir / "versions"
    cache = root / "proxy-cache"
    slots = plan_slots(ctx.music, window, st)
    history: list[dict] = []
    cur = (plan, st, story, slots)
    for r in range(revisions + 1):
        plan, st, story, slots = cur
        d = root / f"v{r}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "plan.json").write_text(plan.model_dump_json(by_alias=True, indent=1))
        (d / "storyboard.json").write_text(json.dumps(_storyboard_dict(story), indent=1))
        entry = {"version": r, "plan": plan, "style": st, "story": story, "score": None, "critique": None,
                 "applied": []}
        history.append(entry)
        try:  # a failed preview ends the loop; the final render still runs on the best version so far
            prep_all(plan, d / "public", scale=0.5, cache_dir=cache)
            preview = render_plan(plan, d, d / "preview.mp4", concurrency=concurrency, scale=0.5)
        except MediaError as exc:
            log.warning("preview render failed (%s); stopping the critique loop", str(exc)[:200])
            entry["error"] = f"preview render failed: {str(exc)[:200]}"
            break
        finally:
            shutil.rmtree(d / "public", ignore_errors=True)
            (d / "render_raw.mp4").unlink(missing_ok=True)
        try:
            rounds = [(h["version"], h["score"], h["applied"]) for h in history[:-1] if h["score"] is not None]
            c = critique(ctx.client, preview.read_bytes(), plan, ctx.usable, st, ctx.topic, history_text(rounds))
        except GeminiUnavailable as exc:
            log.warning("critic unavailable (%s); stopping the critique loop", exc)
            entry["error"] = str(exc)[:300]
            break
        (d / "critique.json").write_text(c.model_dump_json(indent=1))
        entry["score"], entry["critique"] = c.scores.overall, c
        if r == revisions or not c.revisions:
            break
        story2, st2, notes = apply_revisions(c, story, st, ctx.usable, len(slots))
        slots2 = plan_slots(ctx.music, window, st2)
        if [(x.start, x.end) for x in slots2] != [(x.start, x.end) for x in slots]:
            story2 = remap_picks(story2, slots, slots2, ctx.usable)
        plan2 = _plan(ctx, st2, window, story2)
        # Tell the next round (and the index) which of the critic's picks the planner refused, so it does
        # not ask for the same rejected replacement again.
        asked = {rv.segment_id for rv in c.revisions if rv.kind.strip().lower() == "replace" and rv.segment_id}
        notes = [*notes, *(n.removeprefix("planner: ") for n in plan2.meta.notes
                           if n.startswith("planner: ") and "rejected" in n and any(f" {a} " in n for a in asked))]
        history[-1]["applied"] = notes
        if _same_edit(plan, plan2):
            history[-1]["applied"] = [*notes, "no effective change: loop stopped"]
            break
        plan2.meta.notes += [f"critic v{r} -> v{r + 1}: {n}" for n in notes]
        cur = (plan2, st2, story2, slots2)
    scored = [h for h in history if h["score"] is not None]
    best = max(scored, key=lambda h: (h["score"], -h["version"])) if scored else history[0]
    _write_versions_index(root, history, best["version"])
    return best["plan"], best["style"], best["story"], [
        {"version": h["version"], "score": h["score"], "applied": h["applied"],
         "verdict": h["critique"].verdict if h["critique"] else h.get("error", "")} for h in history]


def _same_edit(a: EditPlan, b: EditPlan) -> bool:
    strip = {"meta": {"notes"}}
    return a.model_dump(exclude=strip) == b.model_dump(exclude=strip)


def _write_versions_index(root: Path, history: list[dict], best: int) -> None:
    previews = [p for h in history if (p := root / f"v{h['version']}" / "preview.mp4").exists()]
    if len(previews) > 1:
        try:  # side by side, v0 on the left; shorter ones hold their last frame
            ffmpeg([*[a for p in previews for a in ("-i", str(p))], "-filter_complex",
                    "".join(f"[{i}:v]tpad=stop_mode=clone:stop_duration=1[p{i}];" for i in range(len(previews)))
                    + "".join(f"[p{i}]" for i in range(len(previews))) + f"hstack=inputs={len(previews)}[v]",
                    "-map", "[v]", "-map", "0:a?", "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                    "-c:a", "aac", str(root / "compare.mp4")])
        except Exception as exc:  # the comparison is a convenience; never fail the job over it
            log.warning("compare.mp4 failed: %s", exc)
    lines = ["# Versions", "", "Left to right in compare.mp4: " + ", ".join(p.parent.name for p in previews), "",
             "| version | critic overall | hook | pacing | coherence | visual | style | revisions applied after it |",
             "|---|---|---|---|---|---|---|---|"]
    for h in history:
        c = h["critique"]
        sc = c.scores if c else None
        cells = [str(getattr(sc, k)) if sc else "-" for k in ("overall", "hook", "pacing", "coherence",
                                                               "visual_quality", "style_match")]
        mark = " (chosen)" if h["version"] == best else ""
        lines.append(f"| v{h['version']}{mark} | " + " | ".join(cells) + " | " + ("; ".join(h["applied"]) or "-") + " |")
    lines.append("")
    for h in history:
        c = h["critique"]
        if c:
            lines += [f"## v{h['version']}", "", c.verdict, "", *[f"- {i}" for i in c.issues], ""]
        elif h.get("error"):
            lines += [f"## v{h['version']}", "", f"no critique: {h['error']}", ""]
    (root / "index.md").write_text("\n".join(lines))


def make_edit(
    videos: list[Path],
    audio: Path,
    *,
    style: str | None = None,
    topic: str | None = None,
    title: str | None = None,
    duration: float = 18.0,
    min_duration: float = 15.0,
    max_duration: float = 20.0,
    start: float | None = None,
    out: Path | None = None,
    seed: int = 0,
    director: str = "auto",
    plan_only: bool = False,
    concurrency: int | None = None,
    variants: int = 1,
    critique_revisions: int = 0,
) -> EditResult:
    """Full pipeline. `variants` (1-3) makes distinct creative interpretations (variants.py), each in its own
    job subdirectory and output file; `critique_revisions` > 0 runs the Gemini critique loop on each before
    the final render (needs a key; skipped with a note otherwise)."""
    s = get_settings()
    timings: dict[str, float] = {}
    t0 = time.perf_counter()

    def lap(name: str, into: dict[str, float] | None = None) -> None:
        """Time since the last lap, added to `into` (a variant's own timings) or the shared stages."""
        nonlocal t0
        now = time.perf_counter()
        d = timings if into is None else into
        d[name] = round(d.get(name, 0.0) + now - t0, 2)
        t0 = now

    cache = s.work_dir / "cache"
    sources = ingest_all(collect_videos([Path(v) for v in videos]), cache)
    videos = [Path(src.path) for src in sources]
    lap("ingest")
    music = analyze_music(Path(audio), cache)
    lap("audio_analysis")
    segments = analyze_footage(videos, cache)
    usable = qc.usable_segments(segments)
    lap("footage_analysis")

    client = make_client() if director != "none" else None
    if director == "gemini" and not (client and client.available):
        raise RuntimeError("--director gemini requires GEMINI_API_KEY (see .env.example)")
    tags = tag_segments(usable, client)
    apply_tags(usable, tags)
    lap("footage_tagging")

    d = get_director(director, client)
    brief = d.brief(topic, list_styles())
    style_name = style or brief.style
    base = load_style(style_name)
    ctx = _Ctx(music, usable, client, topic, title, brief.title, d.name, brief.rationale, seed)
    interps = list(INTERPRETATIONS[: max(1, min(variants, len(INTERPRETATIONS)))])

    built: list[dict] = []
    for interp in interps:
        st = apply_interpretation(base, interp)
        hook = interp.hook if len(interps) > 1 else "impact"
        instructions = st.instructions if len(interps) > 1 else base.instructions
        avoid = [b["window"] for b in built]
        tries = [0.5, 0.2] if built and start is None else [0.5]
        for k, overlap in enumerate(tries):
            window = select_window(music, target=duration, min_len=min_duration, max_len=max_duration,
                                   forced_start=start, avoid=avoid, max_overlap=overlap)
            slots = plan_slots(music, window, st)
            story = make_storyboard(client, slots, usable, st, music, window, topic, instructions=instructions,
                                    hook=hook)
            plan = _plan(ctx, st, window, story)
            dist = {b["name"]: distinctness(plan, b["plan"]) for b in built}
            if all(x["distinct"] for x in dist.values()) or k == len(tries) - 1:
                break
        if len(interps) > 1:
            plan.meta.notes.append(f"interpretation {interp.name}: {interp.summary}")
            for other, x in dist.items():
                if not x["distinct"]:
                    plan.meta.notes.append(f"variant {interp.name} is close to {other}: {x}")
        built.append({"name": interp.name, "style": st, "window": window, "story": story, "plan": plan,
                      "distinctness": dist})
    lap("planning")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    job_dir = s.work_dir / "jobs" / f"{stamp}-{style_name}-s{seed}"
    job_dir.mkdir(parents=True, exist_ok=True)
    results: list[EditResult] = []
    for b in built:
        vdir = job_dir if len(built) == 1 else job_dir / "variants" / b["name"]
        vdir.mkdir(parents=True, exist_ok=True)
        vt = dict(timings)  # shared stages (analysis, planning of all variants) + this variant's own work
        if critique_revisions > 0:
            if client is not None and client.available:
                b["plan"], b["style"], b["story"], b["versions"] = refine(
                    ctx, b["style"], b["window"], b["story"], b["plan"], vdir, critique_revisions, concurrency)
                lap("critique", vt)
            else:
                b["plan"].meta.notes.append("critique skipped: needs GEMINI_API_KEY")
        (vdir / "plan.json").write_text(b["plan"].model_dump_json(by_alias=True, indent=1))
        (vdir / "storyboard.json").write_text(json.dumps(_storyboard_dict(b["story"]), indent=1))
        results.append(EditResult(None, vdir, b["plan"], None, vt, name=b["name"]))

    first = built[0]
    (job_dir / "analysis.json").write_text(
        json.dumps(
            {
                "tempo": music.tempo,
                "tempo_varies": music.tempo_varies,
                "sources": [src.to_dict() for src in sources],
                "window": [first["window"].start, first["window"].end],
                "beats": music.beats,
                "qc": qc_summary(segments, usable),
                "gemini": client.usage.to_dict() if client else None,
                "storyboard": _storyboard_dict(first["story"]),
                "variants": [{"name": b["name"], "style": b["style"].name, "window": [b["window"].start, b["window"].end],
                              "concept": b["story"].concept, "distinctness": b["distinctness"],
                              "versions": b.get("versions")} for b in built] if len(built) > 1 or critique_revisions else None,
                "segments": [x.to_dict() for x in segments],
            },
            indent=1,
        )
    )
    if len(built) > 1:
        _write_variants_index(job_dir, built)
    if not plan_only:
        for b, res in zip(built, results, strict=True):
            if len(built) == 1:
                target = out or s.output_dir / f"edit-{stamp}-{style_name}.mp4"
            else:
                target = (out.with_name(f"{out.stem}-{b['name']}{out.suffix}") if out
                          else s.output_dir / f"edit-{stamp}-{style_name}-{b['name']}.mp4")
            res.report = _render(b["plan"], res.job_dir, target, concurrency, res.timings,
                                 lambda n, d=res.timings: lap(n, d))
            res.output = target
    main = results[0]
    main.variants = results
    return main


def _write_variants_index(job_dir: Path, built: list[dict]) -> None:
    lines = ["# Variants", "", "| variant | window (s) | clips | concept |", "|---|---|---|---|"]
    for b in built:
        w = b["window"]
        lines.append(f"| {b['name']} | {w.start:.1f}-{w.end:.1f} | {len(b['plan'].clips)} | {b['story'].concept} |")
    lines += ["", "## Distinctness (measured)", "",
              "| pair | window overlap | footage overlap | cut-rate ratio | same hook | distinct |", "|---|---|---|---|---|---|"]
    for b in built:
        for other, x in b["distinctness"].items():
            lines.append(f"| {b['name']} vs {other} | {x['window_overlap']:.0%} | {x['footage_jaccard']:.0%} | "
                         f"{x['cut_rate_ratio']:.2f} | {x['same_hook']} | {x['distinct']} |")
    (job_dir / "variants" / "index.md").write_text("\n".join(lines) + "\n")

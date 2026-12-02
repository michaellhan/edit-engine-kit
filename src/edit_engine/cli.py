"""Command-line interface: `edit-engine <command>` (or `python -m edit_engine`)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import get_settings


def _cmd_synth(args: argparse.Namespace) -> int:
    from .synth import make_all

    manifest = make_all(Path(args.out))
    print(json.dumps({k: v for k, v in manifest.items() if k != "audio_truth"}, indent=2))
    return 0


def _cmd_analyze_audio(args: argparse.Namespace) -> int:
    from .audio import analyze_audio, select_window

    a = analyze_audio(Path(args.audio))
    w = select_window(a, target=args.duration)
    print(json.dumps({
        "tempo": round(a.tempo, 3), "duration": round(a.duration, 3), "beats": len(a.beats),
        "onsets": len(a.onsets), "first_beats": a.beats[:8], "window": [w.start, w.end],
    }, indent=2))
    return 0


def _cmd_scenes(args: argparse.Namespace) -> int:
    from .media import collect_videos
    from .qc import mark_duplicates
    from .scenes import detect_shots, segment_shots
    from .visual import annotate_segments

    allsegs = []
    for v in collect_videos([Path(p) for p in args.videos]):
        shots = detect_shots(v)
        segs = annotate_segments(segment_shots(shots))
        allsegs += segs
        print(f"{v.name}: {len(shots)} shots, {len(segs)} segments")
        for s in segs:
            print(f"  {s.id:28s} {s.start:7.2f}-{s.end:7.2f}  motion={s.motion:.4f} "
                  f"subject=({s.subject_x:.2f},{s.subject_y:.2f}) q={s.quality:.2f} {' '.join(s.flags)}")
    mark_duplicates(allsegs)
    dups = [s for s in allsegs if s.duplicate_of]
    if dups:
        print("duplicates across inputs:")
        for s in dups:
            print(f"  {s.id} ~ {s.duplicate_of}")
    return 0


def _print_result(res) -> int:
    p = res.plan
    print(f"job:      {res.job_dir}")
    print(f"style:    {p.meta.style}  tempo={p.meta.tempo} BPM  window={p.meta.window_start:.2f}-{p.meta.window_end:.2f}s")
    print(f"timeline: {p.duration_frames} frames ({p.duration_frames / p.fps:.2f}s), {len(p.clips)} clips, {len(p.impacts)} impacts")
    print(f"timings:  {res.timings}")
    if res.output:
        print(f"output:   {res.output}")
    if res.report:
        print(f"verify:   {'OK' if res.report.ok else 'FAILED'} {res.report.width}x{res.report.height} "
              f"{res.report.fps}fps {res.report.duration:.2f}s {res.report.frames} frames "
              f"{res.report.video_codec}/{res.report.audio_codec}")
        for prob in res.report.problems:
            print(f"  problem: {prob}")
        return 0 if res.report.ok else 1
    return 0


def _cmd_make(args: argparse.Namespace) -> int:
    from .pipeline import make_edit

    res = make_edit(
        [Path(v) for v in args.videos], Path(args.audio), style=args.style, topic=args.topic, title=args.title,
        duration=args.duration, start=args.start, out=Path(args.out) if args.out else None, seed=args.seed,
        director=args.director, plan_only=args.plan_only, concurrency=args.concurrency,
        variants=args.variants, critique_revisions=args.critique,
    )
    if len(res.variants) > 1:
        codes = []
        for v in res.variants:
            print(f"--- variant {v.name}")
            codes.append(_print_result(v))
        print(f"variants: {res.job_dir.parent / 'index.md'}")
        return max(codes)
    return _print_result(res)


def _cmd_demo(args: argparse.Namespace) -> int:
    from .pipeline import make_edit
    from .synth import make_all

    s = get_settings()
    kit = s.assets_dir / "synthetic"
    if not (kit / "manifest.json").exists() or args.regen:
        make_all(kit)
    out = s.output_dir / f"demo-{args.style}.mp4"
    res = make_edit([kit / "footage"], kit / "music.wav", style=args.style, topic=args.topic, out=out,
                    seed=args.seed, director="none", concurrency=args.concurrency)
    return _print_result(res)


def _cmd_verify(args: argparse.Namespace) -> int:
    from .verify import verify_video

    w, h = (1920, 1080) if args.landscape else (1080, 1920)
    rep = verify_video(Path(args.video), width=w, height=h, expected_duration=args.duration,
                       require_audio=not args.no_audio)
    print(json.dumps(rep.to_dict(), indent=2))
    return 0 if rep.ok else 1


def _cmd_styles(_: argparse.Namespace) -> int:
    from .styles import list_styles, load_style

    for n in list_styles(include_presets=True):
        st = load_style(n)
        print(f"{n:22s} {'[learned] ' if st.reference else ''}{st.description}")
    return 0


def _cmd_learn(args: argparse.Namespace) -> int:
    from .ai.gemini import make_client
    from .media import collect_videos
    from .reference import build_preset
    from .styles import presets_dir

    refs = collect_videos([Path(p) for p in args.references])
    if not refs:
        print("no reference videos found")
        return 1
    client = None if args.no_gemini else make_client()
    out = build_preset(args.name, refs, Path(args.out) if args.out else presets_dir(), base=args.base, client=client)
    st = json.loads(out.read_text())
    ref = st.get("reference", {})
    print(f"preset written: {out}")
    print(f"  from {len(refs)} reference(s): {ref.get('cuts_per_second', 0):.2f} cuts/s, median shot "
          f"{ref.get('median_shot_s', 0):.2f} s ({ref.get('beats_per_cut', 0):.1f} beats), "
          f"{ref.get('on_beat', 0):.0%} cuts on the beat, flashes {ref.get('flash_rate', 0):.2f}/s")
    if st.get("instructions"):
        print(f"  instructions: {st['instructions']}")
    print(f"use it with: edit-engine make ... --style {args.name}")
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    from .evaluate import SCENARIOS, run_eval

    if args.list:
        for sc in SCENARIOS:
            print(f"{sc.name:16s} {sc.topic}  [{sc.what}]")
        return 0
    out = run_eval(args.scenarios or None, director=args.director, variants=args.variants, critique=args.critique,
                   plan_only=args.plan_only)
    print((out / "report.md").read_text().split("\n## ")[0])
    print(f"report: {out / 'report.md'}")
    rows = json.loads((out / "report.json").read_text())
    return 0 if all(r["ok"] for r in rows) else 1


def _cmd_gemini_models(_: argparse.Namespace) -> int:
    from .ai.director import list_gemini_models

    s = get_settings()
    models = list_gemini_models()
    for m in models:
        print(m)
    print(f"\nconfigured GEMINI_MODEL={s.gemini_model}: {'available' if s.gemini_model in models else 'NOT FOUND'}")
    return 0 if s.gemini_model in models else 1


def _cmd_gemini_spend(args: argparse.Namespace) -> int:
    from .ai.ledger import report

    s = get_settings()
    if s.gemini_ledger_dir is None:
        print("the Gemini ledger is off (EDIT_ENGINE_GEMINI_LEDGER_DIR=off)")
        return 1
    print(report(s.gemini_ledger_dir, days=args.days, daily_usd=s.gemini_daily_usd))
    return 0


def _cmd_study(args: argparse.Namespace) -> int:
    from .ai.gemini import make_client
    from .ai.refstudy import build_playbook
    from .media import collect_videos
    from .userrefs import sync

    refs = collect_videos([Path(r) for r in args.references])
    user = {}
    for u in sync():
        if u.file:
            refs.append(Path(u.file))
            user[Path(u.file).stem] = (u.bad, u.note)
    info = {}
    for r in refs:
        j = r.with_suffix(".info.json")
        if j.exists():
            d = json.loads(j.read_text())
            info[r.stem] = {"view_count": d.get("view_count"), "title": d.get("title")}
    s = get_settings()
    out = Path(args.out) if args.out else s.work_dir / "presets" / args.style
    client = make_client()
    if not client.available:
        print("study needs GEMINI_API_KEY", file=sys.stderr)
        return 2
    pb = build_playbook(client, args.style, refs, out, s.work_dir / "cache" / "refstudy", info, user)
    print(f"playbook: {out / 'playbook.md'} ({len(pb.techniques)} techniques); gemini {client.usage.to_dict()}")
    return 0


def _cmd_create(args: argparse.Namespace) -> int:
    from .create import create

    s = get_settings()
    pb = Path(args.playbook) if args.playbook else s.work_dir / "presets" / Path(args.project).name
    job = create(Path(args.project), args.topic, style=args.style, playbook_dir=pb, n_designs=args.designs,
                 preview_scale=args.scale, render=not args.plan_only, seed=args.seed, target=args.target,
                 extra=args.brief or "", rounds=args.rounds,
                 ref_dir=Path(args.references) if args.references else None, music_each=args.music_each,
                 intro=args.intro, music_only=args.music or None, drafts=args.drafts, critique=args.critique)
    print(f"job: {job}\nreview: edit-engine review {job}")
    return 0


def _cmd_ref_music(args: argparse.Namespace) -> int:
    from .ai.gemini import make_client
    from .refmusic import take

    client = make_client(max_calls=4)
    for src in args.sources:
        r = take(src, Path(args.project), name=args.name if len(args.sources) == 1 else None, client=client,
                 song=args.song or "", song_url=args.song_url or "", max_downloads=args.max_downloads)
        sec = r.section
        song = f"\"{r.song.get('title')}\" by {r.song.get('artist')}" if r.song.get("title") else "song not named"
        print(f"{src}\n  {sec['kind']}: music from {sec['start']:.2f}s of {sec['duration']:.1f}s, drop "
              f"{sec['drop'] if sec['drop'] is not None else '-'}; {song}")
        for t in r.tried:
            print(f"  tried {t.get('score', '-')!s:>6} @{t.get('rate', '-')}x  {t['title'][:60]}  ({t['url']})")
        how = (f"full track, verified {r.match['score']:.3f} at {r.match['rate']:.3f}x ({r.match['mode']})"
               if r.verified else "NOT verified: wrote the clip's own music section")
        print(f"  -> {r.out}  [{how}; ref drop at {r.marks.get('drop_s')}s]")
    print(f"gemini {client.usage.to_dict()}")
    return 0


def _cmd_stills(args: argparse.Namespace) -> int:
    from .stills import convert_dir

    for c in convert_dir(Path(args.images), Path(args.out), seconds=args.seconds, force=args.force):
        print(f"{c.image.name} -> {c.out.name} ({c.kind}, {c.mode}, {c.faces} faces)")
    return 0


def _cmd_review(args: argparse.Namespace) -> int:
    from .review import serve

    serve(Path(args.job), port=args.port)
    return 0


def _cmd_rerender(args: argparse.Namespace) -> int:
    from .create import rerender

    print(rerender(Path(args.job), Path(args.project), args.topic, style=args.style, scale=args.scale, only=args.only,
                   plan_only=args.plan_only))
    return 0


def _cmd_finalize(args: argparse.Namespace) -> int:
    from .create import finalize

    print(finalize(Path(args.job), args.candidate))
    return 0


def _cmd_remake(args: argparse.Namespace) -> int:
    from .remake import remake

    print(remake(Path(args.project), spec_path=Path(args.spec) if args.spec else None, scale=args.scale,
                 render=not args.plan_only, final=args.final, name=args.name))
    return 0


def _cmd_story(args: argparse.Namespace) -> int:
    from .story import story

    print(story(Path(args.spec), scale=args.scale, render=not args.plan_only, final=args.final))
    return 0


def _cmd_avant(args: argparse.Namespace) -> int:
    from .avant.run import describe, run_avant

    if args.list or not args.job:
        print(describe())
        return 0
    out = run_avant(Path(args.job), args.concept, seed=args.seed, scale=args.scale,
                    out=Path(args.out) if args.out else None, render=not args.no_render, label=args.label)
    print(out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="edit-engine", description="Automated beat-synced vertical video editor")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("synth", help="generate synthetic test footage + music")
    sp.add_argument("--out", default=str(get_settings().assets_dir / "synthetic"))
    sp.set_defaults(fn=_cmd_synth)

    sp = sub.add_parser("analyze-audio", help="print tempo/beats/window for a music file")
    sp.add_argument("audio")
    sp.add_argument("--duration", type=float, default=18.0)
    sp.set_defaults(fn=_cmd_analyze_audio)

    sp = sub.add_parser("scenes", help="detect shots and segment features for videos")
    sp.add_argument("videos", nargs="+")
    sp.set_defaults(fn=_cmd_scenes)

    sp = sub.add_parser("make", help="build an edit from footage + music")
    sp.add_argument("--videos", nargs="+", required=True, help="video files and/or directories")
    sp.add_argument("--audio", required=True)
    sp.add_argument("--style", default=None, help="style preset (default: chosen by the director)")
    sp.add_argument("--topic", default=None)
    sp.add_argument("--title", default=None, help="on-screen title (default: from the director)")
    sp.add_argument("--duration", type=float, default=18.0, help="target length in seconds (15-20)")
    sp.add_argument("--start", type=float, default=None, help="force music start near this time (s)")
    sp.add_argument("--out", default=None)
    sp.add_argument("--seed", type=int, default=0)
    sp.add_argument("--director", choices=["auto", "gemini", "none"], default="auto")
    sp.add_argument("--plan-only", action="store_true", help="analyze + plan, skip rendering")
    sp.add_argument("--concurrency", type=int, default=None, help="Remotion render concurrency")
    sp.add_argument("--variants", type=int, default=1, choices=[1, 2, 3],
                    help="distinct creative interpretations (signature, slow_burn, rapid_fire)")
    sp.add_argument("--critique", type=int, default=0, nargs="?", const=2, metavar="N",
                    help="Gemini critique loop: up to N revisions per edit (default 2 when given; needs a key)")
    sp.set_defaults(fn=_cmd_make)

    sp = sub.add_parser("demo", help="synthesize assets (if needed) and render a demo edit")
    sp.add_argument("--style", default="corporate_dystopia")
    sp.add_argument("--topic", default="PALANTIR")
    sp.add_argument("--seed", type=int, default=0)
    sp.add_argument("--regen", action="store_true")
    sp.add_argument("--concurrency", type=int, default=None)
    sp.set_defaults(fn=_cmd_demo)

    sp = sub.add_parser("verify", help="check an MP4 is a valid playable 1080x1920 h264/aac file")
    sp.add_argument("video")
    sp.add_argument("--landscape", action="store_true", help="expect 1920x1080 (16:9 story canvas)")
    sp.add_argument("--duration", type=float, default=None)
    sp.add_argument("--no-audio", action="store_true")
    sp.set_defaults(fn=_cmd_verify)

    sp = sub.add_parser("styles", help="list style presets")
    sp.set_defaults(fn=_cmd_styles)

    sp = sub.add_parser("learn", help="learn a reusable style preset from reference edits (videos with music)")
    sp.add_argument("name", help="preset name (use with make --style NAME)")
    sp.add_argument("references", nargs="+", help="reference edit files or directories")
    sp.add_argument("--base", default="corporate_dystopia", help="style whose unmeasured choices are kept")
    sp.add_argument("--out", default=None, help="preset directory (default EDIT_ENGINE_PRESETS_DIR)")
    sp.add_argument("--no-gemini", action="store_true", help="measurements only, no Gemini insight")
    sp.set_defaults(fn=_cmd_learn)

    sp = sub.add_parser("eval", help="run the pipeline on the real CC corpus (assets/real) and write a report")
    sp.add_argument("scenarios", nargs="*", help="scenario names (default: all; see --list)")
    sp.add_argument("--list", action="store_true")
    sp.add_argument("--director", choices=["auto", "gemini", "none"], default="auto")
    sp.add_argument("--variants", type=int, default=1, choices=[1, 2, 3])
    sp.add_argument("--critique", type=int, default=0, nargs="?", const=2, metavar="N")
    sp.add_argument("--plan-only", action="store_true")
    sp.set_defaults(fn=_cmd_eval)

    sp = sub.add_parser("study", help="study real reference edits (video+audio) and write a style playbook")
    sp.add_argument("style", help="playbook name, e.g. palantir (-> work/presets/<style>/playbook.md)")
    sp.add_argument("references", nargs="+", help="reference edit files or directories")
    sp.add_argument("--out", default=None)
    sp.set_defaults(fn=_cmd_study)

    sp = sub.add_parser("create", help="design-first edit: director designs, code compiles, previews to review")
    sp.add_argument("project", help="project dir with footage/ and music/ (e.g. assets/palantir)")
    sp.add_argument("--topic", required=True)
    sp.add_argument("--style", default="corporate_dystopia", help="look preset (grade, type)")
    sp.add_argument("--playbook", default=None, help="playbook dir (default work/presets/<project name>)")
    sp.add_argument("--designs", type=int, default=1,
                    help="designs to render (default 1: one render per new edit, user rule 2026-11-29)")
    sp.add_argument("--scale", type=float, default=0.5, help="preview scale (1 = full 1080x1920)")
    sp.add_argument("--target", default="experiment",
                    help="duration guidance for the director; 'experiment' = ~15/20/35 s across designs")
    sp.add_argument("--brief", default=None, help="extra instructions for the director")
    sp.add_argument("--seed", type=int, default=0)
    sp.add_argument("--rounds", type=int, default=0,
                    help="critique/revise rounds per candidate (default 0: a redesign render is a rerender; "
                         "only when the user asks)")
    sp.add_argument("--drafts", choices=("flash", "neon"), default="flash",
                    help="model for concepts + first designs: flash (cheap; the critique's redesign is the director "
                         "model's one design) or neon (the director model, as before 2026-11-28)")
    sp.add_argument("--critique", choices=("best", "all"), default="best",
                    help="best: the judge picks one candidate to critique + redesign (no --references needed); "
                         "all: every candidate (needs --references)")
    sp.add_argument("--references", default=None, help="reference edits dir for the critic (top 2 by views)")
    sp.add_argument("--plan-only", action="store_true")
    sp.add_argument("--music-each", action="store_true", help="each design uses a different track (try songs)")
    sp.add_argument("--intro", default=None, help="your own opening clip: 'file.mp4' or 'file.mp4@START-END' "
                    "(seconds or m:ss). Speech plays on camera with captions and the music's drop lands on the cut")
    sp.add_argument("--music", action="append", default=None,
                    help="only offer this track (music/ stem, e.g. ref_<name> from ref-music); repeatable")
    sp.set_defaults(fn=_cmd_create)

    sp = sub.add_parser("ref-music", help="take the music of reference edits: identify, fetch + verify the full "
                        "track, write <project>/music/ref_<name>.wav at the edit's speed with its drop marked")
    sp.add_argument("project", help="project dir (writes music/ref_<name>.wav + .json)")
    sp.add_argument("sources", nargs="+", help="reference edit URLs (TikTok, YouTube...) or local video files")
    sp.add_argument("--name", default=None, help="music name (one source only); default: the clip's file stem")
    sp.add_argument("--song", default=None, help="'artist title' if you know the song (searched first)")
    sp.add_argument("--song-url", default=None, help="URL of the full track (tried first)")
    sp.add_argument("--max-downloads", type=int, default=6)
    sp.set_defaults(fn=_cmd_ref_music)

    sp = sub.add_parser("stills", help="turn images (photos, tweet screenshots, papers) into vertical push-in clips")
    sp.add_argument("images", help="dir of images (tweet_*/doc_*/remark_* = cards, math_*/illustration_* = art)")
    sp.add_argument("out", help="footage dir: writes still_<name>.mp4")
    sp.add_argument("--seconds", type=float, default=3.0)
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(fn=_cmd_stills)

    sp = sub.add_parser("review", help="serve a create job's review page (pick favourites, leave notes)")
    sp.add_argument("job")
    sp.add_argument("--port", type=int, default=8765)
    sp.set_defaults(fn=_cmd_review)

    sp = sub.add_parser("rerender", help="re-compile a create job's best designs with current code and render")
    sp.add_argument("job")
    sp.add_argument("project")
    sp.add_argument("--topic", required=True)
    sp.add_argument("--style", default="palantir")
    sp.add_argument("--scale", type=float, default=0.5)
    sp.add_argument("--only", default=None, help="candidate name prefix")
    sp.add_argument("--plan-only", action="store_true", help="compile and write plan.json + notes, no render")
    sp.set_defaults(fn=_cmd_rerender)

    sp = sub.add_parser("finalize", help="render a create candidate at full 1080x1920 into output/")
    sp.add_argument("job")
    sp.add_argument("candidate", nargs="?", default=None, help="name or prefix (default: review favourite)")
    sp.set_defaults(fn=_cmd_finalize)

    sp = sub.add_parser("remake", help="rebuild a reference edit's template (templates/*.json) with this project's "
                                       "intro and footage (<project>/remake.json)")
    sp.add_argument("project")
    sp.add_argument("--spec", default=None, help="spec JSON (default: <project>/remake.json)")
    sp.add_argument("--scale", type=float, default=0.5, help="preview render scale")
    sp.add_argument("--final", action="store_true", help="render 1080x1920 and copy to output/<project>/")
    sp.add_argument("--plan-only", action="store_true")
    sp.add_argument("--name", default=None, help="job / output label (default: spec file stem)")
    sp.set_defaults(fn=_cmd_remake)

    sp = sub.add_parser("story", help="a curated storyline edit from <project>/story/<name>.json (story.py: "
                                      "dialogue -> drop movie edits, NBA storylines)")
    sp.add_argument("spec")
    sp.add_argument("--scale", type=float, default=0.5, help="preview render scale")
    sp.add_argument("--final", action="store_true", help="full resolution, copied to output/<project>/<name>.mp4")
    sp.add_argument("--plan-only", action="store_true")
    sp.set_defaults(fn=_cmd_story)

    sp = sub.add_parser("avant", help="apply an avant concept (docs/AVANT.md) to a finished job and render it")
    sp.add_argument("job", nargs="?", default=None, help="job / create candidate dir with plan.json")
    sp.add_argument("--concept", default="ghost_protocol", help="name in avant/concepts or a recipe .json path")
    sp.add_argument("--seed", type=int, default=0)
    sp.add_argument("--scale", type=float, default=1.0, help="render scale (0.5 = 540x960 preview)")
    sp.add_argument("--out", default=None)
    sp.add_argument("--label", default="", help="output name suffix (default: base job dir name)")
    sp.add_argument("--no-render", action="store_true", help="stage, compile and treat only")
    sp.add_argument("--list", action="store_true", help="list concepts")
    sp.set_defaults(fn=_cmd_avant)

    sp = sub.add_parser("gemini-models", help="list Gemini models for your key and check GEMINI_MODEL")
    sp.set_defaults(fn=_cmd_gemini_models)

    sp = sub.add_parser("gemini-spend", help="estimated Gemini spend from the machine-wide ledger, and the daily cap")
    sp.add_argument("--days", type=int, default=7)
    sp.set_defaults(fn=_cmd_gemini_spend)
    return p


def main(argv: list[str] | None = None) -> int:
    if argv is None:  # the console entry point: whole jobs go to the Mac mini, else wait for a local `heavy` slot
        from .heavywrap import maybe_reexec
        from .portable import utf8_check

        utf8_check()  # Windows (friend kit) without PYTHONUTF8=1: say how to fix it
        from .remotejob import maybe_run_remote

        maybe_run_remote(sys.argv[1:])  # exits with the mini's status when the job ran there
        maybe_reexec(sys.argv[1:])
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

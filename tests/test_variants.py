"""M6: creative interpretations (variants) and the critique loop. The critic is a fake transport; renders are
replaced by tiny real MP4s except in the e2e test, which renders real 540x960 previews."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from edit_engine.ai.critic import Critique, Revision, Scores, apply_revisions, remap_picks
from edit_engine.ai.gemini import GeminiClient
from edit_engine.ai.storyboard import StoryboardResponse, heuristic_storyboard
from edit_engine.audio import select_window
from edit_engine.media import ffmpeg
from edit_engine.planner import SlotPick, Storyboard, plan_slots
from edit_engine.styles import load_style
from edit_engine.variants import INTERPRETATIONS, apply_interpretation, distinctness, get_interpretation


@pytest.fixture(scope="module")
def long_track(tmp_path_factory):
    from edit_engine.synth import make_structured_audio

    path = tmp_path_factory.mktemp("var") / "track.wav"
    make_structured_audio(path)
    return path


def test_interpretations_transform_the_style():
    base = load_style("corporate_dystopia")
    sig = apply_interpretation(base, get_interpretation("signature"))
    assert sig == base and sig is not base
    slow = apply_interpretation(base, get_interpretation("slow_burn"))
    fast = apply_interpretation(base, get_interpretation("rapid_fire"))
    for label in ("intro", "groove", "build"):
        b = base.cut.pacing[label].beats_per_cut
        assert slow.cut.pacing[label].beats_per_cut == min(8, 2 * b)
        assert fast.cut.pacing[label].beats_per_cut == max(0.5, b / 2)
    assert slow.cut.pacing["drop"].beats_per_cut == base.cut.pacing["drop"].beats_per_cut
    assert slow.name == "corporate_dystopia+slow_burn" and "Slow burn" in slow.instructions
    assert fast.motion.punch_every == 2 and slow.impacts.flash_every_bars >= base.impacts.flash_every_bars
    assert base.cut.pacing["intro"].beats_per_cut == load_style("corporate_dystopia").cut.pacing["intro"].beats_per_cut


def test_select_window_avoids_other_windows(long_track):
    from edit_engine.audio import analyze_audio

    a = analyze_audio(long_track)
    w1 = select_window(a)
    w2 = select_window(a, avoid=[w1])
    inter = max(0.0, min(w1.end, w2.end) - max(w1.start, w2.start))
    assert inter <= 0.5 * min(w1.duration, w2.duration) + 1e-6
    assert select_window(a, avoid=[w1], max_overlap=0.2) != w1


def test_hook_strategies_pick_different_openers(struct_setup):
    a, w, st, segs, slots = struct_setup
    hooks = {h: heuristic_storyboard(slots, segs, st, hook=h).picks[0].segment_id for h in ("impact", "calm", "motion")}
    assert len(set(hooks.values())) >= 2, hooks
    calm = next(s for s in segs if s.id == hooks["calm"])
    kinetic = next(s for s in segs if s.id == hooks["motion"])
    assert calm.motion <= kinetic.motion


def test_three_variants_are_measurably_distinct(tmp_path, kit, long_track, monkeypatch):
    from edit_engine import pipeline

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    res = pipeline.make_edit([Path(kit["footage_dir"])], long_track, style="corporate_dystopia", variants=3,
                             director="none", plan_only=True)
    names = [v.name for v in res.variants]
    assert names == [i.name for i in INTERPRETATIONS]
    plans = {v.name: v.plan for v in res.variants}
    for v in res.variants:
        assert (v.job_dir / "plan.json").exists() and (v.job_dir / "storyboard.json").exists()
    assert (res.job_dir.parent / "index.md").exists()
    rate = {n: len(p.clips) / (p.duration_frames / p.fps) for n, p in plans.items()}
    assert rate["rapid_fire"] > rate["signature"] > rate["slow_burn"], rate
    for x, y in (("signature", "slow_burn"), ("signature", "rapid_fire"), ("slow_burn", "rapid_fire")):
        d = distinctness(plans[x], plans[y])
        assert d["distinct"], (x, y, d)
    info = json.loads((res.job_dir.parent.parent / "analysis.json").read_text())
    assert [v["name"] for v in info["variants"]] == names


def _story(n: int, ids: list[str]) -> Storyboard:
    return Storyboard(concept="c", title="Old", picks=[SlotPick(segment_id=ids[i % len(ids)], role="filler")
                                                       for i in range(n)])


def test_apply_revisions(struct_setup):
    a, w, st, segs, slots = struct_setup
    ids = [s.id for s in segs]
    sb = _story(len(slots), ids)
    drop_bpc = st.cut.pacing["drop"].beats_per_cut
    c = Critique(scores=Scores(hook=5, pacing=5, coherence=5, visual_quality=5, style_match=5, overall=5),
                 verdict="v", revisions=[
                     Revision(kind="replace", slot=1, segment_id=ids[-1]),
                     Revision(kind="swap", slot=2, other_slot=3),
                     Revision(kind="effect", slot=0, effect="slowmo"),
                     Revision(kind="retitle", title="Four Words Are Too"),
                     Revision(kind="pacing", section="drop", direction="slower"),
                     Revision(kind="replace", slot=99, segment_id=ids[0]),  # invalid slot
                     Revision(kind="teleport", slot=1),  # unknown kind
                 ])
    sb2, st2, notes = apply_revisions(c, sb, st, segs, len(slots))
    assert sb2.picks[1].segment_id == ids[-1]
    assert (sb2.picks[2].segment_id, sb2.picks[3].segment_id) == (sb.picks[3].segment_id, sb.picks[2].segment_id)
    assert sb2.picks[0].speed == 0.5 and sb2.title == "Four Words Are"
    assert st2.cut.pacing["drop"].beats_per_cut == min(8, 2 * drop_bpc)
    assert st.cut.pacing["drop"].beats_per_cut == drop_bpc and sb.title == "Old"  # inputs untouched
    assert sum("ignored" in n for n in notes) == 2

    slots2 = plan_slots(a, w, st2)
    assert len(slots2) < len(slots)
    sb3 = remap_picks(sb2, slots, slots2)
    assert len(sb3.picks) == len(slots2) and sb3.picks[0] == sb2.picks[0]

    # faster: split slots inherit no accents and, given the segments, an unused shot of the parent's source
    fast = Critique(scores=c.scores, verdict="v", revisions=[Revision(kind="pacing", section="drop", direction="faster")])
    few = _story(len(slots), ids[:2])  # most shots unused, so siblings exist
    sb4, st4, _ = apply_revisions(fast, few, st, segs, len(slots))
    slots4 = plan_slots(a, w, st4)
    assert len(slots4) > len(slots)
    sb5 = remap_picks(sb4, slots, slots4, segs)
    by_id = {x.id: x for x in segs}
    split = [k for k, ns in enumerate(slots4) if not any(os.start == ns.start for os in slots)]
    assert split
    for k in split:
        p = sb5.picks[k]
        assert not (p.punch or p.flash) and p.speed == 1.0
        if p.segment_id:
            parent = next(sb4.picks[j] for j, os in enumerate(slots) if os.start <= slots4[k].start < os.end)
            assert by_id[p.segment_id].source == by_id[parent.segment_id].source
    new_ids = [sb5.picks[k].segment_id for k in split if sb5.picks[k].segment_id]
    assert new_ids and len(new_ids) == len(set(new_ids)) and not set(new_ids) & set(ids[:2])


def test_critic_alternatives_skip_capped_shots_and_captions(struct_setup):
    from dataclasses import replace as dc_replace
    from types import SimpleNamespace

    from edit_engine.ai.critic import _alternatives

    a, w, st, segs, slots = struct_setup
    shots = sorted({(s.source, s.shot_index) for s in segs})
    target = max(shots, key=lambda k: sum(1 for s in segs if (s.source, s.shot_index) == k))
    pieces = [s for s in segs if (s.source, s.shot_index) == target]
    assert len(pieces) >= 2
    # the plan already uses `cap` pieces of the target shot, so its other pieces would be rejected
    n_clips = 4
    cap = max(2, -(-int(1.5 * n_clips * 2) // (2 * len(shots))))
    used = (pieces * 3)[:cap] + [s for s in segs if (s.source, s.shot_index) != target][: n_clips - cap]
    plan = SimpleNamespace(clips=[SimpleNamespace(source=SimpleNamespace(segment_id=s.id)) for s in used])
    alts = _alternatives(plan, segs, limit=100)
    assert alts and not any((s.source, s.shot_index) == target for s in alts)
    assert not {s.id for s in used} & {s.id for s in alts}

    captioned = [dc_replace(s, flags=["text"]) if i % 2 else s for i, s in enumerate(segs)]
    alts2 = _alternatives(SimpleNamespace(clips=[]), captioned, limit=5)
    assert alts2 and all("text" not in s.flags for s in alts2)
    only_captioned = [dc_replace(s, flags=["text"]) for s in segs]
    assert _alternatives(SimpleNamespace(clips=[]), only_captioned, limit=5)  # better than nothing


def _tiny_mp4(path: Path, seconds: float = 0.6) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(["-f", "lavfi", "-i", f"color=c=gray:s=64x112:r=30:d={seconds}", "-f", "lavfi", "-i",
            "anullsrc=r=48000:cl=stereo", "-t", f"{seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(path)])
    return path


def _fake_critic(script: list[dict]):
    """Transport: storyboard -> fills slots; critic -> next scripted critique."""
    calls = {"critic": 0, "prompts": []}

    def transport(model, prompt, images, schema, temperature):
        if schema is StoryboardResponse:
            ids = re.findall(r"^(\S+#\S+) \|", prompt, flags=re.M)
            n = len(re.findall(r"^slot \d+:", prompt, flags=re.M))
            return StoryboardResponse(concept="mock", title="Mock", slots=[
                {"slot": k, "segment_id": ids[k % len(ids)], "role": "filler"} for k in range(n)]).model_dump_json(), (1, 1)
        if schema is Critique:
            assert images and images[0].mime == "video/mp4" and "Timeline" in prompt
            k = calls["critic"]
            calls["critic"] += 1
            calls["prompts"].append(prompt)
            return Critique.model_validate(script[min(k, len(script) - 1)]).model_dump_json(), (1, 1)
        raise ConnectionError("tags/brief fall back")

    return transport, calls


def _scores(x: int) -> dict:
    return {k: x for k in ("hook", "pacing", "coherence", "visual_quality", "style_match", "overall")}


def test_critique_loop_keeps_versions_and_picks_the_best(tmp_path, kit, monkeypatch):
    from edit_engine import pipeline

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    rendered = []

    def fake_render(plan, job_dir, out, **kw):
        rendered.append(kw.get("scale", 1.0))
        return _tiny_mp4(out)

    monkeypatch.setattr(pipeline, "prep_all", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "render_plan", fake_render)
    script = [
        {"scores": _scores(5), "verdict": "flat middle", "issues": ["repetitive"],
         "revisions": [{"kind": "retitle", "title": "New Title"}, {"kind": "pacing", "section": "drop",
                                                                    "direction": "faster"}]},
        {"scores": _scores(8), "verdict": "much better", "revisions": [{"kind": "swap", "slot": 1, "other_slot": 3}]},
        {"scores": _scores(6), "verdict": "worse", "revisions": []},
    ]
    transport, calls = _fake_critic(script)
    monkeypatch.setattr(pipeline, "make_client", lambda: GeminiClient(
        None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=transport, retries=0))
    res = pipeline.make_edit([Path(kit["footage_dir"])], Path(kit["audio"]), style="corporate_dystopia", topic="x",
                             plan_only=True, critique_revisions=2)
    vroot = res.job_dir / "versions"
    assert calls["critic"] == 3 and rendered == [0.5, 0.5, 0.5]
    first, second, third = calls["prompts"]
    assert "Earlier rounds" not in first  # the critic sees its own earlier rounds, so it does not flip-flop
    assert "v0 scored 5/10; then applied: retitle -> 'New Title'" in second and "v1 scored 8/10" in third
    for k in range(3):
        assert {"plan.json", "storyboard.json", "critique.json", "preview.mp4"} <= {p.name for p in (vroot / f"v{k}").iterdir()}
    index = (vroot / "index.md").read_text()
    assert "| v1 (chosen) | 8" in index and (vroot / "compare.mp4").exists()
    assert res.plan.texts[0].text == "New Title"  # v1 = v0 + retitle + faster drop
    assert any(n.startswith("critic v0 -> v1: retitle") for n in res.plan.meta.notes)
    v0 = json.loads((vroot / "v0" / "plan.json").read_text())
    assert len(res.plan.clips) > len(v0["clips"])  # faster drop pacing -> more cuts
    info = json.loads((res.job_dir / "analysis.json").read_text())
    assert [v["score"] for v in info["variants"][0]["versions"]] == [5, 8, 6]


def test_critique_without_key_is_skipped(tmp_path, kit, monkeypatch):
    from edit_engine import pipeline

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    res = pipeline.make_edit([Path(kit["footage_dir"])], Path(kit["audio"]), style="corporate_dystopia",
                             plan_only=True, critique_revisions=2)
    assert "critique skipped: needs GEMINI_API_KEY" in res.plan.meta.notes
    assert not (res.job_dir / "versions").exists()


@pytest.mark.e2e
def test_e2e_preview_render_and_proxy_cache(tmp_path, kit, monkeypatch):
    """Real 540x960 previews for two versions; the second reuses unchanged proxies."""
    from edit_engine import pipeline
    from edit_engine.media import probe_video

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    script = [{"scores": _scores(5), "verdict": "v", "revisions": [{"kind": "retitle", "title": "Again"}]},
              {"scores": _scores(6), "verdict": "v", "revisions": []}]
    transport, calls = _fake_critic(script)
    monkeypatch.setattr(pipeline, "make_client", lambda: GeminiClient(
        None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=transport, retries=0))
    res = pipeline.make_edit([Path(kit["footage_dir"])], Path(kit["audio"]), style="corporate_dystopia", topic="x",
                             plan_only=True, critique_revisions=1)
    vroot = res.job_dir / "versions"
    for k in (0, 1):
        info = probe_video(vroot / f"v{k}" / "preview.mp4")
        assert (info.width, info.height) == (540, 960) and info.has_audio
    from edit_engine.cliprender import render_key
    from edit_engine.prep import proxy_crf

    cached = {p.name for p in (vroot / "proxy-cache").glob("*.mp4")}
    # retitle changes no clip: v1 reused every v0 proxy, so the cache holds exactly one render per distinct clip
    # (two clips of the same source span share one; the Windows check's plan has such a pair)
    want = {f"r{render_key(c, res.plan, 540, 960, proxy_crf(0.5))}.mp4" for c in res.plan.clips}
    assert cached == want
    assert res.plan.texts[0].text == "Again"


def test_critique_loop_stops_when_revisions_change_nothing(tmp_path, kit, monkeypatch):
    from edit_engine import pipeline

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setattr(pipeline, "prep_all", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "render_plan", lambda plan, job_dir, out, **kw: _tiny_mp4(out))
    script = [{"scores": _scores(6), "verdict": "v", "revisions": [{"kind": "retitle", "title": "Mock"}]}]
    transport, calls = _fake_critic(script)
    monkeypatch.setattr(pipeline, "make_client", lambda: GeminiClient(
        None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=transport, retries=0))
    res = pipeline.make_edit([Path(kit["footage_dir"])], Path(kit["audio"]), style="corporate_dystopia", topic="x",
                             plan_only=True, critique_revisions=2)
    assert calls["critic"] == 1 and not (res.job_dir / "versions" / "v1").exists()
    assert "no effective change" in (res.job_dir / "versions" / "index.md").read_text()


def test_failed_preview_render_ends_the_loop_with_the_best_so_far(tmp_path, kit, monkeypatch):
    """A preview that will not render (found on a loaded machine: a Remotion frame-fetch timeout) must not
    fail the job: the loop stops and keeps the best version scored so far."""
    from edit_engine import pipeline
    from edit_engine.media import MediaError

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    n = {"renders": 0}

    def flaky_render(plan, job_dir, out, **kw):
        n["renders"] += 1
        if n["renders"] == 2:
            raise MediaError("Remotion render failed: delayRender() was called but not cleared")
        return _tiny_mp4(out)

    monkeypatch.setattr(pipeline, "prep_all", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "render_plan", flaky_render)
    script = [{"scores": _scores(6), "verdict": "v", "revisions": [{"kind": "retitle", "title": "Other"}]}]
    transport, calls = _fake_critic(script)
    monkeypatch.setattr(pipeline, "make_client", lambda: GeminiClient(
        None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=transport, retries=0))
    res = pipeline.make_edit([Path(kit["footage_dir"])], Path(kit["audio"]), style="corporate_dystopia", topic="x",
                             plan_only=True, critique_revisions=2)
    index = (res.job_dir / "versions" / "index.md").read_text()
    assert calls["critic"] == 1 and "| v0 (chosen) | 6" in index and "preview render failed" in index
    assert res.plan.texts[0].text != "Other"


def test_eval_runs_scenarios_and_reports(tmp_path, kit, monkeypatch):
    import shutil

    from edit_engine import evaluate

    assets = tmp_path / "assets"
    (assets / "real" / "footage").mkdir(parents=True)
    (assets / "real" / "music").mkdir(parents=True)
    for f in Path(kit["footage_dir"]).iterdir():
        shutil.copy(f, assets / "real" / "footage" / f.name)
    shutil.copy(kit["audio"], assets / "real" / "music" / "m.wav")
    monkeypatch.setenv("EDIT_ENGINE_ASSETS_DIR", str(assets))
    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    names = sorted(p.name for p in (assets / "real" / "footage").iterdir())
    monkeypatch.setattr(evaluate, "SCENARIOS", (
        evaluate.Scenario("synthetic", names, "m.wav", "Palantir", style="corporate_dystopia", what="smoke"),
        evaluate.Scenario("missing", ["nope.webm"], "m.wav", "x"),
    ))
    out = evaluate.run_eval(director="none", plan_only=True)
    rows = json.loads((out / "report.json").read_text())
    assert rows[0]["ok"] and rows[0]["stats"][0]["clips"] > 3 and rows[1]["error"].startswith("missing media")
    report = (out / "report.md").read_text()
    assert "| synthetic | signature |" in report and "ERROR" in report


@pytest.mark.gemini
def test_live_critic_on_a_tiny_preview(tmp_path, struct_setup):
    import os

    from edit_engine.ai.critic import critique
    from edit_engine.ai.gemini import make_client
    from edit_engine.planner import plan_edit

    if not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
        pytest.skip("GEMINI_API_KEY not set")
    a, w, st, segs, slots = struct_setup
    plan = plan_edit(a, w, segs, st, topic="lion dance")
    c = make_client(max_calls=1)
    out = critique(c, _tiny_mp4(tmp_path / "p.mp4", seconds=2.0).read_bytes(), plan, segs, st, "lion dance")
    assert c.usage.calls <= 1 and 0 <= out.scores.overall <= 10
    assert len(out.revisions) <= 4


def test_contact_sheet_tiles_one_frame_per_clip(tmp_path):
    """Caught on the real eval: ffmpeg 8 dropped -vsync and every sheet failed silently."""
    from types import SimpleNamespace

    from edit_engine.evaluate import contact_sheet

    video = _tiny_mp4(tmp_path / "v.mp4", seconds=1.0)
    clips = [SimpleNamespace(from_frame=f, duration_frames=10) for f in (0, 10, 20)]
    out = contact_sheet(video, SimpleNamespace(fps=30, clips=clips), tmp_path / "sheet.jpg", cols=3)
    assert out is not None and out.exists() and out.stat().st_size > 0

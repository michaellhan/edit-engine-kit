"""Reference edits -> presets, against synthetic reference edits with exact ground truth (synth.py):
cuts every N beats of their own music, white flashes on known cuts, one frame-repeat slow-motion shot, one
impact shake, and a known grade + letterbox. Gemini insight is exercised with a fake transport."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from edit_engine.ai.gemini import GeminiClient
from edit_engine.ai.storyboard import StoryboardResponse, make_storyboard
from edit_engine.audio import select_window
from edit_engine.planner import plan_slots
from edit_engine.reference import (
    ReferenceInsight,
    aggregate,
    analyze_reference,
    build_preset,
    preset_from_aggregate,
)
from edit_engine.styles import list_styles, load_style
from edit_engine.synth import make_reference_edit

FRAME = 1 / 30


@pytest.fixture(scope="module")
def refs(tmp_path_factory):
    """A: graded, 2 beats per cut, flashes, slow-mo + shake shots. A_raw: the same edit ungraded (the grade's
    only control: colour statistics depend on content). B: ungraded, 1 beat per cut, no effects."""
    root = tmp_path_factory.mktemp("refs")
    ta = make_reference_edit(root / "a.mp4", root / "a.wav")
    make_reference_edit(root / "a_raw.mp4", root / "a_raw.wav", graded=False, flash_every=0)
    tb = make_reference_edit(root / "b.mp4", root / "b.wav", beats_per_cut=1, graded=False, flash_every=0,
                             slowmo_shot=None, shake_shot=None, seed=9)
    return {"a": (root / "a.mp4", ta, analyze_reference(root / "a.mp4")),
            "a_raw": (root / "a_raw.mp4", None, analyze_reference(root / "a_raw.mp4")),
            "b": (root / "b.mp4", tb, analyze_reference(root / "b.mp4"))}


def _matched(found: list[float], truth: list[float], tol: float) -> int:
    return sum(1 for t in truth if any(abs(f - t) <= tol for f in found))


def test_cut_rhythm(refs):
    for key, bpc in (("a", 2), ("b", 1)):
        _, truth, m = refs[key]
        assert _matched(m.cuts, truth.cuts, FRAME + 1e-6) >= len(truth.cuts) - 1, (key, m.cuts)
        assert len(m.cuts) <= len(truth.cuts) + 1
        assert abs(m.tempo - 120) < 1.5
        assert m.beats_per_cut == pytest.approx(bpc, abs=0.15)
        assert m.on_beat >= 0.9 and m.on_offbeat <= 0.1


def test_effects(refs):
    _, ta, a = refs["a"]
    assert _matched(a.flash_times, ta.flashes, 2 * FRAME) == len(ta.flashes) and len(a.flash_times) == len(ta.flashes)
    assert len(a.shake_times) == 1 and ta.shake_shot[0] <= a.shake_times[0] < ta.shake_shot[1]
    slow_share = (ta.slowmo_shot[1] - ta.slowmo_shot[0]) / ta.duration
    assert a.slowmo_share == pytest.approx(slow_share, abs=0.03)
    _, _, b = refs["b"]  # bright and dark shots alternating every 15 frames are not flashes
    assert b.flash_times == [] and b.shake_times == [] and b.slowmo_share == 0.0


def test_grade(refs):
    a, raw = refs["a"][2], refs["a_raw"][2]
    assert a.letterbox == pytest.approx(0.1, abs=0.015) and raw.letterbox == 0.0
    assert a.saturation < 0.75 * raw.saturation  # eq=saturation=0.45
    assert a.lab_b > raw.lab_b + 0.8  # colorbalance warm: red up, blue down (b shift 1.1-1.7 over seeds)
    pa = preset_from_aggregate("a", aggregate([a]))
    praw = preset_from_aggregate("raw", aggregate([raw]))
    assert pa.grade.saturate <= praw.grade.saturate  # (synthetic sources are so colourful both clip at 1.8)


def test_presets_differ_as_the_references_do(refs):
    pa = preset_from_aggregate("ref_a", aggregate([refs["a"][2]]))
    pb = preset_from_aggregate("ref_b", aggregate([refs["b"][2]]))
    assert pa.cut.pacing["drop"].beats_per_cut == 2 and pb.cut.pacing["drop"].beats_per_cut == 1
    assert pa.cut.pacing["groove"].beats_per_cut == 2 and pb.cut.pacing["groove"].beats_per_cut == 1
    assert pa.impacts.flash_every_bars >= 1 and pb.impacts.flash_every_bars == 0
    assert pa.impacts.shake_sections == ["drop"] and pb.impacts.shake_sections == []
    assert pa.grade.letterbox == pytest.approx(0.1, abs=0.015) and pb.grade.letterbox == 0.0
    r, g, b = (int(pa.grade.tint[i : i + 2], 16) for i in (1, 3, 5))
    assert pa.grade.tintOpacity > 0 and r > b  # warm tint
    assert pa.motion.slowmo is None  # one slow-mo shot in 17 s is under the 15% threshold
    assert pa.reference["references"] == ["a.mp4"] and "path" not in pa.reference


def test_aggregate_takes_medians(refs):
    agg = aggregate([refs["a"][2], refs["b"][2], refs["b"][2]])
    assert agg["beats_per_cut"] == pytest.approx(1.0, abs=0.15)
    assert agg["letterbox"] == 0.0 and len(agg["references"]) == 3
    # letterbox is a look: kept only when most references have it, never averaged into a half-height bar
    assert aggregate([refs["a"][2], refs["a_raw"][2]])["letterbox"] == 0.0
    assert aggregate([refs["a"][2], refs["a"][2], refs["b"][2]])["letterbox"] == pytest.approx(0.1, abs=0.015)


def test_preset_round_trip_changes_the_plan(refs, tmp_path, monkeypatch, music_analysis):
    monkeypatch.setenv("EDIT_ENGINE_PRESETS_DIR", str(tmp_path / "presets"))
    for key in ("a", "b"):
        out = build_preset(f"learned_{key}", [refs[key][0]], tmp_path / "presets")
        assert json.loads(out.read_text())["name"] == f"learned_{key}"
    assert "learned_a" not in list_styles() and "learned_a" in list_styles(include_presets=True)
    w = select_window(music_analysis, target=12.0)
    spans = {}
    for key in ("a", "b"):
        slots = plan_slots(music_analysis, w, load_style(f"learned_{key}"))
        spans[key] = float(np.median([s.beats for s in slots if s.section in ("groove", "drop")] or [0]))
    assert spans["a"] == pytest.approx(2 * spans["b"], rel=0.25), spans


def test_gemini_insight_feeds_preset_and_storyboard(refs, tmp_path, music_analysis, segments):
    seen = []

    def transport(model, prompt, images, schema, temperature):
        seen.append((prompt, images, schema))
        if schema is ReferenceInsight:
            return ReferenceInsight(
                aesthetic="cold, desaturated, deliberate", narrative="slow reveal then a hard drop",
                typography="small spaced caps", composition="centred symmetry", grade="teal shadows",
                uppercase_text=False, font_family="Futura, sans-serif",
                instructions=["open on a lone figure", "hold the hero shot on the drop"],
            ).model_dump_json(), (10, 10)
        return StoryboardResponse(concept="c", slots=[]).model_dump_json(), (10, 10)

    c = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=transport)
    out = build_preset("insightful", [refs["a"][0], refs["b"][0]], tmp_path / "p", client=c)
    st = load_style(str(out))
    prompt, images, _ = seen[0]
    assert len(images) == 2 and "beats_per_cut" in prompt and str(refs["a"][0].parent) not in prompt
    assert "open on a lone figure" in st.instructions and "hero shot" in st.instructions
    assert st.text.fontFamily.startswith("Futura") and st.text.uppercase is False
    assert st.description.startswith("cold")

    w = select_window(music_analysis, target=12.0)
    slots = plan_slots(music_analysis, w, st)
    make_storyboard(c, slots, segments, st, music_analysis, w, "topic", instructions=st.instructions)
    assert "Creative instructions: open on a lone figure" in seen[-1][0]


def test_insight_failure_keeps_measured_preset(refs, tmp_path):
    def down(*_):
        raise ConnectionError("offline")

    c = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=down,
                     retries=0)
    st = load_style(str(build_preset("offline", [refs["a"][0]], tmp_path / "p", client=c)))
    assert st.instructions == "" and st.cut.pacing["drop"].beats_per_cut == 2


def test_pipeline_uses_preset_instructions(refs, tmp_path, kit, monkeypatch):
    from edit_engine import pipeline

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setenv("EDIT_ENGINE_PRESETS_DIR", str(tmp_path / "presets"))
    st = preset_from_aggregate("mine", aggregate([refs["a"][2]]))
    st.instructions = "never show faces"
    (tmp_path / "presets").mkdir()
    (tmp_path / "presets" / "mine.json").write_text(st.model_dump_json())
    prompts: list[str] = []
    monkeypatch.setattr(pipeline, "make_client", lambda: GeminiClient(
        None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=_storyboard_only(prompts), retries=0))
    res = pipeline.make_edit([Path(kit["footage_dir"])], Path(kit["audio"]), topic="x", style="mine", plan_only=True)
    assert res.plan.meta.style == "mine"
    assert any("Creative instructions: never show faces" in p for p in prompts)


def _storyboard_only(prompts: list[str]):
    """Transport that fails everything except the storyboard (tags and brief fall back to heuristics)."""

    def transport(model, prompt, images, schema, temperature):
        prompts.append(prompt)
        if schema is StoryboardResponse:
            return StoryboardResponse(concept="c", slots=[]).model_dump_json(), (1, 1)
        raise ConnectionError("not in this test")

    return transport

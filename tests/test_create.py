"""create.py: what every compiled design gets before its plan is written or rendered."""

from __future__ import annotations

from edit_engine.ai.design import EditDesign, Moment, ShotChoice
from tests.test_compiler import _inputs, _one_per_shot, _readable_copies


def test_a_compiled_design_has_the_build_under_its_drop(music_analysis, segments, tmp_path, monkeypatch):
    """compile_with_tracks levels the plan at its "drop" moment (droplift.guard; fake master). The footage
    passes (label plates, apexes, tracks, preflight, legible captions) are stubbed: they read real frames."""
    from edit_engine import captiondesign, create, preflight
    from tests.test_droplift import assert_lifted, fake_master

    segs = _readable_copies(segments)
    ids = _one_per_shot(segs)
    design = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="hook", intent="i", length_unit="bars", length=1,
               shots=[ShotChoice(segment_id=ids[0], beats=2), ShotChoice(segment_id=ids[1], beats=2)]),
        Moment(name="drop", intent="i", length_unit="bars", length=1,
               shots=[ShotChoice(segment_id=ids[2], beats=2), ShotChoice(segment_id=ids[3], beats=2)])])
    music = _inputs(music_analysis, segs, design).music
    lib = create.Library(segments=segs, usable=[s for s in segs if s.usable], soundbites={}, soundbite_options=[],
                         speaker_segments={})
    for name, stub in {"flag_label_plates": [], "voice_word_edges": [], "clip_apexes": {}, "clip_occlusions": {},
                       "locate_stars": None, "locate_subjects": None, "locate_action": None,
                       "_tracks_for": ({}, {})}.items():
        monkeypatch.setattr(create, name, lambda *a, _v=stub, **k: _v, raising=False)
    monkeypatch.setattr(create, "black_clip", lambda *a, **k: tmp_path / "black.mp4")
    monkeypatch.setattr(preflight, "check", lambda *a, **k: [])
    monkeypatch.setattr(captiondesign, "make_legible", lambda plan, cache: plan)
    built: list[dict[int, float]] = []
    compile_design = create.compile_design

    def compile_and_note(base):  # the gains each compile built, before anything levels them
        plan = compile_design(base)
        built.append({m.at_frame: m.gain_db for m in plan.audio.mix.music})
        return plan

    monkeypatch.setattr(create, "compile_design", compile_and_note)
    hook = round(4 * 60 / music_analysis.tempo * 30)  # one bar
    calls: list = []
    fake_master(monkeypatch, None, calls)
    plan = create.compile_with_tracks(design, lib, music, "corporate_dystopia", "t", tmp_path)
    drop = next(c.from_frame for c in plan.clips if c.section == "drop")
    assert abs(drop - hook) <= 1
    assert_lifted(plan, drop, built[-1])
    assert calls and all(c == tmp_path / "audio" for c in calls)

import numpy as np
import pytest

from edit_engine.audio import AudioAnalysis, Window, select_window
from edit_engine.planner import cut_points, plan_edit
from edit_engine.scenes import Segment
from edit_engine.styles import list_styles, load_style

FPS = 30


@pytest.fixture(scope="module")
def plan(music_analysis, segments):
    w = select_window(music_analysis)
    return plan_edit(music_analysis, w, segments, load_style("corporate_dystopia"), topic="Palantir", seed=3)


def test_timeline_is_contiguous_and_complete(plan):
    assert plan.clips[0].from_frame == 0
    for a, b in zip(plan.clips, plan.clips[1:], strict=False):
        assert a.from_frame + a.duration_frames == b.from_frame
    last = plan.clips[-1]
    assert last.from_frame + last.duration_frames == plan.duration_frames
    assert 15 * FPS <= plan.duration_frames <= 20 * FPS


def test_every_cut_is_on_a_beat(plan):
    beats = set(plan.beat_frames)
    assert all(c in beats for c in plan.cut_frames())


def test_cuts_track_true_beats_in_source_time(kit, plan):
    """Cut frames mapped back to music time must sit on ground-truth beats (+/- half a frame)."""
    gt = np.array(kit["audio_truth"]["beats"])
    for c in plan.cut_frames():
        t = plan.meta.window_start + c / FPS
        assert np.min(np.abs(gt - t)) <= 0.5 / FPS + 0.006


def test_min_clip_length(plan):
    min_f = int(np.ceil(load_style("corporate_dystopia").cut.min_clip_s * FPS))
    assert all(c.duration_frames >= min_f for c in plan.clips)


def test_no_immediate_segment_repeat(plan):
    ids = [c.source.segment_id for c in plan.clips]
    assert all(a != b for a, b in zip(ids, ids[1:], strict=False))


def test_deterministic_for_seed(music_analysis, segments):
    w = select_window(music_analysis)
    st = load_style("cultural_mashup")
    a = plan_edit(music_analysis, w, segments, st, seed=11).to_props()
    b = plan_edit(music_analysis, w, segments, st, seed=11).to_props()
    c = plan_edit(music_analysis, w, segments, st, seed=12).to_props()
    assert a == b
    assert [x["source"]["segmentId"] for x in a["clips"]] != [x["source"]["segmentId"] for x in c["clips"]]


def test_impacts_in_bounds_and_flashes_on_cuts(plan):
    cuts = set(plan.cut_frames())
    for imp in plan.impacts:
        assert 0 < imp.frame < plan.duration_frames
        if imp.kind == "flash":
            assert imp.frame in cuts
    assert any(i.kind == "flash" for i in plan.impacts)


def test_title_overlay_from_topic(plan):
    assert plan.texts and plan.texts[0].text == "Palantir"


@pytest.mark.parametrize("style", list_styles())
def test_all_styles_plan(music_analysis, segments, style):
    p = plan_edit(music_analysis, select_window(music_analysis), segments, load_style(style))
    assert len(p.clips) >= 5


def _flat_audio(tempo=120.0, duration=30.0, energy=0.2) -> AudioAnalysis:
    beats = [i * 60 / tempo for i in range(int(duration * tempo / 60))]
    return AudioAnalysis(
        path="x.wav", duration=duration, tempo=tempo, beats=beats, beat_strength=[1.0] * len(beats),
        downbeats=beats[::4], onsets=beats, onset_strength=[0.5] * len(beats),
        energy_times=[0.0, duration], energy=[energy, energy],
    )


def test_low_energy_holds_longer_than_high_energy():
    st = load_style("corporate_dystopia")
    w = Window(0.0, 16.0)
    low_cuts, _, _, _ = cut_points(_flat_audio(energy=0.2), w, st, FPS)
    high_cuts, _, _, _ = cut_points(_flat_audio(energy=0.95), w, st, FPS)
    assert len(high_cuts) > len(low_cuts)


def test_fast_tempo_respects_min_clip():
    st = load_style("cultural_mashup")
    cuts, _, _, _ = cut_points(_flat_audio(tempo=240, energy=0.95), Window(0.0, 16.0), st, FPS)
    gaps = np.diff(cuts)
    assert gaps.min() >= int(np.ceil(st.cut.min_clip_s * FPS))


def test_planner_handles_too_few_segments(music_analysis):
    one = [Segment(id="only#0.0", source="a.mp4", start=0, end=1.0, shot_index=0, motion=0.1, brightness=0.5)]
    p = plan_edit(music_analysis, select_window(music_analysis), one, load_style("china_cinematic"))
    assert all(c.source.segment_id == "only#0.0" for c in p.clips)


# ---- section-aware planning on the structured synthetic track


@pytest.fixture(scope="module")
def struct_plans(structured, segments):
    from edit_engine.audio import select_window
    from edit_engine.planner import plan_edit
    from edit_engine.styles import load_style

    _, a = structured
    w = select_window(a)
    return a, w, {s: plan_edit(a, w, segments, load_style(s)) for s in
                  ("corporate_dystopia", "china_cinematic", "cultural_mashup")}


def test_window_hooks_into_the_drop(struct_plans):
    a, w, _ = struct_plans
    drops = [d for d in a.music.drops if w.start <= d < w.end]
    assert drops and 1.0 <= drops[0] - w.start <= 7.0
    assert min(abs(d - w.start) for d in a.downbeats) < 1e-3


def test_not_every_beat_is_a_cut_and_styles_differ(struct_plans):
    _, _, plans = struct_plans
    n = {k: len(p.clips) for k, p in plans.items()}
    beats = len(plans["corporate_dystopia"].beat_frames)
    assert n["corporate_dystopia"] < 0.8 * beats
    assert n["china_cinematic"] < n["corporate_dystopia"] < n["cultural_mashup"]


def test_phrase_lines_and_drop_are_cuts_with_hero_hold(struct_plans):
    a, w, plans = struct_plans
    p = plans["corporate_dystopia"]
    cuts = [c.from_frame for c in p.clips]
    for t in a.music.phrases:
        if w.start + 0.5 < t < w.end - 0.5:
            assert min(abs(c - round((t - w.start) * 30)) for c in cuts) <= 1
    drop_f = round((a.music.drops[0] - w.start) * 30)
    hero = next(c for c in p.clips if abs(c.from_frame - drop_f) <= 1)
    assert hero.section == "drop"
    assert hero.duration_frames >= 3.5 * 30 * 60 / a.tempo  # hold_first = 4 beats
    kinds = {i.kind for i in p.impacts if abs(i.frame - drop_f) <= 1}
    assert {"flash", "punch"} <= kinds


def test_effects_respect_sections_and_budget(struct_plans):
    _, _, plans = struct_plans
    for p in plans.values():
        section_at = {f: c.section for c in p.clips for f in range(c.from_frame, c.from_frame + c.duration_frames)}
        for imp in p.impacts:
            if imp.kind == "shake":
                assert section_at[imp.frame] == "drop"
        assert len(p.impacts) / (p.duration_frames / 30) <= 1.2
    assert not any(i.kind == "shake" for i in plans["china_cinematic"].impacts)

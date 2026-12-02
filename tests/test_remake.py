"""remake.py: the reference's timing is kept exactly; picks are validated; the audio follows the spec."""

from __future__ import annotations

from pathlib import Path

import pytest

from edit_engine.remake import (
    AudioSpec,
    IntroSpec,
    RemakeSpec,
    SpeechPiece,
    Template,
    audio_mix,
    grade_filter,
    load_template,
    pick_shots,
    shot_extents,
    timeline,
)
from edit_engine.scenes import Segment
from edit_engine.styles import load_style


def _tpl() -> Template:
    return Template.model_validate({
        "name": "t", "pivot": 100, "drop": 130, "end": 220, "style": "rumbling",
        "slots": [{"from": 100, "world": "cold", "fx": ["flash_in"]}, {"from": 130, "world": "warm"},
                  {"from": 160, "world": "warm"}, {"from": 200, "world": "black"}]})


def _spec(mode: str = "song") -> RemakeSpec:
    return RemakeSpec(intro=IntroSpec(path="intro.mp4", start=10.0, end=15.0, isolate=False),
                      audio=AudioSpec(mode=mode, path="song.wav", song_at_pivot=20.0,
                                      speech=[SpeechPiece(path="v.wav", start=1.0, end=4.0, at=0.5, isolate=False)]))


def test_bundled_template_is_ordered_and_ends_in_black():
    t = load_template("rumbling")
    froms = [s.from_ for s in t.slots]
    assert froms == sorted(froms) and froms[0] == t.pivot and t.pivot < t.drop < t.end
    assert t.slots[-1].world == "black"
    assert all(s.world in ("warm", "cold", "mono", "black") for s in t.slots)


def test_timeline_keeps_slot_lengths_after_the_intro():
    t = _tpl()
    ts = timeline(t, 150)
    assert [x.at for x in ts] == [150, 180, 210, 250]
    assert [x.n for x in ts] == [30, 30, 40, 20]


def test_song_mode_starts_the_song_so_the_pivot_lines_up():
    t, spec = _tpl(), _spec()
    mix, path = audio_mix(t, spec, 150, 270, load_style("rumbling"))
    m = mix.music[0]
    assert path == "song.wav" and m.at_frame == 0
    assert abs(m.src_start - (20.0 - 5.0)) < 1e-6  # 150 frames of intro before the song's pivot second
    speech = mix.dialogue[1]
    assert speech.at_frame == 150 + 15 and speech.src_start == 1.0


def test_song_mode_with_a_long_intro_delays_the_song_instead_of_a_negative_start():
    t, spec = _tpl(), _spec()
    spec.audio.song_at_pivot = 2.0
    mix, _ = audio_mix(t, spec, 150, 270, load_style("rumbling"))
    assert mix.music[0].src_start == 0.0 and mix.music[0].at_frame == 90


def test_reference_mode_plays_the_reference_from_its_pivot_after_the_intro():
    t, spec = _tpl(), _spec("reference")
    mix, _ = audio_mix(t, spec, 150, 270, load_style("rumbling"))
    m = mix.music[0]
    assert m.at_frame == 150 and abs(m.src_start - 100 / 30) < 1e-3
    assert len(mix.dialogue) == 1 and mix.dialogue[0].duck_db == 0.0


def _seg(i: int, src: str = "a.mp4", shot: int | None = None) -> Segment:
    return Segment(id=f"s{i}", source=src, start=i * 1.0, end=i * 1.0 + 0.9, shot_index=i if shot is None else shot)


def test_picks_without_gemini_are_unique_shots_and_skip_black_slots():
    t = _tpl()
    slots = timeline(t, 150)
    cands = [_seg(0), _seg(1, shot=0), _seg(2), _seg(3)]
    picks, _ = pick_shots(slots, cands, _spec(), t, None, Path("/tmp"), 30)
    assert set(picks) == {0, 1, 2}  # slot 3 is black
    shots = [(p.source, p.shot_index) for p in picks.values()]
    assert len(shots) == len(set(shots))


def test_shot_extents_cover_the_whole_camera_shot():
    segs = [Segment(id="x0", source="a", start=1.0, end=3.0, shot_index=4),
            Segment(id="x1", source="a", start=3.0, end=5.5, shot_index=4)]
    assert shot_extents(segs) == {"x0": (1.0, 5.5), "x1": (1.0, 5.5)}


def test_grade_filters_add_bloom_except_none():
    assert "gblur" in grade_filter("warm") and "gblur" in grade_filter("cold")
    assert grade_filter("none") == "null"


def test_retime_keeps_pivot_drop_end_and_moves_cuts_onto_the_new_songs_beats():
    from edit_engine.remake import retime, song_at_pivot_for
    t = _tpl()  # pivot 100, drop 130, end 220; cuts at 160, 200
    sap = song_at_pivot_for(t, 40.0)
    assert abs(sap - (40.0 - 1.0)) < 1e-9
    # song second of frame f = sap + (f - 100)/30: 160 -> 41.0, 200 -> 42.333
    beats = [39.5, 40.0, 41.1, 42.2, 43.0]
    r, moved = retime(t, beats, sap)
    froms = [s.from_ for s in r.slots]
    assert froms[0] == 100 and froms[1] == 130 and r.end == 220
    assert froms[2] == 163 and froms[3] == 196 and moved == 2
    far, moved = retime(t, [10.0, 80.0], sap)
    assert [s.from_ for s in far.slots] == [100, 130, 160, 200] and moved == 0


def test_a_pick_too_short_for_its_slot_is_replaced_by_a_shot_that_fits():
    t = Template.model_validate({"name": "t", "pivot": 100, "drop": 130, "end": 300, "style": "rumbling",
                                 "slots": [{"from": 100, "world": "warm"}, {"from": 160, "world": "warm"}]})
    slots = timeline(t, 0)  # slot 0: 2.0 s, slot 1: 4.67 s
    short, long_ = _seg(0), Segment(id="L", source="a.mp4", start=10.0, end=14.0, shot_index=9)
    mid = Segment(id="M", source="a.mp4", start=20.0, end=21.5, shot_index=8)

    class Client:
        available = True

        def generate(self, role, prompt, schema, **kw):
            assert "1: 0.9, 2: 4.0" in prompt  # shot lengths are given to the picker
            return schema(picks=[{"slot": 0, "tile": 3}, {"slot": 1, "tile": 1}])

    picks, notes = pick_shots(slots, [short, long_, mid], _spec(), t, Client(), Path("/tmp"), 30,
                              shot_extents([short, long_, mid]))
    assert picks[0].id == "M" and picks[1].id == "L"  # 0.9 s cannot fill 4.67 s even at 0.55x
    assert any("slot 1: s0 is a 0.90s shot" in n for n in notes)


def test_crops_match_the_original_file_name_not_the_mezzanine():
    from edit_engine.remake import crops_for
    spec = _spec()
    spec.crops = {"rumbling_crunchyroll_*": [151, 110, 1618, 910]}
    got = crops_for(["/m/abc.mp4", "/f/pv_x.mp4"], spec, {"/m/abc.mp4": "/f/rumbling_crunchyroll_freedom.mp4"})
    assert got == {"/m/abc.mp4": [151, 110, 1618, 910]}


def test_exclude_with_a_time_range_drops_only_that_part_of_the_file():
    from edit_engine.remake import candidates
    spec = _spec()
    spec.exclude = ["a.mp4@1.5-3.2"]
    got = [s.id for s in candidates([_seg(0), _seg(1), _seg(2), _seg(3), _seg(4)], spec, {})]
    assert set(got) == {"s0", "s4"}  # s1 (1.0-1.9), s2, s3 (3.0-3.9) overlap


def test_a_speech_piece_can_leave_the_song_unducked():
    t, spec = _tpl(), _spec()
    spec.audio.speech[0].duck_db = 0.0
    mix, _ = audio_mix(t, spec, 150, 270, load_style("rumbling"))
    assert mix.dialogue[0].duck_db == spec.audio.duck_db and mix.dialogue[1].duck_db == 0.0


def test_in_point_slows_the_shot_before_reaching_back_into_it():
    from edit_engine.remake import MIN_SPEED, in_point
    assert in_point(5.0, 0.0, 8.0, 2.0) == (5.0, 1.0)  # fits from where the picker looked
    t0, sp = in_point(5.0, 0.0, 7.0, 3.0)  # 2 s left for 3 s: slowed, not moved back into the shot
    assert t0 == 5.0 and abs(sp - 2 / 3) < 1e-9
    t0, sp = in_point(5.0, 0.0, 6.0, 4.0)  # 1 s left: even 0.55x needs 2.2 s, so move back
    assert abs(t0 - (6.0 - 4.0 * MIN_SPEED)) < 1e-9 and sp == MIN_SPEED


def test_lit_start_skips_a_fade_in_from_black(tmp_path):
    import cv2
    import numpy as np
    p = str(tmp_path / "fade.mp4")
    w = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 30, (64, 36))
    for i in range(60):  # 2 s: black -> white over the first second, then white
        w.write(np.full((36, 64, 3), min(255, int(i / 30 * 255)), np.uint8))
    w.release()
    from edit_engine.remake import lit_start
    t = lit_start(p, 0.0, 1.5)
    assert 0.4 <= t <= 0.7


def test_intro_pieces_split_at_camera_cuts_with_each_shots_subject():
    from edit_engine.remake import intro_shots
    segs = [Segment(id="a", source="i.mp4", start=0.0, end=2.0, shot_index=0, subject_x=0.2),
            Segment(id="b", source="i.mp4", start=2.0, end=3.0, shot_index=0, subject_x=0.4),
            Segment(id="c", source="i.mp4", start=3.0, end=6.0, shot_index=1, subject_x=0.8)]
    got = intro_shots(1.0, 5.0, 120, 30, segs)
    assert [k for _t, k, _x, _y in got] == [60, 60]  # 1-3 s, then 3-5 s; frames add up to the piece
    assert got[0][0] == 1.0 and got[1][0] == 3.0
    assert abs(got[0][2] - 0.3) < 1e-9 and got[1][2] == 0.8  # overlap-weighted subject per shot
    assert intro_shots(1.0, 5.0, 120, 30, []) == [(1.0, 120, 0.5, 0.5)]


def test_intro_focus_overrides_the_detected_subject_by_shot_time():
    intro = IntroSpec(path="i.mp4", start=0.0, end=10.0, focus=[[2.0, 4.0, 0.27]])
    assert intro.focus_x(2.5, 3.5, 0.5) == 0.27 and intro.focus_x(5.0, 6.0, 0.5) == 0.5


def test_intro_is_one_clip():
    """User rule 2026-11-29: never two talking intro clips back to back; spans of one file are one clip."""
    from edit_engine.remake import check_one_intro

    one = IntroSpec(path="intro.mp4", start=0.0, end=4.0, spans=[[0.0, 1.5], [2.0, 4.0]])
    check_one_intro(RemakeSpec(intro=one, audio=AudioSpec(path="song.wav")))
    two = IntroSpec(path="intro.mp4", start=0.0, end=4.0, spans=[[0.0, 1.5], [5.0, 7.0, "other.mp4"]])
    with pytest.raises(ValueError, match="back to back"):
        check_one_intro(RemakeSpec(intro=two, audio=AudioSpec(path="song.wav")))


def test_a_remake_plan_has_the_build_under_the_templates_drop(kit, tmp_path, monkeypatch):
    """build_plan levels the plan at the template's drop (droplift.guard; fake master). Grading and the fade-in
    probe are stubbed: they read real frames."""
    import edit_engine.remake as remake
    from tests.test_droplift import assert_lifted, fake_master

    video, song = str(Path(kit["footage_dir"]) / "dance.mp4"), kit["audio"]
    monkeypatch.setattr(remake, "graded_extract", lambda src, t0, *a, **k: (src, t0))
    monkeypatch.setattr(remake, "lit_start", lambda src, start, *a, **k: start)
    spec = RemakeSpec(intro=IntroSpec(path=video, start=0.0, end=2.0, isolate=False, audio_path=song),
                      audio=AudioSpec(mode="reference", path=song))
    picks = {i: Segment(id=f"s{i}", source=video, start=i * 1.5, end=i * 1.5 + 1.4, shot_index=i) for i in range(3)}
    calls: list = []
    fake_master(monkeypatch, 90, calls)
    plan = remake.build_plan(_tpl(), spec, {}, picks, {}, tmp_path, tmp_path / "black.mp4", [])
    # the intro (60 f), then the reference from its pivot: its drop 30 f after the pivot
    assert next(c.from_frame for c in plan.clips if c.section == "drop") == 90
    assert_lifted(plan, 90, {60: 0.0})
    intro = plan.audio.mix.dialogue[0]  # the talking intro is the build here: lowered with the music
    assert intro.at_frame == 0 and abs(intro.gain_db - plan.audio.mix.music[0].gain_db) < 1e-6 < -intro.gain_db
    assert calls and all(c == tmp_path / "audio" for c in calls)

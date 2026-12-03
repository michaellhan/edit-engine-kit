"""story.retime_at: voiceover / bait times written against the story shots' written lengths follow the shots
when word edges and the landing's settle change those lengths (spec.retime)."""
import pytest

from edit_engine.story import StorySpec, retime_at

# the-northman (2026-12-03): bait shot 7.5 s, the vow on black written 202.60-207.70 (5.10 s) but placed
# 202.48-208.03 (167 frames, 0.12 s of source added in front), then one beat of black (0.513 s, 15 frames)
WRITTEN = [7.5, 5.1, 0.5128]
PLACED = [(0, 225, 0.0), (225, 167, 0.12), (392, 15, 0.0)]


def test_past_the_story_keeps_its_offset_from_the_story_end():
    # the voiceover written at montage beat 41 (13.1128 + 21.019) lands on beat 41 of the placed story (407 f)
    assert retime_at(34.132, WRITTEN, PLACED) == pytest.approx(407 / 30 + 21.0192, abs=1e-3)


def test_a_cue_written_at_a_shot_start_moves_with_that_shot():
    # the song's breath written at the start of the black beat (7.5 + 5.1) still ends on the drop
    assert retime_at(12.6, WRITTEN, PLACED) == pytest.approx(392 / 30, abs=1e-6)
    assert retime_at(0.0, WRITTEN, PLACED) == 0.0


def test_inside_a_talking_shot_it_stays_on_the_same_moment_of_the_source():
    # 1.5 s into the written vow = source 204.10, which plays 1.62 s into the placed shot (it starts at 202.48)
    assert retime_at(9.0, WRITTEN, PLACED) == pytest.approx(7.5 + 1.5 + 0.12, abs=1e-6)


def test_clamped_to_the_shot_and_unchanged_without_a_matching_story():
    assert retime_at(1.8, [2.0], [(0, 45, 0.0)]) == pytest.approx(1.5)
    assert retime_at(5.0, [2.0, 1.0], [(0, 60, 0.0)]) == 5.0
    assert retime_at(5.0, [], []) == 5.0


def test_off_by_default():
    spec = {"name": "x", "topic": "x", "style": "switch_up", "song": {"path": "x.wav"}}
    assert StorySpec.model_validate(spec).retime is False

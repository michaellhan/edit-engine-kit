"""Treatment chant: beat-grid placement ending on the drop, subdivisions, silent holds, cut avoidance (offline)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from edit_engine import taste
from edit_engine.story import FPS
from edit_engine.treatment import (
    Chant,
    Hit,
    HitSlot,
    Step,
    Treatment,
    beat_time,
    chant_slots,
    drop_index,
    keep_in_shot,
)

BEATS = [0.25 + 0.5 * i for i in range(80)]  # 120 bpm
DROP = BEATS[40]  # 20.25 s


def _chant(steps):
    return Chant(src="a.mp4", hits={"a": Hit(start=10.0, end=11.0, text="a"), "b": Hit(start=20.0, end=20.3),
                                    "c": Hit(start=30.0, end=30.3)}, steps=steps, lead=0.04)


def test_beat_time_interpolates_and_extrapolates():
    assert beat_time(BEATS, 2) == 1.25
    assert beat_time(BEATS, 2.5) == pytest.approx(1.5)
    assert beat_time(BEATS, -1) == pytest.approx(-0.25)
    assert beat_time(BEATS, 80) == pytest.approx(BEATS[-1] + 0.5)


def test_drop_must_be_on_a_beat():
    assert drop_index(BEATS, 20.3) == 40
    with pytest.raises(ValueError):
        drop_index(BEATS, 20.5)


def test_chant_ends_on_the_drop_with_subdivisions_and_a_silent_hold():
    steps = [Step(beats=4, say=["a"]), Step(beats=2, every=0.5, say=["b", "c"], zoom=(1.2, 1.5), text=True),
             Step(beats=2, audio=False, speed=0.5, music=False, zoom=(1.5, 1.8))]
    slots, _notes = chant_slots(_chant(steps), Path("/p"), BEATS, DROP, onset=lambda src, t: t)
    assert sum(s.frames for s in slots) == 8 * 0.5 * FPS  # 8 beats at 120 bpm, counted back from the drop
    assert slots[0].frames == 60 and slots[-1].frames == 30
    assert sum(s.frames for s in slots[1:5]) == 30 and {s.frames for s in slots[1:5]} <= {7, 8}  # 1/8 notes
    assert [s.name for s in slots] == ["a", "b", "c", "b", "c", "c"]
    assert slots[0].start == pytest.approx(10.0 - 0.04)
    assert [s.zoom for s in slots[1:5]] == [1.2, 1.3, 1.4, 1.5]
    hold = slots[-1]
    assert not hold.audio and not hold.music and not hold.text
    assert hold.start == pytest.approx(slots[-2].start + slots[-2].frames / FPS, abs=1e-4)  # continues the last hit picture
    assert (hold.zoom, hold.zoom_to) == (1.5, 1.8)  # one held shot pushes in


def test_a_hit_never_runs_into_the_next_camera_shot():
    hit = Hit(start=44.5, end=45.15)
    s = HitSlot("x", hit, Path("a.mp4"), 44.46, 29, 0, True, 1.0, False, False, True, 1.0, 1.0, voice_start=44.46)
    notes: list[str] = []
    keep_in_shot(s, [45.42], notes)
    assert s.start + s.frames / FPS * s.speed < 45.42 and s.speed >= 0.75 and s.voice_start == 44.46
    far = HitSlot("y", hit, Path("a.mp4"), 44.46, 29, 0, True, 1.0, False, False, True, 1.0, 1.0)
    keep_in_shot(far, [44.6], notes)
    assert far.start + 29 / FPS <= 44.6 and far.speed == 1.0
    assert len(notes) == 2


def test_treatment_needs_a_premise_and_passes_the_spec_check():
    raw = {"name": "x", "topic": "t", "style": "ai", "song": {"path": "s.wav", "drop": 20.25},
           "premise": {"idea": "i", "why": "his own line", "setup": "s", "turn": "t", "payoff": "p"},
           "chant": {"src": "a.mp4", "hits": {"a": {"start": 1, "end": 2}}, "steps": [{"beats": 4, "say": ["a"]}]}}
    t = Treatment.model_validate(raw)
    assert t.chant.steps[0].beats == 4
    assert taste.check_spec(raw) == []
    with pytest.raises(ValidationError):
        Treatment.model_validate({k: v for k, v in raw.items() if k != "premise"})

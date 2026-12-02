"""Music structure on a synthetic track with ground truth (mechanics; real-music checks live in
docs/VALIDATION.md). The track is four-on-the-floor with equal kicks and a 2-beat pickup, so the bar phase
must come from harmony/bass/crash cues, not from "loudest kick" or "first beat"."""

import numpy as np
import pytest

from edit_engine.audio import analyze_audio


def test_downbeats(structured):
    truth, a = structured
    det, gt = np.array(a.downbeats), np.array(truth.downbeats)
    recall = np.mean([np.min(np.abs(det - g)) < 0.04 for g in gt])
    precision = np.mean([np.min(np.abs(gt - d)) < 0.04 for d in det])
    assert recall >= 0.95 and precision >= 0.95


def test_sections_labels_and_boundaries(structured):
    truth, a = structured
    secs = a.music.sections
    assert [s.label for s in secs] == [s["label"] for s in truth.sections]
    for s, t in zip(secs, truth.sections, strict=True):
        assert s.start == pytest.approx(t["start"], abs=0.1)


def test_drops_and_builds(structured):
    truth, a = structured
    m = a.music
    assert len(m.drops) == len(truth.drops)
    for d, t in zip(m.drops, truth.drops, strict=True):
        assert d == pytest.approx(t, abs=0.08)
    truth_builds = [(s["start"], s["end"]) for s in truth.sections if s["label"] == "build"]
    assert len(m.builds) == len(truth_builds)
    for (s0, e0), (s1, e1) in zip(m.builds, truth_builds, strict=True):
        overlap = max(0.0, min(e0, e1) - max(s0, s1))
        assert overlap >= 0.5 * (e1 - s1)


def test_phrases_cover_section_starts(structured):
    truth, a = structured
    ph = np.array(a.music.phrases)
    for s in truth.sections:
        assert np.min(np.abs(ph - s["start"])) < 0.05


def test_energy_and_subdivision_per_section(structured):
    _, a = structured
    m = a.music

    def major(label):
        sec = next(s for s in m.sections if s.label == label)
        sub = m.beat_subdivision[sec.start_beat : sec.end_beat]
        return max(set(sub), key=sub.count), sec.energy

    drop_sub, drop_e = major("drop")
    bd_sub, bd_e = major("breakdown")
    assert drop_sub == 4 and bd_sub == 2
    assert drop_e > 0.8 and bd_e < 0.3


def test_uniform_loop_has_no_drop(tmp_path):
    from edit_engine.synth import make_audio

    make_audio(tmp_path / "loop.wav", bars=16, intro_bars=0)
    assert analyze_audio(tmp_path / "loop.wav").music.drops == []

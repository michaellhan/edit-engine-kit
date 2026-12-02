"""Footage QC against synthetic clips with exactly one known defect each (synth.make_qc_videos).

These prove the detectors fire on the intended defect and stay quiet on the others. How they behave on
real footage is recorded separately in docs/VALIDATION.md."""

from __future__ import annotations

from pathlib import Path

import pytest

from edit_engine import qc
from edit_engine.prep import crop_box
from edit_engine.scenes import Segment, detect_shots, segment_shots
from edit_engine.synth import make_qc_videos
from edit_engine.visual import annotate_segments

DEFECT_FLAGS = {"blank", "blurry", "low_contrast", "text", "watermark", "duplicate"}


@pytest.fixture(scope="session")
def qc_clips(tmp_path_factory) -> dict[str, Path]:
    return make_qc_videos(tmp_path_factory.mktemp("qc"))


def _annotate(*paths: Path) -> list[Segment]:
    segs: list[Segment] = []
    for p in paths:
        segs += segment_shots(detect_shots(p))
    return annotate_segments(segs)


@pytest.fixture(scope="session")
def alone(qc_clips) -> dict[str, list[Segment]]:
    """Each clip analysed on its own (so shared synthetic content cannot cause duplicate flags)."""
    return {k: _annotate(p) for k, p in qc_clips.items()}


def flags_of(segs: list[Segment]) -> set[str]:
    return {f for s in segs for f in s.flags}


@pytest.mark.parametrize("name", ["clean", "wide"])
def test_controls_have_no_defect_flags(alone, name):
    assert not flags_of(alone[name]) & DEFECT_FLAGS
    assert all(s.usable and s.quality == 1.0 for s in alone[name])


@pytest.mark.parametrize(
    ("name", "flag"),
    [("black", "blank"), ("blurry", "blurry"), ("lowcontrast", "low_contrast"), ("subtitles", "text"),
     ("watermark", "watermark")],
)
def test_defect_is_flagged(alone, name, flag):
    segs = alone[name]
    assert all(flag in s.flags for s in segs), [(s.id, s.flags) for s in segs]
    # No unrelated defect (the synthetic subtitle background is a smooth gradient, hence low_contrast).
    allowed = {flag, "low_contrast"} if name == "subtitles" else {flag}
    assert flags_of(segs) & DEFECT_FLAGS <= allowed


def test_blank_is_hard_and_soft_flags_only_lower_quality(alone):
    assert not any(s.usable for s in alone["black"])
    for name in ("blurry", "lowcontrast", "subtitles", "watermark"):
        assert all(s.usable and s.quality < 1.0 for s in alone[name])


def test_watermark_box_is_top_right(alone):
    boxes = {tuple(b) for s in alone["watermark"] for b in s.overlay_boxes}
    assert len(boxes) == 1
    x0, y0, x1, y1 = boxes.pop()
    # Logo drawn at x 1500-1860, y 50-170 of 1920x1080 (the text inside it is narrower).
    assert 0.75 < x0 < x1 < 0.98 and 0.02 < y0 < y1 < 0.2
    # The persistent logo is not double-counted as captions.
    assert all(s.text_ratio == 0 for s in alone["watermark"])


def test_subtitle_boxes_are_in_lower_band(alone):
    boxes = [b for s in alone["subtitles"] for b in s.text_boxes]
    assert boxes and all(b[1] > 0.7 for b in boxes)


def test_duplicate_reencode_is_found_and_original_kept(qc_clips):
    segs = _annotate(qc_clips["dup_a"], qc_clips["dup_b"], qc_clips["clean"])
    by_src = {Path(s.source).stem: [] for s in segs}
    for s in segs:
        by_src[Path(s.source).stem].append(s)
    assert all("duplicate" in s.flags and s.duplicate_of.startswith("dup_a") for s in by_src["dup_b"])
    assert not any("duplicate" in s.flags for s in by_src["dup_a"] + by_src["clean"])


def test_mark_duplicates_is_idempotent(qc_clips):
    segs = _annotate(qc_clips["dup_a"], qc_clips["dup_b"])
    before = [(s.id, s.flags, s.duplicate_of) for s in segs]
    qc.mark_duplicates(segs)
    assert [(s.id, s.flags, s.duplicate_of) for s in segs] == before


def test_hidden_dissolve_is_split(alone):
    segs = alone["dissolve"]
    # The 0.6 s dissolve starts at 2.2 s; the shot detector misses it, QC must split there.
    cut_points = [s.end for s in segs if "split" in s.flags and "short" not in s.flags]
    assert any(2.0 <= t <= 2.5 for t in cut_points), [(s.start, s.end, s.flags) for s in segs]
    long_pieces = [s for s in segs if s.usable]
    assert all(not (s.start < 2.3 < s.end) for s in long_pieces)


def test_usable_segments_falls_back_to_best_non_blank():
    segs = [Segment(id=f"s{i}", source="a.mp4", shot_index=i, start=0, end=2, flags=["duplicate"], quality=0.5 + i / 10)
            for i in range(4)]
    segs.append(Segment(id="b", source="a.mp4", shot_index=9, start=0, end=2, flags=["blank"]))
    chosen = qc.usable_segments(segs, min_count=3)
    assert [s.id for s in chosen] == ["s3", "s2", "s1"]


def test_crop_steers_off_logo_but_not_off_subject():
    # Subject on the right; a logo in the top-right corner overlaps the subject-centred crop.
    w0, _, x0, _ = crop_box(1920, 1080, 1080, 1920, 0.85, 0.5)
    w1, _, x1, _ = crop_box(1920, 1080, 1080, 1920, 0.85, 0.5, [[0.81, 0.05, 0.94, 0.15]])
    overlap = lambda x: max(0, min(x + w0, 0.94 * 1920) - max(x, 0.81 * 1920))  # noqa: E731
    assert overlap(x1) <= 0.5 * overlap(x0) and abs(x1 - x0) <= w0 / 3
    # A full-width caption cannot be avoided: the crop stays on the subject.
    assert crop_box(1920, 1080, 1080, 1920, 0.5, 0.5, [[0.1, 0.85, 0.9, 0.95]]) == crop_box(1920, 1080, 1080, 1920, 0.5, 0.5)


def test_mark_dark_penalises_near_black_segments_once():
    from edit_engine.qc import mark_dark
    from edit_engine.scenes import Segment

    dark = Segment(id="d", source="x", start=0, end=1, shot_index=0, brightness=0.05, quality=1.0)
    lit = Segment(id="l", source="x", start=1, end=2, shot_index=1, brightness=0.4, quality=1.0)
    mark_dark([dark, lit])
    mark_dark([dark, lit])  # idempotent
    assert "dark" in dark.flags and dark.quality == 0.6
    assert "dark" not in lit.flags and lit.quality == 1.0


def test_readability_classes():
    from edit_engine.qc import min_read_seconds, read_class, readability

    jet = Segment(id="jet", source="a", start=0, end=2, shot_index=0, brightness=0.5,
                  tags={"shot_type": "close", "subjects": ["F-35"], "visual_impact": 0.8,
                        "subject_box": [0.2, 0.2, 0.8, 0.7], "source": "gemini"})
    murk = Segment(id="murk", source="a", start=2, end=4, shot_index=1, brightness=0.1, flags=["dark"],
                   tags={"shot_type": "wide", "subjects": ["coast", "fog", "cliffs"], "visual_impact": 0.4})
    assert read_class(readability(jet)) == "instant"
    assert read_class(readability(murk)) == "busy"
    assert readability(jet, fit_blur=True) < readability(jet)
    beat = 0.6
    assert min_read_seconds("instant", beat) == 0.5 * beat  # a half-beat hit is enough for an obvious shot
    assert min_read_seconds("busy", beat) == 2 * beat  # busy shots need two beats or more


def test_hard_to_read_hides_busy_and_night_sensor_footage():
    base = dict(source="a.mp4", start=0.0, end=2.0, shot_index=0, brightness=0.5, sharpness=100.0)
    clear = {"shot_type": "close", "subjects": ["jet"], "visual_impact": 0.8, "source": "gemini",
             "description": "a jet banks over the sea"}
    seg = Segment(id="a#0", **base, tags=clear)
    assert not qc.hard_to_read(seg)
    seg.tags = {**clear, "description": "soldiers patrol under night vision"}
    assert qc.hard_to_read(seg)
    seg.tags = {**clear, "description": "thermal drone feed outlines people"}
    assert qc.hard_to_read(seg)
    seg.tags = {"shot_type": "extreme_wide", "subjects": ["a", "b", "c", "d"], "visual_impact": 0.2,
                "source": "gemini", "description": "a crowded hangar"}
    assert qc.hard_to_read(seg)


def test_night_sources_flag_a_source_shot_through_night_vision():
    base = dict(start=0.0, end=2.0, shot_index=0, brightness=0.5, sharpness=100.0)
    tag = {"shot_type": "medium", "source": "gemini"}
    segs = [Segment(id=f"n#{i}", source="night.mp4", **base,
                    tags={**tag, "description": "troops board a helicopter" + (" under night vision" if i else "")})
            for i in range(3)]
    segs += [Segment(id=f"d#{i}", source="day.mp4", **base,
                     tags={**tag, "description": "a jet" + (" seen in thermal" if i == 0 else "")}) for i in range(4)]
    assert qc.night_sources(segs) == {"night.mp4"}  # one thermal window doesn't condemn a whole source


def test_dim_footage_is_never_instant_and_very_dim_is_hidden():
    tags = {"shot_type": "close", "subjects": ["rotor"], "visual_impact": 0.9, "source": "gemini",
            "description": "a green light streak sweeps a rotor"}
    seg = Segment(id="d#0", source="a.mp4", start=0.0, end=2.0, shot_index=0, brightness=0.5, sharpness=150.0,
                  tags=tags)
    assert qc.read_class(qc.readability(seg)) == "instant" and not qc.hard_to_read(seg)
    seg.brightness = 0.2
    assert qc.read_class(qc.readability(seg)) != "instant"
    seg.brightness = 0.15
    assert qc.hard_to_read(seg)


def test_a_burned_caption_runs_on_into_the_next_window_of_its_shot():
    """Chess: Gemini named "World Champion Gukesh D arrives for Game 3" on the first two windows of an arrival
    clip, not the third, where it is still up for a second (the text detector saw it in a third of the samples,
    at the same place). That window gets `caption` too; one without text there, or in another shot, does not."""
    box = [0.22, 0.58, 1.0, 0.68]

    def seg(i, flags=(), ratio=0.0, boxes=(), shot=0, src="arrive.mp4"):
        return Segment(id=f"w{i}", source=src, shot_index=shot, start=3.0 * i, end=3.0 * (i + 1), flags=list(flags),
                       text_ratio=ratio, text_boxes=[list(b) for b in boxes], quality=1.0)

    segs = [seg(0, ["caption", "text"], 1.0, [box]), seg(1, [], 0.33, [[0.25, 0.6, 0.86, 0.68]]),
            seg(2, [], 0.33, [[0.3, 0.6, 0.8, 0.68]]), seg(3), seg(4, [], 0.5, [[0.1, 0.1, 0.5, 0.2]]),
            seg(5, [], 0.3, [box], shot=1)]
    assert qc.captions_run_on(segs) == ["w1", "w2"]  # along the shot while the line stays put
    assert segs[1].flags == ["caption", "text"] and segs[1].quality == qc.SOFT_FLAGS["text"]
    assert "caption" not in segs[3].flags + segs[4].flags + segs[5].flags  # no line / another place / shot
    fresh = [seg(0, ["caption"], 1.0, [box], src="tv.mp4"), seg(1, [], 0.3, [box], src="tv.mp4")]
    assert qc.captions_run_on(fresh, {"tv.mp4"}) == []  # a broadcast's band is cropped off anyway

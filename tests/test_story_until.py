"""Song.until: "outro" stops the song dead on the outro's first frame, so the outro plays on its own sound alone
(leon, 2026-12-03: Stansfield's shot kills the song, then 'This is... from... Mathilda.' on the film's sound)."""
from __future__ import annotations

from pathlib import Path

from edit_engine.story import FPS, Shot, Song, StorySpec, build_plan


def _spec(drop: float, until: str) -> StorySpec:
    return StorySpec(
        name="t", topic="t", style="clapback_politics", canvas="landscape",
        song=Song(path="music.wav", drop=drop, until=until),
        story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0)],
        montage=[Shot(src="footage/cinematic.mp4", start=0.5), Shot(src="footage/portrait.mp4", start=1.0)],
        outro=[Shot(src="footage/dance.mp4", start=2.0, end=3.5, audio=True)])


def test_the_song_stops_dead_where_the_outro_starts(kit, music_analysis, tmp_path):
    root = Path(kit["root"])
    plan = build_plan(_spec(music_analysis.beats[6], "outro"), root, tmp_path)
    *montage, outro = plan.clips[1:]
    end = montage[-1].from_frame + montage[-1].duration_frames
    assert outro.from_frame == end and outro.section == "outro"
    m = plan.audio.mix.music[0]
    assert abs((m.src_end - m.src_start) - (end - m.at_frame) / FPS) < 1e-3
    assert m.fade_out_frames == 1
    assert any("song stops dead at the outro" in n for n in plan.meta.notes)


def test_by_default_the_song_runs_under_the_outro(kit, music_analysis, tmp_path):
    root = Path(kit["root"])
    spec = _spec(music_analysis.beats[6], "end")
    assert StorySpec.model_validate({"name": "x", "topic": "x", "style": "switch_up",
                                     "song": {"path": "x.wav"}}).song.until == "end"
    plan = build_plan(spec, root, tmp_path)
    m = plan.audio.mix.music[0]
    assert abs((m.src_end - m.src_start) - (plan.duration_frames - m.at_frame) / FPS) < 1e-3

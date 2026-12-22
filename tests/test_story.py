"""story.py: spans become frames once; montage cuts land on the song's beats after its drop; no montage shot
straddles a source cut; vertical_band clips carry the 4:5 band-over-blur."""

from __future__ import annotations

from pathlib import Path

import pytest

from edit_engine.story import (
    BLACK,
    FPS,
    Label,
    MusicCue,
    Phrase,
    Shot,
    Song,
    StorySpec,
    Voiceover,
    beat_time,
    build_plan,
    narration_frames,
    narration_secs,
    phrase_end,
    snap_into_shot,
    source_cuts,
)


def test_source_cuts_find_the_synthetic_cuts(kit):
    src = str(Path(kit["footage_dir"]) / "scenes_city.mp4")
    truth = kit["scene_cuts"]["scenes_city.mp4"]
    found = source_cuts(src, 0.0, max(truth) + 1.0)
    for t in truth:
        assert any(abs(f - t) <= 2.0 / FPS for f in found), (t, found)


def test_source_cuts_keep_their_times_when_the_window_runs_past_the_end(kit):
    """denji-type-boys-iris-out: a window reaching 1.7 s past the end of a 150 s file took the decoded frames to
    fill the whole window, so every cut came out late (147.02 read as 147.88) and snap_into_shot moved the last
    shot across the real cut. The cut times must not depend on where the window ends."""
    import subprocess

    src = str(Path(kit["footage_dir"]) / "scenes_city.mp4")
    truth = kit["scene_cuts"]["scenes_city.mp4"]
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
                               capture_output=True, text=True).stdout)
    last = max(truth)
    found = source_cuts(src, max(0.0, last - 1.0), dur + 3.0)
    assert any(abs(f - last) <= 2.0 / FPS for f in found), (last, found)


def test_source_cuts_find_a_cut_through_one_blended_frame(tmp_path):
    """ichigo-substitute-soul-reaper-capo: VIZ's clip cuts from Ichigo at night to a pink name card through one
    blended frame, so the change splits over two frame differences and neither stood out alone. The intro's
    settle (bounded by the next cut) then ran 4 frames into the card, which the montage showed again later."""
    import subprocess

    src = tmp_path / "blend_cut.mp4"
    chain = ("color=c=0x1a2331:s=320x180:r=30,trim=end_frame=30[a];color=c=0x652d4b:s=320x180:r=30,"
             "trim=end_frame=1[b];color=c=0x8d335b:s=320x180:r=30,trim=end_frame=30[c];[a][b][c]concat=n=3:v=1:a=0[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-filter_complex", chain, "-map", "[v]", "-c:v", "libx264",
                    "-crf", "1", "-pix_fmt", "yuv420p", str(src)], check=True)
    found = source_cuts(str(src), 0.5, 1.6)
    assert len(found) == 1 and abs(found[0] - 1.0) <= 1.5 / FPS, found
    # a hard cut is still found once, at its own frame
    hard = tmp_path / "hard_cut.mp4"
    chain = ("color=c=0x1a2331:s=320x180:r=30,trim=end_frame=30[a];color=c=0x8d335b:s=320x180:r=30,"
             "trim=end_frame=30[c];[a][c]concat=n=2:v=1:a=0[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-filter_complex", chain, "-map", "[v]", "-c:v", "libx264",
                    "-crf", "1", "-pix_fmt", "yuv420p", str(hard)], check=True)
    found = source_cuts(str(hard), 0.5, 1.6)
    assert len(found) == 1 and abs(found[0] - 1.0) <= 1.0 / FPS, found


def test_repeated_takes_flag_one_camera_take_shown_twice(kit):
    """jensen-fall-and-return showed the atrium walk-in as the drop's hero and again as the ending (two segments of
    one shot). Hand-written story specs get a plan note for it; a take split frame to frame for a new crop and
    played straight through (consecutive clips) is one use."""
    from edit_engine.story import repeated_takes

    src = str(Path(kit["footage_dir"]) / "scenes_city.mp4")
    cuts = sorted(kit["scene_cuts"]["scenes_city.mp4"])
    c0, c1 = next((a, b) for a, b in zip(cuts, cuts[1:], strict=False) if b - a >= 1.2)
    one_take = [("city", src, c0 + 0.1, c0 + 0.4, 0), ("city", src, c0 + 0.7, c1 - 0.1, 5)]
    assert any("one camera take" in n for n in repeated_takes(one_take))
    across = [("city", src, c0 - 0.5, c0 - 0.1, 0), ("city", src, c0 + 0.2, c0 + 0.6, 5)]
    assert repeated_takes(across) == []
    split = [("city", src, c0 + 0.1, c0 + 0.5, 0), ("city", src, c0 + 0.5, c0 + 0.9, 1)]
    assert repeated_takes(split) == []
    apart = [("city", src, c0 + 0.1, c0 + 0.5, 0), ("city", src, c0 + 0.5, c0 + 0.9, 4)]
    assert any("continuous take" in n for n in repeated_takes(apart))
    overlap = [("city", src, c0 + 0.1, c0 + 0.6, 0), ("city", src, c0 + 0.3, c0 + 0.9, 1)]
    assert any("overlap" in n for n in repeated_takes(overlap))


def test_snap_into_shot_keeps_the_span_cut_free(kit):
    src = str(Path(kit["footage_dir"]) / "scenes_city.mp4")
    cuts = kit["scene_cuts"]["scenes_city.mp4"]
    c = cuts[0]
    start, speed, _ = snap_into_shot(src, c - 0.3, 0.8)  # would straddle the first cut
    end = start + 0.8 * speed
    assert not any(start < t < end for t in cuts), (start, end, cuts)


def test_build_plan_cuts_on_beats_after_the_drop(kit, music_analysis, tmp_path):
    root = Path(kit["root"])
    beats = music_analysis.beats
    drop = beats[6]
    spec = StorySpec(
        name="t", topic="t", style="loco_nba", canvas="vertical_band", hook="hook",
        song=Song(path="music.wav", drop=drop),
        story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0,
                    labels=[Label(text="DOWN 20", kind="label", at=0.5)])],
        montage=[Shot(src="footage/cinematic.mp4", start=0.5), Shot(src="footage/dance.mp4", start=3.0, beats=1),
                 Shot(src="footage/portrait.mp4", start=1.0)],
        montage_beats=2, end_text="END")
    plan = build_plan(spec, root, tmp_path)
    assert (plan.width, plan.height) == (1080, 1920)
    story_frames = 60
    assert plan.clips[0].from_frame == 0 and plan.clips[0].duration_frames == story_frames
    grid = [b for b in beats if b >= drop - 0.03]
    want = [story_frames + round((grid[i] - drop) * FPS) for i in (0, 2, 3)]
    assert [c.from_frame for c in plan.clips[1:]] == want
    for a, b in zip(plan.clips, plan.clips[1:], strict=False):
        assert a.from_frame + a.duration_frames == b.from_frame
    assert all(c.source.band_blur == spec.band for c in plan.clips)
    assert plan.look.grade.letterbox == 0.0
    # the song's drop lands on the first montage frame
    assert abs(plan.audio.mix.music[0].src_start + story_frames / FPS - drop) < 1e-3
    assert {t.text for t in plan.texts} >= {"hook", "DOWN 20", "END"}
    assert any(i.frame == story_frames and i.kind == "flash" for i in plan.impacts)
    # deterministic
    assert build_plan(spec, root, tmp_path).model_dump() == plan.model_dump()
    # no tag or handle on edits for now (no-tag-watermark rule): an "@" end stamp is dropped with a note
    tagged = build_plan(spec.model_copy(update={"end_text": "@laserboat"}), root, tmp_path)
    assert "@laserboat" not in {t.text for t in tagged.texts}
    assert any("no-tag-watermark" in n for n in tagged.meta.notes)


@pytest.mark.parametrize("drop_offset", [-0.06, 0.025])
def test_drop_owns_first_montage_frame_near_detected_beat(kit, music_analysis, tmp_path, drop_offset):
    beats = music_analysis.beats
    drop = beats[6] + drop_offset
    spec = StorySpec(
        name="drop", topic="drop", style="long_take",
        song=Song(path="music.wav", drop=drop),
        montage=[Shot(src=BLACK, start=0.0), Shot(src=BLACK, start=0.0)],
        montage_beats=2,
    )
    plan = build_plan(spec, Path(kit["root"]), tmp_path)
    first, second = plan.clips
    assert first.from_frame == 0
    assert first.duration_frames == second.from_frame == round((beats[8] - drop) * FPS)


def test_caption_words_keep_a_first_word_whisper_clamped_to_the_span_start():
    from edit_engine.story import caption_words
    from edit_engine.transcribe import TWord

    # whisper put "Resurrection." at the transcribed span's start (396.2) though it is spoken until 397.4
    words = [TWord(text="Resurrection.", start=396.2, end=397.4), TWord(text="Let", start=397.9, end=398.1)]
    shot = Shot(src="x.mp4", start=396.5, end=397.8, emph=["resurrection"], fix_words={"let": "LET"})
    out = caption_words(words, 396.5, 397.8, 1.0, 100, shot)
    assert [(w.text, w.frame, w.emph) for w in out] == [("Resurrection.", 100, True)]


def test_caption_words_colour_a_multi_word_emph_phrase_where_it_is_said():
    from edit_engine.story import caption_words
    from edit_engine.transcribe import TWord

    text = "It's not just that you're a crook, Senator. You're a fraud"
    words = [TWord(text=t, start=i * 0.3, end=i * 0.3 + 0.25) for i, t in enumerate(text.split())]
    shot = Shot(src="x.mp4", start=0.0, end=5.0, emph=["you're a crook", "fraud"])
    out = caption_words(words, 0.0, 5.0, 1.0, 0, shot)
    assert [w.text for w in out if w.emph] == ["you're", "a", "crook,", "fraud"]  # the 2nd "You're" stays plain


def test_narration_lines_run_back_to_back_in_quotes():
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path="m.wav"),
                     narration=[Phrase(text="April 15th, 2017."), Phrase(text="She was only 22.", hold=0.4),
                                Phrase(text="and play for her.", dur=2.0)])
    lines = narration_frames(spec)
    assert lines[0][0] == 0 and lines[0][2] == "\u201cApril 15th, 2017.\u201d"
    assert lines[1][0] == lines[0][1]  # back to back
    assert lines[2][0] == lines[1][0] + lines[1][1] + 12  # the 0.4 s hold
    assert lines[2][1] == 60
    assert 1.0 <= narration_secs("a") and narration_secs(" ".join("w" * 30)) <= 2.4
    assert narration_frames(spec.model_copy(update={"narration_quotes": False}))[0][2] == "April 15th, 2017."


def test_build_plan_lays_narration_over_the_story(kit, music_analysis, tmp_path):
    root = Path(kit["root"])
    drop = music_analysis.beats[6]
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path="music.wav", drop=drop),
                     narration=[Phrase(text="one two three"), Phrase(text="four five")],
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=3.0)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    plan = build_plan(spec, root, tmp_path)
    narr = [t for t in plan.texts if t.font_family == "Anton"]
    assert [t.text for t in narr] == ["\u201cone two three\u201d", "\u201cfour five\u201d"]
    assert narr[0].from_frame == 0 and narr[1].from_frame == narr[0].duration_frames
    assert all(t.y == spec.narration_y and t.case == "as_is" for t in narr)


def test_voiceover_plays_at_its_time_independent_of_the_cuts(kit, music_analysis, tmp_path):
    root = Path(kit["root"])
    drop = music_analysis.beats[6]
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path="music.wav", drop=drop),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=1.5),
                            Shot(src="footage/portrait.mp4", start=0.0, end=1.5)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)],
                     voiceover=[Voiceover(path="music.wav", at=0.5, start=1.0, end=2.5, duck_db=-8),
                                Voiceover(path="footage/dance.mp4", at=0.0, start=0.2, end=0.7, voice_only=True,
                                          reverb=0.3)])
    plan = build_plan(spec, root, tmp_path)
    d = plan.audio.mix.dialogue
    assert [x.at_frame for x in d] == [0, 15]  # sorted by time
    assert (d[1].src_start, d[1].src_end) == (1.0, 2.5)
    assert -8 <= d[1].duck_db <= 0  # as written, or lighter if it buried the song (introflow.bed_level)
    assert d[0].voice_only and spec.duck_db <= d[0].duck_db <= 0 and d[0].reverb == 0.3 and d[1].reverb == 0.0
    # a voiceover running past the edit is cut at its end
    late = spec.model_copy(update={"voiceover": [Voiceover(path="music.wav", at=0.0)]})
    v = build_plan(late, root, tmp_path).audio.mix.dialogue[0]
    assert abs((v.src_end - v.src_start) - plan.duration_frames / FPS) < 1e-3


def test_build_plan_puts_the_outro_after_the_montage_with_its_own_sound(kit, music_analysis, tmp_path):
    root = Path(kit["root"])
    drop = music_analysis.beats[6]
    spec = StorySpec(
        name="t", topic="t", style="clapback_politics", canvas="landscape",
        song=Song(path="music.wav", drop=drop),
        story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0)],
        montage=[Shot(src="footage/cinematic.mp4", start=0.5), Shot(src="footage/portrait.mp4", start=1.0)],
        outro=[Shot(src="footage/dance.mp4", start=2.0, end=3.5, audio=True, fx="flash")])
    plan = build_plan(spec, root, tmp_path)
    *montage, outro = plan.clips[1:]
    end = montage[-1].from_frame + montage[-1].duration_frames
    assert outro.from_frame == end and outro.duration_frames == 45 and outro.section == "outro"
    assert plan.duration_frames == end + 45
    assert plan.audio.mix.dialogue[-1].at_frame == end
    assert any(i.frame == end and i.kind == "flash" for i in plan.impacts)
    # the song keeps playing under the outro
    m = plan.audio.mix.music[0]
    assert abs((m.src_end - m.src_start) - plan.duration_frames / FPS) < 1e-3


class _Energy:
    """mean_energy over a step curve: `level` everywhere except `low` from `quiet_from` seconds on."""

    def __init__(self, quiet_from: float | None = None, level: float = 0.8, low: float = 0.2):
        self.quiet_from, self.level, self.low = quiet_from, level, low

    def mean_energy(self, start: float, end: float) -> float:
        if self.quiet_from is None or end <= self.quiet_from:
            return self.level
        if start >= self.quiet_from:
            return self.low
        w = (self.quiet_from - start) / (end - start)
        return w * self.level + (1 - w) * self.low


def test_phrase_end_moves_a_half_beat_ending_onto_a_phrase_line():
    grid = [i * 0.5 for i in range(120)]  # 120 bpm from the drop
    beats = [2.0] * 10 + [2.5]  # 22.5 beats: the song would stop half-way through a beat, mid-phrase
    out, note = phrase_end(beats, grid, _Energy())
    assert sum(out) == 24 and out[:-1] == beats[:-1] and out[-1] == 4.0
    assert "8-beat line" in note
    # an end already on a 16-beat line stays; one beat over it is trimmed back (the last shot keeps >= 1 beat)
    assert phrase_end([2.0] * 16, grid, _Energy()) == ([2.0] * 16, "")
    out, _ = phrase_end([2.0] * 15 + [1.0, 2.0], grid, _Energy())  # 33 beats
    assert sum(out) == 32 and out[-1] == 1.0
    out, _ = phrase_end([2.0] * 16 + [1.0, 2.0], grid, _Energy())  # 35: 32 would leave the last shot 0 beats
    assert sum(out) == 36 and out[-1] == 3.0


def test_phrase_end_prefers_the_songs_own_break():
    grid = [i * 0.5 for i in range(120)]
    beats = [2.0] * 10 + [2.5]  # 22.5 beats; the music drops away after beat 26 (13.0 s)
    out, note = phrase_end(beats, grid, _Energy(quiet_from=13.0))
    assert sum(out) == 26 and "break" in note
    # a planned end already on the break is kept, even off a phrase line
    assert phrase_end([2.0] * 13, grid, _Energy(quiet_from=13.0)) == ([2.0] * 13, "")


def test_phrase_end_never_holds_the_last_shot_past_four_seconds():
    grid = [i * 1.0 for i in range(80)]  # 60 bpm: 4 extra beats would be 4 s more
    out, _ = phrase_end([2.0] * 10 + [2.5], grid, _Energy())  # 22.5 beats
    assert (sum(out) - sum(out[:-1])) * 1.0 <= 4.0 + 1e-9 and sum(out) == 24


def test_build_plan_ends_the_montage_on_a_phrase_line(kit, music_analysis, tmp_path):
    root = Path(kit["root"])
    beats = music_analysis.beats
    drop = beats[6]
    shots = [Shot(src="footage/cinematic.mp4", start=0.5), Shot(src="footage/dance.mp4", start=3.0, beats=1.5),
             Shot(src="footage/portrait.mp4", start=1.0)]
    spec = StorySpec(name="t", topic="t", style="cinematic", song=Song(path="music.wav", drop=drop), montage=shots,
                     montage_beats=2)
    plan = build_plan(spec, root, tmp_path)
    grid = [b for b in beats if b >= drop - 0.03]
    end = plan.clips[-1].from_frame + plan.clips[-1].duration_frames
    assert end in {round((grid[j] - drop) * FPS) for j in (4, 8)}  # 5.5 planned beats -> a bar line
    assert any("not mid-phrase" in n for n in plan.meta.notes)
    assert plan.audio.mix.music[0].fade_out_frames == round(1.5 * FPS)
    as_cut = build_plan(spec.model_copy(update={"song": Song(path="music.wav", drop=drop, end="as_cut")}), root,
                        tmp_path)
    assert as_cut.clips[-1].from_frame + as_cut.clips[-1].duration_frames == round(beat_time(grid, 5.5) * FPS
                                                                                     - drop * FPS)


def test_beat_time_interpolates_half_beats():
    grid = [10.0, 10.5, 11.0, 11.6]
    assert beat_time(grid, 0) == 10.0 and beat_time(grid, 2) == 11.0
    assert abs(beat_time(grid, 1.5) - 10.75) < 1e-9 and abs(beat_time(grid, 2.5) - 11.3) < 1e-9
    assert beat_time(grid, 3) == 11.6 and beat_time(grid, 3.5) is None and beat_time(grid, 4) is None


def test_switch_up_bait_song_black_card_then_the_drop(kit, music_analysis, tmp_path):
    """realizedsanth: a bait song under the rival, cut dead; the taunt line on black with its own sound; the
    real song silent until the drop, where it hits at once; montage on 1.5-beat cuts with a black breath."""
    root = Path(kit["root"])
    beats = music_analysis.beats
    drop = beats[6]
    spec = StorySpec(
        name="t", topic="t", style="clapback_politics", canvas="landscape",
        song=Song(path="music.wav", drop=drop, enter="drop"),
        bait=[MusicCue(path="music.wav", at=0.0, start=1.0, end=2.5)],
        story=[Shot(src="footage/dance.mp4", start=0.0, end=1.5),
               Shot(src="footage/portrait.mp4", start=0.0, end=1.0, picture="black", audio=True)],
        montage=[Shot(src="footage/cinematic.mp4", start=0.5, beats=1.5), Shot(src=BLACK, start=0.0, beats=0.5),
                 Shot(src="footage/dance.mp4", start=3.0, beats=1.5)])
    plan = build_plan(spec, root, tmp_path)
    assert (plan.width, plan.height) == (1920, 1080)
    story_frames = 75
    song, bait = sorted(plan.audio.mix.music, key=lambda m: -m.at_frame)
    assert bait.at_frame == 0 and (bait.src_start, bait.src_end, bait.fade_out_frames) == (1.0, 2.5, 0)
    assert song.at_frame == story_frames and abs(song.src_start - drop) < 1e-6 and song.fade_in_frames == 0
    card = plan.clips[1]
    assert "black_1080x1920" in card.source.path and card.source.start == 0.0
    assert plan.audio.mix.dialogue[0].path.endswith("portrait.mp4") and plan.audio.mix.dialogue[0].at_frame == 45
    grid = [b for b in beats if b >= drop - 0.03]
    want = [story_frames + round((beat_time(grid, k) - drop) * FPS) for k in (0, 1.5, 2.0)]
    assert [c.from_frame for c in plan.clips[2:]] == want
    assert "black_1080x1920" in plan.clips[3].source.path


def test_two_talking_clips_back_to_back_are_refused():
    """User rule 2026-11-29: one talking clip opens the edit; a second comes later (after the drop or a real
    stretch of other footage), never straight after the first. Cuts of one source are one clip."""
    from edit_engine.story import back_to_back_talkers, check_talking_intro

    def spec(story):
        return StorySpec(name="t", topic="t", style="clapback_politics", song=Song(path="m.wav"), story=story)

    a1 = Shot(src="a.mp4", start=0.0, end=3.0, audio=True, captions=True)
    a2 = Shot(src="a.mp4", start=9.0, end=12.0, audio=True, captions=True)
    b = Shot(src="b.mp4", start=0.0, end=2.0, audio=True, fit_words=True)
    crowd = Shot(src="c.mp4", start=0.0, end=1.0, audio=True)  # game sound, no captions: not talking
    broll = Shot(src="d.mp4", start=0.0, end=2.5)
    assert back_to_back_talkers(spec([a1, a2])) == []
    assert back_to_back_talkers(spec([a1, b])) == [("a.mp4", "b.mp4")]
    assert back_to_back_talkers(spec([a1, crowd, b])) == [("a.mp4", "b.mp4")]  # a 1 s cutaway is still back to back
    assert back_to_back_talkers(spec([a1, broll, b])) == []
    with pytest.raises(ValueError, match="back to back"):
        check_talking_intro(spec([a1, a2, b]))


def test_presser_exchange_reporter_tag_and_colours(kit, music_analysis, tmp_path, monkeypatch):
    """gth_editzz KD ref: the reporter's question behind a 'Reporter-' tag in yellow, the bar in red."""
    from types import SimpleNamespace as W

    import edit_engine.story as story

    fake = [W(text="false", start=0.3, end=0.6), W(text="stat", start=0.7, end=1.0)]
    monkeypatch.setattr(story, "spoken", lambda *a, **k: list(fake))
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/portrait.mp4", start=0.0, end=1.4, captions=True,
                                 caption_prefix="Reporter-", caption_color="#ffd34d"),
                            Shot(src="footage/portrait.mp4", start=0.0, end=1.4, captions=True)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    plan = build_plan(spec, root, tmp_path)
    caps = [t for t in plan.texts if t.preset == "caption"]
    assert [w.text for w in caps[0].words] == ["Reporter-", "false", "stat"]
    assert caps[0].words[0].frame == caps[0].words[1].frame and caps[0].color == "#ffd34d"
    assert [w.text for w in caps[1].words] == ["false", "stat"] and caps[1].color == spec.captions.color


def test_one_word_card_and_accent_label(kit, music_analysis, tmp_path, monkeypatch):
    """p4pulya quote card: the line one word at a time in the caption look; the stuttered first word over the quick
    shots is an 'accent' label in that same font, coloured like the emphasised words."""
    from types import SimpleNamespace as W

    import edit_engine.story as story
    from edit_engine.story import CaptionStyle

    monkeypatch.setattr(story, "spoken", lambda *a, **k: [W(text="my", start=0.3, end=0.5),
                                                          W(text="thing.", start=0.6, end=1.0)])
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="sakuga_cut", canvas="landscape",
                     song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     captions=CaptionStyle(font_family="Tinos", weight=400, size=150, y=0.5, shadow="none",
                                           emph_color="#c1121f", max_words=1, box="#000000"),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=0.5,
                                 labels=[Label(text="EVERYONE", kind="accent")]),
                            Shot(src="footage/portrait.mp4", start=0.0, end=1.4, captions=True, picture="black",
                                 emph=["thing"], fix_words={"thing.": "thing"})],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    plan = build_plan(spec, root, tmp_path)
    cap = next(t for t in plan.texts if t.preset == "caption")
    assert cap.max_words == 1 and [w.text for w in cap.words] == ["my", "thing"] and cap.words[1].emph
    assert cap.box == "#000000" and cap.reveal
    lab = next(t for t in plan.texts if t.text == "EVERYONE")
    assert (lab.color, lab.font_family, lab.weight, lab.shadow, lab.case) == ("#c1121f", "Tinos", 400, "none", "upper")
    assert plan.to_props()["texts"][0].keys() >= {"maxWords"}


def test_static_vertical_shot_fills_baked_in_bars(kit, music_analysis, tmp_path):
    """A track=False shot (every talking intro) of a windowboxed clip zooms into the picture: before, only tracked
    shots and 16:9 edits did, and itachi-sorry-sasuke-this-is-it opened with black bands top and bottom."""
    from edit_engine.media import probe_video
    from edit_engine.tracking import base_crop

    root = Path(kit["root"])
    vi = probe_video(root / "footage/dance.mp4")
    area = [vi.width // 8, vi.height // 8, vi.width * 3 // 4, vi.height * 3 // 4]
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0, track=False, area=area)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    track = build_plan(spec, root, tmp_path).clips[0].source.track
    assert track
    cw0, ch0 = base_crop(vi.width, vi.height, 1080, 1920)
    ax, ay, aw, ah = area
    for _, cx, cy, z in track:
        w, h = cw0 / z, ch0 / z
        assert ax - 1 <= cx * vi.width - w / 2 and cx * vi.width + w / 2 <= ax + aw + 1
        assert ay - 1 <= cy * vi.height - h / 2 and cy * vi.height + h / 2 <= ay + ah + 1


def test_a_static_shot_holds_its_subject(kit, music_analysis, tmp_path, monkeypatch):
    """usain-bolt "clip zoom awful at start": a track=False talking intro with no x was a centre crop of an interview
    he sat at the right of. A static shot sits on the tracked subject; one whose face moves too much follows it."""
    import edit_engine.tracking as tracking
    from edit_engine.tracking import SubjectTrack

    calls = []

    def fake_track(src, a, b, **k):
        calls.append(k.get("prefer_box"))
        if "dance" in str(src):  # the talking intro: still, at the right of the frame
            return SubjectTrack(samples=[[a, 0.73, 0.5, 1.0], [b, 0.73, 0.5, 1.0]], kind="face", src_w=1920,
                                src_h=1080, faces=[[t, 0.70, 0.1, 0.76, 0.25] for t in (a, b)])
        return SubjectTrack(samples=[[a, 0.3, 0.5, 1.0], [b, 0.7, 0.5, 1.0]], kind="face", src_w=1920, src_h=1080,
                            faces=[[a, 0.25, 0.1, 0.35, 0.3], [(a + b) / 2, 0.45, 0.1, 0.55, 0.3],
                                   [b, 0.65, 0.1, 0.75, 0.3]])

    monkeypatch.setattr(tracking, "subject_track", fake_track)
    monkeypatch.setattr(tracking, "active_area", lambda *a, **k: None)
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0, track=False)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5, track=False, x=0.5)])
    plan = build_plan(spec, root, tmp_path)
    intro, shot = plan.clips[0].source, plan.clips[1].source
    assert intro.subject_x == 0.73 and not intro.track  # still a static crop, now on him
    assert len(shot.track) >= 2 and shot.track[0][1] < shot.track[-1][1]  # the moving face is followed
    assert any("follows the subject" in n for n in plan.meta.notes)
    assert calls[0] is None and calls[-1] is not None  # a hand-placed window steers to its own face


def test_a_hand_window_on_a_faceless_subject_is_kept(kit, music_analysis, tmp_path, monkeypatch):
    """l-lawliet "Bang!": a hand-placed window (x 0.69) on L from behind with his finger gun; the only faces found
    were the task force's at the left of the room, wholly outside it, and the static-crop rule moved the window
    onto them (out of L's shot). Faces wholly outside a hand window are bystanders; one that crosses it still
    counts as cut."""
    import edit_engine.tracking as tracking
    from edit_engine.tracking import SubjectTrack

    def fake_track(src, a, b, **k):
        if "dance" in str(src):  # bystanders at the left, never inside the hand window
            return SubjectTrack(samples=[[a, 0.34, 0.5, 1.0], [b, 0.34, 0.5, 1.0]], kind="face", src_w=1920,
                                src_h=1080, faces=[[t, 0.31, 0.5, 0.37, 0.6] for t in (a, b)])
        return SubjectTrack(samples=[[a, 0.55, 0.5, 1.0], [b, 0.55, 0.5, 1.0]], kind="face", src_w=1920,
                            src_h=1080, faces=[[t, 0.55, 0.1, 0.63, 0.3] for t in (a, b)])  # crosses 0.45's edge

    monkeypatch.setattr(tracking, "subject_track", fake_track)
    monkeypatch.setattr(tracking, "active_area", lambda *a, **k: None)
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0, track=False, x=0.69)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5, track=False, x=0.45)])
    plan = build_plan(spec, root, tmp_path)
    intro, shot = plan.clips[0].source, plan.clips[1].source
    assert intro.subject_x == 0.69 and not intro.track  # the hand window stays on L
    assert any("kept: every face found is outside it" in n for n in plan.meta.notes)
    assert shot.subject_x == 0.55  # a face that crosses the window's edge still moves it


def test_static_shots_get_the_framing_check_too(kit, music_analysis, tmp_path, monkeypatch):
    """hinata-because-i-love-you: both talking intro shots were source close-ups (her face filling the 9:16 frame,
    cut at the forehead) and no FRAMING block was printed: only followed montage shots were checked. Static
    windows, talking shots included, are checked; close_ok still marks a deliberate close-up accent."""
    import edit_engine.tracking as tracking
    from edit_engine.tracking import SubjectTrack

    def fake_track(src, a, b, **k):  # a face 0.22 of the source width: 69% of a 9:16 window of 16:9
        return SubjectTrack(samples=[[a, 0.51, 0.5, 1.0], [b, 0.51, 0.5, 1.0]], kind="face", src_w=1920,
                            src_h=1080, faces=[[t, 0.4, 0.05, 0.62, 0.5] for t in (a, b)])

    monkeypatch.setattr(tracking, "subject_track", fake_track)
    monkeypatch.setattr(tracking, "active_area", lambda *a, **k: None)
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0, track=False, x=0.5)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5, track=False, x=0.5, close_ok=True)])
    plan = build_plan(spec, root, tmp_path)
    tight = [n for n in plan.meta.notes if n.startswith("framing: ")]
    assert len(tight) == 1 and "dance@0.00 (" in tight[0] and "close-up" in tight[0]


def test_a_talking_clip_split_on_its_camera_cuts_keeps_its_seams(kit, music_analysis, tmp_path, monkeypatch):
    """jinwoo-arise-currency: the intro split on its own cuts (2.34, 3.59) for a crop each. The word-edge pass moved
    the third shot's start from 3.59 to 3.53 (the onset of "A"), so the cut replayed two frames of the second shot
    and the start of the word. A seam between frame-to-frame neighbours of one source stays where it is written;
    the outer edges still move to the quiet between words."""
    from types import SimpleNamespace as W

    import edit_engine.soundbites as soundbites
    import edit_engine.story as story

    monkeypatch.setattr(story, "spoken", lambda *a, **k: [W(text="a", start=0.66, end=0.74),
                                                          W(text="word.", start=0.8, end=1.2)])
    monkeypatch.setattr(soundbites, "rms_envelope_db", lambda *a, **k: None)
    monkeypatch.setattr(soundbites, "clean_span", lambda env, words, a, b, **k: (round(a - 0.05, 3), round(b + 0.05, 3)))
    root = Path(kit["root"])
    src = "footage/portrait.mp4"
    spec = StorySpec(name="t", topic="t", style="ajm_movie", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src=src, start=0.2, end=0.7, audio=True, captions=True, x=0.4),
                            Shot(src=src, start=0.706, end=1.4, audio=True, captions=True, x=0.6)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    plan = build_plan(spec, root, tmp_path)
    a, b = plan.clips[0].source, plan.clips[1].source
    assert a.start == pytest.approx(0.15)  # the outer start moved into the quiet before the first word
    assert a.start + a.duration == pytest.approx(0.7, abs=1 / FPS)  # the seam: as written
    assert b.start == pytest.approx(0.706)  # not 0.656: no replayed frames or word onset across the cut
    assert b.start + b.duration == pytest.approx(1.45, abs=1 / FPS)  # the outer end moved past the last word


def test_a_cut_moved_into_the_gap_does_not_caption_the_previous_word(kit, music_analysis, tmp_path, monkeypatch):
    """tyson-best-ever: the written span starts at 7.25, after "out." (whisper 7.19-7.30, its middle before 7.25);
    clean_span put the cut at 7.24, in the quiet before "I'm", and the captions, read over the moved span, opened
    on "out." although none of it is heard. The captions are the words of the written span."""
    from types import SimpleNamespace as W

    import edit_engine.soundbites as soundbites
    import edit_engine.story as story

    monkeypatch.setattr(story, "spoken", lambda *a, **k: [W(text="out.", start=0.14, end=0.25),
                                                          W(text="I'm", start=0.38, end=0.5),
                                                          W(text="best.", start=0.54, end=0.9)])
    monkeypatch.setattr(soundbites, "rms_envelope_db", lambda *a, **k: None)
    monkeypatch.setattr(soundbites, "clean_span", lambda env, words, a, b, **k: (0.19, 0.95))
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="ajm_movie", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/portrait.mp4", start=0.2, end=0.92, audio=True, captions=True,
                                 fit_words=True)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    plan = build_plan(spec, root, tmp_path)
    assert [w.text for t in plan.texts if t.preset == "caption" for w in t.words] == ["I'm", "best."]
    assert any("(fit): I'm@0.38 best.@0.54" in n for n in plan.meta.notes)


def test_a_shot_caption_y_moves_only_its_own_captions(kit, music_analysis, tmp_path, monkeypatch):
    """infinity-war: the outro line 'You should have gone for the head' sat on Thanos's chin at the spec's centred
    y 0.5 (right for the card on black). A shot's caption_y puts its captions low, the others stay at the spec's."""
    from types import SimpleNamespace as W

    import edit_engine.soundbites as soundbites
    import edit_engine.story as story

    monkeypatch.setattr(story, "spoken", lambda *a, **k: [W(text="Bring", start=0.3, end=0.5),
                                                          W(text="head.", start=0.55, end=0.9)])
    monkeypatch.setattr(soundbites, "rms_envelope_db", lambda *a, **k: None)
    monkeypatch.setattr(soundbites, "clean_span", lambda env, words, a, b, **k: (a, b))
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="ajm_movie", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/portrait.mp4", start=0.2, end=1.0, audio=True, captions=True)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)],
                     outro=[Shot(src="footage/dance.mp4", start=0.2, end=1.0, audio=True, captions=True,
                                 caption_y=0.82)])
    plan = build_plan(spec, root, tmp_path)
    ys = [t.y for t in plan.texts if t.preset == "caption"]
    assert len(ys) == 2 and ys[0] == pytest.approx(spec.captions.y) and ys[1] == pytest.approx(0.82)


def test_a_word_edge_moved_across_a_camera_cut_is_noted(kit, music_analysis, tmp_path, monkeypatch):
    """tommy-own-revolution-omens: the start moved from 11.64 to 11.07 to keep "All" whole, across the trailer's
    cut at 11.6, and the edit opened on half a second of the shot before. The plan says so."""
    from types import SimpleNamespace as W

    import edit_engine.soundbites as soundbites
    import edit_engine.story as story

    monkeypatch.setattr(story, "spoken", lambda *a, **k: [W(text="All", start=0.3, end=0.5),
                                                          W(text="religion.", start=0.55, end=0.9)])
    monkeypatch.setattr(soundbites, "rms_envelope_db", lambda *a, **k: None)
    monkeypatch.setattr(soundbites, "settle_stretched", lambda env, ws: ws, raising=False)
    monkeypatch.setattr(soundbites, "clean_span", lambda env, words, a, b, **k: (0.15, 0.95))
    monkeypatch.setattr(story, "source_cuts", lambda src, t0, t1: [0.4] if t0 < 0.4 < t1 else [])
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="ajm_movie", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/portrait.mp4", start=0.42, end=0.92, audio=True, captions=True)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    notes = build_plan(spec, root, tmp_path).meta.notes
    crossed = [n for n in notes if n.startswith("cut crossed:")]
    assert len(crossed) == 1 and "start moved to 0.15" in crossed[0] and "cut at 0.40: 8 f of the shot before" in crossed[0]


def test_a_word_edge_start_a_frame_before_a_camera_cut_snaps_to_the_cut(kit, music_analysis, tmp_path, monkeypatch):
    """boris-only-one-chlorinated-chicken: "Hasta" measured at 191.21 over the previous clip's crowd, cut at 191.24,
    flashed one frame of the shot before. A start that close snaps to just after the cut."""
    from types import SimpleNamespace as W

    import edit_engine.soundbites as soundbites
    import edit_engine.story as story

    monkeypatch.setattr(story, "spoken", lambda *a, **k: [W(text="Hasta", start=0.38, end=0.6),
                                                          W(text="baby.", start=0.65, end=0.9)])
    monkeypatch.setattr(soundbites, "rms_envelope_db", lambda *a, **k: None)
    monkeypatch.setattr(soundbites, "settle_stretched", lambda env, ws: ws, raising=False)
    monkeypatch.setattr(soundbites, "clean_span", lambda env, words, a, b, **k: (0.37, 0.95))
    monkeypatch.setattr(story, "source_cuts", lambda src, t0, t1: [0.4] if t0 < 0.4 < t1 else [])
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="ajm_movie", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/portrait.mp4", start=0.45, end=0.92, audio=True, captions=True)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    notes = build_plan(spec, root, tmp_path).meta.notes
    assert not [n for n in notes if n.startswith("cut crossed:")]
    snapped = [n for n in notes if n.startswith("cut snapped:")]
    assert len(snapped) == 1 and "starts at 0.42, after it" in snapped[0]


def test_fix_word_keys_that_normalise_alike_are_noted():
    from edit_engine.story import fix_word_clashes

    spec = StorySpec(name="t", topic="t", style="ajm_movie", song=Song(path="m.wav"),
                     story=[Shot(src="a.mp4", start=0, end=1, fix_words={"quad": "Quad", "god": "God", "god?": "God?"}),
                            Shot(src="a.mp4", start=1, end=2, fix_words={"no@50.56": "are no", "no": "No"})],
                     montage=[Shot(src="b.mp4", start=0)])
    out = fix_word_clashes(spec)
    assert len(out) == 1 and "story 1 a: 'god' and 'god?' are the same word" in out[0]


def test_captions_without_emph_lift_the_punch_phrase():
    from edit_engine.story import caption_words
    from edit_engine.transcribe import TWord

    line = "you will conquer death.".split()
    words = [TWord(text=t, start=i * 0.3, end=i * 0.3 + 0.25) for i, t in enumerate(line)]
    auto = caption_words(words, 0.0, 2.0, 1.0, 0, Shot(src="x.mp4", start=0.0, end=2.0))
    assert [w.text for w in auto if w.emph] == ["conquer", "death."]
    assert not any(w.emph for w in caption_words(words, 0.0, 2.0, 1.0, 0, Shot(src="x.mp4", start=0, end=2, emph=[])))
    hand = caption_words(words, 0.0, 2.0, 1.0, 0, Shot(src="x.mp4", start=0.0, end=2.0, emph=["death"]))
    assert [w.text for w in hand if w.emph] == ["death."]


def test_a_timed_fix_corrects_one_of_a_repeated_word():
    from edit_engine.story import caption_words
    from edit_engine.transcribe import TWord

    words = [TWord(text="no", start=48.06, end=48.2), TWord(text="longer", start=48.24, end=48.5),
             TWord(text="you", start=50.2, end=50.4), TWord(text="no", start=50.56, end=50.7),
             TWord(text="longer", start=50.72, end=50.9), TWord(text="racing", start=50.94, end=51.2)]
    shot = Shot(src="x.mp4", start=48.0, end=51.3, fix_words={"no@50.56": "are no", "longer@50.72": "longer a"})
    out = caption_words(words, 48.0, 51.3, 1.0, 0, shot)
    assert " ".join(w.text for w in out) == "no longer you are no longer a racing"


def test_seams_need_the_same_source_with_sound_and_touching_spans():
    s = [Shot(src="a.mp4", start=0.0, end=1.0, audio=True), Shot(src="a.mp4", start=1.05, end=2.0, audio=True),
         Shot(src="b.mp4", start=2.0, end=3.0, audio=True), Shot(src="b.mp4", start=3.5, end=4.0, audio=True)]
    from edit_engine.story import seams
    assert [seams(s, i) for i in range(4)] == [(False, True), (True, False), (False, False), (False, False)]


def test_build_plan_reads_an_m4a_song(kit, music_analysis, tmp_path):
    """libsndfile can't open m4a: every .m4a song failed its story job ("Format not recognised") before the song
    went through pipeline.analyze_music (decoded to wav first, cached)."""
    import subprocess

    root = Path(kit["root"])
    song = tmp_path / "music.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(root / "music.wav"), "-c:a", "aac", str(song)],
                   check=True)
    spec = StorySpec(name="t", topic="t", style="loco_nba", song=Song(path=str(song), drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5), Shot(src="footage/portrait.mp4", start=1.0)])
    plan = build_plan(spec, root, tmp_path / "cache")
    assert plan.audio.mix.music[0].path == str(song.resolve())
    assert len(plan.clips) == 3


def test_snap_into_shot_never_moves_before_the_file_start(monkeypatch):
    """A shot near 0 s with its next cut close by: the span was moved back past the file's start to a negative
    in-point (lamine-yamal euro shot 2.00 -> -0.68 s). The file start bounds the shot like a cut."""
    from edit_engine import story

    monkeypatch.setattr(story, "source_cuts", lambda src, t0, t1: [2.54])  # the real case: 4 beats at 76 bpm
    start, speed, note = story.snap_into_shot("x.mp4", 2.0, 3.17)
    assert start >= 0.0
    assert start + 3.17 * speed <= 2.54 + 1e-6 and "slowed" in note


def test_snap_into_shot_measures_the_span_from_where_it_moves_to(monkeypatch):
    """A start a frame past a cut moves up past the cut's pad; the span must still end before the next cut
    (braveheart's 0.4 s 'NOW!' at 117.96: moved to 118.0 and ran 2 frames into the next shot)."""
    from edit_engine import story

    monkeypatch.setattr(story, "source_cuts", lambda src, t0, t1: [117.95, 118.33])
    start, speed, note = story.snap_into_shot("x.mp4", 117.96, 0.30)
    assert start >= 117.95 and start + 0.30 * speed <= 118.33 + 1e-6, (start, speed, note)


def test_shot_grade_becomes_clip_tracks(kit, music_analysis, tmp_path):
    """A shot's own saturate / contrast / brightness (the Quincy Hall reference's black-and-white recap, the Kirishima
    crushed silhouettes) is a constant track on that clip only; neutral or unset values add nothing."""
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="nba", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5, saturate=0.0, contrast=1.4),
                              Shot(src="footage/portrait.mp4", start=1.0, brightness=1.0)])
    plan = build_plan(spec, root, tmp_path)
    mono = plan.clips[1]
    mine = {(t.target, t.prop): t for t in plan.tracks if t.target in {c.id for c in plan.clips}
            and t.prop in ("saturate", "contrast", "brightness")}
    assert set(mine) == {(mono.id, "saturate"), (mono.id, "contrast")}
    assert mine[(mono.id, "saturate")].keyframes[0].value == 0.0
    assert mine[(mono.id, "saturate")].keyframes[0].frame == mono.from_frame


def test_label_style_overrides_the_kind_look(kit, music_analysis, tmp_path):
    """A label's `style` is TextOverlay fields over its kind's look (a poster title: serif, a set size, its own y)."""
    from edit_engine.story import Label

    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="nba", song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5, labels=[
                         Label(text="THE STRONGEST", kind="title",
                               style={"font_family": "Playfair Display", "size": 140, "y": 0.5, "strobe": True}),
                         Label(text="plain", kind="title"),
                         Label(text="GIANT", kind="title", style={"preset": "franz", "fill": 0.6})])])
    plan = build_plan(spec, root, tmp_path)
    t = next(t for t in plan.texts if t.text == "THE STRONGEST")
    assert (t.font_family, t.size, t.y, t.strobe) == ("Playfair Display", 140, 0.5, True)
    p = next(t for t in plan.texts if t.text == "plain")
    assert p.font_family == "Poppins" and p.y == spec.hook_y and p.preset == "title"
    g = next(t for t in plan.texts if t.text == "GIANT")
    assert (g.preset, g.fill) == ("franz", 0.6)


def _story_project(kit, tmp_path, monkeypatch, spec: dict) -> Path:
    """A project over the synthetic kit (links), the spec at <project>/story/t.json, work + output in tmp_path."""
    import json

    root = tmp_path / "proj"
    (root / "story").mkdir(parents=True)
    (root / "footage").symlink_to(kit["footage_dir"])
    (root / "music.wav").symlink_to(kit["audio"])
    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setenv("EDIT_ENGINE_OUTPUT_DIR", str(tmp_path / "out"))
    path = root / "story" / "t.json"
    path.write_text(json.dumps(spec))
    return path


def _drop_spec(drop: float) -> dict:
    return {"name": "t", "topic": "t", "style": "loco_nba", "song": {"path": "music.wav", "drop": drop},
            "story": [{"src": "footage/dance.mp4", "start": 0.0, "end": 2.0}],
            "montage": [{"src": "footage/cinematic.mp4", "start": 0.5}, {"src": "footage/portrait.mp4", "start": 1.0}]}


def test_a_story_job_lowers_everything_before_a_drop_that_is_not_the_loudest(kit, music_analysis, tmp_path,
                                                                           monkeypatch):
    """story(): the plan written (and rendered) has the build under its drop (droplift.guard; fake master)."""
    from edit_engine.edl import EditPlan
    from edit_engine.story import story
    from tests.test_droplift import assert_lifted, fake_master

    spec = _drop_spec(music_analysis.beats[6])
    calls: list = []
    fake_master(monkeypatch, 60, calls)
    job = story(_story_project(kit, tmp_path, monkeypatch, spec), render=False)
    plan = EditPlan.model_validate_json((job / "plan.json").read_text())
    assert plan.clips[1].from_frame == 60 and plan.clips[1].section == "drop"
    assert_lifted(plan, 60, {0: Song(path="music.wav").gain_db})
    assert calls and all(c == tmp_path / "work" / "cache" / "audio" for c in calls)  # the render's mix cache


def test_settle_limit_stops_before_a_cut_right_at_the_end():
    """miliband-hell-yes: the intro ended at 91.75 with a camera cut at 91.77 (to an end card); the settle must not
    run past it."""
    from edit_engine.story import settle_limit

    assert settle_limit([91.77], 91.75, 101.8) <= 91.77 - 1.0 / FPS + 1e-9
    assert abs(settle_limit([92.3], 91.75, 101.8) - (92.3 - 1.0 / FPS)) < 1e-9
    assert abs(settle_limit([], 91.75, 92.0) - (92.0 - 1.0 / FPS)) < 1e-9
    assert abs(settle_limit([91.0, 93.0], 91.75, 101.8) - (93.0 - 1.0 / FPS)) < 1e-9

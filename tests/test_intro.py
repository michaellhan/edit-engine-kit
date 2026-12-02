"""create --intro: the user's own clip opens every design and the music's drop lands on the cut after it."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from edit_engine.ai.design import EditDesign, Moment, ShotChoice
from edit_engine.compiler import CompileInputs, MusicRef, SoundbiteRef, bars_of, compile_design, music_option
from edit_engine.intro import INTRO_ID, force_intro, intro_soundbite, intro_words, parse_intro, register
from edit_engine.styles import load_style

FPS = 30


def test_parse_intro():
    s = parse_intro("clips/karp.mp4@12.5-31")
    assert (Path(s.path) == Path("clips/karp.mp4"), s.start, s.end) == (True, 12.5, 31.0)
    assert parse_intro("a.mp4@1:02.5-1:20").start == pytest.approx(62.5)
    assert parse_intro("a.mp4@-10").start is None and parse_intro("a.mp4@-10").end == 10
    whole = parse_intro("a.mp4")
    assert whole.start is None and whole.end is None
    with pytest.raises(ValueError):
        parse_intro("a.mp4@10-5")


WORDS = [("one", 0.5, 0.8), ("of", 0.85, 1.0), ("the", 1.05, 1.2), ("things", 1.3, 1.7), ("you", 3.0, 3.2),
         ("die.", 3.25, 3.6), ("next", 3.62, 4.0)]


def test_intro_soundbite_edges_stay_off_neighbouring_words():
    span = intro_words(WORDS, 2.5, 3.61)
    assert [w[0] for w in span] == ["you", "die."]
    sb = intro_soundbite("src.mp4", span, WORDS, 10.0)
    assert sb.id == INTRO_ID and sb.text == "you die."
    assert sb.start == pytest.approx(3.0 - 0.08)
    assert sb.end == pytest.approx(3.62)  # the tail stops where "next" starts
    assert intro_words(WORDS, None, None) == WORDS


def _lib(segments, mezz):
    return SimpleNamespace(segments=segments, soundbites={}, speaker_segments={}, soundbite_options=[], intro=None)


def test_register_speech_and_visual(segments):
    src = segments[0].source
    lib = _lib(segments, src)
    intro = register(lib, parse_intro(f"{src}@0-2"), src, [("hello", 0.3, 0.6), ("there", 0.7, 1.1)], 5.0)
    assert intro["kind"] == "speech" and INTRO_ID in lib.soundbites and lib.soundbite_options[0].id == INTRO_ID
    assert lib.speaker_segments[INTRO_ID] in {s.id for s in segments if s.source == src}
    lib2 = _lib(segments, src)
    vis = register(lib2, parse_intro(src), src, [], 5.0)
    assert vis["kind"] == "visual" and vis["segments"] and INTRO_ID not in lib2.soundbites


def _music(music_analysis, drop_bar=None):
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    return {"track": MusicRef(opt, music_analysis, ref_drop_bar=drop_bar)}


def _design(ids):
    return EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="hook", intent="i", length=2, shots=[ShotChoice(segment_id=ids[0])]),
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id=INTRO_ID, music="duck"),
        Moment(name="drop", intent="i", length=4, music="silent", music_jump_to_bar=7,
               shots=[ShotChoice(segment_id=ids[1]), ShotChoice(segment_id=ids[2])]),
    ])


def test_force_intro_speech(music_analysis, segments):
    ids = [s.id for s in segments if s.usable]
    intro = {"kind": "speech", "id": INTRO_ID, "seconds": 1.1, "text": "we will win"}
    d = force_intro(_design(ids), intro, _music(music_analysis, drop_bar=4))
    assert d.moments[0].soundbite_id == INTRO_ID and d.moments[0].music == "build_under"
    assert [m.soundbite_id for m in d.moments].count(INTRO_ID) == 1  # not used twice
    assert d.start_bar == 4
    assert d.moments[1].name == "hook" and d.moments[1].music == "play" and d.moments[1].music_jump_to_bar is None
    assert force_intro(d, intro, _music(music_analysis, drop_bar=4)) == d  # idempotent


def test_force_intro_visual(music_analysis, segments):
    ids = [s.id for s in segments if s.usable]
    bar_s = 4 * 60 / music_analysis.tempo
    intro = {"kind": "visual", "segments": [ids[5]], "seconds": 2.2 * bar_s}
    d = force_intro(_design(ids), intro, _music(music_analysis, drop_bar=6))
    head = d.moments[0]
    assert head.length_unit == "bars" and head.length == 2 and [s.segment_id for s in head.shots] == [ids[5]]
    assert d.start_bar == 4  # 2 bars of intro end on bar 6


def test_intro_drop_lands_on_the_cut(music_analysis, segments):
    """Compiled: one music piece pre-lapped under the user's clip, and the reference's drop bar arrives on the
    frame after it."""
    from tests.test_compiler import _readable_copies

    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    spk = next(s for s in segments if s.usable)
    words = [("we", spk.start + 0.2, spk.start + 0.4), ("will", spk.start + 0.45, spk.start + 0.7),
             ("win", spk.start + 0.75, spk.start + 1.3)]
    sb = {INTRO_ID: SoundbiteRef(id=INTRO_ID, path=spk.source, start=words[0][1], end=words[-1][2],
                                 text="we will win", words=words)}
    music = _music(music_analysis, drop_bar=4)
    d = force_intro(_design(ids), {"kind": "speech", "id": INTRO_ID, "seconds": 1.1, "text": "we will win"}, music)
    plan = compile_design(CompileInputs(design=d, music=music, soundbites=sb, segments=segments,
                                        style=load_style("corporate_dystopia"), black_path="black.mp4",
                                        speaker_segments={INTRO_ID: spk.id}))
    mix = plan.audio.mix
    first = plan.clips[0]
    assert first.source.segment_id == spk.id
    drop_at = first.from_frame + first.duration_frames
    assert mix.dialogue[0].at_frame == 0
    bars = bars_of(music_analysis)
    assert abs(mix.music[0].src_start + (drop_at - mix.music[0].at_frame) / FPS - bars[4]) < 1.5 / FPS


def test_reference_drop_beats_the_lyric_guard(music_analysis, segments):
    """The Honnold reference enters its song on the drop although whisper times a sung line as starting just
    before it: on a ref-music track the reference's drop is kept (no shift to a 'clean' earlier bar)."""
    from tests.test_compiler import _readable_copies

    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    spk = next(s for s in segments if s.usable)
    words = [("we", spk.start + 0.2, spk.start + 0.4), ("win", spk.start + 0.45, spk.start + 1.3)]
    sb = {INTRO_ID: SoundbiteRef(id=INTRO_ID, path=spk.source, start=words[0][1], end=words[-1][2],
                                 text="we win", words=words)}
    bars = bars_of(music_analysis)
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    vox = [(bars[4] - 0.3, bars[4] + 1.5, "so get away another way")]  # the line straddles the drop
    music = {"track": MusicRef(opt, music_analysis, vox, ref_drop_bar=4)}
    d = force_intro(_design(ids), {"kind": "speech", "id": INTRO_ID, "seconds": 1.1, "text": "we win"}, music)
    plan = compile_design(CompileInputs(design=d, music=music, soundbites=sb, segments=segments,
                                        style=load_style("corporate_dystopia"), black_path="black.mp4",
                                        speaker_segments={INTRO_ID: spk.id}))
    first = plan.clips[0]
    drop_at = first.from_frame + first.duration_frames
    m0 = plan.audio.mix.music[0]
    assert abs(m0.src_start + (drop_at - m0.at_frame) / FPS - bars[4]) < 1.5 / FPS
    assert any("reference edit's drop" in n for n in plan.meta.notes)


def test_director_note_asks_for_a_real_montage_after_the_intro():
    """AI reviewer, 2026-11-29: long intros left 2-7 s of montage and a held still at the end."""
    from edit_engine.intro import director_note

    speech = director_note({"kind": "speech", "seconds": 12.1, "text": "every warrior"})
    visual = director_note({"kind": "visual", "segments": ["a#1"], "seconds": 6})
    for note in (speech, visual):
        assert "AFTER the intro" in note and "at least 6 different shots" in note and "still photo" in note

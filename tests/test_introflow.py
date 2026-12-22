"""introflow: the user's standing rules for the talking intro -- the song is heard from the intro's first frame
(bed_lift, lead_fill) and the cut into the edit flows (flow_cut)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

from edit_engine.edl import Clip, ClipSource, Keyframe, MusicPiece, Track
from edit_engine.introflow import FLOW_PUSH, bed_lift, flow_cut, lead_fill
from edit_engine.story import FPS, Shot, Song, StorySpec, build_plan


def _song(path: Path, quiet_s: float, loud_s: float, quiet_db: float = -32.0, loud_db: float = -14.0) -> str:
    sr = 16000
    rng = np.random.default_rng(3)

    def part(secs: float, db: float) -> np.ndarray:
        return rng.standard_normal(int(secs * sr)) * 10 ** (db / 20)

    x = np.concatenate([part(quiet_s, quiet_db), part(loud_s, loud_db)]).astype(np.float32)
    sf.write(path, np.stack([x, x], 1), sr)
    return str(path)


def test_bed_lift_raises_a_quiet_opening_and_leaves_the_rest(tmp_path):
    """The Bond case: 6 s of a quiet intro under the talking clip, then the beat 13+ dB louder. The quiet stretch
    is lifted so the song is heard from frame 0; the loud part and the run-up to the cut are left alone."""
    path = _song(tmp_path / "s.wav", 6.0, 14.0)
    piece = MusicPiece(path=path, src_start=0.0, src_end=16.0, at_frame=0)
    lift = bed_lift([piece], 0, 16 * FPS, FPS)
    assert lift and lift[0].from_frame == 0
    assert all(x.lowpass_from_hz == 0 and 0 < x.gain_db <= 12 for x in lift)
    assert max(x.gain_db for x in lift if x.from_frame < 4 * FPS) >= 8  # ~18 dB under the body, lifted
    assert all(x.from_frame < 7 * FPS for x in lift)  # the loud part is not touched
    # silence stays silent; a song already at its level needs nothing
    assert bed_lift([piece.model_copy(update={"path": _song(tmp_path / "z.wav", 6.0, 6.0, -90.0, -90.0)})],
                    0, 10 * FPS, FPS) == []
    assert bed_lift([piece.model_copy(update={"path": _song(tmp_path / "f.wav", 6.0, 10.0, -14.0, -14.0)})],
                    0, 14 * FPS, FPS) == []


def test_bed_lift_keeps_the_song_dynamics_right_before_the_cut(tmp_path):
    path = _song(tmp_path / "q.wav", 12.0, 20.0)  # quiet all the way to the cut at 10 s
    lift = bed_lift([MusicPiece(path=path, src_start=0.0, src_end=12.0, at_frame=0)], 0, 10 * FPS, FPS)
    assert lift and max(x.to_frame for x in lift) <= 10 * FPS - round(1.5 * FPS)


def test_lead_fill_loops_the_opening_bars_seamlessly_and_keeps_the_drop_frame():
    beat = 60 / 128
    beats = [0.25 + k * beat for k in range(64)]
    main = MusicPiece(path="m.wav", src_start=0.0, src_end=20.0, at_frame=100, fade_in_frames=4)
    loops, main2 = lead_fill(main, 0, beats, 128.0, FPS)
    assert loops and loops[0].at_frame == 0
    # the trimmed main keeps the song-to-timeline mapping (the drop stays on its frame) and starts on beat 1
    assert abs((main2.src_start - main2.at_frame / FPS) - (main.src_start - main.at_frame / FPS)) < 1e-6
    assert beats[0] <= main2.src_start < beats[0] + 1 / FPS
    pieces = [*loops, main2]
    for p, q in zip(pieces, pieces[1:], strict=False):  # contiguous to the sample
        assert abs(p.at_frame / FPS + (p.src_end - p.src_start) - q.at_frame / FPS) < 1e-5
    # every copy is in bar phase with the song (two-bar loop from the first beat)
    loop = 8 * beat
    t_b0 = main.at_frame / FPS - main.src_start + beats[0]
    for p in loops:
        phase = ((p.src_start - beats[0]) - (p.at_frame / FPS - t_b0)) % loop
        assert min(phase, loop - phase) < 1e-4
    assert lead_fill(main.model_copy(update={"at_frame": 1}), 0, beats, 128.0, FPS) == ([], main.model_copy(
        update={"at_frame": 1}))


def _clip(i: int, at: int, n: int) -> Clip:
    return Clip(id=f"c{i:03d}", src=f"clips/c{i:03d}.mp4", from_frame=at, duration_frames=n,
                source=ClipSource(path="x.mp4", start=0.0, duration=n / FPS, segment_id="x"))


def test_flow_cut_pushes_in_settles_out_and_swells():
    clips = [_clip(0, 0, 60), _clip(1, 60, 30), _clip(2, 90, 30)]
    tracks, sfx = [], []
    notes = flow_cut(clips, tracks, sfx, 60, FPS, 0.5)
    push, settle = tracks
    assert push.target == "c000" and push.keyframes[0].value == 1.0 and push.keyframes[-1].frame == 60
    assert push.keyframes[-1].value == FLOW_PUSH and 60 - push.keyframes[0].frame == 15
    assert settle.target == "c001" and settle.keyframes[0].frame == 60 and settle.keyframes[0].value == FLOW_PUSH
    assert settle.keyframes[-1].value == 1.0 and 6 <= settle.keyframes[-1].frame - 60 <= 12
    assert [(x.kind, x.at_frame) for x in sfx] == [("reverse", 60)] and notes
    # already moving (a designed punch) or already swelling: left alone
    tracks = [Track(target="c001", prop="scale", keyframes=[Keyframe(frame=60, value=1.1, easing="hold"),
                                                            Keyframe(frame=67, value=1.0)])]
    sfx = [x.model_copy() for x in sfx]
    flow_cut(clips, tracks, sfx, 60, FPS, 0.5)
    assert [t.target for t in tracks] == ["c001", "c000"] and len(sfx) == 1


def test_story_song_plays_from_the_first_frame_and_the_cut_flows(kit, music_analysis, tmp_path):
    """A story longer than the song's lead before its drop: the song used to start partway into the talking
    clip; now its opening bars loop under the start, the drop still lands on the first montage frame, and the
    cut into the montage pushes in, settles and swells."""
    root = Path(kit["root"])
    beats = music_analysis.beats
    drop = beats[2]
    spec = StorySpec(name="t", topic="t", style="loco_nba", canvas="vertical",
                     song=Song(path="music.wav", drop=drop),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=3.0)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5), Shot(src="footage/portrait.mp4", start=1.0)],
                     montage_beats=2)
    plan = build_plan(spec, root, tmp_path)
    story_frames = 90
    music = plan.audio.mix.music
    assert music[0].at_frame == 0 and len(music) >= 2
    for p, q in zip(music, music[1:], strict=False):
        assert abs(p.at_frame / FPS + (p.src_end - p.src_start) - q.at_frame / FPS) < 1e-5
    main = music[-1]
    assert abs(main.src_start + (story_frames - main.at_frame) / FPS - drop) < 1e-3  # drop on the cut
    assert any("loop under the start" in n for n in plan.meta.notes)
    first = plan.clips[1]
    assert first.from_frame == story_frames
    assert any(t.target == first.id and t.prop == "scale" for t in plan.tracks)
    assert any(x.kind == "reverse" and x.at_frame == story_frames for x in plan.audio.mix.sfx)
    assert build_plan(spec, root, tmp_path).model_dump() == plan.model_dump()  # deterministic
    quiet = spec.model_copy(update={"song": spec.song.model_copy(update={"swell": False})})
    assert not build_plan(quiet, root, tmp_path).audio.mix.sfx  # song.swell off: no sound effect into the drop


def test_bed_level_raises_a_duck_that_buries_the_song_and_never_deepens_one(tmp_path):
    """The flagged transitions sat the song -17..-20 dB under the voice; loved ones -14..-16. A duck that buries it
    is made shallower so the song sits ~BED_TARGET_DB under the voice; a song already loud enough is left alone,
    and a song that is silent under the intro (enters on the drop) stays silent."""
    from edit_engine.edl import AudioMix, DialoguePiece
    from edit_engine.introflow import BED_TARGET_DB, bed_level

    sr = 48000
    rng = np.random.default_rng(5)
    song = tmp_path / "song.wav"
    sf.write(song, np.stack([rng.standard_normal(12 * sr) * 0.1] * 2, 1).astype(np.float32), sr)
    talk = tmp_path / "talk.wav"
    sf.write(talk, (rng.standard_normal(8 * sr) * 0.1).astype(np.float32), sr)

    def mix(duck):
        return AudioMix(music=[MusicPiece(path=str(song), src_start=0.0, src_end=12.0, at_frame=0)],
                        dialogue=[DialoguePiece(path=str(talk), src_start=1.0, src_end=6.0, at_frame=0,
                                                duck_db=duck)])

    m = mix(-30.0)
    notes = bed_level(m, FPS, 10 * FPS, cache_dir=tmp_path / "cache")
    assert notes and -30.0 < m.dialogue[0].duck_db <= 0.0
    again = mix(m.dialogue[0].duck_db)  # now at the target: nothing more to do
    assert bed_level(again, FPS, 10 * FPS, cache_dir=tmp_path / "cache") == []
    loud = mix(0.0)
    assert bed_level(loud, FPS, 10 * FPS, cache_dir=tmp_path / "cache", target_db=BED_TARGET_DB - 40) == []
    assert loud.dialogue[0].duck_db == 0.0  # never deepened


def test_clean_handovers_lands_the_intro_on_its_voice_and_keeps_scene_rooms():
    from edit_engine.edl import DialoguePiece
    from edit_engine.introflow import CLEAN_IN_S, CLEAN_OUT_S, clean_handovers

    a = DialoguePiece(path="x", src_start=0.0, src_end=3.0, at_frame=0)  # 90 f, then b right after (one scene)
    b = DialoguePiece(path="x", src_start=4.0, src_end=7.0, at_frame=90)  # 90 f, then the drop
    c = DialoguePiece(path="y", src_start=0.0, src_end=2.0, at_frame=400)  # a line mid-edit
    v = DialoguePiece(path="z", src_start=0.0, src_end=2.0, at_frame=600, voice_only=True)
    notes = clean_handovers([a, b, c, v], FPS, 0.5, 900)
    assert a.clean_out_frames == 0 and b.clean_in_frames == 0  # back to back: the room carries through
    assert round(CLEAN_OUT_S[0] * FPS) <= b.clean_out_frames <= round(CLEAN_OUT_S[1] * FPS)
    assert c.clean_in_frames == round(CLEAN_IN_S * FPS) and c.clean_out_frames > 0
    assert v.clean_out_frames == v.clean_in_frames == 0 and len(notes) == 2
    end = DialoguePiece(path="x", src_start=0.0, src_end=3.0, at_frame=810)  # ends the video: room to the end
    clean_handovers([end], FPS, 0.5, 900)
    assert end.clean_out_frames == 0


def test_settle_end_lets_the_last_word_die_away_before_the_cut():
    """gladiator: "never cut off ending of intros some silence is fine". The picture runs on LAND_SETTLE_S after
    the last word's decay (never past `limit`); the sound stops before the next word."""
    from edit_engine import soundbites as sb
    from edit_engine.introflow import LAND_GUARD_S, LAND_SETTLE_S, settle_end

    sr = sb.ENV_SR
    rng = np.random.default_rng(23)

    def speech(secs):
        return (rng.standard_normal(int(secs * sr)) * 0.3).astype(np.float32)

    x = np.concatenate([np.zeros(int(0.5 * sr)), speech(0.6), np.zeros(int(0.9 * sr)), speech(0.4),
                        np.zeros(int(0.5 * sr))])  # word 0.5-1.1, next word 2.0-2.4
    env = sb.envelope_from_array(x, sr)
    words = [("entertained?", 0.52, 1.02), ("Are", 2.02, 2.4)]
    pic, aud = settle_end(env, words, 1.05)
    assert 1.1 + LAND_SETTLE_S - 0.06 <= pic <= 1.1 + LAND_SETTLE_S + 0.08 and aud == pic
    pic, aud = settle_end(env, words, 1.05, settle_s=1.2)  # a long settle reaches the next word: sound stops first
    assert pic > aud and aud <= 2.0 - LAND_GUARD_S + 0.03
    assert settle_end(env, words, 1.05, limit=1.2)[0] == 1.2  # the source's next camera cut bounds the picture
    assert settle_end(env, words, 1.6) == (1.6, 1.6) or settle_end(env, words, 1.6)[0] >= 1.6  # never earlier


def test_a_song_opening_on_silence_starts_where_it_is_heard(tmp_path):
    """tiger-2019-masters-return-of-the-mack (2026-11-30, "audio at start broken"): the song file opened on 4.1 s of
    digital silence and the edit played it from song time 0. The song now starts where it is audible, its first
    bars looping back to frame 0; the song-to-timeline mapping (the drop's frame) is unchanged."""
    from edit_engine.introflow import audible_start, skip_lead_silence

    sr = 16000
    x = np.concatenate([np.zeros(3 * sr), np.random.default_rng(1).standard_normal(17 * sr) * 0.1]).astype(np.float32)
    path = tmp_path / "late.wav"
    sf.write(path, np.stack([x, x], 1), sr)
    assert abs(audible_start(path) - 3.0) <= 0.05
    beats = [i * 0.5 for i in range(40)]
    main = MusicPiece(path=str(path), src_start=0.0, src_end=20.0, at_frame=0, fade_in_frames=4)
    loops, main2, skipped = skip_lead_silence(main, beats, 120.0, FPS)
    assert loops and loops[0].at_frame == 0 and abs(skipped - 3.0) <= 0.05
    assert all(p.src_start >= 3.0 - 1e-6 for p in [*loops, main2])  # nothing from the silence
    for p, q in zip([*loops, main2], [*loops[1:], main2], strict=False):  # back to back, no gap
        assert abs(p.at_frame / FPS + (p.src_end - p.src_start) - q.at_frame / FPS) < 1e-5
    assert abs(main2.at_frame / FPS - main2.src_start) < 1e-6  # song time 0 still sits at frame 0
    heard = MusicPiece(path=str(path), src_start=5.0, src_end=20.0, at_frame=0)
    assert skip_lead_silence(heard, beats, 120.0, FPS) == ([], heard, 0.0)  # starts on sound: untouched


def test_a_silent_story_keeps_the_song_opening_as_it_is(kit, music_analysis, tmp_path, monkeypatch):
    """kipchoge-first-human-under-two-hours (2026-11-30, "audio at the start seems distorted"): story shots with no
    sound of their own had the song's soft opening lifted 12 dB (meant for a song under a talking intro), then the
    master's 10 dB on top. The lift now only runs under a story that talks."""
    import edit_engine.introflow as introflow

    calls = []
    monkeypatch.setattr(introflow, "bed_lift", lambda *a, **k: calls.append(a) or [])
    root = Path(kit["root"])
    spec = StorySpec(name="t", topic="t", style="loco_nba", canvas="vertical",
                     song=Song(path="music.wav", drop=music_analysis.beats[6]),
                     story=[Shot(src="footage/dance.mp4", start=0.0, end=2.0)],
                     montage=[Shot(src="footage/cinematic.mp4", start=0.5)])
    build_plan(spec, root, tmp_path)
    assert calls == []

"""droplift.py: the drop is made the loudest moment before the render (offline; synthetic tones)."""

import json
from pathlib import Path

import numpy as np
import soundfile as sf

from edit_engine import droplift
from edit_engine.edl import AudioMix, DialoguePiece, EditPlan, MusicPiece, SfxCue

FPS = 30


def _plan(frames: int, mix: AudioMix) -> EditPlan:
    fx = json.loads((Path(__file__).parent / "fixtures" / "edit_plan.sample.json").read_text())
    plan = EditPlan.model_validate(fx)
    plan.duration_frames = frames
    plan.audio.mix = mix
    return plan


def test_lower_before_splits_the_music_on_the_drop_and_leaves_the_drop_alone():
    mix = AudioMix(music=[MusicPiece(path="s.wav", src_start=10.0, src_end=16.0, at_frame=0, fade_in_frames=5,
                                     fade_out_frames=9)],
                   dialogue=[DialoguePiece(path="v.mp4", src_start=1.0, src_end=3.0, at_frame=0),
                             DialoguePiece(path="v.mp4", src_start=5.0, src_end=6.0, at_frame=150)],
                   sfx=[SfxCue(kind="riser", at_frame=120), SfxCue(kind="whoosh", at_frame=60)])
    plan = _plan(180, mix)
    droplift.lower_before(plan, 120, 3.0)
    a, b = plan.audio.mix.music
    assert (a.src_start, a.src_end, a.at_frame, a.gain_db, a.fade_in_frames, a.fade_out_frames) == (10.0, 14.0, 0, -3.0, 5, 0)
    assert (b.src_start, b.src_end, b.at_frame, b.gain_db, b.fade_in_frames, b.fade_out_frames) == (14.0, 16.0, 120, 0.0, 0, 9)
    assert [d.gain_db for d in plan.audio.mix.dialogue] == [-3.0, 0.0]
    assert [c.gain_db for c in plan.audio.mix.sfx] == [0.0, -3.0]  # the riser ending ON the drop stays


def test_level_cuts_until_the_drop_clears_the_margin():
    mix = AudioMix(music=[MusicPiece(path="s.wav", src_start=0.0, src_end=6.0, at_frame=0)])
    plan = _plan(180, mix)
    calls = []

    def measure(p):  # the build sits at -9 dB plus its cut, the drop at -10 (a limiter claws back 0.4 per pass)
        calls.append(1)
        pre = -9.0 + p.audio.mix.music[0].gain_db
        db = np.full(60, -10.0 + 0.4 * (len(calls) - 1))
        db[:40] = pre
        return db

    notes = droplift.level(plan, 120, Path("."), measure=measure)
    assert droplift.MARGIN_DB <= -10.0 + 0.4 * (len(calls) - 1) - (-9.0 + plan.audio.mix.music[0].gain_db)
    assert "lowered" in notes[0] and len(plan.audio.mix.music) == 2 and plan.audio.mix.music[1].gain_db == 0.0
    quiet = _plan(180, AudioMix(music=[MusicPiece(path="s.wav", src_start=0.0, src_end=6.0, at_frame=0)]))
    ok = droplift.level(quiet, 120, Path("."), measure=lambda p: np.r_[np.full(40, -20.0), np.full(20, -9.0)])
    assert "lowered" not in ok[0] and len(quiet.audio.mix.music) == 1


def test_the_real_mix_and_master_get_a_flat_song_a_drop(tmp_path):
    sr = 48000
    t = np.arange(int(6 * sr)) / sr
    tone = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    sf.write(tmp_path / "flat.wav", np.c_[tone, tone], sr)
    plan = _plan(180, AudioMix(music=[MusicPiece(path=str(tmp_path / "flat.wav"), src_start=0.0, src_end=6.0,
                                                 at_frame=0)], target_lufs=-14.0))
    before = droplift.lift(droplift.mastered_curve(plan, tmp_path), 4.0)
    assert abs(before) < 0.5  # one level all through: no drop at all
    notes = droplift.level(plan, 120, tmp_path)
    after = droplift.lift(droplift.mastered_curve(plan, tmp_path), 4.0)
    assert after >= droplift.MARGIN_DB - 0.3 and "lowered" in notes[0]


def gain_curve(plan: EditPlan, drop_frame: int | None, pre: float = -9.0, post: float = -10.0) -> np.ndarray:
    """A stand-in for droplift.mastered_curve (no mixing or mastering): each taste HOP window plays at `pre` dB
    before the drop and `post` from it, plus the gain of the music or dialogue piece there (the louder; silence
    where none plays). A build 1 dB over its drop is lifted by one 3.3 dB cut to +2.3. `drop_frame` None: the
    plan's own (droplift.drop_frame)."""
    from edit_engine.taste import HOP

    drop_frame = droplift.drop_frame(plan) if drop_frame is None else drop_frame
    n = int(plan.duration_frames / plan.fps / HOP)
    db = np.full(n, -90.0)
    for k in range(n):
        f = k * HOP * plan.fps
        for m in [*plan.audio.mix.music, *plan.audio.mix.dialogue]:
            if m.at_frame <= f < m.at_frame + (m.src_end - m.src_start) * plan.fps:
                db[k] = max(db[k], (pre if f < drop_frame else post) + m.gain_db)
    return db


def fake_master(monkeypatch, drop_frame: int | None, calls: list | None = None) -> None:
    """Every droplift measurement in the code under test reads gain_curve instead of the real mix + master."""
    def measure(plan, cache):
        if calls is not None:
            calls.append(Path(cache))
        return gain_curve(plan, drop_frame)

    monkeypatch.setattr(droplift, "mastered_curve", measure)


def assert_lifted(plan: EditPlan, drop_frame: int, before: dict[int, float]) -> None:
    """A "drop lift:" note with the cut (about 3.3 dB under gain_curve, which puts the build 1 dB over its drop);
    every piece before the drop that much under its built gain (`before`: at_frame -> gain), split on the drop
    frame, and the drop at the gain of the piece it was split from."""
    import re

    note = next(n for n in plan.meta.notes if n.startswith("drop lift:"))
    got = re.search(r"lowered (\d+\.\d) dB -> ([+-]\d+\.\d) dB", note)
    assert got and 3.0 <= float(got[1]) <= 3.5 and float(got[2]) >= droplift.MARGIN_DB - 0.3, note
    cut = float(got[1])
    music = plan.audio.mix.music
    assert any(m.at_frame == drop_frame for m in music), [(m.at_frame, m.src_start) for m in music]
    for m in music:
        if m.at_frame < drop_frame:
            assert m.at_frame + round((m.src_end - m.src_start) * plan.fps) <= drop_frame + 1
            assert abs(m.gain_db - (before[m.at_frame] - cut)) < 1e-6
        elif m.at_frame == drop_frame:
            assert abs(m.gain_db - before[max(k for k in before if k <= drop_frame)]) < 1e-6


def _pieces_gain(plan: EditPlan) -> dict[int, float]:
    return {m.at_frame: m.gain_db for m in plan.audio.mix.music}


def test_guard_levels_at_the_drop_the_taste_check_measures(monkeypatch):
    from edit_engine.edl import Clip, ClipSource

    mix = AudioMix(music=[MusicPiece(path="s.wav", src_start=0.0, src_end=6.0, at_frame=0, gain_db=-1.0)])
    plan = _plan(180, mix)

    def clip(i, at, n, section):
        return Clip(id=f"c{i}", src=f"clips/c{i}.mp4", from_frame=at, duration_frames=n, section=section,
                    source=ClipSource(path="v.mp4", start=0.0, duration=n / FPS, segment_id="v"))

    plan.clips = [clip(0, 0, 90, "hook"), clip(1, 90, 45, "drop"), clip(2, 135, 45, "drop")]
    built = _pieces_gain(plan)
    seen: list = []
    fake_master(monkeypatch, 90, seen)
    assert droplift.drop_frame(plan) == 90
    plan.meta.notes = droplift.guard(plan, Path("cache/audio"))
    assert_lifted(plan, 90, built)
    assert seen and all(c == Path("cache/audio") for c in seen)
    # an edit that opens on its drop has nothing to level; no mixed audio, nothing either
    opens = _plan(180, AudioMix(music=[MusicPiece(path="s.wav", src_start=0.0, src_end=6.0, at_frame=0)]))
    opens.clips = [clip(0, 0, 90, "drop"), clip(1, 90, 90, "drop")]
    assert droplift.drop_frame(opens) is None and droplift.guard(opens, Path(".")) == []
    plan.audio.mix = None
    assert droplift.guard(plan, Path(".")) == []


def test_guard_never_blocks_and_leaves_the_mix_as_built(monkeypatch):
    from edit_engine.edl import Clip, ClipSource

    plan = _plan(180, AudioMix(music=[MusicPiece(path="s.wav", src_start=0.0, src_end=6.0, at_frame=0)]))
    plan.clips = [Clip(id=f"c{i}", src=f"clips/c{i}.mp4", from_frame=at, duration_frames=90, section=s,
                       source=ClipSource(path="v.mp4", start=0.0, duration=3.0, segment_id="v"))
                  for i, (at, s) in enumerate([(0, "story"), (90, "montage")])]
    calls = []

    def broken(p, cache):  # the first measurement works, the one after the cut fails
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("decoder gone")
        return gain_curve(p, 90)

    monkeypatch.setattr(droplift, "mastered_curve", broken)
    built = plan.audio.mix.model_dump()
    notes = droplift.guard(plan, Path("."))
    assert notes == ["drop lift: not measured (decoder gone)"]
    assert plan.audio.mix.model_dump() == built


def test_a_drop_still_short_says_whether_the_cap_or_the_passes_stopped_it():
    def clawed(share):  # the master gives back (1 - share) of every cut to the build
        def measure(p):
            db = np.full(60, -10.0)
            db[:40] = -9.0 + share * p.audio.mix.music[0].gain_db
            return db
        return measure

    for share, why in ((0.3, f"{droplift.PASSES} passes"), (0.1, f"cap {droplift.MAX_CUT_DB:.0f} dB")):
        plan = _plan(180, AudioMix(music=[MusicPiece(path="s.wav", src_start=0.0, src_end=6.0, at_frame=0)]))
        note = droplift.level(plan, 120, Path("."), measure=clawed(share))[0]
        assert note.endswith(f"(still short of +{droplift.MARGIN_DB:.0f}: {why})"), note

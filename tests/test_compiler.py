"""Design -> frames: the compiler's timing rules on the synthetic music (exact beat grid known)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from edit_engine.ai.design import (
    DesignInputs,
    EditDesign,
    EffectChoice,
    Moment,
    SfxChoice,
    ShotChoice,
    SoundbiteOption,
    TextChoice,
    design_prompt,
    heuristic_designs,
)
from edit_engine.compiler import (
    SOUNDBITE_TAIL_FRAMES,
    CompileInputs,
    MusicRef,
    SoundbiteRef,
    bars_of,
    compile_design,
    music_option,
)
from edit_engine.styles import load_style

FPS = 30


def _inputs(music_analysis, segments, design, soundbites=None):
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    segs = [s for s in segments if s.usable]
    sb = soundbites or {}
    speaker = {}
    if sb:
        seg = segs[0]
        speaker = {k: seg.id for k in sb}
    return CompileInputs(design=design, music={"track": MusicRef(opt, music_analysis)}, soundbites=sb,
                         segments=segments, style=load_style("corporate_dystopia"), black_path="black.mp4",
                         speaker_segments=speaker)


def _readable_copies(segments):
    out = [s.__class__(**s.to_dict()) for s in segments]
    for s in out:
        s.tags, s.brightness = {"shot_type": "close", "subjects": ["subject"], "visual_impact": 0.8,
                                "source": "gemini"}, 0.5
    return out


def _one_per_shot(segs):
    """Usable segment ids, one per camera shot (a design never uses one camera shot twice: _no_repeat_shots)."""
    return list({(s.source, s.shot_index): s.id for s in segs if s.usable}.values())


def _beat_frames(a, start_bar=0):
    bars = bars_of(a)
    t0 = bars[start_bar]
    return {round((b - t0) * FPS) for b in a.beats if b >= t0 - 0.02}


def test_cuts_land_on_beats_and_rhythm_is_honoured(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    ids = [s.id for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0], beats=1.0),
                                                       ShotChoice(segment_id=ids[1], beats=1.0),
                                                       ShotChoice(segment_id=ids[2])]),
        Moment(name="b", intent="i", length_unit="bars", length=1,
               shots=[ShotChoice(segment_id=ids[3], beats=2), ShotChoice(segment_id=ids[4], beats=2)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    grid = _beat_frames(music_analysis, 1)
    cuts = plan.cut_frames()
    assert len(cuts) == 4
    for c in cuts:  # every cut within one frame of a measured beat
        assert min(abs(c - g) for g in grid) <= 1, (c, sorted(grid)[:12])
    # first moment = 4 beats, shots 1 + 1 + 2 beats
    beat = 60 / music_analysis.tempo * FPS
    assert abs(plan.clips[0].duration_frames - beat) <= 2
    assert abs(plan.clips[2].duration_frames - 2 * beat) <= 2
    assert sum(c.duration_frames for c in plan.clips) == plan.duration_frames
    assert len(plan.audio.mix.music) == 1  # continuous music


def test_silent_quote_pauses_music_and_jump_resumes_at_bar(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    ids = [s.id for s in segments if s.usable]
    words = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win", 1.55, 2.10)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.1, text="we will win", words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="intro", intent="i", length=2, shots=[ShotChoice(segment_id=ids[0])]),
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="silent",
               align_end="free"),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=ids[1], transition_in="whip"), ShotChoice(segment_id=ids[2])],
               effects=[EffectChoice(kind="flash")], sfx=[SfxChoice(kind="impact")],
               texts=[TextChoice(text="WIN", preset="impact")]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    mix = plan.audio.mix
    assert len(mix.music) == 2
    bars = bars_of(music_analysis)
    assert abs(mix.music[1].src_start - bars[2]) < 1e-3  # jumped to bar 2
    quote_clip = plan.clips[1]
    assert quote_clip.source.start == 1.0  # lip sync: in-point is the quote start
    assert quote_clip.duration_frames == 33 + SOUNDBITE_TAIL_FRAMES  # ceil(1.1 s * 30) + tail, free alignment in silence
    assert mix.music[1].at_frame == quote_clip.from_frame + quote_clip.duration_frames
    assert mix.dialogue[0].at_frame == quote_clip.from_frame
    cap = next(t for t in plan.texts if t.preset == "caption")
    assert [w.frame for w in cap.words] == [quote_clip.from_frame + x for x in (0, 8, 16)]
    drop_first = plan.clips[2]
    # quote -> drop: a hard cut, as the references do (the designed whip is dropped)
    assert drop_first.transition_in.kind == "cut" and drop_first.pre_roll == 0
    assert any("hard cut out of the quote" in n for n in plan.meta.notes)
    assert any(i.kind == "flash" and i.frame == drop_first.from_frame for i in plan.impacts)
    assert mix.sfx[0].at_frame == drop_first.from_frame
    # ... and the quote's last beat pushes in on the speaker, landing on the cut
    push = next(t for t in plan.tracks if t.target == quote_clip.id and t.prop == "scale")
    assert push.keyframes[-1].frame == drop_first.from_frame and push.keyframes[-1].value > 1.0
    assert push.keyframes[0].value == 1.0 and push.keyframes[0].frame > quote_clip.from_frame


def test_bad_ids_are_repaired_with_notes(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="nope", start_bar=999, moments=[
        Moment(name="a", intent="i", length=2, shots=[ShotChoice(segment_id="missing#0"),
                                                       ShotChoice(segment_id="black")]),
        Moment(name="q", intent="i", length_unit="soundbite", soundbite_id="ghost"),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    notes = " ".join(plan.meta.notes)
    assert "music 'nope' unknown" in notes and "start_bar 999" in notes
    assert "unknown segment 'missing#0'" in notes and "unknown soundbite 'ghost'" in notes
    assert plan.clips[1].source.segment_id == "black"
    assert plan.duration_frames > 0


def test_ramps_fit_inside_their_shot(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    ids = [s.id for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", moments=[
        Moment(name="a", intent="i", length=8, shots=[ShotChoice(segment_id=ids[0], speed="velocity_hit"),
                                                       ShotChoice(segment_id=ids[1], speed="fast")]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    by_id = {s.id: s for s in segments}
    through = any("reads on through its source's next cut" in n for n in plan.meta.notes)
    for c in plan.clips:
        seg = by_id[c.source.segment_id]
        held = through and c is plan.clips[-1]  # the outro's held final shot may read on through the next cut
        same = [s for s in segments if s.source == seg.source and s.shot_index in
                (seg.shot_index, seg.shot_index + 1 if held else seg.shot_index)]
        lo, hi = min(s.start for s in same), max(s.end for s in same)
        assert lo - 1e-3 <= c.source.start and c.source.start + c.source.duration <= hi + 1e-3


def test_one_hero_ramp_per_edit_held_long_enough_to_read(music_analysis, segments):
    """Deterrence put ramp_in on a 1-beat drop shot (over before it reads) and other designs ramped twice.
    The drop's first-shot ramp is the one kept, held 2 beats taken from the shot after it; others go normal."""
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", moments=[
        Moment(name="build", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0], beats=2, speed="ramp_in"),
                                                           ShotChoice(segment_id=ids[1], beats=2)]),
        Moment(name="drop", intent="i", length=6, shots=[
            ShotChoice(segment_id=ids[2], beats=1, speed="ramp_in"), ShotChoice(segment_id=ids[3], beats=1),
            ShotChoice(segment_id=ids[4], beats=2, speed="velocity_hit"), ShotChoice(segment_id=ids[5], beats=2)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    ramped = [c for c in plan.clips if c.source.speed_keys]
    assert [c.source.segment_id for c in ramped] == [ids[2]]
    hero = ramped[0]
    beat = 60 / music_analysis.tempo * FPS
    assert abs(hero.duration_frames - 2 * beat) <= 2
    assert ids[3] not in [c.source.segment_id for c in plan.clips]  # folded into the hero
    notes = "\n".join(plan.meta.notes)
    assert "one ramp per edit" in notes and "held 2 beats" in notes

    plain = d.model_copy(update={"moments": [m.model_copy(update={"shots": [x.model_copy(update={"speed": "normal"})
                                                                             for x in m.shots]}) for m in d.moments]})
    plan = compile_design(_inputs(music_analysis, segments, plain))
    assert not any(c.source.speed_keys for c in plan.clips)  # no ramp designed, none added (8 fps playbook)


def test_murky_drop_shots_are_swapped_for_bright_ones_but_backlit_silhouettes_stay(music_analysis, segments):
    """Deterrence's drop opened on a dusk warship (luma 0.22, flat): mud on a phone. Dim AND flat is swapped for
    a bright shot of the same footage; a backlit silhouette (dim but wide luma spread) reads and stays."""
    segments = _readable_copies(segments)
    from edit_engine import qc

    by_src: dict = {}
    for x in segments:
        if x.usable:
            by_src.setdefault(x.source, []).append(x)
    src = next(v for v in by_src.values() if len({y.shot_index for y in v}) >= 3)
    mud, other = src[0], next(v for v in by_src.values() if v is not src)[0]
    for x in segments:
        x.contrast = 0.25
    mud.brightness, mud.contrast = 0.2, 0.1
    other.brightness, other.contrast = 0.24, 0.35  # backlit silhouette: dim, but a wide luma spread
    assert qc.murky(mud) and not qc.murky(other)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", moments=[
        Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=mud.id, beats=2),
                                                          ShotChoice(segment_id=other.id, beats=2)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    used = [c.source.segment_id for c in plan.clips]
    assert mud.id not in used and other.id in used, plan.meta.notes
    assert any("murky (dim and flat) in the drop" in n for n in plan.meta.notes)
    swapped = next(x for x in segments if x.id == used[0])
    assert swapped.source == mud.source and not qc.murky(swapped)
    # the drop's first shot carries the hero ramp: a murky drone swarm (impact 0.9) is not traded for a
    # duller shot (a microscope eye, 0.6); it stays, with a note
    mud.tags = {**mud.tags, "visual_impact": 0.9}
    for x in segments:
        if x is not mud:
            x.tags = {**x.tags, "visual_impact": 0.6}
    ramped = d.model_copy(update={"moments": [d.moments[0].model_copy(update={"shots": [
        ShotChoice(segment_id=mud.id, beats=2, speed="ramp_in"), ShotChoice(segment_id=other.id, beats=2)]})]})
    plan = compile_design(_inputs(music_analysis, segments, ramped))
    assert plan.clips[0].source.segment_id == mud.id, plan.meta.notes
    assert plan.clips[0].source.speed_keys, "hero ramp kept"
    assert any("nothing brighter is as striking (the hero ramp)" in n for n in plan.meta.notes)
    # any murky shot: a duller swap is no improvement (the judge preferred the dusk jet to a cleanroom)
    d2 = d.model_copy(update={"moments": [d.moments[0].model_copy(update={"shots": [
        ShotChoice(segment_id=other.id, beats=2), ShotChoice(segment_id=mud.id, beats=2)]})]})
    plan = compile_design(_inputs(music_analysis, segments, d2))
    assert mud.id in [c.source.segment_id for c in plan.clips], plan.meta.notes
    assert any(f"{mud.id} is murky in the drop; kept" in n for n in plan.meta.notes)


def test_prompt_and_heuristic(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    inp = DesignInputs(topic="Palantir", style_brief="", playbook="", feedback="", music=[opt],
                       soundbites=[SoundbiteOption(id="karp_0", text="we will win", duration=1.1, source="karp")],
                       segments=segments)
    p = design_prompt(inp)
    assert "music_id `track`" in p and "karp_0" in p and "NEVER write seconds" in p
    assert "bar 0" in opt.bar_map
    d = heuristic_designs(inp)[0]
    plan = compile_design(CompileInputs(design=d, music={"track": MusicRef(opt, music_analysis)}, soundbites={},
                                        segments=segments, style=load_style("corporate_dystopia"),
                                        black_path="black.mp4"))
    assert plan.duration_frames > 0 and plan.version == 3


def test_mid_sentence_cutoff_truncates_quote_and_cuts_into_the_word():
    from edit_engine.compiler import SoundbiteRef, truncate_soundbite

    sb = SoundbiteRef(id="k-0001", path="/x.mp4", start=10.0, end=12.0, text="we will kill enemies",
                      words=[("we", 10.0, 10.2), ("will", 10.3, 10.6), ("kill", 10.7, 11.1), ("enemies.", 11.2, 12.0)])
    cut = truncate_soundbite(sb, 1)
    assert cut.id == "k-0001~cut"
    assert abs(cut.end - 11.32) < 1e-9  # 0.12 s into "enemies"
    assert cut.text == "we will kill enemies-"
    assert truncate_soundbite(sb, 4) is sb  # nothing would be left


def test_on_camera_quote_stays_in_sync_past_the_shot_end_and_through_transitions(music_analysis, segments):
    """Regression: a quote longer than the speaker's camera shot, followed by a whip, used to pull the
    in-point back by seconds (_extend_postroll), so the lips no longer matched the words."""
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    from edit_engine.compiler import lipsync_errors

    segs = [s for s in segments if s.usable]
    spk = segs[0]
    words = [(f"w{i}", spk.start + 0.1 + 0.4 * i, spk.start + 0.4 + 0.4 * i) for i in range(12)]
    sb = {"q": SoundbiteRef(id="q", path=spk.source, start=spk.start + 0.1, end=words[-1][2], text="...",
                            words=words)}  # ~4.8 s: longer than a <= 3 s segment
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="q", soundbite_mode="on_camera",
               music="duck", shots=[ShotChoice(segment_id=spk.id, speed="ramp_in", move="push_in")]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=segs[3].id, transition_in="whip"), ShotChoice(segment_id=segs[4].id)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    assert lipsync_errors(plan) == []
    q = plan.clips[0]
    assert q.source.start == sb["q"].start and q.speed == 1.0 and not q.source.speed_keys
    assert plan.audio.mix.dialogue[0].at_frame == q.from_frame


def _long_quote(segments):
    segs = [s for s in segments if s.usable]
    spk = segs[0]
    t0 = spk.start + 0.1
    text = "we build the tools. the adversary knows it. they will be scared of us."
    toks = text.split()
    words = [(w, t0 + 0.42 * i, t0 + 0.42 * i + 0.35) for i, w in enumerate(toks)]  # 14 words, ~5.8 s
    return segs, spk, {"q": SoundbiteRef(id="q", path=spk.source, start=t0, end=words[-1][2], text=text, words=words)}


@pytest.mark.parametrize("mode", ["on_camera", "reveal"])
def test_a_long_quote_cuts_away_and_returns_to_the_speaker_for_the_punchline(music_analysis, segments, mode):
    """The liked references change picture every ~2 s inside a quote; a 6.6 s hold on Karp was the slow hook
    every critic named. on_camera: speaker, cutaways, speaker for the last sentence; reveal: cutaways first.
    Every face piece stays lip-synced, every cut lands on a word start."""
    segments = _readable_copies(segments)
    from edit_engine.compiler import lipsync_errors

    segs, spk, sb = _long_quote(segments)
    away = [segs[5].id, segs[7].id]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="q", soundbite_mode=mode,
               music="duck", shots=[ShotChoice(segment_id=spk.id), *[ShotChoice(segment_id=a) for a in away]],
               texts=[TextChoice(text="ALEX KARP · CEO", preset="subtitle", position="upper")]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=segs[3].id), ShotChoice(segment_id=segs[4].id)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    assert lipsync_errors(plan) == []
    q = sb["q"]
    quote = [c for c in plan.clips if c.role == "quote"]
    kinds = ["face" if c.source.segment_id == spk.id else "broll" for c in quote]
    collapsed = [k for i, k in enumerate(kinds) if i == 0 or kinds[i - 1] != k]
    assert collapsed == (["face", "broll", "face"] if mode == "on_camera" else ["broll", "face"])
    assert {c.source.segment_id for c in quote if c.source.segment_id != spk.id} <= set(away)
    word_frames = {round((ws - q.start) * FPS) for _w, ws, _ in q.words}
    for c in quote[1:]:
        if (c.source.segment_id == spk.id) != (quote[quote.index(c) - 1].source.segment_id == spk.id):
            assert c.from_frame in word_frames  # face <-> cutaway cuts sit on word starts
    last = quote[-1]
    assert last.source.segment_id == spk.id
    assert last.from_frame == round((q.words[8][1] - q.start) * FPS)  # "they will be scared of us."
    assert abs(last.source.start - (q.start + last.from_frame / FPS)) < 1e-3  # in sync
    label = next(t for t in plan.texts if t.text == "ALEX KARP · CEO")  # names the face, never the cutaways
    on_label = [c for c in quote if c.from_frame < label.from_frame + label.duration_frames
                and c.from_frame + c.duration_frames > label.from_frame]
    assert on_label and all(c.source.segment_id == spk.id for c in on_label)
    assert max(c.duration_frames for c in quote) <= 3.2 * FPS  # no long hold


def test_a_short_quote_or_one_without_cutaways_stays_on_camera(music_analysis, segments):
    segments = _readable_copies(segments)
    segs, spk, sb = _long_quote(segments)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="q", soundbite_mode="reveal",
               music="duck", shots=[ShotChoice(segment_id=spk.id)]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2, shots=[ShotChoice(segment_id=segs[3].id)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    assert [c.source.segment_id for c in plan.clips if c.role == "quote"] == [spk.id]
    assert any("reveal without cutaway shots" in n for n in plan.meta.notes)


def _vox_inputs(music_analysis, segments, design, vox, soundbites=None):
    inp = _inputs(music_analysis, segments, design, soundbites)
    ref = inp.music["track"]
    inp.music["track"] = MusicRef(ref.option, ref.analysis, vox)
    return inp


def test_music_never_enters_mid_vocal_line(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    ids = [s.id for s in segments if s.usable]
    bars = bars_of(music_analysis)
    vox = [(bars[2] - 0.5, bars[3] + 0.3, "when you up in the club")]  # a line running over bars 2-3
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=2, moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0])]),
    ])
    plan = compile_design(_vox_inputs(music_analysis, segments, d, vox))
    start = plan.audio.mix.music[0].src_start
    assert not (vox[0][0] + 0.12 < start < vox[0][1] - 0.05), start
    assert min(abs(start - bars[1]), abs(start - bars[4])) < 1e-3  # nearest bar clear of the line
    assert any("mid-line" in n for n in plan.meta.notes)


def test_lyrics_never_play_under_a_quote(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    ids = [s.id for s in segments if s.usable]
    bars = bars_of(music_analysis)
    words = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win", 1.55, 2.10)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.1, text="we will win", words=words)}
    vox = [(bars[0] + 0.3, bars[0] + 1.6, "all eyes on us")]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="duck"),
        Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=ids[1])]),
    ])
    plan = compile_design(_vox_inputs(music_analysis, segments, d, vox, sb))
    from edit_engine import vocals
    m0 = plan.audio.mix.music[0]
    dp = plan.audio.mix.dialogue[0]
    # music audible during the quote must hold no lyrics
    q0 = m0.src_start + (dp.at_frame - m0.at_frame) / FPS
    assert m0.at_frame <= dp.at_frame
    assert vocals.overlap(vox, q0, q0 + (dp.src_end - dp.src_start)) <= 0.25


def test_contiguous_music_pauses_under_a_quote_over_lyrics(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    ids = [s.id for s in segments if s.usable]
    words = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win", 1.55, 2.10)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.1, text="we will win", words=words)}
    a = music_analysis
    vox = [(0.0, a.duration, "la la la")]  # vocals everywhere: no clean bar exists
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="intro", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0])]),
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="duck"),
    ])
    plan = compile_design(_vox_inputs(music_analysis, segments, d, vox, sb))
    dp = plan.audio.mix.dialogue[0]
    for mp in plan.audio.mix.music:  # no music piece is playing while the quote runs
        end = mp.at_frame + round((mp.src_end - mp.src_start) * FPS)
        assert end <= dp.at_frame + 1 or mp.at_frame >= dp.at_frame + 33
    assert any("music paused" in n for n in plan.meta.notes)


def test_black_end_card_is_removed(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    ids = [s.id for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0]), ShotChoice(segment_id="black")]),
        Moment(name="ending", intent="i", length=2, shots=[ShotChoice(segment_id="black")],
               texts=[TextChoice(text="PALANTIR", preset="impact")]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    assert plan.clips[-1].source.segment_id != "black"
    assert not any(t.text == "PALANTIR" for t in plan.texts)
    assert any("end card" in n for n in plan.meta.notes)


def test_outro_holds_to_the_downbeat_hits_and_rings_out(music_analysis, segments):
    """User: "ending a little abrupt, no solid ending clip, make clear it's ending". A montage that stops mid-bar
    is held to the next downbeat, where a last hit lands (boom + soft flash); then the final shot rings out for
    two beats with a slow push while the picture fades to black and the music fades under it."""
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    for d in (EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", ending=e, moments=[
            Moment(name="a", intent="i", length=6, length_unit="beats",
                   shots=[ShotChoice(segment_id=i, beats=2) for i in ids[:3]])]) for e in ("hard_cut", "loop")):
        plan = compile_design(_inputs(music_analysis, segments, d))
        bars = bars_of(music_analysis)
        piece = plan.audio.mix.music[-1]
        hit = next(x for x in plan.audio.mix.sfx if x.kind == "boom")
        hit_t = piece.src_start + (hit.at_frame - piece.at_frame) / FPS
        assert abs(hit_t - bars[2]) < 0.05, plan.meta.notes  # 6 beats in: the hit waits for bar 2
        ring = plan.duration_frames - hit.at_frame
        beat = 60 / music_analysis.tempo * FPS
        assert abs(ring - 2 * beat) <= 2 and piece.fade_out_frames == ring and hit.duration_frames == ring
        assert any(i.kind == "flash" and i.frame == hit.at_frame for i in plan.impacts)
        fade = next(t for t in plan.tracks if t.target == "global" and t.prop == "brightness")
        assert fade.keyframes[-1].frame == plan.duration_frames and fade.keyframes[-1].value == 0
        last = plan.clips[-1]
        assert last.from_frame < hit.at_frame and last.zoom_to > last.zoom_from  # one held shot, pushing in
        assert last.from_frame + last.duration_frames == plan.duration_frames
        assert any(n.startswith("outro: final hit") for n in plan.meta.notes)
        # the hold stays inside its own camera shot: no other picture arrives under the last hit
        seg = next(x for x in segments if x.id == last.source.segment_id)
        same = [x for x in segments if x.source == seg.source and x.shot_index == seg.shot_index]
        assert min(x.start for x in same) - 1e-3 <= last.source.start
        assert last.source.start + last.source.duration <= max(x.end for x in same) + 1e-3


@pytest.mark.parametrize("music", ["silent", "duck"])
def test_outro_after_a_closing_quote_cuts_to_a_payoff_on_the_last_hit(music_analysis, segments, music):
    """A closing quote rings out right after its line, but not on the speaker: held, his mouth moves on under
    the music (Karp's next words) or in silence (with the music out the edit ended in dead air). The last hit
    cuts to the strongest unused payoff shot, which rings out and fades."""
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    words = [("judge", 1.00, 1.30), ("us", 1.35, 1.50), ("by", 1.55, 1.70), ("enemies", 1.75, 2.40)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.4, text="judge us by enemies",
                                 words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=i, beats=2) for i in ids[:2]]),
        Moment(name="close", intent="i", length_unit="soundbite", soundbite_id="karp_0", music=music,
               align_end="free"),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    quote = plan.clips[2]  # two montage shots, then the closing quote
    end_q = quote.from_frame + quote.duration_frames
    last = plan.clips[-1]
    assert last is not quote and last.from_frame == end_q, plan.meta.notes
    assert last.source.segment_id not in {c.source.segment_id for c in plan.clips[:-1]}
    boom = next(x for x in plan.audio.mix.sfx if x.kind == "boom")
    beat = 60 / music_analysis.tempo * FPS
    assert boom.at_frame == end_q and abs((plan.duration_frames - end_q) - 2 * beat) <= 2
    assert any(i.kind == "flash" and i.frame == end_q for i in plan.impacts)
    cap = next(t for t in plan.texts if t.preset == "caption")
    assert cap.from_frame + cap.duration_frames <= end_q  # the captions end with the line
    assert any("the speaker isn't held" in n for n in plan.meta.notes)
    if music != "silent":  # the music plays on under the payoff to the last frame, fading over the ring
        p = plan.audio.mix.music[-1]
        assert abs(p.at_frame + (p.src_end - p.src_start) * FPS - plan.duration_frames) <= 1
        assert p.fade_out_frames == plan.duration_frames - end_q


def test_outro_swaps_a_weak_final_shot_for_a_payoff(music_analysis, segments):
    """A quick silent talking beat may close the montage (<= TALKING_END_MAX_FRAMES), but it can't hold the
    ring-out: the outro ends on the strongest unused shot instead."""
    import dataclasses

    segments = _readable_copies(segments)
    ids = _one_per_shot(segments)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", moments=[
        Moment(name="a", intent="i", length=4, length_unit="beats",
               shots=[ShotChoice(segment_id=ids[0], beats=2), ShotChoice(segment_id=ids[1], beats=2)])])
    inp = _inputs(music_analysis, segments, d)
    weak = compile_design(inp).clips[-1].source.segment_id
    plan = compile_design(dataclasses.replace(inp, talking={weak}))
    assert plan.clips[-1].source.segment_id not in (weak, ids[0]), plan.meta.notes
    assert any(f"outro: weak final shot {weak}" in n for n in plan.meta.notes)
    assert plan.clips[-1].from_frame + plan.clips[-1].duration_frames == plan.duration_frames


def test_revision_drift_rejects_a_different_bet():
    from edit_engine.create import revision_drift

    base = EditDesign(name="t", concept="c", hook_strategy="h", music_id="abba", moments=[])
    assert revision_drift(base, 20.0, base, 22.0) == ""
    assert revision_drift(base, 20.0, base.model_copy(update={"music_id": "abba@slowed"}), 21.0) == ""
    assert "music" in revision_drift(base, 20.0, base.model_copy(update={"music_id": "bad_love"}), 20.0)
    assert "length" in revision_drift(base, 30.0, base, 15.0)


def test_ending_mid_lyric_is_extended_to_the_line_end(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    segs = [s for s in segments if s.usable]
    bars = bars_of(music_analysis)
    # a 4-beat edit from bar 1 ends at bar 2; a lyric runs from just before bar 2 to half a beat past it
    beat = 60 / music_analysis.tempo
    vox = [(bars[2] - 0.6, bars[2] + 0.4 * beat, "money money money")]
    long_seg = max(segs, key=lambda s: s.duration)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=long_seg.id, beats=4)]),
    ])
    inp = _vox_inputs(music_analysis, segments, d, vox)
    plain = compile_design(_inputs(music_analysis, segments, d))
    plan = compile_design(inp)
    assert plan.duration_frames > plain.duration_frames
    assert any("finish the lyric" in n or "mid-line" in n for n in plan.meta.notes)
    m = plan.audio.mix.music[-1]
    assert m.src_end >= vox[0][1] - 0.15 or any("mid-line" in n for n in plan.meta.notes)


def test_ending_trims_back_before_a_lyric_it_cannot_finish(music_analysis, segments):
    segments = _readable_copies(segments)  # timing tests: keep the readability merge out of them
    segs = [s for s in segments if s.usable]
    bars = bars_of(music_analysis)
    beat = 60 / music_analysis.tempo
    # an 8-beat edit from bar 1 ends at bar 3; a long lyric starts 1.5 beats before that and runs on for bars
    vox = [(bars[3] - 1.5 * beat, bars[3] + 8.0, "in the rich man's world")]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="a", intent="i", length=8, shots=[ShotChoice(segment_id=segs[i].id, beats=2) for i in range(4)]),
    ])
    plain = compile_design(_inputs(music_analysis, segments, d))
    plan = compile_design(_vox_inputs(music_analysis, segments, d, vox))
    assert plan.duration_frames < plain.duration_frames
    assert any("stop before the lyric" in n for n in plan.meta.notes)
    assert plan.audio.mix.music[-1].src_end <= vox[0][0] + 0.05
    assert sum(c.duration_frames for c in plan.clips) == plan.duration_frames


def test_outro_finishes_a_sung_line_and_closes_the_next_behind_a_low_pass(music_analysis, segments):
    """All Eyes: the music stopped inside the third "All eyes on us" (a 2-frame fade: chopped). The outro finishes
    the line it is in, lands the hit on the beat after it, and the next line sinks under a closing low-pass."""
    segments = _readable_copies(segments)
    segs = [s for s in segments if s.usable]
    bars = bars_of(music_analysis)
    b = [x for x in music_analysis.beats if x >= bars[0] - 0.02]
    vox = [(b[5], b[7] + 0.1, "all eyes on us"), (b[7] + 0.1, b[9] - 0.1, "all eyes on us"),
           (b[9] - 0.1, b[20], "i wanna scream and shout")]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="a", intent="i", length=6, length_unit="beats",
               shots=[ShotChoice(segment_id=segs[i].id, beats=2) for i in range(3)])])
    plan = compile_design(_vox_inputs(music_analysis, segments, d, vox))
    piece = plan.audio.mix.music[-1]
    hit = next(x for x in plan.audio.mix.sfx if x.kind == "boom")
    hit_t = piece.src_start + (hit.at_frame - piece.at_frame) / FPS
    assert abs(hit_t - b[9]) < 0.05, plan.meta.notes  # line 1 finished (to beat 8), then line 2 (to beat 9)
    assert any("finishes the lyric" in n for n in plan.meta.notes)
    lp = next(a for a in plan.audio.mix.automation if a.from_frame == hit.at_frame)
    assert lp.to_frame == plan.duration_frames and lp.lowpass_from_hz > lp.lowpass_to_hz > 0
    assert piece.fade_out_frames == plan.duration_frames - hit.at_frame


def _copies(segments):
    return [s.__class__(**s.to_dict()) for s in segments]


def test_busy_shots_cut_on_every_beat_are_merged(music_analysis, segments):
    """User: "you can do 1 cut per beat if the shots are easy to understand"; busy shots get 2+ beats."""
    segs = _copies(segments)
    ids = [s.id for s in segs if s.usable]
    busy = {"shot_type": "extreme_wide", "subjects": ["a", "b", "c", "d"], "visual_impact": 0.3}
    clear = {"shot_type": "close", "subjects": ["jet"], "visual_impact": 0.8}
    for s in segs:  # pin the measured features too: the synthetic footage's flags/brightness vary run to run
        s.tags = dict(busy if s.id in ids[:2] else clear)
        s.brightness, s.sharpness = 0.5, 100.0
        s.flags = [f for f in s.flags if f not in ("dark", "low_contrast", "blurry", "text", "wide_subject")]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="montage", intent="i", length=4, shots=[ShotChoice(segment_id=i, beats=1) for i in ids[:4]])])
    plan = compile_design(_inputs(music_analysis, segs, d))
    beat = 60 / music_analysis.tempo * FPS
    assert len(plan.clips) < 4 and any("is hard to read" in n for n in plan.meta.notes)
    for c in plan.clips:
        if c.source.segment_id in ids[:2]:
            assert c.duration_frames >= 2 * beat - 2
    # busy shots given their two beats stay (only night vision is dropped at any length)
    d3 = d.model_copy(update={"moments": [d.moments[0].model_copy(update={
        "length": 8, "shots": [ShotChoice(segment_id=i, beats=2) for i in ids[:4]]})]})
    assert len(compile_design(_inputs(music_analysis, segs, d3)).clips) == 4
    # obvious shots may still cut on every beat
    d2 = d.model_copy(update={"moments": [d.moments[0].model_copy(update={
        "shots": [ShotChoice(segment_id=i, beats=1) for i in ids[2:6]]})]})
    assert len(compile_design(_inputs(music_analysis, segs, d2)).clips) == 4


def test_talking_shots_are_never_slowed(music_analysis, segments):
    segs = _readable_copies(segments)
    ids = [s.id for s in segs if s.usable]
    inp = _inputs(music_analysis, segs, EditDesign(
        name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
            Moment(name="m", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0], speed="slow"),
                                                          ShotChoice(segment_id=ids[1], speed="slow")])]))
    inp.talking = {ids[0]}
    plan = compile_design(inp)
    by = {c.source.segment_id: c for c in plan.clips}
    assert by[ids[0]].speed == 1.0 and not by[ids[0]].source.speed_keys
    assert any("someone is talking" in n for n in plan.meta.notes)


@pytest.mark.parametrize("kind", ["busy", "night_vision"])
def test_busy_shot_is_swapped_for_a_readable_one_from_the_same_source(music_analysis, segments, kind):
    segs = _readable_copies(segments)
    usable = [s for s in segs if s.usable]
    src = max({s.source for s in usable}, key=lambda x: sum(s.source == x for s in usable))
    same = [s for s in usable if s.source == src]
    busy_seg, spare = same[0], same[1]
    busy_seg.tags = {"shot_type": "extreme_wide", "subjects": ["a", "b", "c", "d"], "visual_impact": 0.3,
                     "source": "gemini"}
    if kind == "night_vision":  # reads fine by the numbers, but a green sensor picture is "a few I just don't get"
        busy_seg.tags = {"shot_type": "close", "subjects": ["soldier"], "visual_impact": 0.7, "source": "gemini",
                         "description": "a soldier under night vision"}
    spare.tags = {"shot_type": "close", "subjects": ["jet"], "visual_impact": 0.95, "source": "gemini"}
    others = [s for s in usable if s.source != src][:3]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="montage", intent="i", length=4, shots=[ShotChoice(segment_id=busy_seg.id, beats=1)]
               + [ShotChoice(segment_id=o.id, beats=1) for o in others])])
    plan = compile_design(_inputs(music_analysis, segs, d))
    ids = [c.source.segment_id for c in plan.clips]
    assert busy_seg.id not in ids and len(ids) == 4
    assert any("swapped for" in n for n in plan.meta.notes)


def test_lower_third_shot_is_swapped_for_clean_footage(music_analysis, segments):
    """Main build, AI edit: six of 26 montage shots carried the promo's own labels ("Blackwell Die Wafer | TSMC")."""
    segs = _readable_copies(segments)
    usable = [s for s in segs if s.usable]
    src = max({s.source for s in usable}, key=lambda x: sum(s.source == x for s in usable))
    same = [s for s in usable if s.source == src]
    labelled, also_labelled = same[0], same[1]
    for s in (labelled, also_labelled):
        s.flags = sorted({*s.flags, "text", "caption"})
    others = [s for s in usable if s.source != src][:3]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="montage", intent="i", length=4, shots=[ShotChoice(segment_id=labelled.id, beats=1)]
               + [ShotChoice(segment_id=o.id, beats=1) for o in others])])
    plan = compile_design(_inputs(music_analysis, segs, d))
    ids = [c.source.segment_id for c in plan.clips]
    assert labelled.id not in ids and also_labelled.id not in ids  # never swapped for another labelled shot
    assert any("lower third" in n and "swapped for" in n for n in plan.meta.notes)


def test_edit_never_ends_on_a_silent_talking_shot(music_analysis, segments):
    segs = _readable_copies(segments)
    ids = [s.id for s in segs if s.usable]
    inp = _inputs(music_analysis, segs, EditDesign(
        name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
            Moment(name="m", intent="i", length=6, shots=[ShotChoice(segment_id=ids[0], beats=2),
                                                          ShotChoice(segment_id=ids[1], beats=4)])]))
    inp.talking = {ids[1]}  # a held (4-beat) talking head at the end
    plan = compile_design(inp)
    assert plan.clips[-1].source.segment_id not in inp.talking
    assert sum(c.duration_frames for c in plan.clips) == plan.duration_frames
    assert any("silent talking shot" in n for n in plan.meta.notes)


def test_unswappable_night_vision_shot_is_replaced(music_analysis, segments):
    """A night-vision shot with no readable alternative in its source leaves the edit."""
    segs = _readable_copies(segments)
    usable = [s for s in segs if s.usable]
    src = max({s.source for s in usable}, key=lambda x: sum(s.source == x for s in usable))
    for s in segs:
        if s.source == src:
            s.tags = {**s.tags, "description": "soldiers patrol under night vision"}
    night = next(s for s in usable if s.source == src)
    others = list({(s.source, s.shot_index): s for s in usable if s.source != src}.values())[:3]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="drop", intent="i", length=8, shots=[ShotChoice(segment_id=o.id, beats=2) for o in others[:2]]
               + [ShotChoice(segment_id=night.id, beats=2), ShotChoice(segment_id=others[2].id, beats=2)])])
    plan = compile_design(_inputs(music_analysis, segs, d))
    ids = [c.source.segment_id for c in plan.clips]
    # nothing readable in its own source: an instant shot from another camera shot of a source in the edit
    # takes the slot, or (none left: the synthetic library is small) a neighbour holds it
    assert night.id not in ids and len(set(ids)) == len(ids)
    assert len(ids) == 4 or any("is hard to read" in n and "holds" in n for n in plan.meta.notes)


def test_incomplete_designs_are_asked_again(music_analysis, segments, tmp_path):
    """The director once returned 1 of 3 designs with a 16-beat drop and no shots: ask again, keep complete ones."""
    from edit_engine.ai.design import DesignSet, gemini_designs
    from edit_engine.ai.gemini import GeminiClient

    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    inp = DesignInputs(topic="Palantir", style_brief="", playbook="", feedback="", music=[opt], soundbites=[],
                       segments=_readable_copies(segments), n_designs=2)
    sid = next(s.id for s in inp.segments if s.usable)

    def design(name: str, shots: bool) -> EditDesign:
        return EditDesign(name=name, concept="c", hook_strategy="h", music_id="track", moments=[
            Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=sid)] if shots else [])])

    calls: list[str] = []

    def fake(model, prompt, images, schema, temperature):
        calls.append(prompt)
        ds = [design("lazy", False)] if len(calls) == 1 else [design("a", True), design("b", True)]
        return DesignSet(designs=ds).model_dump_json(), (1, 1)

    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake)
    out = gemini_designs(cl, inp)
    assert [d.name for d in out] == ["a", "b"] and len(calls) == 2 and "INCOMPLETE" in calls[1]


def test_parallel_designs_one_call_per_bet(music_analysis, segments, tmp_path):
    import threading

    from edit_engine.ai.design import VISUAL_BETS, DesignSet, make_designs
    from edit_engine.ai.gemini import GeminiClient

    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    inp = DesignInputs(topic="Palantir", style_brief="", playbook="", feedback="", music=[opt], soundbites=[],
                       segments=_readable_copies(segments), n_designs=3, concepts=False)
    sid = next(s.id for s in inp.segments if s.usable)
    prompts: list[str] = []
    lock = threading.Lock()

    def fake(model, prompt, images, schema, temperature):
        with lock:
            prompts.append(prompt)
        d = EditDesign(name="same", concept="c", hook_strategy="h", music_id="track", moments=[
            Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=sid)])])
        return DesignSet(designs=[d]).model_dump_json(), (1, 1)

    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake)
    out, who = make_designs(cl, inp, ["about 15 s", "about 20 s", "about 35 s"])
    assert who == "gemini" and len(out) == 3 and len({d.name for d in out}) == 3
    assert len(prompts) == 3 and all(any(b in p for p in prompts) for b in VISUAL_BETS)  # no soundbites: visual bets
    assert any("about 35 s" in p for p in prompts)


def test_music_each_gives_every_design_its_own_track(music_analysis, segments, tmp_path):
    import threading

    from edit_engine.ai.design import DesignSet, make_designs
    from edit_engine.ai.gemini import GeminiClient

    opts = [music_option(n, music_analysis.path, "normal", music_analysis) for n in ("song_a", "song_b")]
    inp = DesignInputs(topic="x", style_brief="", playbook="", feedback="", music=opts, soundbites=[],
                       segments=_readable_copies(segments), n_designs=2, music_each=True, concepts=False)
    sid = next(s.id for s in inp.segments if s.usable)
    prompts: list[str] = []
    lock = threading.Lock()

    def fake(model, prompt, images, schema, temperature):
        with lock:
            prompts.append(prompt)
        d = EditDesign(name="d", concept="c", hook_strategy="h", music_id="song_a", moments=[
            Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=sid)])])
        return DesignSet(designs=[d]).model_dump_json(), (1, 1)

    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake)
    make_designs(cl, inp, ["about 15 s", "about 20 s"])
    offered = sorted(tuple(n for n in ("song_a", "song_b") if f"music_id `{n}`" in p) for p in prompts)
    assert offered == [("song_a",), ("song_b",)]


def test_burned_subtitles_detected():
    from edit_engine.compiler import _burned_subtitles
    from edit_engine.scenes import Segment

    sub = Segment(id="g#0", source="g.mp4", start=0, end=2, shot_index=0, text_ratio=1.0,
                  text_boxes=[[0.02, 0.04, 0.71, 0.87]])
    logo = Segment(id="g#1", source="g.mp4", start=0, end=2, shot_index=1, text_ratio=1.0,
                   text_boxes=[[0.0, 0.0, 0.2, 0.07]])
    brief = Segment(id="g#2", source="g.mp4", start=0, end=2, shot_index=2, text_ratio=0.2,
                    text_boxes=[[0.1, 0.7, 0.9, 0.85]])
    assert _burned_subtitles(sub) and not _burned_subtitles(logo) and not _burned_subtitles(brief)
    seen = Segment(id="g#3", source="g.mp4", start=2, end=4, shot_index=3, tags={"issues": ["logo", "captions"]})
    assert _burned_subtitles(brief, [seen])  # the text detector missed them; Gemini saw captions in the quote


def test_texty_spots_logo_slates():
    from edit_engine.compiler import _texty
    from edit_engine.scenes import Segment

    seg = Segment(id="p#3", source="p.mp4", start=0, end=2, shot_index=3, tags={
        "description": "Soldiers operate field tech before glitching into a logo slate.", "issues": ["logo"]})
    assert _texty(seg)
    seg.tags = {"description": "A B-2 bomber banks over mountains", "shot_type": "wide"}
    assert not _texty(seg)


def test_build_under_prelaps_the_music_so_the_drop_lands_on_the_cut(music_analysis, segments):
    """Refs: the track's build plays ducked under the opening quote and the drop hits the frame after it."""
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    words = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win", 1.55, 2.10)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.1, text="we will win", words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="build_under"),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=3,
               shots=[ShotChoice(segment_id=ids[1]), ShotChoice(segment_id=ids[2])]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    mix = plan.audio.mix
    quote = plan.clips[0]
    drop_at = quote.from_frame + quote.duration_frames
    assert len(mix.music) == 1 and mix.music[0].at_frame == 0  # one continuous piece, under the quote
    bars = bars_of(music_analysis)
    # the drop bar arrives exactly on the cut
    assert abs(mix.music[0].src_start + drop_at / FPS - bars[3]) < 1.5 / FPS
    assert any("builds under the quote" in n for n in plan.meta.notes)
    # lead-in: the bed is low-passed under the quote, dips (not out: the song carries across the cut) for the
    # last half beat, a reverse swell ends on the cut, and the duck is lighter while filtered
    lp, dip = [x for x in mix.automation if x.lowpass_from_hz > 0]
    assert lp.from_frame == 0 and lp.lowpass_from_hz < lp.lowpass_to_hz and lp.to_frame == dip.from_frame
    assert dip.to_frame == drop_at and -14 <= dip.gain_db <= -6 and 4 <= drop_at - dip.from_frame <= 10
    assert [x for x in mix.sfx if x.kind == "reverse" and x.at_frame == drop_at]
    assert -8.0 <= mix.dialogue[0].duck_db <= 0.0  # -8 as written, or lighter (introflow.bed_level: song heard)
    # the motion carries across the cut: the speaker pushes in, the first drop shot settles out of it
    scale = {t.target: t for t in plan.tracks if t.prop == "scale"}
    assert scale[quote.id].keyframes[-1].frame == drop_at and scale[quote.id].keyframes[-1].value > 1.0
    first = plan.clips[1]
    assert first.from_frame == drop_at
    assert scale[first.id].keyframes[0].value > 1.0 and scale[first.id].keyframes[-1].value == 1.0


def test_build_under_loops_the_song_opening_when_its_lead_is_shorter_than_the_quote(music_analysis, segments):
    """User rule: the song starts at the very beginning of the talking intro, never partway through it. The
    drop bar is closer to the song's top than the quote is long: the song starts from its top partway in and its
    opening bars loop under the quote's start, seamlessly, with the drop still on the cut."""
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    bars = bars_of(music_analysis)
    words = [("we", 1.0, 1.4), ("will", 2.0, 2.5), ("win", bars[1] + 2.0, bars[1] + 2.6)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=bars[1] + 2.6, text="we will win",
                                 words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="build_under"),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=1,
               shots=[ShotChoice(segment_id=ids[1]), ShotChoice(segment_id=ids[2])]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    music = plan.audio.mix.music
    quote = plan.clips[0]
    drop_at = quote.from_frame + quote.duration_frames
    assert len(music) >= 2 and music[0].at_frame == 0  # the song from the first frame
    for p, q in zip(music, music[1:], strict=False):  # contiguous: each piece ends on the next one's first frame
        assert abs(p.at_frame + (p.src_end - p.src_start) * FPS - q.at_frame) < 0.01
    main = next(p for p in music if p.at_frame > 0 and p.src_end > bars[1])
    assert abs(main.src_start + (drop_at - main.at_frame) / FPS - bars[1]) < 1.5 / FPS  # drop on the cut
    assert any("looped under the start" in n for n in plan.meta.notes)


def test_build_under_keeps_the_song_under_the_whole_quote_even_over_lyrics(music_analysis, segments):
    """Lyrics right before the drop: the song still plays from the quote's first frame (user rule: never enter
    halfway through the talking intro); the sung lines sit behind the lead-in low-pass."""
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    words = [("we", 1.0, 1.4), ("will", 2.0, 2.5), ("win", 4.5, 5.0)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=5.0, text="we will win", words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="build_under"),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=3,
               shots=[ShotChoice(segment_id=ids[1]), ShotChoice(segment_id=ids[2])]),
    ])
    inp = _inputs(music_analysis, segments, d, sb)
    bars = bars_of(music_analysis)
    assert bars[3] > 4.5
    inp.music["track"].vocals = [(bars[3] - 4.0, bars[3] - 2.6, "la la")]
    plan = compile_design(inp)
    mix = plan.audio.mix
    quote = plan.clips[0]
    drop_at = quote.from_frame + quote.duration_frames
    piece = mix.music[0]
    assert len(mix.music) == 1 and piece.at_frame == 0  # under the whole quote
    assert abs(piece.src_start + drop_at / FPS - bars[3]) < 1.5 / FPS  # drop on the cut
    assert any("behind the lead-in low-pass" in n for n in plan.meta.notes)
    assert [x for x in mix.automation if x.from_frame == 0 and x.lowpass_from_hz > 0]


def test_on_word_and_lyric_texts(music_analysis, segments):
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    words = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win.", 1.55, 2.10)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.1, text="we will win", words=words)}
    bars = bars_of(music_analysis)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="silent",
               texts=[TextChoice(on_word="WIN", preset="impact"), TextChoice(on_word="lose"),
                      TextChoice(on_word="we", preset="impact")]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=ids[1]), ShotChoice(segment_id=ids[2])],
               texts=[TextChoice(lyric=True)]),
    ])
    inp = _inputs(music_analysis, segments, d, sb)
    inp.music["track"].vocals = [(bars[2] + 0.2, bars[2] + 1.4, "all eyes on us")]
    plan = compile_design(inp)
    quote = plan.clips[0]
    win = next(t for t in plan.texts if t.text == "WIN")
    assert win.from_frame == quote.from_frame + round(0.55 * FPS) and win.preset == "impact"
    assert any("on_word 'lose' not in the quote" in n for n in plan.meta.notes)
    # a slam on the quote's first word lands mid-sentence (critic: "ADVERSARY across Karp's chest"): dropped
    assert not any(t.text == "we" for t in plan.texts)
    assert any("on_word 'we' said mid-sentence" in n for n in plan.meta.notes)
    caps = [t for t in plan.texts if t.preset == "caption"]
    win_end = win.from_frame + win.duration_frames
    assert caps and all(t.from_frame + t.duration_frames <= win.from_frame or t.from_frame >= win_end for t in caps)
    assert all(w.text != "win." for t in caps for w in t.words)  # the slammed word isn't captioned too
    lyr = next(t for t in plan.texts if t.preset == "kinetic")
    drop = plan.clips[1].from_frame
    assert lyr.text == "all eyes on us" and len(lyr.words) == 4
    assert lyr.words[0].frame == drop + round(0.2 * FPS)  # sung 0.2 s after the drop bar
    assert all(a.frame < b.frame for a, b in zip(lyr.words, lyr.words[1:], strict=False))


def test_overlays_are_validated_and_capped(music_analysis, segments, monkeypatch):
    monkeypatch.setattr("edit_engine.compiler.background_peak", lambda path, t: 0.05)  # synthetic "black card"
    segments = _readable_copies(segments)
    usable = [s for s in segments if s.usable]
    by_shot = {}
    for s in usable:
        by_shot.setdefault((s.source, s.shot_index), s)
    a, b, c, logo, e = list(by_shot.values())[:5]
    logo.tags = {**logo.tags, "shot_type": "graphic", "description": "white logo on black"}
    logo.brightness = 0.1
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="m", intent="i", length=8, shots=[
            ShotChoice(segment_id=a.id, beats=2, overlay_id=logo.id, overlay_mode="screen"),
            ShotChoice(segment_id=b.id, beats=2, overlay_id=c.id, overlay_mode="screen"),   # not a logo card
            ShotChoice(segment_id=c.id, beats=2, overlay_id=e.id, overlay_mode="inset"),
            ShotChoice(segment_id=e.id, beats=2, overlay_id=a.id, overlay_mode="inset"),    # over the cap
        ]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    ovs = [cl.source.overlay for cl in plan.clips]
    assert ovs[0] is not None and ovs[0].mode == "screen" and ovs[0].segment_id == logo.id
    assert ovs[0].path == logo.source
    assert ovs[1] is None and any("screen blend needs a logo" in n for n in plan.meta.notes)
    assert ovs[2] is not None and ovs[2].mode == "inset" and ovs[2].opacity == 1.0
    assert ovs[3] is None and any("already 2 overlays" in n for n in plan.meta.notes)


def test_overlay_cards_lists_dark_logo_cards_only(segments):
    from edit_engine.ai.design import overlay_cards
    segs = _readable_copies(segments)[:4]
    card, lit, printed, plain = segs
    card.tags = {**card.tags, "description": "Palantir logo and tagline over a dark background"}
    card.brightness, card.flags = 0.07, ["text"]
    lit.tags = {**lit.tags, "description": "logo on a white wall"}
    lit.brightness, lit.flags = 0.8, ["text"]
    printed.tags = {**printed.tags, "description": "a brand logo printed on an aircraft side"}
    printed.brightness, printed.flags, printed.text_ratio = 0.1, [], 0.0
    assert [c.id for c in overlay_cards(segs)] == [card.id]


def test_fit_blur_ending_fills_the_frame(music_analysis, segments):
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0], beats=2, layout="fit_blur"),
                                                       ShotChoice(segment_id=ids[1], beats=2, layout="fit_blur")]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    assert {c.source.layout for c in plan.clips} == {"fill"}  # full-screen rule: a footage shot never sits in a band
    assert any("full-screen rule" in n for n in plan.meta.notes)


def test_curated_still_keeps_its_fit(music_analysis, segments):
    """Only a curated still (a photo / tweet card the user picked) may be fitted over blur."""
    from dataclasses import replace as dc_replace

    segments = _readable_copies(segments)
    usable = [s for s in segments if s.usable]
    still = usable[0]
    still = dc_replace(still, source=str(Path(still.source).with_name("still_card.mp4")))
    segments = [still if s.id == usable[0].id else s for s in segments]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=still.id, beats=2, layout="fit_blur"),
                                                       ShotChoice(segment_id=usable[1].id, beats=2)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    assert plan.clips[0].source.layout == "fitBlur"


def test_far_cutaway_from_quote_source_keeps_its_in_point(music_analysis, segments):
    """Game footage under its own commentary: a shot from 10+ s elsewhere in the quote's source is a cutaway,
    not a lip-sync slip (it used to be snapped to the voice instant, replacing the chosen shot)."""
    from edit_engine.compiler import lipsync_errors

    segments = _readable_copies(segments)
    segs = [s for s in segments if s.usable]
    spk = segs[0]
    far = next(s for s in segs if s.source == spk.source and s.start > spk.start + 4)
    words = [(f"w{i}", spk.start + 0.1 + 0.4 * i, spk.start + 0.4 + 0.4 * i) for i in range(6)]
    sb = {"q": SoundbiteRef(id="q", path=spk.source, start=spk.start + 0.1, end=words[-1][2], text="...",
                            words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="q", soundbite_mode="voiceover",
               music="duck", shots=[ShotChoice(segment_id=far.id, speed="slow")]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    c = plan.clips[0]
    assert c.source.segment_id == far.id and c.source.start >= far.start - 0.01 and c.speed < 1.0
    assert lipsync_errors(plan) == [] and lipsync_errors(plan, talking={far.id}) != []


def test_offscreen_voice_is_not_talking(segments):
    from edit_engine.create import offscreen_voice

    s = segments[0].__class__(**segments[0].to_dict())
    s.tags = {"source": "gemini", "shot_type": "wide", "description": "Odunze tiptoes the sideline for the score"}
    assert offscreen_voice(s)
    s.tags = {**s.tags, "description": "Caleb Williams speaks at the podium, wide shot"}
    assert not offscreen_voice(s)
    s.tags = {"source": "gemini", "shot_type": "close", "description": "Caleb runs"}
    assert not offscreen_voice(s)
    s.tags = {"source": "gemini", "shot_type": "medium", "description": "Odunze drags his toe in slow motion"}
    assert offscreen_voice(s)
    s.tags = {"source": "gemini", "shot_type": "medium", "description": "Karp gestures while seated"}
    assert not offscreen_voice(s)


def test_stamp_sits_on_the_eye_line_of_close_up_faces(music_analysis, segments):
    segments = _readable_copies(segments)  # every shot a close-up
    usable = [s for s in segments if s.usable]
    wide = usable[2]
    wide.tags = {**wide.tags, "shot_type": "wide"}
    for s in usable:
        s.sharpness, s.flags = 200.0, []  # readable: no swaps (segmentation of the synthetic clip varies)
    words = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win.", 1.55, 2.10)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.1, text="we will win", words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="silent",
               texts=[TextChoice(on_word="WIN", preset="impact")]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=wide.id)], texts=[TextChoice(text="TONIGHT", preset="impact"),
                                                               TextChoice(text="ALL OF IT", preset="kinetic")]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    win = next(t for t in plan.texts if t.text == "WIN")
    tonight = next(t for t in plan.texts if t.text == "TONIGHT")
    # a stamp crosses the eyes (refs: "I AM", "again"), clear of the mouth and the top bar
    assert win.position == "center" and 0.3 <= win.y <= 0.5 and tonight.y == 0.0
    allofit = next(t for t in plan.texts if t.text == "ALL OF IT")
    assert tonight.duration_frames <= 60 < allofit.duration_frames  # a stamp cuts out within 2 s
    assert any('"WIN" stamped on the eye line' in n for n in plan.meta.notes)
    face = next(c for c in plan.clips if c.from_frame <= win.from_frame < c.from_frame + c.duration_frames)
    box = [0.3, 0.1, 0.7, 0.9]  # a close-up's face box: eyes at 0.1 + 0.38 * 0.8 = 0.404
    seg = next(s for s in segments if s.id == face.source.segment_id)
    seg.tags = {**seg.tags, "subject_box": box}
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    assert next(t for t in plan.texts if t.text == "WIN").y == 0.404


def test_inset_card_stays_off_the_face():
    from edit_engine.cliprender import overlay_filter
    from edit_engine.compiler import inset_y
    from edit_engine.scenes import Segment

    high = Segment(id="j#0", source="j.mp4", start=0, end=2, shot_index=0,
                   tags={"subject_box": [0.3, 0.1, 0.7, 0.9]})  # head near the top of the frame
    low = Segment(id="j#1", source="j.mp4", start=0, end=2, shot_index=1,
                  tags={"subject_box": [0.3, 0.55, 0.7, 1.0]})
    assert inset_y(high, "fill") > 0.7 and inset_y(low, "fill") < 0.2 and inset_y(high, "fitBlur") < 0.2
    assert "y=0:" in overlay_filter("inset", 540, 960, 30, 30, 1.0, None, 0.0)


def test_screen_card_needs_a_black_background(tmp_path):
    from edit_engine.media import ffmpeg
    from edit_engine.visual import background_peak

    red, black = tmp_path / "red.mp4", tmp_path / "black.mp4"
    for path, colour in ((red, "0xc01020"), (black, "0x050505")):
        ffmpeg(["-f", "lavfi", "-i", f"color=c={colour}:s=320x180:r=30:d=1", "-vf",
                "drawbox=x=120:y=50:w=80:h=80:color=white:t=fill", "-pix_fmt", "yuv420p", str(path)])
    assert background_peak(str(red), 0.5) > 0.5 > 0.1 > background_peak(str(black), 0.5)


def test_scorebug_is_cropped_out_of_game_shots():
    from edit_engine.compiler import bottom_banner
    from edit_engine.scenes import Segment
    from edit_engine.tracking import MAX_BUG_ZOOM, crop_rect

    game = Segment(id="g#0", source="g.mp4", start=0, end=2, shot_index=0,
                   text_boxes=[[0.29, 0.84, 0.74, 0.96]], overlay_boxes=[[0.86, 0.04, 0.97, 0.08]])
    assert bottom_banner(game) == 0.83  # the corner logo is not a band
    assert bottom_banner(Segment(id="g#1", source="g.mp4", start=0, end=2, shot_index=1,
                                 text_boxes=[[0.1, 0.6, 0.9, 0.75]])) is None  # too high to crop away
    x, y, w, h = crop_rect(1920, 1080, 1080, 1920, 0.5, 0.9, 1.0, bottom=0.83)
    assert float(y + h) <= 0.83 * 1080 + 1e-6 and float(h) < 1080  # zoomed just enough, kept above the bug
    x, y, w, h = crop_rect(1920, 1080, 1080, 1920, 0.5, 0.9, 1.0, bottom=0.5)  # can't hide it: zoom stops at the cap
    assert abs(float(h) - 1080 / MAX_BUG_ZOOM) < 1e-6


def test_a_talking_close_up_cut_into_a_montage_loses_the_scorebug_but_a_quote_keeps_its_band(
        music_analysis, segments):
    """A game close-up is 'talking' when the call runs over it; cut into a montage it plays under the music, so the
    scorebug crops off as on the game shots beside it. The quote's own picture keeps its band (its subtitles)."""
    import dataclasses

    from edit_engine.compiler import Compiler

    segs = _readable_copies(segments)
    g = next(s for s in segs if s.usable)
    g.src_width, g.src_height, g.text_boxes = 1920, 1080, [[0.29, 0.9, 0.74, 0.96]]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1,
                   moments=[Moment(name="a", intent="i", length=1, shots=[ShotChoice(segment_id=g.id)])])
    comp = Compiler(dataclasses.replace(_inputs(music_analysis, segs, d), talking={g.id}))
    montage = comp._add_clip(g, 30, ShotChoice(segment_id=g.id))
    quote = comp._add_clip(g, 30, ShotChoice(segment_id=g.id), start=g.start)
    assert montage.source.crop_bottom == pytest.approx(0.89) and quote.source.crop_bottom is None


def test_a_broadcasts_scorebug_band_spreads_to_its_other_segments():
    """The scorebug's text box is found on only some segments of a game; the band covers the whole source.
    A lower third seen once in a long speech stays local."""
    from edit_engine.compiler import source_banners
    from edit_engine.scenes import Segment

    def seg(src, i, boxes=()):
        return Segment(id=f"{src}#{i}", source=src, start=i, end=i + 1, shot_index=i, src_width=1920,
                       src_height=1080, text_boxes=list(boxes))
    bug = [[0.29, 0.84, 0.74, 0.96]]
    game = [seg("game.mp4", 0, bug), seg("game.mp4", 1, [[0.3, 0.87, 0.7, 0.95]]), *[seg("game.mp4", i) for i in
                                                                                     range(2, 7)]]
    speech = [seg("speech.mp4", 0, bug), *[seg("speech.mp4", i) for i in range(1, 30)]]
    assert source_banners(game + speech) == {"game.mp4": 0.83}


def test_clips_start_so_the_motion_apex_lands_on_the_beat(music_analysis, segments):
    from edit_engine.cliprender import time_map

    segments = _readable_copies(segments)
    long = [s for s in segments if s.usable and s.duration >= 2.5][:3]
    beat = round(60 / music_analysis.tempo * FPS)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=long[0].id, beats=1.0),
                                                       ShotChoice(segment_id=long[1].id, beats=2.0),
                                                       ShotChoice(segment_id=long[2].id, beats=1.0,
                                                                  speed="velocity_hit")]),
    ])
    inp = _inputs(music_analysis, segments, d)
    inp.apexes = {s.id: round(s.start + 1.2, 3) for s in long}
    plan = compile_design(inp)
    c0, c1, c2 = plan.clips[:3]
    t0 = time_map(c0, FPS)
    assert abs(t0[1] - inp.apexes[long[0].id]) < 1.5 / FPS  # a beat-length shot opens on its peak
    t1 = time_map(c1, FPS)
    assert abs(t1[beat] - inp.apexes[long[1].id]) < 1.5 / FPS  # a held shot peaks on its inner beat
    t2 = time_map(c2, FPS)
    slow = max(1, round(c2.duration_frames * 0.35))
    assert abs(t2[slow] - inp.apexes[long[2].id]) < 1.5 / FPS  # a ramp slows down on the peak
    assert any("motion peak lands on the beat" in n for n in plan.meta.notes)
    plain = compile_design(_inputs(music_analysis, segments, d))
    assert plain.clips[0].source.start == long[0].start  # no apex: the old in-point


def test_flashes_capped_at_three_per_second(music_analysis, segments):
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="drop", intent="i", length=8, shots=[ShotChoice(segment_id=ids[i % len(ids)], beats=0.5)
                                                        for i in range(16)],
               effects=[EffectChoice(kind="flash", at="each_cut")]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    fl = sorted(i.frame for i in plan.impacts if i.kind == "flash")
    assert fl and all(sum(lo <= f < lo + FPS for f in fl) <= 3 for lo in range(0, plan.duration_frames))
    assert any("flashes dropped" in n for n in plan.meta.notes)


def test_a_fade_to_black_before_the_drop_lights_up_again_on_the_drop(music_analysis, segments):
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="build", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0]), ShotChoice(segment_id=ids[1])],
               effects=[EffectChoice(kind="fade_black")]),
        Moment(name="drop", intent="i", length=8, shots=[ShotChoice(segment_id=ids[i]) for i in range(2, 6)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    drop = next(c.from_frame for c in plan.clips if c.role == "drop")

    def held(kfs, f):  # value where the curve is flat: before the first / after the last keyframe, or a hold
        kfs = sorted(kfs, key=lambda k: k.frame)
        if f < kfs[0].frame:
            return kfs[0].value
        return [k for k in kfs if k.frame <= f][-1].value

    bright = [t for t in plan.tracks if t.prop == "brightness" and t.target == "global"]
    assert bright
    for f in (drop, drop + 10, drop + 40):
        v = 1.0
        for t in bright:
            v *= held(t.keyframes, f)
        assert v == 1.0, (f, [[(k.frame, k.value) for k in t.keyframes] for t in bright])


def test_two_world_grade_switches_on_the_drop(music_analysis, segments):
    from edit_engine.styles import DropGrade

    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    words = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win", 1.55, 2.10)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.1, text="we will win", words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="silent",
               align_end="free"),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=ids[1]), ShotChoice(segment_id=ids[2])]),
    ])
    inp = _inputs(music_analysis, segments, d, sb)
    inp.style = inp.style.model_copy(update={"drop_grade": DropGrade(saturate=0.3, contrast=1.1)})
    plan = compile_design(inp)
    drop = plan.clips[1].from_frame
    sat = next(t for t in plan.tracks if t.prop == "saturate" and t.target == "global")
    assert [(k.frame, k.value) for k in sat.keyframes] == [(drop - 1, 1.0), (drop, 0.3)]
    assert any(t.prop == "contrast" for t in plan.tracks)
    plain = compile_design(_inputs(music_analysis, segments, d, sb))  # styles without a drop grade: unchanged
    assert not any(t.prop == "saturate" for t in plain.tracks)


def test_letterboxed_style_fits_over_black(music_analysis, segments):
    """In a letterboxed style a fitted shot sits over black (joining the bars), never over blur in the band."""
    segments = _readable_copies(segments)
    ids = [s.id for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="a", intent="i", length=4, shots=[ShotChoice(segment_id=ids[0], beats=2, layout="fit_blur"),
                                                       ShotChoice(segment_id=ids[1], beats=2)]),
    ])
    inp = _inputs(music_analysis, segments, d)
    st = load_style("interview_drop")  # no built-in style has a band since the full-frame rule (2026-11-28)
    inp.style = st.model_copy(update={"grade": st.grade.model_copy(update={"letterbox": 0.22})})
    plan = compile_design(inp)
    assert plan.clips[0].source.layout == "fitBlack"
    assert "fitBlur" not in {c.source.layout for c in plan.clips}


def test_caption_lifts_the_emphasised_word(music_analysis, segments):
    """A quote's captions lift the word that carries it (ai/emphasis.py), not every word in turn."""
    segments = _readable_copies(segments)
    words = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win.", 1.55, 2.10)]
    sb = {"karp_0": SoundbiteRef(id="karp_0", path="karp.wav", start=1.0, end=2.1, text="we will win.", words=words)}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="karp_0", music="silent",
               align_end="free")])
    inp = _inputs(music_analysis, segments, d, sb)
    inp.emphasis = {"karp_0": ["win"]}
    cap = next(t for t in compile_design(inp).texts if t.preset == "caption")
    assert [w.emph for w in cap.words] == [False, False, True]
    assert '"emph": true' in json.dumps(compile_design(inp).to_props())  # reaches Remotion


def test_emphasis_fallback_and_validation():
    from edit_engine.ai.emphasis import _valid, heuristic

    assert heuristic("we raised $10 billion this year") == ["$10", "billion"]
    assert heuristic("they will never understand what Palantir does", ["Alex Karp"]) == ["Palantir"]
    assert heuristic("Karp said we are the best") == ["best"]  # sentence-initial capital is not a name
    assert heuristic("judge us by our enemies.") == ["enemies"]
    # the punch phrase (user, 2026-11-29: "'conquer death' can both be emphasized instead of just death")
    assert heuristic("Conquer your fear! And I promise you, you will conquer death.") == ["conquer", "death"]
    assert heuristic("Conquer your fear!") == ["Conquer", "fear"]  # one determiner between them is fine
    assert heuristic("you are the world champion") == ["world", "champion"]
    assert heuristic("live or die, it does not matter") == ["live", "die"]  # both sides of a contrast
    # no pair across a wh-word or a clause break
    assert heuristic("get up really high to understand how small you are") == ["small"]
    assert heuristic("Fear. Death") == ["Death"]
    assert _valid(["Enemies", "the", "nonsense"], "judge us by our enemies.") == ["Enemies"]


def test_a_hold_ends_before_something_blocks_the_lens(music_analysis, segments):
    """A passer-by fills the frame 0.9 s into the held shot (occlusion.py): the clip ends before the cover,
    moving back in its camera shot or slowing, and never shows it."""
    segments = _readable_copies(segments)
    seg = next(s for s in segments if s.usable and s.duration >= 2.5)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="hold", intent="i", length=2, shots=[ShotChoice(segment_id=seg.id, beats=6.0)]),
    ])
    inp = _inputs(music_analysis, segments, d)
    a, b = round(seg.start + 0.9, 3), round(seg.start + 1.5, 3)
    inp.occlusions = {seg.source: [[a, b]]}
    plan = compile_design(inp)
    mine = [c for c in plan.clips if c.source.path == seg.source]
    assert mine
    for c in mine:
        s0, s1 = c.source.start, c.source.start + c.source.duration
        assert s1 <= a + 1e-3 or s0 >= b - 1e-3, (c.id, s0, s1)
    assert any("something blocks the lens" in n for n in plan.meta.notes)
    free = compile_design(_inputs(music_analysis, segments, d))  # no cover: the shot plays through it
    assert any(c.source.start < b and c.source.start + c.source.duration > a for c in free.clips
               if c.source.path == seg.source)


def test_a_segment_inside_a_cover_takes_the_clear_stretch_beside_it(music_analysis, segments):
    from edit_engine.compiler import Compiler
    from edit_engine.scenes import Segment

    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="m", intent="i", length=1, shots=[ShotChoice(segment_id=segments[0].id, beats=4.0)])])
    shot = [Segment(id=f"x#{i}", source="x.mp4", start=2.0 * i, end=2.0 * (i + 1), shot_index=0) for i in range(6)]
    inp = _inputs(music_analysis, list(segments) + shot, d)
    inp.occlusions = {"x.mp4": [[3.0, 4.5]]}
    comp = Compiler(inp)
    assert comp._shot_extent(shot[0]) == (0.0, 3.0)  # clear before the passer-by
    assert comp._shot_extent(shot[1]) == (0.0, 3.0)  # starts at 2.0, still clear
    assert comp._shot_extent(shot[2]) == (4.5, 12.0)  # starts inside the cover: the longer clear side
    assert comp._shot_extent(shot[2], raw=True) == (0.0, 12.0)
    inp.occlusions = {"x.mp4": [[3.0, 9.0]]}  # 6 s: a fade or dissolve into a picture of its own
    assert Compiler(inp)._shot_extent(shot[3]) == (0.0, 12.0)


def test_lower_third_with_no_clean_stand_in_is_dropped_into_its_neighbour(music_analysis, segments):
    """Every same-source and in-edit stand-in carries the label too: the clean neighbour holds both slots."""
    segs = _readable_copies(segments)
    usable = [s for s in segs if s.usable]
    clean = max(usable, key=lambda s: s.duration)
    for s in segs:
        if s.id != clean.id:
            s.flags = sorted({*s.flags, "text", "plate"})
    labelled = next(s for s in usable if s.id != clean.id and s.source != clean.source)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="montage", intent="i", length=1, shots=[ShotChoice(segment_id=clean.id, beats=2),
                                                             ShotChoice(segment_id=labelled.id, beats=2)])])
    plan = compile_design(_inputs(music_analysis, segs, d))
    assert labelled.id not in [c.source.segment_id for c in plan.clips]
    assert any("nothing clean can stand in; dropped" in n for n in plan.meta.notes)


def test_ending_hold_is_judged_on_every_segment_it_shows(music_analysis, segments):
    """An ending holds the tail of its camera shot, past the segment that was tagged: a shot whose tail whips
    after the ball, or shows nothing Gemini could name, loses to a steady one (the NFL hype-trailer ending)."""
    import dataclasses

    from edit_engine.compiler import Compiler

    base = next(s for s in _readable_copies(segments) if s.usable)

    def seg(src, i, a, b, **tags):
        t = {"shot_type": "close", "subjects": ["player"], "visual_impact": 0.7, "cinematic_quality": 0.8,
             "camera_motion": "static", "movement": 0.3, "subject_box": [0.3, 0.2, 0.8, 0.9], "source": "gemini", **tags}
        return dataclasses.replace(base, id=f"{src}#{i}", source=f"{src}.mp4", start=a, end=b, shot_index=0, tags=t,
                                   flags=[], duplicate_of=None)

    trailer = [seg("trailer", 0, 0.0, 2.6, visual_impact=0.95, cinematic_quality=0.95),
               seg("trailer", 1, 2.6, 5.2, camera_motion="tilt", movement=0.8),  # chases the ball
               seg("trailer", 2, 5.2, 7.8, camera_motion="tilt", movement=0.75)]
    empty = [seg("empty", 0, 0.0, 3.0, visual_impact=0.95), seg("empty", 1, 3.0, 6.0, subjects=[])]
    celebrate = [seg("celebrate", 0, 0.0, 3.0, visual_impact=0.65), seg("celebrate", 1, 3.0, 6.0, visual_impact=0.65)]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="m", intent="i", length=1, shots=[ShotChoice(segment_id=base.id, beats=4.0)])])
    inp = _inputs(music_analysis, trailer + empty + celebrate, d)
    pick = Compiler(inp)._ending_pick(5.0, set(), set())
    assert pick is not None and pick.id == "celebrate#1"  # window [1, 6]: #1 fills most of it
    # the whip only shows when the hold reaches it: a short hold inside the steady head is fine
    assert Compiler(inp)._ending_pick(2.0, set(), set()).source != "trailer.mp4"  # tail window [5.8, 7.8] whips
    calm_trailer = [dataclasses.replace(s, tags={**s.tags, "camera_motion": "static"}) for s in trailer]
    inp = _inputs(music_analysis, calm_trailer + empty + celebrate, d)
    assert Compiler(inp)._ending_pick(5.0, set(), set()).source == "trailer.mp4"


def test_a_final_shot_of_the_star_is_not_swapped_for_a_low_impact_score(music_analysis, segments):
    """The director's closing shot of the star celebrating (visual impact 0.5) stays; without a star it is weak
    and the outro swaps it for the strongest unused payoff."""
    import dataclasses

    segs = _readable_copies(segments)
    for s in segs:  # a located subject: every candidate window reads
        s.tags["subject_box"] = [0.3, 0.2, 0.8, 0.9]
    ids = _one_per_shot(segs)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", moments=[
        Moment(name="a", intent="i", length=4, length_unit="beats",
               shots=[ShotChoice(segment_id=ids[0], beats=2), ShotChoice(segment_id=ids[1], beats=2)])])
    inp = _inputs(music_analysis, segs, d)
    final = compile_design(inp).clips[-1].source.segment_id
    last = next(s for s in segs if s.id == final)
    last.tags = {**last.tags, "visual_impact": 0.5, "subjects": ["Caleb Williams"]}
    swapped = compile_design(inp)
    assert any(f"outro: weak final shot {final}" in n for n in swapped.meta.notes), swapped.meta.notes
    kept = compile_design(dataclasses.replace(inp, stars=["Caleb Williams"]))
    assert kept.clips[-1].source.segment_id == final, kept.meta.notes
    assert not any("weak final shot" in n for n in kept.meta.notes)


def test_a_closing_title_that_misnames_the_final_shot_swaps_it_for_their_shot(music_analysis, segments):
    """The chess edit closed on Gukesh beside Abdusattorov under "GUKESH VS SINDAROV". A closing name label
    judges the final shot: one that names somebody else is swapped for an unused shot of the people it names,
    and the label stays on it; without the label the star's shot is a fine ending."""
    import dataclasses

    base = next(s for s in _readable_copies(segments) if s.usable)

    def seg(src, subjects, impact=0.7):
        t = {"shot_type": "close", "subjects": subjects, "visual_impact": impact, "cinematic_quality": 0.8,
             "camera_motion": "static", "movement": 0.3, "subject_box": [0.3, 0.2, 0.8, 0.9], "source": "gemini"}
        return dataclasses.replace(base, id=f"{src}#0", source=f"{src}.mp4", start=0.0, end=8.0, shot_index=0,
                                   tags=t, flags=[], duplicate_of=None, text_ratio=0.0, sharpness=200.0,
                                   brightness=0.5)

    olympiad = seg("olympiad", ["Gukesh Dommaraju", "Nodirbek Abdusattorov"])
    arrives = seg("arrives", ["Javokhir Sindarov", "team members"])
    hall = seg("hall", ["playing hall", "chess boards"], impact=0.95)

    def plan(texts):
        d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
            Moment(name="ending", intent="i", length=4, shots=[ShotChoice(segment_id=olympiad.id, beats=4.0)],
                   texts=texts)])
        inp = dataclasses.replace(_inputs(music_analysis, [olympiad, arrives, hall], d),
                                  stars=["Gukesh Dommaraju", "Javokhir Sindarov"])
        return compile_design(inp)

    p = plan([TextChoice(text="GUKESH VS SINDAROV", preset="impact", span="moment")])
    last = p.clips[-1]
    assert last.source.segment_id == arrives.id, p.meta.notes
    label = next(t for t in p.texts if t.text == "GUKESH VS SINDAROV")
    assert last.from_frame <= label.from_frame < last.from_frame + last.duration_frames
    assert plan([]).clips[-1].source.segment_id == olympiad.id
    olympiad.flags = ["text"]  # words on the picture: the hold is weak even with the star in it
    assert plan([]).clips[-1].source.segment_id != olympiad.id


def test_a_strobe_keeps_its_sub_beat_cuts(music_analysis, segments):
    """Half-beat cuts on shots that need a beat to read merge in an ordinary moment; in a strobe (by name, or a
    strobe concept's run of sub-beat cuts) each flashes for its half beat, as the director asked."""
    from edit_engine import qc

    segs = _readable_copies(segments)
    for s in segs:
        s.tags = {**s.tags, "shot_type": "wide", "visual_impact": 0.5, "subject_box": [0.3, 0.2, 0.8, 0.9]}
    clear = [s.id for s in segs if s.usable and qc.read_class(qc.readability(s)) == "clear" and not qc.hard_to_read(s)]
    assert len(clear) >= 4, [qc.readability(s) for s in segs]
    ids = (clear * 2)[:8] if len(clear) < 8 else clear[:8]

    def cuts(name, concept="c"):
        d = EditDesign(name="t", concept=concept, hook_strategy="h", music_id="track", start_bar=1, moments=[
            Moment(name=name, intent="i", length=1, length_unit="bars",
                   shots=[ShotChoice(segment_id=i, beats=0.5) for i in ids])])
        plan = compile_design(_inputs(music_analysis, segs, d))
        return [c for c in plan.clips if c.role != "outro"], plan.meta.notes

    merged, notes = cuts("montage")
    assert len(merged) < 8 and any("is hard to read (clear" in n for n in notes)
    for name, concept in (("strobe_climax", "c"), ("climb", "an equation strobe on the drop")):
        kept, notes = cuts(name, concept)
        assert not any("is hard to read" in n for n in notes), notes
        assert sum(c.duration_frames <= 9 for c in kept) >= 6, [c.duration_frames for c in kept]


def test_a_shot_opens_clear_of_the_caption_on_the_window_before_it(music_analysis, segments):
    """Palantir: Gemini saw the "KARP · CEO · MEETINGS" card on one Bilderberg window; the clip of the next
    window opened on its last 0.6 s. A segment beside a captioned one in its camera shot plays from
    CAPTION_TAIL_S past it."""
    import dataclasses

    from edit_engine.compiler import CAPTION_TAIL_S

    segs = _readable_copies(segments)
    base = max((s for s in segs if s.usable), key=lambda s: s.duration)
    assert base.duration >= 2.5
    cap = dataclasses.replace(base, id="cap#0", end=base.start + 1.0, flags=["caption", "text"])
    clean = dataclasses.replace(base, id="clean#0", start=base.start + 1.0)
    pool = [*segs, cap, clean]

    def first(sid):
        d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
            Moment(name="m", intent="i", length=2, shots=[ShotChoice(segment_id=sid, beats=1)])])
        plan = compile_design(_inputs(music_analysis, pool, d))
        return next(c for c in plan.clips if c.source.segment_id == sid)

    assert first("clean#0").source.start >= cap.end + CAPTION_TAIL_S - 1e-3
    # a blank window (the black before a fade-in) is kept out as it is, with no tail: the AI edit's star tunnel
    # opened on 1 s of black from the blank window before it
    black = dataclasses.replace(cap, id="black#0", flags=["blank"])
    pool = [*segs, black, clean]
    assert first("clean#0").source.start >= black.end - 1e-3


def test_a_quote_straight_after_another_clips_quote_is_dropped(music_analysis, segments):
    """The user (2026-11-29): never two talking clips back to back; a second speaker only later, in the middle."""
    ids = [s.id for s in segments if s.usable]
    w = [("we", 1.00, 1.20), ("will", 1.25, 1.50), ("win", 1.55, 2.10)]
    sb = {"a": SoundbiteRef(id="a", path="karp.wav", start=1.0, end=2.1, text="we will win", words=w),
          "b": SoundbiteRef(id="b", path="thiel.wav", start=1.0, end=2.1, text="we will win", words=w)}

    def quote(name, sid):
        return Moment(name=name, intent="i", length_unit="soundbite", soundbite_id=sid, align_end="free")

    drop = Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=ids[1])])
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0,
                   moments=[quote("q1", "a"), quote("q2", "b"), drop])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    assert [p.path for p in plan.audio.mix.dialogue] == ["karp.wav"]
    assert any("q2" in n and "back to back" in n for n in plan.meta.notes)
    # in the middle, after the montage, a second speaker is fine
    d2 = d.model_copy(update={"moments": [quote("q1", "a"), drop, quote("q2", "b"), drop]})
    plan2 = compile_design(_inputs(music_analysis, segments, d2, sb))
    assert [p.path for p in plan2.audio.mix.dialogue] == ["karp.wav", "thiel.wav"]


def test_one_camera_shot_appears_once_per_edit(music_analysis, segments):
    """Jensen (2026-11-29): the designer used the atrium walk-in as the drop's hero and again as the ending (one
    camera shot, two segments); the user: "repeat intro clip for no reason". The longer use stays; the other is
    swapped for another camera shot."""
    segs = _readable_copies(segments)
    usable = [s for s in segs if s.usable]
    by_src: dict[str, set[int]] = {}
    for s in usable:
        by_src.setdefault(s.source, set()).add(s.shot_index)
    src = max(by_src, key=lambda x: len(by_src[x]))
    assert len(by_src[src]) >= 2
    rep = next(s for s in usable if s.source == src)
    others = list({(s.source, s.shot_index): s for s in usable if s.source != src}.values())[:3]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=1, moments=[
        Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=rep.id, beats=1)]
               + [ShotChoice(segment_id=o.id, beats=1) for o in others]),
        Moment(name="ending", intent="i", length=2, shots=[ShotChoice(segment_id=rep.id, beats=2)])])
    plan = compile_design(_inputs(music_analysis, segs, d))
    by_id = {s.id: s for s in segs}
    cams = [(by_id[c.source.segment_id].source, by_id[c.source.segment_id].shot_index)
            for c in plan.clips if c.source.segment_id in by_id]
    assert cams.count((rep.source, rep.shot_index)) == 1
    assert plan.clips[-1].source.segment_id == rep.id  # the longer use (the ending) stays
    assert any("same camera shot" in n and "swapped for" in n for n in plan.meta.notes)


def test_text_moves_clear_of_the_face():
    """AI reviewer, 2026-11-29: a place label on Musk's forehead for 9 s, a lyric line across Feynman's chin."""
    from types import SimpleNamespace

    from edit_engine.compiler import Compiler
    from edit_engine.edl import Clip, ClipSource, TextOverlay
    from edit_engine.scenes import Segment

    talk = Segment(id="talk#0", source="talk.mp4", start=0, end=10, shot_index=0,
                   tags={"shot_type": "medium", "subject_box": [0.3, 0.1, 0.7, 1.0]})  # head 0.10-0.41
    close = Segment(id="close#0", source="close.mp4", start=0, end=4, shot_index=0,
                    tags={"shot_type": "close", "subject_box": [0.2, 0.35, 0.8, 0.95]})  # head 0.35-0.71
    wide = Segment(id="wide#0", source="wide.mp4", start=0, end=4, shot_index=0, tags={"shot_type": "wide"})

    def clip(seg, f0, n):
        return Clip(id=seg.id, src="x.mp4", from_frame=f0, duration_frames=n,
                    source=ClipSource(path=seg.source, start=0, duration=n / 30, segment_id=seg.id))

    c = Compiler.__new__(Compiler)
    c.fps, c.notes = 30, []
    c.inp = SimpleNamespace(talking={talk.id})
    c.seg_by_id = {s.id: s for s in (talk, close, wide)}
    c.clips = [clip(talk, 0, 280), clip(close, 280, 120), clip(wide, 400, 60)]
    c.texts = [TextOverlay(text="STARBASE, TEXAS", from_frame=0, duration_frames=280, preset="subtitle",
                           position="upper"),
               TextOverlay(text="THE JOY OF FINDING OUT", from_frame=280, duration_frames=120, preset="kinetic",
                           position="lower"),
               TextOverlay(text="OVER THE CROWD", from_frame=400, duration_frames=60, preset="kinetic"),
               TextOverlay(text="WHY", from_frame=10, duration_frames=20, preset="impact", y=0.3)]
    c._text_clear_of_faces()
    label, lyric, crowd, stamp = c.texts
    assert label.duration_frames == 90 and label.y >= 0.41 + 0.025  # cut to 3 s, below the head
    assert lyric.y >= 0.71 + 0.06 and lyric.y <= 0.8  # below the chin, still on screen
    assert crowd.y == 0.0 and stamp.y == 0.3  # no face under it / a stamp keeps the eye line
    assert sum("moved off the face" in n for n in c.notes) == 2


def test_title_moved_off_a_face_never_lands_on_the_captions():
    """avatar-fire-and-ash 2026-11-30: an 'upper' title over a big close-up was moved below the head, onto the
    lower caption of the spoken line ("AVATAR: FIRE AND ASH" through "Your goddess has no dominion yet")."""
    from types import SimpleNamespace

    from edit_engine.compiler import Compiler
    from edit_engine.edl import Clip, ClipSource, TextOverlay, Word
    from edit_engine.scenes import Segment

    close = Segment(id="close#0", source="close.mp4", start=0, end=8, shot_index=0,
                    tags={"shot_type": "extreme_close", "subject_box": [0.1, 0.05, 0.9, 0.6]})  # head 0.05-0.50
    c = Compiler.__new__(Compiler)
    c.fps, c.notes = 30, []
    c.inp = SimpleNamespace(talking={close.id})
    c.seg_by_id = {close.id: close}
    c.clips = [Clip(id=close.id, src="x.mp4", from_frame=0, duration_frames=218,
                    source=ClipSource(path="close.mp4", start=0, duration=218 / 30, segment_id=close.id))]
    c.texts = [TextOverlay(text="Your goddess has no dominion yet.", from_frame=0, duration_frames=218,
                           preset="caption", position="lower", words=[Word(text="Your", frame=0)]),
               TextOverlay(text="AVATAR: FIRE AND ASH", from_frame=0, duration_frames=218, preset="title",
                           position="upper")]
    c._text_clear_of_faces()
    cap, title = c.texts
    assert cap.y == 0.0  # the caption keeps its place (0.69)
    assert not (title.y + 0.07 > 0.69 - 0.045 and title.y - 0.07 < 0.69 + 0.045)  # clear of the caption
    assert 0.12 <= title.y <= 0.8


def test_on_camera_quote_over_someone_else_plays_over_the_designs_speaker_shot(music_analysis, segments):
    """Trailers lay a line over other picture: Avatar's "Your goddess has no dominion yet." sits over Neytiri
    snarling, while the director picked the Ash leader speaking from another trailer ("CAPTION AND FIRST CLIP NOT
    MATCHED", 2026-11-30). The compiler then plays the quote over the director's pick, not the shot under it."""
    segments = _readable_copies(segments)
    segs, spk, sb = _long_quote(segments)
    other = next((s for s in segs if s.source != spk.source), None)
    if other is None:  # one-source fixture: make the pick come from another file
        other = segs[6]
        other.source = spk.source + ".other.mp4"
    spk.tags = {**(spk.tags or {}), "source": "gemini", "shot_type": "close",
                "description": "Neytiri snarls ferociously as she holds a drawn bow."}
    other.tags = {**(other.tags or {}), "source": "gemini", "shot_type": "close",
                  "description": "An Ash Na'vi woman with face paint stares menacingly while speaking."}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="quote", intent="i", length_unit="soundbite", soundbite_id="q", soundbite_mode="on_camera",
               music="duck", shots=[ShotChoice(segment_id=other.id)]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=segs[3].id), ShotChoice(segment_id=segs[4].id)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    assert plan.clips[0].source.segment_id == other.id
    assert all(c.source.segment_id != spk.id for c in plan.clips if c.from_frame < 60)
    assert any("shows nobody speaking" in n for n in plan.meta.notes)
    # the speaker's own shot does show them talking: on camera, lip-synced, as before
    spk.tags["description"] = "Brad Pitt in racing apparel talks directly towards camera."
    plan = compile_design(_inputs(music_analysis, segments, d, sb))
    assert plan.clips[0].source.segment_id == spk.id


def test_a_moment_left_without_shots_cuts_every_bar_not_one_long_hold(music_analysis, segments):
    """Blue Planet (2026-11-30): the design's drop and payoff listed no shots, and one filler dolphin shot held
    8.8 s ("DOLPHINS FIX"). An empty moment gets one distinct filler shot per bar."""
    segments = _readable_copies(segments)
    segs = [s for s in segments if s.usable]
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="open", intent="i", length=2, shots=[ShotChoice(segment_id=segs[0].id)]),
        Moment(name="drop", intent="i", length_unit="bars", length=4, shots=[]),
        Moment(name="payoff", intent="i", length=4, shots=[ShotChoice(segment_id=segs[1].id)]),
    ])
    plan = compile_design(_inputs(music_analysis, segments, d))
    drop = [c for c in plan.clips if c.role == "drop"]
    assert len({c.source.segment_id for c in drop}) >= 3
    bar = 4 * 60.0 / music_analysis.tempo * FPS
    assert max(c.duration_frames for c in drop) <= 1.6 * bar


def test_a_quote_voiced_over_its_star_stays_on_the_star(music_analysis, segments):
    """F1 (2026-11-30): Brad Pitt's 6.8 s line over his 0.8 s close-up read on into other people. The quote cuts
    to more shots of the star instead, ones where he isn't talking first."""
    segments = _readable_copies(segments)
    segs, spk, sb = _long_quote(segments)
    pick = segs[6]
    pick.source = spk.source + ".other.mp4"
    spk.tags = {**(spk.tags or {}), "source": "gemini", "description": "A man and woman embrace and kiss."}
    pick.tags = {**(pick.tags or {}), "source": "gemini", "shot_type": "close",
                 "description": "Brad Pitt talks directly towards camera."}
    wide = next(s for s in segs[11:] if s.source != spk.source)  # a wide shot "of the star": never a cover
    wide.tags = {**(wide.tags or {}), "source": "gemini", "shot_type": "wide",
                 "description": "Brad Pitt's team cars race down the straight."}
    star = [s for s in segs if s.id not in (spk.id, pick.id) and s.source != spk.source][:4] or segs[7:11]
    for s in star:
        s.tags = {**(s.tags or {}), "source": "gemini", "shot_type": "close",
                  "description": "Brad Pitt grips the wheel in his helmet."}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="hook", intent="i", length_unit="soundbite", soundbite_id="q", soundbite_mode="on_camera",
               music="duck", shots=[ShotChoice(segment_id=pick.id)]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=segs[3].id), ShotChoice(segment_id=segs[4].id)]),
    ])
    inp = _inputs(music_analysis, segments, d, sb)
    inp.stars = ["Brad Pitt"]
    plan = compile_design(inp)
    hook = [c for c in plan.clips if c.role == "hook"]
    assert hook[0].source.segment_id == pick.id
    assert len(hook) >= 2 and all(c.source.segment_id in {pick.id, *(s.id for s in star)} for c in hook)
    assert wide.id not in {c.source.segment_id for c in hook}


def test_a_quote_voiced_over_an_unnamed_speaker_stays_on_that_speakers_close_ups(music_analysis, segments):
    """Avatar (2026-11-30): Gemini called Varang "Ash Na'vi woman" in her close-ups and the star test (Varang)
    matched none, so her 7 s line held one shot. Close-ups with the pick's own labelled subject cover it; a
    wide shot of her or a close-up of someone else never does."""
    segments = _readable_copies(segments)
    segs, spk, sb = _long_quote(segments)
    pick = segs[6]
    pick.source = spk.source + ".other.mp4"
    spk.tags = {**(spk.tags or {}), "source": "gemini", "description": "Neytiri snarls holding a drawn bow."}
    pick.tags = {**(pick.tags or {}), "source": "gemini", "shot_type": "close", "subjects": ["Ash Na'vi woman"],
                 "description": "An Ash Na'vi woman speaks with a sinister grimace."}
    others = [s for s in segs if s.id not in (spk.id, pick.id) and s.source != spk.source]
    her, wide, neytiri = others[:3], others[3], others[4]
    for s in her:
        s.tags = {**(s.tags or {}), "source": "gemini", "shot_type": "close", "subjects": ["Ash Na'vi woman"],
                  "description": "An Ash Na'vi woman stares menacingly."}
    wide.tags = {**(wide.tags or {}), "source": "gemini", "shot_type": "wide", "subjects": ["Ash Na'vi woman"]}
    neytiri.tags = {**(neytiri.tags or {}), "source": "gemini", "shot_type": "close", "subjects": ["Neytiri"]}
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="hook", intent="i", length_unit="soundbite", soundbite_id="q", soundbite_mode="on_camera",
               music="duck", shots=[ShotChoice(segment_id=pick.id)]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=segs[3].id), ShotChoice(segment_id=segs[4].id)]),
    ])
    inp = _inputs(music_analysis, segments, d, sb)
    inp.stars = ["Varang"]
    plan = compile_design(inp)
    hook = [c for c in plan.clips if c.role == "hook"]
    assert hook[0].source.segment_id == pick.id
    assert len(hook) >= 2 and all(c.source.segment_id in {pick.id, *(s.id for s in her)} for c in hook)


def test_a_quote_whose_picture_fades_in_from_black_opens_on_other_shots(music_analysis, segments):
    """Dune Part Two (2026-12-01): Paul's line started over 2.3 s of the trailer's fade-in, captions on black.
    The words before the picture lights up play over other shots; the lip-synced face starts on a word after."""
    segments = _readable_copies(segments)
    segs, spk, sb = _long_quote(segments)
    other = next(s for s in segs if s.source != spk.source)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="hook", intent="i", length_unit="soundbite", soundbite_id="q", soundbite_mode="on_camera",
               music="duck", shots=[ShotChoice(segment_id=spk.id), ShotChoice(segment_id=other.id)]),
        Moment(name="drop", intent="i", length=4, music_jump_to_bar=2,
               shots=[ShotChoice(segment_id=segs[3].id), ShotChoice(segment_id=segs[4].id)]),
    ])
    inp = _inputs(music_analysis, segments, d, sb)
    lit = compile_design(inp)
    assert [c for c in lit.clips if c.role == "hook"][0].source.segment_id == spk.id
    inp = _inputs(music_analysis, segments, d, sb)
    inp.dark_open = {"q": 1.5}
    plan = compile_design(inp)
    hook = [c for c in plan.clips if c.role == "hook"]
    assert hook[0].source.segment_id != spk.id
    face = next(c for c in hook if c.source.segment_id == spk.id)
    q = sb["q"]
    word_frames = {round((ws - q.start) * 30) for _w, ws, _we in q.words}
    assert face.from_frame - hook[0].from_frame >= 45 and face.from_frame - hook[0].from_frame in word_frames
    assert any("black for its first 1.5 s" in n for n in plan.meta.notes)

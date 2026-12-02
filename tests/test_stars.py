"""Person-led edits: star names from the topic / brief and Gemini subjects; star shots in hero / drop slots;
the crop centred on the star's box."""

from __future__ import annotations

import json

from edit_engine.ai.design import DesignInputs, EditDesign, Moment, ShotChoice, inventory_text
from edit_engine.ai.gemini import GeminiClient
from edit_engine.ai.starbox import StarBoxes, star_boxes, valid_box
from edit_engine.compiler import CompileInputs, MusicRef, compile_design, music_option
from edit_engine.stars import has_people, star_names, star_present
from edit_engine.styles import load_style


def _tagged(segments, specs):
    """Each tagged segment is its own camera shot: the tags say they show different things, and the compiler shows
    one camera shot once (_no_repeat_shots), which would otherwise swap the synthetic pieces of one shot."""
    out = []
    for k, (s, (subjects, desc)) in enumerate(zip([s for s in segments if s.usable], specs, strict=False)):
        c = s.__class__(**s.to_dict())
        c.shot_index = 100 + k
        c.tags = {"source": "gemini", "shot_type": "medium", "subjects": subjects, "description": desc,
                  "visual_impact": 0.8}
        c.brightness, c.sharpness, c.flags = 0.5, 200.0, []  # sharp and clean: readability stays out of it
        out.append(c)
    return out


SPECS = [(["Victor Wembanyama", "defenders"], "Wembanyama blocks a shot"),
         (["Draymond Green", "basketball players"], "Warriors players stand at the arc"),
         (["crowd", "arena"], "Fans wave towels in the arena"),
         (["Victor Wembanyama"], "Wemby dunks"),
         (["Victor Wembanyama", "Chet Holmgren"], "Wembanyama celebrates")]


def test_star_names_presence_and_people(segments):
    segs = _tagged(segments, SPECS)
    assert star_names("NBA: Wembanyama's revenge November", segs) == ["Victor Wembanyama"]
    assert star_names("Basketball", segs) == ["Victor Wembanyama"]  # dominates the library
    assert star_names("Basketball", segs[2:3]) == []  # nobody named
    stars = ["Victor Wembanyama"]
    assert [star_present(s, stars) for s in segs] == [True, False, False, True, True]
    assert [has_people(s) for s in segs[:3]] == [True, True, False]  # crowd / arena b-roll has nobody in it


def test_inventory_marks_star_shots(segments, music_analysis):
    segs = _tagged(segments, SPECS)
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    inp = DesignInputs(topic="t", style_brief="", playbook="", feedback="", music=[opt], soundbites=[],
                       segments=segs, stars=["Victor Wembanyama"])
    text = inventory_text(inp)
    assert "★ marks shots where Victor Wembanyama is visible" in text
    lines = {ln.split(" | ")[0].removeprefix("- ").removeprefix("★ "): ln for ln in text.splitlines() if " | " in ln and ln.startswith("- ")}
    assert lines[segs[0].id].startswith("- ★ ") and not lines[segs[1].id].startswith("- ★ ")


def test_drop_swaps_someone_else_for_the_star(segments, music_analysis):
    segs = _tagged(segments, [*SPECS, (["Draymond Green"], "Draymond Green yells at a referee")])
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="intro", intent="i", length=2, shots=[ShotChoice(segment_id=segs[0].id)]),
        Moment(name="build", intent="i", length=2, shots=[ShotChoice(segment_id=segs[5].id)]),
        Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=segs[1].id, beats=2),
                                                         ShotChoice(segment_id=segs[2].id, beats=2)]),
    ])
    inp = CompileInputs(design=d, music={"track": MusicRef(opt, music_analysis)}, soundbites={}, segments=segs,
                        style=load_style("corporate_dystopia"), black_path="black.mp4", stars=["Victor Wembanyama"])
    plan = compile_design(inp)
    ids = [c.source.segment_id for c in plan.clips]
    assert ids[1] == segs[5].id, plan.meta.notes  # a build moment may show anyone
    assert ids[2] in {segs[3].id, segs[4].id}  # the drop shows the star
    assert ids[3] == segs[2].id  # crowd b-roll stays
    assert any("doesn't show Victor Wembanyama; swapped for" in n for n in plan.meta.notes)


def test_star_swap_keeps_the_moments_own_star_pick_and_b_roll_people(segments, music_analysis):
    segs = _tagged(segments, SPECS)
    workers = segs[2].__class__(**segs[2].to_dict())
    workers.tags = {**segs[2].tags, "subjects": ["construction workers", "crane"]}
    assert not has_people(workers)  # people at work are b-roll, not a stand-in for the star
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    near = min([segs[0], *segs[3:5]], key=lambda s: (s.source != segs[1].source, abs(s.start - segs[1].start)))
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=segs[1].id, beats=2),
                                                         ShotChoice(segment_id=near.id, beats=2)]),
    ])
    inp = CompileInputs(design=d, music={"track": MusicRef(opt, music_analysis)}, soundbites={}, segments=segs,
                        style=load_style("corporate_dystopia"), black_path="black.mp4", stars=["Victor Wembanyama"])
    plan = compile_design(inp)
    ids = [c.source.segment_id for c in plan.clips]
    assert ids[1] == near.id and ids[0] != near.id, plan.meta.notes  # the swap doesn't steal the director's later star pick


def test_star_boxes_from_one_frame_each(segments, tmp_path):
    seg = next(s for s in segments if s.usable)

    def transport(model, prompt, images, schema, temperature):
        assert schema is StarBoxes and "Victor Wembanyama" in prompt and len(images) == 2 and "0-1000" in prompt
        body = {"boxes": [{"id": "a", "visible": True, "box_2d": [100, 600, 900, 800]},  # ymin xmin ymax xmax
                          {"id": "b", "visible": False, "box_2d": [100, 100, 200, 200]},
                          {"id": "c", "visible": True, "box_2d": [430, 280, 550, 800]}]}  # a flat strip
        return json.dumps(body), (10, 10)

    client = GeminiClient(api_key=None, models={"analysis": "m"}, cache_dir=tmp_path, transport=transport)
    got = star_boxes(client, [("a", seg.source, seg.start + 0.2), ("b", seg.source, seg.start + 0.4, 16 / 9)],
                     "Victor Wembanyama")
    assert got == {"a": [0.6, 0.1, 0.8, 0.9]}  # converted; invisible and unasked-for ids dropped
    assert valid_box([0.0, 0.0, 1.0, 1.0]) is None and valid_box([0.3, 0.2, 0.3, 0.5]) is None
    assert valid_box([0.28, 0.43, 0.8, 0.55]) is None  # far wider than tall: not a person
    assert valid_box([0.4, 0.3, 0.55, 0.6]) is not None  # a head-and-shoulders box
    offline = GeminiClient(api_key=None, models={"analysis": "m"}, cache_dir=tmp_path)
    assert star_boxes(offline, [("a", seg.source, 0.0)], "X") == {}


def test_star_box_steers_the_crop_hint(segments):
    from edit_engine.create import Library, _subject_hint

    seg = next(s for s in segments if s.usable)
    lib = Library(segments=segments, usable=segments, soundbites={}, soundbite_options=[], speaker_segments={},
                  star_boxes={seg.id: [0.6, 0.1, 0.8, 0.9]})
    hint = _subject_hint(seg, lib, seg.shot_index)
    assert hint["prefer_box"] == [0.6, 0.1, 0.8, 0.9] and hint["default_xy"] == (0.7, 0.5)


def test_possessive_names_the_star_over_title_words(segments):
    specs = [(["Asta", "Liebe"], "Asta roars"), (["Black Bulls"], "The squad"), (["Black Clover"], "Title card"),
             (["Asta"], "Asta flies"), (["Crowd"], "A crowd")]
    segs = _tagged(segments, specs)
    assert star_names("Black Clover Season 2: Asta's Devil Union", segs) == ["Asta"]
    assert star_names("Anime", segs) == []  # no full name dominates; "Crowd" is not a person


def test_misheard_star_names_are_spelt_right():
    from edit_engine.stars import fix_star_words

    stars = ["Jensen Huang", "Victor Wembanyama", "Caleb Williams"]
    assert fix_star_words("after Jensen Wong was forced out.".split(), stars)[2] == "Huang"
    assert fix_star_words(["Wembenyama’s", "block."], stars) == ["Wembanyama’s", "block."]
    keep = "Victory! Zion Williamson met Caleb Williams, Jensen. Then".split()
    assert fix_star_words(keep, stars) == keep  # real words / other people / a first name ending a sentence


def test_star_from_file_name_and_swaps_stay_in_the_event():
    from edit_engine.scenes import Segment
    from edit_engine.stars import event_key

    catch = Segment(id="c#0", source="footage/game_tg_odunze-toe-tap.mp4", start=0, end=2, shot_index=0,
                    tags={"subjects": ["receiver"], "description": "a receiver drags his feet"})
    assert star_present(catch, ["Rome Odunze"])  # Gemini saw "a receiver"; the curated file says who
    assert event_key(catch.source) == "game_tg" == event_key("x/game_tg_caleb-2pt-run.mp4")
    assert event_key("x/film_1920-drive_caleb.mp4") != event_key(catch.source)


def test_the_first_frame_shows_the_star(segments, music_analysis):
    segs = _tagged(segments, [*SPECS, (["crowd", "arena"], "Fans cheer in the upper stands")])
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="cold_open", intent="i", length=2, shots=[ShotChoice(segment_id=segs[2].id)]),
        Moment(name="build", intent="i", length=2, shots=[ShotChoice(segment_id=segs[5].id)]),
    ])
    inp = CompileInputs(design=d, music={"track": MusicRef(opt, music_analysis)}, soundbites={}, segments=segs,
                        style=load_style("corporate_dystopia"), black_path="black.mp4", stars=["Victor Wembanyama"])
    plan = compile_design(inp)
    ids = [c.source.segment_id for c in plan.clips]
    assert star_present(next(s for s in segs if s.id == ids[0]), ["Victor Wembanyama"]), plan.meta.notes
    assert ids[1] == segs[5].id  # later crowd b-roll stays


def test_a_located_subject_that_fits_fills_the_frame(segments, music_analysis):
    """A located subject (star or shot subject) that fits a 9:16 crop fills the frame where the measured crop
    asked for a fit; a wide one never forces a fit (the judge preferred full-bleed crops). A director's
    explicit fit_blur fills too (full-screen rule, 2026-11-28): no footage shot is fitted in a band."""
    from edit_engine.create import subject_layouts

    segs = _tagged(segments, SPECS)
    for s in segs:
        s.src_width, s.src_height = 1920, 1080
    segs[0].flags = ["wide_subject"]
    lay = subject_layouts(segs, {segs[0].id: [0.6, 0.2, 0.8, 0.95], segs[1].id: [0.05, 0.1, 0.95, 0.9],
                                 segs[3].id: [0.4, 0.1, 0.55, 0.9]})
    assert lay == {segs[0].id: "fill", segs[3].id: "fill"}
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="build", intent="i", length=8, shots=[
            ShotChoice(segment_id=segs[0].id, beats=2), ShotChoice(segment_id=segs[1].id, beats=2, layout="fill"),
            ShotChoice(segment_id=segs[3].id, beats=2, layout="fit_blur"),
            ShotChoice(segment_id=segs[4].id, beats=2)])])  # the last picture always fills

    def layouts(sl):
        inp = CompileInputs(design=d, music={"track": MusicRef(opt, music_analysis)}, soundbites={}, segments=segs,
                            style=load_style("corporate_dystopia"), black_path="black.mp4", subject_layouts=sl)
        return [c.source.layout for c in compile_design(inp).clips][:3]
    assert layouts({}) == ["fill", "fill", "fill"]
    assert layouts(lay) == ["fill", "fill", "fill"]


def test_subject_boxes_from_one_frame_each(segments, tmp_path):
    from edit_engine.ai.starbox import subject_box, subject_boxes

    seg = next(s for s in segments if s.usable)
    calls = []

    def transport(model, prompt, images, schema, temperature):
        calls.append(len(images))
        assert "essential subject" in prompt
        return json.dumps({"boxes": [
            {"id": "a", "visible": True, "box_2d": [100, 50, 900, 950]},  # a wide truck: kept, unlike a person
            {"id": "b", "visible": True, "box_2d": [0, 0, 1000, 1000]},  # the whole frame says nothing
            {"id": "c", "visible": False, "box_2d": [100, 100, 200, 200]}]}), (10, 10)
    c = GeminiClient(api_key=None, models={"analysis": "m"}, cache_dir=tmp_path, transport=transport)
    got = subject_boxes(c, [(i, seg.source, seg.start + 0.1 * k) for k, i in enumerate("abc")])
    assert got == {"a": [0.05, 0.1, 0.95, 0.9]} and calls == [3]
    assert subject_box([0.0, 0.0, 1.0, 1.0]) is None and subject_box([0.1, 0.1, 0.11, 0.5]) is None


def test_a_quotes_own_footage_stays_in_a_star_slot(segments, music_analysis):
    """NFL: 'Are the feet down?' over the toe-tap replay shows the receiver, not the QB star; the replay is what
    the call narrates, so it is not swapped for a star celebration. Footage from elsewhere still is."""
    from edit_engine.compiler import SoundbiteRef
    segs = _tagged(segments, SPECS)
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    words = [("are", 1.0, 1.3), ("the", 1.3, 1.5), ("feet", 1.5, 1.9), ("down", 1.9, 2.4)]

    def payoff_ids(path):
        sb = {"call": SoundbiteRef(id="call", path=path, start=1.0, end=2.4, text="are the feet down", words=words)}
        d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
            Moment(name="intro", intent="i", length=2, shots=[ShotChoice(segment_id=segs[0].id)]),
            Moment(name="payoff", intent="i", length_unit="soundbite", soundbite_id="call",
                   soundbite_mode="voiceover", align_end="free", shots=[ShotChoice(segment_id=segs[1].id)]),
        ])
        inp = CompileInputs(design=d, music={"track": MusicRef(opt, music_analysis)}, soundbites=sb, segments=segs,
                            style=load_style("corporate_dystopia"), black_path="black.mp4",
                            stars=["Victor Wembanyama"])
        plan = compile_design(inp)
        return [c.source.segment_id for c in plan.clips[1:]], plan.meta.notes
    ids, notes = payoff_ids(segs[1].source)
    assert ids == [segs[1].id], notes
    ids, notes = payoff_ids("elsewhere.wav")
    assert segs[1].id not in ids, notes


def test_star_swap_never_brings_a_burned_caption(segments, music_analysis):
    """Chess: a hero shot without the star was swapped for an arrival clip carrying "World Champion Gukesh D
    arrives for Game 3", and the drop word landed on top of it. A captioned star shot is never a stand-in."""
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    for captioned, clean in ((3, 4), (4, 3)):
        segs = _tagged(segments, SPECS)
        segs[captioned].flags = ["caption", "text"]
        d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
            Moment(name="intro", intent="i", length=2, shots=[ShotChoice(segment_id=segs[0].id)]),
            Moment(name="drop", intent="i", length=2, shots=[ShotChoice(segment_id=segs[1].id)])])
        inp = CompileInputs(design=d, music={"track": MusicRef(opt, music_analysis)}, soundbites={}, segments=segs,
                            style=load_style("corporate_dystopia"), black_path="black.mp4",
                            stars=["Victor Wembanyama"])
        plan = compile_design(inp)
        assert plan.clips[1].source.segment_id == segs[clean].id, plan.meta.notes


def _label_plan(segments, music_analysis, shots, label="VICTOR WEMBANYAMA", stars=("Victor Wembanyama",)):
    from edit_engine.ai.design import TextChoice

    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    d = EditDesign(name="t", concept="c", hook_strategy="h", music_id="track", start_bar=0, moments=[
        Moment(name="build", intent="i", length=4, shots=[ShotChoice(segment_id=s.id, beats=2) for s in shots],
               texts=[TextChoice(text=label, preset="impact", span="first_shot"),
                      TextChoice(text="WEMBANYAMA'S WAR", preset="title", span="moment")])])
    inp = CompileInputs(design=d, music={"track": MusicRef(opt, music_analysis)}, soundbites={}, segments=shots,
                        style=load_style("corporate_dystopia"), black_path="black.mp4", stars=list(stars))
    return compile_design(inp)


def test_a_name_label_lands_on_a_shot_of_that_person(segments, music_analysis):
    """Palantir: the busy Karp shot under "ALEX KARP" was merged away and the label sat on an explosion. A
    label moves to the moment's shot of the person, or is dropped when there is none nearby; a line about
    them ("WEMBANYAMA'S WAR") is not a label."""
    segs = _tagged(segments, SPECS)
    plan = _label_plan(segments, music_analysis, [segs[1], segs[3]])  # Draymond Green, then Wemby
    label = next(t for t in plan.texts if t.text == "VICTOR WEMBANYAMA")
    wemby = next(c for c in plan.clips if c.source.segment_id == segs[3].id)
    assert label.from_frame == wemby.from_frame, plan.meta.notes
    assert any('text "VICTOR WEMBANYAMA" moved to' in n for n in plan.meta.notes)
    assert next(t for t in plan.texts if t.text == "WEMBANYAMA'S WAR").from_frame == 0
    plan = _label_plan(segments, music_analysis, [segs[1], segs[2]])  # Draymond Green, then the crowd
    assert [t.text for t in plan.texts if t.preset != "caption"] == ["WEMBANYAMA'S WAR"]
    assert any('text "VICTOR WEMBANYAMA" dropped' in n for n in plan.meta.notes)


def test_a_pairing_label_names_both_and_sits_on_one_of_them_alone(segments, music_analysis):
    """"GUKESH VS SINDAROV" is a label of two people: it may sit on either, but not on one of them beside
    somebody else it would misname (the chess edit's Gukesh with Abdusattorov)."""
    from edit_engine.compiler import Compiler

    segs = _tagged(segments, SPECS)
    stars = ("Victor Wembanyama", "Draymond Green")
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    c = Compiler(CompileInputs(design=EditDesign(name="t", concept="c", hook_strategy="h", music_id="track",
                                                 moments=[]), music={"track": MusicRef(opt, music_analysis)},
                               soundbites={}, segments=segs, style=load_style("corporate_dystopia"),
                               black_path="black.mp4", stars=list(stars)))
    assert c._label_names("WEMBANYAMA VS GREEN") == ["Victor Wembanyama", "Draymond Green"]
    assert c._label_names("Victor Wembanyama x Draymond Green") == ["Victor Wembanyama", "Draymond Green"]
    assert c._label_names("WEMBANYAMA'S WAR") == [] and c._label_names("WEMBANYAMA VS THE WORLD") == []
    plan = _label_plan(segments, music_analysis, [segs[4], segs[3]], "WEMBANYAMA VS GREEN", stars)
    label = next(t for t in plan.texts if t.text == "WEMBANYAMA VS GREEN")
    solo = next(c for c in plan.clips if c.source.segment_id == segs[3].id)
    assert label.from_frame == solo.from_frame, plan.meta.notes  # off Wemby-with-Chet, onto Wemby alone

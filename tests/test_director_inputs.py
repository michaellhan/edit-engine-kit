"""The director's inputs beyond text: one premise per design (concepts) and contact sheets of the footage."""

import threading

from edit_engine.ai.board import sheets, sheets_key
from edit_engine.ai.concepts import Concept, ConceptSet
from edit_engine.ai.design import (
    DesignInputs,
    DesignSet,
    EditDesign,
    Moment,
    ShotChoice,
    SoundbiteOption,
    design_prompt,
    make_designs,
    pick_inventory,
)
from edit_engine.ai.gemini import GeminiClient
from edit_engine.create import music_option


def _readable(segments):
    out = [s.__class__(**s.to_dict()) for s in segments]
    for s in out:
        s.tags, s.brightness = {"shot_type": "close", "subjects": ["subject"], "visual_impact": 0.8,
                                "description": "a jet", "source": "gemini"}, 0.5
    return out


def _inputs(music_analysis, segments, **kw):
    opt = music_option("track", music_analysis.path, "normal", music_analysis)
    sb = [SoundbiteOption(id="q1", text="We will win.", duration=2.0, source="karp.mp4")]
    return DesignInputs(topic="Palantir", style_brief="", playbook="", feedback="", music=[opt], soundbites=sb,
                        segments=_readable(segments), **kw)


def test_each_design_executes_its_own_concept(music_analysis, segments, tmp_path):
    inp = _inputs(music_analysis, segments, n_designs=3)
    sid = next(s.id for s in inp.segments if s.usable)
    prompts: list[str] = []
    lock = threading.Lock()

    def fake(model, prompt, images, schema, temperature):
        if schema is ConceptSet:
            cs = [Concept(name=f"idea-{i}", premise=f"premise {i}", setup="s", turn="t", payoff="p", ending="e",
                          music="track", format="new", risk="r") for i in range(4)]
            return ConceptSet(concepts=cs).model_dump_json(), (1, 1)
        with lock:
            prompts.append(prompt)
        d = EditDesign(name="d", concept="c", hook_strategy="h", music_id="track", moments=[
            Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=sid)])])
        return DesignSet(designs=[d]).model_dump_json(), (1, 1)

    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake)
    out, who = make_designs(cl, inp, ["about 15 s", "about 20 s", "about 30 s"])
    assert who == "gemini" and len(out) == 3
    for i in range(3):  # one premise per design call, none shared
        assert sum(f"name: idea-{i}" in p for p in prompts) == 1
    assert not any("THIS DESIGN'S BET" in p for p in prompts)


def test_concept_failure_falls_back_to_structural_bets(music_analysis, segments, tmp_path):
    inp = _inputs(music_analysis, segments, n_designs=2)
    sid = next(s.id for s in inp.segments if s.usable)
    prompts: list[str] = []

    def fake(model, prompt, images, schema, temperature):
        if schema is ConceptSet:
            raise RuntimeError("boom")
        prompts.append(prompt)
        d = EditDesign(name="d", concept="c", hook_strategy="h", music_id="track", moments=[
            Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=sid)])])
        return DesignSet(designs=[d]).model_dump_json(), (1, 1)

    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake,
                      retries=0)
    out, _ = make_designs(cl, inp, ["about 15 s", "about 20 s"])
    assert len(out) == 2 and all("THIS DESIGN'S BET" in p for p in prompts)


def test_director_sees_numbered_contact_sheets(music_analysis, segments, tmp_path):
    inp = _inputs(music_analysis, segments, n_designs=1, board_dir=tmp_path / "board")
    inv = pick_inventory(inp.segments, 240, inp.stars)
    prompt = design_prompt(inp)
    assert "[tile 1] " in prompt and f"[tile {len(inv)}] " in prompt and "Choose with your eyes" in prompt
    assert "[tile " not in design_prompt(_inputs(music_analysis, segments, n_designs=1))  # no board, no numbers
    seen: list = []

    def fake(model, prompt, images, schema, temperature):
        seen.append(images)
        d = EditDesign(name="d", concept="c", hook_strategy="h", music_id="track", moments=[
            Moment(name="drop", intent="i", length=4, shots=[ShotChoice(segment_id=inv[0].id)])])
        return DesignSet(designs=[d]).model_dump_json(), (1, 1)

    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake)
    make_designs(cl, inp)
    ims = seen[0]
    assert len(ims) == -(-len(inv) // 18) and ims[0].mime == "image/jpeg"
    assert ims[0].label.startswith("Contact sheet 1") and f"1={inv[0].id}" in ims[0].label
    assert sheets_key(inv) == sheets_key(list(inv)) and sheets_key(inv) != sheets_key(inv[1:])
    assert len(sheets(inv[:3], tmp_path / "board")) == 1  # tiles are cached; a rerun decodes nothing new


def test_design_targets_split_per_design_parts():
    from edit_engine.create import design_targets

    t = design_targets("design 1: about 20 s (one idea); design 2: about 38 s (a fuller arc). +-3 s", 3)
    assert t[0].startswith("about 20 s (one idea)") and t[1].startswith("about 38 s (a fuller arc)")
    assert "38" not in t[0] and "20 s" not in t[1] and t[2].startswith("about 20 s")  # cycles past the parts
    assert design_targets("15-35 s", 2) == ["15-35 s", "15-35 s"]
    assert all("why_it_works" in x for x in design_targets("experiment", 3))

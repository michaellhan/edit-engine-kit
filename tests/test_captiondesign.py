"""franz caption designer: emphasis, cards, timing, colour and placement (offline, synthetic)."""

import numpy as np

from edit_engine.captiondesign import (
    TimedWord,
    View,
    _place,
    _strobe,
    accent_of,
    build_cards,
    choose_emphasis,
    contrast,
    design_cards,
    hex_rgb,
    load_caption_style,
)

FPS = 30


def words(text: str, start: int = 0, step: int = 9, dur: int = 7) -> list[TimedWord]:
    return [TimedWord(t, start + i * step, start + i * step + dur) for i, t in enumerate(text.split())]


def test_style_loads_by_name_and_label():
    st = load_caption_style("franz captions")
    assert st.name == "franz" and set(st.tiers) == {"whisper", "normal", "punch"}
    assert load_caption_style("franz").label == "franz captions"


def test_punch_words_are_rationed_and_prefer_qualities():
    ws = words("this is my quirk at its maximum I am indestructible")
    st = load_caption_style("franz")
    punch, emph, why = choose_emphasis(ws, fps=FPS, style=st, mode="lyrics")
    texts = {ws[i].text for i in punch}
    assert "indestructible" in texts
    assert len(punch) <= max(1, round(st.punch.max_share * len(ws)))
    assert not ({ws[i].text for i in punch} & {"is", "my", "at", "its", "I", "am"})


def test_punch_gap_and_adjacent_pairs():
    # two punch phrases 1 s apart: the lyrics gap (3 s) keeps one; a two-word phrase may flash back to back
    ws = words("red riot", 0, 8) + words("unbreakable", 30) + words("fearless legend", 200, 8)
    st = load_caption_style("franz")
    punch, _, _ = choose_emphasis(ws, fps=FPS, style=st, mode="lyrics")
    frames = sorted(ws[i].frame for i in punch)
    for a, b in zip(frames, frames[1:]):
        assert b - a >= st.punch.lyrics_min_gap_s * FPS or b - a <= 10


def test_cards_break_at_pauses_and_isolate_punch_words():
    ws = words("come on harden") + words("become a wall", 80)
    st = load_caption_style("franz")
    cards = build_cards(ws, {2}, fps=FPS, style=st)
    assert [len(c.words) for c in cards] == [2, 1, 3]
    assert cards[1].tier == "punch"


def test_design_timing_never_overlaps_and_words_land_on_their_frames():
    ws = words("come on harden become a wall this is my quirk at its maximum unbreakable", step=10)
    beats = list(range(0, 400, 15))
    texts, notes = design_cards(ws, fps=FPS, width=1080, height=1920, total_frames=400, beats=beats, mode="lyrics")
    assert texts and len(notes) <= len(texts)
    spans = sorted((t.from_frame, t.from_frame + t.duration_frames) for t in texts)
    for (a0, a1), (b0, b1) in zip(spans, spans[1:]):
        assert a1 <= b0
    first = {w.text.lower(): w.frame for w in ws}
    for t in texts:
        assert t.preset == "franz"
        for w in t.words:
            # a word never shows before it is sung (a punch word may snap <= 3 frames to a beat)
            assert w.frame >= first[w.text.lower()] - 3
    giants = [t for t in texts if t.fill > 0]
    assert giants and all(t.text == t.text.upper() for t in giants)


def test_giant_word_strobes_with_the_beat():
    from edit_engine.edl import TextOverlay, Word

    card = TextOverlay(text="RIOT", from_frame=100, duration_frames=60, preset="franz",
                       words=[Word(text="RIOT", frame=100)], fill=0.5)
    pieces = _strobe(card, 15.0)
    assert pieces[0].from_frame == 100 and pieces[0].duration_frames == 15  # the first beat reads solid
    assert all(p.duration_frames <= 15 for p in pieces)
    assert all(p.words[0].frame == p.from_frame for p in pieces)
    gaps = [b.from_frame - (a.from_frame + a.duration_frames) for a, b in zip(pieces, pieces[1:])]
    assert gaps and all(g > 0 for g in gaps)


def test_speech_mode_keeps_long_lines_small_and_no_full_frame_words():
    ws = words("and i said my piece and that is the most important thing for me", step=8)
    texts, _ = design_cards(ws, fps=FPS, width=1080, height=1920, total_frames=300, mode="speech")
    assert texts and all(t.fill == 0 for t in texts)
    assert any(t.size <= 0.09 * 1080 for t in texts)  # whisper tier


def test_accent_colour_from_a_saturated_frame_and_readable_contrast():
    st = load_caption_style("franz")
    img = np.full((96, 54, 3), 0.08, np.float32)
    img[:40, :, :] = (0.9, 0.1, 0.6)  # a pink region (the Demon Slayer eyes)
    acc, share = accent_of(img, st.colour)
    r, g, b = hex_rgb(acc)
    assert share > 0.3 and r > 0.8 and b > 0.4 and g < 0.5
    assert contrast((1, 1, 1), (0, 0, 0)) > 20
    assert contrast(hex_rgb("#F2D21B"), (1, 1, 1)) < 3.0  # yellow on white: rejected by min_contrast


def test_placement_avoids_faces_and_mouths():
    st = load_caption_style("franz")
    face = [0.3, 0.35, 0.7, 0.62]
    mouth = [0.42, 0.55, 0.58, 0.6]
    view = View(frame=0, faces=[face], mouths=[mouth], edges=[[0.0] * 9 for _ in range(16)])
    x, y, _, why = _place(view, 0.6, 0.08, st, "normal", 1080 / 1920)
    box = [x - 0.3, y - 0.04, x + 0.3, y + 0.04]
    assert box[3] <= face[1] or box[1] >= face[3]
    assert why == "clear"


def test_light_frame_gets_dark_text():
    st = load_caption_style("franz")
    white = View(frame=10, mean_rgb=[[[0.95, 0.95, 0.95]] * 9 for _ in range(16)],
                 luma=[[0.95] * 9 for _ in range(16)], edges=[[0.0] * 9 for _ in range(16)])
    texts, _ = design_cards(words("the strongest sorcerer"), fps=FPS, width=1080, height=1920, total_frames=120,
                            views={k: white for k in range(120)}, mode="speech", style=st)
    assert texts and all(t.color == st.colour.base_on_light for t in texts if not t.blend)


def test_outro_stays_clean():
    ws = words("we are the champions of the world", 0, 20)
    texts, _ = design_cards(ws, fps=FPS, width=1080, height=1920, total_frames=150, outro_from=100, mode="lyrics")
    assert all(t.from_frame + t.duration_frames <= 100 for t in texts)


def test_labelled_voice_is_an_aside_small_and_in_its_colour():
    from edit_engine.captiondesign import words_from_texts
    from edit_engine.edl import EditPlan, TextOverlay, Word

    plan = EditPlan.model_validate_json(open("tests/fixtures/edit_plan.sample.json").read())
    q = TextOverlay(text="Reporter- Jaylen Brown said that", from_frame=0, duration_frames=60, preset="caption",
                    color="#ffd34d", words=[Word(text=t, frame=f) for t, f in
                                            [("Reporter-", 0), ("Jaylen", 0), ("Brown", 9), ("said", 18), ("that", 27)]])
    q2 = TextOverlay(text="in response to you?", from_frame=60, duration_frames=40, preset="caption", color="#ffd34d",
                     words=[Word(text=t, frame=60 + 8 * i) for i, t in enumerate("in response to you?".split())])
    a = TextOverlay(text="I said my piece.", from_frame=120, duration_frames=60, preset="caption", color="#ff3b30",
                    words=[Word(text=t, frame=120 + 9 * i, emph=t == "piece.") for i, t in enumerate("I said my piece.".split())])
    plan = plan.model_copy(update={"texts": [q, q2, a]})
    ws, used = words_from_texts(plan)
    assert used == [0, 1, 2] and ws[0].text == "Jaylen"  # the label is dropped
    assert all(w.aside for w in ws if w.voice == "#ffd34d") and not any(w.aside for w in ws if w.voice == "#ff3b30")
    texts, notes = design_cards(ws, fps=FPS, width=1080, height=1920, total_frames=200, mode="speech")
    asides = [t for t in texts if t.from_frame < 120]
    assert asides and all(t.size <= 0.09 * 1080 and t.color == "#ffd34d" for t in asides)
    assert not any("REPORTER" in t.text.upper() for t in texts)
    assert any(t.text.upper() == "PIECE" for t in texts if t.from_frame >= 120)  # the answer still punches
    # a card never mixes the two voices
    for t in texts:
        assert t.from_frame >= 120 or all(w.frame < 120 for w in t.words)


def test_lone_filler_word_joins_the_next_card():
    ws = [TimedWord("I'm", 0, 6), *words("not making any", 30, 8)]
    cards = build_cards(ws, set(), fps=FPS, style=load_caption_style("franz"))
    assert [len(c.words) for c in cards] == [4]


def test_landscape_plans_analyse_at_their_own_aspect():
    from edit_engine.captiondesign import analyse_view, view_size

    assert view_size(1080, 1920) == (216, 384) and view_size(1920, 1080) == (384, 216)
    img = np.zeros((216, 384, 3), np.uint8)
    img[:, 200:] = (40, 40, 230)  # a red right half (BGR)
    v = analyse_view(img, 0, load_caption_style("franz").colour)
    assert len(v.luma) == 9 and len(v.luma[0]) == 16  # 9 rows x 16 columns on a 16:9 frame
    land, _ = design_cards(words("the strongest sorcerer of today"), fps=FPS, width=1920, height=1080,
                           total_frames=120, mode="speech")
    tall, _ = design_cards(words("the strongest sorcerer of today"), fps=FPS, width=1080, height=1920,
                           total_frames=120, mode="speech")
    assert land and [t.size for t in land] == [t.size for t in tall]  # sized from the short side, not the width


def test_giant_words_are_short_and_cards_start_on_a_nearby_cut():
    st = load_caption_style("franz")
    beats = list(range(0, 600, 15))  # 120 bpm: a beat is 15 frames
    ws = words("i am unbreakable", 100, 10) + words("and the strongest", 300, 10)
    texts, _ = design_cards(ws, fps=FPS, width=1080, height=1920, total_frames=600, beats=beats, cuts=[299],
                            mode="lyrics", style=st)
    giants = [t for t in texts if t.fill > 0]
    assert giants
    lo, hi = st.punch.hold_beats
    # one giant word (all its strobe pieces) spans at most `hi` beats
    by_text: dict[str, list] = {}
    for t in giants:
        by_text.setdefault(t.text, []).append(t)
    for pieces in by_text.values():
        span = pieces[-1].from_frame + pieces[-1].duration_frames - pieces[0].from_frame
        assert span <= hi * 15 + 1
    # the card whose first word is said 1 frame after the cut starts on the cut
    later = [t for t in texts if t.from_frame >= 290 and t.fill == 0]
    assert later and later[0].from_frame == 299


def test_lines_are_balanced_never_an_orphan():
    from edit_engine.captiondesign import _split_lines

    assert _split_lines("JAYLEN BROWN YOU GUYS".split(), 20) == [2, 2]
    assert _split_lines("comments on that".split(), 10) == [1, 2]
    assert _split_lines("short".split(), 10) == []
    ws = "shockingly that person is not".split()
    lines = _split_lines(ws, 10)
    spans, i = [], 0
    for k in lines:
        spans.append(" ".join(ws[i:i + k]))
        i += k
    assert sum(lines) == len(ws) and all(len(x) <= 10 for x in spans)


def test_plain_captions_that_would_not_read_change_colour():
    """caption-colour-legible (2026-11-30): white / yellow captions over pale skin could not be read."""
    from edit_engine.captiondesign import legible_captions
    from edit_engine.edl import EditPlan, TextOverlay, Word

    plan = EditPlan.model_validate_json(open("tests/fixtures/edit_plan.sample.json").read())

    def cap(at: int) -> TextOverlay:
        return TextOverlay(text="I am L.", from_frame=at, duration_frames=40, preset="caption", color="#ffffff",
                           emph_color="#ffd34d", y=0.78, shadow="soft",
                           words=[Word(text="I", frame=at), Word(text="am", frame=at + 5), Word(text="L.", frame=at + 9,
                                                                                                   emph=True)])

    def grid(rgb) -> list:
        return [[list(rgb)] * 9 for _ in range(16)]

    pale = (0.93, 0.86, 0.78)  # anime skin
    half = [[list(pale)] * 5 + [[0.05, 0.05, 0.08]] * 4 for _ in range(16)]  # pale left, near black right
    views = {}
    for at, g in ((0, grid((0.06, 0.06, 0.1))), (100, grid(pale)), (200, half)):
        for f in range(at, at + 40):
            views[f] = View(frame=f, mean_rgb=g)
    plan = plan.model_copy(update={"texts": [cap(0), cap(100), cap(200)]})
    out, notes = legible_captions(plan, views=views)
    dark, light, mixed = out.texts
    assert dark.color == "#ffffff" and dark.shadow == "soft"  # white on a dark shot reads: untouched
    # on pale skin and on a half pale shot: the same colours inside a black outline
    assert [(t.color, t.emph_color, t.shadow) for t in (light, mixed)] == [("#ffffff", "#ffd34d", "outline")] * 2
    assert len(notes) == 2 and all("caption-colour-legible" in n for n in notes)
    assert out.meta.notes[-2:] == notes


def test_every_text_is_made_easy_to_see():
    """caption-colour-legible, all texts: tiny type grows, a difference-blended giant word turns solid, a franz card
    flips to the colour that reads, a title over a bright track gets an outline; a text on its own plate is left."""
    from edit_engine.captiondesign import MIN_TEXT_SHARE, legible_captions
    from edit_engine.edl import EditPlan, TextOverlay

    plan = EditPlan.model_validate_json(open("tests/fixtures/edit_plan.sample.json").read())
    bright = [[[0.92, 0.92, 0.95]] * 9 for _ in range(16)]
    grey = [[[0.5, 0.5, 0.5]] * 9 for _ in range(16)]
    views = {f: View(frame=f, mean_rgb=bright if f < 100 else grey) for f in range(0, 200)}
    small = TextOverlay(text="everyone came for kerr vs ingebrigtsen", from_frame=0, duration_frames=30,
                        preset="title", size=40.0, color="#ffffff", shadow="soft", y=0.66)
    giant = TextOverlay(text="LUFFY", from_frame=30, duration_frames=30, preset="franz", color="#ffffff",
                        width=0.92, fill=0.62, blend="difference", shadow="none", y=0.5)
    nika = TextOverlay(text="NIKA", from_frame=60, duration_frames=30, preset="franz", color="#ffffff", width=0.8,
                       fill=0.5, shadow="none", y=0.5)
    plate = TextOverlay(text="HOCKER", from_frame=0, duration_frames=30, preset="title", color="#ffffff",
                        box="#000000", y=0.2)
    mid = TextOverlay(text="mid grey shot", from_frame=120, duration_frames=30, preset="franz", color="#ffffff",
                      size=120.0, y=0.5)
    plan = plan.model_copy(update={"texts": [small, giant, nika, plate, mid]})
    out, notes = legible_captions(plan, views=views)
    s, g, n, p, m = out.texts
    short = min(plan.width, plan.height)
    assert s.size == round(MIN_TEXT_SHARE * short) and s.shadow == "outline"  # grown, then outlined on white
    assert g.blend == "" and g.color == "#0c0c0c"  # solid, and dark on the bright shot
    assert n.color == "#0c0c0c" and n.shadow == "none"  # the franz look kept, in the colour that reads
    assert p == plate  # its own plate: left alone
    assert m == mid  # white on mid grey reads (contrast ~4): untouched
    assert all("caption-colour-legible" in x for x in notes)


def test_a_dark_fill_gets_a_halo_not_an_outline():
    """caption-colour-legible: a dark red answer on a mid-grey photo can't be saved by a black outline (the fill is
    dark too): it gets a dark halo behind it; white on a pale shot keeps the outline."""
    from edit_engine.captiondesign import legible_captions
    from edit_engine.edl import EditPlan, TextOverlay

    plan = EditPlan.model_validate_json(open("tests/fixtures/edit_plan.sample.json").read())
    grey = [[[0.45, 0.45, 0.45]] * 9 for _ in range(16)]
    pale = [[[0.92, 0.9, 0.88]] * 9 for _ in range(16)]
    views = {f: View(frame=f, mean_rgb=grey if f < 100 else pale) for f in range(0, 200)}
    red = TextOverlay(text="just read books.", from_frame=0, duration_frames=40, preset="title", size=84.0,
                      color="#e0202a", shadow="soft", y=0.72)
    white = TextOverlay(text="How do I fix my attention span?", from_frame=120, duration_frames=40, preset="title",
                        size=76.0, color="#ffffff", shadow="soft", y=0.46)
    out, notes = legible_captions(plan.model_copy(update={"texts": [red, white]}), views=views)
    assert [t.shadow for t in out.texts] == ["halo", "outline"]
    assert "halo added" in notes[0] and "outline added" in notes[1]



def test_ajm_short_marked_word_keeps_stacked_emphasis():
    # ajm_films: "I HAVE NO intention" -> a stacked card with NO set big; franz's speech rules sent a card with
    # only a short marked word ("no") to the whisper tier, which drops emphasis
    ws = words("I have no intention of going to Azkaban")
    ws[2].emph = True
    texts, _ = design_cards(ws, fps=FPS, width=1080, height=1920, total_frames=200, mode="speech", style="ajm")
    first = texts[0]
    assert first.text.upper() == "I HAVE NO"
    assert len(first.lines) >= 2 and first.emph_scale > 1.0
    assert [w.emph for w in first.words] == [False, False, True]
    assert all(len(t.words) <= 3 for t in texts)


def test_ajm_lone_word_never_pushes_a_card_past_three_words():
    ws = [TimedWord("I", 0, 6), *words("have no intention", 9, 9)]
    ws[2].emph = True
    texts, _ = design_cards(ws, fps=FPS, width=1080, height=1920, total_frames=120, mode="speech", style="ajm")
    assert all(len(t.words) <= 3 for t in texts)
    assert any(w.emph for t in texts for w in t.words)


def test_ajm_accent_goes_on_the_emphasised_word_only():
    dark = [[[0.06, 0.06, 0.08]] * 9 for _ in range(16)]
    views = {f: View(frame=f, mean_rgb=dark, accent="#ff66cc", accent_share=0.2) for f in range(120)}
    ws = words("I have no intention")
    ws[2].emph = True
    texts, _ = design_cards(ws, fps=FPS, width=1080, height=1920, total_frames=120, mode="speech", style="ajm",
                            views=views)
    card = next(t for t in texts if any(w.emph for w in t.words))
    assert card.emph_color.lower() == "#ff66cc" and card.color.lower() != "#ff66cc"


def test_apply_to_plan_uses_the_requested_style(monkeypatch, tmp_path):
    import json
    from pathlib import Path

    from edit_engine import captiondesign
    from edit_engine.edl import EditPlan, TextOverlay, Word

    plan = EditPlan.model_validate(json.loads(Path("tests/fixtures/edit_plan.sample.json").read_text()))
    ws = [Word(text=t, frame=i * 9, emph=t == "no") for i, t in enumerate("I have no intention of going".split())]
    cap = TextOverlay(text="I have no intention of going", from_frame=0, duration_frames=60, preset="caption",
                      words=ws)
    plan = plan.model_copy(update={"texts": [cap]})
    monkeypatch.setattr(captiondesign, "plan_views", lambda *a, **k: {})
    out, _ = captiondesign.apply_to_plan(plan, style="ajm", cache_dir=tmp_path)
    first = next(t for t in out.texts if t.preset == "franz")
    assert first.text.upper() == "I HAVE NO" and first.emph_scale > 1.0

"""Caption typography study (captionstudy.py): text/box helpers, per-sample cleaning (squash-pass de-duplication,
row fragments), line tracking and caption events (steady, strobing, growing, stacked, replaced), kinds, the colour
split on synthetic frames drawn with OpenCV, timing offsets and the profile schema. The Swift/Vision tool runs only
on macOS with swiftc (a synthetic clip with text drawn on it)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys

import cv2
import numpy as np
import pytest

from edit_engine import captionstudy as C

W, H = 1280, 720
FPS = 15.0


def item(text, box, conf=1.0, words=None, squash=None, angle=0.0):
    it = {"text": text, "conf": conf, "box": list(box), "angle": angle}
    if words is not None:
        it["words"] = words
    if squash is not None:
        it["squash"] = squash
    return it


def frames_of(spec, n, fps=FPS):
    """spec: {sample index: [items]} -> raw OCR samples."""
    return [{"t": round(k / fps, 4), "frame": k, "items": spec.get(k, [])} for k in range(n)]


# ---------------------------------------------------------------- helpers


def test_text_helpers():
    assert C.norm_text("  ТРH  РН ") == "TPH PH"  # Cyrillic look-alikes -> Latin, spaces collapsed
    assert C.key_of("“The Limitless  God”!") == "THE LIMITLESS GOD"
    assert C.words_of("this is, my") == ["THIS", "IS", "MY"]
    assert C.word_prefix("THIS IS", "this is my quirk")
    assert C.word_prefix("AT ITS MAXIMVM", "AT ITS MAXIMUM POWER")  # fuzzy per word
    assert not C.word_prefix("THIS IS MY", "THIS IS")
    assert not C.word_prefix("AT ITS", "THIS IS MY")
    assert C.text_sim("INDESTRUCTIBLE", "INDESTRUCTIBLE") == 1.0
    assert C.text_sim("INDESTRUCTIBLE", "INDESTRUCITBLE") > 0.85
    assert C.text_sim("COME ON", "HARDEN") < 0.5
    assert C.alnum_count("more😤") == 4 and C.latin_share("TALAAШATANI") < 1.0


def test_boxes_and_tiers():
    a, b = [0.1, 0.1, 0.3, 0.2], [0.2, 0.1, 0.4, 0.2]
    assert C.iou(a, b) == pytest.approx(1 / 3)
    assert C.containment([0.15, 0.12, 0.25, 0.18], a) == pytest.approx(1.0)
    assert C.v_iou(a, [0.5, 0.15, 0.6, 0.25]) == pytest.approx(0.05 / 0.15)
    assert C.tier_of(0.05) == "small" and C.tier_of(0.08) == "mid" and C.tier_of(0.25) == "mid"
    assert C.tier_of(0.6) == "giant"


def test_glyph_aspect_uses_word_boxes_and_ignores_spaces():
    # two words of 4 letters, each 0.1 W wide, line 0.05 H tall: 128 px / (4 * 36 px) per letter
    it = item("ABCD EFGH", [0.1, 0.5, 0.4, 0.55],
              words=[{"text": "ABCD", "box": [0.1, 0.5, 0.2, 0.55]}, {"text": "EFGH", "box": [0.3, 0.5, 0.4, 0.55]}])
    assert C.glyph_aspect(it, W, H) == pytest.approx(256 / (8 * 36))
    # Vision gave every word the line's box: the line width is used, spaces counted
    same = item("ABCD EFGH", [0.1, 0.5, 0.4, 0.55],
                words=[{"text": "ABCD", "box": [0.1, 0.5, 0.4, 0.55]}, {"text": "EFGH", "box": [0.1, 0.5, 0.4, 0.55]}])
    assert C.glyph_aspect(same, W, H) == pytest.approx(384 / (9 * 36))


# ---------------------------------------------------------------- per-sample cleaning


def test_clean_items_prefers_the_squash_read_of_stretched_type_and_drops_junk():
    giant = [0.03, 0.2, 0.98, 0.8]  # 14 letters across the frame, 0.6 H tall: glyph aspect ~0.17
    plain = item("INDES RUSTBLE", giant)
    squashed = item("INDESTRUCTIBLE", giant, squash=0.25)
    upside = item("NOSAƎ", [0.1, 0.1, 0.3, 0.2], angle=-180)
    dots = item("...", [0.5, 0.5, 0.6, 0.6])
    out = C.clean_items([plain, squashed, upside, dots], W, H)
    assert [o["text"] for o in out] == ["INDESTRUCTIBLE"]


def test_clean_items_keeps_the_plain_read_of_ordinary_type():
    box = [0.4, 0.45, 0.6, 0.5]  # "COME ON": ordinary proportions
    out = C.clean_items([item("C0ME 0N", box, squash=0.5), item("COME ON", box)], W, H)
    assert [o["text"] for o in out] == ["COME ON"]


def test_squash_reads_of_small_type_with_padded_boxes_are_duplicates():
    # Vision pads and quantises a squashed read's box: small type gets a box twice as tall as the plain read's
    plain = item("BECOME A WALL", [0.279, 0.472, 0.704, 0.533])
    sq50 = item("BECOME A WALL", [0.281, 0.472, 0.702, 0.539], squash=0.5)
    sq25 = item("BECOMEA WALL", [0.279, 0.444, 0.700, 0.578], squash=0.25)
    out = C.clean_items([sq25, sq50, plain], 960, 720)
    assert [(o["text"], o.get("squash", 1.0)) for o in out] == [("BECOME A WALL", 1.0)]


def test_a_lopsided_padded_squash_read_of_the_same_words_is_a_duplicate():
    plain = item("definition of who wants it", [0.25, 0.60, 0.75, 0.63])
    squash = item("definittenas felne wants lt", [0.25, 0.55, 0.76, 0.70], squash=0.25)  # centre 0.625, below plain's
    assert [c["text"] for c in C.clean_items([plain, squash], 1080, 1080)] == ["definition of who wants it"]


def test_squash_only_reads_of_ordinary_proportions_are_dropped():
    stray = item("17", [0.077, 0.367, 0.219, 0.511], squash=0.5)  # 136 px wide, 104 px tall, 2 glyphs: aspect 0.65
    tall = item("RIOT", [0.283, 0.022, 0.700, 0.978], squash=0.25)  # 400 px wide, 688 px tall, 4 glyphs: 0.15
    out = C.clean_items([stray, tall], 960, 720)
    assert [o["text"] for o in out] == ["RIOT"]


def test_row_fragments_merge_into_one_line_but_rows_stay_apart():
    a = item("THE ST", [0.05, 0.6, 0.35, 0.8])
    b = item("NGEST", [0.5, 0.61, 0.8, 0.8])  # same row, a character in between
    c = item("SATORU GOJO", [0.05, 0.2, 0.6, 0.3])  # another row
    out = C.clean_items([b, c, a], W, H)
    texts = sorted(o["text"] for o in out)
    assert texts == ["SATORU GOJO", "THE ST NGEST"]


# ---------------------------------------------------------------- tracking and events


def test_steady_caption_with_a_dropout_is_one_event():
    box = [0.3, 0.45, 0.7, 0.52]
    spec = {k: [item("COME ON", box)] for k in range(5, 20) if k != 11}
    ev = C.build_events(frames_of(spec, 30), W, H, FPS)
    assert len(ev) == 1
    e = ev[0]
    assert e["text"] == "COME ON" and e["n_words"] == 2 and not e["reveal"]
    assert e["start"] == pytest.approx(5 / FPS, abs=1e-3) and e["end"] == pytest.approx(20 / FPS, abs=1e-3)
    assert e["duration_frames"] == 30 and e["tier"] == "small" and e["presence"] == pytest.approx(14 / 15, abs=1e-3)


def test_long_gap_and_new_text_start_new_events():
    box = [0.3, 0.45, 0.7, 0.52]
    spec = {k: [item("COME ON", box)] for k in range(0, 5)}
    spec.update({k: [item("COME ON", box)] for k in range(10, 14)})  # gone 5 samples: a second showing
    spec.update({k: [item("HARDEN", [0.33, 0.45, 0.67, 0.52])] for k in range(14, 18)})  # replaced in place
    ev = C.build_events(frames_of(spec, 20), W, H, FPS)
    assert [e["text"] for e in ev] == ["COME ON", "COME ON", "HARDEN"]


def test_growing_line_is_one_reveal_event_with_word_times():
    def box(n):
        return [0.4 - 0.05 * n, 0.5, 0.4 + 0.05 * n, 0.56]
    spec = {}
    for k in range(0, 3):
        spec[k] = [item("THIS", box(1))]
    for k in range(3, 6):
        spec[k] = [item("THIS IS", box(2))]
    for k in range(6, 12):
        spec[k] = [item("THIS IS MY", box(3))]
    ev = C.build_events(frames_of(spec, 15), W, H, FPS)
    assert len(ev) == 1
    e = ev[0]
    assert e["text"] == "THIS IS MY" and e["reveal"]
    assert [w["t"] for w in e["word_times"]] == pytest.approx([0.0, 3 / FPS, 6 / FPS], abs=1e-3)
    assert e["width"] == pytest.approx(0.3)  # the full line's box, not the first word's


def test_stacked_lines_appearing_one_after_another_are_one_event():
    spec = {}
    for k in range(0, 15):
        spec.setdefault(k, []).append(item("shockingly", [0.05, 0.30, 0.35, 0.38]))
    for k in range(5, 15):
        spec.setdefault(k, []).append(item("that person", [0.05, 0.40, 0.38, 0.48]))
    for k in range(10, 15):
        spec.setdefault(k, []).append(item("is not", [0.05, 0.50, 0.22, 0.58]))
    ev = C.build_events(frames_of(spec, 20), W, H, FPS)
    assert len(ev) == 1
    e = ev[0]
    assert e["text"] == "shockingly that person is not" and e["n_lines"] == 3 and e["reveal"]
    assert [w["t"] for w in e["word_times"]] == pytest.approx([0, 5 / FPS, 5 / FPS, 10 / FPS, 10 / FPS], abs=1e-3)
    assert e["height"] == pytest.approx(0.08) and e["block_height"] == pytest.approx(0.28)


def test_name_plate_and_tiny_body_text_stay_separate():
    spec = {k: [item("TANJIRO KAMADO", [0.30, 0.60, 0.70, 0.66]),
                item("the eldest son of a charcoal family", [0.30, 0.67, 0.70, 0.685]),
                item("who became a demon slayer after", [0.30, 0.69, 0.68, 0.705]),
                item("PERSON", [0.0, 0.0, 1.0, 0.45])] for k in range(0, 10)}
    ev = C.build_events(frames_of(spec, 12), W, H, FPS)
    texts = sorted(e["text"] for e in ev)
    assert texts == ["PERSON", "TANJIRO KAMADO",
                     "the eldest son of a charcoal family who became a demon slayer after"]
    tiers = {e["text"]: e["tier"] for e in ev}
    assert tiers["PERSON"] == "giant" and tiers["TANJIRO KAMADO"] == "small"


def test_strobing_giant_word_with_misreads_is_one_event():
    giant = [0.03, 0.2, 0.98, 0.8]
    spec = {}
    for k in range(0, 20):
        if k % 3 == 2:
            continue  # off frame of the strobe
        spec[k] = [item("INDESTRUCTIBLE" if k % 4 else "INDESTRUGTIBLE", giant, squash=0.25)]
    spec[4] = [item("NODESTREGRL", giant, conf=0.3)]  # a garbage read in the same place
    ev = C.build_events(frames_of(spec, 25), W, H, FPS)
    assert len(ev) == 1
    e = ev[0]
    assert e["text"] == "INDESTRUCTIBLE" and e["tier"] == "giant"
    assert e["presence"] < 0.75 and e["glyph_aspect"] < 0.25


def test_split_tracks_of_one_line_are_merged():
    # a typing name plate: reads alternate between a partial and the full name, and one sample's box jumps (a glitch
    # frame), so the tracker starts a second track; both are one line, and the event is that line once
    full, part = [0.30, 0.60, 0.70, 0.66], [0.30, 0.60, 0.52, 0.66]
    spec = {0: [item("TAN JIRO", part)], 1: [item("TANJIRO KAMADO", full)], 2: [item("TANJIRO KAMADO", full)],
            3: [item("ANJIRO KAMADO", [0.33, 0.58, 0.72, 0.65])], 4: [item("TANJIRO KAMADO", full)],
            5: [item("TANJIRO KAMADO", full)]}
    tracks = C.track_lines([{"t": k / FPS, "items": C.clean_items(spec.get(k, []), W, H)} for k in range(8)],
                           W, H, FPS)
    merged = C.merge_tracks(tracks, FPS)
    assert len(merged) == 1 and len(merged[0].obs) == 6
    ev = C.build_events(frames_of(spec, 8), W, H, FPS)
    assert [e["text"] for e in ev] == ["TANJIRO KAMADO"] and ev[0]["n_lines"] == 1


def test_red_then_riot_in_one_place_stay_two_events():
    box = [0.30, 0.0, 0.68, 0.98]
    spec = {0: [item("RED", box, squash=0.25)], 1: [item("RIOT", box, squash=0.25)], 3: [item("RIOT", box, squash=0.25)],
            4: [item("RIOT", box, squash=0.25)]}
    ev = C.build_events(frames_of(spec, 6), 960, 720, FPS)
    assert [e["text"] for e in ev] == ["RED", "RIOT"]


def test_vertical_type_read_in_pieces_and_whole_is_one_small_line():
    # a credit running down the side of a name plate: the plain pass reads three pieces, a squash pass the whole column
    W2, H2 = 1920, 1080
    pieces = [item("UJUTSU KAISEN - STRON", [0.340, 0.054, 0.356, 0.473], angle=-90),
              item("OF HISTORY", [0.339, 0.576, 0.356, 0.793], angle=-90),
              item("SIX EYES", [0.340, 0.811, 0.358, 0.969], angle=-90)]
    whole = item("JUJUTSU KAISEN - STRONGEST OF HISTORY - SIX EYES", [0.341, 0.05, 0.356, 0.971], angle=-90,
                 squash=0.5)
    plate = item("SATORU GOJO", [0.425, 0.485, 0.971, 0.765])
    spec = {k: pieces + [whole, plate] for k in range(0, 8)}
    ev = C.build_events(frames_of(spec, 10), W2, H2, FPS)
    texts = sorted(e["text"] for e in ev)
    assert texts == ["JUJUTSU KAISEN - STRONGEST OF HISTORY - SIX EYES", "SATORU GOJO"]
    col = next(e for e in ev if e["text"].startswith("JUJUTSU"))
    assert col["vertical"] and col["tier"] == "small"
    assert col["height"] == pytest.approx(0.015 * W2 / H2, abs=0.004)  # the column's width, in frame heights
    assert 0.3 < col["glyph_aspect"] < 1.5 if col["glyph_aspect"] else True


def test_a_swelled_box_of_the_same_line_stays_in_its_track():
    # a glow or motion blur makes one read's box three times taller around the same words: still one caption
    small, swelled = [0.33, 0.54, 0.67, 0.615], [0.29, 0.47, 0.71, 0.69]
    spec = {k: [item("MARK HAS", swelled if k == 3 else small)] for k in range(0, 7)}
    ev = C.build_events(frames_of(spec, 10), W, H, FPS)
    assert [e["text"] for e in ev] == ["MARK HAS"]
    assert ev[0]["n_lines"] == 1 and ev[0]["height"] == pytest.approx(0.075, abs=0.005)


def test_strobing_word_hidden_for_a_few_frames_with_a_misread_between_is_one_event():
    fps = 30.0
    giant = [0.0, 0.0, 0.98, 1.0]
    spec = {k: [item("UNBREAKABLE", giant)] for k in (0, 2, 4, 6, 8)}
    spec[11] = [item("PRDREI", [0.0, 0.02, 0.54, 0.51])]  # hidden 5 frames, one misread at half height
    spec.update({k: [item("UNBREAKABLE", giant)] for k in (14, 16, 18, 20)})
    ev = C.build_events(frames_of(spec, 24, fps), W, H, fps)
    assert [e["text"] for e in ev] == ["UNBREAKABLE"]
    assert ev[0]["duration_frames"] == 21


def test_a_short_word_just_before_a_long_one_is_not_absorbed():
    fps = 30.0
    giant = [0.0, 0.0, 0.98, 1.0]
    spec = {0: [item("RED", giant)]}
    spec.update({k: [item("RIOT", giant)] for k in range(1, 12)})
    ev = C.build_events(frames_of(spec, 14, fps), W, H, fps)
    assert [e["text"] for e in ev] == ["RED", "RIOT"]


def test_a_caption_on_for_the_whole_video_does_not_take_in_short_reads_beside_it():
    cap = [0.25, 0.60, 0.75, 0.63]
    spec = {k: [item("DEFINITION OF WHO WANTS IT", cap), item("MORE", [0.45, 0.635, 0.55, 0.665])] for k in range(60)}
    for k in range(20, 24):
        spec[k] = spec[k] + [item("USA", [0.40, 0.67, 0.47, 0.70])]  # a jersey passing under it
    ev = C.build_events(frames_of(spec, 60), 1080, 1080, FPS)
    assert sorted(e["text"] for e in ev) == ["DEFINITION OF WHO WANTS IT MORE", "USA"]


def test_blocks_do_not_chain_tiny_body_text_up_to_a_headline():
    # lines of 0.02, 0.03, 0.045, 0.07 H stacked: each neighbour pair is within 1.8x, the whole stack is not
    spec = {k: [item("tiny body line one", [0.3, 0.50, 0.7, 0.52]),
                item("small line two", [0.3, 0.525, 0.7, 0.555]),
                item("medium line three", [0.3, 0.56, 0.7, 0.605]),
                item("HEADLINE FOUR", [0.3, 0.61, 0.7, 0.68])] for k in range(8)}
    ev = C.build_events(frames_of(spec, 10), W, H, FPS)
    assert all(max(ln["height"] for ln in e["lines"]) / min(ln["height"] for ln in e["lines"]) <= C.BLOCK_HEIGHT_RATIO
               for e in ev)
    assert len(ev) >= 2


def test_unreadable_lines_never_join_a_readable_caption():
    spec = {k: [item("THE", [0.10, 0.40, 0.30, 0.55]), item("tài ng g tố", [0.10, 0.56, 0.32, 0.70], conf=0.3)]
            for k in range(8)}
    ev = C.build_events(frames_of(spec, 10), W, H, FPS)
    assert sorted(e["text"] for e in ev) == ["THE", "tài ng g tố"]


# ---------------------------------------------------------------- kinds


def _ev(text, cx=0.5, cy=0.5, tier="mid", conf=1.0, n_lines=1, height=0.1, start=0.0, end=1.0, w=0.3):
    return {"text": text, "center_x": cx, "center_y": cy, "tier": tier, "conf": conf, "n_lines": n_lines,
            "n_words": len(text.split()),
            "height": height, "lines": [{"height": height}] * n_lines, "start": start, "end": end,
            "box": [cx - w / 2, cy - height * n_lines / 2, cx + w / 2, cy + height * n_lines / 2]}


def test_classify_watermarks_noise_and_ignored():
    ev = _ev
    evs = [ev("BNx"), ev("APPEARED", tier="giant"), ev("7"), ev("XQZPT", conf=0.3), ev("OMEGA", cy=0.9),
           *[ev("@editz", cx=0.93, cy=0.95, tier="small") for _ in range(3)], ev("more", cx=0.5, cy=0.95, tier="small"),
           ev("uy iia weintia foally", tier="small", conf=0.3, n_lines=5, height=0.02, cy=0.3)]
    for i, e in enumerate(evs):
        e["id"] = i
    C.classify(evs, ["BNXSFX", "BNX"], ignore=["omega"])
    assert [e["kind"] for e in evs] == ["watermark", "caption", "noise", "noise", "ignored", "watermark",
                                        "watermark", "watermark", "caption", "body"]
    # pieces of footage text (bibs) are ignored only when small and close; real captions that share letters stay
    bibs = [_ev("RICH", tier="small"), _ev("RICL", tier="small"), _ev("HUDSON", tier="small"),
            _ev("RICHARDS", tier="mid"), _ev("RICE", tier="mid"), _ev("HARDEN", tier="small"), _ev("RED", tier="giant"),
            _ev("THE", tier="mid"), _ev("REC", tier="small"), _ev("DL ON", tier="giant"), _ev("SNIRA", tier="giant")]
    for i, e in enumerate(bibs):
        e["id"] = i
    C.classify(bibs, [], ignore=["RICHARDS", "HUDSON-SMITH", "HALL", "SAMUKONGA", "TRINIDAD AND TOBAGO"])
    assert [e["kind"] for e in bibs] == ["ignored", "ignored", "ignored", "ignored"] + ["caption"] * 7
    # small type on screen for one 15 fps sample is too brief to read; a one-sample giant strobe word is a caption
    flashes = [_ev("TGBAGI", tier="small", end=1 / 15), _ev("RED", tier="giant", cy=0.2, end=1 / 15),
               _ev("COME ON", tier="small", end=0.8)]
    for i, e in enumerate(flashes):
        e["id"] = i
    C.classify(flashes, [])
    assert [e["kind"] for e in flashes] == ["noise", "caption", "caption"]


def test_pieces_of_a_faint_handle_watermark_are_watermark_too():
    evs = [_ev("dodobowe", tier="small", height=0.046), _ev("dodos", tier="small", height=0.05, cy=0.7),
           _ev("pdo", tier="small", height=0.044, cy=0.3), _ev("DO", tier="small", height=0.02, cy=0.2),
           _ev("THE STRONGEST", tier="small", height=0.044, cy=0.8), _ev("SATORU", tier="giant", height=0.6)]
    for i, e in enumerate(evs):
        e["id"] = i
    C.classify(evs, ["DODOBOWE"])
    assert [e["kind"] for e in evs] == ["watermark", "watermark", "watermark", "caption", "caption", "caption"]
    # misreads centred on the small watermark's spot: at its size, or a swelled box with letters of the handle
    spot = [_ev("dodobowe", tier="small", height=0.046), _ev("lopo", tier="small", height=0.04, cx=0.45),
            _ev("dodos", tier="mid", height=0.096, cy=0.51), _ev("HANAA", tier="small", height=0.046, cx=0.75),
            _ev("BECOME A WALL", tier="mid", height=0.1, w=0.5)]
    for i, e in enumerate(spot):
        e["id"] = i
    C.classify(spot, ["DODOBOWE"])
    assert [e["kind"] for e in spot] == ["watermark", "watermark", "watermark", "caption", "caption"]


def test_a_brief_partial_read_inside_a_longer_caption_is_a_piece_of_it():
    word = _ev("AS YGEST", tier="giant", height=0.6, w=0.9, start=30.67, end=31.53)
    piece = _ev("HES", tier="giant", height=0.5, cx=0.3, w=0.25, start=30.73, end=30.8)
    # a word just before a giant word (not on screen with it) and a small caption over it stay captions
    before = _ev("RED", tier="giant", height=0.6, w=0.5, start=30.5, end=30.6)
    small = _ev("RIOT", tier="small", height=0.05, w=0.2, start=30.8, end=30.95)
    evs = [word, piece, before, small]
    for i, e in enumerate(evs):
        e["id"] = i
    C.classify(evs, [])
    assert [e["kind"] for e in evs] == ["caption", "noise", "caption", "caption"]
    assert piece["piece_of"] == 0
    # a brief misread of a caption on all video, in a swelled box over it; footage text elsewhere stays
    cap = _ev("definition of who wants it more", tier="small", height=0.039, n_lines=2, cy=0.68, w=0.5, end=27.0)
    swelled = _ev("deflnlitienmore", tier="mid", height=0.14, cy=0.68, w=0.4, start=20.33, end=20.4)
    bib = _ev("PRRIS IOZY", tier="small", height=0.024, cx=0.8, cy=0.3, w=0.1, start=4.3, end=4.4)
    evs = [cap, swelled, bib]
    for i, e in enumerate(evs):
        e["id"] = i
    C.classify(evs, [])
    assert [e["kind"] for e in evs] == ["caption", "noise", "caption"]


def test_body_fragments_join_the_block_but_a_heading_does_not():
    block = _ev("Tanjiro is the hero because", tier="small", n_lines=6, height=0.028, cy=0.8, w=0.5, end=2.0)
    piece = _ev("uried into a de", tier="small", height=0.03, cx=0.7, cy=0.82, start=0.5, end=0.6, w=0.1)
    beside = _ev("Tanjiro ta th", tier="small", height=0.044, cx=0.2, cy=0.81, start=0.5, end=1.5, w=0.06)
    heading = _ev("TANJIRO KAMADO", tier="small", height=0.056, cy=0.68, start=0.2, end=2.0)
    elsewhere = _ev("COME ON", tier="small", height=0.03, cy=0.3, start=0.5, end=0.8)
    evs = [block, piece, heading, elsewhere, beside]
    for i, e in enumerate(evs):
        e["id"] = i
    C.classify(evs, [])
    assert [e["kind"] for e in evs] == ["body", "body", "caption", "caption", "body"]
    assert piece["body_of"] == 0


def test_handle_names_from_info_json(tmp_path):
    v = tmp_path / "bnx.sfx_1.mp4"
    v.write_bytes(b"")
    (tmp_path / "bnx.sfx_1.info.json").write_text(json.dumps({"uploader": "BNx", "uploader_id": "bnx.sfx",
                                                               "channel": "BNx"}))
    assert C.handle_names(v) == ["BNX", "BNXSFX"]


# ---------------------------------------------------------------- colour


def _scene(bg=(40, 90, 30)):
    img = np.zeros((360, 640, 3), np.uint8)
    img[:] = bg
    return img


def _ocr_box(img, color, text, org, scale, thick):
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
    return org[0], org[1] - th, org[0] + tw, org[1] + base // 2


def test_color_split_red_text_on_dark_footage():
    img = _scene((20, 20, 20))
    box = _ocr_box(img, (30, 30, 220), "PERSON", (60, 200), 3.0, 8)
    c = C.color_split(img, box)
    assert C.color_name(c["text_hex"]) == "red" and C.color_name(c["bg_hex"]) == "black"
    assert c["contrast"] > 0.1 and not c["ambiguous"]


def test_color_split_dark_text_on_a_light_plate():
    img = _scene((40, 90, 30))
    cv2.rectangle(img, (40, 120), (600, 260), (235, 240, 245), -1)  # cream/white plate wider than the text box
    box = _ocr_box(img, (20, 20, 20), "SATORU GOJO", (70, 210), 2.0, 5)
    c = C.color_split(img, box)
    assert C.color_name(c["text_hex"]) == "black" and C.color_name(c["bg_hex"]) == "white"
    assert c["contrast_ratio"] > 10


def test_color_split_bold_white_text_filling_most_of_its_box():
    # ultra-bold condensed type: the white strokes cover 70% of the box, so "text = the smaller cluster" would
    # be wrong; the ring outside the box (the footage) decides
    img = _scene((25, 25, 120))
    cv2.rectangle(img, (100, 100), (299, 199), (255, 255, 255), -1)
    for x in (140, 200, 260):
        img[100:200, x:x + 20] = (25, 25, 120)
    c = C.color_split(img, (100, 100, 300, 200))
    assert C.color_name(c["text_hex"]) == "white" and C.color_name(c["bg_hex"]) == "red"
    assert c["text_share"] == pytest.approx(0.7, abs=0.02) and not c["ambiguous"]


def test_color_names():
    assert C.color_name("#ffffff") == "white" and C.color_name("#000000") == "black"
    assert C.color_name("#d81e1e") == "red" and C.color_name("#f2e6c8") == "cream"
    assert C.color_name("#f08cd2") == "pink" and C.color_name("#808080") == "grey"


# ---------------------------------------------------------------- timing and profile


def test_offsets_and_chance():
    beats = [1.0, 1.5, 2.0]
    assert C.nearest_offset(1.05, beats) == 2  # 1.5 frames after -> rounds to 2
    assert C.nearest_offset(1.45, beats) == -2
    assert C.nearest_offset(1.0, []) is None
    # beats every 0.5 s (15 frames): +-2 frames around each = 5 of every 15 frames
    assert C.chance_share([i * 0.5 for i in range(21)], 10.0) == pytest.approx(5 / 15, abs=0.02)


def _fake_event(i, tier, height, start, dur_f, on_beat=True):
    return {"id": i, "kind": "caption", "text": f"WORD{i}", "tier": tier, "height": height, "width": 0.3,
            "duration_frames": dur_f, "n_words": 1, "n_lines": 1, "glyph_aspect": 0.3, "presence": 1.0,
            "center_x": 0.5, "center_y": 0.5, "reveal": False, "face_overlap": False, "start": start,
            "end": start + dur_f / 30, "at_start": False, "at_end": False,
            "beat_offset_frames": 0 if on_beat else 6, "onset_offset_frames": 0, "cut_offset_frames": 7,
            "end_cut_offset_frames": 0, "on_beat": on_beat, "on_onset": True, "on_cut": False, "ends_on_cut": True,
            "color": {"text_hex": "#ffffff", "text_name": "white"}}


def test_summarize_schema_and_tier_stats():
    v = {"stem": "x", "duration": 30.0, "beats": [i * 0.5 for i in range(60)], "cuts": [3.0, 9.0],
         "events": [_fake_event(0, "giant", 0.6, 1.0, 6), _fake_event(1, "giant", 0.5, 2.0, 4, on_beat=False),
                    _fake_event(2, "small", 0.04, 3.0, 30),
                    {**_fake_event(3, "small", 0.02, 4.0, 300), "kind": "watermark"}]}
    s = C.summarize([v])
    assert s["events"] == 3 and s["excluded"] == {"watermark": 1}
    g = s["tiers"]["giant"]
    assert g["count"] == 2 and g["height"]["median"] == pytest.approx(0.55) and g["on_beat_share"] == 0.5
    assert g["duration_frames"]["median"] == pytest.approx(5)
    assert s["tiers"]["mid"]["count"] == 0 and s["tiers"]["mid"]["height"]["median"] is None
    assert s["colors"][0]["name"] == "white" and s["center_y_thirds"]["middle"] == 1.0
    assert s["ends_on_cut_share"] == 1.0 and s["on_cut_share"] == 0.0 and s["on_beat_chance"] is not None
    json.dumps(s)  # serialisable


def test_decimate_picks_the_sample_nearest_each_slower_time():
    frames = [{"t": round(k / 30, 4), "items": [], "frame": k} for k in range(31)]
    half = C.decimate(frames, 15.0)
    assert [fr["frame"] for fr in half] == list(range(0, 31, 2))
    assert [fr["frame"] for fr in C.decimate(frames, 10.0)] == list(range(0, 31, 3))


def test_a_faster_cached_run_is_decimated_instead_of_rerun(tmp_path, monkeypatch):
    v = tmp_path / "clip.mp4"
    v.write_bytes(b"x")
    cache = tmp_path / "cache"
    cache.mkdir()
    key30 = C.ocr_cache_key(v, 30.0, C.DEFAULT_SQUASH, C.DEFAULT_MIN_HEIGHT)
    lines = [json.dumps({"t": round(k / 30, 4), "frame": k, "items": []}) for k in range(30)]
    (cache / f"ocr-clip-{key30}.jsonl").write_text("\n".join(lines) + "\n")
    monkeypatch.setattr(C, "ensure_binary", lambda *a, **k: pytest.fail("must not run the tool"))
    frames = C.run_ocr(v, fps=15.0, cache_dir=cache)
    assert [fr["frame"] for fr in frames] == list(range(0, 30, 2))


def test_ocr_cache_key_tracks_identity_and_settings(tmp_path):
    import os
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x" * 10)
    k = C.ocr_cache_key(src, 15, (0.5, 0.25), 0.008)
    assert k == C.ocr_cache_key(src, 15.0, [0.5, 0.25], 0.008)
    assert len({k, C.ocr_cache_key(src, 30, (0.5, 0.25), 0.008), C.ocr_cache_key(src, 15, (), 0.008),
                C.ocr_cache_key(src, 15, (0.5, 0.25), 0.01)}) == 4
    os.utime(src, ns=(1, 1))
    assert C.ocr_cache_key(src, 15, (0.5, 0.25), 0.008) != k


# ---------------------------------------------------------------- the Swift tool (macOS only)

needs_vision = pytest.mark.skipif(sys.platform != "darwin" or shutil.which("swiftc") is None
                                  or shutil.which("ffmpeg") is None,
                                  reason="Apple Vision OCR needs macOS with swiftc (and ffmpeg for the clip)")


@pytest.fixture(scope="module")
def text_clip(tmp_path_factory):
    d = tmp_path_factory.mktemp("captionstudy")
    for k in range(45):  # 1.5 s at 30 fps; "HELLO WORLD" on screen from 0.5 s to 1.0 s
        img = np.full((360, 640, 3), (40, 60, 90), np.uint8)
        if 15 <= k < 30:
            cv2.putText(img, "HELLO WORLD", (90, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (255, 255, 255), 5, cv2.LINE_AA)
        cv2.imwrite(str(d / f"f{k:03d}.png"), img)
    out = d / "text.mp4"
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-framerate", "30", "-i", str(d / "f%03d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


@needs_vision
def test_vision_text_reads_a_synthetic_caption(text_clip, tmp_path, monkeypatch):
    monkeypatch.setattr(C, "binary_path", lambda: tmp_path / "bin" / "vision_text")
    try:
        C.ensure_binary()
    except C.StudyError as exc:
        pytest.skip(f"vision_text did not build: {exc}")
    frames = C.run_ocr(text_clip, fps=10, squash=(0.5,), cache_dir=tmp_path / "cache")
    assert len(frames) == 15 and all("faces" in f for f in frames)
    assert len(list((tmp_path / "cache").glob("ocr-*.jsonl"))) == 1
    ev = C.build_events(frames, 640, 360, 10)
    hello = [e for e in ev if "HELLO" in e["text"].upper()]
    assert len(hello) == 1
    e = hello[0]
    assert e["start"] == pytest.approx(0.5, abs=0.11) and e["end"] == pytest.approx(1.0, abs=0.11)
    assert 0.05 < e["height"] < 0.2 and e["box"][1] > 0.35  # y measured from the top: text sits below the middle

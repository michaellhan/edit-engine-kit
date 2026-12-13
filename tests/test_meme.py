"""Meme-sound re-caption format (meme.py): caption timing, boxes, story shot frames, the crush."""

import numpy as np
import pytest

from edit_engine.meme import (
    FPS,
    CaptionLook,
    caption_boxes,
    caption_texts,
    crush_frame,
    load_sound,
    recaption,
    story_shots,
)


@pytest.fixture
def sound():
    return load_sound("minecraft-favorite-thing")


def test_template_parts_end_before_drop(sound):
    assert [p.name for p in sound.parts] == ["question", "think", "flex", "victim"]
    assert all(p.t0 < sound.drop for p in sound.parts)
    assert sound.drop < sound.end
    assert [sound.words[i].w for i in sound.punch] == ["kill", "little", "fucking", "kids"]


def test_recaption_swaps_runs_and_keeps_time(sound):
    words = recaption(sound, {"Minecraft?": "CHESS??", "kill": "BEAT", "with my diamonds.": "IN THE WCC 3 TIMES??#!"})
    texts = [w.text for w in words]
    assert "CHESS??" in texts and "Minecraft?" not in texts
    assert "f*cking" in texts and "fucking" not in texts  # censored
    i = texts.index("IN")
    tail = words[i:i + 5]
    assert [w.text for w in tail] == ["IN", "THE", "WCC", "3", "TIMES??#!"]
    src = [w for w in sound.words if w.w in ("with", "diamonds.")]
    assert tail[0].t0 == pytest.approx(src[0].t0) and tail[-1].t1 == pytest.approx(src[-1].t1)
    assert all(a.t1 == pytest.approx(b.t0) for a, b in zip(tail, tail[1:]))
    # red by default: swapped words + the sound's punch words
    assert {w.text for w in words if w.red} >= {"CHESS??", "BEAT", "little", "f*cking", "kids", "WCC"}
    assert not next(w for w in words if w.text == "What").red


def test_recaption_rejects_unheard_and_overlap(sound):
    with pytest.raises(ValueError, match="not heard"):
        recaption(sound, {"Fortnite": "X"})
    with pytest.raises(ValueError, match="overlaps"):
        recaption(sound, {"my diamonds.": "X", "with my": "Y"})


def test_caption_boxes_break_on_sentence_colour_and_part(sound):
    words = recaption(sound, {"Minecraft?": "BOXING??"})
    boxes = caption_boxes(words, 5)
    assert all(len(b) <= 5 for b in boxes)
    for b in boxes:
        assert len({w.red for w in b}) == 1 and len({w.part for w in b}) == 1
        assert all(not w.text.rstrip("#!").endswith((".", "?")) for w in b[:-1])
    assert sum(len(b) for b in boxes) == len(words)


def test_caption_texts_frames(sound):
    words = recaption(sound, {"Minecraft?": "BOXING??"})
    s0 = sound.drop - 194 / FPS
    texts = caption_texts(words, CaptionLook(), s0, 194)
    assert texts and all(t.from_frame >= 0 and t.duration_frames > 0 for t in texts)
    for a, b in zip(texts, texts[1:]):
        assert a.from_frame + a.duration_frames <= b.from_frame + 1e-9
    assert texts[-1].from_frame + texts[-1].duration_frames <= 194
    for t in texts:
        assert all(t.from_frame <= w.frame < t.from_frame + t.duration_frames for w in t.words)


def test_story_shots_fill_to_drop(sound):
    parts = {"question": [{"src": "a.mp4", "start": 1.0}], "think": [{"src": "b.mp4", "start": 2.0}],
             "flex": [{"src": "c.mp4", "start": 0.0}, {"src": "d.mp4", "start": 5.0}],
             "victim": [{"src": "e.mp4", "start": 3.0, "beats": 4}]}
    shots = story_shots(sound, parts)
    frames = sum(round((s["end"] - s["start"]) * FPS) for s in shots)
    assert frames == round(sound.drop * FPS)
    assert "beats" not in shots[-1] and shots[-1]["_part"] == "victim"
    # a part with no shots extends the one before it
    shots2 = story_shots(sound, {"question": parts["question"], "flex": parts["flex"], "victim": parts["victim"]})
    assert sum(round((s["end"] - s["start"]) * FPS) for s in shots2) == round(sound.drop * FPS)
    with pytest.raises(ValueError, match="unknown parts"):
        story_shots(sound, {"intro": parts["question"]})
    with pytest.raises(ValueError, match="needs a shot"):
        story_shots(sound, {"think": parts["think"]})


def test_crush_frame_deepens():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 255, (64, 36, 3), dtype=np.uint8)
    assert np.array_equal(crush_frame(img, 0.0, "red"), img)
    full = crush_frame(img, 1.0, "red")
    # fully crushed: only black and the red
    colours = {tuple(c) for c in full.reshape(-1, 3)}
    assert colours <= {(0, 0, 0), tuple(int(v) for v in full.reshape(-1, 3).max(axis=0))}
    assert (full.sum(axis=2) == 0).mean() > (crush_frame(img, 0.5, "red").sum(axis=2) == 0).mean()
    mono = crush_frame(img, 1.0, "mono")
    assert {tuple(c) for c in mono.reshape(-1, 3)} <= {(0, 0, 0), (255, 255, 255)}

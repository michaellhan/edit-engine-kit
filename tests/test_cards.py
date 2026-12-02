"""Designed cards (story CardSpec -> edl.Card) and the pencil sketch still (sketch.py)."""

from pathlib import Path

import cv2
import numpy as np

from edit_engine.edl import EditPlan
from edit_engine.sketch import crop_box, pencil, sketch_still
from edit_engine.story import CardSpec, Shot, make_card


def _video(path: Path, n: int = 30) -> Path:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (320, 180))
    for i in range(n):
        img = np.full((180, 320, 3), 200, np.uint8)
        cv2.circle(img, (100 + i, 90), 40, (30, 30, 30), -1)
        w.write(img)
    w.release()
    return path


def test_crop_box_stays_inside_and_keeps_aspect():
    x, y, cw, ch = crop_box(1920, 1080, 0.95, 0.5, 1.0, 0.75)
    assert x + cw <= 1920 and y == 0 and ch == 1080
    assert abs(cw / ch - 0.75) < 0.01


def test_pencil_is_white_paper_with_dark_strokes():
    img = np.full((200, 200, 3), 230, np.uint8)
    cv2.rectangle(img, (60, 60), (140, 140), (20, 20, 20), -1)
    g = pencil(img)
    assert g.dtype == np.uint8 and g.shape == (200, 200)
    assert np.median(g) > 200  # mostly paper
    assert g.min() < 60  # the edge drawn dark


def test_sketch_still_is_cached(tmp_path):
    src = _video(tmp_path / "clip.mp4")
    a = sketch_still(src, 0.5, tmp_path / "sk")
    b = sketch_still(src, 0.5, tmp_path / "sk")
    assert a == b and a.exists()
    img = cv2.imread(str(a))
    assert img.shape[1] == 1000 and abs(img.shape[1] / img.shape[0] - 0.75) < 0.01


def test_make_card_kinds(tmp_path):
    src = _video(tmp_path / "footage.mp4")
    c = make_card(CardSpec(kind="definition", text="Winner.", sub="noun", params={"flash_frames": 3}), 10, 30,
                  tmp_path, tmp_path / "cache")
    assert (c.kind, c.from_frame, c.duration_frames, c.text) == ("definition", 10, 30, "Winner.")
    s = make_card(CardSpec(kind="sketch", from_src="footage.mp4", t=0.4), 0, 20, tmp_path, tmp_path / "cache")
    assert s.kind == "image" and Path(s.path).exists() and s.src.startswith("cards/")
    assert src.exists()


def test_shot_cards_round_trip_in_spec_and_plan_schema():
    shot = Shot.model_validate({"src": "@black", "start": 0, "beats": 3,
                                "cards": [{"kind": "toggle", "lines": ["Quit", "Finish"], "params": {"from": "10"}}]})
    assert shot.cards[0].kind == "toggle"
    assert "cards" in EditPlan.model_fields

"""Red ranking format (redrank.py): cut-outs, the group picture and the story spec it writes."""

import json

import cv2
import numpy as np

from edit_engine import redrank
from edit_engine.story import StorySpec, make_card


def _cut(h=1100):
    c = np.zeros((h, redrank.CUT_W, 4), np.uint8)
    cv2.ellipse(c, (redrank.CUT_W // 2, 220), (150, 210), 0, 0, 360, (20, 10, 120, 255), -1)
    c[420:, 200:-200] = (12, 4, 40, 255)
    return c


def test_portrait_is_normalised_to_the_face():
    img = np.full((800, 600, 3), 120, np.uint8)
    alpha = np.zeros((800, 600), np.uint8)
    cv2.circle(alpha, (300, 200), 100, 255, -1)
    alpha[300:, 100:500] = 255
    out = redrank.frame_portrait(img, alpha, (240, 140, 120, 150))
    k = redrank.FACE_PX / 150
    assert out.shape[1] == redrank.CUT_W and out.shape[0] == int((140 + redrank.BODY_FACES * 150 - 100) * k)
    assert out[4, redrank.CUT_W // 2, 3] > 100 and out[4, 5, 3] == 0  # trimmed to the hair, centred on the face
    assert out[..., :3].max() < 170  # dark red ink, never a bright photo


def test_only_the_face_owner_stays():
    a = np.zeros((200, 300), np.uint8)
    a[20:200, 20:120] = 255
    a[40:200, 200:280] = 255
    m = redrank.main_subject(a, (40, 30, 50, 50))
    assert m[100, 60] == 255 and m[100, 240] == 0


def test_spec_counts_down_and_names_its_source(tmp_path):
    (tmp_path / "cut").mkdir()
    (tmp_path / "rank").mkdir()
    for k in ("a", "b", "c"):
        cv2.imwrite(str(tmp_path / "cut" / f"{k}.png"), _cut())
    rank = {"name": "richest-test", "title": "RICHEST", "sub": "2026", "source": "Forbes, December 1, 2026",
            "song": {"path": "music/x.m4a", "drop": 5.0, "bpm": 120},
            "entries": [{"name": n.upper(), "value": v, "portrait": n} for n, v in
                        (("c", "$1B"), ("b", "$2B"), ("a", "$3B"))]}
    p = tmp_path / "rank" / "richest-test.json"
    p.write_text(json.dumps(rank))
    out = redrank.build(p)
    spec = StorySpec.model_validate_json(out.read_text())
    assert (tmp_path / "cut" / "group-richest-test.png").exists()
    assert sum(s.end for s in spec.story) == 4.0  # 8 beats at 120 bpm up to the drop
    cards = [s.cards[0] for s in spec.montage]
    assert [c.params["layout"] for c in cards[:3]] == ["name", "number", "side"]
    assert [c.note for c in cards[::3]] == ["3", "2", "1"]
    assert all("Forbes" in c.sub for c in cards if c.params["layout"] in ("number", "side"))
    made = make_card(cards[0], 0, 30, tmp_path, tmp_path)
    assert made.kind == "rank" and made.src == "cards/c.png"

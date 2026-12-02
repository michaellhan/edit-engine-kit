"""Anchors: circle detection on synthetic frames and the crop that lands an anchor on a screen point (offline)."""

import cv2
import numpy as np
import pytest

from edit_engine.anchors import AnchorPt, circles, crop_for


def _frame(cx=400, cy=200, r=70, w=854, h=480, seed=0):
    rng = np.random.default_rng(seed)
    img = rng.integers(40, 70, (h, w, 3)).astype(np.uint8)
    cv2.circle(img, (cx, cy), r, (230, 230, 230), -1)
    cv2.circle(img, (cx, cy), r // 3, (20, 20, 20), -1)  # an iris / lens: a dark centre in a bright disc
    return img


def test_the_strongest_circle_is_the_drawn_disc():
    got = circles(_frame())
    assert got, "no circle found"
    best = got[0]
    assert best.x == pytest.approx(400 / 854, abs=0.02)
    assert best.y == pytest.approx(200 / 480, abs=0.03)
    assert best.r == pytest.approx(70 / 480, rel=0.25)
    assert circles(np.full((480, 854, 3), 55, np.uint8)) == []


def test_crop_lands_the_anchor_on_the_screen_point():
    a = AnchorPt(0.5, 0.5, 0.05)
    cx, cy, z, (x, y, r) = crop_for(a, 1920, 1080, 0.5, 0.42, 0.06)
    assert z > 1.0
    assert (x, y) == pytest.approx((0.5, 0.42), abs=0.01)
    assert r == pytest.approx(0.06, abs=0.005)
    edge = AnchorPt(0.02, 0.5, 0.05)  # near the frame edge: the crop is clamped and says where it really lands
    *_, (ex, _ey, _er) = crop_for(edge, 1920, 1080, 0.5, 0.42, 0.06)
    assert ex < 0.5

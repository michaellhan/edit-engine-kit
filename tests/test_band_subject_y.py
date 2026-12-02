import cv2
import numpy as np

from edit_engine.stills import band_subject_y


def _clip(path, img, frames=6):
    h, w = img.shape[:2]
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (w, h))
    for _ in range(frames):
        out.write(img)
    out.release()


def test_no_face_keeps_the_segment_framing(tmp_path):
    # a card or tweet (no face) returns None, so the compiler keeps the segment's own subject_y
    img = np.full((640, 360, 3), 240, np.uint8)
    cv2.rectangle(img, (40, 200), (320, 440), (30, 30, 30), -1)
    p = tmp_path / "still_card.mp4"
    _clip(p, img)
    assert band_subject_y(str(p), 0.5625) is None


def test_missing_clip_is_none(tmp_path):
    assert band_subject_y(str(tmp_path / "still_missing.mp4"), 0.5625) is None

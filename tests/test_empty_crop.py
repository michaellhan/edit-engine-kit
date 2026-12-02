import cv2
import numpy as np

from edit_engine.visual import EMPTY_CROP_SHARE, empty_crop_share


def _clip(path, img, frames=8):
    h, w = img.shape[:2]
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (w, h))
    for _ in range(frames):
        out.write(img)
    out.release()


def _texture(h, w, seed=0):
    rng = np.random.default_rng(seed)
    return cv2.resize(rng.integers(40, 220, (h // 8, w // 8, 3), dtype=np.uint8), (w, h),
                      interpolation=cv2.INTER_NEAREST)


def test_webcam_tile_over_black_reads_as_empty(tmp_path):
    # a Zoom recording: a small webcam tile top-right, the rest flat black screen share
    img = np.zeros((360, 640, 3), np.uint8)
    img[0:90, 480:640] = _texture(90, 160)
    p = tmp_path / "zoom.mp4"
    _clip(p, img)
    tile = (560 / 640, 45 / 360, 1.5)  # the face track's (cx, cy, zoom) on the tile
    assert empty_crop_share(str(p), 0.1, 9 / 16, 0.875, 0.125, (), tile) >= EMPTY_CROP_SHARE


def test_full_frame_picture_is_not_empty(tmp_path):
    p = tmp_path / "broll.mp4"
    _clip(p, _texture(360, 640, seed=1))
    assert empty_crop_share(str(p), 0.1, 9 / 16, 0.5, 0.5) < 0.05

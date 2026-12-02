"""stills -> vertical clips: size, length, motion, framing kinds, transparent PNGs, card layout (paper fill,
tweet footer / logo cut, strip reflow)."""

from __future__ import annotations

import subprocess

import cv2
import numpy as np

from edit_engine.media import probe_video
from edit_engine.stills import CARD_FILL, FPS, H, W, card_layout, convert_dir, reflow, still_to_clip


def _frames(path, n=2):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "gray",
                          "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W)


def _picture(w=1600, h=1000):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = np.linspace(40, 200, w, dtype=np.uint8)[None, :, None]
    cv2.rectangle(img, (w // 2 - 120, h // 3), (w // 2 + 120, h // 3 + 300), (255, 255, 255), -1)
    return img


def test_photo_clip_is_vertical_cfr_and_moves(tmp_path):
    src = tmp_path / "photo.png"
    cv2.imwrite(str(src), _picture())
    c = still_to_clip(src, tmp_path / "out.mp4", seconds=1.0)
    info = probe_video(c.out)
    assert (info.width, info.height) == (W, H)
    f = _frames(c.out)
    assert len(f) == FPS
    assert np.abs(f[0].astype(int) - f[-1].astype(int)).mean() > 1.0  # the push-in moves the picture
    assert c.kind == "photo"


def test_card_on_flat_paper_fills_the_width_and_alpha_is_flattened(tmp_path):
    rgba = np.zeros((600, 1500, 4), np.uint8)
    rgba[100:500, 100:1400] = (0, 0, 0, 255)  # opaque black text block on a transparent page
    src = tmp_path / "tweet_test.png"
    cv2.imwrite(str(src), rgba)
    c = still_to_clip(src, tmp_path / "card.mp4", seconds=0.5)
    assert c.kind == "card" and c.mode == "fit"
    f = _frames(c.out)[0]
    assert f[:200].mean() > 240 and f[H // 2, :40].mean() > 240  # the page's own white fills the frame
    ink = np.flatnonzero(f[H // 2] < 60)
    assert 0.8 * W < ink[-1] - ink[0] < CARD_FILL * W  # the block (its content box less the pad) spans the width


NAVY, GREY, WHITE = (43, 32, 21), (90, 90, 90), (230, 230, 230)


def _tweet(footer=True, quote=False, long_body=False):
    """A dark-mode tweet card: rounded corners on a white page, 3 px border, header with the X logo at the far
    right, a body, then (footer) the timestamp line, a thin rule, likes and a 'Read replies' button."""
    img = np.full((900, 1650, 3), NAVY, np.uint8)
    for edge in (np.s_[:3], np.s_[-3:], np.s_[:, :3], np.s_[:, -3:]):
        img[edge] = GREY
    for y in range(30):  # the page outside each rounded corner
        k = 30 - int((30 ** 2 - (30 - y) ** 2) ** 0.5)
        img[y, :k] = img[y, -k or 1650:] = img[-1 - y, :k] = img[-1 - y, -k or 1650:] = 255
    cv2.circle(img, (110, 110), 60, WHITE, -1)  # avatar
    img[70:100, 200:500] = WHITE  # name
    img[120:150, 200:420] = WHITE  # handle
    img[80:130, 1540:1590] = WHITE  # X logo
    img[230:280, 60:1500 if long_body else 700] = WHITE  # body
    if quote:  # a quoted post: a thin frame whose ends run down its sides
        cv2.rectangle(img, (60, 300), (1590, 380), GREY, 2)
        img[320:340, 80:600] = WHITE
    if footer:
        img[400:440, 60:500] = WHITE  # timestamp
        img[480:482, 50:1600] = GREY  # rule
        img[520:560, 60:900] = WHITE  # likes, reply, copy link
        cv2.rectangle(img, (50, 600), (1600, 700), GREY, 2)  # 'Read 6 replies'
        img[640:660, 700:950] = WHITE
    return img


def test_tweet_loses_its_footer_and_corner_logo():
    (x0, y0, x1, y1), paper = card_layout(_tweet(), tweet=True)
    assert paper == NAVY
    assert y1 <= 400  # timestamp, likes and replies cut
    assert 700 < x1 < 1540  # sized by its words, not by the logo at the card's far edge
    assert x0 <= 50 and y0 <= 40  # avatar kept with a little paper
    # a quoted post's frame is not a footer rule, and words that reach under the logo keep it
    (_, _, x1, y1), _ = card_layout(_tweet(footer=False, quote=True, long_body=True), tweet=True)
    assert y1 >= 380 and x1 >= 1590


def test_card_without_flat_paper_has_no_colour():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 255, (600, 900, 3), dtype=np.uint8)  # a photo-like border
    img[150:450, 200:700] = 255
    assert card_layout(img)[1] is None


def _strip():
    """Two full lines of 'words' across a 1700 px page strip, plus a third line its bottom edge slices."""
    rng = np.random.default_rng(1)
    img = np.full((240, 1700, 3), 255, np.uint8)
    for top, bottom in ((60, 106), (120, 166), (180, 202)):
        x = 90
        while x < 1600:
            wd = int(rng.integers(50, 180))
            img[top:bottom, x:min(1610, x + wd)] = 20
            x += wd + 20
    return img


def test_wide_doc_strip_is_reflowed_at_word_gaps():
    img = _strip()
    out = reflow(img, (255, 255, 255))
    assert out is not None and out.shape[1] < img.shape[1] / 2 and out.shape[0] > 3 * 50
    dark = lambda a: int((a < 128).any(axis=2).sum())  # noqa: E731
    assert dark(out) == dark(img[:170])  # every word of the full lines copied as pixels; the sliced line dropped


def test_doc_strip_clip_reads_as_lines_not_a_hairline(tmp_path):
    src = tmp_path / "doc_strip.png"
    cv2.imwrite(str(src), _strip())
    f = _frames(still_to_clip(src, tmp_path / "strip.mp4", seconds=0.3).out)[0]
    rows = np.flatnonzero((f < 128).sum(axis=1) > 20)
    assert rows[-1] - rows[0] > 0.15 * H  # several lines tall (the strip fitted to the width would be ~60 px)


def test_convert_dir_skips_up_to_date_clips(tmp_path):
    (tmp_path / "in").mkdir()
    cv2.imwrite(str(tmp_path / "in" / "math_plot.png"), _picture(800, 800))
    first = convert_dir(tmp_path / "in", tmp_path / "out", seconds=0.3)
    assert [c.out.name for c in first] == ["still_math_plot.mp4"] and first[0].kind == "art"
    assert convert_dir(tmp_path / "in", tmp_path / "out", seconds=0.3) == []


def test_still_clips_are_intended_content_not_blank_or_duplicate():
    from edit_engine import qc
    from edit_engine.scenes import Segment

    def card(name, **kw):
        return Segment(id=f"{name}#0.0", source=f"assets/x/footage/{name}.mp4", start=0, end=3, shot_index=0,
                       brightness=0.05, flags=["blank", "duplicate", "text", "watermark"], quality=0.2,
                       tags={"description": "a dark-mode tweet", "shot_type": "graphic", "source": "gemini"}, **kw)

    tweet, video = card("still_tweet_a"), card("broll_night_sky")
    qc.mark_stills([tweet, video])
    assert tweet.usable and tweet.flags == ["watermark"] and tweet.quality == qc.SOFT_FLAGS["watermark"]
    assert not video.usable  # real footage keeps its flags
    assert not qc.hard_to_read(tweet) and qc.read_class(qc.readability(tweet)) != "busy"

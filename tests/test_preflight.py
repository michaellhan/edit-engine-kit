"""Pre-render check (preflight.py): what each clip really shows, on synthetic sources with known black and plates."""

import json
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from edit_engine import compiler, preflight
from edit_engine.edl import Clip, ClipSource, EditPlan
from edit_engine.scenes import Segment

FPS = 30


def _video(path: Path, frames: list[np.ndarray]) -> Path:
    h, w = frames[0].shape[:2]
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(FPS),
           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p", "-g", "15",
           str(path)]
    subprocess.run(cmd, input=b"".join(f.tobytes() for f in frames), check=True)
    return path


def _scene(rng, w: int, h: int, i: int) -> np.ndarray:
    """A mid-grey picture with moving texture: not black, no plate."""
    f = np.full((h, w, 3), 110, np.uint8)
    f += rng.integers(0, 40, (h, w, 1), dtype=np.uint8)
    cv2.circle(f, (40 + 3 * i % (w - 80), h // 3), 30, (60, 160, 220), -1)
    return f


def _plate(f: np.ndarray) -> np.ndarray:
    """A white lower-third label with dark lettering, its rule just under it touching a white machine bar that runs
    on down (the "CoWoS Process | SPIL" case as the edit's crop framed it)."""
    h, w = f.shape[:2]
    y0, y1 = int(0.70 * h), int(0.735 * h)
    cv2.rectangle(f, (int(0.12 * w), y0), (int(0.86 * w), y1), (255, 255, 255), -1)
    cv2.putText(f, "CoWoS Process | SPIL", (int(0.14 * w), y1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (20, 20, 20), 2,
                cv2.LINE_AA)
    cv2.rectangle(f, (int(0.12 * w), y1 + 1), (int(0.86 * w), y1 + 4), (60, 200, 90), -1)  # green rule
    cv2.rectangle(f, (int(0.06 * w), y0 + 4), (int(0.13 * w), int(0.9 * h)), (255, 255, 255), -1)  # machine bar
    cv2.rectangle(f, (int(0.06 * w), y1 + 14), (int(0.7 * w), int(0.8 * h)), (255, 255, 255), -1)  # its white band
    return f


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("preflight")
    rng = np.random.default_rng(3)
    w, h = 360, 640  # 9:16: a fill clip shows the whole frame
    black = [np.full((h, w, 3), 4, np.uint8) if i < 30 else _scene(rng, w, h, i) for i in range(90)]
    plate = [_plate(_scene(rng, w, h, i)) if 30 <= i < 75 else _scene(rng, w, h, i) for i in range(90)]
    return {"black": _video(d / "black.mp4", black), "plate": _video(d / "plate.mp4", plate)}


@pytest.fixture(scope="module")
def plan() -> EditPlan:
    fx = json.loads((Path(__file__).parent / "fixtures" / "edit_plan.sample.json").read_text())
    fx["clips"] = []
    return EditPlan.model_validate(fx)


def mk(path, start: float, frames: int, cid="c001", seg="s#0.0", layout="fill") -> Clip:
    return Clip(id=cid, src=f"clips/{cid}.mp4", from_frame=0, duration_frames=frames,
                source=ClipSource(path=str(path), start=start, duration=frames / FPS, segment_id=seg, layout=layout))


def test_a_clip_that_opens_on_black_leader_is_caught(media, plan):
    # 1 s of black, then the picture: a clip from 0.2 s shows ~0.8 s of black (24 frames)
    found = preflight.check_clip(mk(media["black"], 0.2, 60), plan)
    assert [f.kind for f in found] == ["blank"]
    assert 21 <= found[0].frames <= 27
    assert found[0].t0 == pytest.approx(0.2, abs=0.05) and found[0].t1 == pytest.approx(0.97, abs=0.1)
    assert preflight.check_clip(mk(media["black"], 1.1, 45), plan) == []  # clear of it: nothing
    assert preflight.check_clip(mk(media["black"], 0.9, 45), plan) == []  # 0.1 s of black: a dip, not a gap


def test_fitted_black_counts_only_the_picture(media, plan):
    # a fitted (16:9-style) layout puts black around the picture; that black is the layout, not a gap
    assert preflight.check_clip(mk(media["black"], 1.2, 30, layout="fitBlack"), plan) == []
    assert [f.kind for f in preflight.check_clip(mk(media["black"], 0.0, 30, layout="fitBlack"), plan)] == ["blank"]


def test_a_label_plate_joined_to_a_white_machine_is_caught(media, plan):
    found = preflight.check_clip(mk(media["plate"], 0.5, 45), plan)
    assert [f.kind for f in found] == ["plate"]
    assert found[0].t0 >= 1.0 - 1e-6 and found[0].t1 <= 2.5
    assert preflight.check_clip(mk(media["plate"], 2.55, 12), plan) == []  # after the label is gone


def test_findings_are_cached_by_the_clips_pixels(media, plan, tmp_path):
    c = mk(media["black"], 0.2, 60)
    first = preflight.check_clip(c, plan, tmp_path)
    assert len(list(tmp_path.glob("*.json"))) == 1
    assert preflight.check_clip(c, plan, tmp_path) == first
    preflight.check_clip(mk(media["black"], 1.1, 45), plan, tmp_path)  # another span: its own entry
    assert len(list(tmp_path.glob("*.json"))) == 2


def test_findings_feed_the_next_compile(media):
    src = str(media["plate"])
    win = [Segment(id=f"s#{i}.0", source=src, start=float(i), end=float(i + 1), shot_index=0, quality=0.8,
                   src_width=1920, src_height=1080) for i in range(3)]
    covered: dict[str, list[list[float]]] = {}
    found = [preflight.Finding("plate", "c004", "s#0.0", src, 1.2, 1.8, 18, top=0.70, bottom=0.735),
             preflight.Finding("blank", "c002", "s#0.0", "lead.mp4", 0.2, 0.9, 24)]
    assert preflight.apply(found, win, covered)
    # the plate flags the window it is on (s#1.0), not the clip's own segment it drifted out of
    assert "plate" in win[1].flags and "text" in win[1].flags and win[1].quality < 0.8
    assert "plate" not in win[0].flags
    assert covered == {"lead.mp4": [[0.05, 1.05]]}  # the blank stretch, a little wider: the fade's dim edge
    assert not preflight.apply(found, win, covered)  # nothing new: the loop stops


def test_a_plate_along_the_bottom_is_cropped_off_not_swapped(media):
    src = str(media["plate"])

    def shot(**kw):
        return [Segment(id=f"g#{i}.0", source=src, start=float(i), end=float(i + 1), shot_index=0,
                        src_width=1920, src_height=1080, **kw) for i in range(2)] \
            + [Segment(id="g#2.0", source=src, start=2.0, end=3.0, shot_index=1, src_width=1920, src_height=1080)]

    bug = preflight.Finding("plate", "c008", "g#0.0", src, 0.2, 0.7, 15, top=0.9, bottom=0.95)  # a scorebug
    win = shot()
    assert preflight.apply([bug], win, {})
    # a bottom band on every window of its camera shot (compiler.bottom_banner crops above it); the shot stays
    assert all(compiler.bottom_banner(g) == pytest.approx(0.89) for g in win[:2])
    assert compiler.bottom_banner(win[2]) is None and not any("plate" in g.flags for g in win)
    assert preflight.apply([bug], win, {}) and "plate" in win[0].flags  # still showing after the crop: swap it
    tall = [Segment(id="g#0.0", source=src, start=0, end=1, shot_index=0, src_width=1080, src_height=1920)]
    assert preflight.apply([bug], tall, {}) and "plate" in tall[0].flags  # a vertical source has no band to crop


def test_a_plates_height_is_measured_in_the_source(media, plan):
    (f,) = preflight.check_clip(mk(media["plate"], 0.5, 45), plan)
    assert f.top == pytest.approx(0.70, abs=0.02) and f.bottom == pytest.approx(0.735, abs=0.02)


def test_stills_punch_ins_and_your_intro_are_not_checked(media):
    segs = {"still_tweet_x#0.0": Segment(id="still_tweet_x#0.0", source=str(media["plate"]), start=0, end=3,
                                         shot_index=0),
            "ui#0.0": Segment(id="ui#0.0", source=str(media["plate"]), start=0, end=3, shot_index=0,
                              tags={"focus": [0.1, 0.1, 0.5, 0.5]}),
            "s#0.0": Segment(id="s#0.0", source=str(media["plate"]), start=0, end=3, shot_index=0)}
    assert not preflight.checkable(mk(media["plate"], 0, 30, seg="ui#0.0"), segs, set())
    assert not preflight.checkable(mk(media["plate"], 0, 30, seg="black"), segs, set())
    assert not preflight.checkable(mk(media["plate"], 0, 30, seg="s#0.0"), segs, {str(media["plate"])})
    assert preflight.checkable(mk(media["plate"], 0, 30, seg="s#0.0"), segs, set())

"""UI punch-in (ai/uifocus.py) on a synthetic product screen: rows of small text on the left, one big bar
chart on the right. The fake model points at the chart; the crop it is then shown must actually be the chart,
and only a crop that reads replaces the segment's tags."""

from __future__ import annotations

import subprocess

import cv2
import numpy as np
import pytest

from edit_engine import create, qc
from edit_engine.ai.footage import SegmentTags, TagBatch
from edit_engine.ai.gemini import GeminiClient
from edit_engine.ai.uifocus import FocusBatch, FocusPick, candidates, focus_ui, view_at, window
from edit_engine.scenes import Segment

CHART = [0.72, 0.2, 0.92, 0.8]


def _screen(path, w=1920, h=1080):
    img = np.full((h, w, 3), 235, np.uint8)
    for y in range(40, h - 40, 18):  # rows of tiny "text"
        for x in range(40, int(w * 0.62), 70):
            cv2.rectangle(img, (x, y), (x + 50, y + 5), (60, 60, 60), -1)
    x0, y0, x1, y1 = (int(CHART[0] * w), int(CHART[1] * h), int(CHART[2] * w), int(CHART[3] * h))
    for i in range(4):  # one big red bar chart
        bx = x0 + 20 + i * (x1 - x0 - 40) // 4
        cv2.rectangle(img, (bx, y1 - (i + 1) * (y1 - y0) // 5), (bx + (x1 - x0) // 6, y1), (30, 30, 220), -1)
    png = path.with_suffix(".png")
    cv2.imwrite(str(png), img)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(png), "-t", "3", "-r", "30",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)], check=True)


def _seg(src, sid, start, **tags) -> Segment:
    t = {"source": "gemini", "description": "software dashboard screen with tables and a chart",
         "shot_type": "graphic", "subjects": ["dashboard", "table", "chart", "sidebar"], "visual_impact": 0.25,
         **tags}
    return Segment(id=sid, source=str(src), start=start, end=start + 1.0, shot_index=0, brightness=0.8,
                   sharpness=200.0, src_width=1920, src_height=1080, flags=["text"], quality=0.55, tags=t)


def test_window_geometry():
    v = window(CHART, 1920, 1080)
    win, zoom = v["box"], v["zoom"]
    assert v["x0"] == v["x1"] and 1.3 < zoom <= 1.8 and abs(v["x0"] - 0.82) < 0.01 and abs(v["y"] - 0.5) < 0.01
    assert win[0] <= CHART[0] and win[2] >= CHART[2] and win[1] <= CHART[1] and win[3] >= CHART[3]
    assert abs((win[2] - win[0]) * 1920 / ((win[3] - win[1]) * 1080) - 9 / 16) < 0.01  # a 9:16 window
    # a wide map: a pan from its left edge to its right edge at one zoom, the map filling most of the height
    m = window([0.45, 0.3, 0.95, 0.85], 1920, 1080)
    assert m["x0"] < m["x1"] and m["box"][0] <= 0.45 and m["box"][2] >= 0.95 and m["box"][2] <= 1.0
    assert 0.55 * 1.12 * m["zoom"] >= 0.75
    assert abs(view_at(m, 0)[0] - m["box"][0]) < 1e-3 and abs(view_at(m, 1)[2] - m["box"][2]) < 1e-3
    assert window([0.05, 0.4, 0.95, 0.6], 1920, 1080) is None  # a strip too wide even to pan across
    assert window([0.5, 0.5, 0.52, 0.53], 1920, 1080) is None  # a speck
    assert window([0.4, 0.45, 0.45, 0.65], 1920, 1080) is None  # filling a phone would need a huge blow-up
    assert window([0.0, 0.0, 0.3, 1.0], 1920, 1080)["box"][0] >= 0.0  # the window never leaves the frame
    assert window(CHART, 1280, 720)["zoom"] < zoom  # a 720p source can't punch in as far


@pytest.mark.skipif(subprocess.run(["which", "ffmpeg"], capture_output=True).returncode, reason="ffmpeg")
def test_focus_ui_punches_in_on_the_chart_and_retags(tmp_path):
    src = tmp_path / "screen.mp4"
    _screen(src)
    good, dull, person = _seg(src, "g", 0.0), _seg(src, "d", 1.0), _seg(src, "p", 2.0)
    person.tags = {**person.tags, "description": "a man speaking on stage", "subjects": ["man"]}
    assert [s.id for s in candidates([good, dull, person])] == ["g", "d"]
    seen = {}

    def respond(model, prompt, images, schema):
        if schema is FocusBatch:
            return FocusBatch(picks=[FocusPick(segment_id=i.label.split()[1].rstrip(":"), box=CHART,
                                               element="bar chart") for i in images])
        assert schema is TagBatch
        out = []
        for im in images:
            sid = im.label.split()[1]
            crop = cv2.imdecode(np.frombuffer(im.data, np.uint8), cv2.IMREAD_COLOR)
            seen[sid] = crop
            out.append(SegmentTags(segment_id=sid, description="a big red bar chart", shot_type="graphic",
                                   subjects=["bar chart"], visual_impact=0.7 if sid == "g" else 0.3,
                                   subject_box=[0.1, 0.1, 0.9, 0.9], source="gemini"))
        return TagBatch(segments=out)

    def fake(model, prompt, images, schema, temperature):
        return respond(model, prompt, images, schema).model_dump_json(), (100, 20)

    c = GeminiClient(None, {"analysis": "m"}, tmp_path / "gem", transport=fake)
    assert focus_ui([good, dull, person], c) == ["g"]
    # the crop the model judged is the chart: red bars on light grey, none of the rows of tiny text
    crop = seen["g"][:, :270]  # first of the three tiles
    assert crop.shape[0] > crop.shape[1]  # portrait tiles
    red = (crop[..., 2] > 150) & (crop[..., 0] < 100)
    dark = crop.max(axis=2) < 100
    assert red.mean() > 0.15 and dark.mean() < 0.02
    f = good.tags["focus"]
    assert f["element"] == "bar chart" and 1.3 < f["zoom"] <= 1.8 and "dashboard" in f["full"]
    assert good.tags["description"].startswith("Punch-in on bar chart") and good.tags["subject_box"] is None
    assert "text" not in good.flags and good.quality == 1.0
    assert qc.read_class(qc.readability(good)) != "busy"
    assert "focus" not in dull.tags and dull.tags["visual_impact"] == 0.25 and "text" in dull.flags
    # framing: a slow push into the crop, no tracking, never fitted over blur
    samples, flags = create._framing(good, 0.0, 1.0, None, tmp_path)
    assert flags == set() and samples[0][1:3] == samples[1][1:3] == [f["x0"], f["y"]]
    assert samples[0][3] < samples[1][3] == f["zoom"]
    # cached: the next job (same library, freshly tagged) gets the same punch-in without a call
    assert c.usage.calls == 2
    assert focus_ui([_seg(src, "g", 0.0), _seg(src, "d", 1.0)], c) == ["g"] and c.usage.calls == 2

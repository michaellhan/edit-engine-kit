"""Judge calibration: known-answer degradations are what they claim, and the metrics read verdicts correctly."""

import subprocess
from pathlib import Path

import numpy as np

from edit_engine.ai.gemini import GeminiClient
from edit_engine.ai.judge import DIMENSIONS, PairVerdict
from edit_engine.ai.judgecal import (
    CUT_END_S,
    DEAD_S,
    KINDS,
    Pair,
    _decide,
    degrade,
    judge_pairs,
    known_pairs,
    metrics,
)
from edit_engine.apex import motion_curve
from edit_engine.media import probe_video


def _edit(path, dur=4.0):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=540x960:r=30:d={dur}",
                    "-f", "lavfi", "-i", f"sine=f=440:d={dur}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def test_degradations_are_what_they_claim(tmp_path):
    src = _edit(tmp_path / "edit.mp4")
    for kind in KINDS:
        out = degrade(src, kind, tmp_path / "m")
        info = probe_video(out)
        assert (info.width, info.height) == (540, 960) and info.has_audio, kind
        want = 4.0 - CUT_END_S if kind == "abrupt_end" else 4.0
        assert abs(info.duration - want) < 0.15, (kind, info.duration)
    frozen = degrade(src, "dead_spot", tmp_path / "m")
    _, still = motion_curve(str(frozen), 2.4 + 0.1, 2.4 + DEAD_S - 0.1)  # t0 = 60% of 4 s
    _, moving = motion_curve(str(src), 2.5, 3.8)
    assert float(np.max(still)) < 0.2 < float(np.mean(moving))
    late = degrade(src, "offbeat", tmp_path / "m")
    start = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "packet=pts_time",
                            "-of", "csv=p=0", "-read_intervals", "%+#1", str(late)], capture_output=True, text=True)
    assert float(start.stdout.split()[0]) > 0.2  # the music starts 7 frames late


def test_decide_and_metrics():
    assert _decide("A", "A") == "A" and _decide("A", "B") == "split" and _decide("A", "tie") == "tie"
    recs = [
        {"truth": "A", "kind": "washed", "order1": "A", "order2": "A", "decision": "A"},  # right both orders
        {"truth": "A", "kind": "offbeat", "order1": "A", "order2": "B", "decision": "split"},  # first shown both
        {"truth": "A", "kind": "offbeat", "order1": "B", "order2": "B", "decision": "B"},  # wrong both orders
        {"truth": None, "kind": "real", "order1": "B", "order2": "B", "decision": "B"},
    ]
    m = metrics(recs)
    assert m["decided_correct"] == 0.333 and m["decided_wrong"] == 0.333 and m["split"] == 0.25
    assert m["single_order_accuracy"] == 0.5 and m["unlabelled_consistent"] == 1.0
    assert m["by_kind"] == {"offbeat": 0.0, "washed": 1.0}
    # order1 shows the caller's A first, order2 the caller's B: A/B in order1 + B in order2 = picked first shown
    assert m["picked_first_shown"] == round(5 / 8, 3)  # order1: recs 1, 2; order2: recs 2, 3, 4


def _client(tmp_path, pick):
    def fake(model, prompt, images, schema, temperature):
        w = pick(images)
        v = PairVerdict(dimensions=[{"dimension": d, "winner": w, "why": "x"} for d in DIMENSIONS], winner=w,
                        margin="clear", reason="the winner holds the hook and lands its payoff")
        return v.model_dump_json(), (1, 1)
    return GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake)


def test_judge_pairs_maps_both_orders_back(tmp_path):
    src = _edit(tmp_path / "edit.mp4", dur=3.0)
    pairs = known_pairs([src], ["washed", "abrupt_end"], tmp_path / "m")
    assert all(isinstance(p, Pair) and p.truth == "A" for p in pairs)
    clean = open(pairs[0].a, "rb").read()
    seeing = _client(tmp_path / "1", lambda ims: "A" if ims[0].data == clean else "B")  # always finds the original
    m = metrics(judge_pairs("pair", seeing, pairs, "t", workers=2))
    assert m["decided_correct"] == 1.0 and m["picked_first_shown"] == 0.5
    biased = _client(tmp_path / "2", lambda ims: "A")  # always the first video shown
    m = metrics(judge_pairs("pair", biased, pairs, "t", workers=2))
    assert m["decided_correct"] == 0.0 and m["split"] == 1.0 and m["picked_first_shown"] == 1.0


def test_user_favourite_beats_every_other_candidate(tmp_path):
    import json

    from edit_engine.ai.judgecal import user_pairs
    from edit_engine.review import latest_favourite

    job = tmp_path / "jobs" / "j1"
    for name in ("1-cold-open", "2-clandestine", "3-burden"):
        (job / "candidates" / name).mkdir(parents=True)
        (job / "candidates" / name / "preview.mp4").write_bytes(b"x")
    # the review server appends records; the newest favourite counts, a note-only save doesn't clear it
    (job / "feedback.json").write_text(json.dumps([{"favourite": "3-burden", "note": ""},
                                                   {"favourite": "2-clandestine", "note": "best montage"},
                                                   {"favourite": None, "note": "captions too big"}]))
    assert latest_favourite(job) == "2-clandestine"
    pairs = user_pairs(tmp_path)
    assert {(Path(p.a).parent.name, Path(p.b).parent.name) for p in pairs} == {("2-clandestine", "1-cold-open"),
                                                                         ("2-clandestine", "3-burden")}
    assert all(p.truth == "A" and p.kind == "user" for p in pairs)
    assert latest_favourite(tmp_path / "nojob") is None

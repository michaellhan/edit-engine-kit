"""The pairwise judge decides only when both presentation orders agree (VLM judges have position bias)."""

import json

import pytest

from edit_engine.ai.gemini import GeminiClient
from edit_engine.ai.judge import DIMENSIONS, PairVerdict, compare_both_orders
from edit_engine.synth import make_portrait_video

NOTES = {"summary": "s", "first_second": "f", "beat_sync": "b", "dead_spots": [], "picture": "p", "audio": "a",
         "ending": "e", "problems": [], "scores": []}


def _client(tmp_path, pick):
    def fake(model, prompt, images, schema, temperature):
        w = pick(images)
        v = PairVerdict(dimensions=[{"dimension": d, "winner": w, "why": "x"} for d in DIMENSIONS], winner=w,
                        margin="clear", reason="the winner holds the hook and lands its payoff").model_dump()
        if schema.__name__ == "NotedVerdict":  # the calibrated default judge writes notes on each video first
            v |= {"notes_a": NOTES, "notes_b": NOTES}
        return json.dumps(v), (1, 1)
    return GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake)


@pytest.mark.parametrize("variant", ["noted", "pair"])
def test_both_orders(tmp_path, monkeypatch, variant):
    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))  # matched copies
    monkeypatch.setenv("EDIT_ENGINE_JUDGE", variant)
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    make_portrait_video(a, duration=1.0)
    make_portrait_video(b, duration=1.5)
    big = lambda ims: "A" if len(ims[0].data) > len(ims[1].data) else "B"  # noqa: E731 - content-based judge
    winner, verdicts = compare_both_orders(_client(tmp_path / "1", big), a, b, "t")
    want = "A" if a.stat().st_size > b.stat().st_size else "B"
    assert winner == want and len(verdicts) == 2
    winner, _ = compare_both_orders(_client(tmp_path / "2", lambda ims: "A"), a, b, "t")
    assert winner == "split"  # always picks the first video shown: no decision
    winner, _ = compare_both_orders(_client(tmp_path / "3", lambda ims: "tie"), a, b, "t")
    assert winner == "tie"


def test_malformed_verdict_is_retried_then_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    from edit_engine.ai.judge import compare_pair

    a = tmp_path / "a.mp4"
    make_portrait_video(a, duration=1.0)
    temps: list[float] = []

    def fake(model, prompt, images, schema, temperature):
        temps.append(temperature)
        dims = DIMENSIONS if temperature > 0.2 and good else DIMENSIONS[:2]
        v = PairVerdict(dimensions=[{"dimension": d, "winner": "A", "why": "x"} for d in dims], winner="A",
                        margin="clear", reason="A holds the hook and lands the payoff" if len(dims) > 2 else "test")
        return v.model_dump_json(), (1, 1)

    good = True
    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "g1", transport=fake)
    assert compare_pair(cl, a, a, "t").winner == "A" and temps == [0.1, 0.4]
    good = False
    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "g2", transport=fake)
    with pytest.raises(ValueError):
        compare_pair(cl, a, a, "t")


def test_judge_sees_every_video_at_one_resolution(tmp_path, monkeypatch):
    from edit_engine.ai.judge import JUDGE_H, JUDGE_W, matched
    from edit_engine.media import probe_video

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    big = tmp_path / "big.mp4"
    make_portrait_video(big, duration=1.0)  # 1080x1920, like a final or a reference
    m = matched(big)
    info = probe_video(m)
    assert (info.width, info.height) == (JUDGE_W, JUDGE_H) and info.has_audio == probe_video(big).has_audio
    assert matched(big) == m  # cached
    m.write_bytes(m.read_bytes()[: m.stat().st_size // 2])  # a truncated copy (two writers once raced on it)
    assert matched(big) == m and probe_video(m).width == JUDGE_W  # rebuilt, not sent broken (Gemini: 400)
    assert matched(m) == m  # already at the judge's resolution: sent as is


def test_calibrated_judge_is_the_default(monkeypatch):
    from edit_engine.ai.judge import JUDGE_VARIANT, judge_variant

    monkeypatch.delenv("EDIT_ENGINE_JUDGE", raising=False)
    assert judge_variant() == JUDGE_VARIANT == "noted"
    monkeypatch.setenv("EDIT_ENGINE_JUDGE", "pair")
    assert judge_variant() == "pair"
    monkeypatch.setenv("EDIT_ENGINE_JUDGE", "bogus")  # unknown names fall back, never crash a run
    assert judge_variant() == "noted"


def test_judge_sees_a_landscape_edit_landscape(tmp_path, monkeypatch):
    """A true 16:9 edit is fit into JUDGE_H x JUDGE_W, not padded into 9:16 (where the reviewer called it letterboxed)."""
    import subprocess

    from edit_engine.ai.judge import JUDGE_H, JUDGE_W, matched
    from edit_engine.media import probe_video

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))
    wide = tmp_path / "wide.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=10:duration=1",
                    "-pix_fmt", "yuv420p", str(wide)], check=True)
    m = matched(wide)
    assert (probe_video(m).width, probe_video(m).height) == (JUDGE_H, JUDGE_W)
    assert matched(wide) == m and matched(m) == m

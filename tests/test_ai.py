"""Gemini layer (client, footage tags, storyboard director) with a fake transport: no network, exact
control over what the "model" says, including wrong answers the deterministic code must reject.
Live API behaviour is covered separately by the opt-in `-m gemini` test at the end."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from edit_engine.ai.footage import SegmentTags, TagBatch, apply_tags, heuristic_tags, tag_segments
from edit_engine.ai.gemini import BudgetExceeded, GeminiClient, GeminiUnavailable, Image
from edit_engine.ai.storyboard import StoryboardResponse, heuristic_storyboard, make_storyboard
from edit_engine.planner import SlotPick, Storyboard, plan_edit
from edit_engine.styles import load_style


class Fake:
    """transport(model, prompt, images, schema, temperature) -> (json text, (prompt_tokens, output_tokens))."""

    def __init__(self, respond):
        self.respond = respond
        self.calls: list[tuple[str, str, list[Image], type]] = []

    def __call__(self, model, prompt, images, schema, temperature):
        self.calls.append((model, prompt, images, schema))
        out = self.respond(model, prompt, images, schema)
        if isinstance(out, Exception):
            raise out
        return (out if isinstance(out, str) else out.model_dump_json()), (100, 20)


def client(tmp_path, respond, **kw) -> tuple[GeminiClient, Fake]:
    fake = Fake(respond)
    models = {"analysis": "flash-x", "director": "pro-x", "critic": "pro-x"}
    return GeminiClient(None, models, tmp_path / "gem", transport=fake, **kw), fake


# ---- client ------------------------------------------------------------------------------------------


def test_cache_budget_and_roles(tmp_path):
    c, fake = client(tmp_path, lambda m, p, i, s: SegmentTags(segment_id="a"), max_calls=2)
    a1 = c.generate("analysis", "p1", SegmentTags)
    a2 = c.generate("analysis", "p1", SegmentTags)  # cached
    assert a1 == a2 and len(fake.calls) == 1 and c.usage.cache_hits == 1
    c.generate("director", "p2", SegmentTags)
    assert fake.calls[-1][0] == "pro-x" and fake.calls[0][0] == "flash-x"
    with pytest.raises(BudgetExceeded):
        c.generate("analysis", "p3", SegmentTags)
    assert c.usage.calls == 2 and c.usage.prompt_tokens == 200
    # Cache survives a new client (new job): no call needed.
    c2, fake2 = client(tmp_path, lambda m, p, i, s: SegmentTags(segment_id="zzz"), max_calls=0)
    assert c2.generate("analysis", "p1", SegmentTags).segment_id == "a" and not fake2.calls


def test_image_bytes_and_labels_are_part_of_the_cache_key(tmp_path):
    c, fake = client(tmp_path, lambda m, p, i, s: SegmentTags(segment_id="a"))
    c.generate("analysis", "p", SegmentTags, images=[Image(b"1", label="x")])
    c.generate("analysis", "p", SegmentTags, images=[Image(b"2", label="x")])
    c.generate("analysis", "p", SegmentTags, images=[Image(b"2", label="y")])
    assert len(fake.calls) == 3


class Quota(Exception):
    code = 429


def test_retries_transient_errors_then_gives_up(tmp_path, monkeypatch):
    monkeypatch.setattr("edit_engine.ai.gemini.time.sleep", lambda s: None)
    seq = [Quota("slow down"), SegmentTags(segment_id="ok")]
    c, fake = client(tmp_path, lambda *a: seq.pop(0))
    assert c.generate("analysis", "p", SegmentTags).segment_id == "ok" and len(fake.calls) == 2
    c2, fake2 = client(tmp_path / "b", lambda *a: Quota("still"), retries=2)
    with pytest.raises(GeminiUnavailable):
        c2.generate("analysis", "q", SegmentTags)
    assert len(fake2.calls) == 3 and c2.usage.failures == 1
    # Schema violations are not retried and not cached.
    c3, fake3 = client(tmp_path / "c", lambda *a: '{"nope": 1}')
    with pytest.raises(GeminiUnavailable):
        c3.generate("analysis", "r", SegmentTags)
    assert len(fake3.calls) == 1 and not list((tmp_path / "c" / "gem").glob("*.json"))


class ReadTimeout(Exception):
    pass


def test_director_timeout_goes_straight_to_the_fast_model(tmp_path, monkeypatch):
    monkeypatch.setattr("edit_engine.ai.gemini.time.sleep", lambda s: None)
    c, fake = client(tmp_path, lambda m, *a: ReadTimeout("read timed out") if m == "pro-x"
                     else SegmentTags(segment_id="ok"))
    assert c.generate("director", "p", SegmentTags).segment_id == "ok"
    assert [x[0] for x in fake.calls] == ["pro-x", "flash-x"]  # no second 6-minute wait on the slow model


def test_no_key_means_unavailable(tmp_path):
    c = GeminiClient(None, {"analysis": "m"}, tmp_path)
    assert not c.available
    with pytest.raises(GeminiUnavailable):
        c.generate("analysis", "p", SegmentTags)


# ---- footage tags --------------------------------------------------------------------------------------


def _ids(images: list[Image]) -> list[str]:
    return [re.match(r"segment (\S+) ", im.label).group(1) for im in images]


def test_tags_from_gemini_with_heuristic_fallback(tmp_path, segments):
    segs = [s.__class__(**s.to_dict()) for s in segments]

    def respond(model, prompt, images, schema):
        assert schema is TagBatch and images and all(im.data[:2] == b"\xff\xd8" for im in images)  # JPEG strips
        return TagBatch(segments=[
            SegmentTags(segment_id=i, description="x", visual_impact=1.7, suitable_for=["Hook", "bogus"],
                        subject_box=[0.4, 0.1, 0.6, 0.9] if k == 0 else [0.0, 0.0, 1.0, 1.0], shot_type="weird")
            for k, i in enumerate(_ids(images))] + [SegmentTags(segment_id="not-a-segment")])

    c, fake = client(tmp_path, respond)
    tags = tag_segments(segs, c, limit=5)
    gem = {k: t for k, t in tags.items() if t.source == "gemini"}
    assert len(gem) == 5 and len(tags) == len(segs) and "not-a-segment" not in tags
    t = next(iter(gem.values()))
    assert t.visual_impact == 1.0 and t.suitable_for == ["hook"] and t.shot_type == "medium"  # cleaned
    apply_tags(segs, tags)
    first_ids = {_ids(call[2])[0] for call in fake.calls}
    for s in segs:
        if s.id in first_ids:
            assert (s.subject_x, s.subject_y) == (0.5, 0.5)
        elif s.id in gem and s.src_width > s.src_height:
            assert "wide_subject" in s.flags  # full-frame subject cannot fit a 9:16 crop of 16:9 footage


def test_described_title_card_is_flagged_as_text(segments):
    seg = segments[0].__class__(**{**segments[0].to_dict(), "flags": [], "quality": 1.0})
    card = SegmentTags(segment_id=seg.id, description="Graphic title card displaying red distressed text",
                       source="gemini")
    apply_tags([seg], {seg.id: card})
    assert "text" in seg.flags and seg.quality < 1.0
    plain = segments[0].__class__(**{**segments[0].to_dict(), "flags": [], "quality": 1.0})
    apply_tags([plain], {plain.id: SegmentTags(segment_id=plain.id, description="A dancer spins", source="gemini")})
    assert "text" not in plain.flags


def test_burned_in_text_gemini_saw_is_flagged(segments):
    """The line detector missed a news lower third over a busy frame; Gemini listed it as an issue."""
    def fresh():
        return segments[0].__class__(**{**segments[0].to_dict(), "flags": [], "quality": 1.0})
    for issues, flagged in ((["captions", "logo"], True), (["lower third"], True), (["Burned-in subtitles"], True),
                            (["logo"], False), (["blur", "texture noise"], False)):
        seg = fresh()
        apply_tags([seg], {seg.id: SegmentTags(segment_id=seg.id, description="Karp steps out of a car",
                                               issues=issues, source="gemini")})
        assert ("text" in seg.flags) == flagged, issues
        assert ("caption" in seg.flags) == flagged, issues  # burned-in captions: kept out of montages
        assert seg.quality == (0.55 if flagged else 1.0) or "watermark" in seg.flags
    card = fresh()  # a title card is text but not a caption over footage
    apply_tags([card], {card.id: SegmentTags(segment_id=card.id, description="An end card with the logo",
                                             issues=[], source="gemini")})
    assert "text" in card.flags and "caption" not in card.flags
    still = fresh()
    still.source = str(Path(still.source).with_name("still_tweet_1.mp4"))  # curated screenshot: text is the point
    apply_tags([still], {still.id: SegmentTags(segment_id=still.id, issues=["captions"], source="gemini")})
    assert "text" not in still.flags


def test_budget_exhaustion_keeps_heuristic_tags(tmp_path, segments):
    c, fake = client(tmp_path, lambda m, p, i, s: TagBatch(segments=[]), max_calls=0)
    tags = tag_segments(segments, c)
    assert not fake.calls and all(t.source == "heuristic" for t in tags.values())
    assert tags == heuristic_tags(segments)


# ---- storyboard ----------------------------------------------------------------------------------------


def test_slots_are_the_planners_timeline(struct_setup):
    a, w, st, segs, slots = struct_setup
    p = plan_edit(a, w, segs, st)
    assert [(s.start, s.end) for s in slots] == [(c.from_frame, c.from_frame + c.duration_frames) for c in p.clips]
    assert any(s.drop_start for s in slots)


def test_heuristic_storyboard_hook_and_hero(struct_setup):
    a, w, st, segs, slots = struct_setup
    sb = heuristic_storyboard(slots, segs, st)
    assert sb.picks[0].role == "hook" and sb.picks[0].segment_id
    heroes = [p for s, p in zip(slots, sb.picks, strict=True) if s.drop_start]
    assert heroes and all(p.role == "hero" and p.punch and p.segment_id for p in heroes)
    p = plan_edit(a, w, segs, st, storyboard=sb)
    assert p.clips[0].role == "hook" and p.clips[0].source.segment_id == sb.picks[0].segment_id
    assert heuristic_storyboard(slots, segs, st) == sb  # deterministic


def test_director_mistakes_are_rejected_by_the_planner(tmp_path, struct_setup):
    a, w, st, segs, slots = struct_setup
    longest = max(segs, key=lambda s: s.duration)
    shortest = min(segs, key=lambda s: s.duration)
    long_slot = max(slots, key=lambda s: s.frames)
    high = next(s for s in slots if s.energy == "high" and s.index not in (0, 1, long_slot.index))
    choices = [{"slot": s.index, "segment_id": longest.id, "role": "filler", "effect": "none"} for s in slots]
    choices[0] = {"slot": 0, "segment_id": "ghost#9", "role": "hook", "effect": "slowmo"}  # unknown id
    choices[1] = {"slot": 1, "segment_id": longest.id, "role": "hero", "effect": "punch"}
    choices[high.index] = {"slot": high.index, "segment_id": longest.id, "role": "drop", "effect": "slowmo"}
    if shortest.duration < long_slot.frames / 30:
        choices[long_slot.index] = {"slot": long_slot.index, "segment_id": shortest.id, "role": "x", "effect": "none"}
    resp = StoryboardResponse(concept="test", title="One Two Three Four Five", slots=choices)
    c, fake = client(tmp_path, lambda m, p, i, s: resp)
    sb = make_storyboard(c, slots, segs, st, a, w, "lion dance")
    assert sb.director == "gemini" and sb.title == "One Two Three" and any("unknown" in n for n in sb.notes)
    prompt = fake.calls[0][1]
    assert "slot 0:" in prompt and longest.id in prompt and "Never output timestamps" in prompt
    p = plan_edit(a, w, segs, st, storyboard=sb)
    ids = [c.source.segment_id for c in p.clips]
    assert all(x != y for x, y in zip(ids, ids[1:], strict=False))  # repeats broken up
    assert p.clips[0].source.segment_id != "ghost#9"
    assert p.clips[1].source.segment_id == longest.id and p.clips[1].role == "hero"
    assert p.clips[high.index].speed == 1.0  # no slow motion in a high-energy slot
    for clip in p.clips:  # nothing too short, whatever the speed: a short pick may only grow within its shot
        seg = next(s for s in segs if s.id == clip.source.segment_id)
        shot = [s for s in segs if s.source == seg.source and s.shot_index == seg.shot_index]
        lo, hi = min(s.start for s in shot), max(s.end for s in shot)
        tol = 0.5 / 30  # clips are whole frames; a segment end is not
        assert lo - tol <= clip.source.start and clip.source.start + clip.source.duration <= hi + tol
    assert sum(c.from_frame for c in p.clips) == sum(c.from_frame for c in plan_edit(a, w, segs, st).clips)


def test_at_most_a_few_pieces_of_one_shot(struct_setup):
    """A director that fills every slot with pieces of one long shot (real case: 7 of 23 slots from one
    tracking shot) keeps only per_shot_max of them; the planner fills the rest."""
    import math
    from collections import Counter

    from edit_engine.planner import SlotPick, Storyboard, plan_edit

    a, w, st, segs, slots = struct_setup
    shots = Counter((s.source, s.shot_index) for s in segs)
    (src, shot), _ = shots.most_common(1)[0]
    pieces = [s for s in segs if s.source == src and s.shot_index == shot]
    picks = [SlotPick(segment_id=pieces[k % len(pieces)].id, role="filler") for k in range(len(slots))]
    p = plan_edit(a, w, segs, st, storyboard=Storyboard(concept="c", picks=picks, director="gemini"))
    limit = max(2, math.ceil(1.5 * len(slots) / len(shots)))
    by_id = {s.id: s for s in segs}
    from_shot = [c for c in p.clips if (by_id[c.source.segment_id].source, by_id[c.source.segment_id].shot_index)
                 == (src, shot)]
    assert any("pieces of one shot" in n for n in p.meta.notes)
    assert len(from_shot) <= limit + sum(1 for n in p.meta.notes if "pieces of one shot" in n)


def test_slowmo_only_where_style_allows(struct_setup):
    a, w, st, segs, slots = struct_setup
    calm = next(s for s in slots if s.energy != "high")
    seg = max(segs, key=lambda s: s.duration)
    picks = [SlotPick() for _ in slots]
    picks[calm.index] = SlotPick(segment_id=seg.id, role="hero", speed=0.5)
    p = plan_edit(a, w, segs, st, storyboard=Storyboard(picks=picks))
    clip = p.clips[calm.index]
    assert clip.speed == st.motion.slowmo == 0.5
    assert clip.source.duration == pytest.approx(clip.duration_frames / 30 * 0.5, abs=1e-3)
    no_slow = load_style("cultural_mashup")
    p2 = plan_edit(a, w, segs, no_slow, storyboard=Storyboard(picks=picks))
    assert all(c.speed == 1.0 for c in p2.clips)


def test_gemini_failure_falls_back_to_heuristic(tmp_path, struct_setup):
    a, w, st, segs, slots = struct_setup
    c, _ = client(tmp_path, lambda *x: RuntimeError("boom"), retries=0)
    sb = make_storyboard(c, slots, segs, st, a, w, None)
    assert sb.director == "heuristic" and sb.picks[0].role == "hook" and any("failed" in n for n in sb.notes)


def test_pipeline_records_usage_and_storyboard(tmp_path, kit, monkeypatch):
    from edit_engine import pipeline

    monkeypatch.setenv("EDIT_ENGINE_WORK_DIR", str(tmp_path / "work"))

    def respond(model, prompt, images, schema):
        if schema is TagBatch:
            return TagBatch(segments=[SegmentTags(segment_id=i, visual_impact=0.9) for i in _ids(images)])
        if schema is StoryboardResponse:
            ids = re.findall(r"^(\S+#\S+) \|", prompt, flags=re.M)
            n = len(re.findall(r"^slot \d+:", prompt, flags=re.M))
            return StoryboardResponse(concept="mock concept", title="Mock",
                                      slots=[{"slot": k, "segment_id": ids[k % len(ids)], "role": "filler"} for k in range(n)])
        return schema.model_validate({"style": "corporate_dystopia", "title": "T", "mood": "", "rationale": "mock"})

    fake = Fake(respond)
    monkeypatch.setattr(pipeline, "make_client", lambda: GeminiClient(
        None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake))
    res = pipeline.make_edit([Path(kit["footage_dir"])], Path(kit["audio"]), topic="Palantir", plan_only=True)
    info = json.loads((res.job_dir / "analysis.json").read_text())
    assert info["gemini"]["calls"] == len(fake.calls) >= 3 and info["storyboard"]["concept"] == "mock concept"
    assert res.plan.meta.director == "gemini+gemini" and "concept: mock concept" in res.plan.meta.notes
    assert res.plan.texts[0].text == "Mock"
    assert any(s.get("tags", {}).get("source") == "gemini" for s in info["segments"])


# ---- live (opt-in) ---------------------------------------------------------------------------------------


@pytest.mark.gemini
def test_live_gemini_tags_and_storyboard(tmp_path, struct_setup):
    from edit_engine.ai.gemini import make_client

    if not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
        pytest.skip("GEMINI_API_KEY not set")
    a, w, st, segs, slots = struct_setup
    c = make_client(max_calls=4)
    few = sorted(segs, key=lambda s: -s.duration)[:4]
    tags = tag_segments(few, c, limit=4)
    assert sum(t.source == "gemini" for t in tags.values()) >= 3, c.usage.to_dict()
    apply_tags(few, tags)
    sb = make_storyboard(c, slots, segs, st, a, w, "synthetic test footage")
    assert sb.director == "gemini", sb.notes
    assert sum(p.segment_id is not None for p in sb.picks) >= len(slots) // 2
    assert c.usage.calls <= 4


def test_gemini_logo_adds_watermark_and_inventory_hides_unsteerable_logos(segments):
    from edit_engine.ai.design import MIN_READABLE, pick_inventory
    from edit_engine.qc import stray_logo

    def seg(i, issues, desc="Asta swings a black sword", boxes=()):
        s = segments[0].__class__(**{**segments[0].to_dict(), "id": f"s#{i}", "start": float(i), "shot_index": i, "flags": [],
                                     "quality": 1.0, "overlay_boxes": [list(b) for b in boxes]})
        apply_tags([s], {s.id: SegmentTags(segment_id=s.id, description=desc, issues=issues, source="gemini")})
        return s

    corner = seg(0, ["logo"])
    assert "watermark" in corner.flags and corner.quality < 1.0 and stray_logo(corner)
    assert not stray_logo(seg(1, ["logo"], desc="The glowing Palantir wordmark on black"))  # the logo is the shot
    clean = [seg(i, []) for i in range(2, 2 + MIN_READABLE)]
    shown = {s.id for s in pick_inventory([corner, *clean], max_segments=500)}
    assert corner.id not in shown and len(shown) == MIN_READABLE
    assert corner.id in {s.id for s in pick_inventory([corner, *clean[:5]], max_segments=500)}  # thin library keeps it


def test_label_plates_found_and_kept_out_of_the_director_inventory(segments, tmp_path):
    """NVIDIA promo labels ("Blackwell Die Wafer | TSMC": a white plate with dark text, lower centre) are what the
    text-line detector missed; the plate test finds them in the 9:16 tile, never a plain bright rectangle."""
    import cv2
    import numpy as np

    from edit_engine.ai import board
    from edit_engine.ai.design import MIN_READABLE, pick_inventory
    from edit_engine.qc import burned_caption

    rng = np.random.default_rng(3)
    base = (rng.integers(40, 200, (320, 180, 3))).astype(np.uint8)
    base = cv2.GaussianBlur(base, (7, 7), 0)
    label = base.copy()
    cv2.rectangle(label, (25, 250), (155, 266), (255, 255, 255), -1)
    cv2.putText(label, "Blackwell | TSMC", (29, 262), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (20, 20, 20), 1, cv2.LINE_AA)
    blank = base.copy()
    cv2.rectangle(blank, (25, 250), (155, 266), (255, 255, 255), -1)  # a window / sheet of paper: no strokes
    chyron = base.copy()
    cv2.rectangle(chyron, (12, 270), (168, 290), (10, 10, 10), -1)
    cv2.putText(chyron, "BREAKING NEWS", (16, 285), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (240, 240, 240), 1, cv2.LINE_AA)
    assert board.plate_boxes(label) and board.plate_boxes(chyron)
    assert not board.plate_boxes(base) and not board.plate_boxes(blank)
    robot = base.copy()  # an off-white robot shell touching the plate ("NEURA Robotics"), the plate cut by the crop
    cv2.rectangle(robot, (70, 120), (179, 249), (238, 238, 238), -1)
    cv2.rectangle(robot, (60, 250), (179, 266), (255, 255, 255), -1)
    cv2.putText(robot, "NEURA Robotics", (64, 262), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (20, 20, 20), 1, cv2.LINE_AA)
    assert board.plate_boxes(robot)
    subs = base.copy()  # a subtitle line just under the plate ("TSMC" over the promo's own Chinese subtitles)
    cv2.rectangle(subs, (40, 240), (140, 252), (255, 255, 255), -1)
    cv2.putText(subs, "TSMC", (75, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.3, (20, 20, 20), 1, cv2.LINE_AA)
    cv2.putText(subs, "SUBTITLE LINE HERE", (8, 268), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    assert board.plate_boxes(subs)
    (y0,) = {round(b[1], 2) for b in board.plate_boxes(label)}
    assert 0.75 < y0 < 0.8
    bold = base.copy()  # "CoWoS Process | SPIL": bold letters, and a row of bright machine joining its box below
    cv2.rectangle(bold, (20, 250), (150, 266), (255, 255, 255), -1)
    cv2.putText(bold, "CoWoS | SPIL", (24, 263), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (15, 15, 15), 2, cv2.LINE_AA)
    cv2.rectangle(bold, (20, 267), (60, 268), (255, 255, 255), -1)
    cv2.rectangle(bold, (90, 248), (110, 249), (255, 255, 255), -1)
    assert board.plate_boxes(bold)

    def seg(i):
        return segments[0].__class__(**{**segments[0].to_dict(), "id": f"p#{i}", "start": float(i), "shot_index": i,
                                        "flags": [], "quality": 1.0,
                                        "tags": {"description": "a wafer", "source": "gemini"}})

    tiles = {"p#0": label, "p#1": base}
    s0, s1 = seg(0), seg(1)
    orig = board.tile
    board.tile = lambda s, cache, box=None, at=0.5: tiles[s.id]
    try:
        assert board.mark_plates([s0, s1], tmp_path) == ["p#0"]
        assert burned_caption(s0) and "text" in s0.flags and s0.quality == 0.55 and not burned_caption(s1)
        assert "plate" in s0.flags and burned_caption(s0, banner=True)  # measured above any cropped band
        s2 = seg(2)
        tiles["p#2"] = label  # a scorebug inside a broadcast's cropped band doesn't count
        assert board.mark_plates([s2], tmp_path, banners={s2.source: 0.7}) == []
    finally:
        board.tile = orig
    clean = [seg(i) for i in range(3, 3 + MIN_READABLE)]
    shown = {s.id for s in pick_inventory([s0, *clean], max_segments=500)}
    assert s0.id not in shown and len(shown) == MIN_READABLE

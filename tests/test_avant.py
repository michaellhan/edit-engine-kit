"""Avant techniques: pixel processors on tiny synthetic frames (exact, no encoding), a treatment round trip,
time-remap patterns, and every concept recipe compiled onto the sample plan."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from edit_engine.avant import treatments as T
from edit_engine.avant.compile import Ctx, apply_concept, concept_names, load_concept, remap_pattern
from edit_engine.avant.treatments import Treatment, Writer, frame_count, run_treatment
from edit_engine.edl import EditPlan

FIXTURE = Path(__file__).parent / "fixtures" / "edit_plan.sample.json"
W, H = 48, 80


def square_frames(n: int, *, moving: bool = True, bg: int = 20, fg: int = 230, size: int = 12) -> list[np.ndarray]:
    out = []
    for i in range(n):
        f = np.full((H, W, 3), bg, np.uint8)
        x = 4 + (3 * i if moving else 0)
        f[30:30 + size, x:x + size] = fg
        out.append(f)
    return out


def run(proc, frames, t: Treatment, public: Path = Path(".")) -> list[np.ndarray]:
    return list(proc(iter(frames), W, H, len(frames), t, public))


# --- processors ----------------------------------------------------------------------------------------------

def test_ghost_static_is_void_and_motion_glows():
    t = Treatment(kind="ghost", src="", out="", params={"ambient": 0.0})
    still = run(T.ghost, square_frames(8, moving=False), t)
    assert len(still) == 8 and max(int(f.max()) for f in still) <= 2
    moving = run(T.ghost, square_frames(8), t)
    assert int(moving[-1].max()) > 150  # the moving edge is lit
    assert int(moving[-1][:10].max()) <= 2  # the empty top stays black


def test_ghost_env_mixes_back_to_the_real_frame():
    frames = square_frames(6)
    out = run(T.ghost, frames, Treatment(kind="ghost", src="", out="", env=[1.0] * 6))
    assert all(np.array_equal(a, b) for a, b in zip(out, frames, strict=True))


def test_trails_stamps_persist_after_their_mark():
    frames = square_frames(10)
    t = Treatment(kind="trails", src="", out="", params={"mode": "lighten", "decay": 1.0}, marks=[0])
    out = run(T.trails, frames, t)
    assert len(out) == 10
    assert np.array_equal(out[0], frames[0])  # the stamp only shows after its frame
    # frame 0's square (x 4..16) is still visible at frame 9, where the live square is at x 31..43
    assert out[9][35, 6].min() > 200 and frames[9][35, 6].max() < 30


def test_slitscan_zero_env_is_identity_and_full_env_delays_bottom_rows():
    frames = [np.full((H, W, 3), 10 * i, np.uint8) for i in range(12)]
    same = run(T.slitscan, frames, Treatment(kind="slitscan", src="", out="", env=[0.0] * 12))
    assert all(np.array_equal(a, b) for a, b in zip(same, frames, strict=True))
    out = run(T.slitscan, frames, Treatment(kind="slitscan", src="", out="", params={"maxDelay": 8}, env=[1.0] * 12))
    last = out[-1]
    assert last[0, 0, 0] == 110  # top row: now
    assert last[-1, 0, 0] == 30  # bottom row: 8 frames ago


def test_dither_low_development_prints_in_two_inks():
    frames = [np.tile(np.linspace(0, 255, W, dtype=np.uint8)[None, :, None], (H, 1, 3))] * 3
    t = Treatment(kind="dither", src="", out="", params={"ink": "#000000", "paper": "#ffffff", "cell": 2,
                                                          "levelsMin": 2}, env=[0.0, 0.0, 1.0])
    out = run(T.dither, frames, t)
    assert set(np.unique(out[0])) <= {0, 255}
    assert np.array_equal(out[2], frames[2])  # fully developed = the photograph


def test_pixelsort_sorts_bright_spans_upward():
    rng = np.random.default_rng(0)
    f = np.zeros((H, W, 3), np.uint8)
    f[10:60] = rng.integers(180, 255, (50, W, 1), dtype=np.uint8)
    out = run(T.pixelsort, [f], Treatment(kind="pixelsort", src="", out="", params={"lo": 0.5, "hi": 0.5}, env=[1.0]))[0]
    col = out[10:60, 5, 0].astype(int)
    assert np.all(np.diff(col) <= 0)  # brightest first (at the top)
    assert np.array_equal(out[:10], f[:10]) and np.array_equal(out[60:], f[60:])


def test_glyphs_rebuild_the_frame_from_the_text():
    frames = [np.full((H, W, 3), 200, np.uint8)] * 3
    t = Treatment(kind="glyphs", src="", out="", params={"cellW": 8, "cellH": 10}, text="AB/", marks=[1, 2])
    out = run(T.glyphs, frames, t)
    assert len(out) == 3 and out[0].shape == (H, W, 3)
    assert 0 < out[0].mean() < 200  # ink only where strokes are
    assert not np.array_equal(out[0], out[1])  # the stream scrolled on the mark


def test_datamosh_carries_the_previous_shot(tmp_path):
    prev = [np.full((H, W, 3), 200, np.uint8)] * 4
    w = Writer(tmp_path / "prev.mp4", W, H, 30)
    for f in prev:
        w.write(f)
    w.close()
    cur = square_frames(10, bg=40)
    t = Treatment(kind="datamosh", src="", out="", params={"fromSrc": "prev.mp4", "fromFrame": 3, "start": 2,
                                                            "frames": 6})
    out = run(T.datamosh, cur, t, public=tmp_path)
    assert np.array_equal(out[0], cur[0]) and np.array_equal(out[1], cur[1])
    assert abs(float(out[2].mean()) - 200) < 4  # the moshed shot opens on the previous shot's last frame
    assert np.array_equal(out[9], cur[9])  # and is back to itself after `frames`


# --- round trip ---------------------------------------------------------------------------------------------

def test_run_treatment_keeps_frame_count_and_caches(tmp_path):
    w = Writer(tmp_path / "clips" / "a.mp4", W, H, 30)
    for f in square_frames(15):
        w.write(f)
    w.close()
    t = Treatment(kind="ghost", src="clips/a.mp4", out="clips/a.0ghost.mp4")
    out = run_treatment(t, tmp_path, 30)
    assert frame_count(out) == 15
    mtime = out.stat().st_mtime_ns
    assert run_treatment(t, tmp_path, 30).stat().st_mtime_ns == mtime  # cached by key


# --- compile ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("pattern", ["stutter", "rewind", "scratch", "freeze", "reverse", "strobe", "play"])
def test_remap_patterns_stay_inside_the_clip(pattern):
    out = remap_pattern(pattern, 28, 3.5)
    assert len(out) == 28 and min(out) >= 0 and max(out) < 28


def test_remap_pattern_shapes():
    assert remap_pattern("reverse", 5, 2) == [4, 3, 2, 1, 0]
    st = remap_pattern("stutter", 20, 3)
    assert st[:9] == [0, 1, 2] * 3 and st[9:12] == [3, 4, 5]
    fr = remap_pattern("freeze", 28, 3.5)
    assert fr[-14:] == [14] * 14  # the last beat holds


def sample_plan() -> EditPlan:
    return EditPlan.model_validate_json(FIXTURE.read_text())


def feats(n: int) -> dict[str, np.ndarray]:
    t = np.arange(n)
    pulse = (np.exp(-(t % 14) / 4.0)).astype(np.float32)
    return {"energy": np.clip(t / n + 0.2, 0, 1).astype(np.float32), "bass": pulse, "onset": pulse}


def test_ctx_grid_and_drop():
    plan = sample_plan()
    ctx = Ctx(plan=plan, seed=0, feats=feats(plan.duration_frames))
    assert ctx.drop == 56  # first clip in the drop section
    assert ctx.drop in ctx.bars
    assert ctx.grid(1)[:4] == [0, 14, 28, 42]
    assert ctx.bar_offset(2) == 168 or abs(ctx.bar_offset(2) - (56 + 2 * ctx.bar_len)) <= 1


@pytest.mark.parametrize("name", concept_names())
def test_every_concept_compiles_deterministically(name):
    recipe = load_concept(name)
    assert recipe["name"] == name and recipe["rules"]
    a, b = sample_plan(), sample_plan()
    ca = apply_concept(a, recipe, feats(a.duration_frames), seed=3)
    cb = apply_concept(b, recipe, feats(b.duration_frames), seed=3)
    assert a.model_dump_json() == b.model_dump_json()
    assert [t.model_dump() for t in ca.treatments] == [t.model_dump() for t in cb.treatments]
    assert a.fx or ca.treatments, f"{name} produced nothing"
    n = a.duration_frames
    for e in a.fx:
        assert 0 <= e.from_frame < n and e.from_frame + e.duration_frames <= n
        for layer in e.layers:
            assert len(layer.frames) == e.duration_frames or e.kind == "subliminal" or len(layer.frames) >= 1
        for s in e.steps:
            assert e.from_frame <= s.frame < e.from_frame + e.duration_frames
    srcs = {c.src for c in a.clips}
    outs = {t.out for t in ca.treatments}
    assert srcs <= outs | {c.src for c in sample_plan().clips}  # every clip points at a proxy or a treatment
    json.loads(json.dumps(a.to_props()))  # props serialise


def test_panels_steps_land_on_bars_and_sync_before_the_cut():
    plan = sample_plan()
    recipe = {"name": "t", "rules": [{"technique": "panels", "where": {"bars_before_drop": 1},
                                      "params": {"ladder": "2,3"}}]}
    plan.clips[0].section = "intro"
    ctx = apply_concept(plan, recipe, feats(plan.duration_frames))
    ev = next(e for e in plan.fx if e.kind == "panels")
    assert ev.steps[0].frame in ctx.bars
    assert ev.steps[-1].frame == ctx.drop - round(ctx.period)  # every cell syncs one beat before the drop
    held = {c.layer.frames[0] for c in ev.steps[-1].cells}
    assert len(held) == 1


def test_blueprint_draws_edges_on_blue():
    f = np.zeros((H, W, 3), np.uint8)
    f[20:60, 10:38] = 255
    t = Treatment(kind="blueprint", src="", out="", params={"grid": 0, "tone": 0.0, "glow": 0.0})
    out = run(T.blueprint, [f], t)[0]
    paper = T.hex_bgr("#0d3a8a")
    assert np.abs(out[5, 5].astype(float) - paper).max() <= 1  # flat area = paper
    assert out[20:60, 9:12].max() > 200  # the square's edge is drawn in ink


def test_palimpsest_fills_the_dark_figure_and_keeps_the_ground(tmp_path):
    w = Writer(tmp_path / "fill.mp4", W, H, 30)
    for _ in range(4):
        w.write(np.full((H, W, 3), (0, 0, 220), np.uint8))  # red fill
    w.close()
    f = np.full((H, W, 3), 235, np.uint8)
    f[20:60, 12:36] = 15  # dark figure on a light ground
    t = Treatment(kind="palimpsest", src="", out="", params={"fills": "fill.mp4", "floor": 1.0})
    out = run(T.palimpsest, [f, f], t, public=tmp_path)[1]
    assert out[40, 24, 2] > 180 and out[40, 24, 0] < 60  # inside the figure: the red fill
    assert out[5, 5].min() > 225  # the ground stays paper


def test_palindrome_mirrors_the_first_half():
    plan = sample_plan()
    ctx = apply_concept(plan, load_concept("palindrome"), feats(plan.duration_frames))
    evs = [e for e in plan.fx if e.kind == "remap"]
    mid = evs[0].from_frame
    assert mid in ctx.bars
    # the frame right after the mirror point repeats the frame right before it, from the same clip
    before = ctx.clip_at(mid - 1)
    assert evs[0].layers[0].src == before.src and evs[0].layers[0].frames[0] == ctx.pframe(before, mid - 1)
    covered = sum(e.duration_frames for e in evs)
    assert covered == min(mid - ctx.drop, plan.duration_frames - mid)


def test_silence_mutes_the_drop_bar_and_freezes_the_picture(tmp_path):
    import soundfile as sf

    from edit_engine.avant.run import mute_audio

    plan = sample_plan()
    ctx = apply_concept(plan, load_concept("silence_drop"), feats(plan.duration_frames))
    (a, b), = ctx.mutes
    assert a == ctx.drop and abs((b - a) - ctx.bar_len) <= 1
    ev = next(e for e in plan.fx if e.kind == "remap")
    assert ev.from_frame == a and set(ev.layers[0].frames) == {ev.layers[0].frames[0]}
    assert any(i.frame == b and i.kind == "flash" for i in plan.impacts)
    assert not any(a <= i.frame < b for i in plan.impacts)
    wav = tmp_path / "audio.wav"
    sr = 8000
    sf.write(str(wav), np.full((sr * 20, 2), 0.5, np.float32), sr)
    other = tmp_path / "base.wav"
    other.hardlink_to(wav)
    mute_audio(wav, ctx.mutes, plan.fps)
    y, _ = sf.read(str(wav))
    mid = int((a + b) / 2 / plan.fps * sr)
    assert np.abs(y[mid]).max() == 0 and np.abs(y[int(b / plan.fps * sr) + 100]).max() > 0.4
    assert np.abs(sf.read(str(other))[0][mid]).max() > 0.4  # the base job's linked file is untouched


def test_timeline_carries_every_cut_and_fails_on_the_last_bar():
    plan = sample_plan()
    n_clips = len(plan.clips)
    ctx = apply_concept(plan, load_concept("editor_watching"), feats(plan.duration_frames))
    tl = next(e for e in plan.fx if e.kind == "timeline")
    v1 = [b for b in tl.boxes if b.y == 0]
    assert [b.from_frame for b in v1] == [c.from_frame for c in plan.clips] and len(tl.layers) == n_clips
    assert len(str(tl.params["wave"])) == plan.duration_frames
    err = int(tl.params["errorFrame"])
    assert err in ctx.bars and any(e.kind == "remap" and e.from_frame == err for e in plan.fx)


def test_catalogue_holds_each_object_until_the_next_pick():
    plan = sample_plan()
    apply_concept(plan, load_concept("luxury_catalogue"), feats(plan.duration_frames))
    evs = [e for e in plan.fx if e.kind == "panels"]
    assert evs and all(len(s.cells) == 1 for e in evs for s in e.steps)
    assert all(e.params["gutterColor"] for e in evs)
    names = [t.text for t in plan.texts if t.position == "lower" and t.italic]  # one name per catalogue entry
    nos = [int(t.text[4:]) for t in sorted(plan.texts, key=lambda t: t.from_frame) if t.text.startswith("No. ")]
    assert nos == list(range(1, len(nos) + 1))  # one count across both rules, no gaps, no restart
    assert names and all(t.preset != "caption" for t in plan.texts if any(
        e.from_frame <= t.from_frame < e.from_frame + e.duration_frames for e in evs))


def test_catalogue_paper_survives_a_contrast_lift():
    from edit_engine.avant.compile import global_at, paint_for
    from edit_engine.edl import Keyframe, Track

    plan = sample_plan()
    plan.tracks.append(Track(target="global", prop="contrast", keyframes=[
        Keyframe(frame=99, value=1.0, easing="hold"), Keyframe(frame=100, value=1.12, easing="hold")]))
    assert global_at(plan, "contrast", 50) == 1.0 and global_at(plan, "contrast", 300) == 1.12
    g = plan.look.grade

    def shown(hexc: str, frame: int) -> list[float]:  # the CSS chain: grade contrast, brightness; track contrast
        out = []
        for i in (1, 3, 5):
            v = int(hexc[i:i + 2], 16) / 255
            v = ((v - 0.5) * g.contrast + 0.5) * g.brightness
            out.append((v - 0.5) * global_at(plan, "contrast", frame) + 0.5)
        return out

    for frame in (50, 300):
        assert all(abs(s - int("#f3f0ea"[i:i + 2], 16) / 255) < 0.01
                   for s, i in zip(shown(paint_for(plan, "#f3f0ea", frame), frame), (1, 3, 5), strict=True))


def test_base_words_stay_unless_a_form_strips_them():
    from edit_engine.edl import TextOverlay

    def with_impact() -> EditPlan:
        plan = sample_plan()
        plan.texts.append(TextOverlay(text="SLAM", from_frame=10, duration_frames=10, preset="impact"))
        return plan

    plan = with_impact()
    apply_concept(plan, {"name": "x", "rules": []}, feats(plan.duration_frames))
    assert any(t.text == "SLAM" for t in plan.texts)
    plan = with_impact()
    apply_concept(plan, {"name": "x", "rules": [], "stripTexts": ["impact"]}, feats(plan.duration_frames))
    assert not any(t.preset == "impact" for t in plan.texts)


def test_a_rule_hides_base_words_only_inside_its_range():
    from edit_engine.edl import TextOverlay

    plan = sample_plan()
    plan.texts = [TextOverlay(text="EARLY", from_frame=0, duration_frames=20, preset="subtitle"),
                  TextOverlay(text="LATE", from_frame=plan.duration_frames - 20, duration_frames=10, preset="subtitle")]
    recipe = {"name": "x", "rules": [{"technique": "hud", "where": {"range": "pre_drop"},
                                      "hideTexts": ["subtitle"], "params": {}}]}
    apply_concept(plan, recipe, feats(plan.duration_frames))
    assert [t.text for t in plan.texts] == ["LATE"]


def test_export_error_dialog_ends_centre_words_under_it():
    from edit_engine.edl import TextOverlay

    plan = sample_plan()
    n = plan.duration_frames
    plan.texts = [TextOverlay(text="NAME", from_frame=n - 120, duration_frames=120, preset="title", position="center"),
                  TextOverlay(text="TAG", from_frame=n - 120, duration_frames=120, preset="subtitle", position="upper")]
    apply_concept(plan, load_concept("editor_watching"), feats(n))
    ev = next(e for e in plan.fx if e.kind == "timeline")
    ef = int(ev.params["errorFrame"])
    name = [t for t in plan.texts if t.text == "NAME"]
    assert all(t.from_frame + t.duration_frames <= ef for t in name)
    assert any(t.text == "TAG" and t.from_frame + t.duration_frames > ef for t in plan.texts)

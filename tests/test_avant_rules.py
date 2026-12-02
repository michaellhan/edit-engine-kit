"""User rules from the 2026-11-28 avant ratings: intro voice without its music bed, no watermarks, real catalogue
names, a louder drop after the silence, full-resolution proxies, no captions over the outro."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import soundfile as sf

from edit_engine import mixer, voice
from edit_engine.avant.compile import _catalogue_name, apply_concept, load_concept
from edit_engine.cliprender import avoid_hard, fit_trim, hard_boxes
from edit_engine.edl import AudioMix, DialoguePiece, EditPlan, MusicPiece

FIXTURE = Path(__file__).parent / "fixtures" / "edit_plan.sample.json"
SR = 48000


def sample_plan() -> EditPlan:
    return EditPlan.model_validate_json(FIXTURE.read_text())


def feats(n: int) -> dict[str, np.ndarray]:
    t = np.arange(n)
    pulse = (np.exp(-(t % 14) / 4.0)).astype(np.float32)
    return {"energy": np.clip(t / n + 0.2, 0, 1).astype(np.float32), "bass": pulse, "onset": pulse}


def _tone(freq: float, dur: float, amp: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def _amp_at(y: np.ndarray, freq: float, s: int, e: int) -> float:
    x = y[s:e, 0].astype(np.float64)
    t = np.arange(s, e) / SR
    return float(2 * np.hypot(x @ np.cos(2 * np.pi * freq * t), x @ np.sin(2 * np.pi * freq * t)) / len(x))


# --- the intro's own music never meets the song ---------------------------------------------------------------

def _fake_separation(monkeypatch, calls):
    def separate(stereo, sr):  # "voice" = the 300 Hz part, "bed" = the 80 Hz part, by projection
        calls.append(len(stereo))
        t = np.arange(len(stereo)) / sr
        v = np.zeros_like(stereo)
        for ch in range(stereo.shape[1]):
            x = stereo[:, ch].astype(np.float64)
            c, d = np.cos(2 * np.pi * 300 * t), np.sin(2 * np.pi * 300 * t)
            a, b = 2 * (x @ c) / len(x), 2 * (x @ d) / len(x)
            v[:, ch] = a * c + b * d
        return v.astype(np.float32), (stereo - v).astype(np.float32)

    monkeypatch.setattr(voice, "separate", separate)


def test_isolated_voice_drops_the_bed_and_caches(tmp_path, monkeypatch):
    calls: list[int] = []
    _fake_separation(monkeypatch, calls)
    src = tmp_path / "intro.wav"
    mono = _tone(300, 4.0, 0.3) + _tone(80, 4.0, 0.3)
    sf.write(src, np.stack([mono, mono], 1), SR, subtype="FLOAT")
    info: dict = {}
    y = voice.isolated_voice(src, 1.0, 2.0, tmp_path / "cache", sr=SR, info=info)
    assert len(y) == 2 * SR and info["voice"] == "isolated"
    y2 = y[:, None]
    assert _amp_at(y2, 300, 1000, len(y) - 1000) > 0.25 and _amp_at(y2, 80, 1000, len(y) - 1000) < 0.02
    again = voice.isolated_voice(src, 1.0, 2.0, tmp_path / "cache", sr=SR)
    assert np.array_equal(again, y) and len(calls) == 1  # second call comes from the cache


def test_isolated_voice_keeps_a_clean_line_and_survives_a_failed_model(tmp_path, monkeypatch):
    src = tmp_path / "clean.wav"
    mono = _tone(300, 3.0, 0.3)
    sf.write(src, np.stack([mono, mono], 1), SR, subtype="FLOAT")
    _fake_separation(monkeypatch, [])
    info: dict = {}
    voice.isolated_voice(src, 0.5, 1.0, tmp_path / "c1", sr=SR, info=info)
    assert info["voice"] == "original"  # no bed to remove: the untouched line is kept

    def boom(stereo, sr):
        raise RuntimeError("no model")

    monkeypatch.setattr(voice, "separate", boom)
    y = voice.isolated_voice(src, 0.5, 1.0, tmp_path / "c2", sr=SR)
    assert len(y) == SR and np.abs(y).max() > 0.2


def test_voice_only_dialogue_goes_through_isolation(tmp_path, monkeypatch):
    seen = []

    def fake(path, start, duration, cache_dir, *, sr, info=None):
        seen.append((Path(path).name, round(start, 3)))
        if info is not None:
            info["voice"] = "isolated"
        return np.full(int(round(duration * sr)), 0.1, np.float32)

    monkeypatch.setattr(voice, "isolated_voice", fake)
    music = tmp_path / "m.wav"
    bed = _tone(110, 4.0, 0.2)
    sf.write(music, np.stack([bed, bed], 1), SR, subtype="FLOAT")
    clip = tmp_path / "intro.wav"
    sf.write(clip, np.zeros((SR * 4, 2), np.float32), SR, subtype="FLOAT")
    for only, expect in ((True, 1), (False, 0)):
        seen.clear()
        mix = AudioMix(music=[MusicPiece(path=str(music), src_start=0, src_end=3, at_frame=0)],
                       dialogue=[DialoguePiece(path=str(clip), src_start=1.0, src_end=2.0, at_frame=0, voice_only=only)])
        y, info = mixer.mix_to_array(mix, fps=30, duration_frames=90, cache_dir=tmp_path / "cache")
        assert len(seen) == expect
        if only:
            assert info["dialogue"][0]["voice"] == "isolated"


# --- watermarks ----------------------------------------------------------------------------------------------

def test_hard_watermark_boxes_push_the_crop_away():
    W, H = 1920, 1080
    logo = [[0.0, 0.0, 0.31, 0.12, 1.0]]
    soft = [[0.0, 0.0, 0.31, 0.12]]
    assert hard_boxes(logo) == [[0.0, 0.0, 0.31, 0.12]] and hard_boxes(soft) == []
    x = avoid_hard([0.0, 100.0, 900.0], 0.0, 607.0, 1080.0, W, H, logo)
    assert all(v >= 0.31 * W - 1e-6 for v in x[:2]) and x[2] == 900.0  # moved off the logo; untouched when clear
    assert list(avoid_hard([0.0], 0.0, 607.0, 1080.0, W, H, soft)) == [0.0]  # soft boxes are only hints
    y_low = avoid_hard([0.0], 300.0, 607.0, 700.0, W, H, logo)  # the crop's rows miss the logo band
    assert list(y_low) == [0.0]


def test_fitted_clips_cut_edge_watermarks_off():
    logo = [[0.0, 0.0, 0.31, 0.12, 1.0], [0.64, 0.93, 1.0, 1.0, 1.0]]
    assert fit_trim(logo) == (0.12, 0.93)
    assert fit_trim(logo, crop_bottom=0.85) == (0.12, 0.85)  # the scorebug cut already removed the bottom mark
    assert fit_trim([[0.4, 0.4, 0.6, 0.6, 1.0]]) == (0.0, 1.0)  # a mark mid-frame can't be cut off
    assert fit_trim([[0.0, 0.0, 0.2, 0.5, 1.0]]) == (0.0, 1.0)  # too deep: cutting it would lose the shot
    assert fit_trim([[0.0, 0.0, 0.31, 0.12]]) == (0.0, 1.0)  # soft boxes never cut


def test_declared_watermarks_join_matching_segments(tmp_path):
    from edit_engine.create import apply_watermarks

    (tmp_path / "watermarks.json").write_text(json.dumps({"fight_crunchyroll_*": [[0, 0, 0.3, 0.1]]}))
    sources = [SimpleNamespace(path="/m/abc.mp4", original="/f/fight_crunchyroll_ep1.mp4"),
               SimpleNamespace(path="/m/def.mp4", original="/f/other.mp4")]
    segs = [SimpleNamespace(source="/m/abc.mp4", overlay_boxes=[[0.5, 0.5, 0.6, 0.6, 0.4]]),
            SimpleNamespace(source="/m/def.mp4", overlay_boxes=[])]
    assert apply_watermarks(tmp_path, sources, segs) == 1
    assert segs[0].overlay_boxes == [[0.5, 0.5, 0.6, 0.6, 0.4], [0.0, 0.0, 0.3, 0.1, 1.0]]
    assert segs[1].overlay_boxes == []
    apply_watermarks(tmp_path, sources, segs)
    assert len(segs[0].overlay_boxes) == 2  # idempotent


# --- forms -----------------------------------------------------------------------------------------------------

def test_catalogue_names_what_is_in_the_shot():
    c = SimpleNamespace(id="c1", source=SimpleNamespace(path="a/broll_b2-northrop.mp4", start=8.0, duration=1.0))
    items = [{"match": "f35c", "name": "F-35C Lightning II", "line": "Lockheed Martin"},
             {"match": "b2-northrop", "from": 0, "to": 5, "name": "B-21 Raider"},
             {"match": "b2-northrop", "name": "B-2 Spirit", "line": "Northrop Grumman"}]
    assert _catalogue_name(c, {"items": items}, 1) == "B-2 Spirit — Northrop Grumman"
    assert _catalogue_name(c, {}, 1) == "Northrop"  # unmatched: the file's last word, no invented price
    assert _catalogue_name(c, {"lines": ["One of one.", "Not for sale."]}, 2) == "Northrop — Not for sale."
    plan = sample_plan()
    apply_concept(plan, load_concept("luxury_catalogue"), feats(plan.duration_frames))
    assert not any("Price on request" in t.text for t in plan.texts)


def test_silence_boost_rebuilds_the_mix_for_a_louder_drop():
    plan = sample_plan()
    from edit_engine.edl import SfxCue

    plan.audio.mix = AudioMix(music=[MusicPiece(path="m.wav", src_start=0, src_end=20, at_frame=0)],
                              sfx=[SfxCue(kind="impact", at_frame=56), SfxCue(kind="riser", at_frame=56)])
    ctx = apply_concept(plan, load_concept("silence_drop"), feats(plan.duration_frames))
    assert ctx.remix and not ctx.mutes
    auto = plan.audio.mix.automation
    silent = [s for s in auto if s.gain_db <= -90]
    assert len(silent) == 1 and silent[0].from_frame == ctx.drop
    end = silent[0].to_frame
    assert any(s.lowpass_to_hz and s.to_frame == ctx.drop for s in auto)  # the build closes a low-pass
    assert {c.kind for c in plan.audio.mix.sfx if c.at_frame == end} >= {"boom", "impact"}
    gap = [c.kind for c in plan.audio.mix.sfx if ctx.drop <= c.at_frame < end]
    assert gap == ["riser"]  # the base drop's impact would ring through the silence; a riser into it stays


def test_every_effect_form_leaves_the_opening_and_half_the_shots_alone():
    plan = sample_plan()
    n = len(plan.clips)
    for name in ("chronophotograph", "ghost_protocol", "slitscan_cathedral", "words_become_face"):
        p = sample_plan()
        ctx = apply_concept(p, load_concept(name), feats(p.duration_frames))
        treated = {t.src.split("/")[-1].split(".")[0] for t in ctx.treatments}
        assert plan.clips[0].id not in treated, name  # the person comes before any effect
        assert len(treated) <= max(1, n // 2), (name, len(treated), n)


def test_full_res_base_reprepares_preview_proxies(tmp_path, monkeypatch):
    from edit_engine.avant import run as R

    plan = sample_plan()
    calls = []
    monkeypatch.setattr(R, "proxy_height", lambda plan, base: 960)
    monkeypatch.setattr("edit_engine.prep.prep_all", lambda plan, out, scale, cache_dir: calls.append((out, scale)))
    assert R.full_res_base(plan, tmp_path / "pub", tmp_path, 0.5) == tmp_path / "pub"
    assert not calls
    assert R.full_res_base(plan, tmp_path / "pub", tmp_path, 1.0) == tmp_path / "base_public"
    assert calls == [(tmp_path / "base_public", 1.0)]


# --- non-English speech gets English captions ------------------------------------------------------------------

def test_translate_line_returns_english_or_nothing(tmp_path):
    from edit_engine.ai.gemini import GeminiClient
    from edit_engine.ai.soundbites import BiteTranslations, translate_line

    def transport(model, prompt, images, schema, temperature):
        assert schema is BiteTranslations and "intro | 俺は諦めない" in prompt
        body = {"translations": [{"id": "intro", "english": "I  will never give up."}]}
        return BiteTranslations.model_validate(body).model_dump_json(), (10, 10)

    client = GeminiClient(api_key=None, models={"analysis": "m", "director": "m"}, cache_dir=tmp_path, transport=transport)
    assert translate_line("俺は諦めない", client, topic="Asta") == "I will never give up."
    offline = GeminiClient(api_key=None, models={"analysis": "m", "director": "m"}, cache_dir=tmp_path)
    assert translate_line("俺は諦めない", offline, topic="Asta") == ""

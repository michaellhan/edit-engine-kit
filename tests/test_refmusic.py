"""refmusic: where the music is in a reference, verifying a candidate track, marks, search ordering."""

from __future__ import annotations

import json

import numpy as np
import pytest

from edit_engine import refmusic as rm
from edit_engine.audio import AudioAnalysis

SR = rm.SR


def _song(seed: int, seconds: float = 40.0) -> np.ndarray:
    """A non-repeating harmonic track: a random 3-note chord every 0.5 s (so any 8 s excerpt has one place in
    the song), with a soft click on each change."""
    rng = np.random.default_rng(seed)
    step = int(0.5 * SR)
    t = np.arange(step) / SR
    env = np.minimum(1.0, t / 0.01) * np.exp(-t / 0.6)
    out = []
    for _ in range(int(seconds / 0.5)):
        midi = rng.choice(np.arange(48, 72), size=3, replace=False)
        x = sum(np.sin(2 * np.pi * 440 * 2 ** ((m - 69) / 12) * t) for m in midi) * env / 3
        out.append(x)
    return np.concatenate(out).astype(np.float32)


def _resample(y: np.ndarray, rate: float) -> np.ndarray:
    """Played `rate` times faster, pitch up (a "nightcore" / sped-up upload)."""
    n = int(len(y) / rate)
    return np.interp(np.arange(n) * rate, np.arange(len(y)), y).astype(np.float32)


@pytest.fixture(scope="module")
def song() -> np.ndarray:
    return _song(1)


def test_match_same_speed(song):
    m = rm.chroma_match(song[10 * SR: 18 * SR], song)
    assert m.score > 0.95 and m.mode == "same"
    assert m.offset == pytest.approx(10.0, abs=0.05)


def test_match_sped_up_resampled(song):
    clip = _resample(song[10 * SR: 20 * SR], 1.25)
    m = rm.chroma_match(clip, song)
    assert m.score >= rm.MATCH_MIN
    assert m.rate == pytest.approx(1.25, abs=0.01)
    assert m.mode == "resample" and m.shift == 4
    assert m.offset == pytest.approx(10.0, abs=0.1)


def test_match_time_stretched(song):
    import librosa

    clip = librosa.effects.time_stretch(song[12 * SR: 22 * SR], rate=1.2)
    m = rm.chroma_match(clip, song)
    assert m.score >= rm.MATCH_MIN
    assert m.rate == pytest.approx(1.2, abs=0.015)
    assert m.mode == "tempo" and m.shift == 0
    assert m.offset == pytest.approx(12.0, abs=0.15)


def test_other_song_is_rejected(song):
    m = rm.chroma_match(_song(2)[5 * SR: 13 * SR], song)
    assert m.score < rm.MATCH_MIN


# --- where the music is ------------------------------------------------------------------------------------

HOP_S = 0.05


def _low(levels: list[tuple[float, float]], duration: float) -> np.ndarray:
    """A low-band envelope: (from_s, level) steps."""
    t = np.arange(int(duration / HOP_S)) * HOP_S
    out = np.zeros_like(t)
    for start, lv in levels:
        out[t >= start] = lv
    return out + 0.01 * np.random.default_rng(0).random(len(t))


def test_find_drop():
    low = _low([(0, 1.0), (12.0, 4.0)], 20)
    assert rm.find_drop(low, HOP_S) == pytest.approx(12.0, abs=HOP_S)
    assert rm.find_drop(_low([(0, 1.0), (12.0, 1.3)], 20), HOP_S) is None  # no real rise


def test_dialogue_intro_then_drop():
    words = [(t, t + 0.25) for t in np.arange(0.2, 11.8, 0.3)]  # fast speech up to the drop, none after
    sec = rm.music_section(words, _low([(0, 1.0), (12.0, 4.0)], 20), HOP_S, 20.0)
    assert sec.kind == "dialogue_intro"
    assert sec.start == pytest.approx(12.0, abs=HOP_S) and sec.drop == sec.start
    assert sec.speech_end == pytest.approx(11.85, abs=0.3)


def test_sung_lyrics_are_music():
    words = [(t, t + 0.25) for t in np.arange(0.0, 9.0, 0.35)]  # lyrics before and after the drop
    sec = rm.music_section(words, _low([(0, 1.0), (2.0, 4.0)], 9), HOP_S, 9.0)
    assert sec.kind == "music" and sec.start == 0.0
    assert sec.drop == pytest.approx(2.0, abs=HOP_S)


def test_instrumental_without_drop():
    sec = rm.music_section([], _low([(0, 2.0)], 10), HOP_S, 10.0)
    assert sec.kind == "music" and sec.start == 0.0 and sec.drop is None


# --- marks ----------------------------------------------------------------------------------------------

def test_marks_for_verified_track():
    sec = rm.Section("dialogue_intro", start=34.0, drop=34.0, duration=46.0)
    m = rm.Match(score=0.99, rate=1.25, shift=4, offset=40.0)  # resampled: file = song / 1.25
    marks = rm.marks_for(sec, m)
    assert marks["drop_s"] == pytest.approx(32.0)  # 40 / 1.25
    assert marks["ref_start_s"] == pytest.approx(32.0 - 34.0)
    assert marks["ref_end_s"] == pytest.approx(32.0 + 12.0)
    same = rm.marks_for(sec, rm.Match(score=0.99, rate=1.0, shift=0, offset=30.5))
    assert same["drop_s"] == pytest.approx(30.5)


def test_marks_for_clip_fallback():
    assert rm.marks_for(rm.Section("dialogue_intro", 34.0, 34.0, 46.0), None)["drop_s"] == 0.0
    assert rm.marks_for(rm.Section("music", 0.0, 2.0, 9.0), None)["drop_s"] == 2.0
    assert rm.marks_for(rm.Section("music", 0.0, None, 9.0), None)["drop_s"] is None


def _analysis(tempo: float = 120.0, n: int = 64, downbeat_phase: int = 0) -> AudioAnalysis:
    beats = [0.3 + i * 60 / tempo for i in range(n)]
    return AudioAnalysis(path="x.wav", duration=beats[-1] + 1, tempo=tempo, beats=beats, beat_strength=[1.0] * n,
                         downbeats=beats[downbeat_phase::4], onsets=[], onset_strength=[], energy_times=[0.0],
                         energy=[0.5], structure={"drops": []})


def test_apply_marks_phases_bars_on_the_drop():
    a = _analysis(downbeat_phase=1)  # the heuristic put bar lines one beat late
    drop = a.beats[18] + 0.04  # the reference's drop is on beat 18 (measured a little late)
    bar = rm.apply_marks(a, drop)
    assert a.downbeats[bar] == a.beats[18]
    assert all(b in a.beats[2::4] for b in a.downbeats)
    assert a.structure["drops"] == [a.beats[18]]
    assert rm.apply_marks(a, None) is None


def test_load_marks(tmp_path):
    f = tmp_path / "ref_x.wav"
    f.write_bytes(b"")
    assert rm.load_marks(f) is None
    f.with_suffix(".json").write_text(json.dumps({"ref_music": {"marks": {"drop_s": 3.5}}}))
    assert rm.load_marks(f)["marks"]["drop_s"] == 3.5


# --- search ---------------------------------------------------------------------------------------------

def test_lyric_queries_spread_over_the_lyrics():
    qs = rm.lyric_queries("If you really wanna have some fun, crying boy in the club, camera flashing now")
    assert qs[0] == "If you really wanna have" and qs[-1] == "the club camera flashing now"
    assert rm.lyric_queries("too short") == []


def test_core_title():
    assert rm.core_title("dying slowly – g0r3c0r3 & BOY FANTASY (Slowed ☆ Edited)") == "dying slowly – g0r3c0r3 & BOY FANTASY"
    assert rm.core_title("boyfantasy/g0r3 - dying slowly sped up") == "boyfantasy/g0r3 - dying slowly"


def test_clusters_prefer_lyric_hits_over_title_echoes():
    """The user's 'technocracy' reference: the right song came back three times for one lyric snippet, while
    songs whose TITLES contain the query's words came back for two snippets."""
    hits = [
        {"title": "You Can Get It If You Really Want", "query": "If you really wanna have"},
        {"title": "Jimmy Cliff You Can Get It If You Really Want", "query": "If you really wanna have"},
        {"title": "You Can Get it if You Really Want (from Sebastian)", "query": "Do you really wanna have"},
        {"title": "g0r3/boy fantasy Dying Slowly (Slighty Slowed)", "query": "the fucking club cameras flashing"},
        {"title": "boyfantasy/g0r3 - dying slowly sped up", "query": "the fucking club cameras flashing"},
        {"title": "dying slowly – g0r3c0r3 & BOY FANTASY (Slowed)", "query": "the fucking club cameras flashing"},
        {"title": "Aaron K - If You Really Wanna", "query": "If you really wanna have"},
    ]
    clusters = rm.song_clusters(hits)
    assert all("dying slowly" in h["title"].lower() for h in clusters[0])
    order = rm.candidate_order(hits, [], lambda q: [{"title": "dying slowly ft. BOY FANTASY", "url": "u0",
                                                    "duration": 110}])
    assert order[0]["title"] == "dying slowly ft. BOY FANTASY"  # the clean-title search leads the cluster


def test_named_song_hits_come_first():
    hits = [{"title": "lyric hit", "query": "some lyric words here now"},
            {"title": "Rosa Walton - I Really Want to Stay at Your House", "query": "Rosa Walton I Really Want"}]
    order = rm.candidate_order(hits, ["Rosa Walton I Really Want"], lambda q: [])
    assert order[0]["query"] == "Rosa Walton I Really Want"


def test_music_name(tmp_path):
    clip = tmp_path / "https_www_tiktok_com_t_X_.mp4"
    assert rm.music_name(None, {"title": "I Really Want to Stay at Your House"}, clip) == \
        "i_really_want_to_stay_at_your_house"
    clip.with_suffix(".info.json").write_text(json.dumps({"uploader": "withered_darko16", "id": "7695546720012209438"}))
    assert rm.music_name(None, {}, clip) == "withered_darko16_209438"
    assert rm.music_name("Honnold", {}, clip) == "honnold"

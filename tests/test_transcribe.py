"""Transcription. The real-model test runs only when the whisper weights are already cached locally (no
download, no network) and macOS `say` can synthesise a sentence; otherwise it is skipped."""

from __future__ import annotations

import shutil
import subprocess
import sys
import types

import pytest

from edit_engine import transcribe as tx

needs_model = pytest.mark.skipif(
    not (tx.model_cached() and shutil.which("say")),
    reason="whisper model not cached locally (or no macOS `say`); run a real transcription once to cache it",
)


def _fake_mlx(monkeypatch, fake_transcribe) -> None:
    """Stand-in mlx-whisper (and mlx itself where it isn't installed: Windows, the faster-whisper machines)."""
    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=fake_transcribe))
    monkeypatch.setattr(tx, "mlx_ok", lambda: True)
    try:
        import mlx.core  # noqa: F401
    except ImportError:
        core = types.SimpleNamespace(set_cache_limit=lambda n: None, clear_cache=lambda: None)
        monkeypatch.setitem(sys.modules, "mlx", types.SimpleNamespace(core=core))
        monkeypatch.setitem(sys.modules, "mlx.core", core)


def test_cache_hit_skips_model(tmp_path, monkeypatch):
    src = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=300:duration=1", str(src)], check=True)
    calls = []

    def fake_transcribe(audio, **kw):
        calls.append((len(audio), kw))
        return {"language": "en", "segments": [{"start": 0.0, "end": 1.0, "text": " Hi.",
                                                 "words": [{"word": " Hi.", "start": 0.2, "end": 0.6,
                                                            "probability": 0.9}]}]}

    _fake_mlx(monkeypatch, fake_transcribe)
    a = tx.transcribe(src, cache_dir=tmp_path / "c", start=0.25, end=1.0)
    b = tx.transcribe(src, cache_dir=tmp_path / "c", start=0.25, end=1.0)
    assert a == b and len(calls) == 1
    assert calls[0][0] == int(0.75 * tx.WHISPER_SR)  # only the span, at 16 kHz mono
    assert calls[0][1]["word_timestamps"] is True
    assert a.words[0].start == pytest.approx(0.45)  # absolute time in the source
    tx.transcribe(src, cache_dir=tmp_path / "c")  # a different span is a different cache entry
    assert len(calls) == 2


@needs_model
def test_real_transcription_word_times(tmp_path):
    wav = tmp_path / "say.aiff"
    subprocess.run(["say", "-o", str(wav), "The quick brown fox jumps over the lazy dog."], check=True)
    tr = tx.transcribe(wav, cache_dir=tmp_path / "c")
    text = " ".join(w.text.lower().strip(".,") for w in tr.words)
    assert "quick brown fox" in text
    assert tr.language == "en"
    starts = [w.start for w in tr.words]
    assert starts == sorted(starts)
    assert all(w.end >= w.start for w in tr.words)
    assert tr.words[-1].end <= 6.0


def test_cjk_tokens_merge_into_words_without_spaces():
    toks = ["行", "く", "ぞ", "リ", "ーベ!", "ああ!", "ユ", "ナ", "イ", "ト!"]
    tr = tx.Transcript(path="x.mp4", words=[tx.TWord(text=t, start=i, end=i + 0.5) for i, t in enumerate(toks)])
    assert [w.text for w in tr.words] == ["行くぞ", "リーベ!", "ああ!", "ユナイト!"]  # katakana runs stay whole
    assert tr.words[0].start == 0 and tr.words[0].end == 2.5
    assert tx.join_words(w.text for w in tr.words) == "行くぞリーベ! ああ! ユナイト!"
    assert tx.join_words(["Let's", "go", "日本", "語"]) == "Let's go 日本語"
    assert tx.join_words(["a", "two", "-week", "visit", "by", "U", ".S.", "intel", "-", "yes"]) == "a two-week visit by U.S. intel - yes"
    latin = tx.Transcript(path="x.mp4", words=[tx.TWord(text=t, start=0, end=1) for t in ("I", "am", "here")])
    assert [w.text for w in latin.words] == ["I", "am", "here"]


def test_span_cut_from_cached_whole_file_transcript(tmp_path, monkeypatch):
    """A span of a source whose whole file is already transcribed (create's SPEECH_PROMPT) needs no whisper call:
    it is cut from that transcript (2026-11-29: a 7 s caption span waited 35 min in the mini's heavy queue)."""
    src = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=300:duration=3", str(src)], check=True)
    calls = []

    def fake_transcribe(audio, **kw):
        calls.append(kw)
        return {"language": "en", "segments": [
            {"start": 0.0, "end": 1.0, "text": " One two.", "words": [
                {"word": " One", "start": 0.2, "end": 0.5, "probability": 0.9},
                {"word": " two.", "start": 0.6, "end": 0.9, "probability": 0.9}]},
            {"start": 1.5, "end": 2.8, "text": " Three four.", "words": [
                {"word": " Three", "start": 1.6, "end": 2.0, "probability": 0.9},
                {"word": " four.", "start": 2.2, "end": 2.7, "probability": 0.9}]}]}

    _fake_mlx(monkeypatch, fake_transcribe)
    tx.transcribe(src, cache_dir=tmp_path / "c", prompt=tx.SPEECH_PROMPT)  # create's whole-file pass
    assert len(calls) == 1
    span = tx.transcribe(src, cache_dir=tmp_path / "c", start=1.4, end=3.0)  # story's caption span
    assert len(calls) == 1  # no second whisper call
    assert [w.text for w in span.words] == ["Three", "four."]
    assert span.words[0].start == pytest.approx(1.6) and span.start == pytest.approx(1.4)
    assert [g.text for g in span.segments] == ["Three four."]
    assert tx.transcribe(src, cache_dir=tmp_path / "c", start=1.4, end=3.0) == span  # now cached as a span
    tx.transcribe(src, cache_dir=tmp_path / "d", start=1.4, end=3.0)  # no whole-file entry: whisper as before
    assert len(calls) == 2

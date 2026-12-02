"""The Windows port (friend kit): portable lock, Node CLI launcher, faster-whisper fallback, UTF-8 check."""

import sys
import types
from pathlib import Path

import numpy as np

from edit_engine import portable
from edit_engine import transcribe as tx


def test_exclusive_lock_appends(tmp_path):
    f = tmp_path / "ledger.jsonl"
    for line in (b"a\n", b"b\n"):
        with open(f, "ab") as fh, portable.exclusive(fh):
            fh.write(line)
    assert f.read_bytes() == b"a\nb\n"


def test_node_cli_runs_the_js_on_windows(monkeypatch, tmp_path):
    link, js = tmp_path / ".bin" / "remotion", tmp_path / "cli" / "remotion-cli.js"
    monkeypatch.setattr(portable, "WINDOWS", False)
    assert portable.node_cli(link, js) == [str(link)]
    monkeypatch.setattr(portable, "WINDOWS", True)
    monkeypatch.setattr("shutil.which", lambda name: r"C:\Program Files\nodejs\node.exe" if name == "node" else None)
    assert portable.node_cli(link, js) == [r"C:\Program Files\nodejs\node.exe", str(js)]


def test_utf8_check_is_silent_off_windows(monkeypatch, capsys):
    monkeypatch.setattr(portable, "WINDOWS", False)
    portable.utf8_check()
    assert capsys.readouterr().err == ""


def _fake_faster_whisper(calls):
    W = types.SimpleNamespace
    seg = W(text=" The quick fox.", start=0.5, end=1.9, avg_logprob=-0.2, no_speech_prob=0.01,
            words=[W(word=" The", start=0.5, end=0.7, probability=0.9),
                   W(word=" quick", start=0.7, end=1.1, probability=0.8),
                   W(word=" fox.", start=1.1, end=1.9, probability=0.95)])

    class WhisperModel:
        def __init__(self, name, **kw):
            calls.append(("load", name, kw["device"], kw["compute_type"]))

        def transcribe(self, audio, **kw):
            calls.append(("run", audio.dtype, kw["word_timestamps"], kw["initial_prompt"], kw["beam_size"]))
            return iter([seg]), W(language="en")

    return types.SimpleNamespace(WhisperModel=WhisperModel)


def test_faster_whisper_fallback_matches_the_mlx_result_shape(monkeypatch):
    calls: list = []
    monkeypatch.setitem(sys.modules, "faster_whisper", _fake_faster_whisper(calls))
    monkeypatch.setattr(tx, "mlx_ok", lambda: False)
    monkeypatch.setattr(tx, "_faster", {})
    monkeypatch.delenv("EDIT_ENGINE_WHISPER_DEVICE", raising=False)
    audio = np.zeros(tx.WHISPER_SR * 2, np.float64)
    res = tx._whisper_local(audio, path=Path("a.mp4"), model=tx.MODEL, prompt="Karp", language=None)
    tx._whisper_local(audio, path=Path("a.mp4"), model=tx.MODEL, prompt=None, language=None)
    assert calls[0] == ("load", "large-v3-turbo", "cpu", "int8")
    assert [c[0] for c in calls] == ["load", "run", "run"]  # the model loads once per process
    assert calls[1][1:] == (np.float32, True, "Karp", 1)
    tr = tx.from_whisper(res, path="a.mp4", offset=10.0, end=None, model=tx.MODEL)
    assert tr.language == "en" and tr.text == "The quick fox."
    assert [(w.text, w.start, w.end) for w in tr.words] == [("The", 10.5, 10.7), ("quick", 10.7, 11.1),
                                                          ("fox.", 11.1, 11.9)]

from __future__ import annotations

import json
from pathlib import Path

import pytest

from edit_engine.audio import analyze_audio
from edit_engine.synth import make_all

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _offline_unless_marked(request, monkeypatch):
    """No test reaches the Gemini API unless it is explicitly marked `gemini` (opt-in, `make test-gemini`)."""
    if request.node.get_closest_marker("gemini") is None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
        # Mocked calls never reach the machine-wide spend ledger or its daily cap (tests build their own Ledger).
        monkeypatch.setenv("EDIT_ENGINE_GEMINI_LEDGER_DIR", "off")


@pytest.fixture(autouse=True)
def _local_only(monkeypatch):
    """Renders and transcriptions run on this machine in tests, never on the Mac mini (edit_engine.remote)."""
    monkeypatch.setenv("EDIT_ENGINE_REMOTE", "off")


@pytest.fixture(autouse=True)
def _no_footage_restore(monkeypatch):
    """A job started in a test never downloads footage assetclean deleted (test_assetclean turns it back on)."""
    monkeypatch.setenv("EDIT_ENGINE_RESTORE", "off")


@pytest.fixture(autouse=True)
def _no_demucs(monkeypatch):
    """Unit tests never load the demucs model (seconds of CPU and ~1 GB per call): voice isolation falls back to
    the source audio as it does when separation fails. Tests that need a separation patch voice.separate."""
    import edit_engine.voice as voice

    def offline(stereo, sr):
        raise RuntimeError("demucs is not run in unit tests")

    monkeypatch.setattr(voice, "separate", offline)


@pytest.fixture(autouse=True)
def _no_trending_gate(monkeypatch):
    """Synthetic test songs are not in the music catalog: the trending-only song check (musiccatalog.song_guard) is
    off unless a test turns it on (test_musiccatalog). Hard-no songs and title puns are still refused."""
    monkeypatch.setenv("EDIT_ENGINE_TRENDING_GATE", "off")


@pytest.fixture(autouse=True)
def _no_user_rules(monkeypatch):
    """Tests never read or rewrite the real standing rules (user_rules.json, CLAUDE.md); test_userrules sets a path."""
    monkeypatch.setenv("EDIT_ENGINE_USER_RULES", "off")


@pytest.fixture(scope="session")
def kit(tmp_path_factory) -> dict:
    """Synthetic footage + music with ground truth (generated once per test session, ~6 s)."""
    root = tmp_path_factory.mktemp("synth")
    manifest = make_all(root)
    manifest["root"] = str(root)
    return manifest


@pytest.fixture(scope="session")
def music_analysis(kit):
    return analyze_audio(Path(kit["audio"]))


@pytest.fixture(scope="session")
def segments(kit):
    from edit_engine.media import collect_videos
    from edit_engine.scenes import detect_shots, segment_shots
    from edit_engine.visual import annotate_segments

    segs = []
    for v in collect_videos([Path(kit["footage_dir"])]):
        segs.extend(annotate_segments(segment_shots(detect_shots(v))))
    return segs


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(scope="session")
def structured(tmp_path_factory):
    """Synthetic track with known bars/sections/builds/drops, and its analysis."""
    from edit_engine.synth import make_structured_audio

    path = tmp_path_factory.mktemp("struct") / "struct.wav"
    truth = make_structured_audio(path)
    return truth, analyze_audio(path)


@pytest.fixture(scope="module")
def struct_setup(structured, segments):
    """Structured track + its best window, china_cinematic, heuristic-tagged copies of the synthetic segments
    (fresh per test module), and the planner's slots."""
    from edit_engine.ai.footage import apply_tags, heuristic_tags
    from edit_engine.audio import select_window
    from edit_engine.planner import plan_slots
    from edit_engine.styles import load_style

    _, a = structured
    w = select_window(a)
    st = load_style("china_cinematic")
    segs = [s.__class__(**s.to_dict()) for s in segments]
    apply_tags(segs, heuristic_tags(segs))
    return a, w, st, segs, plan_slots(a, w, st)

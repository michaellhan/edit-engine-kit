import pytest

from edit_engine.ai import director as d
from edit_engine.styles import list_styles


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)


@pytest.mark.parametrize(
    "topic,style",
    [
        ("Palantir surveillance empire", "corporate_dystopia"),
        ("Shanghai skyline at night, China cinematic", "china_cinematic"),
        ("Afrobeats street dance festival", "cultural_mashup"),
        ("something unrelated", "corporate_dystopia"),
    ],
)
def test_heuristic_director_maps_topics(topic, style):
    brief = d.HeuristicDirector().brief(topic, list_styles())
    assert brief.style == style
    assert brief.title and len(brief.title.split()) <= 3


def test_auto_mode_without_key_is_offline():
    assert isinstance(d.get_director("auto"), d.HeuristicDirector)


def test_gemini_mode_without_key_errors():
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        d.get_director("gemini")


def test_gemini_director_falls_back_on_error(tmp_path):
    from edit_engine.ai.gemini import GeminiClient

    def offline(*_):
        raise ConnectionError("offline")

    g = d.GeminiDirector(GeminiClient(None, {"analysis": "m"}, tmp_path, transport=offline, retries=0))
    brief = g.brief("Palantir", list_styles())
    assert brief.style == "corporate_dystopia"


def test_gemini_director_rejects_unknown_style(tmp_path):
    from edit_engine.ai.gemini import GeminiClient

    def wrong(*_):
        return '{"style": "vaporwave", "title": "X", "mood": "", "rationale": ""}', (1, 1)

    g = d.GeminiDirector(GeminiClient(None, {"analysis": "m"}, tmp_path, transport=wrong))
    assert g.brief("Shanghai skyline at night, China cinematic", list_styles()).style == "china_cinematic"

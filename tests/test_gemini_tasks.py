"""Task routing (a role's cheap tasks on a cheaper model), cache reuse across that move, and the flex tier."""

from __future__ import annotations

import json

import pytest
from pydantic import BaseModel

from edit_engine.ai.gemini import GeminiClient, GeminiUnavailable, parse_task_models, task_for


class PairVerdict(BaseModel):  # same class name as the judge's schema: routing goes by (role, schema name)
    winner: str


class DesignSet(BaseModel):
    designs: list[str]


MODELS = {"analysis": "flash", "director": "neon", "critic": "neon"}


def _client(tmp_path, transport=None, models=None, **kw):
    seen: list[str] = []

    def default(model, prompt, images, schema, temperature):
        seen.append(model)
        return json.dumps({"winner": "A"} if schema is PairVerdict else {"designs": ["x"]}), (10, 5)

    c = GeminiClient(api_key=None, models=models or dict(MODELS), cache_dir=tmp_path,
                     transport=transport or default, **kw)
    return c, seen


def test_routed_task_runs_on_its_default_role_model(tmp_path):
    c, seen = _client(tmp_path)
    c.generate("critic", "judge", PairVerdict)
    c.generate("director", "design", DesignSet)
    assert seen == ["flash", "neon"]
    assert c.usage.by_model == {"flash": 1, "neon": 1}
    assert task_for("critic", PairVerdict) == "judge"
    assert task_for("analysis", PairVerdict) is None  # only the role the task lives in


def test_task_override_wins(tmp_path):
    c, seen = _client(tmp_path, models={**MODELS, **parse_task_models("judge=hydrogen")})
    c.generate("critic", "judge", PairVerdict)
    assert seen == ["hydrogen"]


def test_answer_the_role_model_already_gave_is_reused(tmp_path):
    # Cached before the move (judge on the critic's model) ...
    before, _ = _client(tmp_path, models={**MODELS, "judge": "neon"})
    before.generate("critic", "judge", PairVerdict)
    # ... then the judge moves to flash: the old neon answer is served, no call.
    after, seen = _client(tmp_path)
    assert after.generate("critic", "judge", PairVerdict).winner == "A"
    assert seen == [] and after.usage.cache_hits == 1 and after.usage.calls == 0


def test_parse_task_models_rejects_unknown_task():
    assert parse_task_models(" judge=a , song_id=b ") == {"judge": "a", "song_id": "b"}
    assert parse_task_models("") == {}
    with pytest.raises(ValueError):
        parse_task_models("jduge=a")


def test_flex_failure_retries_same_model_at_standard_tier(tmp_path, monkeypatch):
    c = GeminiClient(api_key="k", models=dict(MODELS), cache_dir=tmp_path, flex_models={"neon"}, retries=0)
    calls: list[tuple[str, str | None]] = []

    class Busy(Exception):
        code = 429

    def fake(model, prompt, images, schema, temperature, media_low, timeout_ms=None, tier=None, **kw):
        calls.append((model, tier))
        if tier == "flex":
            raise Busy("RESOURCE_EXHAUSTED")
        return json.dumps({"designs": ["x"]}), (1, 1)

    monkeypatch.setattr(c, "_sdk_call", fake)
    assert c.generate("director", "design", DesignSet).designs == ["x"]
    assert calls == [("neon", "flex"), ("neon", None)]  # never a weaker model, never heuristics


def test_flex_only_for_listed_models(tmp_path, monkeypatch):
    c = GeminiClient(api_key="k", models=dict(MODELS), cache_dir=tmp_path, flex_models={"neon"}, retries=0)
    tiers: list[tuple[str, str | None]] = []

    def fake(model, prompt, images, schema, temperature, media_low, timeout_ms=None, tier=None, **kw):
        tiers.append((model, tier))
        return json.dumps({"winner": "A"} if schema is PairVerdict else {"designs": ["x"]}), (1, 1)

    monkeypatch.setattr(c, "_sdk_call", fake)
    c.generate("director", "design", DesignSet)
    c.generate("critic", "judge", PairVerdict)
    assert tiers == [("neon", "flex"), ("flash", None)]


def test_flex_then_standard_failure_still_raises(tmp_path, monkeypatch):
    c = GeminiClient(api_key="k", models=dict(MODELS), cache_dir=tmp_path, flex_models={"neon"}, retries=0)

    def fake(*a, **kw):
        raise ValueError("bad schema")

    monkeypatch.setattr(c, "_sdk_call", fake)
    with pytest.raises(GeminiUnavailable):
        c.generate("director", "design", DesignSet)

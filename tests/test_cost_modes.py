"""Cost modes (2026-11-28): low thinking except for designs, Flash drafts, and one judge-picked critique."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from pydantic import BaseModel

from edit_engine.ai.concepts import ConceptSet
from edit_engine.ai.design import DesignSet
from edit_engine.ai.gemini import GeminiClient
from edit_engine.ai.judge import RefComparison

MODELS = {"analysis": "flash", "director": "neon", "critic": "neon"}


class Bites(BaseModel):
    text: str


def _client(tmp_path, **kw) -> GeminiClient:
    return GeminiClient(api_key="k", models=dict(MODELS), cache_dir=tmp_path, retries=0, **kw)


def test_low_thinking_everywhere_but_designs(tmp_path):
    c = _client(tmp_path, low_thinking="LOW")
    assert c.thinking_for("director", Bites, "neon") == "LOW"
    assert c.thinking_for("director", ConceptSet, "neon") == "LOW"
    assert c.thinking_for("critic", Bites, "neon") == "LOW"
    assert c.thinking_for("director", DesignSet, "neon") is None  # a fresh design thinks fully
    assert c.thinking_for("critic", RefComparison, "neon") is None  # so does the critique's redesign
    assert c.thinking_for("analysis", Bites, "flash") is None  # routine tagging is left alone
    assert _client(tmp_path, low_thinking=None).thinking_for("director", Bites, "neon") is None


def test_rejected_thinking_level_retries_at_default(tmp_path, monkeypatch):
    c = _client(tmp_path, low_thinking="LOW")
    seen: list[str | None] = []

    def fake(model, prompt, images, schema, temperature, media_low, timeout_ms=None, tier=None, thinking=None):
        seen.append(thinking)
        if thinking:
            raise RuntimeError("400 INVALID_ARGUMENT. Thinking level LOW is not supported for this model.")
        return json.dumps({"text": "ok"}), (1, 1, 0)

    monkeypatch.setattr(c, "_sdk_call", fake)
    assert c.generate("director", "rate", Bites).text == "ok"
    assert seen == ["LOW", None]
    c.generate("director", "rate again", Bites)
    assert seen == ["LOW", None, None]  # remembered: no second rejected request


def test_flash_drafts_route_concepts_and_designs_only(tmp_path):
    c = _client(tmp_path)
    assert c.model_for("director", DesignSet) == "neon"  # default unchanged outside create
    c.models.update({"concepts": c.models["analysis"], "design": c.models["analysis"]})  # create(drafts="flash")
    assert c.model_for("director", DesignSet) == "flash"
    assert c.model_for("director", ConceptSet) == "flash"
    assert c.model_for("critic", RefComparison) == "neon"  # the redesign of the judge's pick stays on Neon
    assert c.model_for("director", Bites) == "neon"


def test_pick_best_knockout_keeps_incumbent_on_split(tmp_path, monkeypatch):
    from edit_engine import create as cr
    from edit_engine.ai import judge

    prefs = {("1", "2"): "B", ("2", "3"): "split"}  # 2 beats 1; 2 vs 3 splits -> 2 stays

    def fake(client, a: Path, b: Path, topic):
        return prefs[(a.stem, b.stem)], [SimpleNamespace(reason=f"{a.stem} vs {b.stem}"), None]

    monkeypatch.setattr(judge, "compare_both_orders", fake)
    built = [{"name": n, "video": tmp_path / f"{n}.mp4"} for n in ("1", "2", "3")]
    assert cr.pick_best(None, built, "t", tmp_path) == 1
    sel = json.loads((tmp_path / "selection.json").read_text())
    assert sel["picked"] == "2" and [m["winner"] for m in sel["matches"]] == ["B", "split"]


def test_pick_best_survives_judge_failure_and_single_candidate(tmp_path, monkeypatch):
    from edit_engine import create as cr
    from edit_engine.ai import judge

    def boom(*a, **kw):
        raise RuntimeError("judge down")

    monkeypatch.setattr(judge, "compare_both_orders", boom)
    built = [{"name": "a", "video": tmp_path / "a.mp4"}, {"name": "b", "video": tmp_path / "b.mp4"}]
    assert cr.pick_best(None, built, "t", tmp_path) == 0
    assert cr.pick_best(None, [{"name": "x", "video": None}, {"name": "y", "video": "y.mp4"}], "t", tmp_path) == 1

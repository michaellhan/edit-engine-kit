"""The Python EditPlan and the TS types must agree. The committed fixture is the shared reference:
this test checks fresh plans have exactly its key structure; remotion/src/plan.test.ts checks the TS side."""

import json
from pathlib import Path

from edit_engine.audio import select_window
from edit_engine.planner import plan_edit
from edit_engine.styles import load_style

FIXTURE = Path(__file__).parent / "fixtures" / "edit_plan.sample.json"


def key_paths(obj, prefix=""):
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "meta":  # free-form on the TS side
                out.add(f"{prefix}meta")
                continue
            out.add(prefix + k)
            out |= key_paths(v, f"{prefix}{k}.")
    elif isinstance(obj, list) and obj:
        out |= key_paths(obj[0], f"{prefix}[].")
    return out


def test_props_match_committed_fixture(music_analysis, segments):
    props = plan_edit(
        music_analysis, select_window(music_analysis), segments, load_style("corporate_dystopia"), topic="Palantir"
    ).to_props()
    fixture = json.loads(FIXTURE.read_text())
    assert key_paths(props) == key_paths(fixture)

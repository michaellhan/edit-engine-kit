import json
from pathlib import Path

from edit_engine import opening
from edit_engine.edl import EditPlan

SAMPLE = Path(__file__).parent / "fixtures" / "edit_plan.sample.json"


def plan(line=None, words=None):
    d = json.loads(SAMPLE.read_text())
    p = EditPlan.model_validate(d)
    texts = [p.texts[0].model_copy(update={"from_frame": words})] if words is not None else []

    class Fake:
        meta = p.meta.model_copy(update={"notes": []})

        def model_dump(self, **_):
            return {"fps": 30, "audio": {"mix": {"dialogue": [{"at_frame": line}] if line is not None else []}},
                    "texts": [{"from_frame": t.from_frame} for t in texts]}
    return Fake()


def test_a_late_line_or_no_words_is_flagged():
    assert opening.note(plan(line=0, words=5)) is None
    assert opening.note(plan(words=0)) is None  # no speech at all, but the words are there
    assert "starts at 6.9 s" in opening.note(plan(line=207, words=207))
    assert "come at 2.0 s" in opening.note(plan(line=0, words=60))
    assert "never come" in opening.note(plan())


def test_warn_adds_the_note_and_prints_it(capsys):
    p = plan(line=207, words=207)
    opening.warn(p)
    assert p.meta.notes and "HOOK: the first line starts" in capsys.readouterr().out


def test_real_plans_dump_the_way_starts_reads_them():
    p = EditPlan.model_validate(json.loads(SAMPLE.read_text()))
    d = json.loads(p.model_dump_json())
    assert opening.starts(d) == opening.starts(p.model_dump(include={"fps": True, "audio": {"mix"}, "texts": True}))


def test_an_edit_opens_as_its_latest_plan_says(tmp_path, monkeypatch):
    for stamp, at in (("20261201-010101", 200), ("20261202-010101", 0)):
        d = tmp_path / "work" / "jobs" / f"{stamp}-story-ali-foreman"
        d.mkdir(parents=True)
        (d / "plan.json").write_text(json.dumps({"fps": 30, "audio": {"mix": {"dialogue": [{"at_frame": at}]}}, "texts": []}))
    monkeypatch.setattr(opening, "ROOT", tmp_path)
    opening._plans.cache_clear()
    assert opening.of_edit("ali-foreman") == "line first"
    assert opening.of_edit("nobody") is None
    opening._plans.cache_clear()

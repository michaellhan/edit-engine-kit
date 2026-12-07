from edit_engine import newcap, sitebacklog


def test_cap_blocks_only_new_renders_past_the_limit(monkeypatch):
    for k in ("EDIT_ENGINE_NEWCAP", "EDIT_ENGINE_QUEUE_ID", "EDIT_ENGINE_ASK", "EDIT_ENGINE_ON_MINI"):
        monkeypatch.delenv(k, raising=False)
    assert newcap.blocked("story", ["story", "s.json"], 25, 10)
    assert newcap.blocked("story", ["story", "s.json"], 19, 30) is None  # New nearly empty: no cap
    assert newcap.blocked("story", ["story", "s.json"], 25, 9) is None
    assert newcap.blocked("story", ["story", "s.json", "--plan-only"], 99, 99) is None
    assert newcap.blocked("rerender", ["rerender", "j"], 99, 99) is None
    monkeypatch.setenv("EDIT_ENGINE_ASK", "redo the song")
    assert newcap.blocked("story", ["story", "s.json"], 99, 99) is None


def test_plan_cut_drops_old_and_keeps_best_per_category():
    edits = [
        {"id": "old-one", "cat": "film", "made_at": "2026-12-01T10:00"},
        {"id": "a-switch-up", "cat": "film", "made_at": "2026-12-03T10:00"},
        {"id": "b-plain", "cat": "film", "made_at": "2026-12-03T11:00"},
        {"id": "c-pick", "cat": "film", "made_at": "2026-12-02T10:00", "pick": 1},
        {"id": "rated-x", "cat": "film", "made_at": "2026-12-03T10:00"},
    ]
    owner = {"rated-x": {"r": "no"}, "x-switch-up": {"r": "love"}, "y-switch-up": {"r": "love"}}
    kept, out = sitebacklog.plan_cut(edits, owner, "2026-12-02", 2)
    assert [e["id"] for e in kept] == ["c-pick", "a-switch-up"]
    assert {e["id"] for e, _ in out} == {"old-one", "b-plain"}

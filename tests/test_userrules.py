"""Standing rules: a note line marked for all edits becomes a rule every creative prompt and CLAUDE.md carry."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from edit_engine import userrules as u
from edit_engine.ai.gemini import GeminiClient
from edit_engine.userrules import END, START


def _site(root: Path, notes: dict[str, str]) -> None:
    fb = root / "work" / "feedback"
    fb.mkdir(parents=True, exist_ok=True)
    (fb / "site_edits_ratings.json").write_text(json.dumps(
        {"ratings": {k: {"r": "no", "note": v, "t": "2026-11-29T10:47:36Z"} for k, v in notes.items()}}))


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "CLAUDE.md").write_text(f"# x\nrules:\n{START}\n(none yet)\n{END}\nafter\n")
    return root


def test_marked_lines_only_take_points_meant_for_every_edit():
    note = ("song doesnt fit exactly zooming is bit weird just feels overzoomed (this applies all edits )\n\n"
            "can start music at very start (this also applies to all)\n"
            "cant see wemby face in half these clips\n"
            "all eyes on us caption font sucks\n"
            "every clip is the same one\n"
            "from now on no outro captions")
    got = u.marked_lines(note)
    assert got == ["song doesnt fit exactly zooming is bit weird just feels overzoomed (this applies all edits )",
                   "can start music at very start (this also applies to all)",
                   "from now on no outro captions"]
    assert u.plain(got[1]) == "Can start music at very start"
    assert u.plain("keep the (wide) shots (for every edit)") == "Keep the (wide) shots"
    for s in ["do this for every edit", "same for all of them", "apply this to every video", "in future edits keep it short",
              "this applies in general", "too zoomed (for al edits)", "intro cut off fix for all cips never do this",
              "FOR ALL CLIPS: TOO MUCH BRITISH DRILL"]:
        assert u.MARK.search(s), s
    for s in ["the al pacino scene", "all clips of him are dark"]:  # a name, or a remark about this edit's clips
        assert not u.MARK.search(s), s


def test_sync_adds_updates_and_retires(tmp_path):
    root, path = _root(tmp_path), tmp_path / "rules.json"
    _site(root, {"bond": "zoom less (this applies all edits)\nsong is wrong", "wemby": "more zoomed out please"})
    review = root / "output" / "avant"
    review.mkdir(parents=True)
    (review / "ratings.json").write_text(json.dumps({"folder": "avant", "ratings": {
        "x.mp4": {"r": "ok", "note": "no watermarks for any edit", "t": "2026-11-28T10:00:00Z"}}}))

    changed = u.sync(fetch=False, root=root, path=path, quiet=True)
    assert {r["statement"] for r in changed} == {"Zoom less", "No watermarks for any edit"}
    data = u.load(path)
    assert {r["source"] for r in data["rules"]} == {"site", "review:avant"}

    # curated, then the user edits the same line: the rule follows the new words and asks for a fresh look
    zoom = next(r for r in data["rules"] if r["item"] == "bond")
    zoom.update(statement="Don't over-zoom; keep faces centred.", curated=True)
    u.save(data, path)
    _site(root, {"bond": "zoom less please (this applies all edits)\nsong is wrong", "wemby": "more zoomed out please"})
    u.sync(fetch=False, root=root, path=path, quiet=True)
    zoom = next(r for r in u.load(path)["rules"] if r["item"] == "bond")
    assert zoom["quote"] == "zoom less please (this applies all edits)"
    assert zoom["statement"] == "Don't over-zoom; keep faces centred." and zoom["review"] is True
    assert len(u.active(u.load(path))) == 2

    # the marked line is gone from the note: the rule retires (kept, out of the prompts)
    _site(root, {"bond": "song is wrong", "wemby": "more zoomed out please"})
    u.sync(fetch=False, root=root, path=path, quiet=True)
    data = u.load(path)
    assert [r["status"] for r in data["rules"] if r["item"] == "bond"] == ["retired"]
    assert [r["statement"] for r in u.active(data)] == ["No watermarks for any edit"]

    # docs and the CLAUDE.md block follow; text outside the markers is untouched
    claude = (root / "CLAUDE.md").read_text()
    assert "No watermarks for any edit" in claude and "Zoom less" not in claude.split(START)[1].split(END)[0]
    assert claude.startswith("# x\nrules:\n") and claude.endswith(f"{END}\nafter\n")
    assert "## Retired" in (root / "docs" / "USER_RULES.md").read_text()


class Out(BaseModel):
    ok: bool = True


def test_every_director_and_critic_prompt_carries_the_rules(tmp_path, monkeypatch):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"rules": [
        {"id": "zoom", "statement": "Don't over-zoom.", "quote": "overzoomed (this applies all edits)", "item": "bond",
         "status": "active", "curated": True},
        {"id": "old", "statement": "Retired thing.", "status": "retired"}]}))
    monkeypatch.setenv("EDIT_ENGINE_USER_RULES", str(path))
    seen: list[tuple[str, str]] = []

    def fake(model, prompt, images, schema, temperature):
        seen.append((model, prompt))
        return Out().model_dump_json(), (10, 2)

    cl = GeminiClient(None, {"analysis": "f", "director": "d", "critic": "c"}, tmp_path / "gem", transport=fake)
    cl.generate("director", "design it", Out)
    cl.generate("critic", "judge it", Out)
    cl.generate("analysis", "tag it", Out)
    cl.generate("director", "translate it", Out, rules=False)
    by = {p.split("\n")[0]: p for _, p in seen}
    for k in ("design it", "judge it"):
        assert "Don't over-zoom." in by[k] and "overzoomed (this applies all edits)" in by[k]
        assert "Retired thing." not in by[k]
    assert by["tag it"] == "tag it" and by["translate it"] == "translate it"
    assert u.with_rules(by["design it"]) == by["design it"]  # appended once


def test_off_means_no_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("EDIT_ENGINE_USER_RULES", "off")
    assert u.with_rules("p") == "p"
    assert u.sync(fetch=False, root=tmp_path) == []

"""ratedguard: a whole job never writes over a render the user rated on the site, unless a rerender was asked for.

All synthetic: a temp output/, ratings snapshot, New page index and gallery lineup; no real renders or site calls.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from edit_engine import queuerunner, ratedguard, remotejob, sitegallery

NAME = "farage-youre-not-laughing-now"
SPEC = f"assets/farage/story/{NAME}.json"


@pytest.fixture
def site(tmp_path, monkeypatch):
    """tmp_path as a repo: output/, a story spec named like an edit rated "ok" on 11-29, and the site's files."""
    for var in (ratedguard.ASK_ENV, ratedguard.QID_ENV, ratedguard.OVERRIDE_ENV, "EDIT_ENGINE_ON_MINI",
                "EDIT_ENGINE_STANDALONE"):
        monkeypatch.delenv(var, raising=False)
    out = tmp_path / "output"
    out.mkdir()
    spec = tmp_path / SPEC
    spec.parent.mkdir(parents=True)
    spec.write_text(json.dumps({"name": NAME, "story": []}))
    fb = tmp_path / "feedback"
    fb.mkdir()
    s = type("Site", (), {})()
    s.root, s.out, s.spec = tmp_path, out, spec
    s.ratings = fb / "site_edits_ratings.json"
    s.index = fb / "site_new_index.json"
    s.lineup = tmp_path / "site_edits.json"
    s.rate = lambda data: s.ratings.write_text(json.dumps(data))
    s.rate({"ratings": {NAME: {"r": "ok", "note": "", "d": "a20f4c07a0a2bcde", "t": "2026-11-29T19:57:15.723Z"}}})
    s.index.write_text(json.dumps({NAME: f"farage/{NAME}.mp4"}))
    s.lineup.write_text(json.dumps({"top": [], "contestants": []}))

    def check(cmd, argv):
        return ratedguard.check(cmd, argv, output=out, ratings_path=s.ratings, new_index=s.index, lineup=s.lineup,
                                cwd=tmp_path)

    s.check = check
    return s


def render(path: Path, data: bytes = b"rated render") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_the_farage_incident_stops_before_anything_runs(site, capsys):
    rated = render(site.out / "farage" / f"{NAME}.mp4")
    with pytest.raises(SystemExit) as e:
        site.check("story", ["story", SPEC, "--final"])
    assert e.value.code == ratedguard.EX_RATED == 65
    err = capsys.readouterr().err
    assert "STOPPED" in err and "Nothing ran" in err
    assert f"output/farage/{NAME}.mp4 (here) is the edit '{NAME}', rated \"ok\" on 2026-11-29" in err
    assert f'"{NAME}-2"' in err and "EDIT_ENGINE_ASK" in err and ratedguard.OVERRIDE_ENV in err
    assert rated.read_bytes() == b"rated render"


def test_through_maybe_run_remote_before_the_queue_and_the_mini(site, monkeypatch):
    """The real entry point: it stops before queuetrack.track (which would set EDIT_ENGINE_QUEUE_ID for a spec that
    already has a render) and before anything goes to the mini."""
    render(site.out / "farage" / f"{NAME}.mp4")
    monkeypatch.setenv("EDIT_ENGINE_OUTPUT_DIR", str(site.out))
    monkeypatch.setattr(sitegallery, "RATINGS", site.ratings)
    monkeypatch.setattr(sitegallery, "NEW_INDEX", site.index)
    monkeypatch.setattr(sitegallery, "LINEUP", site.lineup)
    monkeypatch.chdir(site.root)
    import edit_engine.queuetrack as qt

    monkeypatch.setattr(qt, "track", lambda *a: (_ for _ in ()).throw(AssertionError("reached the rerender queue")))
    monkeypatch.setattr(remotejob, "run_remote", lambda *a: (_ for _ in ()).throw(AssertionError("went to the mini")))
    with pytest.raises(SystemExit) as e:
        remotejob.maybe_run_remote(["story", SPEC, "--final"])
    assert e.value.code == 65
    assert os.environ.get(ratedguard.QID_ENV) is None
    with pytest.raises(SystemExit) as e:  # mog's module form: no command word in argv
        remotejob.maybe_run_remote([SPEC, "--final"], module="edit_engine.mog")
    assert e.value.code == 65


@pytest.mark.parametrize("var,val,why", [
    (ratedguard.ASK_ENV, "make the captions bigger", "a rerender the user asked for"),
    (ratedguard.QID_ENV, "q0042", "a rerender queue item"),
    (ratedguard.OVERRIDE_ENV, "1", f"{ratedguard.OVERRIDE_ENV}=1"),
])
def test_asked_for_rerenders_write_over_it_and_say_so(site, monkeypatch, capsys, var, val, why):
    render(site.out / "farage" / f"{NAME}.mp4")
    monkeypatch.setenv(var, val)
    hits = site.check("story", ["story", SPEC, "--final"])
    assert [h.eid for h in hits] == [NAME]
    err = capsys.readouterr().err
    assert f"writing over the rated edit '{NAME}'" in err and why in err


def test_rerender_and_finalize_are_not_checked(site):
    render(site.out / "farage" / f"{NAME}.mp4")
    for cmd in ("rerender", "finalize"):
        assert site.check(cmd, [cmd, f"work/jobs/20261202-010101-story-{NAME}", SPEC]) == []


def test_no_render_runs_and_the_mini_are_not_checked(site, monkeypatch):
    render(site.out / "farage" / f"{NAME}.mp4")
    assert site.check("story", ["story", SPEC, "--final", "--plan-only"]) == []
    assert site.check("story", ["story", SPEC, "--help"]) == []
    monkeypatch.setenv("EDIT_ENGINE_ON_MINI", "1")
    assert site.check("story", ["story", SPEC, "--final"]) == []


def test_unrated_renders_and_rated_names_with_nothing_there_go_ahead(site):
    assert site.check("story", ["story", SPEC, "--final"]) == []  # rated id, but no render at that path to lose
    render(site.out / "farage" / f"{NAME}.mp4")
    site.rate({"ratings": {"some-other-edit": {"r": "love"}}})
    assert site.check("story", ["story", SPEC, "--final"]) == []  # a render there, never rated: a 2nd version is fine


def test_an_empty_rating_does_not_count_but_a_note_alone_does(site):
    render(site.out / "farage" / f"{NAME}.mp4")
    site.rate({"ratings": {NAME: {"r": "", "note": ""}}})
    assert site.check("story", ["story", SPEC, "--final"]) == []
    site.rate({"ratings": {NAME: {"r": "", "note": "wrong song"}}})
    with pytest.raises(SystemExit):
        site.check("story", ["story", SPEC, "--final"])


def test_any_browsers_rating_counts(site):
    """The 11-29 "ok" came from a browser not listed in ~/.edits/devices; a stranger's rating only costs a name."""
    render(site.out / "farage" / f"{NAME}.mp4")
    site.rate({"ratings": {}, "byDevice": {"someone-else": {NAME: {"r": "no", "t": "2026-11-30T00:00:00Z"}}}})
    with pytest.raises(SystemExit):
        site.check("story", ["story", SPEC, "--final"])


def test_a_render_renderclean_moved_to_the_mini_still_counts(site, capsys):
    """Moved renders are gone here but sit at the same path on the mini, where the job would write over them."""
    manifest = site.out / ".offloaded" / "macbook.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"host": "macbook", "files": [{"rel": f"farage/{NAME}.mp4", "bytes": 1}]}))
    with pytest.raises(SystemExit):
        site.check("story", ["story", SPEC, "--final"])
    assert "on the mini (renderclean moved it)" in capsys.readouterr().err


def test_a_rated_preview_is_guarded_too(site):
    render(site.out / "unreviewed" / f"{NAME}-preview.mp4")  # its site id is NAME too (-preview dropped)
    with pytest.raises(SystemExit):
        site.check("story", ["story", SPEC])
    # the --final of that preview writes a different file: nothing is overwritten, it goes ahead
    assert site.check("story", ["story", SPEC, "--final"]) == []


def test_mog_and_treatment_paths(site):
    render(site.out / "farage" / f"{NAME}.mp4")
    with pytest.raises(SystemExit):
        site.check("mog", [SPEC, "--final", "--scale", "0.5"])
    tspec = site.root / "assets" / "farage" / "treatment" / "chant.json"
    tspec.parent.mkdir(parents=True)
    tspec.write_text(json.dumps({"name": "farage-chant"}))
    targs = ["assets/farage/treatment/chant.json", "--animatic"]  # --animatic still renders
    assert site.check("treatment", targs) == []
    render(site.out / "studio" / "farage-chant.mp4")
    site.rate({"ratings": {"farage-chant": {"r": "love"}}})
    with pytest.raises(SystemExit):
        site.check("treatment", targs)


def test_remake_final_and_its_name_label(site, capsys):
    proj = site.root / "assets" / "oppenheimer"
    proj.mkdir(parents=True)
    (proj / "remake.json").write_text(json.dumps({"intro": {"path": "intro.mp4"}}))  # template: rumbling (default)
    render(site.out / "oppenheimer" / "oppenheimer-sahara-rumbling.mp4")
    site.rate({"ratings": {"oppenheimer-sahara-rumbling": {"r": "ok"}}})
    assert site.check("remake", ["remake", "assets/oppenheimer", "--name", "sahara"]) == []  # preview: timestamped
    with pytest.raises(SystemExit):
        site.check("remake", ["remake", "--scale", "1", "assets/oppenheimer", "--final", "--name", "sahara"])
    assert "--name LABEL" in capsys.readouterr().err
    assert site.check("remake", ["remake", "assets/oppenheimer", "--final", "--name", "dunes"]) == []


def test_ids_from_the_index_and_lineup_and_copies(site):
    """The site id isn't always the file's stem: gallery lineup ids are their own, and the New page lists one copy."""
    spec2 = site.root / "assets" / "alpoge" / "story" / "words.json"
    spec2.parent.mkdir(parents=True)
    spec2.write_text(json.dumps({"name": "alpoge-words-become-face-tao-riemann"}))
    args = ["story", "assets/alpoge/story/words.json", "--final"]
    dest = render(site.out / "alpoge" / "alpoge-words-become-face-tao-riemann.mp4", b"lineup source")
    site.lineup.write_text(json.dumps({"top": [{"id": "alpoge-words-become-face",
                                                "src": "alpoge/alpoge-words-become-face-tao-riemann.mp4"}]}))
    site.rate({"ratings": {"alpoge-words-become-face": {"r": "love"}}})
    with pytest.raises(SystemExit):
        site.check("story", args)
    # a copy (same size + whole-second mtime) elsewhere in output/ is what the New page indexed, under its own id
    site.lineup.write_text(json.dumps({"top": []}))
    copy = render(site.out / "new" / "words-final.mp4", b"lineup source")
    os.utime(copy, (dest.stat().st_atime, dest.stat().st_mtime))
    site.index.write_text(json.dumps({"words-final": "new/words-final.mp4"}))
    site.rate({"ratings": {"words-final": {"r": "ok"}}})
    with pytest.raises(SystemExit):
        site.check("story", args)


def test_the_suggested_name_is_free(site, capsys):
    render(site.out / "farage" / f"{NAME}.mp4")
    render(site.out / "farage" / f"{NAME}-2.mp4")  # taken by a render
    site.rate({"ratings": {NAME: {"r": "ok"}, f"{NAME}-3": {"r": "no"}}})  # taken by a rating
    site.index.write_text(json.dumps({f"{NAME}-4": f"unreviewed/{NAME}-4-preview.mp4"}))  # on the New page
    with pytest.raises(SystemExit):
        site.check("story", ["story", SPEC, "--final"])
    assert f'"{NAME}-5"' in capsys.readouterr().err


def test_a_broken_check_never_stops_the_job(site, monkeypatch, capsys):
    render(site.out / "farage" / f"{NAME}.mp4")
    monkeypatch.setattr(ratedguard, "find_hits", lambda *a: 1 / 0)
    assert site.check("story", ["story", SPEC, "--final"]) == []
    assert "couldn't check for rated renders" in capsys.readouterr().err
    site.ratings.write_text("{not json")
    assert site.check("story", ["story", SPEC, "--final"]) == []  # unreadable ratings: nothing known to be rated


def test_queue_runner_jobs_carry_their_item_id():
    """The queue runner's job is the asked-for rerender of its item: ratedguard lets it replace the rated render."""
    assert queuerunner._job_env("q0042")["EDIT_ENGINE_QUEUE_ID"] == "q0042"
    assert queuerunner._job_env("q0042")["EDIT_ENGINE_QUEUE_TRACK"] == "off"

"""A standalone copy (kit/export.py: KIT.json at its root, a friend's machine) runs every job locally and never
contacts the Mac mini, the edits site or the rerender queue."""

from __future__ import annotations

import pytest

from edit_engine import config, queuetrack, remote, remotejob, sitegallery, userrules


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.delenv("EDIT_ENGINE_STANDALONE", raising=False)
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    return tmp_path


def test_marker_file_switches_standalone_on(root):
    assert not config.standalone()
    (root / "KIT.json").write_text("{}")
    assert config.standalone()


def test_env_forces_standalone(root, monkeypatch):
    monkeypatch.setenv("EDIT_ENGINE_STANDALONE", "1")
    assert config.standalone()


def test_no_mini_by_default_in_a_standalone_copy(root):
    assert remote.hosts({}) == ["mini-lan", "mini"]  # this setup: the Mac mini first
    (root / "KIT.json").write_text("{}")
    assert remote.hosts({}) == []
    assert remote.hosts({"EDIT_ENGINE_REMOTE": "devbox"}) == ["devbox"]  # an explicit host still counts


def test_whole_jobs_run_here_without_site_or_queue(root, monkeypatch):
    (root / "KIT.json").write_text("{}")

    def boom(*a, **k):
        raise AssertionError("a standalone copy must not touch the site, the queue or the mini")

    monkeypatch.setattr(userrules, "refresh", boom)
    monkeypatch.setattr(queuetrack, "track", boom)
    monkeypatch.setattr(remotejob, "run_remote", boom)
    monkeypatch.setattr(remotejob, "_restore_here", boom)
    assert remotejob.maybe_run_remote(["create", "assets/x", "--topic", "t"]) is None
    assert remotejob.maybe_run_remote(["x.json"], module="edit_engine.mog") is None


def test_rules_sync_never_pulls_the_site(root, monkeypatch):
    (root / "KIT.json").write_text("{}")
    monkeypatch.setattr(sitegallery, "pull", lambda: (_ for _ in ()).throw(AssertionError("pulled the site")))
    userrules._pull_site(root, quiet=True)

"""Whole jobs never write over a render the user has rated on michael-han.com/edits, unless a rerender was asked for.

2026-12-02: Political's batch W story used the spec name `farage-youre-not-laughing-now`, already the name of an
11-29 edit the user had rated "ok". Its `story --final` wrote output/farage/farage-youre-not-laughing-now.mp4 over the
rated render (only the New page's 540x960 web copy survived, in the website repo's history), and the New page then
showed the new edit under the old rated id. Rated edits are the user's feedback record: a lost rated version is gone.

check() runs first in every whole job (remotejob.maybe_run_remote: before the rerender queue, the upload to the mini
and any render). For story / mog / treatment / remake it names the files the job will write in output/, the way those
modules name them (planned_outputs):

    story, mog    --final: <project>/<spec name>.mp4      preview: unreviewed/<spec name>-preview.mp4
    treatment     studio/<spec name>.mp4
    remake        --final: <project>/<project>-<label>-<template>.mp4   (its previews carry the time: always new)

When one of those files holds a render (here, or moved to the mini by renderclean: output/.offloaded/macbook.json) and
its site id (sitegallery._new_id of its path, or a New page / gallery entry pointing at it or at a copy of it) has a
verdict or a note in work/feedback/site_edits_ratings.json, the job stops before anything runs (exit 65) and says
which edit, its rating, and a free name to use. Any browser's rating counts (the 11-29 "ok" came from a browser not in
~/.edits/devices); a false stop only costs a new name.

Asked-for rerenders write over it, and say so:
- EDIT_ENGINE_QUEUE_ID set when the job starts (a rerender queue item; the queue runner sets it for its jobs);
- EDIT_ENGINE_ASK set (the user's words: a rerender asked for in a Claude session, queuetrack.py);
- `rerender` / `finalize` (never checked: they name the job they redo);
- EDIT_ENGINE_OVERWRITE_RATED=1 (anything else that really must replace it).
Not checked on the mini (the MacBook checked before sending the job; env vars don't travel there).
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

OVERRIDE_ENV = "EDIT_ENGINE_OVERWRITE_RATED"
ASK_ENV = "EDIT_ENGINE_ASK"  # queuetrack's names
QID_ENV = "EDIT_ENGINE_QUEUE_ID"
EX_RATED = 65  # EX_DATAERR: the job's output name is taken. Not 75 (EX_TEMPFAIL): waiting and retrying won't help
CHECKED = frozenset({"story", "mog", "treatment", "remake", "meme"})
NO_RENDER = frozenset({"--plan-only", "--no-render", "-h", "--help"})  # treatment --animatic still renders
VALUE_OPTS = frozenset({"--spec", "--scale", "--name"})  # remake's options that take a value


@dataclass
class Planned:
    path: Path  # a file the job will write
    name: str  # the name to change for a new edit
    how: str  # where that name is set, for the message
    rename: object = None  # name -> the path a job with that name would write (to suggest a free one)


@dataclass
class Hit:
    planned: Planned
    rel: str  # under output/
    eid: str  # the site id that is rated
    rating: dict
    where: str  # "here" or "on the mini (renderclean)"


def _say(msg: str) -> None:
    print(f"edit-engine: {msg}", file=sys.stderr, flush=True)


def _opt(argv: list[str], name: str) -> str | None:
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


def _spec_name(spec: Path) -> str | None:
    try:
        name = json.loads(spec.read_text()).get("name")
    except (OSError, ValueError, AttributeError):
        return None
    return name if isinstance(name, str) and name else None


def _template_name(spec: Path) -> str | None:
    """remake's tpl.name: the template JSON's "name" (remake.load_template, without importing remake)."""
    try:
        name = json.loads(spec.read_text()).get("template", "rumbling")
    except (OSError, ValueError, AttributeError):
        return None
    f = resources.files("edit_engine") / "templates" / f"{name}.json"
    if not f.is_file():
        f = Path(name)
    try:
        return json.loads(f.read_text()).get("name") or None
    except (OSError, ValueError, AttributeError):
        return None


def planned_outputs(cmd: str | None, argv: list[str], output: Path, cwd: Path | None = None) -> list[Planned]:
    """The files in output/ this whole job will write under a fixed name (none for plan-only runs or other commands).
    Mirrors story.story / mog.run / treatment.treatment / remake.remake; a spec it can't read gives none (the job
    itself then fails on it)."""
    if cmd not in CHECKED or any(a in NO_RENDER for a in argv):
        return []
    cwd = cwd or Path.cwd()
    final = "--final" in argv
    if cmd == "remake":
        rest = argv[argv.index("remake") + 1:] if "remake" in argv else list(argv)
        project_arg, skip = None, False
        for a in rest:
            if skip:
                skip = False
            elif a in VALUE_OPTS:
                skip = True
            elif not a.startswith("-"):
                project_arg = a
                break
        if not final or not project_arg:
            return []
        project = Path(project_arg)
        spec_arg = _opt(rest, "--spec")
        spec_path = Path(spec_arg) if spec_arg else project / "remake.json"
        tpl = _template_name(spec_path if spec_path.is_absolute() else cwd / spec_path)
        if not tpl:
            return []
        label = _opt(rest, "--name") or (spec_path.stem if spec_arg else "remake")

        def remake_dest(lb: str) -> Path:
            return output / project.name / f"{project.name}-{lb}-{tpl}.mp4"

        return [Planned(remake_dest(label), label, "--name LABEL", remake_dest)]
    spec_arg = next((a for a in argv if a.endswith(".json") and not a.startswith("-")), None)
    if not spec_arg:
        return []
    spec = Path(spec_arg)
    name = _spec_name(spec if spec.is_absolute() else cwd / spec)
    if not name:
        return []
    how = 'the spec\'s "name"'
    if cmd == "treatment":
        def treatment_dest(n: str) -> Path:
            return output / "studio" / f"{n}.mp4"

        return [Planned(treatment_dest(name), name, how, treatment_dest)]
    project = spec.parent.parent if spec.parent.name == "story" else spec.parent  # story.story / mog.run

    def story_dest(n: str) -> Path:
        return output / project.name / f"{n}.mp4" if final else output / "unreviewed" / f"{n}-preview.mp4"

    return [Planned(story_dest(name), name, how, story_dest)]


def site_ratings(path: Path) -> dict[str, dict]:
    """{site id: rating} with a verdict or a note, from every browser (newest per id)."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    out: dict[str, dict] = {}

    def add(k: str, v: object) -> None:
        if isinstance(v, dict) and (v.get("r") or str(v.get("note") or "").strip()):
            if k not in out or str(v.get("t", "")) > str(out[k].get("t", "")):
                out[k] = v

    for k, v in (data.get("ratings") or {}).items():
        add(k, v)
    for per in (data.get("byDevice") or {}).values():
        for k, v in (per or {}).items() if isinstance(per, dict) else ():
            add(k, v)
    return out


def site_index(new_index: Path, lineup: Path) -> dict[str, str]:
    """{site id: path under output/}: the New page's index and the gallery lineup (whose ids aren't always the stem)."""
    out: dict[str, str] = {}
    try:
        data = json.loads(lineup.read_text())
        out.update({e["id"]: e["src"] for e in data.get("top", []) + data.get("contestants", [])})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        out.update({k: v for k, v in json.loads(new_index.read_text()).items() if isinstance(v, str)})
    except (OSError, ValueError, AttributeError):
        pass
    return out


def _ident(p: Path) -> tuple[int, int] | None:
    """pendingpage._ino: size + whole-second mtime, shared by a render's copies in output/."""
    try:
        st = p.stat()
    except OSError:
        return None
    return st.st_size, int(st.st_mtime)


def _moved(output: Path) -> set[str]:
    try:
        from .renderclean import read_manifest
    except ImportError:
        return set()
    return set(read_manifest(output))


def find_hits(planned: list[Planned], output: Path, ratings: dict[str, dict], index: dict[str, str],
              moved: set[str]) -> list[Hit]:
    from .sitegallery import _new_id

    hits = []
    for pl in planned:
        try:
            rel = pl.path.relative_to(output).as_posix()
        except ValueError:
            continue
        here = pl.path.is_file()
        if not here and rel not in moved:
            continue  # nothing there to lose
        ids = [_new_id(rel)] + [eid for eid, src in index.items() if src == rel]
        ident = _ident(pl.path) if here else None
        if ident:
            ids += [eid for eid, src in index.items() if src != rel and _ident(output / src) == ident]
        eid = next((i for i in ids if i in ratings), None)
        if eid:
            hits.append(Hit(pl, rel, eid, ratings[eid], "here" if here else "on the mini (renderclean moved it)"))
    return hits


def free_name(pl: Planned, output: Path, ratings: dict[str, dict], index: dict[str, str], moved: set[str]) -> str:
    """The first of NAME-2, NAME-3... that no render, site id or rating uses."""
    from .sitegallery import _new_id

    if pl.rename is None:
        return f"{pl.name}-2"
    for n in range(2, 100):
        cand = f"{pl.name}-{n}"
        p = pl.rename(cand)
        try:
            rel = p.relative_to(output).as_posix()
        except ValueError:
            return cand
        eid = _new_id(rel)
        if not p.exists() and rel not in moved and eid not in ratings and eid not in index:
            return cand
    return f"{pl.name}-new"


def _why_allowed(cmd: str | None) -> str | None:
    if os.environ.get(OVERRIDE_ENV, "").strip().lower() in ("1", "yes", "true", "on"):
        return f"{OVERRIDE_ENV}=1"
    if os.environ.get(QID_ENV, "").strip():
        return f"{QID_ENV}={os.environ[QID_ENV].strip()} (a rerender queue item)"
    if os.environ.get(ASK_ENV, "").strip():
        return f"{ASK_ENV} is set (a rerender the user asked for)"
    return None


def _rating_text(r: dict) -> str:
    verdict = f'rated "{r["r"]}"' if r.get("r") else "with a note"
    when = str(r.get("t", ""))[:10]
    return verdict + (f" on {when}" if when else "")


def check(cmd: str | None, argv: list[str], *, output: Path | None = None, ratings_path: Path | None = None,
          new_index: Path | None = None, lineup: Path | None = None, cwd: Path | None = None) -> list[Hit]:
    """Stop this whole job (SystemExit 65) when it would write over a rated render, unless asked for. Returns the
    rated renders it will replace (empty when none, or when the job doesn't render under a fixed name)."""
    if cmd not in CHECKED or os.environ.get("EDIT_ENGINE_ON_MINI") == "1":
        return []
    try:
        from . import sitegallery
        from .config import get_settings

        output = output or get_settings().output_dir
        planned = planned_outputs(cmd, argv, output, cwd)
        if not planned:
            return []
        ratings = site_ratings(ratings_path or sitegallery.RATINGS)
        if not ratings:
            return []
        index = site_index(new_index or sitegallery.NEW_INDEX, lineup or sitegallery.LINEUP)
        moved = _moved(output)
        hits = find_hits(planned, output, ratings, index, moved)
    except Exception as exc:  # noqa: BLE001 - a broken check must not stop every job overnight; it says so loudly
        _say(f"WARNING: couldn't check for rated renders this job would replace ({exc!r}); going on")
        return []
    if not hits:
        return []
    why = _why_allowed(cmd)
    if why:
        for h in hits:
            _say(f"writing over the rated edit '{h.eid}' ({_rating_text(h.rating)}) at output/{h.rel}: {why}")
        return hits
    lines = ["STOPPED: this job would write over an edit the user rated on michael-han.com/edits. Nothing ran."]
    for h in hits:
        lines.append(f"  output/{h.rel} ({h.where}) is the edit '{h.eid}', {_rating_text(h.rating)}"
                     + (f': "{h.rating["note"].strip()[:120]}"' if str(h.rating.get("note") or "").strip() else ""))
    pl = hits[0].planned
    lines += [
        "  Rated edits are the user's feedback record; writing over one loses the rated version for good.",
        f"  A new edit: give it a new name ({pl.how}), e.g. \"{free_name(pl, output, ratings, index, moved)}\", "
        "and run it again.",
        f"  A rerender the user asked for: run it with {ASK_ENV}=\"<their words>\" (or {OVERRIDE_ENV}=1).",
        f"  (exit {EX_RATED}; edit_engine/ratedguard.py)",
    ]
    _say("\n".join(lines))
    raise SystemExit(EX_RATED)

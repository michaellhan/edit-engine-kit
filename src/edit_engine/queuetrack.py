"""Rerenders the user asks for in a Claude session show on the rerender queue too (michael-han.com/edits/queue/).

The user (2026-11-29): "for the rerender queue should include the ones queued here by claude by me in claude not
just ones i do from the site". So a rerender started from a session puts itself on the queue page:

- Automatically. Every whole job goes through `remotejob.maybe_run_remote`, which calls track(). A job that renders
  an edit again (`rerender`, `finalize`, or a story / mog / treatment / remake whose spec already has a render in
  output/: a second preview, the `--final` of a preview; a first render is a new edit) adds an item marked "asked in Claude", already Working and claimed by this job (`job`, so the
  queue runner never starts it a second time). When the job ends its new render goes up on the page (Finished,
  playable) or the item says the job failed.
- The user's words: run the job with EDIT_ENGINE_ASK="what they asked for" and that is the item's prompt.
  EDIT_ENGINE_QUEUE_ID=qXXXX makes the job work an existing item (one the user added on the site).
- Jobs already running, or waiting in a session's script:

    .venv/bin/python -m edit_engine.queuetrack adopt PID ["what the user asked"]
        # a running job (this Mac's pid): listed now, finished by a small watcher when the job ends
    .venv/bin/python -m edit_engine.queuetrack ask TITLE ["what the user asked"]
        # a rerender a session will start later: listed as "Waiting in Claude"; TITLE is the name track() gives it
        # (the spec's "name", else its stem, or <project>-<name> for remake), so the job picks the item up when it starts

- Off with EDIT_ENGINE_QUEUE_TRACK=off; always off under pytest and on the mini (the job there is the same job).
"""

from __future__ import annotations

import atexit
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import sitegallery, sitequeue

ASK_ENV = "EDIT_ENGINE_ASK"
QID_ENV = "EDIT_ENGINE_QUEUE_ID"
OFF_ENV = "EDIT_ENGINE_QUEUE_TRACK"
SPEC_COMMANDS = {"story", "mog", "treatment", "remake", "meme"}
ALWAYS = {"rerender": "Rerender", "finalize": "Final render"}
NOT_RENDERS = {"--plan-only", "--no-render", "--animatic", "--list", "-h", "--help"}
HOST = socket.gethostname().split(".")[0]


def _say(msg: str) -> None:
    print(f"[rerender queue] {msg}", file=sys.stderr, flush=True)


def off() -> bool:
    return (os.environ.get(OFF_ENV, "").strip().lower() in ("0", "off", "no", "false")
            or "PYTEST_CURRENT_TEST" in os.environ or os.environ.get("EDIT_ENGINE_ON_MINI") == "1")


# ---------- which commands render an edit again ----------
@dataclass
class Rerender:
    title: str  # the name the queue shows, and the key a waiting item is matched by
    terms: list[str] = field(default_factory=list)  # all appear in the new render's path under output/
    what: str = "Render again"


def _opt(argv: list[str], name: str) -> str | None:
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


def _renders(out_root: Path):
    for dirpath, dirnames, filenames in os.walk(out_root):
        dirnames[:] = [d for d in dirnames if d not in ("pending",)]
        for n in filenames:
            if n.endswith(".mp4"):
                yield Path(dirpath) / n


def _matches(p: Path, terms: list[str]) -> bool:
    try:
        rel = str(p.relative_to(sitegallery.OUTPUT)).lower()
    except ValueError:
        rel = str(p).lower()
    return bool(terms) and all(t.lower() in rel for t in terms)


def has_render(terms: list[str]) -> bool:
    return bool(terms) and any(_matches(p, terms) for p in _renders(sitegallery.OUTPUT))


def remake_rendered(project: str) -> bool:
    """A remake of this project already rendered (a preview or a final). Its job dirs are <stamp>-<label>-<project>
    with picks.json; the label is --name or the spec's stem, so the preview's label is often not the final's
    (oppenheimer: previewed as `oppenheimer`, then `--final --name sahara`) and output/ names can't tell."""
    jobs = sitegallery.ROOT / "work" / "jobs"
    return any((d / "picks.json").exists() and any((d / sub / f"{sub}.mp4").exists() for sub in ("preview", "final"))
               for d in jobs.glob(f"*-{project}"))


def _spec_name(spec: str) -> str | None:
    try:
        name = json.loads(Path(spec).read_text()).get("name")
    except (OSError, ValueError, AttributeError):
        return None
    return name.strip() if isinstance(name, str) and name.strip() else None


def classify(cmd: str | None, argv: list[str]) -> Rerender | None:
    """What this command re-renders, or None for new edits, prep and plan-only runs."""
    if cmd not in SPEC_COMMANDS and cmd not in ALWAYS:
        return None
    if any(a in NOT_RENDERS for a in argv):
        return None
    final = "--final" in argv
    if cmd in ALWAYS:
        job = next((a for a in argv if "work/jobs/" in a.replace("\\", "/")), None)
        name = Path(job.rstrip("/")).name if job else cmd
        topic = re.sub(r"^\d{8}-\d{6}-(?:[a-z]+-)?", "", name)  # 20261128-181749-create-alpoge -> alpoge
        return Rerender(name, [topic] if topic else [], ALWAYS[cmd])
    if cmd == "remake":
        proj = next((a for a in argv if a.rstrip("/").startswith("assets/")), None)
        if not proj:
            return None
        project, label = Path(proj.rstrip("/")).name, _opt(argv, "--name")
        rr = Rerender(f"{project}-{label}" if label else project, [project, label] if label else [project])
        if remake_rendered(project):
            rr.what = "Final render" if final else "Render again"
            return rr
    else:
        spec = next((a for a in argv if a.endswith(".json")), None)
        if not spec:
            return None
        # the edit's name is the spec's "name" (its output file: starship-afterimage.json renders
        # starship-every-explosion-burned-in.mp4), else the file's stem
        name = _spec_name(spec) or Path(spec).stem
        rr = Rerender(name, [name])
    # Only an edit that already has a render is a rerender (a second preview, the --final of a preview); a first
    # render, even straight at --final, is a new edit and never goes on the rerender queue.
    rr.what = "Final render" if final else "Render again"
    return rr if has_render(rr.terms) else None


def _candidate_render(p: Path) -> bool:
    """work/jobs/<job>/candidates/<cand>/preview.mp4 or final.mp4: where `rerender` leaves its video (it never copies
    one into output/). Not render_raw.mp4 (before the remux) or public/ proxies."""
    jobs = sitegallery.ROOT / "work" / "jobs"
    return (p.name in ("preview.mp4", "final.mp4") and p.parent.parent.name == "candidates"
            and p.is_relative_to(jobs))


def _job_matches(p: Path, terms: list[str]) -> bool:
    job = p.parent.parent.parent.name.lower()  # 20261129-073512-rerender-ai-redo
    return bool(terms) and all(t.lower() in job for t in terms)


def pick_output(files: list[Path] | None, terms: list[str], since: float) -> Path | None:
    """The job's new render: from the files a mini job copied back when given (exact), else the newest render under
    output/ since the job started whose path has every term (other jobs write there too). A job that put nothing in
    output/ (`rerender`) falls back to the candidate video in its new job dir."""
    out = sitegallery.OUTPUT
    if files is not None:
        files = [p for p in files if p.suffix == ".mp4" and p.exists()]
        cands = [p for p in files if p.is_relative_to(out) and "pending" not in p.relative_to(out).parts]
        named = [p for p in cands if _matches(p, terms)]
        cands = named or cands
        if not cands:
            cands = [p for p in files if _candidate_render(p)]
    else:
        cands = [p for p in _renders(out) if p.stat().st_mtime >= since - 60 and _matches(p, terms)]
        if not cands:
            jobs = sitegallery.ROOT / "work" / "jobs"
            cands = [p for pat in ("*/candidates/*/preview.mp4", "*/candidates/*/final.mp4") for p in jobs.glob(pat)
                     if p.stat().st_mtime >= since - 60 and _job_matches(p, terms)]
    return max(cands, key=lambda p: p.stat().st_mtime, default=None)


# ---------- the queue item ----------
def _site_edit(terms: list[str]) -> dict:
    """The site's copy of this edit (gallery or New page), so the item shows its poster and the last version."""
    paths: dict[str, str] = {}
    try:
        data = json.loads(sitegallery.LINEUP.read_text())
        paths.update({e["id"]: e["src"] for e in data.get("top", []) + data.get("contestants", [])})
    except (OSError, ValueError, KeyError):
        pass
    try:
        paths.update(json.loads(sitegallery.NEW_INDEX.read_text()))
    except (OSError, ValueError):
        pass
    ids = [i for i, src in paths.items() if terms and all(t.lower() in src.lower() for t in terms)]
    for name in ("new.json", "edits.json"):
        try:
            for e in json.loads((sitegallery.GALLERY / name).read_text()).get("edits", []):
                if e.get("id") in ids:
                    return {"edit": e["id"], "poster": "/edits/" + e["poster"], "video": "/edits/" + e["video"]}
        except (OSError, ValueError, KeyError):
            pass
    return {}


def _engine(path: str, body: dict) -> dict:
    return sitequeue._request(path, body, token=sitequeue._token())


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _free(item: dict) -> bool:
    """Waiting for its job, or claimed by a job on this Mac that has ended."""
    job = item.get("job") or ""
    if item.get("status") == "queued":
        return True
    host, _, pid = job.partition(":")
    return host == HOST and pid.isdigit() and not _alive(int(pid))


def register(rr: Rerender, job: str, ask: str = "", qid: str | None = None, status: str = "working",
             note: str = "rendering, started from a Claude session") -> str:
    """Put this rerender on the queue page (or claim the item already there) and return its id."""
    q = sitequeue.pull()
    items = q.get("active", [])
    item = next((x for x in items if x["id"] == qid), None) if qid else None
    if qid and item is None:
        _say(f"{qid} is not on the queue (removed?); adding this job as a new item")
    if item is None:
        item = next((x for x in items if x.get("by") == "engine" and x.get("title") == rr.title and _free(x)), None)
    if item is not None:
        if ask and not item.get("prompt"):
            _engine("/queue/update", {"id": item["id"], "prompt": ask})
        if status == "working" or item.get("status") != "working":
            _engine("/queue/engine", {"id": item["id"], "status": status, "note": note, "job": job})
        return item["id"]
    body = {"title": rr.title, "prompt": ask or f"{rr.what}, asked in a Claude session", "via": "claude",
            "status": status, "note": note, "job": job, "top": status == "working", **_site_edit(rr.terms)}
    q = _engine("/queue/add", body)
    pick = q["active"][0] if body["top"] else q["active"][-1]
    return pick["id"]


class Tracker:
    def __init__(self, qid: str, rr: Rerender, since: float):
        self.qid, self.rr, self.since, self.finished = qid, rr, since, False

    def finish(self, rc: int | None = None, files: list[Path] | None = None) -> None:
        """Publish the job's new render to the page, or say it failed. Never raises (the job's exit comes first)."""
        if self.finished:
            return
        self.finished = True
        try:
            out = pick_output(files, self.rr.terms, self.since) if rc in (0, None) else None
            q = sitequeue.pull()
            item = next((x for x in q.get("active", []) + q.get("finished", []) if x["id"] == self.qid), None)
            if item is None:
                return  # the user removed it from the page
            if out is None:
                why = f"the job ended (exit {rc}) without a new render" if rc else "the job ended without a new render"
                _engine("/queue/engine", {"id": self.qid, "status": "failed", "note": why + "; see the Claude session",
                                          "job": ""})
                _say(f"{self.qid}: marked failed on michael-han.com/edits/queue/ ({why})")
                return
            result = sitequeue.publish(self.qid, out, q)
            try:
                path = str(out.resolve().relative_to(sitegallery.OUTPUT.resolve()))
            except ValueError:
                try:  # a rerender's candidate video: work/jobs/...
                    path = str(out.resolve().relative_to(sitegallery.ROOT.resolve()))
                except ValueError:
                    path = str(out)
            _engine("/queue/engine", {"id": self.qid, "status": "done", "note": f"new version: {path}", "job": "",
                                      "result": {**result, "path": path, "title": item.get("title", "")}})
            _say(f"{self.qid}: done, the new version plays on michael-han.com/edits/queue/ ({path})")
        except (Exception, SystemExit) as e:
            _say(f"couldn't update {self.qid} on the queue page: {e}")


def track(cmd: str | None, argv: list[str]) -> Tracker | None:
    """Called first in every whole job (remotejob.maybe_run_remote). A rerender goes on the queue page; returns its
    tracker (finish() runs at exit too). Anything else, or any trouble reaching the site: None, the job runs as is."""
    if off():
        return None
    qid = os.environ.get(QID_ENV, "").strip() or None
    rr = classify(cmd, argv)
    if rr is None and qid is None:
        return None
    rr = rr or Rerender(cmd or "rerender")
    try:
        qid = register(rr, f"{HOST}:{os.getpid()}", os.environ.get(ASK_ENV, "").strip(), qid)
    except (Exception, SystemExit) as e:
        _say(f"couldn't put this rerender on the queue page ({e}); running it anyway")
        return None
    os.environ[QID_ENV] = qid  # a re-exec under heavy (same pid) claims the same item instead of adding another
    _say(f"{rr.title}: on michael-han.com/edits/queue/ as {qid} (asked in Claude, working)")
    t = Tracker(qid, rr, time.time())
    atexit.register(t.finish)
    return t


# ---------- jobs that started without it ----------
def _job_of(pid: int) -> tuple[str | None, list[str], float]:
    r = subprocess.run(["ps", "-o", "lstart=", "-o", "command=", "-p", str(pid)], capture_output=True, text=True)
    line = r.stdout.strip()
    if not line:
        raise SystemExit(f"no process {pid} on this Mac")
    since = datetime.strptime(" ".join(line.split()[:5]), "%a %b %d %H:%M:%S %Y").timestamp()
    toks = shlex.split(" ".join(line.split()[5:]))
    for i, t in enumerate(toks):
        if t.endswith("edit-engine"):
            rest = toks[i + 1:]
            return next((a for a in rest if not a.startswith("-")), None), rest, since
        if t == "-m" and i + 1 < len(toks) and toks[i + 1].startswith("edit_engine."):
            return toks[i + 1].rsplit(".", 1)[-1], toks[i + 2:], since
    raise SystemExit(f"process {pid} is not an edit-engine job: {' '.join(toks)[:120]}")


def adopt(pid: int, ask: str = "") -> str:
    cmd, argv, since = _job_of(pid)
    rr = classify(cmd, argv)
    if rr is None:
        raise SystemExit(f"process {pid} ({cmd}) doesn't render an edit again; nothing to list")
    qid = register(rr, f"{HOST}:{pid}", ask)
    log = sitegallery.ROOT / "work" / "logs" / f"queuetrack-{qid}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as fh:
        subprocess.Popen([sys.executable, "-m", "edit_engine.queuetrack", "watch", qid, str(pid), str(since),
                          rr.title, *rr.terms], stdout=fh, stderr=fh, stdin=subprocess.DEVNULL,
                         cwd=sitegallery.ROOT, start_new_session=True)
    print(f"{rr.title}: listed as {qid}; a watcher finishes it when process {pid} ends (log {log})")
    return qid


def watch(qid: str, pid: int, since: float, title: str, terms: list[str], poll: float = 20) -> None:
    while _alive(pid):
        time.sleep(poll)
    Tracker(qid, Rerender(title, terms), since).finish()


def main(argv: list[str]) -> None:
    cmd, args = (argv[0] if argv else ""), argv[1:]
    if cmd == "adopt" and args:
        adopt(int(args[0]), " ".join(args[1:]))
    elif cmd == "ask" and args:
        qid = register(Rerender(args[0]), f"waiting:{HOST}", " ".join(args[1:]), status="queued",
                       note="waiting its turn in a Claude session")
        print(f"{args[0]}: listed as {qid} (Waiting in Claude); the job claims it when it starts")
    elif cmd == "watch" and len(args) >= 4:
        watch(args[0], int(args[1]), float(args[2]), args[3], args[4:])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

"""Works the rerender queue (michael-han.com/edits/queue/) without anyone opening a session.

A scheduled Claude task in the desktop app ("Edits rerender queue", docs/SITE_GALLERY.md "Queue runner") runs
`check` every so often. Deterministic code owns everything around the one step that needs judgment, turning the
item's prompt into a spec change: which item, when it is safe to render, that it renders once, where the output
is, that it decodes, and posting done / fail to the page.

    .venv/bin/python -m edit_engine.queuerunner check          # IDLE / BUSY / WAIT: stop. WORK: the item to do
    .venv/bin/python -m edit_engine.queuerunner claim QID      # Working on the page; prints item, sources, original
    .venv/bin/python -m edit_engine.queuerunner prep QID -- CMD... --plan-only
          # the check of the edited copy, detached (on the mini; may wait there behind renders): the page says so,
          # and the claim isn't counted as a dead run while it waits
    .venv/bin/python -m edit_engine.queuerunner wait QID       # its result (<= 9 min a call; exit 3 = call again)
    .venv/bin/python -m edit_engine.queuerunner render QID [--note "what changed"] [--expect output/X.mp4] -- CMD...
          # the ONE render of this ask: a detached supervisor runs CMD (a whole job, which runs on the Mac mini),
          # finds and verifies the output, then posts done (web copy on the page) or fail. Never twice per ask.
    .venv/bin/python -m edit_engine.queuerunner fail QID "why" # couldn't do it (no source, unclear prompt)
    .venv/bin/python -m edit_engine.queuerunner status         # the render in flight + recent outcomes
    .venv/bin/python -m edit_engine.queuerunner test-add [EDIT_ID] [PROMPT]   # a test item: always a dry run
    .venv/bin/python -m edit_engine.queuerunner test-remove QID               # take a test item off the page

One ask = one render (CLAUDE.md "No rerenders"): the ask is the item as the user queued it (its `st` then). "Again"
on the page re-queues it with a new `st`, a new ask. A render that fails or dies is posted as failed with the reason
and never re-run here; the user presses Again. State: work/queue_runner/state.json, logs in work/queue_runner/logs/.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from . import remote, remotejob, sitegallery, sitequeue, siteratings
from .config import REPO_ROOT

STATE_DIR = REPO_ROOT / "work" / "queue_runner"
STATE = STATE_DIR / "state.json"
LOGS = STATE_DIR / "logs"
LOCK = STATE_DIR / ".lock"
PAUSED = STATE_DIR / "PAUSED"  # exists = the runner waits (its text says why); the scheduled task keeps firing
VENV = REPO_ROOT / ".venv" / "bin"

STALE_PREP_S = 2 * 3600  # claimed, no render after this long: the run that claimed it is gone
MAX_CLAIMS = 2  # prep attempts per ask before it is failed with the reason
RENDER_TIMEOUT_S = 6 * 3600  # the mini's heavy queue can hold a job behind solver builds for a while
MIN_GEMINI_USD = float(os.environ.get("EDIT_ENGINE_QUEUE_MIN_GEMINI_USD", "2"))
LOCAL_OK = os.environ.get("EDIT_ENGINE_QUEUE_LOCAL_OK", "") == "1"  # render on this MacBook if no mini answers

# Job commands that render an edit (whole jobs: they run on the mini). Not: demo, stills (prep), eval, ref-music.
JOB_SUBCOMMANDS = frozenset({"story", "remake", "rerender", "finalize", "avant", "create", "make"})
JOB_MODULES = frozenset({"edit_engine.mog", "edit_engine.treatment"})
NOT_A_RENDER = frozenset({"--plan-only", "--no-render", "--list", "--animatic-only", "-h", "--help"})
OUT_LINE = re.compile(r"^\s*(?:output|unreviewed|final)\s*:\s*(\S.*?\.mp4)\s*$", re.M)
AGAIN = "Not re-run automatically (no-rerender rule): press Again to try once more."


# ---------- state ----------
def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _age_s(iso: str | None) -> float:
    if not iso:
        return float("inf")
    try:
        return time.time() - datetime.fromisoformat(iso).timestamp()
    except ValueError:
        return float("inf")


def _blank() -> dict:
    return {"items": {}, "rendered": [], "tests": [], "history": []}


def load() -> dict:
    try:
        st = json.loads(STATE.read_text())
    except (OSError, ValueError):
        st = {}
    return {**_blank(), **st}


@contextmanager
def state():
    """Read-modify-write the state under a file lock (the supervisor and a scheduled run may overlap)."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        st = load()
        yield st
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False) + "\n")
        tmp.replace(STATE)


def ask_key(qid: str, rec: dict) -> str:
    return f"{qid}@{rec.get('ask', '')}"


def same_ask(item: dict, rec: dict | None) -> bool:
    """The item is still the ask the runner last touched: its `st` changes only through the runner's own status
    posts (recorded as our_st) or the user's Again (a new ask)."""
    return bool(rec) and bool(item.get("st")) and item.get("st") in (rec.get("our_st"), rec.get("ask"))


def _find(q: dict, qid: str) -> dict | None:
    return next((x for x in q.get("active", []) + q.get("finished", []) if x.get("id") == qid), None)


def post(qid: str, status: str, note: str | None = None, before: dict | None = None) -> dict | None:
    """sitequeue.post_status, remembering the item's new st (so the next run knows it is the same ask). `before` is
    the item as last pulled: if it isn't the ask on record (the user pressed Again), the record starts over."""
    q = sitequeue.post_status(qid, status, note)
    item = _find(q, qid)
    with state() as st:
        rec = st["items"].get(qid, {})
        if before is not None and not same_ask(before, rec):
            rec = {"ask": before.get("st", "")}
        if item:
            rec["our_st"] = item.get("st")
        st["items"][qid] = rec
    return item


def _history(st: dict, qid: str, outcome: str, note: str) -> None:
    st["history"] = ([{"id": qid, "outcome": outcome, "note": note[:300], "t": _now()}] + st["history"])[:50]


# ---------- processes ----------
def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True)
    return "queuerunner" in r.stdout  # not a recycled pid


def running(st: dict) -> tuple[str, dict] | None:
    """The render in flight: (qid, render record)."""
    for qid, rec in st["items"].items():
        r = rec.get("render")
        if r and not r.get("finished"):
            if _alive(r.get("pid")) or (not r.get("pid") and _age_s(r.get("launched")) < 120):
                return qid, r
    return None


def prep_alive(rec: dict) -> bool:
    """Its --plan-only check (queuerunner prep) is still running: waiting on the mini or planning there."""
    p = rec.get("prep") or {}
    return bool(p) and not p.get("finished") and (_alive(p.get("pid")) or
                                                  (not p.get("pid") and _age_s(p.get("started")) < 120))


def idle_s(rec: dict) -> float:
    """Seconds since the run working rec last showed life: its claim or its last --plan-only check. A check still
    running counts as alive however long it waits behind renders in the mini's heavy queue."""
    if prep_alive(rec):
        return 0.0
    return min(_age_s(rec.get("claimed")), _age_s((rec.get("prep") or {}).get("finished")))


def preparing(st: dict) -> tuple[str, dict] | None:
    """An item a run claimed recently and hasn't rendered or given up on yet."""
    for qid, rec in st["items"].items():
        if rec.get("claimed") and not rec.get("render") and not rec.get("outcome") and idle_s(rec) < STALE_PREP_S:
            return qid, rec
    return None


# ---------- when it is safe to work ----------
def _memory_pressure() -> int:
    r = subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"], capture_output=True, text=True)
    try:
        return int(r.stdout.strip())
    except ValueError:
        return 1


def wait_reason() -> str | None:
    """Why the runner shouldn't start an item now, or None."""
    if PAUSED.exists():
        why = PAUSED.read_text().strip()
        return "the queue runner is paused" + (f" ({why})" if why else "") + f"; delete {PAUSED.relative_to(REPO_ROOT)} to resume"
    try:
        from .ai import ledger

        led = ledger.make_ledger()
        if led and led.daily_usd > 0:
            left = led.daily_usd - led.today().usd
            if left < MIN_GEMINI_USD:
                return (f"the Gemini daily cap is nearly spent (~${max(0.0, left):.2f} of ${led.daily_usd:.0f} left "
                        "today); tries again after midnight")
    except Exception as e:  # a broken ledger must not stop the queue; jobs check the cap themselves
        print(f"(gemini ledger unreadable: {e})", file=sys.stderr)
    if _memory_pressure() >= 4:
        return "this Mac's memory is critical right now"
    if not LOCAL_OK:
        hosts = remote.hosts()
        jobs_off = os.environ.get("EDIT_ENGINE_REMOTE_JOBS", "").strip().lower() in remote.OFF - {""}
        if not hosts or jobs_off:
            return "whole jobs are set to run on this MacBook (EDIT_ENGINE_REMOTE / _JOBS off); the runner waits for the mini"
        if not any(remote._reachable(h) for h in hosts):
            return f"no Mac mini answers ssh ({', '.join(hosts)}); the runner won't render on this MacBook"
    return None


# ---------- housekeeping ----------
def tick() -> list[str]:
    """Finish what an earlier run left: a supervisor that died (reboot, kill) and claims whose run is gone."""
    did = []
    st = load()
    q = None
    for qid, rec in list(st["items"].items()):
        r = rec.get("render")
        if r and not r.get("finished") and not _alive(r.get("pid")) and _age_s(r.get("launched")) >= 120:
            did.append(f"{qid}: supervisor gone, finishing from its log")
            finish(qid, rc=None)
        elif rec.get("claimed") and not r and not rec.get("outcome") and idle_s(rec) >= STALE_PREP_S:
            q = q or sitequeue.pull()
            item = _find(q, qid)
            if not item or item.get("status") != "working" or not same_ask(item, rec):
                with state() as s:
                    s["items"][qid]["outcome"] = "moved on"
                continue
            if rec.get("claims", 0) >= MAX_CLAIMS:
                note = (f"queue runner: couldn't get it ready in {MAX_CLAIMS} tries (the runs stopped while preparing)."
                        " Press Again to retry, or add detail to the prompt.")
                post(qid, "failed", note)
                outcome = "failed (prep)"
            else:
                post(qid, "queued", "queue runner: a run stopped while preparing this; it's next in line again")
                outcome = None
            with state() as s:
                s["items"][qid]["outcome"] = outcome
                if outcome:
                    _history(s, qid, outcome, note)
                else:
                    s["items"][qid].pop("claimed", None)
            did.append(f"{qid}: stale claim -> {'failed' if outcome else 'requeued'}")
    return did


# ---------- check / claim ----------
def check(post_notes: bool = True) -> tuple[str, str, dict | None, dict]:
    """(verdict, message, top item, queue). Verdicts: IDLE, BUSY, WAIT, WORK."""
    for line in tick():
        print(f"(housekeeping) {line}")
    st = load()
    if (r := running(st)):
        qid, rec = r
        return "BUSY", f"the render of {qid} is running (pid {rec.get('pid')}, since {rec.get('launched')})", None, {}
    if (p := preparing(st)):
        qid, rec = p
        if prep_alive(rec):
            return "BUSY", (f"{qid}'s --plan-only check is running or waiting on the Mac mini "
                            f"(since {rec['prep'].get('started')})"), None, {}
        return "BUSY", f"{qid} is being prepared by another run (claimed {rec.get('claimed')})", None, {}
    q = sitequeue.pull()
    items = sitequeue.actionable(q)
    if not items:
        return "IDLE", "nothing to work: the queue is empty, held, or only has items from other browsers", None, q
    top = items[0]
    reason = wait_reason()
    if reason:
        note = f"waiting: {reason}"
        if post_notes and top.get("note") != note:
            post(top["id"], "queued", note, before=top)
        return "WAIT", reason, top, q
    return "WORK", top["id"], top, q


def _probe(path: Path | None) -> str:
    if not path or not path.exists():
        return "original: not found locally"
    from .media import ffprobe_json

    try:
        data = ffprobe_json(path)
        v = next(s for s in data["streams"] if s.get("codec_type") == "video")
        dur = float(data["format"].get("duration", 0.0))
        scale = "full (render with --final)" if max(int(v["width"]), int(v["height"])) >= 1920 else "preview (default scale)"
        return f"original: {v['width']}x{v['height']}, {dur:.1f} s -> {scale}"
    except Exception as e:  # noqa: BLE001
        return f"original: unreadable ({e})"


def claim(qid: str) -> None:
    st = load()
    if (r := running(st)):
        raise SystemExit(f"refused: the render of {r[0]} is still running")
    q = sitequeue.pull()
    items = sitequeue.actionable(q)
    if not items or items[0]["id"] != qid:
        top = items[0]["id"] if items else "nothing"
        raise SystemExit(f"refused: {qid} is not the top item to work (top: {top}); run check again")
    item = items[0]
    rec = st["items"].get(qid)
    if not same_ask(item, rec):
        rec = {"ask": item.get("st", "")}
    if ask_key(qid, rec) in st["rendered"]:
        raise SystemExit(f"refused: {qid} was already rendered once for this ask (the user presses Again for another)")
    post(qid, "working", "queue runner: reading the prompt and preparing the spec", before=item)
    with state() as s:
        cur = s["items"].get(qid, {})
        rec = {**rec, "our_st": cur.get("our_st", rec.get("our_st")), "claims": rec.get("claims", 0) + 1,
               "claimed": _now(), "edit": item.get("edit", ""), "prompt": item.get("prompt", "")}
        rec.pop("render", None)
        rec.pop("outcome", None)
        rec.pop("prep", None)
        s["items"][qid] = rec
        test = qid in s["tests"]
    owners = siteratings.owner_devices()
    print(f"CLAIMED {qid} (try {rec['claims']} of {MAX_CLAIMS})" + ("  [TEST ITEM: render will be a dry run]" if test else ""))
    print("\n".join(sitequeue.describe({**item, "status": "working"}, None, owners, detail=True)))
    print("       " + _probe(sitequeue.resolve(item.get("edit", ""))))
    run = ".venv/bin/python -m edit_engine.queuerunner"
    print("next: apply the prompt to a copy of the source (docs/SITE_GALLERY.md 'Queue runner'), then\n"
          f"  {run} prep {qid} -- <the job command> --plan-only\n  {run} wait {qid}   (again while it exits 3)\n"
          f"  {run} render {qid} --note \"what changed\" -- <the job command>\nor: {run} fail {qid} \"why\"")


def fail(qid: str, why: str) -> None:
    st = load()
    rec = st["items"].get(qid)
    if not rec or not rec.get("claimed") or rec.get("outcome"):
        raise SystemExit(f"refused: {qid} isn't claimed by the runner (sitequeue fail is for items a session works)")
    if rec.get("render") and not rec["render"].get("finished"):
        raise SystemExit(f"refused: {qid}'s render is in flight; its supervisor posts the result")
    note = f"queue runner: {why}"
    post(qid, "failed", note)
    with state() as s:
        s["items"][qid]["outcome"] = "failed (prep)"
        _history(s, qid, "failed (prep)", note)
    print(f"{qid}: failed ({why})")


# ---------- render ----------
def normalize(cmd: list[str], plan_only: bool = False) -> list[str]:
    """The job command with the venv's executables, or SystemExit if it isn't one render of an edit (plan_only: one
    --plan-only check of it)."""
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        raise SystemExit("no command after --")
    if plan_only:
        if not {"--plan-only", "--no-render"} & set(cmd):
            raise SystemExit("prep runs the --plan-only check: add --plan-only (avant: --no-render); the render goes "
                             "through `render`")
    elif (bad := sorted(NOT_A_RENDER & set(cmd))):
        raise SystemExit(f"{' '.join(bad)}: not a render; check it with `queuerunner prep QID -- ... --plan-only`, "
                         "then pass the render command here")
    name = Path(cmd[0]).name
    if name == "edit-engine" and len(cmd) > 1 and cmd[1] in JOB_SUBCOMMANDS:
        return [str(VENV / "edit-engine"), *cmd[1:]]
    if re.fullmatch(r"python3?(\.\d+)?", name) and len(cmd) > 2 and cmd[1] == "-m" and cmd[2] in JOB_MODULES:
        return [str(VENV / "python"), *cmd[1:]]
    raise SystemExit("not a job command: use .venv/bin/edit-engine {" + ",".join(sorted(JOB_SUBCOMMANDS)) +
                     "} ... or .venv/bin/python -m edit_engine.{mog,treatment} ...")


PREP_NOTE = ("queue runner: checking the edited spec with --plan-only on the Mac mini (nothing renders yet; it can wait "
             "there behind renders already queued)")


def prep(qid: str, cmd: list[str]) -> None:
    """Start the --plan-only check of a claimed item, detached (the job itself goes to the mini); `wait` reports it.
    The page says what it is waiting for, and the claim isn't taken for a dead run while the check waits in the mini's
    heavy queue (it can sit behind full renders for hours). Detached because a scheduled run's session ends long
    before a queued check does (nothing then owns a job left in its shell), and a foreground one meets the Bash
    tool's 10 min cap."""
    cmd = normalize(cmd, plan_only=True)
    st = load()
    rec = st["items"].get(qid)
    if not rec or not rec.get("claimed") or rec.get("outcome"):
        raise SystemExit(f"refused: claim {qid} first (queuerunner claim)")
    if rec.get("render"):
        raise SystemExit(f"refused: {qid} already has its render; nothing left to check")
    if prep_alive(rec):
        raise SystemExit(f"refused: {qid}'s check is already running: queuerunner wait {qid}")
    post(qid, "working", PREP_NOTE)
    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / f"{time.strftime('%Y%m%d-%H%M%S')}-{qid}-prep.log"
    with state() as s:
        s["items"][qid]["prep"] = {"cmd": cmd, "started": _now(), "log": str(log),
                                   "checks": (rec.get("prep") or {}).get("checks", 0) + 1}
    _launch(qid, log, "_prep")
    print(f"CHECKING {qid}: {_short(cmd)}\n  log: {log}\n  now wait for it: .venv/bin/python -m edit_engine.queuerunner "
          f"wait {qid}   (exit 3 = still running, possibly queued behind other jobs on the mini: call it again)")


def prep_supervise(qid: str) -> None:
    with state() as s:
        p = s["items"][qid]["prep"]
        p["pid"] = os.getpid()
    print(f"[queuerunner {_now()}] --plan-only check for {qid}: {_short(p['cmd'])}", flush=True)
    rc: int | None = None
    try:
        rc = subprocess.run(p["cmd"], cwd=REPO_ROOT, env=_job_env(qid), stdin=subprocess.DEVNULL,
                            timeout=RENDER_TIMEOUT_S).returncode
    except subprocess.TimeoutExpired:
        rc = 124
    finally:
        with state() as s:
            if (pp := s["items"].get(qid, {}).get("prep")):
                pp.update(finished=_now(), rc=rc)
        print(f"[queuerunner {_now()}] check exit {rc}", flush=True)


def wait(qid: str, timeout_s: float = 540) -> int:
    """Wait (at most timeout_s) for qid's --plan-only check and print the end of its log.
    0 = it passed, 1 = it failed, 3 = still running (call again)."""
    t0 = time.time()
    while True:
        rec = load()["items"].get(qid) or {}
        p = rec.get("prep")
        if not p or not p.get("log"):
            raise SystemExit(f"{qid} has no check (queuerunner prep {qid} -- <command> --plan-only)")
        if not p.get("finished") and not prep_alive(rec):  # its process is gone without a word (killed, reboot)
            with state() as s:
                s["items"][qid]["prep"].update(finished=_now(), rc=None)
            continue
        if p.get("finished") or time.time() - t0 >= timeout_s:
            break
        time.sleep(10)
    try:
        lines = Path(p["log"]).read_text(errors="replace").splitlines()
    except OSError:
        lines = []
    if not p.get("finished"):
        print(f"RUNNING since {p.get('started')}: {lines[-1][:240] if lines else '(no output yet)'}")
        return 3
    print("\n".join(ln[:400] for ln in lines[-60:]))
    rc = p.get("rc")
    print(f"\nCHECK {'PASSED' if rc == 0 else 'FAILED'} (exit {rc}): read the plan notes, then `queuerunner render` "
          "once (or prep again after another spec change, or `fail`)")
    return 0 if rc == 0 else 1


def _short(cmd: list[str]) -> str:
    return " ".join(shlex.quote(a.replace(str(VENV) + "/", "").replace(str(REPO_ROOT) + "/", "")) for a in cmd)[:220]


def _mp4s() -> dict[str, float]:
    out = {}
    for dirpath, dirnames, filenames in os.walk(sitegallery.OUTPUT):
        dirnames[:] = [d for d in dirnames if d not in ("pending",)]
        for n in filenames:
            if n.endswith(".mp4"):
                p = os.path.join(dirpath, n)
                try:
                    out[p] = os.stat(p).st_mtime
                except OSError:
                    pass
    return out


def _launch(qid: str, log: Path, mode: str = "_supervise") -> None:
    """Start the render supervisor (or a prep check). Double fork through sh, nohup, own session: it is reparented to
    launchd, so it outlives the Claude session (and the scheduled run) that launched it."""
    subprocess.run(["/bin/sh", "-c", f'nohup "$0" -m edit_engine.queuerunner {mode} "$1" >>"$2" 2>&1 </dev/null &',
                    str(VENV / "python"), qid, str(log)], cwd=REPO_ROOT, check=True, start_new_session=True)


def _job_env(qid: str | None = None) -> dict:
    # QUEUE_TRACK off: queuetrack.py would list a runner job as a second "asked in Claude" item; the runner already
    # owns this item's status
    # EDIT_ENGINE_QUEUE_ID: the job is this item's asked-for rerender, so ratedguard lets it write over the rated
    # render it redoes (queuetrack is off, so it adds nothing there)
    # EDIT_ENGINE_LOCAL_FALLBACK: with EDIT_ENGINE_QUEUE_LOCAL_OK=1 a job may still run here when no mini answers;
    # otherwise it waits for the mini and exits 75 (remote.with_host)
    return {**os.environ, "PYTHONUNBUFFERED": "1", "EDIT_ENGINE_QUEUE_TRACK": "off",
            **({"EDIT_ENGINE_QUEUE_ID": qid} if qid else {}),
            **({"EDIT_ENGINE_LOCAL_FALLBACK": "1"} if LOCAL_OK else {})}


def render(qid: str, cmd: list[str], note: str = "", expect: str = "", dry_run: bool = False) -> None:
    cmd = normalize(cmd)
    st = load()
    rec = st["items"].get(qid)
    if not rec or not rec.get("claimed") or rec.get("outcome"):
        raise SystemExit(f"refused: claim {qid} first (queuerunner claim)")
    if rec.get("render"):
        raise SystemExit(f"refused: {qid} already has its one render ({rec['render'].get('launched')})")
    if ask_key(qid, rec) in st["rendered"]:
        raise SystemExit(f"refused: {qid} was already rendered once for this ask")
    if (r := running(st)):
        raise SystemExit(f"refused: the render of {r[0]} is still running")
    if prep_alive(rec):
        raise SystemExit(f"refused: {qid}'s --plan-only check is still running: queuerunner wait {qid}")
    q = sitequeue.pull()
    item = _find(q, qid)
    if not item or item.get("status") != "working":
        with state() as s:
            s["items"][qid]["outcome"] = "moved on"
        raise SystemExit(f"{qid} is no longer Working on the page (removed or changed by the user): not rendering")
    dry = dry_run or qid in st["tests"]
    LOGS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = LOGS / f"{stamp}-{qid}.log"
    snap = LOGS / f"{stamp}-{qid}.mp4s.json"
    snap.write_text(json.dumps(_mp4s()))
    with state() as s:
        s["rendered"] = (s["rendered"] + [ask_key(qid, rec)])[-500:]  # before launching: never a second one
        s["items"][qid]["render"] = {"cmd": cmd, "note": note, "expect": expect, "dry": dry, "log": str(log),
                                     "snapshot": str(snap), "launched": _now()}
    post(qid, "working", f"queue runner: {'dry run of' if dry else 'rendering on the Mac mini:'} {_short(cmd)}")
    _launch(qid, log)
    print(f"RENDERING {qid}{' (dry run)' if dry else ''}: {_short(cmd)}\n  log: {log}\n"
          "  the supervisor posts done / fail when it ends; this run is finished, stop here.")


def find_output(text: str, expect: str, before: dict[str, float], launched: float, edit_stem: str = "") -> Path | None:
    """The video the job made: --expect, else the last `output:` line in its log (mini paths mapped here), else
    the newest mp4 that appeared or changed under output/ since launch."""
    def local(p: str) -> Path:
        for root in (remotejob.MINI_ROOT_ABS, "~/" + remotejob.MINI_REPO):
            if p.startswith(root + "/"):
                p = str(REPO_ROOT) + p[len(root):]
        path = Path(p)
        return path if path.is_absolute() else REPO_ROOT / path

    # 60 s of slack: files copied back from the mini keep the mini's mtimes (rsync -a)
    fresh = lambda p: p.exists() and p.stat().st_mtime >= launched - 60  # noqa: E731
    if expect and fresh(local(expect)):
        return local(expect)
    for m in reversed(OUT_LINE.findall(text)):
        if fresh(local(m)):
            return local(m)
    new = [(t, p) for p, t in _mp4s().items() if before.get(p) != t and t >= launched - 60]
    if edit_stem:
        named = [x for x in new if edit_stem in Path(x[1]).stem]
        new = named or new
    return Path(max(new)[1]) if new else None


def _size(video: Path) -> tuple[int, int]:
    from .media import ffprobe_json

    v = next(s for s in ffprobe_json(video)["streams"] if s.get("codec_type") == "video")
    return int(v["width"]), int(v["height"])


def verify(video: Path, original: Path | None = None) -> list[str]:
    """Streams + a full error-checked decode (verify.py), and the same frame shape as the version it replaces
    (9:16, or 16:9 for the switch-up edits)."""
    from .verify import verify_video

    try:
        w, h = _size(video)
        rep = verify_video(video, width=w, height=h)
    except Exception as e:  # noqa: BLE001
        return [f"unreadable: {e}"]
    probs = list(rep.problems)
    try:
        ow, oh = _size(original) if original and original.exists() else (9, 16)
    except Exception:  # noqa: BLE001
        ow, oh = 9, 16
    if (w > h) != (ow > oh) or abs(w / h - ow / oh) > 0.02:
        probs.append(f"frame {w}x{h} doesn't match the original's {ow}x{oh} shape")
    return probs


def _tail(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    errs = [ln for ln in lines if re.search(r"error|exception|failed|traceback|refus", ln, re.I)]
    return (errs or lines or ["(no output)"])[-1][:300]


def finish(qid: str, rc: int | None, offset: int = 0) -> str:
    """Post the outcome of qid's render: done with the new version, or failed with why. Returns the outcome."""
    st = load()
    rec = st["items"][qid]
    r = rec["render"]
    if r.get("finished"):
        return rec.get("outcome", "")
    log = Path(r["log"])
    try:
        text = log.read_text(errors="replace")[offset:]
    except OSError:
        text = ""
    try:
        before = json.loads(Path(r["snapshot"]).read_text())
    except (OSError, ValueError):
        before = {}
    launched = datetime.fromisoformat(r["launched"]).timestamp()
    edit = rec.get("edit", "")
    original = sitequeue.resolve(edit)
    video = None
    if r.get("dry"):
        video = original if original and original.exists() else None
    elif rc == 0 or rc is None:
        video = find_output(text, r.get("expect", ""), before, launched, original.stem.removesuffix("-preview") if original else "")
    outcome, note = "failed", ""
    if r.get("dry"):
        rel = video.relative_to(REPO_ROOT) if video and video.is_relative_to(REPO_ROOT) else video
        probs = verify(video, original) if video else ["no original file to check"]
        note = (f"queue runner dry run finished: would run `{_short(r['cmd'])}` and publish the result. Nothing "
                f"rendered. Checks on the original {rel or '-'}: {'; '.join(probs) or 'ok'}.")
        outcome = "dry run"
    elif rc is None and not video:
        note = f"queue runner: the render stopped without finishing (Mac asleep, rebooted or killed?): {_tail(text)}. {AGAIN}"
    elif rc not in (0, None):
        note = f"queue runner: the render failed (exit {rc}): {_tail(text)}. {AGAIN}"
    elif not video:
        note = f"queue runner: the job ended but no new video turned up in output/ ({_tail(text)}). {AGAIN}"
    elif (probs := verify(video, original)):
        note = f"queue runner: the new video failed its checks ({'; '.join(probs)[:300]}): {video.name}. {AGAIN}"
    else:
        try:
            path = sitequeue.mark_done(qid, video, r.get("note") or None)
            outcome, note = "done", f"done -> {path}"
        except SystemExit as e:
            if "not on the queue" in str(e):
                outcome, note = "removed", f"rendered {video.name}, but the user removed the item meanwhile: {e}"
            else:
                note = f"queue runner: rendered {video.name} but couldn't publish it ({e}). {AGAIN}"
    if outcome in ("failed", "dry run"):
        try:
            post(qid, "failed", note)
        except SystemExit as e:
            note += f" (couldn't post: {e})"
    with state() as s:
        rr = s["items"][qid]["render"]
        rr.update(finished=_now(), rc=rc, output=str(video) if video else "")
        s["items"][qid]["outcome"] = outcome
        _history(s, qid, outcome, note)
    print(f"[queuerunner {_now()}] {qid}: {outcome}: {note}")
    return outcome


def supervise(qid: str) -> None:
    with state() as s:
        r = s["items"][qid]["render"]
        r["pid"] = os.getpid()
        r["started"] = _now()
    print(f"[queuerunner {_now()}] supervising {qid}: {_short(r['cmd'])}{' (DRY RUN)' if r.get('dry') else ''}",
          flush=True)
    offset = Path(r["log"]).stat().st_size if Path(r["log"]).exists() else 0
    if r.get("dry"):
        print(f"dry run: not running the job (would run: {shlex.join(r['cmd'])})", flush=True)
        rc: int | None = 0
    else:
        env = _job_env(qid)
        try:
            # caffeinate -i: idle sleep would drop the ssh session and with it the mini job
            rc = subprocess.run(["/usr/bin/caffeinate", "-i", *r["cmd"]], cwd=REPO_ROOT, env=env,
                                stdin=subprocess.DEVNULL, timeout=RENDER_TIMEOUT_S).returncode
        except subprocess.TimeoutExpired:
            print(f"timed out after {RENDER_TIMEOUT_S // 3600} h", flush=True)
            rc = 124
    sys.stdout.flush()
    finish(qid, rc, offset)


# ---------- status / tests ----------
def status() -> None:
    st = load()
    r = running(st)
    p = preparing(st)
    print(f"render in flight: {r[0]} since {r[1].get('launched')} (log {r[1].get('log')})" if r else "render in flight: none")
    if p:
        print(f"being prepared: {p[0]} (claimed {p[1].get('claimed')})")
    if st["tests"]:
        print(f"test items: {', '.join(st['tests'])}")
    for h in st["history"][:10]:
        print(f"  {h['t']}  {h['id']}  {h['outcome']}: {h['note']}")


def test_add(edit: str, prompt: str) -> str:
    text = "TEST (edit-engine queue runner dry run; removed shortly, nothing is rendered)" + (f": {prompt}" if prompt else "")
    item, n = sitequeue.add_item(edit, text)
    with state() as s:
        s["tests"].append(item["id"])
    print(f"test item {item['id']} at {n}: {edit or '(prompt only)'}")
    return item["id"]


def test_remove(qid: str) -> None:
    st = load()
    if qid not in st["tests"]:
        raise SystemExit(f"refused: {qid} isn't one of the runner's test items")
    try:
        sitequeue.remove_item(qid)
    except SystemExit as e:
        print(f"(not on the page any more: {e})")
    with state() as s:
        s["tests"] = [x for x in s["tests"] if x != qid]
        s["items"].pop(qid, None)
        s["rendered"] = [k for k in s["rendered"] if not k.startswith(qid + "@")]
    print(f"removed test item {qid}")


def main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.queuerunner", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sp = sub.add_parser("claim")
    sp.add_argument("qid")
    sp = sub.add_parser("render")
    sp.add_argument("qid")
    sp.add_argument("--note", default="", help="what changed, shown with the new version on the page")
    sp.add_argument("--expect", default="", help="the output file the job writes, if its log won't say")
    sp.add_argument("--dry-run", action="store_true")
    sp.add_argument("job", nargs="*", help="after --: the job command")
    sp = sub.add_parser("prep")
    sp.add_argument("qid")
    sp.add_argument("job", nargs="*", help="after --: the job command --plan-only")
    sp = sub.add_parser("wait")
    sp.add_argument("qid")
    sp.add_argument("--timeout", type=float, default=540, help="seconds (keep under the Bash tool's 10 min)")
    sp = sub.add_parser("_prep")
    sp.add_argument("qid")
    sp = sub.add_parser("fail")
    sp.add_argument("qid")
    sp.add_argument("why", nargs="+")
    sub.add_parser("status")
    sp = sub.add_parser("test-add")
    sp.add_argument("edit", nargs="?", default="")
    sp.add_argument("prompt", nargs="*")
    sp = sub.add_parser("test-remove")
    sp.add_argument("qid")
    sp = sub.add_parser("_supervise")
    sp.add_argument("qid")
    # the job command goes after "--"; split it off first, because argparse.REMAINDER after a positional swallowed
    # the options that followed it (`render QID --note "..." -- CMD` lost its note and refused the command)
    job: list[str] | None = None
    if "--" in argv:
        i = argv.index("--")
        argv, job = argv[:i], argv[i + 1:]
    a = ap.parse_args(argv)
    if job is not None and hasattr(a, "job"):
        a.job = [*a.job, *job]
    if a.cmd == "check":
        verdict, msg, top, q = check()
        print(f"{verdict}: {msg}")
        if verdict == "WORK":
            owners = siteratings.owner_devices()
            print("\n".join(sitequeue.describe(top, q["active"].index(top) + 1, owners, detail=True)))
            if top["id"] in load()["tests"]:
                print("       [TEST ITEM: everything runs, the render is a dry run]")
        raise SystemExit({"WORK": 0, "IDLE": 1, "WAIT": 2, "BUSY": 3}[verdict])
    if a.cmd == "claim":
        claim(a.qid)
    elif a.cmd == "render":
        render(a.qid, a.job, note=a.note, expect=a.expect, dry_run=a.dry_run)
    elif a.cmd == "prep":
        prep(a.qid, a.job)
    elif a.cmd == "wait":
        raise SystemExit(wait(a.qid, a.timeout))
    elif a.cmd == "_prep":
        prep_supervise(a.qid)
    elif a.cmd == "fail":
        fail(a.qid, " ".join(a.why))
    elif a.cmd == "status":
        status()
    elif a.cmd == "test-add":
        test_add(a.edit if a.edit != "-" else "", " ".join(a.prompt))
    elif a.cmd == "test-remove":
        test_remove(a.qid)
    elif a.cmd == "_supervise":
        supervise(a.qid)


if __name__ == "__main__":
    main(sys.argv[1:])

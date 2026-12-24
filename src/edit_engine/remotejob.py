"""Whole edit-engine jobs on the Mac mini: `create`, `remake`, `story`, `mog`, `avant`... run there by default.

remote.py (2026-11-29, e38de16) moved only the Remotion render and whisper; the rest of a job (Python
orchestration, analysis, ffmpeg prep, vision_matte, Gemini) still filled this 16 GB MacBook: edit-engine was behind
73 of the memory guard's 82 pauses since Nov 27, up to 11 GB a job. Now the CLI entry points call
`maybe_run_remote` first; for a command in REMOTE_COMMANDS it runs the whole command in the mini's own checkout
(~/projects/ai/edit-engine, user michaelhan) under the mini's `heavy`, streaming its output here, then copies results
back. When no mini answers or the upload fails it waits for the mini (remote.with_host: a fresh ssh check every 30 s
for up to EDIT_ENGINE_MINI_WAIT_S, default 10 min) and then exits 75 with the cause; it never falls back to running
the job here (2026-11-30: that silent path ran a final render and a plan-only here at once, swap 9.5 GB).

Up (each job, rsync, only changes move): src/ remotion/ tools/ pyproject.toml .env; the asset projects named in
the args (assets/<project>, --update) plus assets/{sfx,references,synthetic}; work/{presets,feedback,models,bin,anchors}; work/cache/gemini (new responses only); the venv's
`pip freeze` (the mini updates its venv when it changes); today's and yesterday's Gemini ledger (merged
append-only, so the shared daily cap counts both machines); and any job dir or output file named in the args.
Down: new or newer files in work/jobs/, output/, assets/ and work/cache/gemini (not a job's render scratch: public/ and
render_raw.mp4 stay on the mini), plus the mini's ledger lines.
Text files that come back have the mini's repo path rewritten to this one (and the reverse going up), so
plan.json / review pages / logs point at real local files.

Caches keyed by absolute path (analysis, proxies, transcripts...) are the mini's own and warm up there; the first
job on a project re-analyses it on the mini. Gemini responses are keyed by content and shared both ways.

EDIT_ENGINE_REMOTE_JOBS=off keeps whole jobs here (renders/whisper still try the mini first, and run here when it
doesn't answer); tools/local_overflow.sh, the one approved local path, sets it behind its memory / disk gates.
EDIT_ENGINE_REMOTE=off keeps everything here. On the mini EDIT_ENGINE_ON_MINI=1 prevents a second hop.
EDIT_ENGINE_LOCAL_FALLBACK=1 brings back the old "run here when no mini answers" (the queue runner sets it under
EDIT_ENGINE_QUEUE_LOCAL_OK=1).
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

from . import remote
from .config import REPO_ROOT, standalone

# Not here: ref-music (yt-dlp with this Mac's Chrome cookies), review (local server), eval/learn/study (rare).
REMOTE_COMMANDS = frozenset({"create", "remake", "story", "stills", "avant", "rerender", "finalize", "make", "demo",
                             "mog", "treatment", "meme"})  # mog / treatment / meme: `python -m edit_engine.<name>`
MINI_REPO = "projects/edit-engine"  # under the mini's home
MINI_ROOT_ABS = "/Users/michaelhan/projects/ai/edit-engine"
LOCAL_ROOTS = [str(REPO_ROOT), str(Path.home() / "Desktop" / "projects" / "ai" / "edit-engine")]
UP_CODE = ["src", "remotion", "tools", "pyproject.toml", "requirements.lock", "Makefile", ".env"]
UP_WORK = ["presets", "feedback", "models", "bin", "anchors"]
SHARED_ASSETS = ["sfx", "references", "synthetic", "memesounds"]
CODE_EXCLUDES = ["__pycache__", "*.pyc", "node_modules", "remotion/out", ".remotion", ".DS_Store"]


def _off(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in remote.OFF - {""}


def wants_remote(cmd: str | None, argv: list[str]) -> bool:
    if cmd not in REMOTE_COMMANDS or "-h" in argv or "--help" in argv:
        return False
    if os.environ.get("EDIT_ENGINE_ON_MINI") == "1" or _off("EDIT_ENGINE_REMOTE_JOBS"):
        return False
    return bool(remote.hosts())


def map_arg(a: str, cwd: Path | None = None) -> tuple[str, list[Path]]:
    """The arg as the mini should see it, and the local paths under the repo it names (to upload).
    Handles plain paths, KEY=PATH and PATH@spans (`--intro clip.mp4@57.2-76.2`)."""
    cwd = cwd or Path.cwd()
    for root in LOCAL_ROOTS:
        a = a.replace(root + "/", "")
        if a == root:
            a = "."
    found: list[Path] = []
    head, sep, tail = a.partition("=") if a.startswith("--") and "=" in a else ("", "", a)
    path_part, at, span = tail.partition("@")
    p = Path(path_part)
    if path_part and not path_part.startswith("-"):
        cand = p if p.is_absolute() else (cwd / p)
        try:
            exists = cand.exists()
        except OSError:
            exists = False
        if exists:
            try:
                rel = cand.resolve().relative_to(REPO_ROOT)
            except ValueError:
                rel = None
            if rel is not None:
                found.append(REPO_ROOT / rel)
                tail = str(rel) + at + span
    return (head + sep + tail) if sep else tail, found


def _tool(name: str):
    """A stdlib-only helper module from tools/remote/ (shared with the mini, which runs them standalone)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, remote.TOOLS_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rewrite(files: list[Path], old: list[str], new: str) -> None:
    _tool("rewrite_paths").rewrite([str(f) for f in files], old, new)


def _rsync(args: list[str], cwd: Path | None = None) -> list[str]:
    """rsync -a with the shared ssh options; returns the transferred paths (relative to the destination).
    With --relative, give `cwd` and paths relative to it (this Mac's openrsync has no /./ marker)."""
    cmd = ["rsync", "-a", "--out-format=%n", "-e", "ssh " + " ".join(remote.SSH_OPTS), *args]
    r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=cwd)
    if r.returncode not in (0, 24):  # 24 = some source files vanished mid-transfer (a live cache): fine
        raise remote.RemoteUnavailable(f"rsync failed ({r.returncode}): {r.stderr.strip()[-500:]}")
    return [ln for ln in r.stdout.splitlines() if ln and not ln.endswith("/")]


def _say(msg: str) -> None:
    print(f"edit-engine: {msg}", file=sys.stderr, flush=True)


def _upload(h: str, inputs: list[Path], marker: str) -> None:
    m = f"{h}:{MINI_REPO}"
    excl = [f"--exclude={e}" for e in CODE_EXCLUDES]
    code = [c for c in UP_CODE if (REPO_ROOT / c).exists()]
    remote._ssh(h, f"mkdir -p {MINI_REPO}/work/.remote/ledger-in {MINI_REPO}/work/cache/gemini {MINI_REPO}/output "
                   f"{remote.REMOTE_ROOT}/tools", timeout=60)
    remote._rsync([f"{remote.TOOLS_DIR}/", f"{h}:{remote.REMOTE_ROOT}/tools/"])
    _rsync(["--relative", *excl, *code, f"{m}/"], cwd=REPO_ROOT)
    # the asset projects the args name (assets/<project>/...), plus the shared ones every job may read
    projects = {p.relative_to(REPO_ROOT).parts[1] for p in inputs
                if len(p.relative_to(REPO_ROOT).parts) > 1 and p.relative_to(REPO_ROOT).parts[0] == "assets"}
    # footage of these projects that the mini put in Google Drive (drivestore) is on its disk before anything starts;
    # a job never renders without it: RemoteUnavailable makes with_host wait, then exit 75
    from . import assetclean, drivestore

    reads = projects | assetclean.job_projects(inputs)
    try:
        drivestore.ensure_on_mini(h, {pr: None for pr in sorted(reads - assetclean.PROTECTED)}, say=_say)
    except (drivestore.DriveError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise remote.RemoteUnavailable(f"footage in Google Drive couldn't be fetched: {exc}") from exc
    # footage deleted once its edit was finished (assetclean) comes back first when neither machine has it
    try:
        projects |= assetclean.restore_for_job(reads,
                                               remote_has=lambda pr, rels: assetclean.mini_has(h, pr, rels))
    except Exception as exc:  # noqa: BLE001 - never block the job on a restore
        _say(f"restoring deleted footage failed ({exc}); going on")
    projects |= {a for a in SHARED_ASSETS if (REPO_ROOT / "assets" / a).exists()}
    if projects:
        # the mini's own Drive list (and its lock) never gets overwritten by this Mac's copy of it
        _rsync(["--update", "--relative", "--exclude=.offloaded/drive.json", "--exclude=.offloaded/in_use",
                "--exclude=.offloaded/drive.lock",
                *[f"assets/{a}" for a in sorted(projects)], f"{m}/"], cwd=REPO_ROOT)
    work = REPO_ROOT / "work"
    small = [w for w in UP_WORK if (work / w).exists()]
    if small:
        _rsync(["--relative", *small, f"{m}/work/"], cwd=work)
    if (work / "cache" / "gemini").exists():
        _rsync(["--ignore-existing", f"{work}/cache/gemini/", f"{m}/work/cache/gemini/"])
    # the venv's package list: the mini installs what changed
    freeze = work / ".remote" / "freeze.txt"
    freeze.parent.mkdir(parents=True, exist_ok=True)
    pf = subprocess.run([sys.executable, "-m", "pip", "freeze", "--exclude-editable"], capture_output=True, text=True)
    if pf.returncode == 0 and pf.stdout.strip():
        freeze.write_text("".join(ln + "\n" for ln in pf.stdout.splitlines() if "edit-engine" not in ln
                                  and not ln.startswith("-e ")))
        _rsync([str(freeze), f"{m}/work/.remote/freeze.txt"])
    ledger = work / "gemini_ledger"
    days = [f"{(date.today() - timedelta(days=i)).isoformat()}.jsonl" for i in (0, 1)]
    files = [str(ledger / d) for d in days if (ledger / d).exists()]
    if files:
        _rsync([*files, f"{m}/work/.remote/ledger-in/"])
    # job dirs / outputs named in the args (avant <job>, rerender <job>, ...): copy, then point their paths at the mini
    for p in inputs:
        rel = p.relative_to(REPO_ROOT)
        if rel.parts[0] == "assets":
            continue  # its project went up above
        src = f"{p}/" if p.is_dir() else str(p)
        dst = f"{m}/{rel}/" if p.is_dir() else f"{m}/{rel}"
        remote._ssh(h, f"mkdir -p {shlex.quote(str(Path(MINI_REPO) / (rel if p.is_dir() else rel.parent)))}",
                    timeout=60)
        sent = _rsync(["-L", "--update", src, dst])
        base = rel if p.is_dir() else rel.parent
        paths = [str(Path(MINI_ROOT_ABS) / base / s) for s in sent]
        if paths:  # plan.json etc. name this Mac's paths; make them the mini's
            args = ["python3", f"{remote.REMOTE_ROOT}/tools/rewrite_paths.py", MINI_ROOT_ABS, *LOCAL_ROOTS, "--",
                    *paths]
            remote._ssh(h, " ".join(shlex.quote(a) for a in args), timeout=300)


DOWN_DIRS = ["work/jobs", "output", "assets"]
LAST_RESULTS: list[Path] = []  # what the last mini job copied back


def _render_scratch(path: str) -> bool:
    """A job's render scratch, left on the mini: its public/ dir (frame-exact proxies, the mixed audio.wav: ~100 MB
    a final) and render_raw.mp4 (the pre-remux copy of final.mp4). Nothing here reads them (the review, pending,
    gallery and queue pages skip public/; rerender / finalize / avant run on the mini), and over Tailscale away
    from home (~0.2 MB/s, 2026-11-29) pulling them held each job's copy-back for half an hour."""
    if not path.startswith("work/jobs/"):
        return False
    return "/public/" in path or path.endswith("/render_raw.mp4")


def _download(h: str, marker: str | None) -> list[Path]:
    """Copy back what the job wrote: files under DOWN_DIRS newer than its start marker (so jobs and outputs deleted
    here are never resurrected), new Gemini responses, and the mini's ledger lines."""
    import tempfile

    m = f"{h}:{MINI_REPO}"
    newer = f"-newer work/.remote/{marker}.start" if marker else "-mmin -1440"
    # ! -name '.*.??????': rsync's in-flight temp files (another copy into the mini, e.g. renderclean moving renders
    # there) are new, listed, then gone before the copy: rsync exit 23 failed two whole jobs' results (2026-12-02).
    # macOS's openrsync adds ten characters, not six (another job's upload failed two finals' copies, 2026-12-24)
    r = remote._ssh(h, f"cd {MINI_REPO} && find {' '.join(DOWN_DIRS)} -type f {newer} ! -name '.DS_Store' "
                       "! -name '.*.??????' ! -name '.*.??????????' ! -path '*/.offloaded/in_use' ! -path '*/.offloaded/fetch-*' "
                       "! -path '*/.offloaded/drive.*' 2>/dev/null; true", timeout=300)
    if r.returncode != 0:
        raise remote.RemoteUnavailable(f"listing results on {h} failed: {r.stderr.strip()[-300:]}")
    files = [ln for ln in r.stdout.splitlines() if ln.strip() and not _render_scratch(ln)]
    got: list[Path] = []
    if files:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as lst:
            lst.write("".join(f + "\n" for f in files))
        try:
            sent = _rsync([f"--files-from={lst.name}", "--update", f"{m}/", f"{REPO_ROOT}/"])
        finally:
            os.unlink(lst.name)
        got = [REPO_ROOT / s for s in sent]
    (REPO_ROOT / "work/cache/gemini").mkdir(parents=True, exist_ok=True)
    _rsync(["--ignore-existing", f"{m}/work/cache/gemini/", f"{REPO_ROOT}/work/cache/gemini/"])
    _rewrite(got, [MINI_ROOT_ABS], str(REPO_ROOT))
    # the mini's ledger lines for today/yesterday -> this Mac's ledger (append-only merge)
    tmp = REPO_ROOT / "work" / ".remote" / "ledger-from-mini"
    tmp.mkdir(parents=True, exist_ok=True)
    days = [f"{(date.today() - timedelta(days=i)).isoformat()}.jsonl" for i in (0, 1)]
    for d in days:
        r = subprocess.run(["rsync", "-a", "-e", "ssh " + " ".join(remote.SSH_OPTS),
                            f"{m}/work/gemini_ledger/{d}", f"{tmp}/{d}"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            (tmp / d).unlink(missing_ok=True)
    _tool("merge_lines").merge(tmp, REPO_ROOT / "work" / "gemini_ledger")
    for f in tmp.glob("*.jsonl"):
        f.unlink()
    return got


def run_remote(remote_argv: list[str], argv: list[str]) -> int | None:
    """Run the whole command on the mini. Returns its exit code; 75 (remote.EX_TEMPFAIL) when no mini answered or
    every upload failed within the wait (nothing ran here); None = run it here (remote.local_ok(), e.g.
    EDIT_ENGINE_LOCAL_FALLBACK=1, and the mini can't take it)."""
    cwd = Path.cwd()
    mapped, inputs = [], []
    for a in argv:
        m, found = map_arg(a, cwd)
        mapped.append(m)
        inputs += found
    marker = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    t0 = time.time()

    def up(h: str) -> str:
        _say(f"running this job on the Mac mini ({h}); EDIT_ENGINE_REMOTE_JOBS=off runs it here")
        t = time.time()
        _upload(h, inputs, marker)
        _say(f"uploaded in {time.time() - t:.0f} s; starting on {h}")
        return h

    try:
        h = remote.with_host(up, "this job", retry_on=(remote.RemoteUnavailable, OSError, subprocess.TimeoutExpired))
    except remote.MiniUnreachable:
        return remote.EX_TEMPFAIL  # with_host said why; the caller exits with it
    if h is None:
        return None
    cmd = ["/bin/bash", f"{remote.REMOTE_ROOT}/tools/job.sh", marker, *remote_argv, *mapped]
    p = subprocess.Popen(["ssh", *remote.SSH_OPTS, h, " ".join(shlex.quote(c) for c in cmd)], stdin=subprocess.PIPE)
    try:
        rc = p.wait()  # its output streams straight to this terminal; stdin stays open (the mini's kill switch)
    except KeyboardInterrupt:
        p.terminate()
        p.wait()
        raise
    finally:
        if p.stdin:
            p.stdin.close()
    if rc == 255:
        _say(f"lost the connection to {h} mid-job; the job there was stopped. Results so far are copied back; "
             "not re-running here (no rerenders)")
    t1 = time.time()
    try:
        got = _download(h, marker)
        LAST_RESULTS[:] = got  # the rerender queue picks the job's new render from these (queuetrack)
        _say(f"copied {len(got)} result files back from {h} in {time.time() - t1:.0f} s (job total "
             f"{(time.time() - t0) / 60:.1f} min)")
    except (remote.RemoteUnavailable, OSError) as e:
        _say(f"copying results back from {h} failed: {e}. They are on the mini in ~/{MINI_REPO}; rerun the copy "
             "with: python -m edit_engine.remotejob pull")
        return rc or 1
    return rc


def _restore_here(argv: list[str]) -> None:
    """A whole job running on this Mac: footage assetclean deleted that it may read is downloaded again first."""
    from . import assetclean

    inputs = [p for a in argv for p in map_arg(a)[1]]
    try:
        assetclean.restore_for_job(assetclean.job_projects(inputs))
    except Exception as exc:  # noqa: BLE001 - never block the job on a restore
        _say(f"restoring deleted footage failed ({exc}); going on")


def maybe_run_remote(argv: list[str], *, module: str | None = None) -> None:
    """Call first in a CLI entry point with sys.argv[1:]. Runs the command on the mini and exits with its status,
    or returns to run it here. `module` = run as `python -m <module>` there (mog), else the edit-engine CLI.
    A standalone copy (config.standalone: a friend's machine) runs everything here and never touches the site
    notes, the rerender queue or the footage offload."""
    if standalone():
        return
    cmd = module.rsplit(".", 1)[-1] if module else next((a for a in argv if not a.startswith("-")), None)
    if cmd in REMOTE_COMMANDS and "-h" not in argv and "--help" not in argv:
        from .ratedguard import check

        # A render the user rated is never written over unless asked (exit 65, nothing runs). First: before track()
        # sets EDIT_ENGINE_QUEUE_ID for a job that renders an existing name, and before the upload to the mini
        check(cmd, argv)
        from .newcap import check as newcap_check

        newcap_check(cmd, argv)  # 10 new edits a day while New has 20+ unrated (exit 66; rerenders exempt)
        from .userrules import refresh

        refresh()  # notes marked "for all edits" become rules before the job starts (and ship with src/ to the mini)
        from .queuetrack import track

        tracker = track(cmd, argv)  # a rerender asked for in Claude goes on michael-han.com/edits/queue/
    else:
        tracker = None
    if cmd in REMOTE_COMMANDS and "-h" not in argv and "--help" not in argv:
        from . import renderclean

        try:  # a reviewed render moved to the mini (renderclean) that the args name comes back first
            renderclean.restore_args(argv, say=_say)
        except Exception as exc:  # noqa: BLE001 - never block the job on a restore
            _say(f"copying moved renders back failed ({exc}); going on")
    if not wants_remote(cmd, argv):
        if cmd in REMOTE_COMMANDS and "-h" not in argv and "--help" not in argv:
            _restore_here(argv)
        return
    remote_argv = [".venv/bin/python", "-m", module] if module else [".venv/bin/edit-engine"]
    rc = run_remote(remote_argv, argv)
    if rc is not None:
        if tracker:
            tracker.finish(rc, list(LAST_RESULTS) if rc == 0 else None)
        sys.exit(rc)


if __name__ == "__main__":  # `python -m edit_engine.remotejob pull`: copy the mini's results back by hand
    if sys.argv[1:] == ["pull"]:
        h = remote.first_reachable()  # a copy, not a run: no waiting
        if not h:
            sys.exit(f"none of {', '.join(remote.hosts()) or '(remote off)'} answers ssh; nothing copied")
        print(f"{len(_download(h, None))} files copied back from {h} (files changed there in the last day)")
    else:
        print(__doc__)

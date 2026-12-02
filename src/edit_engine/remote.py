"""Heavy steps on the Mac mini: Remotion renders and whisper transcription run there, not on this MacBook.

Why: on 2026-11-29 this 16 GB MacBook locked up and rebooted from memory overload; edit-engine renders (2-8 GB of
Chrome tabs each) and transcription (~4 GB) were the biggest load. The Mac mini (16 GB M4, never sleeps, its own
`heavy` queue) already runs the trading runners and the poker solvers. Same access path: `ssh mini-lan` over the LAN,
`ssh mini` over Tailscale (both user michaelhan, key ~/.ssh/id_ed25519).

Every render goes through render.render_plan and every transcription through transcribe.transcribe; both call in
here first, so every command (create, remake, story, mog, avant, make, treatment...) offloads with no flag.

A render (`render`):
 1. rsync remotion/ (code + fonts; no node_modules, out/, public/showcase), tools/remote/, and the job's props.json
    + public/ (symlinks copied as files) to mini:~/edit-engine-remote/jobs/<id>/
 2. `tools/remote/run.sh render` on the mini links node_modules from a shared install keyed by package-lock.json's
    hash (npm ci once per lock) and runs the same `remotion render` args under the mini's `heavy`
 3. render_raw.mp4 comes back into the job dir, remotion.log gets the remote output; the remote job dir is deleted.
A transcription (`whisper`): the 16 kHz float32 audio goes up as .npy, tools/remote/whisper.py runs mlx-whisper with
the same settings in a venv on the mini, and the raw result dict comes back for transcribe.from_whisper.

EDIT_ENGINE_REMOTE: ssh hosts tried in order (comma list, default "mini-lan,mini"); "off" runs everything here.
No silent local runs (2026-11-30): when no host answers, or staging / the connection fails, the step waits for the
mini (with_host: a fresh ssh check every EDIT_ENGINE_MINI_POLL_S=30 s for up to EDIT_ENGINE_MINI_WAIT_S=600 s, then
the step again there) and then raises MiniUnreachable: exit 75, nothing ran on this Mac. Before, it fell back to a
local render / whisper, and on 2026-11-29 09:02 (force-quit) and 2026-11-30 04:17 (Tailscale down on a non-home
Wi-Fi: swap 9.5 GB, disk down to 8 GB) that silent path ran heavy jobs here at once. The step runs here only when
this Mac was asked to (local_ok): EDIT_ENGINE_REMOTE_JOBS=off (tools/local_overflow.sh, a job meant to run here),
EDIT_ENGINE_ON_MINI=1, or EDIT_ENGINE_LOCAL_FALLBACK=1 (the old fallback, by choice). A real render/whisper error on
the mini is raised, not retried.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from .config import REPO_ROOT, get_settings, standalone

log = logging.getLogger(__name__)

DEFAULT_HOSTS = "mini-lan,mini"
REMOTE_ROOT = "edit-engine-remote"  # under the mini's home
TOOLS_DIR = REPO_ROOT / "tools" / "remote"
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=10"]
REMOTION_EXCLUDES = ["node_modules", "out", "public/showcase", ".remotion", "*.log"]
OFF = {"", "0", "off", "local", "no", "false", "none"}


EX_TEMPFAIL = 75  # sysexits.h "temporary failure, try again later": no mini took the job; nothing ran on this Mac
DEFAULT_WAIT_S = 600.0  # EDIT_ENGINE_MINI_WAIT_S: how long a step waits for the mini before exiting 75
DEFAULT_POLL_S = 30.0  # EDIT_ENGINE_MINI_POLL_S: a fresh ssh check this often while waiting


class RemoteUnavailable(RuntimeError):
    """The mini could not be reached or the connection dropped: with_host waits and tries the step there again."""


class MiniUnreachable(SystemExit):
    """No configured host took the step within the wait, and this Mac was not asked to run it: the process exits 75
    (EX_TEMPFAIL) and nothing runs here. A SystemExit, so a caller's broad `except Exception` fallback can't turn it
    into a local run."""

    def __init__(self, cause: str):
        super().__init__(EX_TEMPFAIL)
        self.cause = cause

    def __str__(self) -> str:
        return self.cause


class RemoteJobFailed(RuntimeError):
    """The job ran on the mini and failed there (render error, whisper error): not retried locally."""

    def __init__(self, msg: str, output: str = ""):
        super().__init__(msg)
        self.output = output


def hosts(environ: dict[str, str] | None = None) -> list[str]:
    """Configured ssh hosts in order; [] = remote disabled (the default in a standalone copy: no Mac mini there)."""
    env = os.environ if environ is None else environ  # config's import has loaded .env
    raw = env.get("EDIT_ENGINE_REMOTE", "off" if standalone() else DEFAULT_HOSTS).strip()
    if raw.lower() in OFF:
        return []
    return [h.strip() for h in raw.split(",") if h.strip()]


_ANSWERS: dict[str, bool] = {}  # one ssh check per host per process, unless first_reachable(fresh=True)


def _reachable(host: str) -> bool:
    try:
        r = subprocess.run(["ssh", *SSH_OPTS, host, "true"], stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def first_reachable(hs: list[str] | None = None, *, fresh: bool = False) -> str | None:
    """The first of `hs` (default hosts()) that answers ssh, or None. Answers are kept per process; fresh = ask again."""
    if fresh:
        _ANSWERS.clear()
    for h in hosts() if hs is None else hs:
        if h not in _ANSWERS:
            _ANSWERS[h] = _reachable(h)
        if _ANSWERS[h]:
            return h
    return None


def local_ok(environ: dict[str, str] | None = None) -> str | None:
    """Why this Mac may run a step the mini would have taken, or None (wait for the mini, then exit 75).
    EDIT_ENGINE_REMOTE=off needs none of these: hosts() is empty and every step runs here without asking."""
    env = os.environ if environ is None else environ
    if env.get("EDIT_ENGINE_ON_MINI") == "1":
        return "EDIT_ENGINE_ON_MINI=1"
    if env.get("EDIT_ENGINE_REMOTE_JOBS", "").strip().lower() in OFF - {""}:
        return "EDIT_ENGINE_REMOTE_JOBS=off: a job meant to run here, e.g. tools/local_overflow.sh"
    if env.get("EDIT_ENGINE_LOCAL_FALLBACK", "").strip() == "1":
        return "EDIT_ENGINE_LOCAL_FALLBACK=1"
    return None


def _env_s(name: str, default: float) -> float:
    try:
        v = float(os.environ.get(name, "").strip())
    except ValueError:
        return default
    return v if v >= 0 else default


def wait_s() -> float:
    return _env_s("EDIT_ENGINE_MINI_WAIT_S", DEFAULT_WAIT_S)


def poll_s() -> float:
    return max(1.0, _env_s("EDIT_ENGINE_MINI_POLL_S", DEFAULT_POLL_S))


def _say(msg: str) -> None:
    print(f"edit-engine: {msg}", file=sys.stderr, flush=True)


def _mins(s: float) -> str:
    return f"{s / 60:.1f}".removesuffix(".0") + " min"


def with_host[T](fn: Callable[[str], T], what: str,
                 retry_on: tuple[type[BaseException], ...] = (RemoteUnavailable,)) -> T | None:
    """fn(host) on the first configured host that answers ssh. None = do `what` here instead: remote is off
    (no hosts), or the mini can't take it and local_ok() says this Mac was asked to. Otherwise wait for the mini: a
    fresh ssh check every poll_s() and fn again on the first host that answers, for up to wait_s() from the first
    failure; then MiniUnreachable (exit 75). Never a silent local run."""
    hs = hosts()
    if not hs:
        return None
    deadline: float | None = None
    while True:
        h = first_reachable(hs, fresh=deadline is not None)
        if h is None:
            cause = f"none of {', '.join(hs)} answers ssh"
        else:
            try:
                return fn(h)
            except retry_on as e:
                cause = f"{what} couldn't run on {h} ({str(e).strip()[-400:] or type(e).__name__})"
        if (why := local_ok()):
            log.warning("remote: %s; doing it on this Mac (%s)", cause, why)
            return None
        now = time.monotonic()
        if deadline is None:
            deadline = now + wait_s()
            if now < deadline:
                _say(f"{cause}. Waiting for the Mac mini before {what} (up to {_mins(wait_s())}, a fresh check every "
                     f"{poll_s():.0f} s); nothing runs on this Mac unless asked (EDIT_ENGINE_REMOTE_JOBS=off, or "
                     "tools/local_overflow.sh <command> when the Mac has room)")
        elif now < deadline:
            _say(f"still waiting for the Mac mini ({_mins(deadline - now)} left): {cause}")
        if now >= deadline:
            _say(f"gave up on {what} after {_mins(wait_s())}: {cause}. Nothing ran on this Mac (exit {EX_TEMPFAIL}); "
                 "run it again once the mini answers")
            raise MiniUnreachable(cause)
        time.sleep(min(poll_s(), deadline - now))


def host() -> str | None:
    """The first configured host that answers ssh, or None to run here (remote off, or local_ok()); otherwise waits
    for the mini and raises MiniUnreachable (with_host)."""
    return with_host(lambda h: h, "this step")


def _ssh(h: str, cmd: str, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", *SSH_OPTS, h, cmd], capture_output=True, text=True, stdin=subprocess.DEVNULL, **kw)


def _rsync(args: list[str]) -> None:
    cmd = ["rsync", "-a", "-e", "ssh " + " ".join(SSH_OPTS), *args]
    r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise RemoteUnavailable(f"rsync failed ({r.returncode}): {r.stderr.strip()[-500:]}")


def _job_id(label: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", label)[-60:].strip("_") or "job"
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{safe}-{uuid.uuid4().hex[:6]}"


def _stage(h: str, label: str) -> str:
    """Create the remote job dir and sync tools/remote/ there; returns the job dir relative to the mini's home."""
    rjob = f"{REMOTE_ROOT}/jobs/{_job_id(label)}"
    # also drops job dirs older than 2 days (left by a MacBook process that was killed mid-job)
    r = _ssh(h, f"mkdir -p {rjob} {REMOTE_ROOT}/tools && find {REMOTE_ROOT}/jobs -mindepth 1 -maxdepth 1 -mtime +2 "
                "-exec rm -rf {} +", timeout=60)
    if r.returncode != 0:
        raise RemoteUnavailable(f"ssh {h} mkdir failed: {r.stderr.strip()[-300:]}")
    _rsync([f"{TOOLS_DIR}/", f"{h}:{REMOTE_ROOT}/tools/"])
    return rjob


def _run(h: str, mode: str, rjob: str, args: list[str]) -> str:
    """Run tools/remote/run.sh on the mini; stdin stays open so the remote job dies if this process does."""
    import shlex

    remote_cmd = " ".join(shlex.quote(a) for a in ["/bin/bash", f"{REMOTE_ROOT}/tools/run.sh", mode, rjob, *args])
    p = subprocess.Popen(["ssh", *SSH_OPTS, h, remote_cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    # Not communicate(): it would close stdin at once, which the remote watcher reads as "MacBook gone".
    try:
        out = p.stdout.read()
        p.wait()
    finally:
        p.stdin.close()
        if p.poll() is None:
            p.kill()
    if p.returncode == 255:
        raise RemoteUnavailable(f"ssh {h} dropped during the {mode} job:\n{out[-1500:]}")
    if p.returncode != 0:
        raise RemoteJobFailed(f"{mode} on {h} failed (exit {p.returncode})", out)
    return out


def _cleanup(h: str, rjob: str) -> None:
    try:
        _ssh(h, f"rm -rf {rjob}", timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        pass


def render(remotion_args: list[str], job_dir: Path, raw: Path, props_path: Path) -> str | None:
    """Run `remotion <remotion_args>` on the mini. In the args, "@PROPS@", "@PUBLIC@" and "@OUT@" stand for the
    props file, the public dir and the raw output. Returns the remote output (for remotion.log) once `raw` is back
    in place, or None to render here (remote off, or local_ok() and no mini took it). Raises RemoteJobFailed on a
    render error there. No host, or a failed upload / dropped connection: waits for the mini and renders there, else
    MiniUnreachable (exit 75; with_host)."""
    job_dir = Path(job_dir)
    label = f"{job_dir.parent.name}-{job_dir.name}"

    def on(h: str) -> str:
        rjob = None
        try:
            rjob = _stage(h, label)
            settings = get_settings()
            excl = [f"--exclude={e}" for e in REMOTION_EXCLUDES]
            _rsync([*excl, f"{settings.remotion_dir}/", f"{h}:{rjob}/remotion/"])
            # -L: clip proxies may be symlinks into work/cache; the mini needs the bytes
            _rsync(["-L", str(props_path), f"{job_dir / 'public'}", f"{h}:{rjob}/"])
            args = [a.replace("@PROPS@", "@JOB@/" + props_path.name).replace("@PUBLIC@", "@JOB@/public")
                    .replace("@OUT@", "@JOB@/render_raw.mp4") for a in remotion_args]
            log.info("remote: rendering %s on %s", label, h)
            t0 = time.time()
            out = _run(h, "render", rjob, args)
            raw.unlink(missing_ok=True)
            _rsync([f"{h}:{rjob}/render_raw.mp4", str(raw)])
            log.info("remote: render on %s took %.0f s", h, time.time() - t0)
            return f"[rendered on {h}:{rjob}]\n{out}"
        finally:
            if rjob:
                _cleanup(h, rjob)

    return with_host(on, f"the render of {label}")


def whisper(audio, *, model: str, prompt: str | None, language: str | None, label: str = "audio") -> dict | None:
    """mlx-whisper result dict for 16 kHz mono float32 `audio`, computed on the mini; None = transcribe here (remote
    off, or local_ok() and no mini took it). No host or a dropped connection: waits for the mini, else
    MiniUnreachable (exit 75; with_host)."""
    import numpy as np

    def on(h: str) -> dict:
        rjob = None
        try:
            rjob = _stage(h, f"whisper-{label}")
            with tempfile.TemporaryDirectory(prefix="ee-whisper-") as td:
                npy = Path(td) / "audio.npy"
                np.save(npy, np.asarray(audio, dtype=np.float32))
                _rsync([str(npy), f"{h}:{rjob}/"])
                args = ["@JOB@/audio.npy", "@JOB@/result.json", "--model", model]
                if prompt:
                    args += ["--prompt", prompt]
                if language:
                    args += ["--language", language]
                log.info("remote: transcribing %s (%.0f s) on %s", label, len(audio) / 16000, h)
                _run(h, "whisper", rjob, args)
                _rsync([f"{h}:{rjob}/result.json", str(Path(td) / "result.json")])
                return json.loads((Path(td) / "result.json").read_text())
        finally:
            if rjob:
                _cleanup(h, rjob)

    return with_host(on, f"transcribing {label}")

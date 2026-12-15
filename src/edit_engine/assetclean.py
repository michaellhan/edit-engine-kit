"""Delete a finished project's raw footage (assets/<project>/) on this Mac and the Mac mini, and get it back on demand.

Edit makers download about 3.5 GB of footage an hour (2026-11-30), and both disks were down to ~20 GB free. The
user's fix: once an edit is finished, its footage goes. This module decides which projects are finished, deletes
only footage that can be downloaded again exactly, and restores it before any later job needs it.

**Finished** (every check, `project_status`): the project has at least one render, and
- none of its renders is still unrated (output/pending's list, `pendingpage.pending_items`: the site gallery's New
  page). A verdict on the site or on a review page is what edit-engine treats as "reviewed";
- no item on the rerender queue (michael-han.com/edits/queue, `sitequeue`, every active item, held or not) is one
  of its edits, or names it;
- no story / treatment / avant spec or remake.json, and no plan-only job, is newer than its newest render (a next
  edit being prepared), unless that one is older than STALE_DAYS (abandoned);
- nothing under assets/<project>/ and no job dir that reads it changed in the last QUIET_HOURS (12 h; a
  project here is made in a day or two);
- no running process names assets/<project>/ or a job dir that reads it (on each machine, checked there).
Shared projects (sfx, references, synthetic) are never touched.

**Deleted** (`plan_project`), video files only, outside music/ and stills/:
- `download`: a yt-dlp download with its `.info.json` beside it (or a `<stem>.source.json` {"url", "start",
  "end"}, or a SOURCES.md row naming the file with a URL and an "(a-b)" range) whose length matches the source
  (whole video or the downloaded section);
- `trimmed`: the same, but cut shorter after download; it has sound, so the restore finds the exact span again;
- `intermediate`: files under a `_raw/` folder that no plan or spec names (clips were cut from them);
- `junk`: interrupted downloads and rsync temp files (`.name.mp4.AbC123`, `*.part`, `*.ytdl`).
Everything else stays: music (a shared library the catalog points at), stills, specs, plans, notes, info.json, and
any video whose source isn't recorded (listed as "kept, no source").

**Manifest**: `assets/<project>/.offloaded/<host>.json` lists each deleted file (url, format, section, length,
bytes) and `.offloaded/env/` keeps a tiny loudness envelope of its sound (50 per second). The restore downloads
the source (a section with margins), finds the original span by cross-correlating that envelope and cuts it out
frame-exact, so a rerender's old in-points still land on the same frames. Per-host files, so the job rsyncs
(both directions, `--update`) never overwrite each other's lists.

**Log**: every deletion is appended to work/deleted_footage.txt: `time TAB host:path TAB bytes TAB kind TAB url`.

**Moving to the mini** (`offload`, the user, 2026-11-30: "if im not losing footage just moving over to mac mini
should be fine ... move more to mini if possible"): footage of every project with a render that is quiet (rated or
not, the rest of the rules above) leaves this Mac when the mini holds the same file (size + SHA-256 of three 1 MiB
samples, both sides). Files only this Mac has are copied up first while the mini keeps MINI_FLOOR_GB (20 GB) free:
its single disk is ~94% full. Music and stills stay here (local pages play them). Logged to
work/offloaded_assets_to_mini.txt (the hand cleanup's log, same format), manifest kind "offloaded", and a visible
FOOTAGE_MOVED.md in the project says what went where. A job on the mini uses the mini's copy; a job here (or
`restore`) copies it back. Only the mini's deletions (re-downloadable footage of rated projects) remove a file
from both machines.

**When**: `auto` runs at the end of tools/newpage_refresh.sh (launchd local.edits-new, every 3 min) at most every
AUTO_EVERY_MIN minutes, so a project's footage goes within about half an hour of the day it becomes finished.
Restores run on their own before every whole job (`remotejob`): missing footage on both machines is downloaded
here and goes up with the job.

    .venv/bin/python -m edit_engine.assetclean status [PROJECT...]     # finished or not, and why; what would go
    .venv/bin/python -m edit_engine.assetclean run --dry-run           # the one-shot cleanup, both machines, no deletes
    .venv/bin/python -m edit_engine.assetclean run                     # delete + move for every finished project
    .venv/bin/python -m edit_engine.assetclean run --no-move           # only the re-downloadable deletions
    .venv/bin/python -m edit_engine.assetclean restore PROJECT         # download its deleted footage again
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROTECTED = frozenset({"sfx", "references", "synthetic"})
VIDEO = frozenset({".mp4", ".mov", ".mkv", ".webm", ".m4v"})
KEEP_TOP = frozenset({"music", "stills", ".offloaded"})
JUNK = re.compile(r"^\..+\.(?:[A-Za-z0-9]{6}|[A-Za-z0-9]{10})$|\.part$|\.ytdl$|\.part-Frag\d+$|\.temp\.\w+$")
JOB_SKIP = frozenset({"public", "clips", "proxies", "frames", "stage"})
SPEC_DIRS = ("story", "treatment", "avant")
QUIET_HOURS = 12.0
STALE_DAYS = 5.0
AUTO_EVERY_MIN = 30.0
OFF_DIR = ".offloaded"
NO_RENDER = "no render in output/ yet"
NOTE = "FOOTAGE_MOVED.md"  # a visible note in the project folder: what went where, how to get it back
ENV_RATE = 50  # loudness envelope frames per second (20 ms)
ASSET_REF = re.compile(r"(?:^|[/\"'\s=@])assets/([A-Za-z0-9][^/\"'\s]*)/([^\"'\n]*?\.[A-Za-z0-9]{2,5})(?=[\"'\s@]|$)")
OUT_REF = re.compile(r"(?:^|[/\"'\s])output/([^\"'\n]+?\.(?:mp4|mov|webm|m4v))(?=[\"'\s]|$)")
JOB_REF = re.compile(r"work/jobs/([^/\"'\s]+)")
URL = re.compile(r"https?://[^\s)\]|>`]+")
RANGE = re.compile(r"\((\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*s?\)")
MINI_REPO = "projects/edit-engine"
MEDIA = VIDEO | {".wav", ".m4a", ".mp3", ".aac", ".flac", ".opus", ".ogg"}
OFFLOAD_MIN_BYTES = 1_000_000
MINI_FLOOR_GB = 20.0  # copying this Mac-only footage up never takes the mini below this much free space


def host_name() -> str:
    return "mini" if Path.home().name == "michaelhan" or os.environ.get("EDIT_ENGINE_ON_MINI") == "1" else "macbook"


def _bin(name: str) -> str:
    return shutil.which(name) or f"/opt/homebrew/bin/{name}"


@dataclass
class Paths:
    root: Path = ROOT

    @property
    def assets(self) -> Path:
        return self.root / "assets"

    @property
    def output(self) -> Path:
        return self.root / "output"

    @property
    def jobs(self) -> Path:
        return self.root / "work" / "jobs"

    @property
    def log(self) -> Path:
        return self.root / "work" / "deleted_footage.txt"

    @property
    def offload_log(self) -> Path:  # the 2026-11-30 hand cleanup's log, same format: time, mini:path, bytes
        return self.root / "work" / "offloaded_assets_to_mini.txt"


# ---------------------------------------------------------------- what reads what
@dataclass
class Job:
    path: Path
    projects: set[str] = field(default_factory=set)
    refs: set[tuple[str, str]] = field(default_factory=set)  # (project, path inside it)
    newest: float = 0.0
    renders: list[Path] = field(default_factory=list)
    outputs: set[str] = field(default_factory=set)  # output/ files its result / summary JSON names (relative)


def asset_refs(text: str) -> set[tuple[str, str]]:
    return {(m.group(1), m.group(2)) for m in ASSET_REF.finditer(text)}


def scan_jobs(paths: Paths) -> dict[str, Job]:
    """Every job dir: the projects its plan.json / spec.json read, its newest file, its rendered videos."""
    out: dict[str, Job] = {}
    if not paths.jobs.is_dir():
        return out
    for d in sorted(paths.jobs.iterdir()):
        if not d.is_dir():
            continue
        job = Job(d)
        for dirpath, dirnames, filenames in os.walk(d):
            dirnames[:] = [x for x in dirnames if x not in JOB_SKIP]
            for name in filenames:
                p = Path(dirpath) / name
                try:
                    job.newest = max(job.newest, p.stat().st_mtime)
                except OSError:
                    continue
                if name.endswith(".json"):
                    try:
                        text = p.read_text(errors="ignore") if p.stat().st_size < 20_000_000 else ""
                    except OSError:
                        continue
                    if name in ("plan.json", "spec.json", "props.json", "storyboard.json", "design.json"):
                        job.refs |= asset_refs(text)
                    job.outputs |= {m.group(1) for m in OUT_REF.finditer(text)}
                elif name.endswith(".mp4"):
                    job.renders.append(p)
        job.projects = {pr for pr, _ in job.refs}
        out[d.name] = job
    return out


def _ino(p: Path) -> tuple[int, int]:
    st = p.stat()
    return st.st_size, int(st.st_mtime)  # pendingpage's identity: hard links and mtime-keeping copies share it


def scan_outputs(paths: Paths) -> dict[tuple[int, int], list[str]]:
    """Every rendered video under output/ by identity -> its paths (relative to output/)."""
    from .pendingpage import VIDEO_EXT, _not_an_edit, _skipped

    out: dict[tuple[int, int], list[str]] = {}
    if not paths.output.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(paths.output):
        rel_dir = Path(dirpath).relative_to(paths.output)
        dirnames[:] = [d for d in dirnames if not _skipped(rel_dir / d / "x")]
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix.lower() in VIDEO_EXT and not name.startswith(".") and not _not_an_edit(name):
                try:
                    out.setdefault(_ino(p), []).append(str(p.relative_to(paths.output)))
                except OSError:
                    pass
    return out


def projects_of_path(rel: str, names: set[str]) -> set[str]:
    """output/<project>/x.mp4, output/unreviewed/<project>/x.mp4 -> project (folder names that are projects)."""
    return {part for part in Path(rel).parts[:-1] if part in names}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def names_project(text: str, project: str) -> bool:
    s = _slug(text)
    return s == project or s.startswith(project + "-")


# ---------------------------------------------------------------- finished?
@dataclass
class Facts:
    """Everything project_status needs, gathered once (`gather`)."""
    jobs: dict[str, Job]
    outputs: dict[tuple[int, int], list[str]]
    pending: set[tuple[int, int]]  # identities of renders still unrated
    queue: list[dict]  # active rerender-queue items, each with "paths" (output files it resolves to)
    procs: list[str]  # command lines of running processes
    now: float = field(default_factory=time.time)
    job_of: dict[tuple[int, int], Job] = field(default_factory=dict)  # a job render's identity -> its job

    def __post_init__(self) -> None:
        if not self.job_of:
            for j in self.jobs.values():
                for r in j.renders:
                    try:
                        self.job_of.setdefault(_ino(r), j)
                    except OSError:
                        pass


def gather(paths: Paths, *, queue: list[dict] | None = None, procs: list[str] | None = None) -> Facts:
    from . import pendingpage

    jobs = scan_jobs(paths)
    outputs = scan_outputs(paths)
    pending = {it.ino for it in pendingpage.pending_items(paths.output)
               if not (it.rated_here and it.rated_here.get("r"))}
    return Facts(jobs, outputs, pending, load_queue() if queue is None else queue,
                 running_commands() if procs is None else procs)


def load_queue(max_age_s: float = 7200) -> list[dict]:
    """The rerender queue's active items, each with the output files it points at. Raises when neither the worker
    nor a recent snapshot answers: without it nothing is sure to be finished."""
    from . import sitequeue

    try:
        q = sitequeue.pull()
    except Exception as exc:  # noqa: BLE001 - offline: a recent snapshot will do
        snap = sitequeue.SNAPSHOT
        if not snap.exists() or time.time() - snap.stat().st_mtime > max_age_s:
            raise RuntimeError(f"rerender queue unavailable ({exc}) and no snapshot from the last "
                               f"{max_age_s / 3600:.0f} h") from exc
        q = json.loads(snap.read_text())
    items = []
    for x in q.get("active", []):
        p = sitequeue.resolve(x.get("edit") or "")
        items.append({**x, "paths": [str(p)] if p else []})
    return items


def running_commands() -> list[str]:
    r = subprocess.run(["ps", "-axww", "-o", "command="], capture_output=True, text=True)
    return [ln for ln in r.stdout.splitlines() if "edit_engine.assetclean" not in ln]


def busy_in(procs: list[str], project: str, job_names: set[str]) -> str | None:
    pat = re.compile(rf"assets/{re.escape(project)}(?:/|\s|$)")
    for ln in procs:
        if pat.search(ln) or any(j in job_names for j in JOB_REF.findall(ln)):
            return ln[:160]
    return None


def newest_file(d: Path, skip_top: frozenset[str] = frozenset({OFF_DIR})) -> float:
    t = 0.0
    for dirpath, dirnames, filenames in os.walk(d):
        if Path(dirpath) == d:
            dirnames[:] = [x for x in dirnames if x not in skip_top]
        for name in filenames:
            if name in (".DS_Store", NOTE) or JUNK.search(name):
                continue
            try:
                t = max(t, (Path(dirpath) / name).lstat().st_mtime)
            except OSError:
                pass
    return t


def spec_files(pdir: Path) -> list[Path]:
    out = [p for kind in SPEC_DIRS for p in pdir.glob(f"{kind}/*.json")]
    out += [p for p in (pdir / "remake.json",) if p.exists()]
    return out


@dataclass
class Status:
    project: str
    finished: bool
    reasons: list[str]
    renders: int = 0
    last_render: float = 0.0


def project_status(project: str, paths: Paths, facts: Facts, *, quiet_hours: float = QUIET_HOURS,
                   include_unrated: bool = False) -> Status:
    """`include_unrated`: a render the user hasn't rated yet doesn't hold the footage (opt-in; its footage comes
    back by itself if they later ask for a rerender)."""
    pdir = paths.assets / project
    why: list[str] = []
    if project in PROTECTED or project.startswith("."):
        return Status(project, False, ["shared project"])
    if not pdir.is_dir():
        return Status(project, False, ["no such project"])
    names = {project}
    jobs = [j for j in facts.jobs.values() if project in j.projects]
    job_names = {j.path.name for j in jobs}
    # its renders: output files whose job read the project, or that sit in a folder named after it
    render_ids: set[tuple[int, int]] = set()
    for ino, rels in facts.outputs.items():
        j = facts.job_of.get(ino)
        if (j and project in j.projects) or any(projects_of_path(r, names) for r in rels):
            render_ids.add(ino)
    for j in jobs:  # renders a job wrote straight into output/ (story, remake: result.json names them)
        for rel in j.outputs:
            try:
                render_ids.add(_ino(paths.output / rel))
            except OSError:
                pass
    render_ids &= set(facts.outputs)  # only what output/ still holds (skipped folders, demo-*, deleted: not edits)
    last_render = max((ino[1] for ino in render_ids), default=0.0)
    for j in jobs:  # a job's own render counts as the latest work even before it reaches output/
        for r in j.renders:
            try:
                last_render = max(last_render, r.stat().st_mtime)
            except OSError:
                pass
    if not render_ids:
        why.append(NO_RENDER)
    unrated = [facts.outputs[i][0] for i in render_ids & facts.pending]
    if unrated and not include_unrated:
        why.append(f"{len(unrated)} render(s) not rated yet ({unrated[0]})")
    for item in facts.queue:
        hit = any(names_project(item.get(k) or "", project) for k in ("edit", "title"))
        for p in item.get("paths") or []:
            try:
                ino = _ino(Path(p))
            except OSError:
                continue
            hit = hit or ino in render_ids or any(projects_of_path(r, names) for r in facts.outputs.get(ino, []))
        if hit:
            why.append(f"on the rerender queue ({item.get('edit') or item.get('title')}, {item.get('status')})")
            break
    stale = facts.now - STALE_DAYS * 86400
    for s in spec_files(pdir):
        t = s.stat().st_mtime
        if t > last_render + 120 and t > stale:
            why.append(f"spec newer than its last render ({s.relative_to(pdir)})")
            break
    for j in jobs:
        if not j.renders and not j.outputs and j.newest > last_render + 120 and j.newest > stale:
            why.append(f"plan-only job newer than its last render ({j.path.name})")
            break
    quiet_since = facts.now - quiet_hours * 3600
    t_assets = newest_file(pdir)
    t_jobs = max((j.newest for j in jobs), default=0.0)
    if max(t_assets, t_jobs) > quiet_since:
        ago = (facts.now - max(t_assets, t_jobs)) / 3600
        why.append(f"changed {ago:.1f} h ago (quiet period {quiet_hours:g} h)")
    hit = busy_in(facts.procs, project, job_names)
    if hit:
        why.append(f"a running process uses it: {hit}")
    return Status(project, not why, why, len(render_ids), last_render)


# ---------------------------------------------------------------- what can go
@dataclass
class Victim:
    rel: str  # inside the project
    bytes: int
    kind: str  # download | trimmed | intermediate | junk
    url: str = ""
    format_id: str = ""
    section: list[float] | None = None
    duration: float = 0.0
    source_duration: float = 0.0
    audio: bool = False


def probe(path: Path) -> tuple[float, bool]:
    """(duration in seconds, has an audio stream)."""
    r = subprocess.run([_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                        "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
    try:
        d = json.loads(r.stdout or "{}")
        dur = float((d.get("format") or {}).get("duration") or 0.0)
        return dur, any(s.get("codec_type") == "audio" for s in d.get("streams", []))
    except (ValueError, TypeError):
        return 0.0, False


def source_of(f: Path, pdir: Path, sources_md: str) -> dict | None:
    """{url, format_id, section, source_duration} recorded for a downloaded file, or None."""
    info = f.with_name(f.stem + ".info.json")
    if info.exists():
        try:
            d = json.loads(info.read_text(errors="ignore"))
        except ValueError:
            d = {}
        if d.get("webpage_url"):
            sec = None
            if d.get("section_start") is not None and d.get("section_end") is not None:
                sec = [float(d["section_start"]), float(d["section_end"])]
            return {"url": d["webpage_url"], "format_id": str(d.get("format_id") or ""), "section": sec,
                    "source_duration": float(d.get("duration") or 0.0)}
    side = f.with_name(f.stem + ".source.json")
    if side.exists():
        try:
            d = json.loads(side.read_text())
            sec = [float(d["start"]), float(d["end"])] if d.get("start") is not None and d.get("end") else None
            return {"url": d["url"], "format_id": str(d.get("format_id") or ""), "section": sec,
                    "source_duration": float(d.get("duration") or 0.0)}
        except (ValueError, KeyError, TypeError):
            pass
    for line in sources_md.splitlines():
        if f.name not in line:
            continue
        u, rng = URL.search(line), RANGE.search(line)
        if u and rng:  # without a range the span can't be checked: kept
            return {"url": u.group(0).rstrip(".,;"), "format_id": "", "source_duration": 0.0,
                    "section": [float(rng.group(1)), float(rng.group(2))]}
    return None


def classify(f: Path, pdir: Path, sources_md: str, referenced: set[str]) -> tuple[Victim | None, str]:
    """(victim, "") when the file can go, else (None, why it stays)."""
    rel = str(f.relative_to(pdir))
    size = f.stat().st_size
    if JUNK.search(f.name):
        return Victim(rel, size, "junk"), ""
    if f.suffix.lower() not in VIDEO:
        return None, "not a video"
    src = source_of(f, pdir, sources_md)
    in_raw = "_raw" in Path(rel).parts[:-1]
    if src is None:
        if in_raw and rel not in referenced:
            return Victim(rel, size, "intermediate"), ""
        return None, "no source recorded"
    dur, audio = probe(f)
    if dur <= 0:
        return None, "unreadable"
    sec = src["section"]
    expect = (sec[1] - sec[0]) if sec else src["source_duration"]
    v = Victim(rel, size, "download", src["url"], src["format_id"], sec, round(dur, 3), src["source_duration"], audio)
    if expect > 0:
        diff = dur - expect
        if abs(diff) <= max(1.5, 0.01 * expect) and (audio or not sec or abs(diff) <= 0.2):
            return v, ""
        if sec and audio and -1.5 <= diff <= 12:  # a keyframe lead-in before the section: alignment finds it
            return v, ""
        if audio and dur >= 3 and diff < 0:
            v.kind = "trimmed"
            return v, ""
        return None, f"length {dur:.1f} s doesn't match its source ({expect:.1f} s)"
    if audio and dur >= 3:  # unknown source length (live stream): restore downloads it whole and aligns
        v.kind = "trimmed"
        return v, ""
    return None, "source length unknown"


def plan_project(pdir: Path, referenced: set[str] | None = None) -> tuple[list[Victim], list[tuple[str, int, str]]]:
    """(files that can go, [(file, bytes, why kept)] for the videos that stay)."""
    referenced = referenced or set()
    md = pdir / "SOURCES.md"
    sources_md = md.read_text(errors="ignore") if md.exists() else ""
    victims, kept = [], []
    for dirpath, dirnames, filenames in os.walk(pdir):
        if Path(dirpath) == pdir:
            dirnames[:] = [d for d in dirnames if d not in KEEP_TOP]
        for name in filenames:
            f = Path(dirpath) / name
            if f.is_symlink() or not f.is_file():
                continue
            if f.suffix.lower() not in VIDEO and not JUNK.search(name):
                continue
            try:
                v, why = classify(f, pdir, sources_md, referenced)
            except (OSError, subprocess.TimeoutExpired) as exc:
                v, why = None, f"error: {exc}"
            if v:
                victims.append(v)
            else:
                kept.append((str(f.relative_to(pdir)), f.stat().st_size, why))
    return victims, kept


# ---------------------------------------------------------------- envelopes and alignment
def envelope(path: Path, start: float = 0.0, length: float | None = None):
    """Log loudness at ENV_RATE frames/s of the file's sound (numpy float32), or None without sound."""
    import numpy as np

    cmd = [_bin("ffmpeg"), "-v", "error", "-nostdin"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path)]
    if length:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]
    hop = 8000 // ENV_RATE
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    vals, rest = [], b""
    assert p.stdout
    while True:
        chunk = p.stdout.read(hop * 2 * 4096)
        if not chunk:
            break
        buf = rest + chunk
        n = len(buf) // (hop * 2)
        if n:
            a = np.frombuffer(buf[: n * hop * 2], dtype="<i2").astype(np.float32).reshape(n, hop)
            vals.append(np.log1p(np.sqrt((a * a).mean(axis=1))))
        rest = buf[n * hop * 2:]
    p.wait()
    if not vals:
        return None
    env = np.concatenate(vals)
    return env if env.size and float(env.std()) > 1e-6 else None


def align(stored, downloaded) -> tuple[float, float] | None:
    """(offset in seconds of `stored` inside `downloaded`, normalised correlation 0..1), FFT cross-correlation."""
    import numpy as np

    s = np.asarray(stored, dtype=np.float64)
    d = np.asarray(downloaded, dtype=np.float64)
    m, n = len(s), len(d)
    if m < 10 or n < m:
        return None
    s = (s - s.mean()) / (s.std() + 1e-9)
    size = 1 << int(np.ceil(np.log2(n + m)))
    corr = np.fft.irfft(np.fft.rfft(d, size) * np.conj(np.fft.rfft(s, size)), size)[: n - m + 1]
    cs = np.concatenate([[0.0], np.cumsum(d)])
    cs2 = np.concatenate([[0.0], np.cumsum(d * d)])
    mean = (cs[m:] - cs[:-m]) / m
    var = np.maximum((cs2[m:] - cs2[:-m]) / m - mean ** 2, 1e-12)
    ncc = corr / (m * np.sqrt(var))
    k = int(np.argmax(ncc))
    frac = 0.0
    if 0 < k < len(ncc) - 1:  # parabolic peak: sub-frame offset
        a, b, c = ncc[k - 1], ncc[k], ncc[k + 1]
        den = a - 2 * b + c
        frac = 0.5 * (a - c) / den if den else 0.0
    return (k + frac) / ENV_RATE, float(ncc[k])


# ---------------------------------------------------------------- delete
def manifest_dir(pdir: Path) -> Path:
    return pdir / OFF_DIR


def _env_file(pdir: Path, rel: str) -> Path:
    return manifest_dir(pdir) / "env" / (rel.replace("/", "__") + ".npy")


def write_note(pdir: Path) -> None:
    """FOOTAGE_MOVED.md: the files of this project that aren't on this machine any more."""
    gone = missing(pdir)
    note = pdir / NOTE
    if not gone:
        note.unlink(missing_ok=True)
        return
    on_mini = sorted(r for r, e in gone.items() if e.get("kind") == "offloaded")
    in_drive = sorted(r for r, e in gone.items() if e.get("kind") == "drive")
    deleted = sorted(r for r, e in gone.items() if e.get("kind") not in ("offloaded", "drive"))
    lines = ["# Footage not on this machine (edit-engine assetclean)", "",
             "Whole jobs get it back on their own (the mini's copy, Google Drive, or a fresh download). To have it here:",
             f"`.venv/bin/python -m edit_engine.assetclean restore {pdir.name}`", ""]
    if on_mini:
        lines += [f"## On the Mac mini ({len(on_mini)})", *[f"- {r}" for r in on_mini], ""]
    if in_drive:
        lines += [f"## In Google Drive ({len(in_drive)})", *[f"- {r}" for r in in_drive], ""]
    if deleted:
        lines += [f"## Deleted, downloadable again ({len(deleted)})",
                  *[f"- {r} ({gone[r].get('url', '')})" for r in deleted], ""]
    note.write_text("\n".join(lines))


def read_manifests(pdir: Path) -> dict[str, dict]:
    """Every host's deleted-file entries, newest per file."""
    out: dict[str, dict] = {}
    for m in sorted(manifest_dir(pdir).glob("*.json")):
        try:
            data = json.loads(m.read_text())
        except (OSError, ValueError):
            continue
        for e in data.get("files", []):
            if e.get("rel") and (e["rel"] not in out or e.get("deleted", "") > out[e["rel"]].get("deleted", "")):
                out[e["rel"]] = e
    return out


def delete_project(project: str, victims: list[Victim], paths: Paths, *, host: str | None = None,
                   log_prefix: str | None = None) -> int:
    """Write the manifest (and envelopes) first, then delete; returns bytes freed. Logs each file."""
    import numpy as np

    host = host or host_name()
    pdir = paths.assets / project
    mdir = manifest_dir(pdir)
    mfile = mdir / f"{host}.json"
    try:
        data = json.loads(mfile.read_text())
    except (OSError, ValueError):
        data = {"project": project, "host": host, "files": []}
    entries = {e["rel"]: e for e in data.get("files", [])}
    stamp = time.strftime("%Y-%m-%d %H:%M")
    freed = 0
    lines = []
    for v in victims:
        f = pdir / v.rel
        if not f.exists():
            continue
        if v.kind in ("download", "trimmed"):
            if v.audio:
                env = envelope(f)
                if env is not None:
                    ef = _env_file(pdir, v.rel)
                    ef.parent.mkdir(parents=True, exist_ok=True)
                    np.save(ef, env.astype(np.float16))
                elif v.kind == "trimmed":
                    continue  # no usable sound to find the span again: keep it
            entries[v.rel] = {**asdict(v), "deleted": stamp}
            mdir.mkdir(parents=True, exist_ok=True)
            data["files"] = sorted(entries.values(), key=lambda e: e["rel"])
            tmp = mfile.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
            tmp.replace(mfile)
        try:
            f.unlink()
        except OSError:
            continue
        freed += v.bytes
        where = log_prefix or f"{host}:"
        lines.append(f"{stamp}\t{where}assets/{project}/{v.rel}\t{v.bytes}\t{v.kind}\t{v.url}\n")
    if lines:
        paths.log.parent.mkdir(parents=True, exist_ok=True)
        with paths.log.open("a") as fh:
            fh.writelines(lines)
        write_note(pdir)
    return freed


# ---------------------------------------------------------------- restore
def _ytdlp(url: str, out_tmpl: str, fmt: str, section: tuple[float, float] | None, video: bool,
           exact_cuts: bool = True) -> None:
    base = [_bin("yt-dlp"), "--no-playlist", "--no-progress", "-q", "-o", out_tmpl]
    if video:
        base += ["-f", (f"{fmt}/" if fmt else "") + "bv*+ba/b", "-S", "res,fps", "--merge-output-format", "mp4"]
    if section:
        base += ["--download-sections", f"*{section[0]:.2f}-{section[1]:.2f}"]
        if exact_cuts:  # a re-encode at the cut; not needed when the sound envelope finds the span
            base += ["--force-keyframes-at-cuts"]
    last = None
    for extra in (["--cookies-from-browser", "chrome"], []):  # cookies pass YouTube's bot check (user OK'd)
        r = subprocess.run(base + extra + [url], capture_output=True, text=True)
        if r.returncode == 0:
            return
        last = r.stderr.strip()[-400:]
    raise RuntimeError(f"yt-dlp failed for {url}: {last}")


def download(entry: dict, dest_dir: Path, pad: float = 8.0, aligned: bool = False) -> tuple[Path, float]:
    """Fetch the source for a manifest entry -> (file, where the entry's span may start inside it, seconds)."""
    sec = entry.get("section")
    want = None
    lead = 0.0
    if sec:
        a = max(0.0, float(sec[0]) - pad)
        want = (a, float(sec[1]) + pad + 12)
        lead = float(sec[0]) - a
    _ytdlp(entry["url"], str(dest_dir / "dl.%(ext)s"), entry.get("format_id", ""), want, True, not aligned)
    got = sorted(dest_dir.glob("dl.*"), key=lambda p: p.stat().st_size)
    if not got:
        raise RuntimeError("yt-dlp wrote nothing")
    return got[-1], lead


def restore_file(pdir: Path, entry: dict, *, fetch=None) -> Path:
    """Download one deleted file again and put the exact original span back at its path."""
    fetch = fetch or download
    target = pdir / entry["rel"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if entry.get("kind") in ("offloaded", "drive"):
        return copy_from_mini(pdir, entry)
    with tempfile.TemporaryDirectory(dir=pdir, prefix=".restore-") as td:
        tdir = Path(td)
        aligned = _env_file(pdir, entry["rel"]).exists()
        src, lead = (fetch(entry, tdir, aligned=True) if aligned and fetch is download else fetch(entry, tdir))
        dur = float(entry.get("duration") or 0.0)
        if entry.get("kind") == "download" and not entry.get("section"):  # the whole video: no cut needed
            got_dur, _ = probe(src)
            if dur and abs(got_dur - dur) > max(1.5, 0.01 * dur):
                raise RuntimeError(f"{entry['rel']}: download is {got_dur:.1f} s, the original {dur:.1f} s")
            shutil.move(str(src), target)
            return target
        ef = _env_file(pdir, entry["rel"])
        offset = None
        if ef.exists():
            import numpy as np

            stored = np.load(ef).astype(np.float32)
            got = envelope(src)
            res = align(stored, got) if got is not None else None
            if not res or res[1] < 0.8:
                raise RuntimeError(f"{entry['rel']}: the download doesn't contain the original span "
                                   f"(match {res[1] if res else 0:.2f})")
            offset = res[0]
        elif not entry.get("section"):
            raise RuntimeError(f"{entry['rel']}: no sound envelope to find the span")
        start = offset if offset is not None else lead
        tmp = tdir / ("cut" + target.suffix)
        r = subprocess.run([_bin("ffmpeg"), "-v", "error", "-nostdin", "-y", "-ss", f"{start:.3f}", "-i", str(src),
                            "-t", f"{dur:.3f}", "-map", "0:v:0?", "-map", "0:a:0?", "-c:v", "libx264", "-crf", "12",
                            "-preset", "fast", "-threads", "4", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k",
                            "-movflags", "+faststart", str(tmp)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"{entry['rel']}: cutting the span failed: {r.stderr.strip()[-300:]}")
        shutil.move(str(tmp), target)
    return target


def missing(pdir: Path) -> dict[str, dict]:
    return {rel: e for rel, e in read_manifests(pdir).items()
            if e.get("kind") in ("download", "trimmed", "offloaded", "drive") and not (pdir / rel).exists()}


def restore(project: str, paths: Paths | None = None, *, skip: set[str] | None = None, fetch=None,
            say=print) -> tuple[list[str], list[str]]:
    """Download every deleted file of a project that isn't here (minus `skip`). (restored, failed messages)."""
    paths = paths or Paths()
    pdir = paths.assets / project
    done, failed = [], []
    todo = {rel: e for rel, e in missing(pdir).items() if not (skip and rel in skip)}
    in_drive = sorted(rel for rel, e in todo.items() if e.get("kind") == "drive")
    if in_drive and fetch is None:  # all at once; copy_from_mini then finds each one on the mini
        from . import drivestore

        h = mini_host()
        try:
            if h:
                drivestore.ensure_on_mini(h, {project: in_drive})
        except Exception as exc:  # noqa: BLE001 - each file reports for itself below
            say(f"assetclean: {exc}")
    for rel, e in sorted(todo.items()):
        say(f"assetclean: restoring assets/{project}/{rel} from {e.get('url') or ('Google Drive' if e.get('kind') == 'drive' else 'the mini')}")
        try:
            restore_file(pdir, e, fetch=fetch or download)
            done.append(rel)
        except Exception as exc:  # noqa: BLE001 - report each and go on: the job may not need this one
            failed.append(f"{rel}: {exc}")
            say(f"assetclean: could not restore {rel}: {exc}")
    if done:
        write_note(pdir)
    return done, failed


def job_projects(inputs: list[Path], paths: Paths | None = None) -> set[str]:
    """Projects a whole job will read: assets/<project> args, and what named job dirs / specs / plans read."""
    paths = paths or Paths()
    out: set[str] = set()
    for p in inputs:
        try:
            rel = p.resolve().relative_to(paths.root)
        except (ValueError, OSError):
            continue
        if len(rel.parts) > 1 and rel.parts[0] == "assets":
            out.add(rel.parts[1])
        files = [p] if p.is_file() else [f for n in ("plan.json", "spec.json") for f in p.rglob(n)
                                         if not (set(f.relative_to(p).parts) & JOB_SKIP)][:50] if p.is_dir() else []
        for f in files:
            if f.suffix == ".json" and f.stat().st_size < 20_000_000:
                out |= {pr for pr, _ in asset_refs(f.read_text(errors="ignore"))}
    return {x for x in out if x not in PROTECTED and (paths.assets / x).is_dir()}


def restore_for_job(projects: set[str], *, remote_has=None, paths: Paths | None = None, say=None) -> set[str]:
    """Before a whole job: put back deleted footage of its projects that neither this Mac nor (when the job runs
    there) the mini still has. Returns the projects that got files back (so the upload sends them)."""
    paths = paths or Paths()
    say = say or (lambda m: print(m, file=sys.stderr, flush=True))
    touched: set[str] = set()
    if os.environ.get("EDIT_ENGINE_RESTORE", "").lower() in ("off", "0", "no"):  # tests set it
        return touched
    for pr in sorted(projects):
        gone = missing(paths.assets / pr)
        if not gone:
            continue
        skip: set[str] = set()
        if remote_has is not None:
            try:
                skip = set(remote_has(pr, sorted(gone)))
            except Exception as exc:  # noqa: BLE001 - can't ask: restore all of it
                say(f"assetclean: couldn't check the mini's copy of {pr} ({exc}); restoring here")
        todo = set(gone) - skip
        if not todo:
            continue
        say(f"assetclean: {len(todo)} deleted footage file(s) of {pr} are needed again; downloading")
        done, failed = restore(pr, paths, skip=skip, say=say)
        if done:
            touched.add(pr)
        if failed:
            say(f"assetclean: {len(failed)} file(s) of {pr} could not be restored; the job goes on without them")
    return touched


# ---------------------------------------------------------------- the mini
def _ssh(h: str, cmd: str, stdin: str | None = None, timeout: float = 1800) -> subprocess.CompletedProcess:
    from .remote import SSH_OPTS

    return subprocess.run(["ssh", *SSH_OPTS, h, cmd], input=stdin, capture_output=True, text=True, timeout=timeout)


def mini_host() -> str | None:
    from . import remote

    return remote.first_reachable()


def mini_has(h: str, project: str, rels: list[str]) -> list[str]:
    """Which of these project files exist on the mini."""
    payload = "\n".join(rels)
    r = _ssh(h, f"cd {MINI_REPO}/assets/{shlex.quote(project)} 2>/dev/null && while IFS= read -r f; do "
                f"[ -f \"$f\" ] && printf '%s\\n' \"$f\"; done; true", stdin=payload + "\n", timeout=120)
    return [ln for ln in r.stdout.splitlines() if ln]


def push_code(h: str) -> None:
    """The mini runs this module from its own checkout; send it this file (every whole job sends all of src/)."""
    from .remote import SSH_OPTS

    subprocess.run(["rsync", "-a", "-e", "ssh " + " ".join(SSH_OPTS), str(Path(__file__)),
                    f"{h}:{MINI_REPO}/src/edit_engine/assetclean.py"], check=True, capture_output=True, timeout=300)


def run_on_mini(h: str, projects: dict[str, list[str]], *, dry: bool, quiet_hours: float) -> dict:
    """`apply` on the mini for these projects ({project: files plans read}); returns its JSON report."""
    push_code(h)
    payload = json.dumps({"projects": projects, "dry": dry, "quiet_hours": quiet_hours})
    r = _ssh(h, f"cd {MINI_REPO} && nice -n 10 .venv/bin/python -m edit_engine.assetclean apply", stdin=payload)
    if r.returncode != 0:
        raise RuntimeError(f"apply on {h} failed: {r.stderr.strip()[-500:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def apply_here(payload: dict, paths: Paths | None = None) -> dict:
    """Mini side: delete what can go for projects this Mac found finished, after the mini's own checks (no process
    of its own uses them, nothing of theirs changed there within the quiet period)."""
    paths = paths or Paths()
    dry = bool(payload.get("dry"))
    quiet = float(payload.get("quiet_hours", QUIET_HOURS))
    jobs = scan_jobs(paths)
    procs = running_commands()
    now = time.time()
    report: dict = {"host": host_name(), "projects": {}}
    for pr, refs in payload.get("projects", {}).items():
        pdir = paths.assets / pr
        if pr in PROTECTED:
            continue
        if not pdir.is_dir():
            report["projects"][pr] = {"freed": 0, "files": [], "kept_bytes": 0}
            continue
        mine = [j for j in jobs.values() if pr in j.projects]
        busy = busy_in(procs, pr, {j.path.name for j in mine})
        t = max([newest_file(pdir)] + [j.newest for j in mine])
        if busy or t > now - quiet * 3600:
            report["projects"][pr] = {"skipped": busy or f"changed {(now - t) / 3600:.1f} h ago here"}
            continue
        referenced = set(refs) | {rel for j in mine for p, rel in j.refs if p == pr}
        victims, kept = plan_project(pdir, referenced)
        freed = sum(v.bytes for v in victims) if dry else delete_project(pr, victims, paths)
        report["projects"][pr] = {"freed": freed, "files": [[v.rel, v.bytes, v.kind] for v in victims],
                                  "kept_bytes": sum(b for _, b, _ in kept)}
    return report


def pull_manifests(h: str, projects: list[str], paths: Paths) -> None:
    """The mini's manifests and envelopes come here, so a restore on this Mac knows what the mini deleted."""
    from .remote import SSH_OPTS

    for pr in projects:
        dst = paths.assets / pr / OFF_DIR
        dst.mkdir(parents=True, exist_ok=True)
        subprocess.run(["rsync", "-a", "--update", "-e", "ssh " + " ".join(SSH_OPTS),
                        f"{h}:{MINI_REPO}/assets/{pr}/{OFF_DIR}/", f"{dst}/"], capture_output=True, timeout=300)


# ---------------------------------------------------------------- moving this Mac's copies to the mini
def fingerprint(f: Path, chunk: int = 1 << 20) -> str:
    """Size + SHA-256 of the first, middle and last MiB: tells a copy from a different or cut-short file in
    milliseconds, without reading gigabytes on both machines."""
    import hashlib

    size = f.stat().st_size
    h = hashlib.sha256(str(size).encode())
    with f.open("rb") as fh:
        for pos in sorted({0, max(0, size // 2 - chunk // 2), max(0, size - chunk)}):
            fh.seek(pos)
            h.update(fh.read(chunk))
    return f"{size}:{h.hexdigest()[:32]}"


def offload_candidates(pdir: Path) -> list[str]:
    """Media files this Mac may hand to the mini: outside music/ and stills/ (local pages play them), not
    leftovers, at least OFFLOAD_MIN_BYTES."""
    out = []
    for dirpath, dirnames, filenames in os.walk(pdir):
        if Path(dirpath) == pdir:
            dirnames[:] = [d for d in dirnames if d not in KEEP_TOP]
        dirnames[:] = [d for d in dirnames if not d.startswith(".restore-")]
        for name in filenames:
            f = Path(dirpath) / name
            if (f.suffix.lower() in MEDIA and not JUNK.search(name) and not name.startswith(".")
                    and not f.is_symlink() and f.is_file() and f.stat().st_size >= OFFLOAD_MIN_BYTES):
                out.append(str(f.relative_to(pdir)))
    return sorted(out)


def fingerprints_here(payload: dict, paths: Paths | None = None) -> dict:
    """{"files": {project: {rel: fingerprint}}, "free": bytes free} for the files asked about that exist here."""
    paths = paths or Paths()
    out: dict = {}
    for pr, rels in payload.get("projects", {}).items():
        got = {}
        for rel in rels:
            f = paths.assets / pr / rel
            try:
                if f.is_file() and not f.is_symlink():
                    got[rel] = fingerprint(f)
            except OSError:
                pass
        out[pr] = got
    return {"files": out, "free": shutil.disk_usage(paths.root).free}


def mini_fingerprints(h: str, projects: dict[str, list[str]]) -> dict:
    push_code(h)
    r = _ssh(h, f"cd {MINI_REPO} && nice -n 10 .venv/bin/python -m edit_engine.assetclean fingerprint",
             stdin=json.dumps({"projects": projects}))
    if r.returncode != 0:
        raise RuntimeError(f"fingerprint on {h} failed: {r.stderr.strip()[-500:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def copy_to_mini(h: str, project: str, rels: list[str], paths: Paths) -> None:
    from .remote import SSH_OPTS

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as lst:
        lst.write("".join(f"{project}/{r}\n" for r in rels))
    try:
        subprocess.run(["rsync", "-a", f"--files-from={lst.name}", "-e", "ssh " + " ".join(SSH_OPTS),
                        f"{paths.assets}/", f"{h}:{MINI_REPO}/assets/"], check=True, capture_output=True,
                       timeout=7200)
    finally:
        os.unlink(lst.name)


def copy_from_mini(pdir: Path, entry: dict) -> Path:
    """An offloaded file back from the mini (a job running here needs it), by way of Drive when the mini stored it."""
    from . import drivestore
    from .remote import SSH_OPTS

    h = mini_host()
    if not h:
        raise RuntimeError(f"{entry['rel']} is on the mini, which doesn't answer ssh")
    drivestore.ensure_on_mini(h, {pdir.name: [entry["rel"]]})
    target = pdir / entry["rel"]
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.fromini")
    r = subprocess.run(["rsync", "-a", "-e", "ssh " + " ".join(SSH_OPTS),
                        f"{h}:{MINI_REPO}/assets/{pdir.name}/{entry['rel']}", str(tmp)], capture_output=True,
                       text=True, timeout=7200)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{entry['rel']}: copy from the mini failed: {r.stderr.strip()[-300:]}")
    if entry.get("fingerprint") and fingerprint(tmp) != entry["fingerprint"]:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{entry['rel']}: the mini's copy changed since it was offloaded")
    if entry.get("kind") == "drive" and drivestore.md5(tmp) != entry["md5"]:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{entry['rel']}: the copy differs from the one put in Drive")
    tmp.replace(target)
    return target


def offload_project(project: str, rels_fp: dict[str, str], paths: Paths) -> int:
    """Delete this Mac's copies whose fingerprint the mini's copy matches; manifest + offload log. Bytes freed."""
    pdir = paths.assets / project
    mfile = manifest_dir(pdir) / "macbook.json"
    try:
        data = json.loads(mfile.read_text())
    except (OSError, ValueError):
        data = {"project": project, "host": "macbook", "files": []}
    entries = {e["rel"]: e for e in data.get("files", [])}
    stamp = time.strftime("%Y-%m-%d %H:%M")
    freed, lines = 0, []
    for rel, fp in sorted(rels_fp.items()):
        f = pdir / rel
        try:
            if fingerprint(f) != fp:
                continue  # changed since it was compared: next run
            size = f.stat().st_size
        except OSError:
            continue
        old = entries.get(rel, {})
        entries[rel] = {**{k: old[k] for k in ("url", "format_id", "section", "duration") if k in old},
                        "rel": rel, "bytes": size, "kind": "offloaded", "fingerprint": fp, "deleted": stamp}
        manifest_dir(pdir).mkdir(parents=True, exist_ok=True)
        data["files"] = sorted(entries.values(), key=lambda e: e["rel"])
        tmp = mfile.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
        tmp.replace(mfile)
        f.unlink()
        freed += size
        lines.append(f"{stamp}\tmini:{MINI_REPO}/assets/{project}/{rel}\t{size}\n")
    if lines:
        paths.offload_log.parent.mkdir(parents=True, exist_ok=True)
        with paths.offload_log.open("a") as fh:
            fh.writelines(lines)
        write_note(pdir)
    return freed


def offload(paths: Paths, projects: list[str], *, dry: bool, floor_gb: float = MINI_FLOOR_GB) -> dict:
    """Move this Mac's footage of these projects to the mini: copies the mini already holds go at once; files only
    this Mac has are copied up first while the mini keeps floor_gb free. Nothing is lost: the mini keeps them."""
    report: dict = {"freed": 0, "copied": 0, "projects": {}, "left": 0}
    cands = {pr: offload_candidates(paths.assets / pr) for pr in projects}
    cands = {pr: c for pr, c in cands.items() if c}
    if not cands:
        return report
    h = mini_host()
    if not h:
        print("assetclean: the mini doesn't answer ssh; nothing moved")
        return report
    remote = mini_fingerprints(h, cands)
    free = float(remote.get("free", 0))
    to_copy: dict[str, list[str]] = {}
    matched: dict[str, dict[str, str]] = {}
    for pr, rels in cands.items():
        theirs = remote["files"].get(pr, {})
        for rel in rels:
            f = paths.assets / pr / rel
            if rel in theirs:
                if fingerprint(f) == theirs[rel]:
                    matched.setdefault(pr, {})[rel] = theirs[rel]
                # else: two different files under one name; leave both alone
            else:
                to_copy.setdefault(pr, []).append(rel)
    budget = free - floor_gb * 1e9
    for pr, rels in sorted(to_copy.items()):
        sizes = {r: (paths.assets / pr / r).stat().st_size for r in rels}
        fit, used = [], 0
        for r in rels:
            if used + sizes[r] <= budget:
                fit.append(r)
                used += sizes[r]
        report["left"] += sum(sizes.values()) - used
        if not fit:
            continue
        budget -= used
        report["copied"] += used
        if dry:
            matched.setdefault(pr, {}).update({r: "" for r in fit})
            continue
        copy_to_mini(h, pr, fit, paths)
        again = mini_fingerprints(h, {pr: fit})["files"].get(pr, {})
        for r in fit:
            if r in again and again[r] == fingerprint(paths.assets / pr / r):
                matched.setdefault(pr, {})[r] = again[r]
    for pr, rels_fp in sorted(matched.items()):
        size = sum((paths.assets / pr / r).stat().st_size for r in rels_fp)
        freed = size if dry else offload_project(pr, rels_fp, paths)
        report["projects"][pr] = freed
        report["freed"] += freed
    return report


# ---------------------------------------------------------------- the one-shot / auto run
def all_projects(paths: Paths) -> list[str]:
    return sorted(p.name for p in paths.assets.iterdir()
                  if p.is_dir() and not p.name.startswith(".") and p.name not in PROTECTED)


def _gb(n: float) -> str:
    return f"{n / 1e9:.2f} GB"


def run(paths: Paths | None = None, *, dry: bool = False, mini: bool = True, only: list[str] | None = None,
        quiet_hours: float = QUIET_HOURS, max_projects: int | None = None, verbose: bool = False,
        facts: Facts | None = None, include_unrated: bool | None = None, move: bool = True) -> dict:
    if include_unrated is None:
        include_unrated = os.environ.get("EDIT_ENGINE_ASSETCLEAN_UNRATED", "") in ("1", "on", "yes")
    paths = paths or Paths()
    facts = facts or gather(paths)
    projects = only or all_projects(paths)
    finished = []
    for pr in projects:
        st = project_status(pr, paths, facts, quiet_hours=quiet_hours, include_unrated=include_unrated)
        if st.finished:
            finished.append(pr)
        elif verbose or only:
            print(f"  {pr}: in progress or not finished ({'; '.join(st.reasons)})")
    # projects already cleaned on both machines and unchanged since are skipped (a fresh file brings them back)
    done_file = paths.root / "work" / ".assetclean_done.json"
    try:
        done = json.loads(done_file.read_text())
    except (OSError, ValueError):
        done = {}
    sig = {pr: int(newest_file(paths.assets / pr)) for pr in finished}
    if not only:
        finished = [pr for pr in finished if done.get(pr) != sig[pr]]
    if max_projects is not None:
        finished = finished[:max_projects]
    word = "would free" if dry else "freed"
    print(f"assetclean: {len(finished)} finished project(s) to check of {len(projects)}"
          f"{' (dry run)' if dry else ''}")
    refs = {pr: sorted({rel for j in facts.jobs.values() for p, rel in j.refs if p == pr}) for pr in finished}
    total_here, report = 0, {"macbook": {}, "mini": {}}
    for pr in finished:
        victims, kept = plan_project(paths.assets / pr, set(refs[pr]))
        if not victims:
            continue
        freed = sum(v.bytes for v in victims) if dry else delete_project(pr, victims, paths)
        total_here += freed
        report["macbook"][pr] = freed
        kept_b = sum(b for _, b, _ in kept)
        print(f"  {pr}: {word} {_gb(freed)} here ({len(victims)} files"
              f"{f'; {_gb(kept_b)} of video kept, no source recorded' if kept_b else ''})")
    print(f"assetclean: this Mac: {word} {_gb(total_here)}")
    total_mini = 0
    settled = set(finished) if not mini else set()
    if mini and finished:
        h = mini_host()
        if not h:
            print("assetclean: the mini doesn't answer ssh; its copies wait for the next run")
        else:
            try:
                rep = run_on_mini(h, refs, dry=dry, quiet_hours=quiet_hours)
            except Exception as exc:  # noqa: BLE001
                print(f"assetclean: mini: {exc}")
                rep = {"projects": {}}
            lines = []
            for pr, r in sorted(rep.get("projects", {}).items()):
                if "skipped" in r:
                    print(f"  mini {pr}: skipped ({r['skipped']})")
                    continue
                settled.add(pr)
                total_mini += r.get("freed", 0)
                report["mini"][pr] = r.get("freed", 0)
                if r.get("freed"):
                    print(f"  mini {pr}: {word} {_gb(r['freed'])} ({len(r['files'])} files)")
                if not dry:
                    stamp = time.strftime("%Y-%m-%d %H:%M")
                    lines += [f"{stamp}\tmini:assets/{pr}/{rel}\t{b}\t{kind}\t\n" for rel, b, kind in r["files"]]
            if lines:
                with paths.log.open("a") as fh:
                    fh.writelines(lines)
            if not dry:
                pull_manifests(h, [p for p, f in report["mini"].items() if f], paths)
            print(f"assetclean: mini: {word} {_gb(total_mini)}")
    if not dry and settled:
        done.update({pr: int(newest_file(paths.assets / pr)) for pr in settled})
        done_file.parent.mkdir(parents=True, exist_ok=True)
        done_file.write_text(json.dumps(done, indent=1, sort_keys=True) + "\n")
    moved = 0
    if move and mini:
        moved = _move_pass(paths, facts, projects, done, dry=dry, quiet_hours=quiet_hours, only=bool(only),
                           max_projects=max_projects)
        if not dry:
            done_file.parent.mkdir(parents=True, exist_ok=True)
            done_file.write_text(json.dumps(done, indent=1, sort_keys=True) + "\n")
    report["total"] = {"macbook": total_here, "mini": total_mini, "moved": moved}
    return report


def move_sig(pdir: Path) -> str:
    """What the move pass would look at in pdir: every offload candidate's path, size and mtime, hashed. Unlike
    newest_file it changes when a file comes back with an old mtime (copy_from_mini and rsync -a keep it), so a
    project whose files returned from the mini is checked again instead of being skipped for good."""
    import hashlib

    h = hashlib.sha256()
    n = 0
    for rel in offload_candidates(pdir):
        try:
            st = (pdir / rel).stat()
        except OSError:
            continue
        h.update(f"{rel}\0{st.st_size}\0{int(st.st_mtime)}\n".encode())
        n += 1
    return f"{n}:{h.hexdigest()[:16]}"


def _move_pass(paths: Paths, facts: Facts, projects: list[str], done: dict, *, dry: bool, quiet_hours: float,
               only: bool, max_projects: int | None) -> int:
    """This Mac's footage of every rendered, quiet project goes to the mini (rated or not: nothing is lost), and so
    does a project's without a render once nothing touched it for drivestore.UNRENDERED_QUIET_HOURS."""
    from . import drivestore

    idle = {} if drivestore.held(paths) else drivestore.ready_projects(paths, facts)
    ready = [pr for pr in projects if pr in idle
             or project_status(pr, paths, facts, quiet_hours=quiet_hours, include_unrated=True).finished]
    sig = {pr: move_sig(paths.assets / pr) for pr in ready}
    if not only:
        ready = [pr for pr in ready if done.get(f"move:{pr}") != sig[pr]]
    if max_projects is not None:
        ready = ready[:max_projects]
    word = "would move" if dry else "moved"
    try:
        rep = offload(paths, ready, dry=dry)
    except Exception as exc:  # noqa: BLE001 - the mini went away mid-way: next run
        print(f"assetclean: moving to the mini stopped: {exc}")
        return 0
    for pr, b in sorted(rep["projects"].items()):
        print(f"  {pr}: {word} {_gb(b)} to the mini")
    extra = f", {_gb(rep['copied'])} of it copied up first" if rep["copied"] else ""
    left = f"; {_gb(rep['left'])} only on this Mac stays (mini at its {MINI_FLOOR_GB:g} GB floor)" if rep["left"] else ""
    print(f"assetclean: this Mac: {word} {_gb(rep['freed'])} to the mini ({len(ready)} rendered project(s){extra}){left}")
    if not dry and not rep["left"]:
        done.update({f"move:{pr}": move_sig(paths.assets / pr) for pr in ready})
    return rep["freed"]


def auto(paths: Paths | None = None) -> None:
    """The newpage_refresh.sh hook: a real run at most every AUTO_EVERY_MIN minutes. Off: EDIT_ENGINE_ASSETCLEAN=off."""
    paths = paths or Paths()
    if os.environ.get("EDIT_ENGINE_ASSETCLEAN", "").lower() in ("off", "0", "no"):
        return
    stamp = paths.root / "work" / ".assetclean_last"
    if stamp.exists() and time.time() - stamp.stat().st_mtime < AUTO_EVERY_MIN * 60:
        return
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()
    print(time.strftime("%F %T"), "assetclean auto")
    try:
        run(paths, max_projects=20)
    except RuntimeError as exc:
        print(f"assetclean: not run: {exc}")
    if paths.root != ROOT:
        return  # tests
    from . import drivestore, renderclean  # reviewed renders in output/ move to the mini too (2026-12-02)

    try:
        rep = renderclean.offload()
        if rep["files"]:
            print(f"renderclean: moved {rep['files']} reviewed renders to the mini, {_gb(rep['freed'])} freed here")
    except Exception as exc:  # noqa: BLE001
        print(f"renderclean: not run: {exc}")
    try:  # last: what both passes just handed to the mini can go on to Drive once it is idle there
        drivestore.auto(paths, gather(paths))
    except Exception as exc:  # noqa: BLE001
        print(f"drivestore: not run: {exc}")


def status(paths: Paths, projects: list[str], quiet_hours: float) -> None:
    facts = gather(paths)
    for pr in projects or all_projects(paths):
        st = project_status(pr, paths, facts, quiet_hours=quiet_hours)
        if st.finished:
            victims, kept = plan_project(paths.assets / pr)
            print(f"{pr}: FINISHED, {_gb(sum(v.bytes for v in victims))} can go"
                  f"{f', {_gb(sum(b for _, b, _ in kept))} of video kept (no source)' if kept else ''}")
        else:
            print(f"{pr}: keep ({'; '.join(st.reasons)})")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.assetclean", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    s.add_argument("projects", nargs="*")
    s.add_argument("--quiet-hours", type=float, default=QUIET_HOURS)
    r = sub.add_parser("run")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--no-mini", action="store_true")
    r.add_argument("--only", default="")
    r.add_argument("--quiet-hours", type=float, default=QUIET_HOURS)
    r.add_argument("--max-projects", type=int)
    r.add_argument("-v", "--verbose", action="store_true")
    r.add_argument("--include-unrated", action="store_true",
                   help="also clean projects whose renders aren't rated yet (footage is restored on a rerender)")
    sub.add_parser("auto")
    rs = sub.add_parser("restore")
    rs.add_argument("project")
    r.add_argument("--no-move", action="store_true", help="don't move this Mac's copies to the mini")
    sub.add_parser("apply")  # the mini side; JSON on stdin
    sub.add_parser("fingerprint")  # the mini side; JSON on stdin
    a = ap.parse_args(argv)
    if a.cmd == "status":
        status(Paths(), a.projects, a.quiet_hours)
    elif a.cmd == "run":
        run(dry=a.dry_run, mini=not a.no_mini, only=[x for x in a.only.split(",") if x] or None,
            quiet_hours=a.quiet_hours, max_projects=a.max_projects, verbose=a.verbose,
            include_unrated=a.include_unrated or None, move=not a.no_move)
    elif a.cmd == "auto":
        auto()
    elif a.cmd == "restore":
        done, failed = restore(a.project)
        print(f"restored {len(done)}, failed {len(failed)}")
        sys.exit(1 if failed else 0)
    elif a.cmd == "apply":
        print(json.dumps(apply_here(json.loads(sys.stdin.read()))))
    elif a.cmd == "fingerprint":
        print(json.dumps(fingerprints_here(json.loads(sys.stdin.read()))))


if __name__ == "__main__":
    main()

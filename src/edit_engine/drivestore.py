"""Idle footage and renders live in Google Drive; a job that needs them gets them back on the mini first.

The user, 2026-12-15 (both disks ~95% full, 5 TB of Drive nearly empty): "Yes, do all three", the first being to make
edit-engine fetch footage from Drive and then delete the local copies. The mini is the hub, as before: this Mac hands
footage and renders to the mini (assetclean.offload, renderclean.offload), and the mini hands what nobody uses to
Drive (remote `gdrive2:`, rclone; only the mini has to be signed in). Nothing is ever deleted from Drive here.

**Store** (`store`, on the mini): media files >= 1 MB of projects this Mac found idle (`ready_projects`), outside
music/ and stills/ (a shared library: other projects' jobs read it), and videos in output/ older than
RENDER_QUIET_HOURS. Each batch is uploaded, then Drive's own MD5 of every file must equal the local one before the
manifest entry is written and the local file is deleted. The mini checks for itself that no process uses the
project, nothing in it changed lately and no job asked for it lately (`.offloaded/in_use`, touched by every fetch).

**Manifest**: assets/<project>/.offloaded/drive.json and output/.offloaded/drive.json on the mini: rel, bytes, mtime,
md5. assetclean.read_manifests reads it like the others (kind "drive"); `pull_manifests` copies them to this Mac.

**Fetch** (`ensure`, on the mini): every whole job asks the mini for its projects before it starts (remotejob._upload);
what is missing there comes back from Drive, MD5 checked, with its old mtime (analysis caches are keyed by path + size
+ mtime, so they stay warm). A fetch that fails stops the job (exit 75 after the usual wait) instead of rendering
without its footage. A file this Mac wants back (assetclean / renderclean restore, postcopy) goes Drive -> mini -> here.

    .venv/bin/python -m edit_engine.drivestore status              # here: what is in Drive, what the mini could store
    .venv/bin/python -m edit_engine.drivestore run [--dry-run]     # store every idle project and old render now
    .venv/bin/python -m edit_engine.drivestore pull                # copy the mini's Drive manifests here

`assetclean auto` starts a store pass on the mini at most every STORE_EVERY_H hours. Off: EDIT_ENGINE_DRIVE=off
(fetches too); `touch work/.drivestore_hold` only pauses the automatic passes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from . import assetclean as ac
from .portable import exclusive

REMOTE = os.environ.get("EDIT_ENGINE_DRIVE_REMOTE", "gdrive2:mac-mini-offload/edit-engine")
MANIFEST = "drive.json"
IN_USE = "in_use"  # touched by every fetch: a project (or output/) a job just asked for is left alone
LOCK = "drive.lock"
HOLD = ".drivestore_hold"
QUIET_HOURS = 12.0  # a project with a render
UNRENDERED_QUIET_HOURS = 72.0  # one nobody has made an edit from yet
RENDER_QUIET_HOURS = 24.0
STORE_EVERY_H = 3.0
FLOOR_GB = 8.0  # a fetch never takes the mini below this much free space
OUTPUT = "output"  # the key for output/ where a project name is expected ("output" is no asset project)


class DriveError(RuntimeError):
    """Drive didn't give (or take) a file: not signed in, offline, or the file differs."""


def off() -> bool:
    from .config import standalone

    return standalone() or os.environ.get("EDIT_ENGINE_DRIVE", "").strip().lower() in ("off", "0", "no")


def held(paths: ac.Paths) -> bool:
    """work/.drivestore_hold: nothing new goes to Drive on its own; fetches still work."""
    return off() or (paths.root / "work" / HOLD).exists()


def base_dir(key: str, paths: ac.Paths) -> Path:
    return paths.output if key == OUTPUT else paths.assets / key


def drive_dir(key: str) -> str:
    return f"{REMOTE}/output" if key == OUTPUT else f"{REMOTE}/assets/{key}"


def manifest_file(base: Path) -> Path:
    return base / ac.OFF_DIR / MANIFEST


def read_manifest(base: Path) -> dict[str, dict]:
    try:
        return {e["rel"]: e for e in json.loads(manifest_file(base).read_text()).get("files", [])}
    except FileNotFoundError:
        return {}


def _write_manifest(base: Path, entries: dict[str, dict]) -> None:
    f = manifest_file(base)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"project": base.name, "host": "drive",
                               "files": [entries[r] for r in sorted(entries)]}, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(f)


def md5(f: Path) -> str:
    h = hashlib.md5()
    with f.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- rclone (on the mini)
def _rclone(args: list[str], timeout: float = 6 * 3600) -> subprocess.CompletedProcess:
    return subprocess.run([ac._bin("rclone"), *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          timeout=timeout)


def _with_list(rels: list[str], fn):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as lst:
        lst.write("".join(f"{r}\n" for r in rels))
    try:
        return fn(lst.name)
    finally:
        os.unlink(lst.name)


def _transfer(src: str, dst: str, rels: list[str]) -> None:
    r = _with_list(rels, lambda lst: _rclone(
        ["copy", src, dst, "--files-from-raw", lst, "--no-traverse", "--transfers", "4", "--checkers", "8",
         "--drive-chunk-size", "8M", "--retries", "5", "--low-level-retries", "20"]))
    if r.returncode != 0:
        raise DriveError(f"rclone copy {src}: {r.stderr.strip()[-400:]}")


def _drive_md5(key: str, rels: list[str]) -> dict[str, str]:
    r = _with_list(rels, lambda lst: _rclone(["lsjson", drive_dir(key), "-R", "--files-only", "--hash",
                                              "--hash-type", "md5", "--files-from-raw", lst, "--no-traverse"]))
    if r.returncode != 0:
        if "directory not found" in r.stderr:
            return {}
        raise DriveError(f"listing {drive_dir(key)}: {r.stderr.strip()[-400:]}")
    return {e["Path"]: e.get("Hashes", {}).get("md5", "") for e in json.loads(r.stdout or "[]")}


# ---------------------------------------------------------------- store (on the mini)
def _in_use_since(base: Path) -> float:
    try:
        return (base / ac.OFF_DIR / IN_USE).stat().st_mtime
    except OSError:
        return 0.0


@contextmanager
def _locked(base: Path):
    """One at a time per project: a fetch marking it in use + reading the manifest, a store writing the manifest +
    deleting. So a fetch either stops the delete or sees what it took."""
    (base / ac.OFF_DIR).mkdir(parents=True, exist_ok=True)
    with (base / ac.OFF_DIR / LOCK).open("a") as f, exclusive(f):
        yield


def _touch_in_use(base: Path) -> None:
    (base / ac.OFF_DIR / IN_USE).touch()


def render_candidates(output: Path, quiet_hours: float = RENDER_QUIET_HOURS, procs: list[str] | None = None) -> list[str]:
    """Videos in output/ that can live in Drive: old enough, a real file, not named by a running process."""
    procs = ac.running_commands() if procs is None else procs
    since, out = time.time() - quiet_hours * 3600, []
    for dirpath, dirnames, filenames in os.walk(output):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            f = Path(dirpath) / name
            if f.suffix.lower() not in ac.VIDEO or name.startswith(".") or f.is_symlink():
                continue
            try:
                st = f.stat()
            except OSError:
                continue
            rel = str(f.relative_to(output))
            # ctime too: a render copied here keeps its old mtime, and a job may be about to read it
            if (st.st_size >= ac.OFFLOAD_MIN_BYTES and max(st.st_mtime, st.st_ctime) < since
                    and not any(f"output/{rel}" in c for c in procs)):
                out.append(rel)
    return sorted(out)


def store_files(key: str, rels: list[str], paths: ac.Paths) -> int:
    """Upload, compare MD5 with Drive, write the manifest, then delete. Bytes freed. A file that changed while it
    was uploaded, or whose MD5 differs, stays."""
    base = base_dir(key, paths)
    before = {}
    for r in rels:
        try:
            st = (base / r).stat()
        except OSError:
            continue
        before[r] = (st.st_size, st.st_mtime_ns)
    if not before:
        return 0
    started = time.time()
    _transfer(str(base), drive_dir(key), sorted(before))
    theirs = _drive_md5(key, sorted(before))
    good: dict[str, dict] = {}
    stamp = time.strftime("%Y-%m-%d %H:%M")
    for r, sig in before.items():
        f = base / r
        digest = md5(f)
        st = f.stat()
        if (st.st_size, st.st_mtime_ns) == sig and theirs.get(r) == digest:
            good[r] = {"rel": r, "bytes": st.st_size, "mtime": st.st_mtime, "md5": digest, "kind": "drive",
                       "deleted": stamp}
    if not good:
        return 0
    freed = 0
    with _locked(base):
        if _in_use_since(base) >= started:  # a job asked for this project meanwhile: next pass
            return 0
        _write_manifest(base, {**read_manifest(base), **good})
        for r, e in good.items():
            f = base / r
            st = f.stat()
            if (st.st_size, st.st_mtime_ns) == before[r]:
                f.unlink()
                freed += e["bytes"]
    if key != OUTPUT:
        ac.write_note(base)
    return freed


def store_here(payload: dict, paths: ac.Paths | None = None, say=print) -> dict:
    """The mini's pass. payload: {"projects": {name: quiet hours}, "renders": bool, "dry": bool}."""
    paths = paths or ac.Paths()
    dry = bool(payload.get("dry"))
    report: dict = {"freed": 0, "projects": {}, "skipped": {}, "failed": {}}
    jobs = ac.scan_jobs(paths)
    work: list[tuple[str, list[str]]] = []
    for pr, quiet in sorted(payload.get("projects", {}).items()):
        base = paths.assets / pr
        if pr in ac.PROTECTED or not base.is_dir():
            continue
        rels = ac.offload_candidates(base)
        if not rels:
            continue
        mine = [j for j in jobs.values() if pr in j.projects]
        busy = ac.busy_in(ac.running_commands(), pr, {j.path.name for j in mine})
        t = max([ac.newest_file(base), _in_use_since(base)] + [j.newest for j in mine])
        if busy or t > time.time() - float(quiet) * 3600:
            report["skipped"][pr] = busy or f"used {(time.time() - t) / 3600:.1f} h ago here"
            continue
        work.append((pr, rels))
    if payload.get("renders"):
        rels = render_candidates(paths.output)
        work += [(OUTPUT, rels[i:i + 200]) for i in range(0, len(rels), 200)]
    for key, rels in work:
        base = base_dir(key, paths)
        if dry:
            freed = sum((base / r).stat().st_size for r in rels)
        elif ac.busy_in(ac.running_commands(), key, set()):
            report["skipped"][key] = "a process started using it"
            continue
        else:
            try:
                freed = store_files(key, rels, paths)
            except (DriveError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
                report["failed"][key] = str(exc)
                say(f"drivestore: {key}: {exc}")
                continue
            say(f"{time.strftime('%F %T')} drivestore: {key}: {ac._gb(freed)} to Drive ({len(rels)} files)")
        report["projects"][key] = report["projects"].get(key, 0) + freed
        report["freed"] += freed
    return report


# ---------------------------------------------------------------- fetch (on the mini)
def fetch_files(key: str, rels: list[str] | None, paths: ac.Paths) -> list[str]:
    """Bring this project's files (all that are missing, or just `rels`) back from Drive. Raises DriveError."""
    base = base_dir(key, paths)
    if not base.is_dir():
        return []
    with _locked(base):
        _touch_in_use(base)  # a store pass running right now must not take what is here
        try:
            entries = read_manifest(base)
        except ValueError as exc:
            raise DriveError(f"{manifest_file(base)} is unreadable: {exc}") from exc
    need = {r: e for r, e in entries.items() if (rels is None or r in rels) and not (base / r).exists()}
    if not need:
        return []
    size = sum(int(e["bytes"]) for e in need.values())
    free = shutil.disk_usage(base).free
    if free - size < FLOOR_GB * 1e9:
        raise DriveError(f"{key} needs {ac._gb(size)} from Drive but only {ac._gb(free)} is free on the mini")
    with tempfile.TemporaryDirectory(dir=base / ac.OFF_DIR, prefix="fetch-") as td:
        _transfer(drive_dir(key), td, sorted(need))
        bad = []
        for r, e in need.items():
            got, target = Path(td) / r, base / r
            if not got.is_file() or md5(got) != e["md5"]:
                bad.append(r)
                continue
            os.utime(got, (e["mtime"], e["mtime"]))
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                got.replace(target)
    if bad:
        raise DriveError(f"{key}: {len(bad)} file(s) missing or different in Drive ({bad[0]})")
    if key != OUTPUT:
        ac.write_note(base)
    return sorted(need)


def ensure_here(payload: dict, paths: ac.Paths | None = None) -> dict:
    """payload: {name: [rels] or null for everything}. {"fetched": {name: n}, "failed": {name: why}}."""
    paths = paths or ac.Paths()
    out: dict = {"fetched": {}, "failed": {}}
    for key, rels in payload.items():
        try:
            got = fetch_files(key, rels, paths)
            if got:
                out["fetched"][key] = len(got)
        except (DriveError, OSError, subprocess.TimeoutExpired) as exc:
            out["failed"][key] = str(exc)
    return out


# ---------------------------------------------------------------- this Mac's side
def push_code(h: str) -> None:
    from .remote import SSH_OPTS

    here = Path(__file__).parent
    subprocess.run(["rsync", "-a", "-e", "ssh " + " ".join(SSH_OPTS), str(here / "drivestore.py"),
                    str(here / "assetclean.py"), f"{h}:{ac.MINI_REPO}/src/edit_engine/"], check=True,
                   capture_output=True, timeout=300)


def ensure_on_mini(h: str, want: dict[str, list[str] | None], say=None) -> None:
    """Before a job on the mini (or a copy from it): everything of these projects that is in Drive is on its disk.
    Raises DriveError when something can't come back."""
    if off() or not want:
        return
    r = ac._ssh(h, f"cd {ac.MINI_REPO} && .venv/bin/python -m edit_engine.drivestore ensure",
                stdin=json.dumps(want), timeout=4 * 3600)
    if r.returncode != 0 and "No module named edit_engine.drivestore" in r.stderr:
        return  # the mini never got this module, so it never stored anything
    if r.returncode != 0:
        raise DriveError(f"drivestore on {h} failed: {r.stderr.strip()[-400:]}")
    rep = json.loads(r.stdout.strip().splitlines()[-1])
    if say and rep["fetched"]:
        say("from Google Drive to the mini: " + ", ".join(f"{k} ({n} files)" for k, n in rep["fetched"].items()))
    if rep["failed"]:
        raise DriveError("; ".join(f"{k}: {v}" for k, v in rep["failed"].items()))


def ready_projects(paths: ac.Paths, facts: ac.Facts) -> dict[str, float]:
    """Projects whose footage nobody needs right now -> how long they must have been quiet. A project without a
    render may still be in the making, so it waits UNRENDERED_QUIET_HOURS; the queue, newer specs and running
    processes hold it as they do for assetclean."""
    out = {}
    for pr in ac.all_projects(paths):
        if ac.project_status(pr, paths, facts, quiet_hours=QUIET_HOURS, include_unrated=True).finished:
            out[pr] = QUIET_HOURS
            continue
        st = ac.project_status(pr, paths, facts, quiet_hours=UNRENDERED_QUIET_HOURS, include_unrated=True)
        if st.reasons == [ac.NO_RENDER]:
            out[pr] = UNRENDERED_QUIET_HOURS
    return out


def pull_manifests(h: str, paths: ac.Paths | None = None) -> int:
    """The mini's drive.json files, as they are, so this Mac knows what a restore can get back."""
    import io
    import tarfile

    from .remote import SSH_OPTS

    paths = paths or ac.Paths()
    cmd = (f"cd {ac.MINI_REPO} && find assets output -path '*/{ac.OFF_DIR}/{MANIFEST}' -print0 2>/dev/null "
           "| tar -cf - --null -T -")
    r = subprocess.run(["ssh", *SSH_OPTS, h, cmd], capture_output=True, stdin=subprocess.DEVNULL, timeout=300)
    if r.returncode != 0:
        raise DriveError(f"reading the Drive manifests on {h} failed: {r.stderr.decode(errors='ignore')[-300:]}")
    n = 0
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
        for m in tar:
            parts = Path(m.name).parts
            if not m.isfile() or parts[-2:] != (ac.OFF_DIR, MANIFEST) or ".." in parts or parts[0] not in ("assets", OUTPUT):
                continue
            base = paths.root / Path(*parts[:-2])
            if not base.is_dir():
                continue
            data = tar.extractfile(m).read()
            f = manifest_file(base)
            if f.exists() and f.read_bytes() == data:
                continue
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_bytes(data)
            os.utime(tmp, (m.mtime, m.mtime))
            tmp.replace(f)
            if parts[0] == "assets":
                ac.write_note(base)
            n += 1
    return n


def start_store(h: str, projects: dict[str, float]) -> None:
    """Start the mini's pass in the background there (it can take an hour); one at a time, log work/logs/drivestore.log."""
    push_code(h)
    payload = json.dumps({"projects": projects, "renders": True})
    r = ac._ssh(h, f"cd {ac.MINI_REPO} && mkdir -p work/logs && cat > work/.drivestore_payload.json && "
                   "(nohup nice -n 10 lockf -s -t 0 work/.drivestore.lock .venv/bin/python -m edit_engine.drivestore "
                   "store < work/.drivestore_payload.json >> work/logs/drivestore.log 2>&1 &)", stdin=payload, timeout=60)
    if r.returncode != 0:
        raise DriveError(f"starting the store pass on {h} failed: {r.stderr.strip()[-300:]}")


def auto(paths: ac.Paths, facts: ac.Facts) -> None:
    """assetclean auto's hook: the mini's manifests here, then a store pass there every STORE_EVERY_H."""
    if held(paths):
        return
    stamp = paths.root / "work" / ".drivestore_last"
    if stamp.exists() and time.time() - stamp.stat().st_mtime < STORE_EVERY_H * 3600:
        return
    h = ac.mini_host()
    if not h:
        return
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()
    pull_manifests(h, paths)
    start_store(h, ready_projects(paths, facts))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.drivestore", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    r = sub.add_parser("run")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--only", default="", help="comma-separated projects (no renders)")
    sub.add_parser("pull")
    for c in ("store", "ensure"):
        sub.add_parser(c)  # the mini side; JSON on stdin
    a = ap.parse_args(argv)
    if a.cmd == "store":
        print(json.dumps(store_here(json.loads(sys.stdin.read()), say=lambda m: print(m, file=sys.stderr, flush=True))))
        return
    if a.cmd == "ensure":
        print(json.dumps(ensure_here(json.loads(sys.stdin.read()))))
        return
    h = ac.mini_host()
    if not h:
        sys.exit("the mini doesn't answer ssh")
    paths = ac.Paths()
    if a.cmd == "pull":
        print(f"{pull_manifests(h, paths)} manifest(s) updated")
        return
    ready = ready_projects(paths, ac.gather(paths))
    only = [x for x in a.only.split(",") if x] if a.cmd == "run" else []
    ready = {p: q for p, q in ready.items() if not only or p in only}
    push_code(h)
    dry = a.cmd == "status" or a.dry_run
    payload = json.dumps({"projects": ready, "renders": not only, "dry": dry})
    p = subprocess.run(["ssh", *_ssh_opts(), h, f"cd {ac.MINI_REPO} && nice -n 10 lockf -s -t 5 work/.drivestore.lock "
                        f"{shlex.quote('.venv/bin/python')} -m edit_engine.drivestore store"],
                       input=payload, stdout=subprocess.PIPE, text=True)
    if p.returncode != 0:
        sys.exit(f"the store pass on {h} failed or another one is running (exit {p.returncode})")
    rep = json.loads(p.stdout.strip().splitlines()[-1])
    print(f"drivestore: {'would move' if dry else 'moved'} {ac._gb(rep['freed'])} from the mini to Drive "
          f"({len(rep['projects'])} of {len(ready)} idle projects{', renders' if not only else ''}); "
          f"{len(rep['skipped'])} skipped, {len(rep['failed'])} failed")
    for k, why in {**rep["skipped"], **rep["failed"]}.items():
        print(f"  {k}: {why}")
    if not dry:
        pull_manifests(h, paths)


def _ssh_opts() -> list[str]:
    from .remote import SSH_OPTS

    return list(SSH_OPTS)


if __name__ == "__main__":
    main()

"""Move reviewed renders in output/ from this Mac to the Mac mini, and copy one back when something here needs it.

output/ was 28 GB on this MacBook and 1 GB on the mini (2026-12-02); the user: "Yes, move reviewed ones". The user
watches everything on michael-han.com/edits, whose web copies live in ~/projects/sites/website, so a reviewed render's
full-quality file in output/ is only read again for a rerender or a gallery re-encode.

**Moved**: every video under output/ whose identity (size + whole-second mtime, as pendingpage groups copies) is
reviewed, i.e. not on output/pending's unrated list (`pendingpage.pending_items`, the site's New page), with every
copy of that identity in output/ moved together (a rating found on one copy covers the others; leaving a copy behind
would put it back on the New page). Kept here:
- anything in output/unreviewed/, previews-not-finalized/, the music rating pages, site-edits/, archive/, small/,
  clips/ (KEEP_TOP) and dot folders;
- the site gallery's lineup sources (site_edits.json: `sitegallery build` re-encodes from them);
- the edits on the rerender queue (`sitequeue`, every active item, held or not);
- output paths named in the engine's code (musictaste's pairing loops) or by a running process;
- anything changed in the last QUIET_HOURS (12 h);
- files under OFFLOAD_MIN_BYTES.

**How**: rsync to the mini's ~/projects/ai/edit-engine/output/<same path> (times kept), then the full SHA-256 of both
copies must match before the file here is deleted; a file the mini already holds under that path with the same hash
is not sent again, and one that differs there is left alone on both machines. The mini keeps MINI_FLOOR_GB free.
Logged to work/offloaded_assets_to_mini.txt (`time TAB mini:projects/edit-engine/output/<rel> TAB bytes`), listed
in output/.offloaded/macbook.json (rel, bytes, mtime, sha256) and in a visible output/RENDERS_ON_MINI.md.

**Back**: `restore_render(path)` copies one back (hash checked) and puts its mtime back, so pendingpage and the
gallery see the same file. sitequeue.resolve, sitegallery build and every whole job's arguments call it; a whole job
that runs on the mini finds the file at the same path there.

**When**: `assetclean auto` (tools/newpage_refresh.sh, at most every 30 min) runs `offload` after the footage pass.

    .venv/bin/python -m edit_engine.renderclean status            # what would move, what stays and why
    .venv/bin/python -m edit_engine.renderclean run [--dry-run]   # move them
    .venv/bin/python -m edit_engine.renderclean restore output/X.mp4 [...]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
MINI_REPO = "projects/edit-engine"
OFF_DIR = ".offloaded"
NOTE = "RENDERS_ON_MINI.md"
VIDEO = frozenset({".mp4", ".mov", ".webm", ".m4v"})
KEEP_TOP = frozenset({"unreviewed", "previews-not-finalized", "pending", "music-taste", "music-taste-2",
                      "music-pairing", "site-edits", "archive", "small", "clips"})
QUIET_HOURS = 12.0
OFFLOAD_MIN_BYTES = 1_000_000
MINI_FLOOR_GB = 20.0
OUT_REF = re.compile(r"output/([^\"'\s]+?\.(?:mp4|mov|webm|m4v))")


def _ino(p: Path) -> tuple[int, int]:
    st = p.stat()
    return st.st_size, int(st.st_mtime)


def sha256(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def manifest_path(output: Path) -> Path:
    return output / OFF_DIR / "macbook.json"


def read_manifest(output: Path) -> dict[str, dict]:
    try:
        return {e["rel"]: e for e in json.loads(manifest_path(output).read_text()).get("files", [])}
    except (OSError, ValueError):
        return {}


def _write_manifest(output: Path, entries: dict[str, dict]) -> None:
    f = manifest_path(output)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"host": "macbook", "files": sorted(entries.values(), key=lambda e: e["rel"])},
                              indent=1, ensure_ascii=False) + "\n")
    tmp.replace(f)


def write_note(output: Path, entries: dict[str, dict]) -> None:
    total = sum(e["bytes"] for e in entries.values())
    lines = [f"# Renders moved to the Mac mini ({len(entries)} files, {total / 1e9:.1f} GB)", "",
             "Reviewed renders were moved off this MacBook (renderclean.py, the user 2026-12-02: \"Yes, move reviewed",
             "ones\"). Each one is on the mini at ~/projects/ai/edit-engine/output/<the same path>. The site keeps its own",
             "web copies, so nothing changes on michael-han.com/edits. Rerenders, the queue and gallery builds copy a",
             "file back by themselves (old ones live in Google Drive, drivestore.py, and come back by way of the mini); by hand:", "",
             "    .venv/bin/python -m edit_engine.renderclean restore output/<path>", "",
             "List: output/.offloaded/macbook.json; log: work/offloaded_assets_to_mini.txt.", ""]
    by_dir: dict[str, list[str]] = {}
    for rel in sorted(entries):
        by_dir.setdefault(str(Path(rel).parent), []).append(Path(rel).name)
    for d, names in sorted(by_dir.items()):
        lines.append(f"- {d if d != '.' else 'output/'}: {len(names)}")
    (output / NOTE).write_text("\n".join(lines) + "\n")


# ---------------------------------------------------------------- what may go
def _code_refs() -> set[str]:
    out: set[str] = set()
    for f in Path(__file__).parent.rglob("*.py"):
        try:
            out |= set(OUT_REF.findall(f.read_text(errors="replace")))
        except OSError:
            pass
    return out


def _lineup_srcs() -> set[str]:
    try:
        data = json.loads((Path(__file__).with_name("site_edits.json")).read_text())
    except (OSError, ValueError):
        return set()
    return {e.get("src", "") for e in data.get("top", []) + data.get("contestants", []) if e.get("src")}


def _queue_rels(output: Path, queue: list[dict] | None) -> set[str]:
    from . import assetclean, sitequeue

    items = assetclean.load_queue() if queue is None else queue
    out = set()
    for it in items:
        p = sitequeue.resolve(it.get("edit", ""), fetch=False)
        if p is not None:
            try:
                out.add(str(p.resolve().relative_to(output.resolve())))
            except ValueError:
                pass
    return out


def plan(output: Path = OUTPUT, *, quiet_hours: float = QUIET_HOURS, queue: list[dict] | None = None,
         procs: list[str] | None = None, pending: list | None = None) -> tuple[list[str], dict[str, str]]:
    """(rels to move, {rel: why it stays}) over every video in output/."""
    from . import assetclean, pendingpage, sitegallery

    groups: dict[tuple[int, int], list[str]] = {}
    for dirpath, dirnames, filenames in os.walk(output):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix.lower() in VIDEO and not name.startswith(".") and not p.is_symlink():
                try:
                    groups.setdefault(_ino(p), []).append(str(p.relative_to(output)))
                except OSError:
                    pass
    if pending is None:
        pending = pendingpage.pending_items(output, site_ratings=sitegallery.RATINGS)
    unrated = {it.ino for it in pending}
    keep_named = _lineup_srcs() | _code_refs() | _queue_rels(output, queue)
    procs = assetclean.running_commands() if procs is None else procs
    now = time.time()
    move, kept = [], {}
    for ino, rels in groups.items():
        why = ""
        if ino in unrated:
            why = "unrated"
        elif any(Path(r).parts[0] in KEEP_TOP for r in rels if len(Path(r).parts) > 1):
            why = "in a folder kept here"
        elif named := [r for r in rels if r in keep_named]:
            why = f"gallery / queue / code names {named[0]}"
        elif ino[0] < OFFLOAD_MIN_BYTES:
            why = "small"
        elif ino[1] > now - quiet_hours * 3600:
            why = "changed recently"
        elif any(f"output/{r}" in c for r in rels for c in procs):
            why = "a running process names it"
        if why:
            kept.update({r: why for r in rels})
        else:
            move += rels
    return sorted(move), kept


# ---------------------------------------------------------------- the mini
def _ssh_opts() -> list[str]:
    from .remote import SSH_OPTS

    return list(SSH_OPTS)


def push_code(h: str) -> None:
    subprocess.run(["rsync", "-a", "-e", "ssh " + " ".join(_ssh_opts()), str(Path(__file__)),
                    f"{h}:{MINI_REPO}/src/edit_engine/renderclean.py"], check=True, capture_output=True, timeout=300)


def hashes_here(rels: list[str], output: Path = OUTPUT) -> dict:
    """{"files": {rel: [size, sha256]}, "free": bytes}: the mini side, for the files asked about that exist."""
    got = {}
    for rel in rels:
        f = output / rel
        try:
            if f.is_file() and not f.is_symlink():
                got[rel] = [f.stat().st_size, sha256(f)]
        except OSError:
            pass
    return {"files": got, "free": shutil.disk_usage(output.parent if output.parent.exists() else "/").free}


def mini_hashes(h: str, rels: list[str]) -> dict:
    from .assetclean import _ssh

    push_code(h)
    r = _ssh(h, f"cd {MINI_REPO} && nice -n 10 .venv/bin/python -m edit_engine.renderclean hashes",
             stdin=json.dumps({"rels": rels}), timeout=7200)
    if r.returncode != 0:
        raise RuntimeError(f"hashes on {h} failed: {r.stderr.strip()[-500:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def copy_to_mini(h: str, rels: list[str], output: Path = OUTPUT) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as lst:
        lst.write("".join(f"{r}\n" for r in rels))
    try:
        subprocess.run(["rsync", "-a", f"--files-from={lst.name}", "-e", "ssh " + " ".join(_ssh_opts()),
                        f"{output}/", f"{h}:{MINI_REPO}/output/"], check=True, capture_output=True, timeout=14400)
    finally:
        os.unlink(lst.name)


def copy_from_mini(rel: str, entry: dict, output: Path = OUTPUT) -> Path:
    from . import drivestore
    from .assetclean import mini_host

    h = mini_host()
    if not h:
        raise RuntimeError(f"output/{rel} is on the mini, which doesn't answer ssh")
    drivestore.ensure_on_mini(h, {drivestore.OUTPUT: [rel]})  # an old render the mini put in Google Drive
    target = output / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.fromini")
    r = subprocess.run(["rsync", "-a", "-e", "ssh " + " ".join(_ssh_opts()), f"{h}:{MINI_REPO}/output/{rel}",
                        str(tmp)], capture_output=True, text=True, timeout=7200)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"output/{rel}: copy from the mini failed: {r.stderr.strip()[-300:]}")
    if entry.get("sha256") and sha256(tmp) != entry["sha256"]:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"output/{rel}: the mini's copy changed since it was moved")
    if entry.get("mtime"):
        os.utime(tmp, (entry["mtime"], entry["mtime"]))
    tmp.replace(target)
    return target


# ---------------------------------------------------------------- move / restore
def offload(output: Path = OUTPUT, *, dry: bool = False, floor_gb: float = MINI_FLOOR_GB,
            log: Path | None = None, quiet_hours: float = QUIET_HOURS, say=print, **plan_kw) -> dict:
    from .assetclean import mini_host

    report = {"freed": 0, "files": 0, "sent": 0, "left": 0, "mismatch": [], "free_after": None}
    rels, _ = plan(output, quiet_hours=quiet_hours, **plan_kw)
    if not rels:
        return report
    h = mini_host()
    if not h:
        say("renderclean: the mini doesn't answer ssh; nothing moved")
        return report
    theirs = mini_hashes(h, rels)
    free = float(theirs.get("free", 0))
    mine = {r: [(output / r).stat().st_size, sha256(output / r)] for r in rels}
    same = {r for r in rels if theirs["files"].get(r) == mine[r]}
    report["mismatch"] = sorted(r for r in rels if r in theirs["files"] and r not in same)
    budget = free - floor_gb * 1e9
    send = []
    for r in sorted(r for r in rels if r not in theirs["files"]):
        if mine[r][0] <= budget:
            send.append(r)
            budget -= mine[r][0]
        else:
            report["left"] += mine[r][0]
    report["sent"] = sum(mine[r][0] for r in send)
    if dry:
        go = same | set(send)
        report.update(freed=sum(mine[r][0] for r in go), files=len(go),
                      free_after=free - report["sent"])
        return report
    if send:
        copy_to_mini(h, send, output)
        again = mini_hashes(h, send)
        same |= {r for r in send if again["files"].get(r) == mine[r]}
        free = float(again.get("free", free))
    report["free_after"] = free
    entries = read_manifest(output)
    stamp = time.strftime("%Y-%m-%d %H:%M")
    lines = []
    for r in sorted(same):
        f = output / r
        try:
            st = f.stat()
        except OSError:
            continue
        if [st.st_size, sha256(f)] != mine[r]:
            continue  # changed while it was being copied: next run
        entries[r] = {"rel": r, "bytes": st.st_size, "mtime": st.st_mtime, "sha256": mine[r][1], "moved": stamp}
        _write_manifest(output, entries)
        f.unlink()
        report["freed"] += st.st_size
        report["files"] += 1
        lines.append(f"{stamp}\tmini:{MINI_REPO}/output/{r}\t{st.st_size}\n")
    if lines:
        log = log or (output.parent / "work" / "offloaded_assets_to_mini.txt")
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a") as fh:
            fh.writelines(lines)
        write_note(output, entries)
    return report


def _rel(path: Path | str, output: Path) -> str | None:
    """`path` relative to output/, or None when it lies elsewhere (output/X, an absolute path, a symlinked root)."""
    p = Path(path)
    if not p.is_absolute():
        p = output.parent / p if p.parts[:1] == (output.name,) else Path.cwd() / p
    p = Path(os.path.abspath(p))
    for base in (output, output.resolve()):
        try:
            return str(p.relative_to(Path(os.path.abspath(base))))
        except ValueError:
            pass
    try:
        return str(p.parent.resolve().relative_to(output.resolve()) / p.name)
    except (ValueError, OSError):
        return None


def _off() -> bool:
    """EDIT_ENGINE_RESTORE=off (tests) copies nothing back."""
    return os.environ.get("EDIT_ENGINE_RESTORE", "").lower() in ("off", "0", "no")


def restore_render(path: Path | str, output: Path = OUTPUT, *, fetch=None) -> Path | None:
    """The render back from the mini if it was moved and is missing here; the path if it is here; else None."""
    rel = _rel(path, output)
    if rel is None:
        return None
    target = output / rel
    if target.exists():
        return target
    if fetch is None and _off():
        return None
    entry = read_manifest(output).get(rel)
    if not entry:
        return None
    got = (fetch or copy_from_mini)(rel, entry, output)
    entries = read_manifest(output)
    entries.pop(rel, None)
    _write_manifest(output, entries)
    write_note(output, entries)
    return got


def restore_args(argv: list[str], output: Path = OUTPUT, say=print) -> list[Path]:
    """Every argument that names a moved render (output/X.mp4, also `path@...`) comes back before a job reads it."""
    entries = read_manifest(output)
    if not entries or _off():
        return []
    got = []
    for a in argv:
        for part in re.split(r"[=,]", a):
            part = part.split("@")[0]
            if not re.search(r"\.(mp4|mov|webm|m4v)$", part):
                continue
            rel = _rel(part, output)
            if rel in entries and not (output / rel).exists():
                try:
                    got.append(restore_render(output / rel, output))
                    say(f"copied output/{rel} back from the mini")
                except Exception as exc:  # noqa: BLE001 - the job reports its own missing file
                    say(f"output/{rel}: {exc}")
    return got


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.renderclean", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    r = sub.add_parser("run")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--floor-gb", type=float, default=MINI_FLOOR_GB)
    rs = sub.add_parser("restore")
    rs.add_argument("paths", nargs="+")
    sub.add_parser("hashes")  # the mini side; JSON on stdin
    a = ap.parse_args(argv)
    gb = lambda n: f"{n / 1e9:.2f} GB"  # noqa: E731
    if a.cmd == "status":
        move, kept = plan()
        size = sum((OUTPUT / r).stat().st_size for r in move)
        why: dict[str, list[int]] = {}
        for rel, w in kept.items():
            key = w.split(" names ")[0]
            why.setdefault(key, [0, 0])
            why[key][0] += 1
            why[key][1] += (OUTPUT / rel).stat().st_size
        print(f"can move: {len(move)} files, {gb(size)}")
        for w, (n, b) in sorted(why.items(), key=lambda x: -x[1][1]):
            print(f"kept ({w}): {n} files, {gb(b)}")
    elif a.cmd == "run":
        rep = offload(dry=a.dry_run, floor_gb=a.floor_gb)
        verb = "would move" if a.dry_run else "moved"
        print(f"renderclean: {verb} {rep['files']} renders, {gb(rep['freed'])} freed here "
              f"({gb(rep['sent'])} sent; mini free after: {gb(rep['free_after'] or 0)})"
              + (f"; {gb(rep['left'])} left here (mini floor)" if rep["left"] else "")
              + (f"; {len(rep['mismatch'])} differ on the mini, left alone" if rep["mismatch"] else ""))
    elif a.cmd == "restore":
        bad = 0
        for p in a.paths:
            try:
                got = restore_render(p)
                print(f"{p}: {'here' if got else 'not a moved render'}")
                bad += got is None
            except Exception as exc:  # noqa: BLE001
                print(f"{p}: {exc}")
                bad += 1
        sys.exit(1 if bad else 0)
    elif a.cmd == "hashes":
        print(json.dumps(hashes_here(json.loads(sys.stdin.read()).get("rels", []))))


if __name__ == "__main__":
    main()

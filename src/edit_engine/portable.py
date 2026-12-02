"""The few things that differ between macOS and Windows (the friend kit runs on both; this Mac and the mini are macOS).

- `exclusive(f)`: an exclusive cross-process lock while appending to a shared file. fcntl.flock on the file itself
  on macOS/Linux (unchanged), a byte lock on a `<file>.lock` sidecar on Windows (a Windows lock is mandatory, so
  locking the data file would make other processes' reads fail while it is held).
- `node_cli(script)`: the argv that runs a Node CLI installed in node_modules. On Windows `node_modules/.bin/x` is a
  shell script (subprocess can't start it) and `x.cmd` goes through cmd.exe quoting, so node runs the JS directly.
- `utf8_check()`: Windows Pythons read and write text files as cp1252 unless UTF-8 mode is on (PYTHONUTF8=1, which
  the kit's setup.ps1 sets for the user); the catalogs, rules and plans are UTF-8 with names like Alpöge.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

WINDOWS = os.name == "nt"


@contextmanager
def exclusive(f) -> Iterator[None]:
    """Hold an exclusive lock shared by every process that appends to the open file `f` (flushed before release)."""
    if not WINDOWS:
        import fcntl

        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            f.flush()
            fcntl.flock(f, fcntl.LOCK_UN)
        return
    import msvcrt

    with open(f"{f.name}.lock", "a+b") as lk:
        lk.seek(0)
        while True:
            try:
                msvcrt.locking(lk.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.05)
        try:
            yield
        finally:
            f.flush()  # inside the lock: Windows appends are seek-to-end + write, not atomic like O_APPEND
            lk.seek(0)
            msvcrt.locking(lk.fileno(), msvcrt.LK_UNLCK, 1)


def node_cli(bin_link: Path, script: Path) -> list[str]:
    """Run the node_modules CLI `bin_link` (node_modules/.bin/x); on Windows `node script.js` (its target)."""
    if not WINDOWS:
        return [str(bin_link)]
    import shutil

    node = shutil.which("node")
    if not node:
        raise FileNotFoundError("node not found on PATH (run setup.ps1, then open a new terminal)")
    return [node, str(script)]


def utf8_check() -> None:
    """On Windows without UTF-8 mode: make child Pythons use it and say how to turn it on for this one."""
    if not WINDOWS or sys.flags.utf8_mode:
        return
    os.environ["PYTHONUTF8"] = "1"  # spawned workers and `python -m demucs` start in UTF-8 mode
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    print("edit-engine: Python is not in UTF-8 mode, so files with accented names or text can fail to load. "
          "Run setup.ps1 once (it sets PYTHONUTF8=1 for your user), then open a new terminal.", file=sys.stderr)

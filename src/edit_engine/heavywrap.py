"""Memory-heavy CLI commands run under `heavy` (this Mac's machine-wide job slots), even when typed bare.

On 2026-11-28 about six edit-engine jobs ran at once, most outside `heavy` (transcription 4.3 GB, ref-music
2.4 GB, renders), plus two simulators: ~40 GB of demand on 16 GB, and every session's work died. A command in
HEAVY_COMMANDS that is not already inside a heavy slot re-executes itself as `heavy -x <same command>` (same
pid, waits for one of the two slots). `heavy` marks its child with HEAVY_SLOT, so there is no double wrap.
EDIT_ENGINE_NO_HEAVY=1 skips this; so does a missing `heavy` binary (other machines, CI).
"""

from __future__ import annotations

import os
import shutil
import sys

# renders, whisper transcription, library builds, Gemini video uploads, reference analysis. story, analyze-audio
# and scenes joined on 2026-11-29: three bare local story runs (one 2.7 GB) plus an analyze-audio thrashed the Mac
# into a force-quit at 09:02. Remote-bound commands go to the mini first (cli.main), so this only gates local runs.
HEAVY_COMMANDS = frozenset({"make", "demo", "learn", "eval", "study", "create", "ref-music", "stills", "rerender",
                            "finalize", "avant", "remake", "story", "analyze-audio", "scenes"})


def heavy_argv(argv: list[str], *, environ: dict[str, str] | None = None, heavy: str | None = None,
               exe: str | None = None) -> list[str] | None:
    """The argv to exec instead (`heavy -x ...`), or None to run here."""
    env = os.environ if environ is None else environ
    if env.get("HEAVY_SLOT") or env.get("EDIT_ENGINE_NO_HEAVY") == "1":
        return None
    cmd = next((a for a in argv if not a.startswith("-")), None)
    if cmd not in HEAVY_COMMANDS or "-h" in argv or "--help" in argv:
        return None
    heavy = heavy if heavy is not None else shutil.which("heavy")
    if not heavy:
        return None
    exe = exe if exe is not None else sys.argv[0]
    target = [exe] if os.path.basename(exe) == "edit-engine" else [sys.executable, "-m", "edit_engine.cli"]
    return [heavy, "-x", *target, *argv]


def maybe_reexec(argv: list[str]) -> None:
    """Call first thing in the CLI entry point with sys.argv[1:]; returns only when the command runs here."""
    new = heavy_argv(argv)
    if new is None:
        return
    print(f"edit-engine: '{next(a for a in argv if not a.startswith('-'))}' is memory-heavy; running it under heavy "
          "(EDIT_ENGINE_NO_HEAVY=1 skips this)", file=sys.stderr, flush=True)
    os.execvp(new[0], new)

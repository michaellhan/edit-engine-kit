"""Invoke the Remotion CLI to render an EditPlan, then remux for fast-start playback."""

from __future__ import annotations

import json
import logging
import os
import subprocess
from pathlib import Path

from .config import get_settings
from .edl import EditPlan
from .media import MediaError, ffmpeg
from .portable import node_cli

log = logging.getLogger(__name__)

# Output quality (user, 2026-11-29: "dont lose any quality for no reason the ones i view review can be lower").
# Finals (scale 1) keep every frame lossless until the one delivery encode: Chrome hands Remotion PNG frames (JPEG
# frames were a second lossy generation), CRF 16 and 320k AAC. Previews (scale < 1, the review copies) stay fast:
# JPEG frames, CRF 26. Both are tagged BT.709 and converted with the BT.709 matrix: Remotion v4's "default" wrote
# untagged files with ffmpeg's BT.601 matrix, which players read as 709 for HD (a small hue/saturation shift).
FINAL_CRF, PREVIEW_CRF = 16, 26
FINAL_AUDIO_KBPS, PREVIEW_AUDIO_KBPS = 320, 192


def remotion_bin() -> Path:
    b = get_settings().remotion_dir / "node_modules" / ".bin" / "remotion"
    if not b.exists():
        raise MediaError("Remotion is not installed. Run `npm install` in remotion/ (or `make setup`).")
    return b


def render_plan(plan: EditPlan, job_dir: Path, out_path: Path, *, concurrency: int | None = None,
                scale: float = 1.0, crf: int | None = None) -> Path:
    """Render `plan` (props + job_dir/public) to `out_path`. `scale` < 1 renders a preview at reduced
    resolution (the composition and all effect geometry are unchanged, only the output is scaled) and at
    preview quality; scale 1 is a final at full quality (see FINAL_CRF)."""
    settings = get_settings()
    final = scale >= 0.999
    if crf is None:
        crf = FINAL_CRF if final else PREVIEW_CRF
    job_dir, out_path = Path(job_dir).resolve(), Path(out_path).resolve()  # Remotion runs in remotion/
    props_path = job_dir / "props.json"
    props_path.write_text(json.dumps(plan.to_props(), indent=1))
    raw = job_dir / "render_raw.mp4"
    args = [
        "render",
        "src/index.ts",
        "Edit",
        "@OUT@",
        "--props=@PROPS@",
        "--public-dir=@PUBLIC@",
        f"--concurrency={min(concurrency or settings.render_concurrency, os.cpu_count() or 1)}",  # Remotion refuses more
        "--codec=h264",
        f"--crf={crf}",
        *([f"--scale={scale:g}"] if scale != 1.0 else []),
        "--pixel-format=yuv420p",
        "--color-space=bt709",
        f"--image-format={'png' if final else 'jpeg'}",
        "--audio-codec=aac",
        f"--audio-bitrate={FINAL_AUDIO_KBPS if final else PREVIEW_AUDIO_KBPS}k",
        f"--timeout={settings.render_timeout_ms}",
        "--log=warn",
        "--overwrite",
    ]
    for attempt in (1, 2):  # one retry for a timed-out frame fetch (load spikes, a paused process)
        rc, output = _render_once(args, job_dir, raw, props_path)
        (job_dir / "remotion.log").write_text(output)
        if rc == 0 or "delayRender" not in output or attempt == 2:
            break
        log.warning("Remotion frame fetch timed out; retrying the render once")
    if rc != 0 or not raw.exists():
        raise MediaError(f"Remotion render failed (see {job_dir / 'remotion.log'}):\n{output[-3000:]}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(["-i", str(raw), "-c", "copy", "-movflags", "+faststart", str(out_path)])
    return out_path


def _render_once(args: list[str], job_dir: Path, raw: Path, props_path: Path) -> tuple[int, str]:
    """One Remotion run: on the Mac mini (remote.py; EDIT_ENGINE_REMOTE=off forces local). Here only when remote is
    off or this Mac was asked to (remote.local_ok); a mini that doesn't answer means wait, then exit 75. Returns
    (exit code, combined output)."""
    from . import remote

    try:
        out = remote.render(args, job_dir, raw, props_path)
    except remote.RemoteJobFailed as e:
        return 1, f"[remote render failed: {e}]\n{e.output}"
    if out is not None:
        return 0, out
    local = [a.replace("@OUT@", str(raw)).replace("@PROPS@", str(props_path))
             .replace("@PUBLIC@", str(job_dir / "public")) for a in args]
    cli = node_cli(remotion_bin(), get_settings().remotion_dir / "node_modules" / "@remotion" / "cli" / "remotion-cli.js")
    proc = subprocess.run([*cli, *local], cwd=get_settings().remotion_dir, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, proc.stdout + "\n" + proc.stderr

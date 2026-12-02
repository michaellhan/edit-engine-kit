"""Post-render checks: container/stream properties and a full error-checked decode."""

from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path

from .media import ffprobe_json, require_binary


@dataclass
class VerifyReport:
    path: str
    ok: bool
    width: int = 0
    height: int = 0
    fps: float = 0.0
    duration: float = 0.0
    video_codec: str = ""
    pix_fmt: str = ""
    audio_codec: str = ""
    frames: int = 0
    problems: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def verify_video(
    path: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: float = 30.0,
    expected_duration: float | None = None,
    duration_tolerance: float = 0.1,
    require_audio: bool = True,
) -> VerifyReport:
    rep = VerifyReport(path=str(path), ok=False)
    if not path.exists() or path.stat().st_size == 0:
        rep.problems.append("file missing or empty")
        return rep
    data = ffprobe_json(path)
    v = next((s for s in data["streams"] if s.get("codec_type") == "video"), None)
    a = next((s for s in data["streams"] if s.get("codec_type") == "audio"), None)
    if v is None:
        rep.problems.append("no video stream")
        return rep
    rep.width, rep.height = int(v["width"]), int(v["height"])
    rep.fps = float(Fraction(v.get("avg_frame_rate", "0/1") or "0/1"))
    rep.duration = float(data["format"].get("duration", 0.0))
    rep.video_codec = v.get("codec_name", "")
    rep.pix_fmt = v.get("pix_fmt", "")
    rep.audio_codec = a.get("codec_name", "") if a else ""

    if (rep.width, rep.height) != (width, height):
        rep.problems.append(f"resolution {rep.width}x{rep.height} != {width}x{height}")
    if abs(rep.fps - fps) > 0.01:
        rep.problems.append(f"fps {rep.fps} != {fps}")
    if rep.video_codec != "h264":
        rep.problems.append(f"video codec {rep.video_codec} (expected h264)")
    if rep.pix_fmt != "yuv420p":
        rep.problems.append(f"pix_fmt {rep.pix_fmt} (expected yuv420p for broad playback)")
    if require_audio and rep.audio_codec != "aac":
        rep.problems.append(f"audio codec '{rep.audio_codec}' (expected aac)")
    if expected_duration is not None and abs(rep.duration - expected_duration) > duration_tolerance:
        rep.problems.append(f"duration {rep.duration:.3f}s != expected {expected_duration:.3f}s")

    # Full decode: any corrupt packet / decode error surfaces on stderr.
    proc = subprocess.run(
        [require_binary("ffmpeg"), "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or proc.stderr.strip():
        rep.problems.append(f"decode errors: {proc.stderr.strip()[:500]}")
    count = subprocess.run(
        [
            require_binary("ffprobe"), "-v", "error", "-select_streams", "v:0", "-count_packets",
            "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path),
        ],
        capture_output=True,
        text=True,
    )
    try:
        rep.frames = int(count.stdout.strip().split(",")[0])
    except ValueError:
        rep.problems.append("could not count frames")
    rep.ok = not rep.problems
    return rep

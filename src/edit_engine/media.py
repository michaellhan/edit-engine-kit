"""Thin wrappers around ffmpeg / ffprobe."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path


class MediaError(RuntimeError):
    pass


def require_binary(name: str) -> str:
    path = shutil.which(name)
    if not path:
        hint = ("run setup.ps1, then open a new terminal" if os.name == "nt" else "e.g. `brew install ffmpeg`")
        raise MediaError(f"`{name}` not found on PATH. Install it ({hint}).")
    return path


def run(cmd: list[str], *, quiet: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=quiet, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or "")[-2000:] if quiet else ""
        raise MediaError(f"Command failed ({proc.returncode}): {' '.join(cmd[:6])} ...\n{tail}")
    return proc


def ffmpeg(args: list[str]) -> None:
    run([require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *args])


@dataclass(frozen=True)
class VideoInfo:
    path: Path
    width: int
    height: int
    fps: float
    duration: float
    has_audio: bool


@dataclass(frozen=True)
class AudioInfo:
    path: Path
    duration: float
    sample_rate: int
    channels: int


def ffprobe_json(path: Path) -> dict:
    proc = run(
        [
            require_binary("ffprobe"),
            "-v", "error",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
    )
    return json.loads(proc.stdout)


def probe_video(path: Path) -> VideoInfo:
    data = ffprobe_json(path)
    vstreams = [s for s in data["streams"] if s.get("codec_type") == "video"]
    if not vstreams:
        raise MediaError(f"No video stream in {path}")
    v = vstreams[0]
    rate = v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1"
    fps = float(Fraction(rate)) if rate != "0/0" else 30.0
    duration = float(v.get("duration") or data["format"].get("duration") or 0.0)
    width, height = int(v["width"]), int(v["height"])
    rotation = _rotation(v)
    if rotation in (90, 270):
        width, height = height, width
    return VideoInfo(
        path=path,
        width=width,
        height=height,
        fps=fps,
        duration=duration,
        has_audio=any(s.get("codec_type") == "audio" for s in data["streams"]),
    )


def _rotation(stream: dict) -> int:
    for sd in stream.get("side_data_list", []) or []:
        if "rotation" in sd:
            return abs(int(sd["rotation"])) % 360
    tag = (stream.get("tags") or {}).get("rotate")
    return abs(int(tag)) % 360 if tag else 0


def probe_audio(path: Path) -> AudioInfo:
    data = ffprobe_json(path)
    astreams = [s for s in data["streams"] if s.get("codec_type") == "audio"]
    if not astreams:
        raise MediaError(f"No audio stream in {path}")
    a = astreams[0]
    return AudioInfo(
        path=path,
        duration=float(a.get("duration") or data["format"].get("duration") or 0.0),
        sample_rate=int(a.get("sample_rate", 0)),
        channels=int(a.get("channels", 0)),
    )


VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}


def collect_videos(paths: list[Path]) -> list[Path]:
    """Expand directories into the video files they contain (sorted, non-recursive)."""
    out: list[Path] = []
    for p in paths:
        if p.is_dir():
            out.extend(sorted(c for c in p.iterdir() if c.suffix.lower() in VIDEO_EXTS))
        elif p.is_file():
            out.append(p)
        else:
            raise MediaError(f"Input not found: {p}")
    if not out:
        raise MediaError("No video files found in inputs.")
    return out

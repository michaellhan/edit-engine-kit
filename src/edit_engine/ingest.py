"""Source ingest: probe every input video and, only when needed, build a clean "mezzanine" copy.

Real footage is messy: phone clips are variable-frame-rate, carry rotation metadata, may be HDR
(PQ/HLG, 10-bit), interlaced, anamorphic, odd-sized, or use codecs OpenCV cannot decode. Everything
downstream (scene detection, OpenCV analysis, FFmpeg proxies, Remotion) assumes a constant-frame-rate,
upright, square-pixel, 8-bit SDR file. The fast path uses the original untouched.
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path

from .media import MediaError, ffmpeg, ffprobe_json, require_binary

log = logging.getLogger(__name__)
INGEST_VERSION = 1
HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}
OPENCV_SAFE_CODECS = {"h264", "hevc", "vp8", "vp9", "mpeg4", "mjpeg", "prores", "mpeg2video", "av1"}
MAX_SHORT_SIDE = 2160


@dataclass
class ProbeReport:
    path: str
    codec: str
    width: int  # display width (after rotation and SAR)
    height: int
    coded_width: int
    coded_height: int
    fps: float  # average fps
    r_fps: float  # nominal fps
    duration: float
    rotation: int
    pix_fmt: str
    bit_depth: int
    color_transfer: str
    color_primaries: str
    field_order: str
    sar: str
    vfr: bool
    frame_interval_cv: float
    issues: list[str] = field(default_factory=list)

    @property
    def hdr(self) -> bool:
        return self.color_transfer in HDR_TRANSFERS or self.color_primaries == "bt2020"

    @property
    def needs_mezzanine(self) -> bool:
        return bool(self.issues)


@dataclass
class IngestedSource:
    original: str
    path: str  # file every later stage should read
    report: ProbeReport
    normalized: bool

    def to_dict(self) -> dict:
        d = asdict(self)
        d["report"]["hdr"] = self.report.hdr
        return d


def _frac(s: str | None, default: float = 0.0) -> float:
    try:
        f = Fraction(s or "0/1")
        return float(f) if f.denominator else default
    except (ValueError, ZeroDivisionError):
        return default


def _frame_interval_cv(path: Path, max_packets: int = 400) -> float:
    """Coefficient of variation of packet timestamp deltas (0 for perfect CFR)."""
    proc = subprocess.run(
        [
            require_binary("ffprobe"), "-v", "error", "-select_streams", "v:0",
            "-read_intervals", "%+20", "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(path),
        ],
        capture_output=True, text=True,
    )
    ts = sorted(float(x) for x in proc.stdout.split() if x and x != "N/A")[:max_packets]
    if len(ts) < 10:
        return 0.0
    deltas = [b - a for a, b in zip(ts, ts[1:], strict=False) if b > a]
    if not deltas:
        return 0.0
    mean = sum(deltas) / len(deltas)
    var = sum((d - mean) ** 2 for d in deltas) / len(deltas)
    return (var**0.5) / mean if mean > 0 else 0.0


def _opencv_can_decode(path: Path) -> bool:
    import cv2

    cap = cv2.VideoCapture(str(path))
    try:
        ok, frame = cap.read()
        return bool(ok and frame is not None)
    finally:
        cap.release()


def probe_source(path: Path) -> ProbeReport:
    data = ffprobe_json(path)
    v = next((s for s in data["streams"] if s.get("codec_type") == "video"), None)
    if v is None:
        raise MediaError(f"No video stream in {path}")
    rotation = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = int(round(float(sd["rotation"]))) % 360
    if not rotation and (v.get("tags") or {}).get("rotate"):
        rotation = int(v["tags"]["rotate"]) % 360
    cw, ch = int(v["width"]), int(v["height"])
    sar = v.get("sample_aspect_ratio") or "1:1"
    sar_f = _frac(sar.replace(":", "/"), 1.0) or 1.0
    w = int(round(cw * sar_f)) if abs(sar_f - 1.0) > 0.01 else cw
    h = ch
    if rotation in (90, 270):
        w, h = h, w
    pix_fmt = v.get("pix_fmt", "")
    depth = 12 if "12" in pix_fmt else 10 if "10" in pix_fmt else 8
    fps, r_fps = _frac(v.get("avg_frame_rate"), 30.0), _frac(v.get("r_frame_rate"), 30.0)
    cv = _frame_interval_cv(path)
    vfr = cv > 0.15 or (fps > 0 and r_fps > 0 and abs(fps - r_fps) / r_fps > 0.02)
    rep = ProbeReport(
        path=str(path), codec=v.get("codec_name", ""), width=w, height=h, coded_width=cw, coded_height=ch,
        fps=round(fps, 4), r_fps=round(r_fps, 4),
        duration=float(v.get("duration") or data["format"].get("duration") or 0.0),
        rotation=rotation, pix_fmt=pix_fmt, bit_depth=depth,
        color_transfer=v.get("color_transfer", "") or "", color_primaries=v.get("color_primaries", "") or "",
        field_order=v.get("field_order", "") or "", sar=sar, vfr=vfr, frame_interval_cv=round(cv, 4),
    )
    if rep.vfr:
        rep.issues.append("vfr")
    if rotation:
        rep.issues.append(f"rotation{rotation}")
    if rep.hdr:
        rep.issues.append("hdr")
    if rep.field_order in ("tt", "bb", "tb", "bt"):
        rep.issues.append("interlaced")
    if abs(sar_f - 1.0) > 0.01:
        rep.issues.append("non_square_pixels")
    if cw % 2 or ch % 2:
        rep.issues.append("odd_dimensions")
    if min(w, h) > MAX_SHORT_SIDE:
        rep.issues.append("oversized")
    if rep.codec not in OPENCV_SAFE_CODECS or not _opencv_can_decode(path):
        rep.issues.append(f"codec:{rep.codec}")
    if fps > 61:
        rep.issues.append("high_fps")
    return rep


def _target_fps(rep: ProbeReport) -> int:
    base = rep.fps if rep.fps > 0 else rep.r_fps
    # VFR phone clips average below nominal (e.g. 21.9 fps from a 30/60 fps camera): map them up to 30.
    return 60 if base >= 47 else 30 if base >= 15 else 24


def _cache_key(path: Path) -> str:
    st = path.stat()
    raw = f"{INGEST_VERSION}|{path.resolve()}|{st.st_size}|{st.st_mtime_ns}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def build_mezzanine(rep: ProbeReport, out: Path) -> Path:
    """Re-encode to CFR, upright, square-pixel, even-sized, 8-bit BT.709 SDR H.264 (no audio)."""
    fps = _target_fps(rep)
    filters: list[str] = []
    pre: list[str] = []
    if rep.hdr and sys.platform != "darwin":
        # no VideoToolbox (the friend kit on Windows): tone-map in software with zscale (Windows/Linux ffmpeg builds
        # include libzimg); ffmpeg's autorotate turns the frames upright as usual
        filters += ["zscale=t=linear:npl=100", "format=gbrpf32le", "zscale=p=bt709", "tonemap=hable:desat=0",
                    "zscale=t=bt709:m=bt709:r=tv"]
    elif rep.hdr:
        # VideoToolbox does the PQ/HLG -> BT.709 conversion (this FFmpeg has no zscale/libplacebo).
        pre = ["-hwaccel", "videotoolbox", "-hwaccel_output_format", "videotoolbox_vld"]
        filters += [
            "scale_vt=color_matrix=bt709:color_primaries=bt709:color_transfer=bt709",
            "hwdownload", "format=p010le" if rep.bit_depth > 8 else "format=nv12",
        ]
    if "interlaced" in rep.issues:
        filters.append("bwdif=mode=send_frame")
    # Rotation is applied automatically by ffmpeg's autorotate when decoding (not under hwaccel frames,
    # so do it explicitly there).
    if rep.hdr and rep.rotation and sys.platform == "darwin":
        filters.append({90: "transpose=2", 180: "transpose=2,transpose=2", 270: "transpose=1"}[rep.rotation])
    w, h = rep.width, rep.height
    scale = min(1.0, MAX_SHORT_SIDE / min(w, h))
    tw, th = int(w * scale) // 2 * 2, int(h * scale) // 2 * 2
    filters += [f"scale={tw}:{th}:flags=lanczos", "setsar=1", f"fps={fps}", "format=yuv420p"]
    args = [
        *pre, "-i", rep.path, "-map", "0:v:0", "-vf", ",".join(filters), "-an",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.mp4")
    # The mezzanine replaces the source for every later step (analysis and the final's proxies), so it is
    # near-lossless libx264 (CRF 12, made once per source and cached), not VideoToolbox at -q:v 70 (2026-11-29).
    try:
        ffmpeg([*args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-threads", "4", "-g", str(fps),
                str(tmp)])
    except MediaError:
        log.info("libx264 failed for %s; falling back to h264_videotoolbox", rep.path)
        ffmpeg([*args, "-c:v", "h264_videotoolbox", "-q:v", "85", "-g", str(fps), str(tmp)])
    tmp.replace(out)
    return out


def ingest(path: Path, cache_dir: Path) -> IngestedSource:
    key = _cache_key(path)
    meta = cache_dir / f"ingest-{path.stem}-{key}.json"
    if meta.exists():
        d = json.loads(meta.read_text())
        if Path(d["path"]).exists():
            r = d["report"]
            r.pop("hdr", None)
            return IngestedSource(d["original"], d["path"], ProbeReport(**r), d["normalized"])
    rep = probe_source(path)
    if rep.needs_mezzanine:
        mezz = build_mezzanine(rep, cache_dir / "mezz" / f"{path.stem}-{key}.mp4")
        src = IngestedSource(str(path), str(mezz), rep, True)
        log.info("normalized %s (%s)", path.name, ", ".join(rep.issues))
    else:
        src = IngestedSource(str(path), str(path), rep, False)
    cache_dir.mkdir(parents=True, exist_ok=True)
    meta.write_text(json.dumps(src.to_dict(), indent=1))
    return src


def ingest_all(paths: list[Path], cache_dir: Path) -> list[IngestedSource]:
    return [ingest(p, cache_dir) for p in paths]

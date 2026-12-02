"""Caption typography study: measure the on-screen text of reference edits (sizes, durations, colours, placement,
timing against the music and the cuts), so the caption designer's numbers come from data and our own renders can
be scored against a reference profile.

    python -m edit_engine.captionstudy VIDEO [VIDEO...] --out DIR [--fps 15] [--squash 0.5,0.25]
                                       [--min-height 0.008] [--ignore "USA,OMEGA"] [--no-cache]

Pipeline, per video:
  1. OCR: `tools/vision_text/main.swift` (Apple Vision VNRecognizeTextRequest, accurate, no language correction,
     tiny minimum text height) over frames sampled at --fps, plus "squash" passes: the frame scaled vertically by
     each --squash factor, because ultra-condensed / vertically stretched display type (a word stretched to fill
     the frame height) reads as garbage at its own proportions and cleanly once squashed. Built on demand with
     `swiftc -O` into work/bin/vision_text-macos14 (deployment target macOS 14, like vision_matte), rebuilt when
     its source changes; raw OCR lines cached in work/cache/captionstudy/ by path + size + mtime + fps +
     squash + min height + TOOL_VERSION + the Swift output version (`let outputVersion` in main.swift), with the
     tool's stderr beside it (.log: retries, the CPU fallback, progress). Memory stays flat (autorelease pools per
     frame); the Neural Engine refuses Vision at utility QoS under load, so the tool falls back to the CPU.
  2. Per sample: junk dropped (upside-down reads, no letters), overlapping reads of one line from different passes
     de-duplicated (confidence, minus a penalty when the glyphs it was read at are far from ordinary proportions,
     minus a penalty for non-Latin letters), same-row fragments merged into one line (a word split by a subject in
     front of it).
  3. Lines are tracked across samples (overlapping box + similar text, or a word-prefix of it: a line that grows
     word by word; a gap of up to MAX_GAP_S bridges OCR dropouts and strobing type, SAME_TEXT_GAP_S when the same
     word comes back; a read whose box swelled around the same words, from a glow or a squash pass's padding,
     stays in its track). Split tracks of one line are merged, and a read of one or two samples inside a long
     line's span at its place is absorbed as a misread of it. Then lines that stack (one under the other, similar
     size, on screen together) become one caption EVENT; a block whose lines appear one after another, or a line
     that grows, is a `reveal` with the time each word appeared.
  4. Measured per event: text, words, lines, start/end (first sample seen .. last seen + one sample), duration,
     box, line height and width as fractions of the frame, centre, glyph aspect (sum of word widths / (letters x
     line height), in pixels: ~0.5-0.6 for ordinary type, low = condensed or stretched tall), baseline angle,
     motion, presence (share of spanned samples it was read in: < 1 = strobing / flicker), text and background
     colour (Otsu split of the box's luma into two clusters; the text cluster is the one further, in Lab, from a
     ring just outside the box), contrast, face overlap (YuNet on the event's middle frame + Vision's face
     rectangles; anime faces are mostly missed by both), tier by line height.
  5. Timing: beats and onsets from audio.analyze_audio on the video's own audio, cuts from scenes.detect_shots;
     per event the signed distance in frames at 30 fps from its onset to the nearest beat / onset / cut
     (positive = text after it), whether it ends on a cut (within ON_FRAMES).
  6. Kinds: `caption` (counted in the profile), `body` (a stack of BODY_MIN_LINES+ lines of tiny type with a median
     line height under BODY_MAX_HEIGHT: the paragraph under a name plate, often unreadable, summarised apart; small
     reads beside or inside it while it is on screen are its fragments, `body_of` = its id), `watermark` (the
     uploader's handle from the yt-dlp .info.json next to the video, small pieces of it at about its size or any read
     centred on a small watermark's spot at its size, `watermark_piece`, or the same small text recurring at a frame
     edge), `noise` (under 2 letters or digits, only low-confidence reads, a single sample read at no more than
     FLASH_NOISE_CONF, small type on screen under SMALL_FLASH_S: too brief to read, or a brief partial read or misread
     of a longer caption, in its box while it is on screen, `piece_of` = its id), `ignored` (--ignore texts: footage text such as
     a jersey or a broadcast bug; also a small read of 3+ letters inside, or close to a stretch of, one of their 4+
     letter words). Low-confidence lines never join readable ones in a block.

Outputs: DIR/<stem>/events.json, DIR/<stem>/sheet.jpg (one tile per caption/watermark event: its middle frame with
the line boxes, text, tier, duration), DIR/profile.json and DIR/report.md (all videos + each video).

profile.json (version 1):
  {"version": 1, "params": {"sample_fps", "squash", "tiers": {"small": [0, 0.08], "mid": [0.08, 0.25],
     "giant": [0.25, 1.0]}, "frame_rate": 30, "on_frames": 2},
   "all": SUMMARY, "videos": {"<stem>": SUMMARY}}
  SUMMARY = {"videos", "duration_s", "events" (captions), "events_per_min", "excluded": {kind: n},
    "on_beat_share", "on_beat_chance", "on_onset_share", "on_onset_chance", "on_cut_share", "on_cut_chance", "ends_on_cut_share",
    "reveal_share", "face_overlap_share", "center_y_thirds": {"top", "middle", "bottom"},
    "colors": [{"name", "hex", "count", "share"}],
    "body": {"count", "height", "lines", "duration_frames", "colors"},
    "tiers": {"small" | "mid" | "giant": TIER}}
  TIER = {"count", "share", "height", "width", "duration_frames", "words", "lines", "glyph_aspect", "presence",
    "center_y": STATS each, STATS = {"median", "p10", "p90"} (None when empty); "colors" as above;
    "center_y_thirds"; "reveal_share", "face_overlap_share", "on_beat_share", "on_cut_share", "ends_on_cut_share"}
  Heights are line-box heights / frame height (Vision's box: roughly ascender to baseline, cap height + a little
  for all-caps type). duration_frames counts frames at 30 fps. `*_chance` = the share of a 30 fps timeline within
  ON_FRAMES of a beat / cut: what random onsets would score. Events that are already on screen at the first sample
  are left out of the onset shares, and events still on at the last sample out of ends_on_cut.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import logging
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .config import REPO_ROOT, get_settings

log = logging.getLogger(__name__)

TOOL_VERSION = 1  # bump when the reading of the Swift tool's output changes (its outputVersion is keyed too)
SWIFT_SRC = REPO_ROOT / "tools" / "vision_text" / "main.swift"
MIN_MACOS = "14.0"  # as vision_matte: work/bin is synced to the Mac mini, which runs an older macOS

DEFAULT_FPS = 15.0
DEFAULT_SQUASH = (0.5, 0.25)
DEFAULT_MIN_HEIGHT = 0.008

# tiers by line height / frame height
SMALL_MAX = 0.08
GIANT_MIN = 0.25
TIERS = ("small", "mid", "giant")

STRONG_ONSET_QUANTILE = 0.5  # music onsets at or above this quantile of their strengths count (the top half:
                             # one loud hit can dwarf the rest of the envelope, so no fixed threshold)
FRAME_RATE = 30.0  # offsets and durations are counted in frames at this rate
ON_FRAMES = 2  # "on the beat / on a cut" = within this many frames

# per-sample cleaning
MAX_ANGLE = 100.0  # reads tilted further than this are upside-down misreads
VERTICAL_ANGLE = 45.0  # a line tilted more than this runs up or down the frame: its height is its box's width
ORDINARY_ASPECT = (0.3, 1.3)  # glyph aspects a plain read can be trusted at
NORMAL_ASPECT = 0.55  # glyph width / height of ordinary type: reads far from it were made at the wrong squash
PASS_OVERLAP = 0.6  # two reads cover the same line: vertical IoU and containment both at least this
SQUASH_ONLY_MAX_ASPECT = 0.45  # a read only a squash pass made is kept only for condensed / tall type
ROW_V_IOU = 0.55  # same-row fragments: vertical IoU ...
ROW_GAP = 1.2  # ... and a horizontal gap of at most this many line heights
ROW_HEIGHT_RATIO = 1.5

# tracking lines across samples
MAX_GAP_S = 0.12  # a line missing for up to this long (OCR dropout, strobing type) is still the same line
SAME_TEXT_GAP_S = 0.25  # ... and up to this long when it comes back with the same text (a strobing giant word)
SAME_TEXT_SIM = 0.8
ABSORB_MAX_SAMPLES = 2  # a read this short inside a long line's span, at its place, is a misread of it ...
ABSORB_MIN_SAMPLES = 4  # ... when the long line has at least this many reads
ABSORB_TEXT_SIM = 0.2
TRACK_IOU = 0.3
TRACK_CONTAIN = 0.7  # a growing line: the old box inside the new one
TRACK_HEIGHT_RATIO = 1.6
LOOSE_HEIGHT_RATIO = 3.2  # a read whose box swelled (a glow, a cursor, a squash pass's padding): same columns,
LOOSE_X_OVERLAP = 0.6  # each vertical centre inside the other, and the same text
TEXT_SIM = 0.5
MISREAD_IOU = 0.6  # same place, one read low-confidence: the same line misread
LOW_CONF = 0.5
WORD_SIM = 0.7

# stacking lines into one caption block
BLOCK_HEIGHT_RATIO = 1.8
BLOCK_GAP = 0.8  # vertical gap between stacked lines, in line heights
BLOCK_SIDE_GAP = 1.5  # side by side on one row, in line heights
BLOCK_TIME_OVERLAP = 0.5  # on screen together for at least this share of the shorter one ...
BLOCK_LONG_OVERLAP = 0.25  # ... and this share of the longer one (a caption on for the whole video never takes in
                           # every short read that passes near it)

# kinds
WATERMARK_EDGE = 0.15
WATERMARK_MIN_REPEATS = 3
WATERMARK_PIECE_SIM = 0.6  # a small read this close to a stretch of the handle is a piece of the watermark ...
WATERMARK_PIECE_HEIGHT = (0.6, 1.6)  # ... when its height is within these times the watermark's
IGNORE_PIECE_SIM = 0.75  # a small read of 3+ letters this close to a stretch of an --ignore word is ignored too
NOISE_MIN_ALNUM = 2
NOISE_CONF = 0.45
FLASH_NOISE_CONF = 0.5  # a one-sample read at this confidence or less is noise (Vision's levels: 0.3, 0.5, 1)
SMALL_FLASH_S = 0.1  # a small-tier read on screen for less than this (one sample at 15 fps) is too brief to read: noise
BODY_MIN_LINES = 3  # a stack of at least this many lines of tiny type is body text, not a caption
BODY_MAX_HEIGHT = 0.035  # median line height
BODY_ABSORB_HEIGHT = 1.6  # small reads beside or inside a body block, on screen with it, up to this x its line
BODY_ABSORB_MARGIN = 0.04  # height, are pieces of it (a paragraph is read in fragments): within this of its rows,
BODY_ABSORB_SIDE_GAP = 0.1  # this far to its side (of the frame) ...
BODY_ABSORB_LONG = (5, 2.5)  # ... or a run of at least 5 words up to 2.5x its line height (squash-padded reads)
PIECE_MAX_S = 0.2  # a caption read on screen at most this long ...
PIECE_CONTAIN = 0.8  # ... lying this much inside the box of a longer caption on screen all that time ...
PIECE_HEIGHT = (1 / 2.5, 1.25)  # ... at these times its height is a partial read of it ("LY" in "SIX EYED ANOMALY");
PIECE_MISREAD_CONTAIN = 0.6  # overlapping it this much (either box inside the other) with some of its letters and
                             # at least half as many letters, a misread of it in a swelled box ("deflnlitienmore")

HOMOGLYPHS = str.maketrans({
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T", "У": "Y",
    "Х": "X", "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "І": "I", "і": "i", "Ѕ": "S",
    "ѕ": "s", "Ј": "J", "ј": "j", "Ү": "Y", "Ԛ": "Q", "Ԝ": "W",
})


class StudyError(RuntimeError):
    pass


# ================================================================ the Swift tool

_build_lock = threading.Lock()


def binary_path() -> Path:
    return get_settings().work_dir / "bin" / f"vision_text-macos{MIN_MACOS.split('.')[0]}"


def source_hash(src: Path = SWIFT_SRC) -> str:
    return hashlib.sha1(src.read_bytes()).hexdigest()[:16]


def output_version(src: Path = SWIFT_SRC) -> int:
    """The Swift tool's declared output version (`let outputVersion = N`): the OCR cache is keyed on it, so source
    edits that leave the output alone keep the cache (the binary is still rebuilt on any source change)."""
    m = re.search(r"^let outputVersion = (\d+)", src.read_text(), re.M)
    if not m:
        raise StudyError(f"no outputVersion in {src}")
    return int(m.group(1))


def available() -> bool:
    return sys.platform == "darwin" and (binary_path().exists() or shutil.which("swiftc") is not None)


def ensure_binary(src: Path = SWIFT_SRC, out: Path | None = None) -> Path:
    """The compiled tool, (re)built with `swiftc -O` when missing or when its source hash changed."""
    out = out or binary_path()
    stamp = out.with_name(out.name + ".srchash")
    want = source_hash(src)
    with _build_lock:
        if out.exists() and stamp.exists() and stamp.read_text().strip() == want:
            return out
        if sys.platform != "darwin":
            raise StudyError("the caption study needs macOS (Apple Vision)")
        swiftc = shutil.which("swiftc")
        if not swiftc:
            raise StudyError("swiftc not found: install the Xcode command line tools (xcode-select --install)")
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp")
        target = f"{platform.machine()}-apple-macos{MIN_MACOS}"
        proc = subprocess.run([swiftc, "-O", "-suppress-warnings", "-target", target, "-o", str(tmp), str(src)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            tmp.unlink(missing_ok=True)
            raise StudyError(f"swiftc failed:\n{proc.stderr[-3000:]}")
        os.replace(tmp, out)
        stamp.write_text(want + "\n")
        log.info("built %s", out)
        return out


def default_cache_dir() -> Path:
    return get_settings().work_dir / "cache" / "captionstudy"


def ocr_cache_key(src: Path, fps: float, squash, min_height: float, start: float = 0.0,
                  end: float | None = None) -> str:
    st = Path(src).stat()
    parts = [TOOL_VERSION, output_version(), str(Path(src).resolve()), st.st_size, st.st_mtime_ns,
             round(float(fps), 4), [round(float(s), 4) for s in squash], round(float(min_height), 5),
             round(float(start), 3), None if end is None else round(float(end), 3)]
    return hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:20]


def run_ocr(src: Path, *, fps: float = DEFAULT_FPS, squash=DEFAULT_SQUASH, min_height: float = DEFAULT_MIN_HEIGHT,
            start: float = 0.0, end: float | None = None, cache_dir: Path | None = None, use_cache: bool = True,
            timeout: float = 7200) -> list[dict]:
    """The Swift tool's per-sample lines for `src` (cached). A cached run at 2-4x this rate is decimated to it
    instead of running the tool again (the sample nearest each of this rate's times)."""
    src = Path(src)
    cache_dir = Path(cache_dir) if cache_dir is not None else default_cache_dir()
    key = ocr_cache_key(src, fps, squash, min_height, start, end)
    f = cache_dir / f"ocr-{src.stem[:40]}-{key}.jsonl"
    if use_cache and f.exists():
        return _read_jsonl(f)
    if use_cache:
        for mult in (2, 3, 4):
            g = cache_dir / f"ocr-{src.stem[:40]}-{ocr_cache_key(src, fps * mult, squash, min_height, start, end)}.jsonl"
            if g.exists():
                log.info("vision_text %s: decimating the cached %g fps run to %g fps", src.name, fps * mult, fps)
                return decimate(_read_jsonl(g), fps, start)
    exe = ensure_binary()
    cmd = [str(exe), str(src), "--fps", str(fps), "--min-height", str(min_height), "--start", f"{start:.4f}"]
    if end is not None:
        cmd += ["--end", f"{end:.4f}"]
    if squash:
        cmd += ["--squash", ",".join(f"{s:g}" for s in squash)]
    cache_dir.mkdir(parents=True, exist_ok=True)
    err_log = f.with_suffix(".log")  # the tool's stderr as it runs (retries, CPU fallback, progress, summary)
    with open(err_log, "w") as errf:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=errf, text=True, timeout=timeout)
    err_text = err_log.read_text()
    if proc.returncode != 0:
        raise StudyError(f"vision_text failed on {src}: {err_text.strip()[-2000:]}")
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    frames = [json.loads(line) for line in lines]
    tail = err_text.strip().splitlines()
    if tail:
        log.info("vision_text %s: %s", src.name, tail[-1][:300])
    if "switching to the CPU" in err_text:
        log.warning("vision_text %s: the Neural Engine refused Vision's models; the run finished on the CPU", src.name)
    failed = sum(1 for fr in frames if fr.get("error"))
    if failed:  # Vision gave up on some samples (after retries): use the run, but never cache it
        log.warning("vision_text %s: %d of %d samples failed (not cached): %s", src.name, failed, len(frames),
                    next(fr["error"] for fr in frames if fr.get("error"))[:200])
        return frames
    tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
    tmp.write_text("\n".join(lines) + "\n")
    os.replace(tmp, f)
    return frames


def _read_jsonl(f: Path) -> list[dict]:
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()]


def decimate(frames: list[dict], fps: float, start: float = 0.0) -> list[dict]:
    """Samples of a faster run thinned to `fps`: for each time start + k/fps, the sample nearest it (each once)."""
    if not frames:
        return []
    ts = np.array([float(fr["t"]) for fr in frames])
    out, last = [], -1
    n = int(np.floor((ts[-1] - start) * fps + 1e-6)) + 1
    for k in range(max(n, 0)):
        i = int(np.argmin(np.abs(ts - (start + k / fps))))
        if i != last:
            out.append(frames[i])
            last = i
    return out


# ================================================================ text + box helpers

def norm_text(s: str) -> str:
    """Display text: Cyrillic look-alikes to Latin, whitespace collapsed."""
    s = unicodedata.normalize("NFC", s).translate(HOMOGLYPHS)
    return re.sub(r"\s+", " ", s).strip()


def key_of(s: str) -> str:
    """Comparison key: upper case, letters/digits and single spaces only."""
    s = norm_text(s).upper()
    s = re.sub(r"[^\w ]+", "", s).replace("_", "")
    return re.sub(r"\s+", " ", s).strip()


def words_of(s: str) -> list[str]:
    return [w for w in key_of(s).split(" ") if w]


def alnum_count(s: str) -> int:
    return sum(ch.isalnum() for ch in norm_text(s))


def latin_share(s: str) -> float:
    letters = [ch for ch in s if ch.isalpha()]
    if not letters:
        return 1.0
    return sum(ch.isascii() for ch in letters) / len(letters)


def text_sim(a: str, b: str) -> float:
    ka, kb = key_of(a).replace(" ", ""), key_of(b).replace(" ", "")
    if not ka or not kb:
        return 0.0
    return difflib.SequenceMatcher(None, ka, kb, autojunk=False).ratio()


def word_prefix(short: str, long: str) -> bool:
    """The words of `short` are a (fuzzy) prefix of the words of `long`, which has more words."""
    ws, wl = words_of(short), words_of(long)
    if not ws or len(ws) >= len(wl):
        return False
    return all(difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= WORD_SIM for a, b in zip(ws, wl, strict=False))


def area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def inter(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def iou(a, b) -> float:
    i = inter(a, b)
    u = area(a) + area(b) - i
    return i / u if u > 0 else 0.0


def containment(a, b) -> float:
    """Intersection over the smaller box."""
    m = min(area(a), area(b))
    return inter(a, b) / m if m > 0 else 0.0


def v_iou(a, b) -> float:
    i = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = max(a[3], b[3]) - min(a[1], b[1])
    return i / u if u > 0 else 0.0


def union_box(boxes) -> list[float]:
    bs = list(boxes)
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]


def h_of(b) -> float:
    return b[3] - b[1]


def tier_of(height: float) -> str:
    if height < SMALL_MAX:
        return "small"
    if height > GIANT_MIN:
        return "giant"
    return "mid"


def is_vertical(item: dict) -> bool:
    return abs(float(item.get("angle", 0.0))) > VERTICAL_ANGLE


def line_size(item: dict, W: int, H: int) -> tuple[float, float]:
    """(line height / frame height, line length / frame width) of a read: for a line running up or down the frame
    (vertical type) the height is its box's width and the length its box's height, in pixels."""
    b = item["box"]
    if is_vertical(item):
        return (b[2] - b[0]) * W / H, (b[3] - b[1]) * H / W
    return b[3] - b[1], b[2] - b[0]


def glyph_aspect(item: dict, W: int, H: int) -> float | None:
    """Sum of word widths / (letters x line height), in pixels (as read: squash undone). ~0.55 for ordinary type.
    For vertical type, along the line and across it."""
    box = item["box"]
    vert = is_vertical(item)
    h_px = (box[2] - box[0]) * W if vert else h_of(box) * H
    words = [w for w in item.get("words", []) if w.get("box") and alnum_count(w["text"])]
    chars = sum(len(norm_text(w["text"])) for w in words)
    if words and chars:
        boxes = [w["box"] for w in words]
        if len(boxes) > 1 and all(np.allclose(b, boxes[0], atol=1e-3) for b in boxes):
            words = []  # Vision gave every word the line's box: no word geometry
        else:
            w_px = sum(((b[3] - b[1]) * H if vert else (b[2] - b[0]) * W) for b in boxes)
    if not words or not chars:
        chars = len(norm_text(item["text"]))
        w_px = (box[3] - box[1]) * H if vert else (box[2] - box[0]) * W
    if chars <= 0 or h_px <= 0:
        return None
    return float(w_px / (chars * h_px))


# ================================================================ per-sample cleaning

def _item_score(it: dict, W: int, H: int) -> float:
    sq = float(it.get("squash", 1.0))
    a = glyph_aspect(it, W, H)
    pen = 0.0
    if a:
        pen = min(1.0, 0.3 * abs(math.log(max(a / sq, 1e-3) / NORMAL_ASPECT)))
    return float(it.get("conf", 0.0)) - pen - 0.5 * (1.0 - latin_share(it["text"]))


def clean_items(items: list[dict], W: int, H: int) -> list[dict]:
    """One sample's reads -> lines: junk dropped, duplicate reads across squash passes resolved, row fragments
    merged. Each returned item gets `text` normalised and keeps `conf`, `box`, `words`, `angle`, `squash`."""
    keep = []
    for it in items:
        if abs(float(it.get("angle", 0.0))) > MAX_ANGLE:
            continue
        t = norm_text(it.get("text", ""))
        if not alnum_count(t):
            continue
        b = [float(v) for v in it["box"]]
        if b[2] <= b[0] or b[3] <= b[1]:
            continue
        keep.append({**it, "text": t, "box": b, "score": _item_score({**it, "text": t, "box": b}, W, H)})
    # vertical type (a line running down the frame) is often read in pieces by one pass and whole by another:
    # pieces down one column are joined per pass, then a piece lying inside a longer read of its column, with its
    # letters in that read, is dropped (the longest read of the column is kept)
    vert = [it for it in keep if is_vertical(it)]
    if vert:
        passes: dict[float, list[dict]] = {}
        for it in vert:
            passes.setdefault(float(it.get("squash", 1.0)), []).append(it)
        joined = [_transposed(m) for g in passes.values() for m in merge_row_fragments([_transposed(x) for x in g])]
        joined.sort(key=lambda x: -alnum_count(x["text"]))
        cols: list[dict] = []
        for it in joined:
            host = next((c for c in cols if _in_column(it["box"], c["box"]) and _text_within(it["text"], c["text"])),
                        None)
            if host is None:
                cols.append(it)
            elif float(it.get("squash", 1.0)) == 1.0:
                host["plain_dup"] = True  # the plain pass saw this column too
        keep = [it for it in keep if not is_vertical(it)] + cols
    # duplicate reads of one line (the plain pass and the squash passes): keep the best score
    keep.sort(key=lambda x: -x["score"])
    chosen: list[dict] = []
    for it in keep:
        dup = next((c for c in chosen if _same_line(it, c)), None)
        if dup is None:
            chosen.append(it)
        elif float(it.get("squash", 1.0)) == 1.0:
            dup["plain_dup"] = True
            # a confident plain read of ordinary-proportioned type beats a squash read of it (the squash read of
            # small type has a padded box, so its aspect looks condensed and its score flattered)
            a = glyph_aspect(it, W, H) or 0.0
            if (float(dup.get("squash", 1.0)) < 1.0 and float(it["conf"]) >= float(dup["conf"])
                    and ORDINARY_ASPECT[0] <= a <= ORDINARY_ASPECT[1]):
                chosen[chosen.index(dup)] = {**it, "plain_dup": True}
    # a squash read nobody else saw, of type with ordinary proportions: the plain pass would have read it, so it is
    # a stray glyph or texture read at the wrong scale ("17" in a spark); squash passes are for tall type only
    chosen = [c for c in chosen if float(c.get("squash", 1.0)) == 1.0 or c.get("plain_dup")
              or (glyph_aspect(c, W, H) or 0.0) < SQUASH_ONLY_MAX_ASPECT]
    return merge_row_fragments([c for c in chosen if not is_vertical(c)]) + [c for c in chosen if is_vertical(c)]


def _transposed(it: dict) -> dict:
    """A vertical line with x and y swapped, so the row tools join its pieces down the column."""
    def tb(b):
        return [b[1], b[0], b[3], b[2]]
    out = {**it, "box": tb(it["box"])}
    if it.get("words"):
        out["words"] = [{**w, "box": tb(w["box"])} if w.get("box") else w for w in it["words"]]
    return out


def _in_column(a, b) -> bool:
    """Box `a` lies along box `b`'s column: mostly inside its length, overlapping its width."""
    yi = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    xi = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    return yi >= 0.8 * (a[3] - a[1]) and xi >= 0.5 * min(a[2] - a[0], b[2] - b[0])


def _text_within(small: str, big: str) -> bool:
    """Most of `small`'s letters appear, in order, in `big` (a piece of a line read whole elsewhere)."""
    a, b = key_of(small).replace(" ", ""), key_of(big).replace(" ", "")
    if not a:
        return True
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(blk.size for blk in m.get_matching_blocks()) >= 0.75 * len(a)


def _same_line(a: dict, b: dict) -> bool:
    """Two reads of one line. From one pass: the boxes overlap strongly. Across passes (a squashed read's box is
    padded and coarsely quantised vertically, so small type gets a much taller box): mostly the same columns, and
    each box's vertical centre inside the other."""
    ba, bb = a["box"], b["box"]
    if float(a.get("squash", 1.0)) == float(b.get("squash", 1.0)):
        return v_iou(ba, bb) >= PASS_OVERLAP and containment(ba, bb) >= PASS_OVERLAP
    xi = max(0.0, min(ba[2], bb[2]) - max(ba[0], bb[0]))
    xc = xi / max(min(ba[2] - ba[0], bb[2] - bb[0]), 1e-6)
    if xc < PASS_OVERLAP:
        return False
    cya, cyb = (ba[1] + ba[3]) / 2, (bb[1] + bb[3]) / 2
    if bb[1] <= cya <= bb[3] and ba[1] <= cyb <= ba[3]:
        return True
    # the padding can be lopsided: the smaller box's centre inside the larger one, and the same words
    small, large = (ba, bb) if h_of(ba) <= h_of(bb) else (bb, ba)
    cs = (small[1] + small[3]) / 2
    return large[1] <= cs <= large[3] and text_sim(a["text"], b["text"]) >= TEXT_SIM


def merge_row_fragments(items: list[dict]) -> list[dict]:
    """Pieces of one line on one row (similar height, small gap) joined left to right."""
    items = sorted(items, key=lambda x: x["box"][0])
    out: list[dict] = []
    used = [False] * len(items)
    for i, it in enumerate(items):
        if used[i]:
            continue
        group = [it]
        used[i] = True
        changed = True
        while changed:
            changed = False
            cur = union_box(g["box"] for g in group)
            for j, other in enumerate(items):
                if used[j]:
                    continue
                b = other["box"]
                hc, hb = h_of(cur), h_of(b)
                ratio = max(hc, hb) / max(min(hc, hb), 1e-6)
                gap = max(b[0] - cur[2], cur[0] - b[2])
                if v_iou(cur, b) >= ROW_V_IOU and ratio <= ROW_HEIGHT_RATIO and gap <= ROW_GAP * max(hc, hb):
                    group.append(other)
                    used[j] = True
                    changed = True
        if len(group) == 1:
            out.append(it)
            continue
        group.sort(key=lambda g: g["box"][0])
        out.append({
            "text": " ".join(g["text"] for g in group),
            "conf": float(min(g["conf"] for g in group)),
            "box": union_box(g["box"] for g in group),
            "words": [w for g in group for w in (g.get("words") or [{"text": g["text"], "box": g["box"]}])],
            "angle": float(np.median([g.get("angle", 0.0) for g in group])),
            "squash": group[0].get("squash", 1.0),
            "score": float(np.mean([g["score"] for g in group])),
            "fragments": len(group),
        })
    return out


# ================================================================ tracking lines

@dataclass
class Obs:
    k: int  # sample index
    t: float
    text: str
    conf: float
    box: list[float]
    words: list = field(default_factory=list)
    angle: float = 0.0
    squash: float = 1.0
    aspect: float | None = None
    height: float = 0.0  # line height / frame height (across the line: a vertical line's box width)
    length: float = 0.0  # line length / frame width (along the line)


@dataclass
class LineTrack:
    obs: list[Obs] = field(default_factory=list)

    @property
    def last(self) -> Obs:
        return self.obs[-1]


def _text_match(text: str, conf: float, track: LineTrack, box_iou: float) -> float | None:
    """Text agreement of a read with a track (its last few reads); None = not the same line."""
    recent = track.obs[-3:]
    best = max(text_sim(text, o.text) for o in recent)
    if best >= TEXT_SIM:
        return best
    if any(word_prefix(text, o.text) or word_prefix(o.text, text) for o in recent):
        return TEXT_SIM
    if box_iou >= MISREAD_IOU and (conf < LOW_CONF or min(o.conf for o in recent) < LOW_CONF):
        return 0.1
    return None


def _same_place(b, tb) -> str | None:
    """Where two reads sit relative to each other: "tight" (similar height, overlapping), "loose" (one box swelled
    around the same line: same columns, each vertical centre inside the other) or None (elsewhere)."""
    hb, ht = h_of(b), h_of(tb)
    ratio = max(hb, ht) / max(min(hb, ht), 1e-6)
    if ratio <= TRACK_HEIGHT_RATIO and (iou(b, tb) >= TRACK_IOU or containment(b, tb) >= TRACK_CONTAIN):
        return "tight"
    if ratio > LOOSE_HEIGHT_RATIO:
        return None
    xi = max(0.0, min(b[2], tb[2]) - max(b[0], tb[0]))
    if xi / max(min(b[2] - b[0], tb[2] - tb[0]), 1e-6) < LOOSE_X_OVERLAP:
        return None
    cb, ct = (b[1] + b[3]) / 2, (tb[1] + tb[3]) / 2
    return "loose" if tb[1] <= cb <= tb[3] and b[1] <= ct <= b[3] else None


def track_lines(samples: list[dict], W: int, H: int, fps: float) -> list[LineTrack]:
    """Link each sample's cleaned lines into tracks. `samples`: [{"t", "items": cleaned}] in time order."""
    dt = 1.0 / fps
    active: list[LineTrack] = []
    done: list[LineTrack] = []
    for k, s in enumerate(samples):
        t = float(s["t"])
        still = []
        for tr in active:
            (still if t - tr.last.t <= MAX_GAP_S + dt + 1e-6 else done).append(tr)
        active = still
        pairs = []
        for i, it in enumerate(s["items"]):
            for j, tr in enumerate(active):
                if tr.last.k == k:
                    continue
                b, tb = it["box"], tr.last.box
                place = _same_place(b, tb)
                if place is None:
                    continue
                ov = iou(b, tb)
                tm = _text_match(it["text"], float(it["conf"]), tr, ov)
                if tm is None or (place == "loose" and tm < TEXT_SIM):
                    continue
                pairs.append((ov + tm, i, j))
        pairs.sort(reverse=True)
        used_i, used_j = set(), set()
        for _, i, j in pairs:
            if i in used_i or j in used_j:
                continue
            used_i.add(i)
            used_j.add(j)
            active[j].obs.append(_obs(k, t, s["items"][i], W, H))
        for i, it in enumerate(s["items"]):
            if i not in used_i:
                active.append(LineTrack([_obs(k, t, it, W, H)]))
    return sorted(done + active, key=lambda tr: (tr.obs[0].t, tr.obs[0].box[1]))


def _main_text(tr: LineTrack) -> str:
    votes: Counter = Counter()
    for o in tr.obs:
        votes[o.text] += o.conf
    return votes.most_common(1)[0][0]


def merge_tracks(tracks: list[LineTrack], fps: float) -> list[LineTrack]:
    """Tracks that are one line (the tracker split it: a typing animation, alternating misreads, a dropout longer
    than one sample at a moment the box jumped, a strobing word): overlapping or adjoining in time (up to
    SAME_TEXT_GAP_S apart when the text is the same), same place, same or growing text (or one of them only ever
    read with low confidence). Then a track of at most ABSORB_MAX_SAMPLES reads lying inside a long line's time
    span at its place, with some letters in common (or read with low confidence), is absorbed as a misread of it
    ("PRDREI" between two reads of a giant "UNBREAKABLE"). Reads are pooled, one per sample (the most confident,
    then the longest)."""
    dt = 1.0 / fps

    def info(tr: LineTrack):
        box = [float(v) for v in np.median([o.box for o in tr.obs], axis=0)]
        return tr.obs[0].t, tr.obs[-1].t, box, _main_text(tr), float(np.mean([o.conf for o in tr.obs])), len(tr.obs)

    def joined(groups: dict[int, list[LineTrack]]) -> list[LineTrack]:
        out = []
        for g in groups.values():
            if len(g) == 1:
                out.append(g[0])
                continue
            best: dict[int, Obs] = {}
            for tr in g:
                for o in tr.obs:
                    cur = best.get(o.k)
                    if cur is None or (o.conf, len(o.text)) > (cur.conf, len(cur.text)):
                        best[o.k] = o
            out.append(LineTrack([best[k] for k in sorted(best)]))
        return sorted(out, key=lambda tr: (tr.obs[0].t, tr.obs[0].box[1]))

    def union(tracks: list[LineTrack], same) -> list[LineTrack]:
        n = len(tracks)
        inf = [info(tr) for tr in tracks]
        parent = list(range(n))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i in range(n):
            for j in range(i + 1, n):
                if same(inf[i], inf[j]):
                    parent[find(i)] = find(j)
        groups: dict[int, list[LineTrack]] = {}
        for i, tr in enumerate(tracks):
            groups.setdefault(find(i), []).append(tr)
        return joined(groups)

    def one_line(a, b) -> bool:
        a0, a1, ba, ta, ca, _ = a
        b0, b1, bb, tb, cb, _ = b
        gap = max(b0 - a1, a0 - b1)
        if gap > MAX_GAP_S + dt + 1e-6 and (gap > SAME_TEXT_GAP_S + dt + 1e-6 or text_sim(ta, tb) < SAME_TEXT_SIM):
            return False
        place = _same_place(ba, bb)
        if place is None:
            return False
        same_text = text_sim(ta, tb) >= TEXT_SIM or word_prefix(ta, tb) or word_prefix(tb, ta)
        return same_text or (place == "tight" and iou(ba, bb) >= MISREAD_IOU and min(ca, cb) < LOW_CONF)

    def misread(a, b) -> bool:
        short, long_ = (a, b) if a[5] <= b[5] else (b, a)
        if short[5] > ABSORB_MAX_SAMPLES or long_[5] < ABSORB_MIN_SAMPLES:
            return False
        if not (long_[0] < short[0] - 1e-6 and short[1] < long_[1] - 1e-6):  # strictly inside: a word just before
            return False                                                       # or after it is a word of its own
        if _same_place(short[2], long_[2]) is None:
            return False
        return text_sim(short[3], long_[3]) >= ABSORB_TEXT_SIM or short[4] < LOW_CONF

    return union(union(tracks, one_line), misread)


def _obs(k: int, t: float, it: dict, W: int, H: int) -> Obs:
    height, length = line_size(it, W, H)
    return Obs(k=k, t=t, text=it["text"], conf=float(it["conf"]), box=list(it["box"]), words=it.get("words", []),
               angle=float(it.get("angle", 0.0)), squash=float(it.get("squash", 1.0)), aspect=glyph_aspect(it, W, H),
               height=height, length=length)


def _stats_med(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return float(np.median(xs)) if xs else None


def summarize_line(tr: LineTrack, fps: float) -> dict:
    """One tracked line: chosen text, reveal + word times, median geometry."""
    dt = 1.0 / fps
    good = [o for o in tr.obs if o.conf >= LOW_CONF] or tr.obs
    cands = list(dict.fromkeys(o.text for o in good))

    def vote(r: str) -> float:
        return sum(o.conf * text_sim(r, o.text) for o in good) + 1e-3 * len(key_of(r))

    medoid = max(cands, key=vote)
    # a line that grows word by word: the longest repeated (or final) extension of the medoid is the full line
    ext = [r for r in cands if word_prefix(medoid, r)]
    full = medoid
    if ext:
        counts = Counter(o.text for o in good)
        rep = [r for r in ext if counts[r] >= 2 or r == good[-1].text]
        if rep:
            full = max(rep, key=lambda r: (len(words_of(r)), counts[r]))
    nw = len(words_of(full))
    full_obs = [o for o in good if o.text == full or (len(words_of(o.text)) >= nw and text_sim(o.text, full) >= 0.8)]
    if not full_obs:
        full_obs = [o for o in good if o.text == medoid] or good
    t_full = min(o.t for o in full_obs)
    word_times = []
    fw = words_of(full)
    for i in range(nw):
        ts = [o.t for o in good if (word_prefix(o.text, full) and len(words_of(o.text)) >= i + 1) and o.t < t_full]
        word_times.append(min(ts) if ts else t_full)
    for i in range(1, nw):  # a word never appears before the one it follows
        word_times[i] = max(word_times[i], word_times[i - 1])
    reveal = nw >= 2 and any(word_prefix(o.text, full) and o.t < t_full for o in good) and \
        word_times[-1] - word_times[0] >= dt - 1e-6
    start = tr.obs[0].t
    end = tr.obs[-1].t + dt
    spanned = int(round((tr.obs[-1].t - start) * fps)) + 1
    boxes = np.array([o.box for o in full_obs])
    box = [float(v) for v in np.median(boxes, axis=0)]
    centers = np.array([[(o.box[0] + o.box[2]) / 2, (o.box[1] + o.box[3]) / 2] for o in tr.obs])
    return {
        "text": full, "words": fw, "start": start, "end": end, "samples": len(tr.obs),
        "presence": round(min(1.0, len(tr.obs) / max(spanned, 1)), 3),
        "box": box, "height": float(np.median([o.height or h_of(o.box) for o in full_obs])),
        "width": float(np.median([o.length or (o.box[2] - o.box[0]) for o in full_obs])),
        "vertical": bool(np.median([abs(o.angle) > VERTICAL_ANGLE for o in full_obs]) >= 0.5),
        "glyph_aspect": _stats_med(o.aspect for o in full_obs),
        "angle": float(np.median([o.angle for o in full_obs])),
        "conf": float(np.mean([o.conf for o in tr.obs])),
        "reveal": bool(reveal),
        "word_times": [{"word": w, "t": round(float(t), 3)} for w, t in zip(fw, word_times, strict=True)],
        "motion": float(np.max(np.ptp(centers, axis=0))) if len(centers) > 1 else 0.0,
        "reads": dict(Counter(o.text for o in tr.obs).most_common(6)),
        "sample_times": [o.t for o in tr.obs],
        "squashed": round(sum(o.squash < 1 for o in tr.obs) / len(tr.obs), 3),
    }


# ================================================================ lines -> caption events

def _stackable(a: dict, b: dict, fps: float) -> bool:
    dt = 1.0 / fps
    if a.get("vertical") or b.get("vertical"):  # type running down the frame never stacks into a caption block
        return False
    if (a["conf"] < NOISE_CONF) != (b["conf"] < NOISE_CONF):  # unreadable lines never join readable ones
        return False
    da, db = a["end"] - a["start"], b["end"] - b["start"]
    overlap = min(a["end"], b["end"]) - max(a["start"], b["start"])
    if (overlap < BLOCK_TIME_OVERLAP * min(da, db) - 1e-6 or overlap < BLOCK_LONG_OVERLAP * max(da, db) - 1e-6
            or overlap < dt - 1e-6):
        return False
    ba, bb = a["box"], b["box"]
    ha, hb = h_of(ba), h_of(bb)
    if max(ha, hb) / max(min(ha, hb), 1e-6) > BLOCK_HEIGHT_RATIO:
        return False
    hmax = max(ha, hb)
    if v_iou(ba, bb) >= 0.5:  # same row: side by side
        gap = max(bb[0] - ba[2], ba[0] - bb[2])
        return gap <= BLOCK_SIDE_GAP * hmax
    vgap = max(bb[1] - ba[3], ba[1] - bb[3])
    if vgap > BLOCK_GAP * hmax:
        return False
    x_overlap = min(ba[2], bb[2]) - max(ba[0], bb[0])
    return x_overlap > 0 or abs(ba[0] - bb[0]) <= hmax


def group_blocks(lines: list[dict], fps: float) -> list[list[dict]]:
    """Union of stackable lines (one under another, similar size, on screen together)."""
    parent = list(range(len(lines)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # closest pairs first, and a union only while the whole block stays within BLOCK_HEIGHT_RATIO (pairwise checks
    # alone chain tiny body text up to a headline through lines of in-between sizes)
    lo = [ln["height"] for ln in lines]
    hi = list(lo)
    pairs = []
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            if _stackable(lines[i], lines[j], fps):
                ba, bb = lines[i]["box"], lines[j]["box"]
                pairs.append((max(0.0, bb[1] - ba[3], ba[1] - bb[3], bb[0] - ba[2], ba[0] - bb[2]), i, j))
    for _, i, j in sorted(pairs):
        ri, rj = find(i), find(j)
        if ri == rj:
            continue
        l2, h2 = min(lo[ri], lo[rj]), max(hi[ri], hi[rj])
        if h2 / max(l2, 1e-6) > BLOCK_HEIGHT_RATIO:
            continue
        parent[ri] = rj
        lo[rj], hi[rj] = l2, h2
    groups: dict[int, list[dict]] = {}
    for i, ln in enumerate(lines):
        groups.setdefault(find(i), []).append(ln)
    return sorted(groups.values(), key=lambda g: min(ln["start"] for ln in g))


def make_event(lines: list[dict], fps: float) -> dict:
    dt = 1.0 / fps
    row = 0.5 * max(h_of(ln["box"]) for ln in lines)  # reading order: rows top to bottom, then left to right
    lines = sorted(lines, key=lambda ln: (round((ln["box"][1] + ln["box"][3]) / 2 / max(row, 1e-3)), ln["box"][0]))
    starts = [ln["start"] for ln in lines]
    word_times = []
    for ln in lines:
        word_times += ln["word_times"]
    reveal = any(ln["reveal"] for ln in lines) or (len(lines) >= 2 and max(starts) - min(starts) >= 1.5 * dt)
    chars = [max(1, alnum_count(ln["text"])) for ln in lines]
    aspects = [(ln["glyph_aspect"], c) for ln, c in zip(lines, chars, strict=True) if ln["glyph_aspect"]]
    box = union_box(ln["box"] for ln in lines)
    main = max(lines, key=lambda ln: ln["height"] * max(1, alnum_count(ln["text"])))
    all_times = sorted({t for ln in lines for t in ln["sample_times"]})
    start, end = min(starts), max(ln["end"] for ln in lines)
    text = " ".join(ln["text"] for ln in lines)
    return {
        "text": text,
        "words": [w for ln in lines for w in ln["words"]],
        "n_words": sum(len(ln["words"]) for ln in lines),
        "n_lines": len(lines),
        "start": round(start, 4), "end": round(end, 4),
        "duration_s": round(end - start, 4),
        "duration_frames": int(round((end - start) * FRAME_RATE)),
        "box": [round(v, 4) for v in box],
        "height": round(max(ln["height"] for ln in lines), 4),
        "block_height": round(h_of(box), 4),
        "width": round(main["width"] if main.get("vertical") and len(lines) == 1 else box[2] - box[0], 4),
        "vertical": bool(main.get("vertical")),
        "center_x": round((box[0] + box[2]) / 2, 4),
        "center_y": round((box[1] + box[3]) / 2, 4),
        "glyph_aspect": round(sum(a * c for a, c in aspects) / sum(c for _, c in aspects), 4) if aspects else None,
        "angle": round(main["angle"], 1),
        "motion": round(max(ln["motion"] for ln in lines), 4),
        "presence": round(float(np.mean([ln["presence"] for ln in lines])), 3),
        "conf": round(float(np.mean([ln["conf"] for ln in lines])), 3),
        "reveal": bool(reveal),
        "word_times": word_times,
        "tier": tier_of(max(ln["height"] for ln in lines)),
        "samples": len(all_times),
        "squashed": round(float(np.mean([ln["squashed"] for ln in lines])), 3),
        "lines": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in ln.items() if k != "sample_times"}
                  for ln in lines],
        "_times": all_times,
        "_main_box": main["box"],
    }


def build_events(frames: list[dict], W: int, H: int, fps: float) -> list[dict]:
    """Raw OCR samples -> caption events (pure: no pixels). Kinds and pixel measures are added later."""
    samples = [{"t": float(f["t"]), "items": clean_items(f.get("items", []), W, H)} for f in frames]
    lines = [summarize_line(tr, fps) for tr in merge_tracks(track_lines(samples, W, H, fps), fps)]
    events = [make_event(g, fps) for g in group_blocks(lines, fps)]
    for i, e in enumerate(events):
        e["id"] = i
    return events


# ================================================================ kinds

def handle_names(video: Path) -> list[str]:
    """The uploader's names from the yt-dlp .info.json beside the video (letters/digits only, upper case)."""
    info = Path(video).with_suffix(".info.json")
    names: list[str] = []
    if info.exists():
        try:
            d = json.loads(info.read_text())
        except (OSError, json.JSONDecodeError):
            d = {}
        for k in ("uploader", "uploader_id", "channel", "creator", "artist"):
            v = d.get(k)
            if isinstance(v, str) and v:
                names.append(re.sub(r"[^A-Z0-9]", "", v.upper()))
    return [n for n in dict.fromkeys(names) if len(n) >= 3]


def _line_height(e: dict) -> float:
    hs = [ln["height"] for ln in e.get("lines") or []]
    return float(np.median(hs)) if hs else float(e["height"])


def _handle_piece(k: str, handle: str, sim: float = 0.6, shorter: bool = True) -> bool:
    """`k` (letters only) is a piece of `handle`: inside it, or close (ratio >= sim) to a stretch of it of about its
    length (one letter shorter too when `shorter`)."""
    if k in handle:
        return True
    n = len(k)
    best = 0.0
    for L in ((n - 1, n, n + 1) if shorter else (n, n + 1)):
        for i in range(0, max(1, len(handle) - L + 1)):
            best = max(best, difflib.SequenceMatcher(None, k, handle[i:i + L], autojunk=False).ratio())
    return best >= sim


def classify(events: list[dict], handles: list[str], ignore: list[str] | None = None) -> None:
    """Set each event's `kind`: caption / body / watermark / noise / ignored."""
    ignore_keys = [key_of(s) for s in (ignore or []) if key_of(s)]
    ignore_words = [w for ik in ignore_keys for w in ik.split() if len(w) >= 4]  # a read of a few of its letters
    edge = WATERMARK_EDGE
    for e in events:
        k = key_of(e["text"]).replace(" ", "")
        if e["n_lines"] >= BODY_MIN_LINES and _line_height(e) < BODY_MAX_HEIGHT:
            e["kind"] = "body"  # a paragraph of tiny type (often too small to read: its text is unreliable)
        elif (alnum_count(e["text"]) < NOISE_MIN_ALNUM or e["conf"] < NOISE_CONF
              or (e.get("samples", 2) <= 1 and e["conf"] <= FLASH_NOISE_CONF)
              or (e["tier"] == "small" and e["end"] - e["start"] < SMALL_FLASH_S)):
            e["kind"] = "noise"
        elif any(key_of(e["text"]) == ik or text_sim(e["text"], ik) >= 0.85 for ik in ignore_keys) or (
                e["tier"] == "small" and len(k) >= 3
                and any(_handle_piece(k, w, IGNORE_PIECE_SIM, shorter=False) for w in ignore_words)):
            e["kind"] = "ignored"
        elif len(k) >= 3 and any(k in h or (len(h) >= 4 and h in k) for h in handles):
            e["kind"] = "watermark"
        else:
            e["kind"] = "caption"
    # pieces of the handle watermark (a faint or moving logo read a few letters at a time): small, about the
    # watermark's size, letters of the handle; or a misread centred on a small watermark's spot ("lopo", a blurred
    # "dodos" in a swelled box) at its size or with letters of the handle
    wms = [e for e in events if e["kind"] == "watermark"]
    wm_h = [e["height"] for e in wms]
    spots = [w["box"] for w in wms if w["tier"] == "small"]
    for e in events:
        if e["kind"] not in ("caption", "noise") or e["tier"] == "giant":
            continue
        k = key_of(e["text"]).replace(" ", "")
        piece = len(k) >= 2 and any(_handle_piece(k, h, WATERMARK_PIECE_SIM) for h in handles)
        if wm_h:
            ref = float(np.median(wm_h))
            size_ok = WATERMARK_PIECE_HEIGHT[0] * ref <= e["height"] <= WATERMARK_PIECE_HEIGHT[1] * ref
        else:
            size_ok = len(k) >= 3
        at_spot = any(b[0] <= e["center_x"] <= b[2] and b[1] <= e["center_y"] <= b[3] for b in spots)
        if (e["tier"] == "small" and piece and size_ok) or (at_spot and (piece or size_ok)):
            e["kind"] = "watermark"
            e["watermark_piece"] = True
    # fragments of a body block read as lines of their own
    bodies = [e for e in events if e["kind"] == "body"]
    for e in events:
        if e["kind"] not in ("caption", "noise") or e["tier"] != "small":
            continue
        for b in bodies:
            bx, ex, m = b["box"], e["box"], BODY_ABSORB_MARGIN
            overlap = min(e["end"], b["end"]) - max(e["start"], b["start"])
            side_gap = max(0.0, ex[0] - bx[2], bx[0] - ex[2])
            ratio = _line_height(e) / max(_line_height(b), 1e-6)
            tall_ok = ratio <= BODY_ABSORB_HEIGHT or (e["n_words"] >= BODY_ABSORB_LONG[0]
                                                       and ratio <= BODY_ABSORB_LONG[1])
            if (bx[1] - m <= e["center_y"] <= bx[3] + m and side_gap <= BODY_ABSORB_SIDE_GAP and tall_ok
                    and overlap >= 0.5 * (e["end"] - e["start"]) - 1e-6):
                e["kind"] = "body"
                e["body_of"] = b["id"]
                break
    # brief partial reads of a longer caption, inside its box while it is on screen (a giant word half hidden
    # behind the subject read a few letters at a time), and brief misreads of it in a swelled box
    caps = [e for e in events if e["kind"] == "caption"]
    for e in caps:
        dur = e["end"] - e["start"]
        if dur > PIECE_MAX_S + 1e-6:
            continue
        for h in caps:
            if (h is e or h["kind"] != "caption" or h["end"] - h["start"] <= dur + 1e-6
                    or h["start"] > e["start"] + 1e-6 or h["end"] < e["end"] - 1e-6):
                continue
            ratio = e["height"] / max(h["height"], 1e-6)
            c = containment(e["box"], h["box"])
            part = (area(h["box"]) > area(e["box"]) and PIECE_HEIGHT[0] <= ratio <= PIECE_HEIGHT[1]
                    and c >= PIECE_CONTAIN)
            misread = (c >= PIECE_MISREAD_CONTAIN and text_sim(e["text"], h["text"]) >= ABSORB_TEXT_SIM
                       and alnum_count(e["text"]) >= 0.5 * alnum_count(h["text"]))
            if part or misread:
                e["kind"] = "noise"
                e["piece_of"] = h["id"]
                break
    # the same small text recurring at a frame edge is a logo / watermark
    caps = [e for e in events if e["kind"] == "caption" and e["tier"] == "small"]
    for e in caps:
        at_edge = (e["center_x"] < edge or e["center_x"] > 1 - edge or e["center_y"] < edge * 0.8
                   or e["center_y"] > 1 - edge * 0.8)
        if not at_edge:
            continue
        same = [o for o in caps if text_sim(o["text"], e["text"]) >= 0.8
                and abs(o["center_x"] - e["center_x"]) < 0.06 and abs(o["center_y"] - e["center_y"]) < 0.06]
        if len(same) >= WATERMARK_MIN_REPEATS:
            for o in same:
                o["kind"] = "watermark"


# ================================================================ colour

def _lab(bgr) -> np.ndarray:
    px = np.uint8([[np.clip(np.round(bgr), 0, 255)]])
    return cv2.cvtColor(px, cv2.COLOR_BGR2LAB)[0, 0].astype(np.float32) * np.float32([100 / 255, 1, 1]) - \
        np.float32([0, 128, 128])


def _hex(bgr) -> str:
    b, g, r = (int(np.clip(round(float(v)), 0, 255)) for v in bgr)
    return f"#{r:02x}{g:02x}{b:02x}"


def _luma(bgr) -> float:
    b, g, r = (float(v) for v in bgr)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _rel_lum(bgr) -> float:
    def ch(v):
        c = float(v) / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    b, g, r = bgr
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def color_split(frame: np.ndarray, box_px: tuple[int, int, int, int]) -> dict | None:
    """Text vs background colour inside a box: Otsu on luma -> two clusters; the text cluster is the one further
    (Lab) from the ring just outside the box (fallback when both are as far: the smaller cluster)."""
    H, W = frame.shape[:2]
    x0, y0, x1, y1 = box_px
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    inner = frame[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    pad = max(2, int(round(0.3 * (y1 - y0))))
    ox0, oy0, ox1, oy1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
    mask = np.ones((oy1 - oy0, ox1 - ox0), bool)
    mask[y0 - oy0:y1 - oy0, x0 - ox0:x1 - ox0] = False
    ring = frame[oy0:oy1, ox0:ox1][mask].astype(np.float32)
    luma = (0.114 * inner[:, 0] + 0.587 * inner[:, 1] + 0.299 * inner[:, 2]).astype(np.uint8)
    thr, _ = cv2.threshold(luma.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    hi = luma > thr
    share_hi = float(hi.mean())
    ring_c = np.median(ring, axis=0) if len(ring) else np.median(inner, axis=0)
    if min(share_hi, 1 - share_hi) < 0.03:
        c = np.median(inner, axis=0)
        return {"text_hex": _hex(c), "text_luma": round(_luma(c), 1), "bg_hex": _hex(ring_c),
                "bg_luma": round(_luma(ring_c), 1), "ring_hex": _hex(ring_c), "contrast": 0.0,
                "contrast_ratio": 1.0, "text_share": 1.0, "ambiguous": True}
    c_hi, c_lo = np.median(inner[hi], axis=0), np.median(inner[~hi], axis=0)
    lr = _lab(ring_c)
    d_hi, d_lo = float(np.linalg.norm(_lab(c_hi) - lr)), float(np.linalg.norm(_lab(c_lo) - lr))
    ambiguous = abs(d_hi - d_lo) < 8.0
    if ambiguous:
        text_is_hi = share_hi < 0.5
    else:
        text_is_hi = d_hi > d_lo
    tc, bc = (c_hi, c_lo) if text_is_hi else (c_lo, c_hi)
    la, lb = _rel_lum(tc), _rel_lum(bc)
    ratio = (max(la, lb) + 0.05) / (min(la, lb) + 0.05)
    return {
        "text_hex": _hex(tc), "text_luma": round(_luma(tc), 1), "bg_hex": _hex(bc), "bg_luma": round(_luma(bc), 1),
        "ring_hex": _hex(ring_c), "contrast": round(abs(_luma(tc) - _luma(bc)) / 255.0, 3),
        "contrast_ratio": round(ratio, 2), "text_share": round(share_hi if text_is_hi else 1 - share_hi, 3),
        "ambiguous": bool(ambiguous),
    }


def color_name(hex_: str) -> str:
    r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
    hsv = cv2.cvtColor(np.uint8([[[b, g, r]]]), cv2.COLOR_BGR2HSV)[0, 0]
    h, s, v = float(hsv[0]) * 2, float(hsv[1]) / 255, float(hsv[2]) / 255
    if v < 0.2:
        return "black"
    if s < 0.15:
        return "white" if v > 0.82 else "grey"
    if 25 <= h < 65 and s < 0.4 and v > 0.7:
        return "cream"
    if (h < 15 or h >= 345) and s < 0.55 and v > 0.75:
        return "pink"
    if h < 15 or h >= 345:
        return "red"
    if h < 40:
        return "orange" if v >= 0.55 else "brown"
    if h < 70:
        return "yellow"
    if h < 160:
        return "green"
    if h < 200:
        return "cyan"
    if h < 255:
        return "blue"
    if h < 290:
        return "purple"
    return "pink"


# ================================================================ timing

def timing_cache_key(src: Path) -> str:
    st = Path(src).stat()
    return hashlib.sha1(json.dumps([TOOL_VERSION, "timing2", str(Path(src).resolve()), st.st_size,
                                    st.st_mtime_ns]).encode()).hexdigest()[:20]


def music_and_cuts(src: Path, cache_dir: Path | None = None, use_cache: bool = True) -> dict:
    """Beats / onsets (audio.analyze_audio on the video's own audio) and cut times (scenes.detect_shots)."""
    cache_dir = Path(cache_dir) if cache_dir is not None else default_cache_dir()
    f = cache_dir / f"timing-{Path(src).stem[:40]}-{timing_cache_key(src)}.json"
    if use_cache and f.exists():
        return json.loads(f.read_text())
    from .media import ffmpeg, probe_video
    from .scenes import detect_shots

    info = probe_video(Path(src))
    out = {"duration": info.duration, "tempo": None, "beats": [], "onsets": [], "cuts": []}
    if info.has_audio:
        from .audio import analyze_audio
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "a.wav"
            try:
                ffmpeg(["-i", str(src), "-vn", "-ac", "1", "-ar", "22050", str(wav)])
                a = analyze_audio(wav)
                floor = float(np.quantile(a.onset_strength, STRONG_ONSET_QUANTILE)) if a.onset_strength else 0.0
                strong = [t for t, s in zip(a.onsets, a.onset_strength, strict=False) if s >= floor]
                out.update(tempo=round(a.tempo, 2), beats=[round(t, 4) for t in a.beats],
                           onsets=[round(t, 4) for t in strong])
            except Exception as exc:  # silent / unreadable audio: no beat offsets
                log.warning("audio analysis failed for %s: %s", Path(src).name, exc)
    out["cuts"] = [round(s.start, 4) for s in detect_shots(Path(src))[1:]]
    cache_dir.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out))
    return out


def nearest_offset(t: float, marks) -> int | None:
    """Signed distance in frames (at FRAME_RATE) from the nearest mark to t (positive = t after it)."""
    if not len(marks):
        return None
    m = np.asarray(marks, dtype=float)
    i = int(np.argmin(np.abs(m - t)))
    return int(round((t - m[i]) * FRAME_RATE))


def chance_share(marks, duration: float, tol: int = ON_FRAMES) -> float | None:
    """Share of a FRAME_RATE timeline within `tol` frames of a mark: what random onsets would score."""
    if not len(marks) or duration <= 0:
        return None
    grid = np.arange(0, duration, 1.0 / FRAME_RATE)
    m = np.asarray(marks, dtype=float)
    d = np.min(np.abs(grid[:, None] - m[None, :]), axis=1) * FRAME_RATE
    return round(float(np.mean(d <= tol + 1e-6)), 3)


def add_timing(events: list[dict], timing: dict, first_t: float, last_t: float, fps: float) -> None:
    dt = 1.0 / fps
    for e in events:
        e["at_start"] = e["start"] <= first_t + 1e-6
        e["at_end"] = e["end"] >= last_t + dt - 1e-6
        e["beat_offset_frames"] = nearest_offset(e["start"], timing["beats"])
        e["onset_offset_frames"] = nearest_offset(e["start"], timing["onsets"])
        e["cut_offset_frames"] = nearest_offset(e["start"], timing["cuts"])
        e["end_cut_offset_frames"] = nearest_offset(e["end"], timing["cuts"])
        e["on_beat"] = e["beat_offset_frames"] is not None and abs(e["beat_offset_frames"]) <= ON_FRAMES
        e["on_onset"] = e["onset_offset_frames"] is not None and abs(e["onset_offset_frames"]) <= ON_FRAMES
        e["on_cut"] = e["cut_offset_frames"] is not None and abs(e["cut_offset_frames"]) <= ON_FRAMES
        e["ends_on_cut"] = e["end_cut_offset_frames"] is not None and abs(e["end_cut_offset_frames"]) <= ON_FRAMES


# ================================================================ pixels: colour, faces, sheet tiles

TILE_W = 360


def _ascii(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in s)


def _mid_time(e: dict) -> float:
    ts = e["_times"]
    mid = (e["start"] + e["end"]) / 2
    return min(ts, key=lambda t: abs(t - mid))


def _tile(frame: np.ndarray, e: dict) -> np.ndarray:
    H, W = frame.shape[:2]
    th = int(round(H * TILE_W / W))
    img = cv2.resize(frame, (TILE_W, th), interpolation=cv2.INTER_AREA)
    color = {"caption": (60, 230, 60), "watermark": (160, 160, 160), "body": (230, 180, 60)}.get(e["kind"],
                                                                                                 (60, 60, 230))
    for ln in e["lines"]:
        b = ln["box"]
        cv2.rectangle(img, (int(b[0] * TILE_W), int(b[1] * th)), (int(b[2] * TILE_W), int(b[3] * th)), color, 1)
    bar = np.full((52, TILE_W, 3), 18, np.uint8)
    text = _ascii(e["text"])
    if len(text) > 44:
        text = text[:43] + "~"
    flags = "".join([" REVEAL" if e["reveal"] else "", " FACE" if e.get("face_overlap") else "",
                     " WM" if e["kind"] == "watermark" else "", " BODY" if e["kind"] == "body" else ""])
    l2 = (f"{e['tier']} h={e['height']:.3f} asp={e['glyph_aspect'] or 0:.2f} "
          f"{e['duration_frames']}f p={e['presence']:.2f}")
    bo, co = e.get("beat_offset_frames"), e.get("cut_offset_frames")
    l3 = f"#{e['id']} t={e['start']:.2f}-{e['end']:.2f} beat{bo:+d} cut{co:+d}{flags}" if bo is not None and \
        co is not None else f"#{e['id']} t={e['start']:.2f}-{e['end']:.2f}{flags}"
    for i, s in enumerate((text, l2, l3)):
        cv2.putText(bar, s, (4, 15 + 16 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (240, 240, 240), 1, cv2.LINE_AA)
    return np.vstack([img, bar])


def measure_pixels(src: Path, events: list[dict], frames: list[dict]) -> list[np.ndarray]:
    """One sequential decode: at each event's middle sample, the text/background colour of its main line, faces
    (YuNet + Vision's rectangles from that sample) and the sheet tile. Returns the tiles (caption/watermark)."""
    from .tracking import yunet_detector

    by_t = {round(float(f["t"]), 4): f for f in frames}
    want: dict[float, list[dict]] = {}
    for e in events:
        if e["kind"] in ("caption", "watermark", "body"):
            want.setdefault(round(_mid_time(e), 4), []).append(e)
    times = sorted(want)
    det = yunet_detector()
    tiles: dict[int, np.ndarray] = {}
    cap = cv2.VideoCapture(str(src))
    fps_src = cap.get(cv2.CAP_PROP_FPS) or 30.0
    half = 0.5 / fps_src
    j = 0
    prev = None
    idx = 0
    try:
        while j < len(times):
            ok, fr = cap.read()
            if not ok:
                break
            pos = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            t_f = pos if pos > 0 or idx == 0 else idx / fps_src
            idx += 1
            while j < len(times) and times[j] <= t_f + half:
                use = fr
                if prev is not None and abs(prev[0] - times[j]) < abs(t_f - times[j]):
                    use = prev[1]
                for e in want[times[j]]:
                    _measure_event(use, e, by_t.get(times[j]), det)
                    tiles[e["id"]] = _tile(use, e)
                j += 1
            prev = (t_f, fr)
    finally:
        cap.release()
    return [tiles[i] for i in sorted(tiles)]


def _measure_event(frame: np.ndarray, e: dict, sample: dict | None, det) -> None:
    H, W = frame.shape[:2]
    b = e["_main_box"]
    e["color"] = color_split(frame, (int(b[0] * W), int(b[1] * H), int(math.ceil(b[2] * W)),
                                     int(math.ceil(b[3] * H))))
    if e["color"]:
        e["color"]["text_name"] = color_name(e["color"]["text_hex"])
        e["color"]["bg_name"] = color_name(e["color"]["bg_hex"])
    faces = [list(f) for f in (sample or {}).get("faces", [])]
    if det is not None:
        s = min(1.0, 960 / W)
        small = cv2.resize(frame, (int(W * s), int(H * s)), interpolation=cv2.INTER_AREA) if s < 1 else frame
        for f in det(small):
            x, y, w, h = (float(v) / s for v in f[:4])
            faces.append([x / W, y / H, (x + w) / W, (y + h) / H])
    e["faces"] = len(faces)
    box = e["box"]
    e["face_overlap"] = any(inter(box, f) >= 0.1 * min(area(box), area(f)) for f in faces if area(f) > 0)


def contact_sheet(tiles: list[np.ndarray], cols: int = 5) -> np.ndarray | None:
    if not tiles:
        return None
    th = max(t.shape[0] for t in tiles)
    tiles = [np.vstack([t, np.zeros((th - t.shape[0], TILE_W, 3), np.uint8)]) if t.shape[0] < th else t
             for t in tiles]
    rows = math.ceil(len(tiles) / cols)
    sheet = np.zeros((rows * (th + 4), cols * (TILE_W + 4), 3), np.uint8)
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        sheet[r * (th + 4):r * (th + 4) + th, c * (TILE_W + 4):c * (TILE_W + 4) + TILE_W] = t
    return sheet


# ================================================================ profile

def _stats(xs) -> dict:
    v = [float(x) for x in xs if x is not None]
    if not v:
        return {"median": None, "p10": None, "p90": None}
    a = np.asarray(v)
    return {"median": round(float(np.median(a)), 4), "p10": round(float(np.percentile(a, 10)), 4),
            "p90": round(float(np.percentile(a, 90)), 4)}


def _share(xs) -> float | None:
    xs = list(xs)
    return round(sum(bool(x) for x in xs) / len(xs), 3) if xs else None


def _colors(events: list[dict]) -> list[dict]:
    named: dict[str, list[str]] = {}
    for e in events:
        c = e.get("color")
        if c:
            named.setdefault(c["text_name"], []).append(c["text_hex"])
    n = sum(len(v) for v in named.values())
    out = []
    for name, hexes in sorted(named.items(), key=lambda kv: -len(kv[1])):
        rgb = np.median([[int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in hexes], axis=0)
        out.append({"name": name, "hex": "#" + "".join(f"{int(round(v)):02x}" for v in rgb), "count": len(hexes),
                    "share": round(len(hexes) / n, 3)})
    return out


def _thirds(events: list[dict]) -> dict:
    n = len(events)
    if not n:
        return {"top": None, "middle": None, "bottom": None}
    ys = [e["center_y"] for e in events]
    return {"top": round(sum(y < 1 / 3 for y in ys) / n, 3),
            "middle": round(sum(1 / 3 <= y < 2 / 3 for y in ys) / n, 3),
            "bottom": round(sum(y >= 2 / 3 for y in ys) / n, 3)}


def _timing_shares(evs: list[dict]) -> dict:
    onset_evs = [e for e in evs if not e.get("at_start")]
    end_evs = [e for e in evs if not e.get("at_end")]
    return {
        "on_beat_share": _share(e["on_beat"] for e in onset_evs if e.get("beat_offset_frames") is not None),
        "on_onset_share": _share(e["on_onset"] for e in onset_evs if e.get("onset_offset_frames") is not None),
        "on_cut_share": _share(e["on_cut"] for e in onset_evs if e.get("cut_offset_frames") is not None),
        "ends_on_cut_share": _share(e["ends_on_cut"] for e in end_evs if e.get("end_cut_offset_frames") is not None),
    }


def _body_summary(body: list[dict]) -> dict:
    return {"count": len(body), "height": _stats(e["height"] for e in body), "lines": _stats(e["n_lines"] for e in body),
            "duration_frames": _stats(e["duration_frames"] for e in body), "colors": _colors(body)}


def summarize(videos: list[dict]) -> dict:
    """SUMMARY (see the module docstring) over one or more studied videos."""
    evs = [e for v in videos for e in v["events"] if e["kind"] == "caption"]
    excluded = Counter(e["kind"] for v in videos for e in v["events"] if e["kind"] != "caption")
    dur = sum(v["duration"] for v in videos)
    beat_ch = [c for c in (chance_share(v["beats"], v["duration"]) for v in videos) if c is not None]
    cut_ch = [c for c in (chance_share(v["cuts"], v["duration"]) for v in videos) if c is not None]
    onset_ch = [c for c in (chance_share(v.get("onsets", []), v["duration"]) for v in videos) if c is not None]
    out = {
        "videos": len(videos), "duration_s": round(dur, 2), "events": len(evs),
        "events_per_min": round(len(evs) / (dur / 60), 2) if dur else None,
        "excluded": dict(excluded),
        **_timing_shares(evs),
        "on_beat_chance": round(float(np.mean(beat_ch)), 3) if beat_ch else None,
        "on_cut_chance": round(float(np.mean(cut_ch)), 3) if cut_ch else None,
        "on_onset_chance": round(float(np.mean(onset_ch)), 3) if onset_ch else None,
        "reveal_share": _share(e["reveal"] for e in evs),
        "face_overlap_share": _share(e.get("face_overlap") for e in evs),
        "center_y_thirds": _thirds(evs),
        "colors": _colors(evs),
        "body": _body_summary([e for v in videos for e in v["events"] if e["kind"] == "body"]),
        "tiers": {},
    }
    for tier in TIERS:
        te = [e for e in evs if e["tier"] == tier]
        out["tiers"][tier] = {
            "count": len(te), "share": round(len(te) / len(evs), 3) if evs else None,
            "height": _stats(e["height"] for e in te),
            "width": _stats(e["width"] for e in te),
            "duration_frames": _stats(e["duration_frames"] for e in te),
            "words": _stats(e["n_words"] for e in te),
            "lines": _stats(e["n_lines"] for e in te),
            "glyph_aspect": _stats(e["glyph_aspect"] for e in te),
            "presence": _stats(e["presence"] for e in te),
            "center_y": _stats(e["center_y"] for e in te),
            "colors": _colors(te),
            "center_y_thirds": _thirds(te),
            "reveal_share": _share(e["reveal"] for e in te),
            "face_overlap_share": _share(e.get("face_overlap") for e in te),
            **_timing_shares(te),
        }
    return out


def _fmt(s: dict, key: str = "median", nd: int = 3) -> str:
    v = s.get(key)
    return "-" if v is None else f"{v:.{nd}f}" if isinstance(v, float) else str(v)


def _pct(v) -> str:
    return "-" if v is None else f"{100 * v:.0f}%"


def report_md(profile: dict, videos: list[dict]) -> str:
    lines = ["# Caption typography study", "",
             f"Sample rate {profile['params']['sample_fps']} fps, squash passes {profile['params']['squash']}; "
             f"tiers by line height / frame height: small < {SMALL_MAX}, mid, giant > {GIANT_MIN}. "
             f"Durations in frames at {FRAME_RATE:g} fps; 'on' = within {ON_FRAMES} frames.", ""]

    def block(title: str, s: dict) -> None:
        lines.extend([f"## {title}", "",
                      f"{s['events']} caption events in {s['duration_s']} s ({s['events_per_min']} / min); "
                      f"excluded: {s['excluded'] or 'none'}.", "",
                      f"- caption starts on a beat: {_pct(s['on_beat_share'])} (chance {_pct(s['on_beat_chance'])}); "
                      f"on a music onset (top half by strength): {_pct(s['on_onset_share'])} "
                      f"(chance {_pct(s.get('on_onset_chance'))}); on a cut: {_pct(s['on_cut_share'])} "
                      f"(chance {_pct(s['on_cut_chance'])}); ends on a cut: {_pct(s['ends_on_cut_share'])}",
                      f"- reveal: {_pct(s['reveal_share'])}; over a face: {_pct(s['face_overlap_share'])}; "
                      f"centre y thirds top/middle/bottom: {_pct(s['center_y_thirds']['top'])} / "
                      f"{_pct(s['center_y_thirds']['middle'])} / {_pct(s['center_y_thirds']['bottom'])}",
                      "- text colours: " + (", ".join(f"{c['name']} {c['hex']} x{c['count']}" for c in s["colors"])
                                            or "-"), "",
                      "| tier | n | height med (p10-p90) | duration f med (p10-p90) | words med | glyph aspect med "
                      "(p10-p90) | presence | centre y | on beat | on cut | ends on cut | reveal | face | colours |",
                      "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"])
        for tier in TIERS:
            t = s["tiers"][tier]
            if not t["count"]:
                lines.append(f"| {tier} | 0 |  |  |  |  |  |  |  |  |  |  |  |  |")
                continue
            cols = ", ".join(f"{c['name']} x{c['count']}" for c in t["colors"][:4])
            lines.append(
                f"| {tier} | {t['count']} | {_fmt(t['height'])} ({_fmt(t['height'], 'p10')}-"
                f"{_fmt(t['height'], 'p90')}) | {_fmt(t['duration_frames'], nd=0)} "
                f"({_fmt(t['duration_frames'], 'p10', 0)}-{_fmt(t['duration_frames'], 'p90', 0)}) | "
                f"{_fmt(t['words'], nd=1)} | {_fmt(t['glyph_aspect'], nd=2)} ({_fmt(t['glyph_aspect'], 'p10', 2)}-"
                f"{_fmt(t['glyph_aspect'], 'p90', 2)}) | {_fmt(t['presence'], nd=2)} | {_fmt(t['center_y'], nd=2)} | "
                f"{_pct(t['on_beat_share'])} | {_pct(t['on_cut_share'])} | {_pct(t['ends_on_cut_share'])} | "
                f"{_pct(t['reveal_share'])} | {_pct(t['face_overlap_share'])} | {cols} |")
        lines.append("")

    block("All videos", profile["all"])
    for v in videos:
        block(v["stem"], profile["videos"][v["stem"]])
        lines.append("| # | kind | text | tier | h | asp | t | frames | beat | cut | colour |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for e in v["events"]:
            if e["kind"] == "noise":
                continue
            c = e.get("color") or {}
            txt = e["text"].replace("|", "/")
            txt = txt if len(txt) <= 60 else txt[:59] + "~"
            lines.append(f"| {e['id']} | {e['kind']} | {txt}{' (reveal)' if e['reveal'] else ''} | {e['tier']} | "
                         f"{e['height']:.3f} | {e['glyph_aspect'] or 0:.2f} | {e['start']:.2f} | "
                         f"{e['duration_frames']} | {e.get('beat_offset_frames')} | {e.get('cut_offset_frames')} | "
                         f"{c.get('text_name', '-')} {c.get('text_hex', '')} on {c.get('bg_name', '-')} |")
        lines.append("")
    return "\n".join(lines) + "\n"


# ================================================================ driver

def study_video(src: Path, out_dir: Path, *, fps: float = DEFAULT_FPS, squash=DEFAULT_SQUASH,
                min_height: float = DEFAULT_MIN_HEIGHT, ignore: list[str] | None = None,
                use_cache: bool = True) -> dict:
    from .media import probe_video

    src = Path(src)
    info = probe_video(src)
    W, H = info.width, info.height
    frames = run_ocr(src, fps=fps, squash=squash, min_height=min_height, use_cache=use_cache)
    if not frames:
        raise StudyError(f"no OCR samples for {src}")
    events = build_events(frames, W, H, fps)
    classify(events, handle_names(src), ignore)
    timing = music_and_cuts(src, use_cache=use_cache)
    add_timing(events, timing, float(frames[0]["t"]), float(frames[-1]["t"]), fps)
    tiles = measure_pixels(src, events, frames)
    vdir = out_dir / src.stem
    vdir.mkdir(parents=True, exist_ok=True)
    sheet = contact_sheet(tiles)
    if sheet is not None:
        cv2.imwrite(str(vdir / "sheet.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    for e in events:
        e.pop("_times", None)
        e.pop("_main_box", None)
    result = {
        "video": str(src), "stem": src.stem, "width": W, "height": H, "fps": info.fps,
        "duration": info.duration, "sample_fps": fps, "squash": list(squash), "samples": len(frames),
        "tempo": timing["tempo"], "beats": timing["beats"], "onsets": timing["onsets"], "cuts": timing["cuts"],
        "events": events,
    }
    (vdir / "events.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    n = Counter(e["kind"] for e in events)
    log.info("%s: %d samples, %d events (%s)", src.name, len(frames), len(events), dict(n))
    return result


def study(videos: list[Path], out_dir: Path, *, fps: float = DEFAULT_FPS, squash=DEFAULT_SQUASH,
          min_height: float = DEFAULT_MIN_HEIGHT, ignore: list[str] | None = None, use_cache: bool = True) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results = [study_video(Path(v), out_dir, fps=fps, squash=squash, min_height=min_height, ignore=ignore,
                           use_cache=use_cache) for v in videos]
    profile = {
        "version": 1,
        "params": {"sample_fps": fps, "squash": list(squash), "min_height": min_height,
                   "tiers": {"small": [0.0, SMALL_MAX], "mid": [SMALL_MAX, GIANT_MIN], "giant": [GIANT_MIN, 1.0]},
                   "frame_rate": FRAME_RATE, "on_frames": ON_FRAMES},
        "sources": [r["video"] for r in results],
        "all": summarize(results),
        "videos": {r["stem"]: summarize([r]) for r in results},
    }
    (out_dir / "profile.json").write_text(json.dumps(profile, indent=1))
    (out_dir / "report.md").write_text(report_md(profile, results))
    return profile


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.captionstudy", description=__doc__.split("\n")[0])
    ap.add_argument("videos", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fps", type=float, default=DEFAULT_FPS, help="OCR samples per second (default 15)")
    ap.add_argument("--squash", default=",".join(f"{s:g}" for s in DEFAULT_SQUASH),
                    help="extra OCR passes at these vertical scales, for stretched display type ('' = none)")
    ap.add_argument("--min-height", type=float, default=DEFAULT_MIN_HEIGHT)
    ap.add_argument("--ignore", default="", help="comma-separated footage texts to leave out (jersey, bug)")
    ap.add_argument("--no-cache", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    squash = tuple(float(s) for s in a.squash.split(",") if s.strip())
    ignore = [s.strip() for s in a.ignore.split(",") if s.strip()]
    prof = study(a.videos, a.out, fps=a.fps, squash=squash, min_height=a.min_height, ignore=ignore,
                 use_cache=not a.no_cache)
    print(f"{prof['all']['events']} caption events -> {a.out / 'profile.json'}, {a.out / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

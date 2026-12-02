"""Where a music track has a voice (sung or spoken), from a cached Whisper transcript.

Why: a music piece that starts in the middle of a vocal line ("…in the club, you gotta turn this up") sounds
like someone talking over the edit, and lyrics under a quote fight the quote. The compiler uses these ranges
to start music only between lines and to keep lyrics out from under soundbites; the bar map shows the
director the lyric of each bar (ironic lyrics are a deliberate tool in these edits).

Ranges are in ORIGINAL-file seconds; `scale_ranges` maps them into a treated (slowed) file.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from .transcribe import Transcript, transcribe

log = logging.getLogger(__name__)

LINE_GAP_S = 0.6  # words closer than this belong to one vocal line
PAD_S = 0.08
# Whisper's stock hallucinations on music tails / silence
HALLUCINATIONS = {"thank you.", "thank you", "thanks for watching!", "thanks for watching.", "you",
                  "please subscribe.", "bye.", "bye!"}

VocalLine = tuple[float, float, str]


def vocal_lines(tr: Transcript, *, gap: float = LINE_GAP_S, pad: float = PAD_S) -> list[VocalLine]:
    """Vocal lines (start, end, text): one per Whisper segment (a sung/spoken phrase), tightened to its words
    and split where the words pause longer than `gap`. Known hallucinated segments are dropped."""
    out: list[VocalLine] = []
    for seg in tr.segments:
        if seg.text.strip().lower() in HALLUCINATIONS:
            continue
        words = [w for w in tr.words if w.end > w.start and seg.start - 0.05 <= w.start and w.end <= seg.end + 0.05]
        if not words:
            out.append((round(max(0.0, seg.start - pad), 3), round(seg.end + pad, 3), seg.text.strip()))
            continue
        line = [words[0].start, words[0].end, [words[0].text]]
        for w in words[1:]:
            if w.start - line[1] <= gap:
                line[1] = max(line[1], w.end)
                line[2].append(w.text)
            else:
                out.append(_line(line, pad))
                line = [w.start, w.end, [w.text]]
        out.append(_line(line, pad))
    return sorted(out)


def _line(line: list, pad: float) -> VocalLine:
    a, b, t = line
    return (round(max(0.0, a - pad), 3), round(b + pad, 3), re.sub(r"\s+", " ", " ".join(t)).strip())


def music_vocals(path: Path | str, cache_dir: Path) -> list[VocalLine]:
    """Vocal lines of a music file (original seconds). Empty (with a warning) if Whisper is unavailable."""
    try:
        tr = transcribe(path, cache_dir=Path(cache_dir) / "transcripts")
    except Exception as exc:  # noqa: BLE001 - never block an edit on the vocal map
        log.warning("vocal map unavailable for %s: %s", Path(path).name, exc)
        return []
    return vocal_lines(tr)


def scale_ranges(lines: list[VocalLine], factor: float) -> list[VocalLine]:
    """Map original-file times into a file played `1/factor` times slower (t_treated = t * factor)."""
    return [(round(a * factor, 3), round(b * factor, 3), t) for a, b, t in lines]


def overlap(lines: list[VocalLine], t0: float, t1: float) -> float:
    """Seconds of [t0, t1) covered by vocals."""
    return sum(max(0.0, min(b, t1) - max(a, t0)) for a, b, _ in lines)


def inside(lines: list[VocalLine], t: float, *, lead: float = 0.12, tail: float = 0.05) -> VocalLine | None:
    """The vocal line `t` falls strictly inside (starting music there would begin mid-line), if any."""
    for a, b, txt in lines:
        if a + lead < t < b - tail:
            return (a, b, txt)
    return None
